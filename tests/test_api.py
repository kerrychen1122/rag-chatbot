"""The HTTP API through FastAPI's TestClient: every endpoint group, happy path and error cases."""

import json

import pytest
from fastapi.testclient import TestClient

from app import accounts, chats, config, main

from .conftest import add_kb, add_text


def _ndjson(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line]


# ---------- login ----------

def test_login_logout_and_me(client):
    assert client.post("/api/login", json={"username": "", "password": ""}).status_code == 400
    assert client.post("/api/login", json={"username": "alice", "password": "nope"}).status_code == 401
    response = client.post("/api/login", json={"username": "alice", "password": "alice-pass-1"})
    assert response.json() == {"ok": True, "user": "alice"}
    me = client.get("/api/me").json()
    assert me["account"] == "acct2" and me["is_admin"] is False
    assert me["max_kbs"] == 3 and me["max_rooms"] == 4 and me["default_threshold"] == 0.4
    assert client.post("/api/logout").json() == {"ok": True}
    assert client.get("/api/me").status_code == 401


def test_pages(client, alice_client):
    assert client.get("/login").status_code == 200
    assert alice_client.get("/").status_code == 200
    login_page = alice_client.get("/login", follow_redirects=False)
    assert login_page.status_code == 303 and login_page.headers["location"] == "/"
    assert client.get("/static/app.js").headers["cache-control"] == "no-cache"


# ---------- knowledge bases & documents ----------

def test_kb_crud(alice_client):
    kb = alice_client.post("/api/kbs", json={"name": "勞基法"}).json()
    assert alice_client.post("/api/kbs", json={"name": ""}).status_code == 400
    assert alice_client.get("/api/kbs").json()[0]["name"] == "勞基法"
    assert alice_client.patch(f"/api/kbs/{kb['id']}", json={"threshold": 0.3}).json()["threshold"] == 0.3
    assert alice_client.patch(f"/api/kbs/{kb['id']}", json={"threshold": 3}).status_code == 400
    assert alice_client.patch("/api/kbs/999", json={"ai_fallback": False}).status_code == 404
    assert alice_client.delete(f"/api/kbs/{kb['id']}").json() == {"ok": True}
    assert alice_client.delete(f"/api/kbs/{kb['id']}").status_code == 404


def test_upload_open_and_delete_document(alice_client):
    kb = add_kb("acct2", "勞基法")
    upload = alice_client.post("/api/documents", data={"kb_id": str(kb["id"])},
                               files={"file": ("加班.txt", "加班費".encode(), "text/plain")})
    doc_id = upload.json()["id"]
    assert alice_client.get("/api/documents").json()[0]["file_name"] == "加班.txt"
    opened = alice_client.get(f"/api/documents/{doc_id}/file")
    assert opened.content == "加班費".encode()
    assert opened.headers["content-type"] == "text/plain; charset=utf-8"
    assert opened.headers["content-disposition"] == "inline; filename*=UTF-8''%E5%8A%A0%E7%8F%AD.txt"
    assert alice_client.delete(f"/api/documents/{doc_id}").json() == {"ok": True}
    assert alice_client.delete(f"/api/documents/{doc_id}").status_code == 404
    assert alice_client.get(f"/api/documents/{doc_id}/file").status_code == 404


def test_word_files_are_downloaded_not_shown(alice_client, monkeypatch):
    from app import knowledge

    monkeypatch.setattr(knowledge, "_extract_docx", lambda data: "內容")
    kb = add_kb("acct2", "勞基法")
    doc = knowledge.add_document("acct2", kb["id"], "規章.docx", b"PK-fake")
    opened = alice_client.get(f"/api/documents/{doc['id']}/file")
    assert opened.headers["content-disposition"].startswith("attachment;")


