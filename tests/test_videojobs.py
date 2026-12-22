"""The video queue: videos YouTube blocks the website from reading wait for the worker on the user's computer.
Nothing here contacts YouTube."""

import time

import pytest
from fastapi.testclient import TestClient
from requests import HTTPError
from sqlalchemy import select, update
from youtube_transcript_api import PoTokenRequired, YouTubeDataUnparsable, YouTubeRequestFailed

from app import accounts, config, knowledge, main, videojobs, youtube

from .conftest import add_kb

TOKEN = "w" * 40
URL = "https://www.youtube.com/watch?v=lGk9YSKhf3M"
LINES = [[0, "橄欖球式抱法"], [12.3, "注意寶寶的身體"]]


@pytest.fixture
def worker_on(monkeypatch):
    monkeypatch.setattr(config, "WORKER_TOKEN", TOKEN)


@pytest.fixture
def worker() -> TestClient:
    c = TestClient(main.app)
    c.headers["Authorization"] = f"Bearer {TOKEN}"
    return c


@pytest.fixture
def blocked(monkeypatch):
    def refuse(video_id):
        raise youtube.Blocked(youtube.BLOCKED_MESSAGE)

    monkeypatch.setattr(youtube, "fetch_transcript", refuse)


def _job(job_id):
    with knowledge.engine().connect() as conn:
        return conn.execute(select(knowledge.video_jobs).where(knowledge.video_jobs.c.id == job_id)).mappings().first()


# ---------- queueing from the website ----------

def test_a_blocked_video_is_queued(alice_client, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    response = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL})
    assert response.status_code == 202
    body = response.json()
    assert body["queued"] and body["worker_online"] is False
    assert body["job"]["status"] == "queued" and body["job"]["kb_name"] == "哺乳"
    listing = alice_client.get("/api/video-jobs").json()
    assert listing["enabled"] and [j["video_id"] for j in listing["jobs"]] == ["lGk9YSKhf3M"]


def test_a_video_without_subtitles_is_queued(alice_client, worker_on, monkeypatch):
    def none(video_id):
        raise youtube.NoSubtitles(youtube.NO_SUBTITLES_MESSAGE)

    monkeypatch.setattr(youtube, "fetch_transcript", none)
    kb = add_kb("acct2", "哺乳")
    assert alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).status_code == 202


@pytest.mark.parametrize("error", [
    YouTubeRequestFailed("kJEKzr9rqls", HTTPError("429 Too Many Requests")),
    YouTubeDataUnparsable("kJEKzr9rqls"),
    PoTokenRequired("kJEKzr9rqls"),
    ConnectionError("no route"),
])
def test_a_video_youtube_answers_oddly_for_is_queued(alice_client, worker_on, monkeypatch, error):
    """Cloud servers are not always told "blocked": other failures used to stop at 「請稍後再試」."""
    def fail(self, video_id):
        raise error

    monkeypatch.setattr(youtube.YouTubeTranscriptApi, "list", fail)
    kb = add_kb("acct2", "婦產")
    response = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": "https://youtu.be/kJEKzr9rqls"})
    assert response.status_code == 202 and response.json()["job"]["status"] == "queued"


def test_without_a_worker_the_old_message_stays(alice_client, blocked):
    kb = add_kb("acct2", "哺乳")
    response = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL})
    assert response.status_code == 400 and "封鎖" in response.json()["error"]
    assert alice_client.get("/api/video-jobs").json() == {"enabled": False, "worker_online": False, "jobs": []}


def test_other_video_errors_are_not_queued(alice_client, worker_on, monkeypatch):
    def gone(video_id):
        raise youtube.VideoError("找不到這部影片")

    monkeypatch.setattr(youtube, "fetch_transcript", gone)
    kb = add_kb("acct2", "哺乳")
    response = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL})
    assert response.status_code == 400 and response.json()["error"] == "找不到這部影片"


def test_a_queue_refusal_is_shown(alice_client, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL})
    response = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL})
    assert response.status_code == 400 and "排隊清單" in response.json()["error"]


def test_enqueue_checks(worker_on):
    kb = add_kb("acct2", "哺乳")
    with pytest.raises(videojobs.JobError, match="資料庫不存在"):
        videojobs.enqueue("acct1", kb["id"], URL)  # someone else's KB
    with pytest.raises(youtube.VideoError):
        videojobs.enqueue("acct2", kb["id"], "not a link")
    knowledge.add_video("acct2", kb["id"], URL, transcript=("中文", [(0, "字幕")]))
    with pytest.raises(videojobs.JobError, match="已經在「哺乳」裡"):
        videojobs.enqueue("acct2", kb["id"], URL)


