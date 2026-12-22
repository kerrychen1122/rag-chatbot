"""Web entry point: pages, JSON API, and default-deny login protection."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from . import accounts, chats, config, headers, knowledge, llm, loginguard, qa, requestlog, usage, videojobs, youtube

requestlog.setup_logging()
log = logging.getLogger("app")

STATIC_DIR = config.BASE_DIR / "static"
PUBLIC_PATHS = {"/login", "/api/login"}

def _startup() -> None:
    knowledge.init_db()
    chats.init_schema()
    accounts.init()
    if not accounts.list_all():
        log.warning("沒有任何帳號，將無法登入。請在 .env 的 APP_ACCOUNTS 設定第一個（管理員）帳號。")
    if os.getenv("WORKER_TOKEN", "").strip() and not config.WORKER_TOKEN:
        log.warning("WORKER_TOKEN 太短（至少 32 個字元），影片 worker 未啟用。")
    if not llm.available():
        log.warning("OPENAI_API_KEY 未設定：資料庫問答可用，但沒有 AI 整理、AI 備援與語意搜尋。")
    else:
        # Passages stored before semantic search existed get their vectors in the background.
        threading.Thread(target=_backfill, daemon=True).start()


def _backfill() -> None:
    try:
        knowledge.backfill_embeddings()
    except Exception:
        log.exception("semantic vector backfill failed")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Runs once when the server starts (replaces @app.on_event("startup"), deprecated in FastAPI)."""
    await run_in_threadpool(_startup)
    yield


app = FastAPI(title="RAG Chatbot", docs_url=None, redoc_url=None, lifespan=_lifespan)


# ---------- login protection (default deny) ----------

class RequireLogin:
    """Default deny: every page and API needs a logged-in, enabled account.
    A plain ASGI middleware (not @app.middleware) so streamed answers are passed on chunk by chunk."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if path in PUBLIC_PATHS or path.startswith("/static/"):
            return await self.app(scope, receive, send)
        if path.startswith("/api/worker/"):
            # The video worker on the user's computer: its own token, never a login session.
            auth = dict(scope["headers"]).get(b"authorization", b"").decode("latin-1")
            if not videojobs.check_token(auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""):
                return await JSONResponse({"error": "worker 通行碼不正確，或網站沒有啟用 worker。"},
                                          status_code=401)(scope, receive, send)
            return await self.app(scope, receive, send)

        session = scope["session"]
        now = int(time.time())
        logged_in = (now - int(session.get("last_active", 0)) < config.SESSION_IDLE_SECONDS
                     and await run_in_threadpool(accounts.is_active, session.get("account")))
        if not logged_in:  # (a disabled account is logged out at once)
            session.clear()
            response = (JSONResponse({"error": "請先登入。"}, status_code=401) if path.startswith("/api/")
                        else RedirectResponse("/login", status_code=303))
            return await response(scope, receive, send)

        session["last_active"] = now  # sliding 8-hour idle timeout
        await self.app(scope, receive, send)


app.add_middleware(RequireLogin)
# Added after RequireLogin, so it runs first and the session is available.
app.add_middleware(
    SessionMiddleware,
    secret_key=config.SESSION_SECRET,
    max_age=config.SESSION_IDLE_SECONDS,
    same_site="strict",
    https_only=config.HTTPS_ONLY,  # the cookie's Secure flag: never sent over plain http
)
# Every request (even a rejected one) gets an id.
app.add_middleware(requestlog.RequestId)
# Added last, so it runs first: every response, including the 500 above, gets the security headers.
app.add_middleware(headers.SecurityHeaders)

class RevalidatingStaticFiles(StaticFiles):
    """Browsers must check for a newer app.js / app.css on every load (a 304 when unchanged),
    so after an update nobody runs new JavaScript against an old cached stylesheet."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", RevalidatingStaticFiles(directory=STATIC_DIR), name="static")


# ---------- pages ----------

@app.get("/")
def index_page():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login")
def login_page(request: Request):
    if request.session.get("account"):
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC_DIR / "login.html")


# ---------- auth API ----------

class LoginBody(BaseModel):
    username: str = ""
    password: str = ""