def test_upload_rejections(alice_client):
    kb = add_kb("acct2", "勞基法")
    bad_type = alice_client.post("/api/documents", data={"kb_id": str(kb["id"])},
                                 files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert bad_type.status_code == 400 and "只支援" in bad_type.json()["error"]
    no_kb = alice_client.post("/api/documents", data={"kb_id": "abc"}, files={"file": ("a.txt", b"x", "text/plain")})
    assert no_kb.status_code == 400


def test_upload_server_error_is_500(alice_client, monkeypatch):
    from app import knowledge

    def boom(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(knowledge, "add_document", boom)
    response = alice_client.post("/api/documents", data={"kb_id": "1"}, files={"file": ("a.txt", b"x", "text/plain")})
    assert response.status_code == 500 and "請再試一次" in response.json()["error"]


# ---------- videos ----------

def test_videos(alice_client, monkeypatch):
    from app import knowledge

    kb = add_kb("acct2", "心臟病")
    assert alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": "not a link"}).status_code == 400
    monkeypatch.setattr(knowledge, "add_video", lambda account, kb_id, url, meter: {"id": 1, "title": "講座"})
    assert alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": "x"}).json()["title"] == "講座"
    assert alice_client.get("/api/videos").json() == []
    assert alice_client.delete("/api/videos/1").status_code == 404


def test_video_transcript_upload(alice_client, admin_client):
    """What tools/import_video.py sends: stored like any video, only for the account's own KB."""
    kb = add_kb("acct2", "哺乳")
    body = {"kb_id": kb["id"], "url": "https://www.youtube.com/watch?v=lGk9YSKhf3M", "title": "橄欖球式",
            "language": "AI 逐字稿", "lines": [[0, "抱法說明"], [60, "注意事項"]]}
    video = alice_client.post("/api/videos/transcript", json=body).json()
    assert video["title"] == "橄欖球式" and video["chunks"] == 1
    assert [v["title"] for v in alice_client.get("/api/videos").json()] == ["橄欖球式"]
    assert alice_client.get("/api/videos").json()[0]["duration_seconds"] == 60  # last line, no duration sent
    other = add_kb("acct2", "其他")
    with_duration = alice_client.post("/api/videos/transcript", json={**body, "kb_id": other["id"], "duration": 51.4})
    assert with_duration.status_code == 200
    assert [v["duration_seconds"] for v in alice_client.get("/api/videos").json()] == [60, 51]
    duplicate = alice_client.post("/api/videos/transcript", json=body)
    assert duplicate.status_code == 400 and "已經在" in duplicate.json()["error"]
    assert admin_client.post("/api/videos/transcript", json=body).status_code == 400  # not their KB
    empty = alice_client.post("/api/videos/transcript", json={**body, "lines": []})
    assert empty.status_code == 400 and "逐字稿是空的" in empty.json()["error"]
    assert alice_client.post("/api/videos/transcript", json={**body, "lines": [["x", "y"]]}).status_code == 422


def test_transcription_cost_reaches_the_dashboard(alice_client):
    """The import tool reports the AI transcription it paid for; the dashboard counts it as 影片轉錄."""
    kb = add_kb("acct2", "哺乳")
    body = {"kb_id": kb["id"], "url": "lGk9YSKhf3M", "lines": [[0, "抱法說明"]],
            "transcription": {"model": "gpt-transcribe", "seconds": 600, "input_tokens": 10, "output_tokens": 5}}
    assert alice_client.post("/api/videos/transcript", json=body).status_code == 200
    # a duplicate is refused, but its transcription was already paid for: still counted
    assert alice_client.post("/api/videos/transcript", json=body).status_code == 400
    summary = alice_client.get("/api/usage").json()
    row = next(k for k in summary["by_kind"] if k["kind"] == "transcribe")
    assert row["label"] == "影片轉錄" and row["calls"] == 2
    assert row["cost"] == pytest.approx(2 * 10 * 0.0045)  # 10 minutes each at US$0.0045 a minute
    assert row["input_tokens"] == 20 and row["output_tokens"] == 10


def test_unknown_transcription_model_costs_nothing(alice_client):
    kb = add_kb("acct2", "哺乳")
    alice_client.post("/api/videos/transcript", json={
        "kb_id": kb["id"], "url": "lGk9YSKhf3M", "lines": [[0, "a"]],
        "transcription": {"model": "some-future-model", "seconds": 60}})
    row = next(k for k in alice_client.get("/api/usage").json()["by_kind"] if k["kind"] == "transcribe")
    assert row["calls"] == 1 and row["cost"] == 0


@pytest.mark.parametrize("transcription", [
    {"model": "gpt-transcribe", "seconds": 0},
    {"model": "gpt-transcribe", "seconds": 90_000},
    {"model": "", "seconds": 60},
    {"model": "gpt-transcribe", "seconds": 60, "input_tokens": -1},
])
def test_transcription_usage_is_validated(alice_client, transcription):
    kb = add_kb("acct2", "哺乳")
    response = alice_client.post("/api/videos/transcript", json={
        "kb_id": kb["id"], "url": "lGk9YSKhf3M", "lines": [[0, "a"]], "transcription": transcription})
    assert response.status_code == 422
    assert not any(k["kind"] == "transcribe" for k in alice_client.get("/api/usage").json()["by_kind"])


def test_read_video_transcript(alice_client, admin_client):
    kb = add_kb("acct2", "哺乳")
    video = alice_client.post("/api/videos/transcript", json={
        "kb_id": kb["id"], "url": "lGk9YSKhf3M", "title": "橄欖球式", "lines": [[0, "抱法說明"]]}).json()
    transcript = alice_client.get(f"/api/videos/{video['id']}/transcript").json()
    assert transcript["passages"] == [{"start": 0, "text": "抱法說明"}]
    assert admin_client.get(f"/api/videos/{video['id']}/transcript").status_code == 404  # someone else's video
    assert alice_client.get("/api/videos/999/transcript").status_code == 404


def test_video_transcript_upload_needs_login(client):
    assert client.post("/api/videos/transcript", json={"kb_id": 1, "lines": [[0, "a"]]}).status_code == 401


def test_video_transcript_unexpected_error(alice_client, monkeypatch):
    from app import knowledge

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(knowledge, "add_video", boom)
    response = alice_client.post("/api/videos/transcript", json={"kb_id": 1, "url": "x", "lines": [[0, "a"]]})
    assert response.status_code == 500 and "加入影片時發生錯誤" in response.json()["error"]


# ---------- chat rooms, records, search ----------

def test_rooms_limit_and_records(alice_client):
    kb = add_kb("acct2", "勞基法")
    rooms = [alice_client.post("/api/rooms", json={"name": f"房間{i}", "kb_ids": [kb["id"], 999]}).json()
             for i in range(4)]
    assert rooms[0]["kb_ids"] == [kb["id"]]  # a KB that is not hers is dropped
    fifth = alice_client.post("/api/rooms", json={"name": "第五間"})
    assert fifth.status_code == 400 and "最多 4 個聊天室" in fifth.json()["error"]
    assert alice_client.post("/api/rooms", json={"name": "房間0"}).status_code == 400  # name taken

    renamed = alice_client.patch(f"/api/rooms/{rooms[0]['id']}", json={"name": "改名", "kb_ids": []}).json()
    assert renamed["name"] == "改名" and renamed["kb_ids"] == []
    assert alice_client.patch("/api/rooms/999", json={"name": "x"}).status_code == 400

    conv = chats.today_conversation("acct2", rooms[1]["key"], [kb["id"]])
    chats.add_message(conv["id"], "user", "加班費 100% 怎麼算")
    assert alice_client.get("/api/conversations", params={"room": rooms[1]["key"]}).json()[0]["id"] == conv["id"]
    assert alice_client.get("/api/conversations", params={"room": "room:999"}).status_code == 404
    assert alice_client.get(f"/api/conversations/{conv['id']}/messages").json()[0]["content"] == "加班費 100% 怎麼算"

    found = alice_client.get("/api/chat-search", params={"q": "100%"}).json()
    assert len(found) == 1 and "100%" in found[0]["snippet"]
    assert len(alice_client.get("/api/chat-search", params={"q": "%"}).json()) == 1  # % is matched literally
    assert alice_client.get("/api/chat-search", params={"q": "_"}).json() == []  # not as "any one character"
    assert alice_client.get("/api/chat-search", params={"q": "x" * 101}).status_code == 400

    assert alice_client.delete(f"/api/conversations/{conv['id']}").json() == {"ok": True}
    assert alice_client.get(f"/api/conversations/{conv['id']}/messages").status_code == 404
    assert alice_client.delete(f"/api/conversations/{conv['id']}").status_code == 404
    assert alice_client.delete(f"/api/rooms/{rooms[1]['id']}").json() == {"ok": True}
    assert alice_client.delete(f"/api/rooms/{rooms[1]['id']}").status_code == 404


# ---------- asking ----------

def test_ask_streams_ndjson_events(alice_client, ai):
    kb = add_kb("acct2", "勞基法")
    add_text("acct2", kb["id"], "加班.txt", "加班費的計算方式")
    room = chats.create_room("acct2", "問答", [kb["id"]])
    response = alice_client.post("/api/ask", json={"room": room["key"], "question": "加班費怎麼算？"})
    assert response.headers["content-type"] == "application/x-ndjson"
    assert response.headers["x-content-type-options"] == "nosniff"
    events = _ndjson(response)
    assert events[0]["event"] == "start"
    done = next(e for e in events if e["event"] == "done")
    assert done["type"] == "kb" and done["sources"][0]["file_name"] == "加班.txt"


def test_ask_validation_is_400(alice_client):
    assert alice_client.post("/api/ask", json={"room": "room:1", "question": ""}).status_code == 400
    assert alice_client.post("/api/ask", json={"room": "room:1", "question": "hi"}).status_code == 400


# ---------- usage, speech, overview ----------

def test_usage_summary(alice_client, ai):
    kb = add_kb("acct2", "勞基法")
    add_text("acct2", kb["id"], "a.txt", "加班費")
    room = chats.create_room("acct2", "問答", [kb["id"]])
    alice_client.post("/api/ask", json={"room": room["key"], "question": "加班費"})
    summary = alice_client.get("/api/usage", params={"days": 7}).json()
    assert summary["questions"] == 1 and summary["answer_types"]["kb"] == 1
    assert summary["knowledge"] == {"kbs": 1, "documents": 1, "videos": 0}
    assert summary["tokens"] > 0 and len(summary["daily"]) == 7


def test_text_to_speech(alice_client, ai):
    assert alice_client.post("/api/tts", json={"text": "  "}).status_code == 400
    audio = alice_client.post("/api/tts", json={"text": "你好"})
    assert audio.headers["content-type"] == "audio/mpeg" and audio.content == b"ID3fake-mp3"


def test_text_to_speech_without_ai_is_503(alice_client):
    response = alice_client.post("/api/tts", json={"text": "你好"})
    assert response.status_code == 503 and response.json()["kind"] == "unavailable"


def test_kb_overview_endpoint(alice_client, ai):
    kb = add_kb("acct2", "勞基法")
    assert alice_client.get(f"/api/kbs/{kb['id']}/overview").json()["status"] == "empty"
    assert alice_client.get("/api/kbs/999/overview").status_code == 404


# ---------- admin ----------

def test_admin_manages_accounts(admin_client):
    listing = admin_client.get("/api/admin/accounts", params={"days": 500}).json()
    assert listing["days"] == 90
    assert {a["username"] for a in listing["accounts"]} == {"admin", "alice"}
    assert next(a for a in listing["accounts"] if a["id"] == "acct1")["is_me"] is True

    bob = admin_client.post("/api/admin/accounts", json={"username": "bob", "password": "bob-pass-1"}).json()
    assert admin_client.post("/api/admin/accounts", json={"username": "bob", "password": "x"}).status_code == 400
    assert admin_client.patch(f"/api/admin/accounts/{bob['id']}", json={"disabled": True}).json()["disabled"] is True
    assert admin_client.patch(f"/api/admin/accounts/{bob['id']}", json={"password": "new-pass-1"}).status_code == 200
    assert admin_client.patch("/api/admin/accounts/acct1", json={"disabled": True}).status_code == 400
    assert admin_client.delete("/api/admin/accounts/acct1").status_code == 400
    assert admin_client.delete(f"/api/admin/accounts/{bob['id']}").json() == {"ok": True}
    assert accounts.get(bob["id"]) is None


def test_admin_delete_unexpected_error_is_500(admin_client, monkeypatch):
    def boom(*args):
        raise RuntimeError("db down")

    monkeypatch.setattr(accounts, "delete", boom)
    assert admin_client.delete("/api/admin/accounts/acct2").status_code == 500


# ---------- request ids ----------

def test_every_response_has_a_request_id(client):
    generated = client.get("/login")
    assert generated.headers["x-request-id"].startswith("req_")
    assert client.get("/login", headers={"X-Request-ID": "abc-123_XYZ"}).headers["x-request-id"] == "abc-123_XYZ"
    unsafe = client.get("/login", headers={"X-Request-ID": "bad id\nInjected: 1"})
    assert unsafe.headers["x-request-id"].startswith("req_")  # an unsafe incoming id is replaced


def test_version_header_only_when_configured(client, monkeypatch):
    assert "x-app-version" not in client.get("/login").headers
    monkeypatch.setattr(config, "APP_VERSION", "af00686")
    assert client.get("/login").headers["x-app-version"] == "af00686"


def test_unexpected_error_returns_json_500_with_request_id(alice_client, monkeypatch):
    from app import knowledge

    def boom(account):
        raise RuntimeError("bug")

    monkeypatch.setattr(knowledge, "list_kbs", boom)
    # A client that reports server errors as responses instead of re-raising them.
    c = TestClient(main.app, raise_server_exceptions=False, cookies=alice_client.cookies)
    response = c.get("/api/kbs")
    assert response.status_code == 500
    body = response.json()
    assert body["request_id"] == response.headers["x-request-id"]
    assert body["request_id"] in body["error"]


def test_startup_hook_initialises_everything(monkeypatch):
    calls = []
    monkeypatch.setattr(main.knowledge, "backfill_embeddings", lambda: calls.append("backfill") or 0)
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test-not-real")
    main._startup()
    main._backfill()
    assert "backfill" in calls


def test_the_upload_form_allows_what_the_server_accepts():
    """The browser checks the file type before uploading: it must allow every type the server takes
    (it once refused photos the server reads)."""
    import re

    from app import config

    script = (config.BASE_DIR / "static" / "app.js").read_text(encoding="utf-8")
    listed = re.search(r"const UPLOAD_TYPES = \[([^\]]*)\]", script).group(1)
    assert set(re.findall(r'"(\.[a-z]+)"', listed)) == config.ALLOWED_EXTENSIONS
    picker = (config.BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")
    accept = re.search(r'id="upload-file" type="file" accept="([^"]*)"', picker).group(1)
    assert set(accept.split(",")) == config.ALLOWED_EXTENSIONS
