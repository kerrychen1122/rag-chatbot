"""Knowledge bases per account: create/delete KBs, document import, chunking, search.

Storage goes through SQLAlchemy, so the same code runs on the local SQLite file
(default) or a real / cloud database: set DATABASE_URL, e.g.
postgresql+psycopg://user:pass@host:5432/dbname. Every function takes the
logged-in account id, and every query is limited to that account's data.

Relevance is computed locally: share of the question's key terms found in a
passage, with character n-gram TF-IDF breaking ties (no external service).
"""

from __future__ import annotations

import io
import logging
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from pypdf import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import (
    Column, Float, ForeignKey, Integer, LargeBinary, MetaData, String, Table, Text, UniqueConstraint,
    create_engine, delete, func, inspect, select, text, update,
)

from . import config, llm, youtube

log = logging.getLogger("knowledge")

CHUNK_SIZE = 500
CHUNK_OVERLAP = 100

metadata = MetaData()

knowledge_bases = Table(
    "knowledge_bases", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("account_id", String(64), nullable=False, index=True),
    Column("name", String(100), nullable=False),
    Column("created_at", String(40), nullable=False),
    # Per-KB settings: relevance threshold (NULL = the RELEVANCE_THRESHOLD default)
    # and whether the AI may answer when this KB has no relevant content (1 = yes).
    Column("threshold", Float),
    Column("ai_fallback", Integer, nullable=False, server_default="1"),
    Column("overview", Text),                 # JSON: AI summary + suggested questions
    Column("overview_key", String(200)),      # which documents/videos the overview was made from
    UniqueConstraint("account_id", "name"),
)

