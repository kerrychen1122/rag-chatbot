"""Settings read only from environment variables / .env (never hardcoded secrets)."""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name, "").strip().lower()
    return default if not value else value in {"1", "true", "yes", "on"}


def _parse_accounts() -> list[dict]:
    """APP_ACCOUNTS=<id>|<username>|<password>;<id>|<username>|<password>;...

    The id is permanent: each account's knowledge bases are stored under it.
    Falls back to the single APP_USERNAME / APP_PASSWORD account.
    """
    accounts = []
    for entry in os.getenv("APP_ACCOUNTS", "").split(";"):
        parts = entry.strip().split("|", 2)
        if len(parts) == 3 and all(p.strip() for p in parts):
            accounts.append({"id": parts[0].strip(), "username": parts[1].strip(), "password": parts[2]})
    if not accounts and os.getenv("APP_USERNAME") and os.getenv("APP_PASSWORD"):  # older single-account .env
        accounts.append({"id": "acct1", "username": os.getenv("APP_USERNAME"), "password": os.getenv("APP_PASSWORD")})
    return accounts


ACCOUNTS = _parse_accounts()
# Without a configured secret, generate one per run (sessions then reset on restart).
SESSION_SECRET = os.getenv("SESSION_SECRET") or secrets.token_hex(32)
# The login cookie is only sent over HTTPS, and browsers are told to always use HTTPS (HSTS).
# On by default on Render (which sets RENDER and serves HTTPS); off locally, where the site is http://127.0.0.1.
HTTPS_ONLY = _flag("HTTPS_ONLY", bool(os.getenv("RENDER")))
# Behind a proxy that adds the visitor's address to X-Forwarded-For (Render does). Only then is that
# header read, for the login attempt limits; otherwise anyone could send it and pick their own address.
BEHIND_PROXY = _flag("BEHIND_PROXY", bool(os.getenv("RENDER")))

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
LLM_TIMEOUT_SECONDS = 30

RELEVANCE_THRESHOLD = _float("RELEVANCE_THRESHOLD", 0.4)

# Which commit is running (sent as the X-App-Version header, so a deploy check can tell the new version is live).
# Render sets RENDER_GIT_COMMIT; elsewhere set APP_VERSION. Empty = no header.
APP_VERSION = (os.getenv("APP_VERSION") or os.getenv("RENDER_GIT_COMMIT") or "").strip()[:12]

# Shared secret of the video worker (tools/import_video.py --worker on the user's computer), sent as
# "Authorization: Bearer <token>". Empty = no worker: videos YouTube blocks are refused as before.
# At least 32 characters, e.g. python -c "import secrets; print(secrets.token_urlsafe(32))".
WORKER_TOKEN = os.getenv("WORKER_TOKEN", "").strip()
if len(WORKER_TOKEN) < 32:
    WORKER_TOKEN = ""

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8765"))

DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
LEGACY_DB_PATH = DATA_DIR / "knowledge.db"  # single-account version, migrated on first start
# Any SQLAlchemy URL works, e.g. postgresql+psycopg://user:pass@host:5432/dbname for a cloud database.
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"} | IMAGE_EXTENSIONS

# Semantic search: chunks get an OpenAI embedding when they are stored.
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
# Relevance = KEYWORD_WEIGHT x keyword coverage + (1 - KEYWORD_WEIGHT) x semantic similarity.
KEYWORD_WEIGHT = _float("KEYWORD_WEIGHT", 0.5)
# Cosine similarity mapped to 0~1: at or below LOW counts as unrelated, at or above HIGH as a full match.
SEMANTIC_LOW = _float("SEMANTIC_LOW", 0.20)
SEMANTIC_HIGH = _float("SEMANTIC_HIGH", 0.60)

# Estimated prices for the usage dashboard (US$ per 1 million tokens: input, output).
# These are estimates for display only: check OpenAI's pricing page and adjust if needed.
PRICES_PER_MILLION = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "text-embedding-3-small": (0.02, 0.0),
    "text-embedding-3-large": (0.13, 0.0),
}
# Speech-to-text is billed by audio length (developers.openai.com/api/docs/pricing, checked 2026-12-20).
# The import tool (tools/import_video.py) transcribes on the user's computer and reports the minutes it sent.
TRANSCRIBE_USD_PER_MINUTE = {
    "gpt-transcribe": 0.0045,
    "gpt-4o-transcribe": 0.006,
    "gpt-4o-mini-transcribe": 0.003,
    "whisper-1": 0.006,
    "whisper-local": 0.0,  # Whisper on the user's own GPU (the import tool's default): free
}
TTS_USD_PER_CHAR =_float("TTS_USD_PER_CHAR", 0.00006)  # roughly US$0.015 per minute of Chinese speech
SESSION_IDLE_SECONDS = 8 * 60 * 60

MAX_KB_NAME_LENGTH = 30
MAX_KBS_PER_ACCOUNT = 3
MAX_VIDEOS_PER_KB = 30
# Subtitle languages tried in order when importing a YouTube video; any other language is used if none match.
TRANSCRIPT_LANGUAGES = ["zh-TW", "zh-Hant", "zh-HK", "zh", "zh-Hans", "zh-CN", "en"]

# Names given to the three knowledge bases of the old single-account version when migrating.
LEGACY_KB_NAMES = {
    "maplestory": "楓之谷遊戲",
    "labor_law": "勞基法",
    "heart_disease": "心臟病",
}