@app.post("/api/login")
async def login(body: LoginBody, request: Request):
    if not body.username.strip() or not body.password:
        return JSONResponse({"error": "請輸入帳號和密碼。"}, status_code=400)
    address = loginguard.client_address(request.scope)
    wait = loginguard.retry_after(body.username, address)
    if wait:  # checked before the password, so a locked guesser learns nothing more
        minutes = max(1, -(-wait // 60))
        log.warning("登入嘗試過多，暫停 %d 秒：帳號 %r，來源 %s", wait, body.username[:60], address)
        return JSONResponse({"error": f"登入失敗次數太多，請 {minutes} 分鐘後再試。"}, status_code=429,
                            headers={"Retry-After": str(wait)})
    # The account is identified by the username + password pair (several accounts may share a username).
    match, error = await run_in_threadpool(accounts.authenticate, body.username, body.password)
    if match is None:
        if error == accounts.WRONG_CREDENTIALS:
            loginguard.record_failure(body.username, address)
        return JSONResponse({"error": error}, status_code=401)
    loginguard.record_success(body.username, address)
    request.session.clear()
    request.session["account"] = match["id"]
    request.session["user"] = match["username"]
    request.session["last_active"] = int(time.time())
    return {"ok": True, "user": match["username"]}


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    return {
        "user": request.session.get("user"),
        "account": request.session.get("account"),
        "ai_available": llm.available(),
        "default_threshold": config.RELEVANCE_THRESHOLD,
        "max_kbs": config.MAX_KBS_PER_ACCOUNT,
        "max_rooms": chats.MAX_ROOMS_PER_ACCOUNT,
        "is_admin": bool((accounts.get(request.session.get("account")) or {}).get("is_admin")),
    }


# ---------- knowledge base API ----------

def _account(request: Request) -> str:
    return request.session["account"]  # guaranteed by the login middleware


class KbBody(BaseModel):
    name: str = ""


@app.get("/api/kbs")
def list_kbs(request: Request):
    return knowledge.list_kbs(_account(request))


@app.post("/api/kbs")
def create_kb(body: KbBody, request: Request):
    try:
        return knowledge.create_kb(_account(request), body.name)
    except knowledge.UploadError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        log.exception("create kb failed")
        return JSONResponse({"error": "建立資料庫失敗，請再試一次。"}, status_code=500)


class KbSettingsBody(BaseModel):
    threshold: float | None = None
    ai_fallback: bool | None = None


@app.patch("/api/kbs/{kb_id}")
def update_kb_settings(kb_id: int, body: KbSettingsBody, request: Request):
    try:
        kb = knowledge.update_kb_settings(_account(request), kb_id, body.threshold, body.ai_fallback)
    except knowledge.UploadError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        log.exception("update kb settings failed")
        return JSONResponse({"error": "儲存設定失敗，請再試一次。"}, status_code=500)
    if kb is None:
        return JSONResponse({"error": "找不到這個資料庫，可能已被刪除。"}, status_code=404)
    return kb



@app.delete("/api/kbs/{kb_id}")
def delete_kb(kb_id: int, request: Request):
    try:
        deleted = knowledge.delete_kb(_account(request), kb_id)
    except Exception:
        log.exception("delete kb failed")
        return JSONResponse({"error": "刪除資料庫失敗，請再試一次。"}, status_code=500)
    if not deleted:
        return JSONResponse({"error": "找不到這個資料庫，可能已被刪除。"}, status_code=404)
    return {"ok": True}


@app.get("/api/documents")
def list_documents(request: Request):
    return knowledge.list_documents(_account(request))


@app.post("/api/documents")
async def upload_document(request: Request, kb_id: str = Form(...), file: UploadFile = File(...)):
    account = _account(request)
    meter = usage.Meter(account)
    try:
        data = await file.read(config.MAX_UPLOAD_BYTES + 1)
        # Extraction may call the AI (photos, semantic vectors): run it off the event loop.
        result = await run_in_threadpool(knowledge.add_document, account, kb_id, file.filename or "", data, meter)
    except knowledge.UploadError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        log.exception("upload failed")
        return JSONResponse({"error": "上傳時發生錯誤，請再試一次。"}, status_code=500)
    finally:
        await file.close()
        meter.flush()
    return result


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: int, request: Request):
    try:
        deleted = knowledge.delete_document(_account(request), document_id)
    except Exception:
        log.exception("delete failed")
        return JSONResponse({"error": "刪除失敗，請再試一次。"}, status_code=500)
    if not deleted:
        return JSONResponse({"error": "找不到這份文件，可能已被刪除。"}, status_code=404)
    return {"ok": True}


_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
}


