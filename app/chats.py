"""Chat rooms and their saved records.

Users create their own chat rooms ("room:<id>") and pick which knowledge bases each room searches.
A room keeps one record per day (Taiwan date): questions asked today go into today's record."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import Column, ForeignKey, Integer, String, Table, Text, delete, func, inspect, select, text, update

from .knowledge import _lock, engine, knowledge_bases, metadata

MAX_ROOMS_PER_ACCOUNT = 20
MAX_DAYS_PER_ROOM = 90  # older daily records are removed
TAIPEI = timezone(timedelta(hours=8))
HISTORY_MESSAGES = 40  # the AI remembers the last 20 question/answer pairs

chat_rooms = Table(
    "chat_rooms", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("account_id", String(64), nullable=False, index=True),
    Column("name", String(40), nullable=False),
    Column("kb_ids", Text, nullable=False, default="[]"),  # JSON list: the KBs this room searches
    Column("created_at", String(40), nullable=False),
)

conversations = Table(
    "conversations", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("account_id", String(64), nullable=False, index=True),
    Column("room", String(40), nullable=False),           # "room:<id>"
    Column("kb_ids", Text, nullable=False, default="[]"),  # JSON list: the KBs searched in this record
    Column("title", String(100), nullable=False, default=""),
    Column("day", String(10), index=True),                 # Taiwan date, e.g. "2026-12-19"
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False, index=True),
)

messages = Table(
    "messages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("conversation_id", Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("role", String(10), nullable=False),  # user | assistant
    Column("content", Text, nullable=False),
    Column("meta", Text),  # JSON: answer type, sources, notices, follow-ups, ...
    Column("created_at", String(40), nullable=False),
)


class RoomError(Exception):
    """A chat room request that cannot be done; the message is shown to the user."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today() -> str:
    return datetime.now(TAIPEI).date().isoformat()


