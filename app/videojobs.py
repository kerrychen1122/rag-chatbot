"""A queue of YouTube videos waiting for the user's own computer (the "worker") to read or transcribe them.

YouTube blocks most cloud servers, so when the website cannot read a video's subtitles itself it queues the
video here. The worker (tools/import_video.py --worker) runs on the user's computer, asks the website for
work every few seconds, reads the subtitles or transcribes the audio with Whisper on its own GPU, and sends
the transcript back. The worker only ever connects out to the website: no open port, no public IP.

Job states: queued -> working -> (stored as a video, job removed) | failed (kept so the user sees why).

A job is handed to exactly one worker: claiming is a compare-and-set UPDATE (... WHERE status = 'queued'),
which works the same on SQLite and PostgreSQL. A job whose worker vanished is put back in the queue after
STALE_SECONDS, at most MAX_ATTEMPTS times.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time

from sqlalchemy import delete, func, select, update

from . import config, knowledge, youtube
from .knowledge import _lock, _now, _owned_kb, engine, knowledge_bases, video_jobs, videos

log = logging.getLogger("videojobs")

STALE_SECONDS = 30 * 60
MAX_ATTEMPTS = 2
MAX_OPEN_JOBS_PER_ACCOUNT = 5
WORKER_ONLINE_SECONDS = 90  # the worker asks every ~15 s: unseen for longer means it is not running
QUEUED, WORKING, FAILED = "queued", "working", "failed"


class JobError(Exception):
    """A user-facing reason why a job could not be queued or finished."""


# ---------- worker presence and "is there anything to do?" (kept in memory) ----------
# Without this, a worker asking every 15 s would query the database all day and keep the free cloud
# database (Neon) from ever sleeping. The website runs as one process, so memory is enough: after a
# restart `_maybe_pending` starts True and the first claim looks once.

_state_lock = threading.Lock()
_maybe_pending = True
_worker_seen = 0.0


def _mark_pending() -> None:
    global _maybe_pending
    with _state_lock:
        _maybe_pending = True


def worker_enabled() -> bool:
    return bool(config.WORKER_TOKEN)


def worker_online() -> bool:
    return time.time() - _worker_seen < WORKER_ONLINE_SECONDS


def check_token(token: str | None) -> bool:
    """The worker's Authorization: Bearer token, compared in constant time."""
    return bool(config.WORKER_TOKEN) and secrets.compare_digest((token or "").encode(), config.WORKER_TOKEN.encode())


# ---------- the user's side ----------

def _view(row, kb_name: str | None = None) -> dict:
    return {"id": row["id"], "kb_id": row["kb_id"], "kb_name": kb_name, "video_id": row["video_id"],
            "url": youtube.watch_url(row["video_id"]), "status": row["status"], "error": row["error"],
            "created_at": row["created_at"]}


def enqueue(account_id: str, kb_id, url: str) -> dict:
    video_id = youtube.parse_video_id(url)  # raises VideoError for a bad link
    with _lock, engine().begin() as conn:
        kb = _owned_kb(conn, account_id, kb_id)
        if not kb:
            raise JobError("資料庫不存在。")
        if conn.execute(select(videos.c.id).where(videos.c.kb_id == kb["id"], videos.c.video_id == video_id)).scalar():
            raise JobError(f"這部影片已經在「{kb['name']}」裡了。")
        same = conn.execute(select(video_jobs).where(
            video_jobs.c.kb_id == kb["id"], video_jobs.c.video_id == video_id)).mappings().first()
        if same and same["status"] != FAILED:
            raise JobError(f"這部影片已經在「{kb['name']}」的排隊清單裡了。")
        if same:  # failed before: try again
            conn.execute(delete(video_jobs).where(video_jobs.c.id == same["id"]))
        open_jobs = conn.execute(select(func.count()).select_from(video_jobs).where(
            video_jobs.c.account_id == account_id, video_jobs.c.status != FAILED)).scalar()
        if open_jobs >= MAX_OPEN_JOBS_PER_ACCOUNT:
            raise JobError(f"排隊中的影片最多 {MAX_OPEN_JOBS_PER_ACCOUNT} 部，請等前面的處理完。")
        in_kb = conn.execute(select(func.count()).select_from(videos).where(videos.c.kb_id == kb["id"])).scalar()
        waiting = conn.execute(select(func.count()).select_from(video_jobs).where(
            video_jobs.c.kb_id == kb["id"], video_jobs.c.status != FAILED)).scalar()
        if in_kb + waiting >= config.MAX_VIDEOS_PER_KB:
            raise JobError(f"每個資料庫最多 {config.MAX_VIDEOS_PER_KB} 部影片，請先刪除不需要的影片。")
        job_id = conn.execute(video_jobs.insert().values(
            account_id=account_id, kb_id=kb["id"], video_id=video_id, status=QUEUED, attempts=0,
            created_at=_now())).inserted_primary_key[0]
        row = conn.execute(select(video_jobs).where(video_jobs.c.id == job_id)).mappings().first()
    _mark_pending()
    return _view(row, kb["name"])


