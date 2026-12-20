"""Shared test setup: a throwaway SQLite database, two test accounts, and a fake AI.

The real .env is never read, so tests never touch the cloud database or the OpenAI key.
"""

from __future__ import annotations

import os
import shutil
import tempfile

import dotenv

# Must happen before the app is imported: config reads the environment at import time.
dotenv.load_dotenv = lambda *args, **kwargs: False
_DATA_DIR = tempfile.mkdtemp(prefix="rag-tests-")
for _name in ("RELEVANCE_THRESHOLD", "KEYWORD_WEIGHT", "SEMANTIC_LOW", "SEMANTIC_HIGH", "OPENAI_MODEL",
              "EMBEDDING_MODEL", "APP_USERNAME", "APP_PASSWORD"):
    os.environ.pop(_name, None)
os.environ.update({
    "DATA_DIR": _DATA_DIR,
    "DATABASE_URL": f"sqlite:///{_DATA_DIR}/test.db".replace("\\", "/"),
    # Test-only accounts: owner/admin first, then an ordinary user.
    "APP_ACCOUNTS": "acct1|admin|admin-pass-1;acct2|alice|alice-pass-1",
    "SESSION_SECRET": "test-session-secret",
    "OPENAI_API_KEY": "",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402

from app import accounts, chats, config, knowledge, llm, main  # noqa: E402

from .fakes import FakeAI  # noqa: E402

ADMIN = ("admin", "admin-pass-1")
ALICE = ("alice", "alice-pass-1")

accounts.PBKDF2_ROUNDS = 1_000  # fast hashing in tests (the stored hash records its own round count)
knowledge.init_db()
chats.init_schema()
accounts.init()


def pytest_sessionfinish(session, exitstatus):
    knowledge.engine().dispose()
    shutil.rmtree(_DATA_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def clean_db():
    """Every test starts with an empty database holding only the two .env accounts."""
    with knowledge.engine().begin() as conn:
        for table in reversed(knowledge.metadata.sorted_tables):
            conn.execute(delete(table))
    accounts.init()
    knowledge._query_cache.clear()
    yield


@pytest.fixture
def ai(monkeypatch) -> FakeAI:
    """Turn the AI on, backed by the fake client."""
    fake = FakeAI()
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(llm, "_client", lambda: fake)
    return fake


def login(client: TestClient, username: str, password: str):
    return client.post("/api/login", json={"username": username, "password": password})


@pytest.fixture
def client() -> TestClient:
    """Not logged in. (No `with`: the startup hook is not needed, the database is ready.)"""
    return TestClient(main.app)


@pytest.fixture
def admin_client() -> TestClient:
    c = TestClient(main.app)
    assert login(c, *ADMIN).status_code == 200
    return c


@pytest.fixture
def alice_client() -> TestClient:
    c = TestClient(main.app)
    assert login(c, *ALICE).status_code == 200
    return c


def add_kb(account: str, name: str, **settings) -> dict:
    kb = knowledge.create_kb(account, name)
    if settings:
        kb = knowledge.update_kb_settings(account, kb["id"], settings.get("threshold"), settings.get("ai_fallback"))
    return kb


def add_text(account: str, kb_id: int, name: str, text: str) -> dict:
    return knowledge.add_document(account, kb_id, name, text.encode("utf-8"))
