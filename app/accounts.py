"""Accounts stored in the database (managed from the admin page).

On first start (empty accounts table) the accounts in .env (APP_ACCOUNTS) are copied in, with
hashed passwords; the first one becomes the administrator and the protected owner account.
After that, accounts are managed only on the admin page: .env is not read again, so a deleted
account does not come back on restart.

The owner account (the first id in APP_ACCOUNTS, "acct1" by default) can never be deleted,
disabled or lose its admin role, and only the owner can change its password."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
from datetime import datetime, timezone

from sqlalchemy import Column, Integer, String, Table, func, select, update
from sqlalchemy import delete as sa_delete

from . import config
from .knowledge import _lock, engine, metadata

log = logging.getLogger("accounts")

PBKDF2_ROUNDS = 200_000
MIN_PASSWORD = 8  # for new passwords; an older, shorter one still logs in until it is changed
WRONG_CREDENTIALS = "帳號或密碼不正確。"
USERNAME_RE = re.compile(r"^[\w.\-@一-鿿]{1,30}$")

accounts = Table(
    "accounts", metadata,
    Column("id", String(64), primary_key=True),
    Column("username", String(60), nullable=False, index=True),
    Column("password_hash", String(200), nullable=False),
    Column("is_admin", Integer, nullable=False, server_default="0"),
    Column("disabled", Integer, nullable=False, server_default="0"),
    Column("created_at", String(40), nullable=False),
    Column("last_login_at", String(40)),
)


class AccountError(Exception):
    """A request that cannot be done; the message is shown to the admin."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ROUNDS).hex()
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt}${digest}"


def _verify(password: str, stored: str) -> bool:
    try:
        _algo, rounds, salt, digest = stored.split("$")
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(rounds)).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(check, digest)


def owner_id() -> str:
    """The protected account: the first one in APP_ACCOUNTS."""
    return config.ACCOUNTS[0]["id"] if config.ACCOUNTS else "acct1"


def init() -> None:
    """Create the table; on first start copy in the .env accounts. Make sure the owner stays an active admin."""
    metadata.create_all(engine(), tables=[accounts])
    with _lock, engine().begin() as conn:
        if not conn.execute(select(func.count()).select_from(accounts)).scalar():
            for i, acct in enumerate(config.ACCOUNTS):
                conn.execute(accounts.insert().values(
                    id=acct["id"], username=acct["username"], password_hash=hash_password(acct["password"]),
                    is_admin=1 if i == 0 else 0, disabled=0, created_at=_now()))
                log.info("已從 .env 匯入帳號 %s（%s）", acct["id"], acct["username"])
        conn.execute(update(accounts).where(accounts.c.id == owner_id()).values(is_admin=1, disabled=0))


def _view(row) -> dict:
    return {"id": row["id"], "username": row["username"], "is_admin": bool(row["is_admin"]),
            "is_owner": row["id"] == owner_id(),
            "disabled": bool(row["disabled"]), "created_at": row["created_at"], "last_login_at": row["last_login_at"]}


def get(account_id: str) -> dict | None:
    with engine().connect() as conn:
        row = conn.execute(select(accounts).where(accounts.c.id == account_id)).mappings().first()
    return _view(row) if row else None


def is_active(account_id) -> bool:
    if not account_id:
        return False
    with engine().connect() as conn:
        disabled = conn.execute(select(accounts.c.disabled).where(accounts.c.id == account_id)).scalar()
    return disabled == 0


def authenticate(username: str, password: str) -> tuple[dict | None, str | None]:
    """(account, error). Several accounts may share a username: the password tells them apart."""
    with engine().connect() as conn:
        rows = conn.execute(select(accounts).where(accounts.c.username == username.strip())).mappings().all()
    match = None
    for row in rows:  # check every candidate so the time taken does not reveal which one matched
        if _verify(password, row["password_hash"]) and match is None:
            match = row
    if match is None:
        return None, WRONG_CREDENTIALS
    if match["disabled"]:
        return None, "這個帳號已被停用，請聯絡管理員。"
    with _lock, engine().begin() as conn:
        conn.execute(update(accounts).where(accounts.c.id == match["id"]).values(last_login_at=_now()))
    return _view(match), None


def list_all() -> list[dict]:
    with engine().connect() as conn:
        rows = conn.execute(select(accounts).order_by(accounts.c.created_at, accounts.c.id)).mappings().all()
    return [_view(r) for r in rows]


def _check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AccountError(f"密碼至少要 {MIN_PASSWORD} 個字元。")
    if len(password) > 100:
        raise AccountError("密碼太長。")