documents = Table(
    "documents", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("kb_id", Integer, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("file_name", String(255), nullable=False),
    Column("file_type", String(10), nullable=False),
    Column("size_bytes", Integer, nullable=False),
    Column("page_count", Integer),
    Column("pages_without_text", Text),
    Column("uploaded_at", String(40), nullable=False),
    Column("content", LargeBinary),  # the original file, so it can be opened again (NULL for older uploads)
    UniqueConstraint("kb_id", "file_name"),
)

chunks = Table(
    "chunks", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("document_id", Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("kb_id", Integer, nullable=False, index=True),
    Column("text", Text, nullable=False),
    Column("page_number", Integer),
    Column("embedding", LargeBinary),  # float32 vector for semantic search (NULL until computed)
)

videos = Table(
    "videos", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("kb_id", Integer, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("video_id", String(20), nullable=False),  # YouTube id
    Column("title", String(300), nullable=False),
    Column("language", String(100)),
    Column("duration_seconds", Integer),
    Column("added_at", String(40), nullable=False),
    UniqueConstraint("kb_id", "video_id"),
)

video_chunks = Table(
    "video_chunks", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("video_row_id", Integer, ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("kb_id", Integer, nullable=False, index=True),
    Column("text", Text, nullable=False),
    Column("start_seconds", Float, nullable=False),
    Column("embedding", LargeBinary),
)

# Videos waiting for the user's own computer to read or transcribe them (see videojobs.py).
video_jobs = Table(
    "video_jobs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("account_id", String(64), nullable=False, index=True),
    Column("kb_id", Integer, ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("video_id", String(20), nullable=False),
    Column("status", String(10), nullable=False, index=True),  # queued / working / failed
    Column("error", String(500)),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("created_at", String(40), nullable=False),
    Column("claimed_at", Integer),  # unix seconds, to find jobs whose worker stopped
)

_engine = None
_lock = threading.Lock()  # SQLite allows one writer at a time


class UploadError(Exception):
    """A user-facing reason why a request was rejected."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def engine():
    global _engine
    if _engine is None:
        url = config.DATABASE_URL
        # Neon / Render / Supabase hand out "postgres://" or "postgresql://" URLs: use the psycopg (v3) driver
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                url = "postgresql+psycopg://" + url[len(prefix):]
        kwargs = {"pool_pre_ping": True}
        if url.startswith("sqlite"):
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(url, **kwargs)
    return _engine


def init_db() -> None:
    metadata.create_all(engine())
    _add_missing_columns()
    _migrate_legacy()


def _add_missing_columns() -> None:
    """create_all() never changes existing tables: add columns introduced after the database was created."""
    insp = inspect(engine())
    with _lock, engine().begin() as conn:
        for table in (knowledge_bases, documents, chunks, video_chunks):
            have = {c["name"] for c in insp.get_columns(table.name)}
            for column in table.columns:
                if column.name in have:
                    continue
                ddl = f"ALTER TABLE {table.name} ADD COLUMN {column.name} {column.type.compile(conn.dialect)}"
                if column.server_default is not None:
                    ddl += f" NOT NULL DEFAULT {column.server_default.arg}"
                conn.execute(text(ddl))
                log.info("已新增欄位 %s.%s", table.name, column.name)


def _migrate_legacy() -> None:
    """Move the single-account data (data/knowledge.db) into the first account, once."""
    legacy = config.LEGACY_DB_PATH
    if not legacy.exists() or not config.ACCOUNTS:
        return
    account_id = config.ACCOUNTS[0]["id"]
    old = sqlite3.connect(legacy)
    old.row_factory = sqlite3.Row
    try:
        with _lock, engine().begin() as conn:
            kb_map = {}
            for legacy_id, name in config.LEGACY_KB_NAMES.items():
                existing = conn.execute(select(knowledge_bases.c.id).where(
                    knowledge_bases.c.account_id == account_id, knowledge_bases.c.name == name)).scalar()
                kb_map[legacy_id] = existing or conn.execute(knowledge_bases.insert().values(
                    account_id=account_id, name=name, created_at=_now())).inserted_primary_key[0]
            for doc in old.execute("SELECT * FROM documents"):
                kb_id = kb_map.get(doc["kb_id"])
                if kb_id is None:
                    continue
                conn.execute(delete(documents).where(  # same name already there: keep the newest copy
                    documents.c.kb_id == kb_id, documents.c.file_name == doc["file_name"]))
                new_id = conn.execute(documents.insert().values(
                    kb_id=kb_id, file_name=doc["file_name"], file_type=doc["file_type"],
                    size_bytes=doc["size_bytes"], page_count=doc["page_count"],
                    pages_without_text=doc["pages_without_text"], uploaded_at=doc["uploaded_at"],
                )).inserted_primary_key[0]
                rows = [{"document_id": new_id, "kb_id": kb_id, "text": c["text"], "page_number": c["page_number"]}
                        for c in old.execute("SELECT text, page_number FROM chunks WHERE document_id = ?", (doc["id"],))]
                if rows:
                    conn.execute(chunks.insert(), rows)
    finally:
        old.close()
    legacy.rename(legacy.with_suffix(".db.migrated"))
    log.info("舊資料已搬到帳號 %s", account_id)


# ---------- knowledge bases ----------

def _owned_kb(conn, account_id: str, kb_id) -> dict | None:
    try:
        kb_id = int(kb_id)
    except (TypeError, ValueError):
        return None
    row = conn.execute(select(knowledge_bases).where(
        knowledge_bases.c.id == kb_id, knowledge_bases.c.account_id == account_id)).mappings().first()
    return dict(row) if row else None


def _kb_view(row, doc_count: int = 0, video_count: int = 0) -> dict:
    threshold = row["threshold"]
    return {
        "id": row["id"],
        "name": row["name"],
        "doc_count": doc_count,
        "video_count": video_count,
        "count": doc_count + video_count,
        "threshold": config.RELEVANCE_THRESHOLD if threshold is None else float(threshold),
        "ai_fallback": bool(row["ai_fallback"]),
    }


def list_kbs(account_id: str) -> list[dict]:
    """The account's KBs with their document / video counts and settings."""
    with engine().connect() as conn:
        rows = conn.execute(select(knowledge_bases).where(knowledge_bases.c.account_id == account_id)
                            .order_by(knowledge_bases.c.id)).mappings().all()
        ids = [r["id"] for r in rows]
        doc_counts = dict(conn.execute(select(documents.c.kb_id, func.count())
                                       .where(documents.c.kb_id.in_(ids)).group_by(documents.c.kb_id)).all())
        video_counts = dict(conn.execute(select(videos.c.kb_id, func.count())
                                         .where(videos.c.kb_id.in_(ids)).group_by(videos.c.kb_id)).all())
    return [_kb_view(r, doc_counts.get(r["id"], 0), video_counts.get(r["id"], 0)) for r in rows]


def update_kb_settings(account_id: str, kb_id, threshold=None, ai_fallback=None) -> dict | None:
    """Change a KB's relevance threshold (0~1) and/or AI-fallback switch. None = leave unchanged."""
    values = {}
    if threshold is not None:
        try:
            threshold = float(threshold)
        except (TypeError, ValueError):
            raise UploadError("相關度門檻必須是 0 到 1 之間的數字。")
        if not 0.0 <= threshold <= 1.0:
            raise UploadError("相關度門檻必須是 0 到 1 之間的數字。")
        values["threshold"] = round(threshold, 2)
    if ai_fallback is not None:
        values["ai_fallback"] = 1 if ai_fallback else 0
    with _lock, engine().begin() as conn:
        kb = _owned_kb(conn, account_id, kb_id)
        if not kb:
            return None
        if values:
            conn.execute(update(knowledge_bases).where(knowledge_bases.c.id == kb["id"]).values(**values))
    return next((k for k in list_kbs(account_id) if k["id"] == kb["id"]), None)


def create_kb(account_id: str, name: str) -> dict:
    name = " ".join((name or "").split())
    if not name:
        raise UploadError("請輸入資料庫名稱。")
    if len(name) > config.MAX_KB_NAME_LENGTH:
        raise UploadError(f"資料庫名稱最多 {config.MAX_KB_NAME_LENGTH} 個字。")
    with _lock, engine().begin() as conn:
        names = conn.execute(select(knowledge_bases.c.name).where(
            knowledge_bases.c.account_id == account_id)).scalars().all()
        if name.casefold() in {n.casefold() for n in names}:
            raise UploadError(f"已經有名為「{name}」的資料庫了，請換一個名稱。")
        if len(names) >= config.MAX_KBS_PER_ACCOUNT:
            raise UploadError(f"每個帳號最多只能建立 {config.MAX_KBS_PER_ACCOUNT} 個資料庫，請先刪除不需要的資料庫。")
        kb_id = conn.execute(knowledge_bases.insert().values(
            account_id=account_id, name=name, created_at=_now(), ai_fallback=1)).inserted_primary_key[0]
        row = conn.execute(select(knowledge_bases).where(knowledge_bases.c.id == kb_id)).mappings().first()
    return _kb_view(row)


def delete_kb(account_id: str, kb_id) -> bool:
    """Delete a KB with all its documents, videos and passages (only if it belongs to the account)."""
    with _lock, engine().begin() as conn:
        kb = _owned_kb(conn, account_id, kb_id)
        if not kb:
            return False
        conn.execute(delete(chunks).where(chunks.c.kb_id == kb["id"]))
        conn.execute(delete(documents).where(documents.c.kb_id == kb["id"]))
        conn.execute(delete(video_chunks).where(video_chunks.c.kb_id == kb["id"]))
        conn.execute(delete(videos).where(videos.c.kb_id == kb["id"]))
        conn.execute(delete(video_jobs).where(video_jobs.c.kb_id == kb["id"]))
        conn.execute(delete(knowledge_bases).where(knowledge_bases.c.id == kb["id"]))
    return True


# ---------- text extraction ----------

def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp950", "big5", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _extract_docx(data: bytes) -> str:
    import docx  # python-docx

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise UploadError("無法讀取這個 Word 檔，檔案可能已損毀，或不是 .docx 格式（舊版 .doc 請先另存為 .docx）。") from exc
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:  # tables: one line per row, cells separated by ｜
        for row in table.rows:
            cells = list(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip()))
            if cells:
                parts.append("｜".join(cells))
    return "\n".join(parts)


def _extract(file_type: str, data: bytes, meter=None) -> tuple[list[tuple[int | None, str]], int | None, list[int]]:
    """Return ([(page_number, text)], page_count, pages_without_text)."""
    if file_type in config.IMAGE_EXTENSIONS:
        if not llm.available():
            raise UploadError("讀取照片需要 AI 服務，請先在 .env 設定 OPENAI_API_KEY。")
        try:
            text = llm.describe_image(data, file_type, meter).strip()
        except llm.LLMError as exc:
            raise UploadError("AI 無法讀取這張照片，請稍後再試，或確認檔案是正常的 JPG／PNG／WEBP 圖片。") from exc
        return [(None, text)], None, []

    if file_type == ".docx":
        text = _extract_docx(data).strip()
        if not text:
            raise UploadError("這個 Word 檔沒有可擷取的文字，無法加入資料庫。")
        return [(None, text)], None, []

    if file_type == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            pages = []
            empty = []
            for index, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").strip()
                if text:
                    pages.append((index, text))
                else:
                    empty.append(index)
        except Exception as exc:  # corrupted / encrypted PDF
            raise UploadError("無法讀取這個 PDF 檔，檔案可能已損毀或加密。") from exc
        if not pages:
            raise UploadError("這個 PDF 沒有可擷取的文字（可能是掃描圖片），無法加入資料庫。")
        return pages, len(reader.pages), empty

    text = _decode_text(data).strip()
    if not text:
        raise UploadError("檔案內容是空的，無法加入資料庫。")
    return [(None, text)], None, []


def _clean(text: str) -> str:
    """Join valid surrogate pairs and drop lone surrogates / NULs (PDFs often contain broken emoji)."""
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "ignore")
    return text.replace("\x00", "")


def _split(text: str) -> list[str]:
    text = " ".join(_clean(text).split())
    if len(text) <= CHUNK_SIZE:
        return [text]
    result = []
    start = 0
    while start < len(text):
        result.append(text[start:start + CHUNK_SIZE])
        if start + CHUNK_SIZE >= len(text):
            break
        start += CHUNK_SIZE - CHUNK_OVERLAP
    return result


# ---------- query terms ----------

# Question filler words that say nothing about the topic.
_FILLERS = [
    "請問", "為什麼", "什麼是", "什麼", "哪一些", "哪些", "哪寫", "哪裡", "有哪", "如何", "怎麼樣", "怎麼",
    "怎樣", "是否", "有沒有", "可以", "能不能", "要不要", "多少", "告訴我", "介紹", "一下", "的", "嗎", "呢",
    "吧", "啊", "了", "是", "有", "和", "與", "及", "或", "我", "你",
    "what", "how", "why", "which", "is", "are", "the", "a", "an", "of", "to", "do", "does",
]
_FILLERS.sort(key=len, reverse=True)


def _query_terms(query: str) -> list[str]:
    """Key terms of a question: English words, and character bigrams of CJK runs."""
    text = _clean(query).lower()
    for filler in _FILLERS:
        if not filler.isascii():
            text = text.replace(filler, " ")
    terms: list[str] = []
    for run in re.findall(r"[a-z0-9]+|[一-鿿㐀-䶿]+", text):
        if run.isascii():
            if run not in _FILLERS and len(run) > 1:
                terms.append(run)
        elif len(run) == 1:
            terms.append(run)
        else:
            terms.extend(run[i:i + 2] for i in range(len(run) - 1))
    return list(dict.fromkeys(terms))


# ---------- documents ----------

def _embed_or_none(texts: list[str], meter=None) -> list[bytes | None]:
    """float32 vectors as bytes, or None for all if the AI is unavailable (keyword search still works)."""
    if not texts or not llm.available():
        return [None] * len(texts)
    try:
        return [np.asarray(v, dtype=np.float32).tobytes() for v in llm.embed(texts, meter)]
    except llm.LLMError:
        log.warning("embedding failed; passages stored without semantic vectors")
        return [None] * len(texts)


def add_document(account_id: str, kb_id, file_name: str, data: bytes, meter=None) -> dict:
    """Validate, extract, chunk and store a document. Same name in the same KB replaces it."""
    file_name = Path(file_name or "").name
    if len(file_name) > 255:  # the column holds 255 characters: keep the extension
        suffix = Path(file_name).suffix[:20]
        file_name = file_name[:255 - len(suffix)] + suffix
    if not file_name:
        raise UploadError("請選擇檔案。")
    file_type = Path(file_name).suffix.lower()
    if file_type not in config.ALLOWED_EXTENSIONS:
        raise UploadError("只支援 PDF、Word（.docx）、TXT、MD 檔案，以及 JPG、PNG、WEBP 照片。")
    if len(data) == 0:
        raise UploadError("檔案內容是空的，無法加入資料庫。")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise UploadError("檔案超過 20 MB 上限。")
    with engine().connect() as conn:  # check ownership before spending on AI extraction
        if not _owned_kb(conn, account_id, kb_id):
            raise UploadError("資料庫不存在。")

    pages, page_count, empty_pages = _extract(file_type, data, meter)
    rows = [(page, chunk) for page, text in pages for chunk in _split(text)]
    vectors = _embed_or_none([chunk for _, chunk in rows], meter)

    with _lock, engine().begin() as conn:  # one transaction: old version kept if anything fails
        kb = _owned_kb(conn, account_id, kb_id)
        if not kb:
            raise UploadError("資料庫不存在。")
        existing = conn.execute(select(documents.c.id).where(
            documents.c.kb_id == kb["id"], documents.c.file_name == file_name)).scalar()
        replaced = existing is not None
        if replaced:
            conn.execute(delete(chunks).where(chunks.c.document_id == existing))
            conn.execute(delete(documents).where(documents.c.id == existing))
        document_id = conn.execute(documents.insert().values(
            kb_id=kb["id"], file_name=file_name, file_type=file_type, size_bytes=len(data),
            page_count=page_count, pages_without_text=",".join(map(str, empty_pages)), uploaded_at=_now(),
            content=data,
        )).inserted_primary_key[0]
        conn.execute(chunks.insert(), [
            {"document_id": document_id, "kb_id": kb["id"], "text": chunk, "page_number": page, "embedding": vec}
            for (page, chunk), vec in zip(rows, vectors)
        ])

    return {
        "id": document_id,
        "kb_id": kb["id"],
        "file_name": file_name,
        "replaced": replaced,
        "chunks": len(rows),
        "pages_without_text": empty_pages,
    }


def list_documents(account_id: str) -> list[dict]:
    columns = [c for c in documents.c if c.name != "content"]  # never send file bytes in the list
    with engine().connect() as conn:
        rows = conn.execute(
            select(*columns, documents.c.content.isnot(None).label("has_file"),
                   knowledge_bases.c.name.label("kb_name"))
            .join(knowledge_bases, knowledge_bases.c.id == documents.c.kb_id)
            .where(knowledge_bases.c.account_id == account_id)
            .order_by(documents.c.kb_id, documents.c.file_name)
        ).mappings().all()
    return [{**row, "has_file": bool(row["has_file"])} for row in rows]


def get_document_file(account_id: str, document_id: int) -> dict | None:
    """The stored original file of one of the account's documents, or None."""
    with engine().connect() as conn:
        row = conn.execute(
            select(documents.c.file_name, documents.c.file_type, documents.c.content)
            .join(knowledge_bases, knowledge_bases.c.id == documents.c.kb_id)
            .where(documents.c.id == document_id, knowledge_bases.c.account_id == account_id)
        ).mappings().first()
    return dict(row) if row and row["content"] is not None else None


def delete_document(account_id: str, document_id: int) -> bool:
    with _lock, engine().begin() as conn:
        owned = conn.execute(
            select(documents.c.id).join(knowledge_bases, knowledge_bases.c.id == documents.c.kb_id)
            .where(documents.c.id == document_id, knowledge_bases.c.account_id == account_id)
        ).scalar()
        if owned is None:
            return False
        conn.execute(delete(chunks).where(chunks.c.document_id == document_id))
        conn.execute(delete(documents).where(documents.c.id == document_id))
    return True


# ---------- YouTube videos ----------

def _split_transcript(lines: list[tuple[float, str]]) -> list[tuple[float, str]]:
    """Group subtitle lines into ~CHUNK_SIZE passages; each keeps the time its first line starts.
    The last line of a passage is repeated at the start of the next one, so sentences are not cut."""
    passages = []
    current: list[tuple[float, str]] = []
    for line in lines:
        current.append(line)
        if sum(len(t) + 1 for _, t in current) >= CHUNK_SIZE:
            passages.append((current[0][0], _clean(" ".join(t for _, t in current))))
            current = [current[-1]]
    if current and (not passages or len(current) > 1):
        passages.append((current[0][0], _clean(" ".join(t for _, t in current))))
    return passages


MAX_TRANSCRIPT_LINES = 20_000
MAX_TRANSCRIPT_CHARS = 600_000  # about 10 hours of speech
MAX_LINE_CHARS = 2_000


def _check_transcript(language: str, lines) -> tuple[str, list[tuple[float, str]]]:
    """Validate a transcript sent by the import tool (tools/import_video.py): it is user input."""
    language = " ".join(str(language or "").split())[:50] or "逐字稿"
    clean: list[tuple[float, str]] = []
    for start, text_ in lines or []:
        text_ = " ".join(str(text_ or "").split())
        if not text_:
            continue
        if len(text_) > MAX_LINE_CHARS:
            raise UploadError(f"逐字稿每一行最多 {MAX_LINE_CHARS} 字。")
        try:
            start = float(start)
        except (TypeError, ValueError):
            raise UploadError("逐字稿的時間格式不正確。") from None
        if not (0 <= start < 7 * 24 * 3600):  # also rejects NaN
            raise UploadError("逐字稿的時間格式不正確。")
        clean.append((start, text_))
    if not clean:
        raise UploadError("逐字稿是空的，無法加入資料庫。")
    if len(clean) > MAX_TRANSCRIPT_LINES or sum(len(t) for _, t in clean) > MAX_TRANSCRIPT_CHARS:
        raise UploadError("逐字稿太長，無法加入資料庫。")
    clean.sort(key=lambda line: line[0])
    return language, clean


def add_video(account_id: str, kb_id, url: str, meter=None, transcript=None, title: str | None = None,
              duration: float | None = None) -> dict:
    """Store a YouTube video's subtitles as searchable passages of the KB.

    Normally the server reads the subtitles itself. YouTube blocks most cloud servers, so the import tool
    can read them (or transcribe the audio) on the user's own computer and send them as `transcript`:
    (language, [(start_seconds, text)])."""
    video_id = youtube.parse_video_id(url)
    if transcript is not None:
        transcript = _check_transcript(*transcript)
    with engine().connect() as conn:  # cheap checks first, before contacting YouTube
        kb = _owned_kb(conn, account_id, kb_id)
        if not kb:
            raise UploadError("資料庫不存在。")
        existing = conn.execute(select(videos.c.title).where(
            videos.c.kb_id == kb["id"], videos.c.video_id == video_id)).scalar()
        if existing:
            raise UploadError(f"這部影片（{existing}）已經在「{kb['name']}」裡了。")
        count = conn.execute(select(func.count()).select_from(videos).where(videos.c.kb_id == kb["id"])).scalar()
        if count >= config.MAX_VIDEOS_PER_KB:
            raise UploadError(f"每個資料庫最多 {config.MAX_VIDEOS_PER_KB} 部影片，請先刪除不需要的影片。")

    if transcript is not None:
        language, lines = transcript
    else:
        try:
            language, lines = youtube.fetch_transcript(video_id)
        except youtube.VideoError as exc:
            raise UploadError(str(exc)) from exc
    title = (" ".join((title or "").split()) or youtube.fetch_title(video_id) or f"YouTube 影片 {video_id}")[:300]
    passages = _split_transcript(lines)
    vectors = _embed_or_none([t for _, t in passages], meter)
    last_line = int(lines[-1][0]) if lines else 0
    duration = int(duration) if duration and 0 < duration < 7 * 24 * 3600 else (last_line or None)

    with _lock, engine().begin() as conn:
        if not _owned_kb(conn, account_id, kb["id"]):  # deleted while the subtitles were downloading
            raise UploadError("資料庫不存在。")
        if conn.execute(select(videos.c.id).where(videos.c.kb_id == kb["id"], videos.c.video_id == video_id)).scalar():
            raise UploadError(f"這部影片（{title}）已經在「{kb['name']}」裡了。")
        row_id = conn.execute(videos.insert().values(
            kb_id=kb["id"], video_id=video_id, title=title, language=language,
            duration_seconds=duration, added_at=_now(),
        )).inserted_primary_key[0]
        conn.execute(video_chunks.insert(), [
            {"video_row_id": row_id, "kb_id": kb["id"], "text": text_, "start_seconds": start, "embedding": vec}
            for (start, text_), vec in zip(passages, vectors)
        ])
    return {"id": row_id, "kb_id": kb["id"], "video_id": video_id, "title": title,
            "language": language, "chunks": len(passages), "url": youtube.watch_url(video_id)}


def list_videos(account_id: str) -> list[dict]:
    with engine().connect() as conn:
        rows = conn.execute(
            select(videos, knowledge_bases.c.name.label("kb_name"))
            .join(knowledge_bases, knowledge_bases.c.id == videos.c.kb_id)
            .where(knowledge_bases.c.account_id == account_id)
            .order_by(videos.c.kb_id, videos.c.id)
        ).mappings().all()
    return [{**row, "url": youtube.watch_url(row["video_id"])} for row in rows]


def _drop_overlap(previous: str, text_: str) -> str:
    """A passage starts with the last subtitle line of the one before (see _split_transcript): cut it off so
    the transcript reads once. Only a whole line is cut: the overlap ends where the next line starts (a space)."""
    for size in range(min(len(previous), len(text_)), 0, -1):
        head = text_[:size]
        if (size == len(text_) or text_[size] == " ") and previous.endswith(head) \
                and (size == len(previous) or previous[-size - 1] == " "):
            return text_[size:].strip()
    return text_


def video_transcript(account_id: str, row_id: int) -> dict | None:
    """The video's whole transcript as stored, in time order: [{start, text}], each passage once."""
    with engine().connect() as conn:
        video = conn.execute(
            select(videos).join(knowledge_bases, knowledge_bases.c.id == videos.c.kb_id)
            .where(videos.c.id == row_id, knowledge_bases.c.account_id == account_id)
        ).mappings().first()
        if video is None:
            return None
        rows = conn.execute(
            select(video_chunks.c.start_seconds, video_chunks.c.text)
            .where(video_chunks.c.video_row_id == row_id).order_by(video_chunks.c.id)
        ).all()
    passages, previous = [], ""
    for start, text_ in rows:
        rest = _drop_overlap(previous, text_)
        previous = text_
        if rest:
            passages.append({"start": int(start), "text": rest})
    return {"id": video["id"], "title": video["title"], "language": video["language"],
            "url": youtube.watch_url(video["video_id"]), "passages": passages}


def delete_video(account_id: str, row_id: int) -> bool:
    with _lock, engine().begin() as conn:
        owned = conn.execute(
            select(videos.c.id).join(knowledge_bases, knowledge_bases.c.id == videos.c.kb_id)
            .where(videos.c.id == row_id, knowledge_bases.c.account_id == account_id)
        ).scalar()
        if owned is None:
            return False
        conn.execute(delete(video_chunks).where(video_chunks.c.video_row_id == row_id))
        conn.execute(delete(videos).where(videos.c.id == row_id))
    return True


# ---------- semantic vectors ----------

def backfill_embeddings() -> int:
    """Compute vectors for passages stored before semantic search existed (runs once in the background)."""
    if not llm.available():
        return 0
    done = 0
    for table in (chunks, video_chunks):
        while True:
            with engine().connect() as conn:
                rows = conn.execute(select(table.c.id, table.c.text).where(table.c.embedding.is_(None))
                                    .limit(100)).all()
            if not rows:
                break
            try:
                vectors = llm.embed([r.text for r in rows])
            except llm.LLMError:
                log.warning("semantic vectors for older passages could not be computed now")
                return done
            with _lock, engine().begin() as conn:
                for r, v in zip(rows, vectors):
                    conn.execute(update(table).where(table.c.id == r.id)
                                 .values(embedding=np.asarray(v, dtype=np.float32).tobytes()))
            done += len(rows)
    if done:
        log.info("已為 %d 個舊段落建立語意向量", done)
    return done


_query_cache: dict[str, np.ndarray] = {}


def _query_vector(query: str, meter=None) -> np.ndarray | None:
    if not llm.available():
        return None
    if query not in _query_cache:
        try:
            vector = np.asarray(llm.embed([query], meter)[0], dtype=np.float32)
        except llm.LLMError:
            return None
        if len(_query_cache) > 500:
            _query_cache.clear()
        _query_cache[query] = vector / (np.linalg.norm(vector) or 1.0)
    return _query_cache[query]


def _semantic_score(cosine: float) -> float:
    """Map cosine similarity to 0~1 (SEMANTIC_LOW or below = unrelated, SEMANTIC_HIGH or above = full match)."""
    span = max(config.SEMANTIC_HIGH - config.SEMANTIC_LOW, 1e-6)
    return float(min(1.0, max(0.0, (cosine - config.SEMANTIC_LOW) / span)))


# ---------- search ----------

def search(account_id: str, kb_ids: list, query: str, top_k: int = 4, meter=None) -> tuple[list[dict], list[str]]:
    """Hybrid search over the documents and videos of the given KBs of this account.

    Relevance (0~1) = KEYWORD_WEIGHT x keyword coverage + (1 - KEYWORD_WEIGHT) x semantic similarity,
    so a passage that says the same thing in other words ("胸悶" for "胸口痛") is still found.
    Passages without a vector (no AI key) use keyword coverage only.
    Returns (passages sorted by score, names of KBs that have no documents or videos)."""
    with engine().connect() as conn:
        owned = {kb["id"]: kb["name"] for kb in
                 (_owned_kb(conn, account_id, k) for k in kb_ids) if kb}
        rows = []
        if owned:
            rows += [{**r, "kind": "document"} for r in conn.execute(
                select(chunks.c.text, chunks.c.page_number, chunks.c.kb_id, chunks.c.embedding,
                       documents.c.id.label("document_id"), documents.c.file_name, documents.c.file_type)
                .join(documents, documents.c.id == chunks.c.document_id)
                .where(chunks.c.kb_id.in_(list(owned)))
            ).mappings().all()]
            rows += [{**r, "kind": "video", "page_number": None} for r in conn.execute(
                select(video_chunks.c.text, video_chunks.c.kb_id, video_chunks.c.start_seconds,
                       video_chunks.c.embedding, videos.c.video_id, videos.c.title.label("file_name"))
                .join(videos, videos.c.id == video_chunks.c.video_row_id)
                .where(video_chunks.c.kb_id.in_(list(owned)))
            ).mappings().all()]

    found = {row["kb_id"] for row in rows}
    empty_kbs = [name for kb_id, name in owned.items() if kb_id not in found]
    if not rows:
        return [], empty_kbs

    texts = [row["text"] for row in rows]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 3), sublinear_tf=True, lowercase=True)
    matrix = vectorizer.fit_transform(texts + [query])
    tfidf = cosine_similarity(matrix[-1], matrix[:-1]).ravel()

    has_vectors = any(row["embedding"] for row in rows)
    qvec = _query_vector(query, meter) if has_vectors else None

    terms = _query_terms(query)
    weight = min(max(config.KEYWORD_WEIGHT, 0.0), 1.0)
    scored = []
    for sim, row in zip(tfidf, rows):
        haystack = row["text"].lower()
        coverage = sum(1 for t in terms if t in haystack) / len(terms) if terms else 0.0
        semantic = None
        if qvec is not None and row["embedding"]:
            vec = np.frombuffer(row["embedding"], dtype=np.float32)
            if vec.shape == qvec.shape:
                semantic = _semantic_score(float(vec @ qvec / (np.linalg.norm(vec) or 1.0)))
        score = coverage if semantic is None else weight * coverage + (1 - weight) * semantic
        scored.append((score, float(sim), coverage, semantic, row))

    ranked = sorted(scored, key=lambda item: (item[0], item[1]), reverse=True)[:top_k]
    passages = []
    for score, _sim, coverage, semantic, row in ranked:
        passage = {
            "score": round(score, 4),
            "keyword": round(coverage, 4),
            "semantic": None if semantic is None else round(semantic, 4),
            "text": row["text"],
            "kind": row["kind"],
            "file_name": row["file_name"],  # the video title for videos
            "kb_id": row["kb_id"],
            "kb_name": owned.get(row["kb_id"], ""),
            "page": row["page_number"],
            "terms": terms,
        }
        if row["kind"] == "video":
            passage["start"] = int(row["start_seconds"])
            passage["url"] = youtube.watch_url(row["video_id"], row["start_seconds"])
        else:
            passage["document_id"] = row["document_id"]
            passage["file_type"] = row["file_type"]
        passages.append(passage)
    return passages, empty_kbs


# ---------- knowledge base overview (AI summary + suggested questions) ----------

def _overview_source(conn, kb_id: int) -> tuple[str, str]:
    """(fingerprint of the KB's current content, excerpts for the AI)."""
    import hashlib

    doc_rows = conn.execute(select(documents.c.id, documents.c.file_name).where(documents.c.kb_id == kb_id)
                            .order_by(documents.c.id)).all()
    video_rows = conn.execute(select(videos.c.id, videos.c.title).where(videos.c.kb_id == kb_id)
                              .order_by(videos.c.id)).all()
    parts, excerpts, budget = [], [], 9000
    per_item = max(600, budget // max(1, len(doc_rows) + len(video_rows)))
    for doc_id, name in doc_rows:
        texts = conn.execute(select(chunks.c.text).where(chunks.c.document_id == doc_id)
                             .order_by(chunks.c.id)).scalars().all()
        parts.append(f"d{doc_id}-{len(texts)}")
        excerpts.append(f"【文件】{name}\n" + "\n".join(texts)[:per_item])
    for row_id, title in video_rows:
        texts = conn.execute(select(video_chunks.c.text).where(video_chunks.c.video_row_id == row_id)
                             .order_by(video_chunks.c.id)).scalars().all()
        parts.append(f"v{row_id}-{len(texts)}")
        excerpts.append(f"【影片】{title}\n" + " ".join(texts)[:per_item])
    key = hashlib.sha1(",".join(parts).encode()).hexdigest() if parts else ""
    return key, "\n\n".join(excerpts)[:budget]


def kb_overview(account_id: str, kb_id, refresh: bool = False, meter=None) -> dict | None:
    """The KB's summary and suggested questions. Made by the AI when missing or when the
    KB's documents/videos changed since (or on refresh). None if the KB is not this account's."""
    import json

    with engine().connect() as conn:
        kb = _owned_kb(conn, account_id, kb_id)
        if kb is None:
            return None
        key, excerpts = _overview_source(conn, kb["id"])
    if not key:
        return {"status": "empty", "summary": "", "questions": []}
    if kb["overview"] and kb["overview_key"] == key and not refresh:
        return {"status": "ready", **json.loads(kb["overview"])}
    if not llm.available():
        return {"status": "unavailable", "summary": "", "questions": []}
    try:
        overview = llm.kb_overview(kb["name"], excerpts, meter)
    except llm.LLMError:
        if kb["overview"]:  # keep showing the older one
            return {"status": "stale", **json.loads(kb["overview"])}
        return {"status": "error", "summary": "", "questions": []}
    with _lock, engine().begin() as conn:
        conn.execute(update(knowledge_bases).where(knowledge_bases.c.id == kb["id"]).values(
            overview=json.dumps(overview, ensure_ascii=False), overview_key=key))
    return {"status": "ready", **overview}