def _day_of(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(TAIPEI).date().isoformat()
    except ValueError:
        return today()


def init_schema() -> None:
    """Bring older databases up to date:
    - add the "day" column to records made before daily records, and fill it in;
    - turn the old automatic rooms ("kb:<id>" per knowledge base, "mix" combined) into
      user chat rooms, so their records are kept."""
    metadata.create_all(engine(), tables=[chat_rooms])
    have = {c["name"] for c in inspect(engine()).get_columns(conversations.name)}
    with _lock, engine().begin() as conn:
        if "day" not in have:
            conn.execute(text("ALTER TABLE conversations ADD COLUMN day VARCHAR(10)"))
        for cid, created in conn.execute(select(conversations.c.id, conversations.c.created_at)
                                         .where(conversations.c.day.is_(None))).all():
            conn.execute(update(conversations).where(conversations.c.id == cid).values(day=_day_of(created)))

        old = conn.execute(select(conversations.c.account_id, conversations.c.room, conversations.c.kb_ids)
                           .where(~conversations.c.room.like("room:%"))
                           .order_by(conversations.c.id)).all()
        made: dict[tuple, int] = {}
        for account_id, room, kb_ids in old:
            if (account_id, room) in made:
                continue
            if room.startswith("kb:") and room[3:].isdigit():
                kb_id = int(room[3:])
                name = conn.execute(select(knowledge_bases.c.name).where(knowledge_bases.c.id == kb_id)).scalar()
                ids = [kb_id] if name else []
                name = name or "已刪除的資料庫"
            else:
                name, ids = "綜合", json.loads(kb_ids or "[]")
            new_id = conn.execute(chat_rooms.insert().values(
                account_id=account_id, name=name[:40], kb_ids=json.dumps(ids), created_at=_now())).inserted_primary_key[0]
            made[(account_id, room)] = new_id
            conn.execute(update(conversations).where(
                conversations.c.account_id == account_id, conversations.c.room == room).values(room=f"room:{new_id}"))


# ---------- chat rooms ----------

def _owned_kb_ids(conn, account_id: str) -> list[int]:
    return list(conn.execute(select(knowledge_bases.c.id).where(knowledge_bases.c.account_id == account_id)
                             .order_by(knowledge_bases.c.id)).scalars())


def _room_view(row, owned: list[int]) -> dict:
    ids = [k for k in json.loads(row["kb_ids"] or "[]") if k in owned]  # deleted KBs drop out
    return {"id": row["id"], "key": f"room:{row['id']}", "name": row["name"], "kb_ids": ids,
            "created_at": row["created_at"]}


def list_rooms(account_id: str) -> list[dict]:
    with engine().connect() as conn:
        owned = _owned_kb_ids(conn, account_id)
        rows = conn.execute(select(chat_rooms).where(chat_rooms.c.account_id == account_id)
                            .order_by(chat_rooms.c.id)).mappings().all()
    return [_room_view(r, owned) for r in rows]


def get_room(account_id: str, room: str) -> dict | None:
    """The room for a "room:<id>" key, if it is this account's."""
    if not isinstance(room, str) or not room.startswith("room:") or not room[5:].isdigit():
        return None
    with engine().connect() as conn:
        owned = _owned_kb_ids(conn, account_id)
        row = conn.execute(select(chat_rooms).where(
            chat_rooms.c.id == int(room[5:]), chat_rooms.c.account_id == account_id)).mappings().first()
    return _room_view(row, owned) if row else None


def valid_room(account_id: str, room: str) -> bool:
    return get_room(account_id, room) is not None


def _clean_name(conn, account_id: str, name: str, except_id: int | None = None) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise RoomError("請輸入聊天室名稱。")
    if len(name) > 40:
        raise RoomError("聊天室名稱最多 40 個字。")
    taken = conn.execute(select(chat_rooms.c.id).where(
        chat_rooms.c.account_id == account_id, func.lower(chat_rooms.c.name) == name.lower())).scalars().all()
    if any(rid != except_id for rid in taken):
        raise RoomError(f"已經有名為「{name}」的聊天室。")
    return name


def create_room(account_id: str, name: str, kb_ids: list[int] | None = None) -> dict:
    with _lock, engine().begin() as conn:
        name = _clean_name(conn, account_id, name)
        count = conn.execute(select(func.count()).select_from(chat_rooms)
                             .where(chat_rooms.c.account_id == account_id)).scalar()
        if count >= MAX_ROOMS_PER_ACCOUNT:
            raise RoomError(f"每個帳號最多 {MAX_ROOMS_PER_ACCOUNT} 個聊天室，請先刪除不用的聊天室。")
        owned = _owned_kb_ids(conn, account_id)
        ids = [k for k in dict.fromkeys(kb_ids or []) if k in owned]
        new_id = conn.execute(chat_rooms.insert().values(
            account_id=account_id, name=name, kb_ids=json.dumps(ids), created_at=_now())).inserted_primary_key[0]
    return get_room(account_id, f"room:{new_id}")


def update_room(account_id: str, room_id: int, name: str | None = None, kb_ids: list[int] | None = None) -> dict:
    with _lock, engine().begin() as conn:
        exists = conn.execute(select(chat_rooms.c.id).where(
            chat_rooms.c.id == room_id, chat_rooms.c.account_id == account_id)).scalar()
        if exists is None:
            raise RoomError("找不到這個聊天室，可能已被刪除。")
        values = {}
        if name is not None:
            values["name"] = _clean_name(conn, account_id, name, except_id=room_id)
        if kb_ids is not None:
            owned = _owned_kb_ids(conn, account_id)
            values["kb_ids"] = json.dumps([k for k in dict.fromkeys(kb_ids) if k in owned])
        if values:
            conn.execute(update(chat_rooms).where(chat_rooms.c.id == room_id).values(**values))
    return get_room(account_id, f"room:{room_id}")


def delete_room(account_id: str, room_id: int) -> bool:
    """Delete a chat room together with all its records."""
    key = f"room:{room_id}"
    with _lock, engine().begin() as conn:
        exists = conn.execute(select(chat_rooms.c.id).where(
            chat_rooms.c.id == room_id, chat_rooms.c.account_id == account_id)).scalar()
        if exists is None:
            return False
        ids = select(conversations.c.id).where(conversations.c.account_id == account_id, conversations.c.room == key)
        conn.execute(delete(messages).where(messages.c.conversation_id.in_(ids)))
        conn.execute(delete(conversations).where(conversations.c.account_id == account_id, conversations.c.room == key))
        conn.execute(delete(chat_rooms).where(chat_rooms.c.id == room_id))
    return True


# ---------- daily records ----------
def _view(row) -> dict:
    return {"id": row["id"], "room": row["room"], "kb_ids": json.loads(row["kb_ids"] or "[]"),
            "day": row["day"] or _day_of(row["created_at"]), "title": row["title"] or "",
            "updated_at": row["updated_at"], "message_count": row.get("message_count", 0)}


def list_conversations(account_id: str, room: str) -> list[dict]:
    """The room's daily records that have messages, newest day first."""
    counts = (select(messages.c.conversation_id, func.count().label("n"))
              .group_by(messages.c.conversation_id).subquery())
    with engine().connect() as conn:
        rows = conn.execute(
            select(conversations, counts.c.n.label("message_count"))
            .join(counts, counts.c.conversation_id == conversations.c.id)
            .where(conversations.c.account_id == account_id, conversations.c.room == room)
            .order_by(conversations.c.day.desc(), conversations.c.id.desc())
        ).mappings().all()
    return [_view(r) for r in rows]


def today_conversation(account_id: str, room: str, kb_ids: list[int]) -> dict:
    """Today's record for the room, created on the first question of the day."""
    day = today()
    with engine().connect() as conn:
        row = conn.execute(select(conversations).where(
            conversations.c.account_id == account_id, conversations.c.room == room, conversations.c.day == day)
            .order_by(conversations.c.id.desc())).mappings().first()
    return _view(row) if row else create(account_id, room, kb_ids)


def get(account_id: str, conversation_id) -> dict | None:
    try:
        conversation_id = int(conversation_id)
    except (TypeError, ValueError):
        return None
    with engine().connect() as conn:
        row = conn.execute(select(conversations).where(
            conversations.c.id == conversation_id, conversations.c.account_id == account_id)).mappings().first()
    return _view(row) if row else None


def create(account_id: str, room: str, kb_ids: list[int]) -> dict:
    now = _now()
    with _lock, engine().begin() as conn:
        # Keep each room tidy: drop the oldest daily records beyond the limit.
        ids = conn.execute(select(conversations.c.id).where(
            conversations.c.account_id == account_id, conversations.c.room == room)
            .order_by(conversations.c.day.desc(), conversations.c.id.desc())).scalars().all()
        old = ids[MAX_DAYS_PER_ROOM - 1:]
        if old:
            conn.execute(delete(messages).where(messages.c.conversation_id.in_(old)))
            conn.execute(delete(conversations).where(conversations.c.id.in_(old)))
        new_id = conn.execute(conversations.insert().values(
            account_id=account_id, room=room, kb_ids=json.dumps(kb_ids), title="", day=today(),
            created_at=now, updated_at=now)).inserted_primary_key[0]
    return get(account_id, new_id)


def delete_conversation(account_id: str, conversation_id: int) -> bool:
    with _lock, engine().begin() as conn:
        owned = conn.execute(select(conversations.c.id).where(
            conversations.c.id == conversation_id, conversations.c.account_id == account_id)).scalar()
        if owned is None:
            return False
        conn.execute(delete(messages).where(messages.c.conversation_id == conversation_id))
        conn.execute(delete(conversations).where(conversations.c.id == conversation_id))
    return True


def get_messages(account_id: str, conversation_id: int) -> list[dict] | None:
    if get(account_id, conversation_id) is None:
        return None
    with engine().connect() as conn:
        rows = conn.execute(select(messages).where(messages.c.conversation_id == conversation_id)
                            .order_by(messages.c.id)).mappings().all()
    return [{"id": r["id"], "role": r["role"], "content": r["content"],
             "meta": json.loads(r["meta"]) if r["meta"] else {}, "created_at": r["created_at"]} for r in rows]


def history(conversation_id: int) -> list[dict]:
    """The last question/answer pairs, for the AI to understand follow-up questions."""
    with engine().connect() as conn:
        rows = conn.execute(select(messages.c.role, messages.c.content, messages.c.meta)
                            .where(messages.c.conversation_id == conversation_id)
                            .order_by(messages.c.id.desc()).limit(HISTORY_MESSAGES)).all()
    result = []
    for role, content, meta in reversed(rows):
        if role == "assistant" and meta and json.loads(meta).get("type") == "error":
            continue
        result.append({"role": role, "content": content})
    return result


def add_message(conversation_id: int, role: str, content: str, meta: dict | None = None,
                title: str | None = None, kb_ids: list[int] | None = None) -> int:
    now = _now()
    with _lock, engine().begin() as conn:
        message_id = conn.execute(messages.insert().values(
            conversation_id=conversation_id, role=role, content=content,
            meta=json.dumps(meta, ensure_ascii=False) if meta else None, created_at=now)).inserted_primary_key[0]
        values = {"updated_at": now}
        if kb_ids is not None:
            values["kb_ids"] = json.dumps(kb_ids)
        conn.execute(update(conversations).where(conversations.c.id == conversation_id).values(**values))
        if title:  # the first question names the conversation
            conn.execute(update(conversations).where(
                conversations.c.id == conversation_id, conversations.c.title == "").values(title=title[:100]))
    return message_id


def update_meta(message_id: int, meta: dict) -> None:
    with _lock, engine().begin() as conn:
        conn.execute(update(messages).where(messages.c.id == message_id)
                     .values(meta=json.dumps(meta, ensure_ascii=False)))


def search(account_id: str, query: str, limit: int = 40) -> list[dict]:
    """Messages of this account containing the text (any room, any day), newest first."""
    query = (query or "").strip()
    if not query:
        return []
    pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with engine().connect() as conn:
        rows = conn.execute(
            select(messages.c.id, messages.c.role, messages.c.content, messages.c.created_at,
                   conversations.c.id.label("conversation_id"), conversations.c.room, conversations.c.day)
            .join(conversations, conversations.c.id == messages.c.conversation_id)
            .where(conversations.c.account_id == account_id, messages.c.content.ilike(pattern, escape="\\"))
            .order_by(messages.c.id.desc()).limit(limit)
        ).mappings().all()
    results = []
    lowered = query.lower()
    for r in rows:
        text = r["content"].replace("\n", " ")
        at = text.lower().find(lowered)
        start = max(0, at - 30)
        snippet = ("…" if start else "") + text[start:at + len(query) + 50] + ("…" if at + len(query) + 50 < len(text) else "")
        results.append({"message_id": r["id"], "role": r["role"], "snippet": snippet, "room": r["room"],
                        "day": r["day"], "conversation_id": r["conversation_id"], "created_at": r["created_at"]})
    return results