def list_jobs(account_id: str) -> list[dict]:
    with engine().connect() as conn:
        rows = conn.execute(
            select(video_jobs, knowledge_bases.c.name.label("kb_name"))
            .join(knowledge_bases, knowledge_bases.c.id == video_jobs.c.kb_id)
            .where(video_jobs.c.account_id == account_id).order_by(video_jobs.c.id)
        ).mappings().all()
    return [_view(row, row["kb_name"]) for row in rows]


def delete_job(account_id: str, job_id: int) -> bool:
    """Cancel a waiting job, or dismiss a failed one. A worker busy with it is told when it reports back."""
    with _lock, engine().begin() as conn:
        result = conn.execute(delete(video_jobs).where(
            video_jobs.c.id == job_id, video_jobs.c.account_id == account_id))
    return result.rowcount > 0


# ---------- the worker's side ----------

def _requeue_stale(conn, now: int) -> None:
    """Jobs whose worker stopped (closed, crashed) go back in the queue, or fail after MAX_ATTEMPTS."""
    stale = video_jobs.c.claimed_at < now - STALE_SECONDS
    conn.execute(update(video_jobs).where(
        video_jobs.c.status == WORKING, stale, video_jobs.c.attempts >= MAX_ATTEMPTS
    ).values(status=FAILED, error="你的電腦處理太久沒有回應（可能中途關閉），已放棄。可刪除後重新加入。"))
    conn.execute(update(video_jobs).where(video_jobs.c.status == WORKING, stale).values(status=QUEUED))


def claim() -> dict | None:
    """Hand the oldest waiting job to the worker, or None. Marked `working` in the same step, so two
    workers asking at once never get the same job."""
    global _maybe_pending, _worker_seen
    with _state_lock:
        _worker_seen = time.time()
        if not _maybe_pending:
            return None  # nothing queued since we last looked: no database query
    now = int(time.time())
    with _lock, engine().begin() as conn:
        _requeue_stale(conn, now)
        while True:
            job = conn.execute(select(video_jobs).where(video_jobs.c.status == QUEUED)
                               .order_by(video_jobs.c.id).limit(1)).mappings().first()
            if job is None:
                working = conn.execute(select(func.count()).select_from(video_jobs)
                                       .where(video_jobs.c.status == WORKING)).scalar()
                with _state_lock:
                    # Keep looking while a job is in progress: it may go stale and need handing out again.
                    _maybe_pending = bool(working)
                return None
            taken = conn.execute(update(video_jobs).where(
                video_jobs.c.id == job["id"], video_jobs.c.status == QUEUED
            ).values(status=WORKING, claimed_at=now, attempts=job["attempts"] + 1, error=None))
            if taken.rowcount == 1:
                return {"id": job["id"], "video_id": job["video_id"], "url": youtube.watch_url(job["video_id"])}


def _working_job(conn, job_id: int):
    job = conn.execute(select(video_jobs).where(video_jobs.c.id == job_id)).mappings().first()
    if job is None:
        raise LookupError("這個工作已被取消。")
    if job["status"] != WORKING:
        raise LookupError("這個工作不在處理中。")
    return dict(job)


def complete(job_id: int, meter_factory, transcript, title: str, duration: float | None,
             transcription: dict | None) -> dict:
    """Store the worker's transcript as a video of the job's knowledge base, then remove the job.
    Raises LookupError when the job was cancelled, JobError when the video cannot be stored (the job is
    then marked failed with that reason, for the user to see)."""
    with engine().connect() as conn:
        job = _working_job(conn, job_id)
    meter = meter_factory(job["account_id"])
    try:
        if transcription:  # the transcription is done whether or not the video can be stored
            meter.transcription(transcription["model"], transcription["seconds"],
                                transcription.get("input_tokens", 0), transcription.get("output_tokens", 0))
        try:
            video = knowledge.add_video(job["account_id"], job["kb_id"], youtube.watch_url(job["video_id"]), meter,
                                        transcript=transcript, title=title, duration=duration)
        except (knowledge.UploadError, youtube.VideoError) as exc:
            fail(job_id, str(exc))
            raise JobError(str(exc)) from exc
    finally:
        meter.flush()
    with _lock, engine().begin() as conn:
        conn.execute(delete(video_jobs).where(video_jobs.c.id == job_id))
    return video


def fail(job_id: int, error: str) -> bool:
    message = " ".join(str(error or "").split())[:300] or "處理失敗。"
    with _lock, engine().begin() as conn:
        result = conn.execute(update(video_jobs).where(
            video_jobs.c.id == job_id, video_jobs.c.status == WORKING).values(status=FAILED, error=message))
    return result.rowcount > 0