@app.get("/api/documents/{document_id}/file")
def open_document(document_id: int, request: Request):
    """Open the stored original file in the browser (Word files are downloaded)."""
    doc = knowledge.get_document_file(_account(request), document_id)
    if doc is None:
        return JSONResponse({"error": "找不到這份文件的原始檔（較早上傳的文件沒有保存原始檔）。"}, status_code=404)
    name = quote(doc["file_name"])
    disposition = "attachment" if doc["file_type"] == ".docx" else "inline"
    return Response(content=doc["content"], media_type=_MEDIA_TYPES.get(doc["file_type"], "application/octet-stream"),
                    headers={"Content-Disposition": f"{disposition}; filename*=UTF-8''{name}",
                             "X-Content-Type-Options": "nosniff"})


# ---------- YouTube video API ----------

class VideoBody(BaseModel):
    kb_id: int
    url: str = ""


@app.get("/api/videos")
def list_videos(request: Request):
    return knowledge.list_videos(_account(request))


@app.post("/api/videos")
def add_video(body: VideoBody, request: Request):
    meter = usage.Meter(_account(request))
    try:
        return knowledge.add_video(_account(request), body.kb_id, body.url, meter)
    except (knowledge.UploadError, youtube.VideoError) as exc:
        # Blocked by YouTube (cloud servers are), unreadable from here, or no subtitles: the user's own
        # computer can do it.
        if videojobs.worker_enabled() and isinstance(
                exc.__cause__, (youtube.Blocked, youtube.Unreadable, youtube.NoSubtitles)):
            try:
                job = videojobs.enqueue(_account(request), body.kb_id, body.url)
            except (videojobs.JobError, youtube.VideoError) as queue_exc:
                return JSONResponse({"error": str(queue_exc)}, status_code=400)
            return JSONResponse({"queued": True, "job": job, "worker_online": videojobs.worker_online()},
                                status_code=202)
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        log.exception("add video failed")
        return JSONResponse({"error": "加入影片時發生錯誤，請再試一次。"}, status_code=500)
    finally:
        meter.flush()


class TranscriptionUsage(BaseModel):
    """What the import tool spent transcribing the audio with the user's own OpenAI key, for the dashboard."""
    model: str = Field(min_length=1, max_length=60)
    seconds: float = Field(gt=0, le=24 * 3600)
    input_tokens: int = Field(default=0, ge=0, le=100_000_000)
    output_tokens: int = Field(default=0, ge=0, le=100_000_000)


class TranscriptBody(BaseModel):
    kb_id: int
    url: str = ""
    title: str = ""
    language: str = ""
    duration: float | None = None  # seconds, when the tool knows it (a transcript's last line starts earlier)
    lines: list[tuple[float, str]] = []
    transcription: TranscriptionUsage | None = None  # absent when the video's own subtitles were used