def _pair_taken(conn, username: str, password: str, except_id: str | None = None) -> bool:
    """Two accounts with the same username and password could not be told apart at login."""
    rows = conn.execute(select(accounts.c.id, accounts.c.password_hash)
                        .where(accounts.c.username == username)).all()
    return any(rid != except_id and _verify(password, ph) for rid, ph in rows)


def create(username: str, password: str, is_admin: bool = False) -> dict:
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise AccountError("帳號名稱需為 1~30 個字，可用中英文、數字與 . _ - @。")
    _check_password(password)
    with _lock, engine().begin() as conn:
        if conn.execute(select(func.count()).select_from(accounts)
                        .where(func.lower(accounts.c.username) == username.lower())).scalar():
            raise AccountError(f"帳號名稱「{username}」已經有人使用。")
        new_id = "u" + secrets.token_hex(6)
        conn.execute(accounts.insert().values(
            id=new_id, username=username, password_hash=hash_password(password),
            is_admin=1 if is_admin else 0, disabled=0, created_at=_now()))
    return get(new_id)


def reset_password(account_id: str, password: str, acting_id: str | None = None) -> dict:
    if account_id == owner_id() and acting_id != account_id:
        raise AccountError("主帳號的密碼只能由主帳號自己修改。")
    _check_password(password)
    with _lock, engine().begin() as conn:
        row = conn.execute(select(accounts).where(accounts.c.id == account_id)).mappings().first()
        if row is None:
            raise AccountError("找不到這個帳號。")
        if _pair_taken(conn, row["username"], password, except_id=account_id):
            raise AccountError("同名的另一個帳號已經用這個密碼，請換一個密碼。")
        conn.execute(update(accounts).where(accounts.c.id == account_id).values(password_hash=hash_password(password)))
    return get(account_id)


def update_flags(account_id: str, acting_id: str, disabled: bool | None = None, is_admin: bool | None = None) -> dict:
    """Enable/disable an account or change its admin role. An admin cannot lock themselves out."""
    values = {}
    if account_id == owner_id() and (disabled or is_admin is False):
        raise AccountError("主帳號不能被停用或取消管理員權限。")
    if account_id == acting_id and (disabled or is_admin is False):
        raise AccountError("不能停用自己的帳號或取消自己的管理員權限。")
    if disabled is not None:
        values["disabled"] = 1 if disabled else 0
    if is_admin is not None:
        values["is_admin"] = 1 if is_admin else 0
    with _lock, engine().begin() as conn:
        if conn.execute(select(accounts.c.id).where(accounts.c.id == account_id)).scalar() is None:
            raise AccountError("找不到這個帳號。")
        if values:
            conn.execute(update(accounts).where(accounts.c.id == account_id).values(**values))
    return get(account_id)


def delete(account_id: str, acting_id: str) -> None:
    """Delete an account and everything it owns (knowledge bases, documents, chat rooms, records, usage)."""
    from .chats import chat_rooms, conversations, messages
    from .knowledge import chunks, documents, knowledge_bases, video_chunks, video_jobs, videos
    from .usage import usage_events

    if account_id == owner_id():
        raise AccountError("主帳號不能刪除。")
    if account_id == acting_id:
        raise AccountError("不能刪除自己的帳號。")
    with _lock, engine().begin() as conn:
        if conn.execute(select(accounts.c.id).where(accounts.c.id == account_id)).scalar() is None:
            raise AccountError("找不到這個帳號。")
        kb_ids = select(knowledge_bases.c.id).where(knowledge_bases.c.account_id == account_id)
        conv_ids = select(conversations.c.id).where(conversations.c.account_id == account_id)
        for stmt in (
            sa_delete(messages).where(messages.c.conversation_id.in_(conv_ids)),
            sa_delete(conversations).where(conversations.c.account_id == account_id),
            sa_delete(chat_rooms).where(chat_rooms.c.account_id == account_id),
            sa_delete(chunks).where(chunks.c.kb_id.in_(kb_ids)),
            sa_delete(video_chunks).where(video_chunks.c.kb_id.in_(kb_ids)),
            sa_delete(documents).where(documents.c.kb_id.in_(kb_ids)),
            sa_delete(videos).where(videos.c.kb_id.in_(kb_ids)),
            sa_delete(video_jobs).where(video_jobs.c.account_id == account_id),
            sa_delete(knowledge_bases).where(knowledge_bases.c.account_id == account_id),
            sa_delete(usage_events).where(usage_events.c.account_id == account_id),
            sa_delete(accounts).where(accounts.c.id == account_id),
        ):
            conn.execute(stmt)
    log.info("已刪除帳號 %s 及其所有資料", account_id)
