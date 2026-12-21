"""Usage records for the dashboard: questions asked and every OpenAI call (tokens, estimated cost)."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import Column, Float, Integer, String, Table, select

from . import config
from .knowledge import _lock, engine, metadata

log = logging.getLogger("usage")

TAIPEI_OFFSET = timedelta(hours=8)

usage_events = Table(
    "usage_events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("account_id", String(64), nullable=False, index=True),
    # question | answer | fallback | correct | followups | embedding | vision | tts | transcribe | ...
    Column("kind", String(20), nullable=False),
    Column("model", String(60)),
    Column("input_tokens", Integer, nullable=False, default=0),
    Column("output_tokens", Integer, nullable=False, default=0),
    Column("chars", Integer, nullable=False, default=0),
    Column("cost_usd", Float, nullable=False, default=0.0),
    Column("answer_type", String(10)),  # for kind=question: kb | ai | none | error
    Column("spoken", Integer, nullable=False, default=0),
    Column("created_at", String(40), nullable=False, index=True),
)


def _utcnow() -> datetime:
    """The UTC time without a zone: stored times are compared as text, so their format must not change
    (no "+00:00"). Replaces datetime.utcnow(), deprecated since Python 3.12."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _now() -> str:
    return _utcnow().isoformat(timespec="seconds")


def estimate_cost(model: str | None, input_tokens: int, output_tokens: int) -> float:
    price = config.PRICES_PER_MILLION.get(model or "")
    if not price:
        return 0.0
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000


class Meter:
    """Collects the usage of one request; `flush()` writes it to the database."""

    def __init__(self, account_id: str):
        self.account_id = account_id
        self.events: list[dict] = []

    def tokens(self, kind: str, model: str, input_tokens: int = 0, output_tokens: int = 0) -> None:
        self.events.append({
            "kind": kind, "model": model, "input_tokens": input_tokens or 0, "output_tokens": output_tokens or 0,
            "cost_usd": estimate_cost(model, input_tokens or 0, output_tokens or 0),
        })

    def tts(self, model: str, chars: int) -> None:
        self.events.append({"kind": "tts", "model": model, "chars": chars, "cost_usd": chars * config.TTS_USD_PER_CHAR})

    def transcription(self, model: str, seconds: float, input_tokens: int = 0, output_tokens: int = 0) -> None:
        """Audio transcribed by the import tool on the user's computer, billed per minute of audio."""
        per_minute = config.TRANSCRIBE_USD_PER_MINUTE.get(model, 0.0)
        self.events.append({
            "kind": "transcribe", "model": model, "input_tokens": input_tokens or 0,
            "output_tokens": output_tokens or 0, "cost_usd": seconds / 60 * per_minute,
        })

    def question(self, answer_type: str, spoken: bool) -> None:
        self.events.append({"kind": "question", "answer_type": answer_type, "spoken": 1 if spoken else 0})

    def flush(self) -> None:
        if not self.events:
            return
        now = _now()
        # Every row needs the same keys for a multi-row insert.
        rows = [{"account_id": self.account_id, "created_at": now, "model": None, "input_tokens": 0,
                 "output_tokens": 0, "chars": 0, "cost_usd": 0.0, "answer_type": None, "spoken": 0, **e}
                for e in self.events]
        self.events = []
        try:
            with _lock, engine().begin() as conn:
                conn.execute(usage_events.insert(), rows)
        except Exception:  # usage stats must never break the answer
            log.exception("could not record usage")


KIND_LABELS = {
    "answer": "資料庫回答", "fallback": "AI 回復", "correct": "語音校正", "followups": "追問建議",
    "embedding": "語意向量", "vision": "照片辨識", "tts": "語音朗讀",
    "rewrite": "查詢改寫", "rerank": "重新排序", "overview": "資料庫摘要", "transcribe": "影片轉錄",
}


def summary(account_id: str, days: int = 14) -> dict:
    """Totals and a per-day series (Taiwan dates) for the last `days` days."""
    days = max(1, min(int(days), 90))
    today = (_utcnow() + TAIPEI_OFFSET).date()
    start_day = today - timedelta(days=days - 1)
    since = (datetime.combine(start_day, datetime.min.time()) - TAIPEI_OFFSET).isoformat(timespec="seconds")
    with engine().connect() as conn:
        rows = conn.execute(select(usage_events).where(
            usage_events.c.account_id == account_id, usage_events.c.created_at >= since)).mappings().all()

    daily = {(start_day + timedelta(days=i)).isoformat(): {"questions": 0, "cost": 0.0} for i in range(days)}
    answer_types = defaultdict(int)
    by_kind = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "chars": 0, "cost": 0.0})
    questions = spoken = 0
    for r in rows:
        day = (datetime.fromisoformat(r["created_at"]) + TAIPEI_OFFSET).date().isoformat()
        bucket = daily.get(day)
        if r["kind"] == "question":
            questions += 1
            spoken += r["spoken"]
            answer_types[r["answer_type"] or "error"] += 1
            if bucket:
                bucket["questions"] += 1
            continue
        k = by_kind[r["kind"]]
        k["calls"] += 1
        k["input_tokens"] += r["input_tokens"]
        k["output_tokens"] += r["output_tokens"]
        k["chars"] += r["chars"]
        k["cost"] += r["cost_usd"]
        if bucket:
            bucket["cost"] += r["cost_usd"]

    total_cost = sum(k["cost"] for k in by_kind.values())
    return {
        "days": days,
        "questions": questions,
        "spoken": spoken,
        "answer_types": {t: answer_types.get(t, 0) for t in ("kb", "ai", "none", "error")},
        "tokens": sum(k["input_tokens"] + k["output_tokens"] for k in by_kind.values()),
        "cost_usd": round(total_cost, 4),
        "by_kind": [{"kind": kind, "label": KIND_LABELS.get(kind, kind), **{**v, "cost": round(v["cost"], 4)}}
                    for kind, v in sorted(by_kind.items(), key=lambda kv: -kv[1]["cost"])],
        "daily": [{"date": d, "questions": v["questions"], "cost": round(v["cost"], 4)} for d, v in daily.items()],
    }