@app.post("/api/videos/transcript")
def add_video_transcript(body: TranscriptBody, request: Request):
    """For tools/import_video.py: YouTube blocks cloud servers, so the subtitles are read (or the audio is
    transcribed) on the user's own computer and sent here. Stored exactly like a video read by the server."""
    meter = usage.Meter(_account(request))
    if body.transcription:  # already paid for, whether or not the video can be added
        t = body.transcription
        meter.transcription(t.model, t.seconds, t.input_tokens, t.output_tokens)
    try:
        return knowledge.add_video(_account(request), body.kb_id, body.url, meter,
                                   transcript=(body.language, body.lines), title=body.title,
                                   duration=body.duration)
    except (knowledge.UploadError, youtube.VideoError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        log.exception("add video transcript failed")
        return JSONResponse({"error": "加入影片時發生錯誤，請再試一次。"}, status_code=500)
    finally:
        meter.flush()


@app.get("/api/videos/{row_id}/transcript")
def video_transcript(row_id: int, request: Request):
    transcript = knowledge.video_transcript(_account(request), row_id)
    if transcript is None:
        return JSONResponse({"error": "找不到這部影片，可能已被刪除。"}, status_code=404)
    return transcript


# ---------- video queue: the user's side ----------

@app.get("/api/video-jobs")
def list_video_jobs(request: Request):
    return {"enabled": videojobs.worker_enabled(), "worker_online": videojobs.worker_online(),
            "jobs": videojobs.list_jobs(_account(request))}


@app.delete("/api/video-jobs/{job_id}")
def delete_video_job(job_id: int, request: Request):
    if not videojobs.delete_job(_account(request), job_id):
        return JSONResponse({"error": "找不到這個排隊項目，可能已處理完成。"}, status_code=404)
    return {"ok": True}


# ---------- video queue: the worker on the user's computer (token checked by RequireLogin) ----------

@app.post("/api/worker/claim")
def worker_claim():
    return {"job": videojobs.claim()}


class WorkerDoneBody(BaseModel):
    title: str = ""
    language: str = ""
    duration: float | None = None
    lines: list[tuple[float, str]] = []
    transcription: TranscriptionUsage | None = None


@app.post("/api/worker/jobs/{job_id}/done")
def worker_done(job_id: int, body: WorkerDoneBody):
    try:
        video = videojobs.complete(job_id, usage.Meter, (body.language, body.lines), body.title, body.duration,
                                   body.transcription.model_dump() if body.transcription else None)
    except LookupError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    except videojobs.JobError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        log.exception("worker done failed")
        videojobs.fail(job_id, "網站儲存影片時發生錯誤，請刪除後重新加入。")
        return JSONResponse({"error": "網站儲存影片時發生錯誤。"}, status_code=500)
    return video


class WorkerFailBody(BaseModel):
    error: str = Field(default="", max_length=2000)


@app.post("/api/worker/jobs/{job_id}/fail")
def worker_fail(job_id: int, body: WorkerFailBody):
    if not videojobs.fail(job_id, body.error):
        return JSONResponse({"error": "這個工作已被取消。"}, status_code=404)
    return {"ok": True}


@app.delete("/api/videos/{row_id}")
def delete_video(row_id: int, request: Request):
    try:
        deleted = knowledge.delete_video(_account(request), row_id)
    except Exception:
        log.exception("delete video failed")
        return JSONResponse({"error": "刪除失敗，請再試一次。"}, status_code=500)
    if not deleted:
        return JSONResponse({"error": "找不到這部影片，可能已被刪除。"}, status_code=404)
    return {"ok": True}


# ---------- chat rooms (made by the user, each with its own ticked knowledge bases) ----------

@app.get("/api/rooms")
def list_rooms(request: Request):
    return chats.list_rooms(_account(request))


class RoomBody(BaseModel):
    name: str | None = None
    kb_ids: list[int] | None = None


@app.post("/api/rooms")
def create_room(body: RoomBody, request: Request):
    try:
        return chats.create_room(_account(request), body.name or "", body.kb_ids)
    except chats.RoomError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.patch("/api/rooms/{room_id}")
def update_room(room_id: int, body: RoomBody, request: Request):
    try:
        return chats.update_room(_account(request), room_id, body.name, body.kb_ids)
    except chats.RoomError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.delete("/api/rooms/{room_id}")
def delete_room(room_id: int, request: Request):
    if not chats.delete_room(_account(request), room_id):
        return JSONResponse({"error": "找不到這個聊天室，可能已被刪除。"}, status_code=404)
    return {"ok": True}


# ---------- daily records of a chat room ----------

@app.get("/api/conversations")
def list_conversations(room: str, request: Request):
    if not chats.valid_room(_account(request), room):
        return JSONResponse({"error": "找不到這個聊天室。"}, status_code=404)
    return chats.list_conversations(_account(request), room)


@app.get("/api/conversations/{conversation_id}/messages")
def conversation_messages(conversation_id: int, request: Request):
    items = chats.get_messages(_account(request), conversation_id)
    if items is None:
        return JSONResponse({"error": "找不到這個對話，可能已被刪除。"}, status_code=404)
    return items


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, request: Request):
    if not chats.delete_conversation(_account(request), conversation_id):
        return JSONResponse({"error": "找不到這個對話，可能已被刪除。"}, status_code=404)
    return {"ok": True}


# ---------- Q&A API (streamed) ----------

class AskBody(BaseModel):
    room: str
    question: str = ""
    kb_ids: list[int] = []  # ignored: the chat room's own ticked KBs are searched
    spoken: bool = False    # voice chat: answer in a short conversational style


@app.post("/api/ask")
def ask(body: AskBody, request: Request):
    """Streams the answer as newline-delimited JSON events (see qa.py)."""
    try:
        turn = qa.prepare(_account(request), body.room, body.question, body.kb_ids, body.spoken)
    except qa.QuestionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    async def events():
        # Each step of the (blocking) answer generator runs in a worker thread, so every
        # progress event is sent the moment it is ready.
        steps = qa.stream(turn)
        done = object()
        while (event := await run_in_threadpool(next, steps, done)) is not done:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             # nosniff: otherwise the browser holds the first ~1 KB back to guess the type,
                             # and the first progress events arrive late.
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                                      "X-Content-Type-Options": "nosniff"})


# ---------- usage dashboard ----------

