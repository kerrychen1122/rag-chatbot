"""Accounts stored in the database (managed from the admin page).

On first start the accounts in .env (APP_ACCOUNTS) are copied in, with hashed passwords;
the first one becomes the administrator. After that, passwords are changed on the admin page,
and .env is only read to add accounts whose id is not in the database yet."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
from datetime import datetime, timezone

from sqlalchemy import Column, Integer, String, Table, func, select, update

from . import config
from .knowledge import _lock, engine, metadata

log = logging.getLogger("accounts")

PBKDF2_ROUNDS = 200_000
MIN_PASSWORD = 6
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


def init() -> None:
    """Create the table; copy in .env accounts that are not there yet."""
    metadata.create_all(engine(), tables=[accounts])
    with _lock, engine().begin() as conn:
        have = set(conn.execute(select(accounts.c.id)).scalars())
        first_start = not have
        for i, acct in enumerate(config.ACCOUNTS):
            if acct["id"] in have:
                continue
            conn.execute(accounts.insert().values(
                id=acct["id"], username=acct["username"], password_hash=hash_password(acct["password"]),
                is_admin=1 if first_start and i == 0 else 0, disabled=0, created_at=_now()))
            log.info("已從 .env 匯入帳號 %s（%s）", acct["id"], acct["username"])


def _view(row) -> dict:
    return {"id": row["id"], "username": row["username"], "is_admin": bool(row["is_admin"]),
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
        return None, "帳號或密碼不正確。"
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


def reset_password(account_id: str, password: str) -> dict:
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