def test_enqueue_limits(worker_on, monkeypatch):
    kb = add_kb("acct2", "哺乳")
    ids = ["aaaaaaaaaa" + c for c in "ABCDEF"]
    for video_id in ids[:5]:
        videojobs.enqueue("acct2", kb["id"], video_id)
    with pytest.raises(videojobs.JobError, match="最多 5 部"):
        videojobs.enqueue("acct2", kb["id"], ids[5])
    # videos already in the KB and the ones waiting count together against the per-KB limit
    other = add_kb("acct1", "勞基法")
    monkeypatch.setattr(config, "MAX_VIDEOS_PER_KB", 1)
    knowledge.add_video("acct1", other["id"], URL, transcript=("中文", [(0, "字幕")]))
    with pytest.raises(videojobs.JobError, match="最多 1 部影片"):
        videojobs.enqueue("acct1", other["id"], ids[0])


def test_a_failed_video_can_be_queued_again(worker_on):
    kb = add_kb("acct2", "哺乳")
    job = videojobs.enqueue("acct2", kb["id"], URL)
    videojobs.claim()
    videojobs.fail(job["id"], "下載失敗")
    videojobs.enqueue("acct2", kb["id"], URL)
    jobs = videojobs.list_jobs("acct2")
    assert [(j["status"], j["error"]) for j in jobs] == [("queued", None)]  # the failed one was replaced


# ---------- the worker's endpoints ----------