@app.get("/api/usage")
def usage_summary(request: Request, days: int = 14):
    summary = usage.summary(_account(request), days)
    kbs = knowledge.list_kbs(_account(request))
    summary["knowledge"] = {
        "kbs": len(kbs),
        "documents": sum(k["doc_count"] for k in kbs),
        "videos": sum(k["video_count"] for k in kbs),
    }
    summary["prices_note"] = "費用為依公開價格的估算值，實際金額以 OpenAI 帳單為準。"
    return summary


# ---------- text to speech (natural voice for the chatbot) ----------

class SpeechBody(BaseModel):
    text: str = ""


@app.post("/api/tts")
def text_to_speech(body: SpeechBody, request: Request):
    text = body.text.strip()[:1500]
    if not text:
        return JSONResponse({"error": "沒有要朗讀的內容。"}, status_code=400)
    meter = usage.Meter(_account(request))
    try:
        audio = llm.speech(text, meter)
    except llm.LLMError as exc:
        # The browser falls back to its built-in voice.
        return JSONResponse({"error": "AI 語音暫時無法使用。", "kind": exc.kind}, status_code=503)
    finally:
        meter.flush()
    return Response(content=audio, media_type="audio/mpeg")


# ---------- knowledge base overview ----------

@app.get("/api/kbs/{kb_id}/overview")
async def kb_overview(kb_id: int, request: Request, refresh: bool = False):
    account = _account(request)
    meter = usage.Meter(account)
    result = await run_in_threadpool(knowledge.kb_overview, account, kb_id, refresh, meter)
    meter.flush()
    if result is None:
        return JSONResponse({"error": "找不到這個資料庫，可能已被刪除。"}, status_code=404)
    return result


# ---------- chat history search ----------

@app.get("/api/chat-search")
def chat_search(q: str, request: Request):
    if len(q.strip()) > 100:
        return JSONResponse({"error": "搜尋文字太長。"}, status_code=400)
    return chats.search(_account(request), q)


# ---------- admin ----------

def _require_admin(request: Request) -> JSONResponse | None:
    me_ = accounts.get(_account(request))
    if not me_ or not me_["is_admin"]:
        return JSONResponse({"error": "只有管理員可以使用這個功能。"}, status_code=403)
    return None


@app.get("/api/admin/accounts")
def admin_accounts(request: Request, days: int = 30):
    if (denied := _require_admin(request)) is not None:
        return denied
    days = max(1, min(days, 90))
    result = []
    for acct in accounts.list_all():
        kbs = knowledge.list_kbs(acct["id"])
        use = usage.summary(acct["id"], days)
        result.append({**acct, "kbs": len(kbs),
                       "documents": sum(kb["doc_count"] for kb in kbs), "videos": sum(kb["video_count"] for kb in kbs),
                       "questions": use["questions"], "tokens": use["tokens"], "cost_usd": use["cost_usd"],
                       "is_me": acct["id"] == _account(request)})
    return {"days": days, "accounts": result, "prices_note": "費用為依公開價格的估算值，實際金額以 OpenAI 帳單為準。"}


class NewAccountBody(BaseModel):
    username: str = ""
    password: str = ""
    is_admin: bool = False


@app.post("/api/admin/accounts")
async def admin_create_account(body: NewAccountBody, request: Request):
    if (denied := _require_admin(request)) is not None:
        return denied
    try:
        return await run_in_threadpool(accounts.create, body.username, body.password, body.is_admin)
    except accounts.AccountError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


class AccountUpdateBody(BaseModel):
    password: str | None = None
    disabled: bool | None = None
    is_admin: bool | None = None


@app.patch("/api/admin/accounts/{account_id}")
async def admin_update_account(account_id: str, body: AccountUpdateBody, request: Request):
    if (denied := _require_admin(request)) is not None:
        return denied
    try:
        if body.password is not None:
            await run_in_threadpool(accounts.reset_password, account_id, body.password, _account(request))
        return accounts.update_flags(account_id, _account(request), body.disabled, body.is_admin)
    except accounts.AccountError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.delete("/api/admin/accounts/{account_id}")
async def admin_delete_account(account_id: str, request: Request):
    if (denied := _require_admin(request)) is not None:
        return denied
    try:
        await run_in_threadpool(accounts.delete, account_id, _account(request))
    except accounts.AccountError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:  # noqa: BLE001
        log.exception("刪除帳號失敗")
        return JSONResponse({"error": "刪除帳號失敗，請再試一次。"}, status_code=500)
    return {"ok": True}