def test_worker_needs_its_token(client, worker_on):
    assert client.post("/api/worker/claim").status_code == 401
    assert client.post("/api/worker/claim", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post("/api/worker/claim", headers={"Authorization": TOKEN}).status_code == 401  # no "Bearer"


def test_worker_disabled_without_a_token(worker):
    assert worker.post("/api/worker/claim").status_code == 401


def test_a_login_session_is_not_a_worker(alice_client, worker_on):
    assert alice_client.post("/api/worker/claim").status_code == 401


def test_the_whole_round_trip(alice_client, worker, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    job = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).json()["job"]

    claimed = worker.post("/api/worker/claim").json()["job"]
    assert claimed == {"id": job["id"], "video_id": "lGk9YSKhf3M", "url": URL}
    assert worker.post("/api/worker/claim").json()["job"] is None  # handed out once only
    listing = alice_client.get("/api/video-jobs").json()
    assert listing["worker_online"] and listing["jobs"][0]["status"] == "working"

    video = worker.post(f"/api/worker/jobs/{job['id']}/done", json={
        "title": "橄欖球式", "language": "AI 逐字稿（本機 Whisper）", "duration": 51, "lines": LINES,
        "transcription": {"model": "whisper-local", "seconds": 51}}).json()
    assert video["title"] == "橄欖球式" and video["kb_id"] == kb["id"]
    assert alice_client.get("/api/video-jobs").json()["jobs"] == []  # the job is gone, the video is there
    assert [v["title"] for v in alice_client.get("/api/videos").json()] == ["橄欖球式"]
    row = next(k for k in alice_client.get("/api/usage").json()["by_kind"] if k["kind"] == "transcribe")
    assert row["calls"] == 1 and row["cost"] == 0  # local Whisper is free


def test_worker_reports_a_failure(alice_client, worker, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    job = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).json()["job"]
    worker.post("/api/worker/claim")
    assert worker.post(f"/api/worker/jobs/{job['id']}/fail", json={"error": "下載影片音訊失敗：私人影片"}).json() == {"ok": True}
    failed = alice_client.get("/api/video-jobs").json()["jobs"][0]
    assert failed["status"] == "failed" and failed["error"] == "下載影片音訊失敗：私人影片"
    # only a job in progress can fail
    assert worker.post(f"/api/worker/jobs/{job['id']}/fail", json={"error": "x"}).status_code == 404


def test_done_for_a_cancelled_job(alice_client, worker, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    job = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).json()["job"]
    worker.post("/api/worker/claim")
    assert alice_client.delete(f"/api/video-jobs/{job['id']}").json() == {"ok": True}
    response = worker.post(f"/api/worker/jobs/{job['id']}/done", json={"lines": LINES})
    assert response.status_code == 404 and "取消" in response.json()["error"]
    assert alice_client.get("/api/videos").json() == []


def test_done_for_a_job_not_in_progress(alice_client, worker, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    job = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).json()["job"]
    response = worker.post(f"/api/worker/jobs/{job['id']}/done", json={"lines": LINES})
    assert response.status_code == 404 and "不在處理中" in response.json()["error"]


def test_done_refused_by_the_knowledge_base_marks_the_job_failed(alice_client, worker, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    job = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).json()["job"]
    worker.post("/api/worker/claim")
    response = worker.post(f"/api/worker/jobs/{job['id']}/done", json={"lines": []})
    assert response.status_code == 400 and "逐字稿是空的" in response.json()["error"]
    failed = alice_client.get("/api/video-jobs").json()["jobs"][0]
    assert failed["status"] == "failed" and "逐字稿是空的" in failed["error"]


def test_done_with_an_unexpected_error(alice_client, worker, worker_on, blocked, monkeypatch):
    kb = add_kb("acct2", "哺乳")
    job = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).json()["job"]
    worker.post("/api/worker/claim")

    def boom(*args, **kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(knowledge, "add_video", boom)
    assert worker.post(f"/api/worker/jobs/{job['id']}/done", json={"lines": LINES}).status_code == 500
    assert _job(job["id"])["status"] == "failed"


# ---------- claiming ----------

def test_claim_hands_out_the_oldest_first(worker_on):
    kb = add_kb("acct2", "哺乳")
    first = videojobs.enqueue("acct2", kb["id"], "aaaaaaaaaaA")
    second = videojobs.enqueue("acct2", kb["id"], "aaaaaaaaaaB")
    assert [videojobs.claim()["id"], videojobs.claim()["id"]] == [first["id"], second["id"]]
    assert _job(first["id"])["attempts"] == 1


def test_an_idle_worker_does_not_query_the_database(worker_on, monkeypatch):
    assert videojobs.claim() is None  # looks once (e.g. after a restart) and finds nothing
    monkeypatch.setattr(videojobs, "engine", lambda: pytest.fail("database queried"))
    assert videojobs.claim() is None
    assert videojobs.worker_online()


def test_a_job_in_progress_keeps_the_worker_looking(worker_on):
    kb = add_kb("acct2", "哺乳")
    videojobs.enqueue("acct2", kb["id"], URL)
    videojobs.claim()
    videojobs.claim()  # nothing queued, but a job is in progress: it might go stale
    assert videojobs._maybe_pending


def test_a_new_video_wakes_the_queue(worker_on):
    assert videojobs.claim() is None and not videojobs._maybe_pending
    kb = add_kb("acct2", "哺乳")
    job = videojobs.enqueue("acct2", kb["id"], URL)
    assert videojobs.claim()["id"] == job["id"]


def _age(job_id, seconds):
    with knowledge.engine().begin() as conn:
        conn.execute(update(knowledge.video_jobs).where(knowledge.video_jobs.c.id == job_id)
                     .values(claimed_at=int(time.time()) - seconds))


def test_a_stale_job_is_handed_out_again_then_given_up(worker_on):
    kb = add_kb("acct2", "哺乳")
    job = videojobs.enqueue("acct2", kb["id"], URL)
    videojobs.claim()
    _age(job["id"], videojobs.STALE_SECONDS + 1)
    assert videojobs.claim()["id"] == job["id"]  # the first worker stopped: try again
    _age(job["id"], videojobs.STALE_SECONDS + 1)
    assert videojobs.claim() is None
    failed = _job(job["id"])
    assert failed["status"] == "failed" and "太久沒有回應" in failed["error"]


def test_a_job_taken_by_another_worker_is_skipped(worker_on, monkeypatch):
    """Two workers asking at once: the compare-and-set UPDATE lets only one take a job."""
    kb = add_kb("acct2", "哺乳")
    first = videojobs.enqueue("acct2", kb["id"], "aaaaaaaaaaA")
    second = videojobs.enqueue("acct2", kb["id"], "aaaaaaaaaaB")
    real_update = videojobs.update
    raced = []

    def racing_update(table):
        if not raced:  # just before our UPDATE, the other worker takes the first job
            raced.append(True)
            with knowledge.engine().begin() as conn:
                conn.execute(real_update(table).where(table.c.id == first["id"]).values(status="working"))
        return real_update(table)

    monkeypatch.setattr(videojobs, "_requeue_stale", lambda conn, now: None)
    monkeypatch.setattr(videojobs, "update", racing_update)
    assert videojobs.claim()["id"] == second["id"]


# ---------- the user's side ----------

def test_only_the_owner_can_cancel(alice_client, admin_client, worker_on, blocked):
    kb = add_kb("acct2", "哺乳")
    job = alice_client.post("/api/videos", json={"kb_id": kb["id"], "url": URL}).json()["job"]
    assert admin_client.get("/api/video-jobs").json()["jobs"] == []
    assert admin_client.delete(f"/api/video-jobs/{job['id']}").status_code == 404
    assert alice_client.delete(f"/api/video-jobs/{job['id']}").status_code == 200
    assert alice_client.delete(f"/api/video-jobs/{job['id']}").status_code == 404


def test_deleting_the_kb_or_account_removes_its_jobs(worker_on):
    kb = add_kb("acct2", "哺乳")
    job = videojobs.enqueue("acct2", kb["id"], URL)
    knowledge.delete_kb("acct2", kb["id"])
    assert _job(job["id"]) is None

    kb = add_kb("acct2", "哺乳")
    job = videojobs.enqueue("acct2", kb["id"], URL)
    accounts.delete("acct2", "acct1")
    assert _job(job["id"]) is None


def test_short_worker_tokens_are_ignored(monkeypatch):
    import importlib

    monkeypatch.setenv("WORKER_TOKEN", "too-short")
    try:
        assert importlib.reload(config).WORKER_TOKEN == ""
        monkeypatch.setenv("WORKER_TOKEN", TOKEN)
        assert importlib.reload(config).WORKER_TOKEN == TOKEN
    finally:
        monkeypatch.delenv("WORKER_TOKEN")
        importlib.reload(config)
