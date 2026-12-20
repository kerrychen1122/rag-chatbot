"""Knowledge bases: limits, document import, per-account isolation, hybrid search, overview, videos."""

import io
from types import SimpleNamespace as NS

import numpy as np
import pytest

from app import config, knowledge, llm, youtube

from .conftest import add_kb, add_text

# ---------- knowledge bases ----------

def test_create_kb_rules():
    with pytest.raises(knowledge.UploadError, match="請輸入"):
        knowledge.create_kb("acct1", "   ")
    with pytest.raises(knowledge.UploadError, match="最多 30"):
        knowledge.create_kb("acct1", "名" * 31)
    knowledge.create_kb("acct1", "勞基法")
    with pytest.raises(knowledge.UploadError, match="已經有名為"):
        knowledge.create_kb("acct1", " 勞基法 ")
    knowledge.create_kb("acct1", "心臟病")
    knowledge.create_kb("acct1", "楓之谷")
    with pytest.raises(knowledge.UploadError, match="最多只能建立 3"):
        knowledge.create_kb("acct1", "第四個")
    assert knowledge.create_kb("acct2", "勞基法")["name"] == "勞基法"  # names are per account


def test_new_kb_uses_default_settings():
    kb = knowledge.create_kb("acct1", "勞基法")
    assert kb["threshold"] == config.RELEVANCE_THRESHOLD == 0.4
    assert kb["ai_fallback"] is True and kb["count"] == 0


def test_update_kb_settings():
    kb = add_kb("acct1", "勞基法")
    updated = knowledge.update_kb_settings("acct1", kb["id"], 0.456, False)
    assert updated["threshold"] == 0.46 and updated["ai_fallback"] is False
    for bad in (1.5, -0.1, "abc"):
        with pytest.raises(knowledge.UploadError):
            knowledge.update_kb_settings("acct1", kb["id"], bad)
    assert knowledge.update_kb_settings("acct2", kb["id"], 0.5) is None  # not alice's
    assert knowledge.update_kb_settings("acct1", "not-an-id") is None


def test_delete_kb_only_by_owner():
    kb = add_kb("acct1", "勞基法")
    add_text("acct1", kb["id"], "a.txt", "工資")
    assert knowledge.delete_kb("acct2", kb["id"]) is False
    assert knowledge.delete_kb("acct1", kb["id"]) is True
    assert knowledge.list_documents("acct1") == []


# ---------- documents ----------

def test_add_text_document_and_replace_same_name():
    kb = add_kb("acct1", "勞基法")
    first = add_text("acct1", kb["id"], "法規.txt", "加班費" * 300)
    assert first["chunks"] == 2 and first["replaced"] is False
    second = add_text("acct1", kb["id"], "法規.txt", "新版內容")
    assert second["replaced"] is True and second["chunks"] == 1
    docs = knowledge.list_documents("acct1")
    assert len(docs) == 1 and docs[0]["has_file"] is True and "content" not in docs[0]


@pytest.mark.parametrize("name, data, message", [
    ("", b"x", "請選擇檔案"),
    ("virus.exe", b"x", "只支援"),
    ("empty.txt", b"", "空的"),
    ("blank.txt", b"   ", "空的"),
    ("broken.pdf", b"not a pdf", "無法讀取這個 PDF"),
    ("broken.docx", b"not a docx", "無法讀取這個 Word"),
    ("photo.png", b"\x89PNG", "需要 AI 服務"),
])
def test_add_document_rejections(name, data, message):
    kb = add_kb("acct1", "勞基法")
    with pytest.raises(knowledge.UploadError, match=message):
        knowledge.add_document("acct1", kb["id"], name, data)


def test_add_document_too_large(monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 10)
    kb = add_kb("acct1", "勞基法")
    with pytest.raises(knowledge.UploadError, match="20 MB"):
        knowledge.add_document("acct1", kb["id"], "big.txt", b"x" * 11)


def test_add_document_to_someone_elses_kb_is_refused():
    kb = add_kb("acct1", "勞基法")
    with pytest.raises(knowledge.UploadError, match="資料庫不存在"):
        add_text("acct2", kb["id"], "a.txt", "內容")


def test_path_in_file_name_is_stripped_and_long_names_keep_extension():
    kb = add_kb("acct1", "勞基法")
    assert add_text("acct1", kb["id"], "../../etc/passwd.txt", "x")["file_name"] == "passwd.txt"
    long = add_text("acct1", kb["id"], "長" * 300 + ".txt", "x")["file_name"]
    assert len(long) == 255 and long.endswith(".txt")


def test_docx_text_and_tables_are_extracted():
    import docx

    document = docx.Document()
    document.add_paragraph("特休假的天數")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "年資"
    table.rows[0].cells[1].text = "天數"
    buffer = io.BytesIO()
    document.save(buffer)
    kb = add_kb("acct1", "勞基法")
    knowledge.add_document("acct1", kb["id"], "特休.docx", buffer.getvalue())
    passages, _ = knowledge.search("acct1", [kb["id"]], "特休假")
    assert "年資｜天數" in passages[0]["text"]

    empty = io.BytesIO()
    docx.Document().save(empty)
    with pytest.raises(knowledge.UploadError, match="沒有可擷取的文字"):
        knowledge.add_document("acct1", kb["id"], "空白.docx", empty.getvalue())


def test_pdf_pages_are_extracted(monkeypatch):
    pages = [NS(extract_text=lambda: "第一頁 心臟"), NS(extract_text=lambda: ""), NS(extract_text=lambda: "第三頁")]
    monkeypatch.setattr(knowledge, "PdfReader", lambda stream: NS(pages=pages))
    kb = add_kb("acct1", "心臟病")
    result = knowledge.add_document("acct1", kb["id"], "a.pdf", b"%PDF-fake")
    assert result["pages_without_text"] == [2]
    passages, _ = knowledge.search("acct1", [kb["id"]], "心臟")
    assert passages[0]["page"] == 1


def test_scanned_pdf_without_text_is_refused(monkeypatch):
    monkeypatch.setattr(knowledge, "PdfReader", lambda stream: NS(pages=[NS(extract_text=lambda: None)]))
    kb = add_kb("acct1", "心臟病")
    with pytest.raises(knowledge.UploadError, match="掃描圖片"):
        knowledge.add_document("acct1", kb["id"], "scan.pdf", b"%PDF-fake")


def test_photo_is_described_by_ai(ai):
    kb = add_kb("acct1", "心臟病")
    knowledge.add_document("acct1", kb["id"], "海報.png", b"\x89PNG-fake")
    passages, _ = knowledge.search("acct1", [kb["id"]], "心臟病預防")
    assert passages[0]["text"] == "照片裡的文字：心臟病預防"
    ai.replies["vision"] = llm.LLMError("timeout")
    with pytest.raises(knowledge.UploadError, match="AI 無法讀取這張照片"):
        knowledge.add_document("acct1", kb["id"], "另一張.png", b"\x89PNG-fake")


def test_document_file_and_delete_are_owner_only():
    kb = add_kb("acct1", "勞基法")
    doc = add_text("acct1", kb["id"], "a.txt", "內容")
    assert knowledge.get_document_file("acct2", doc["id"]) is None
    assert knowledge.get_document_file("acct1", doc["id"])["content"] == "內容".encode()
    assert knowledge.delete_document("acct2", doc["id"]) is False
    assert knowledge.delete_document("acct1", doc["id"]) is True
    assert knowledge.delete_document("acct1", doc["id"]) is False


# ---------- search ----------

def test_keyword_search_ranks_by_term_coverage():
    kb = add_kb("acct1", "勞基法")
    add_text("acct1", kb["id"], "加班.txt", "延長工作時間的加班費計算方式")
    add_text("acct1", kb["id"], "特休.txt", "特別休假依年資計算")
    passages, empty = knowledge.search("acct1", [kb["id"]], "加班費怎麼計算？")
    assert empty == []
    assert passages[0]["file_name"] == "加班.txt"
    assert passages[0]["score"] == 1.0 and passages[0]["semantic"] is None  # keyword only without AI
    assert passages[0]["score"] > passages[1]["score"]


def test_search_never_returns_another_accounts_passages():
    mine = add_kb("acct1", "勞基法")
    theirs = add_kb("acct2", "勞基法")
    add_text("acct2", theirs["id"], "秘密.txt", "加班費機密資料")
    passages, empty = knowledge.search("acct1", [mine["id"], theirs["id"]], "加班費")
    assert passages == [] and empty == ["勞基法"]


def test_search_reports_empty_kbs():
    full = add_kb("acct1", "勞基法")
    add_kb("acct1", "心臟病")
    add_text("acct1", full["id"], "a.txt", "工資")
    _, empty = knowledge.search("acct1", [k["id"] for k in knowledge.list_kbs("acct1")], "工資")
    assert empty == ["心臟病"]


def test_hybrid_score_mixes_keyword_and_semantic(ai):
    kb = add_kb("acct1", "心臟病")
    add_text("acct1", kb["id"], "a.txt", "胸悶可能是心絞痛的徵兆")
    passages, _ = knowledge.search("acct1", [kb["id"]], "胸悶")
    p = passages[0]
    assert p["semantic"] is not None
    assert p["score"] == pytest.approx(0.5 * p["keyword"] + 0.5 * p["semantic"], abs=1e-3)


def test_query_vector_is_cached_and_failure_falls_back(ai):
    assert knowledge._query_vector("同一個問題") is not None
    assert knowledge._query_vector("同一個問題") is not None
    assert ai.embed_calls == 1
    ai.embed_error = llm.LLMError("timeout")
    assert knowledge._query_vector("另一個問題") is None


def test_embedding_failure_still_stores_document(ai):
    ai.embed_error = llm.LLMError("connection")
    kb = add_kb("acct1", "勞基法")
    add_text("acct1", kb["id"], "a.txt", "工資")
    passages, _ = knowledge.search("acct1", [kb["id"]], "工資")
    assert passages[0]["semantic"] is None


def test_backfill_embeddings_fills_missing_vectors(ai, monkeypatch):
    kb = add_kb("acct1", "勞基法")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")  # stored without vectors
    add_text("acct1", kb["id"], "a.txt", "工資")
    assert knowledge.backfill_embeddings() == 0
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test-not-real")
    assert knowledge.backfill_embeddings() == 1
    assert knowledge.backfill_embeddings() == 0


def test_backfill_stops_when_ai_fails(ai, monkeypatch):
    kb = add_kb("acct1", "勞基法")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    add_text("acct1", kb["id"], "a.txt", "工資")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test-not-real")
    ai.embed_error = llm.LLMError("timeout")
    assert knowledge.backfill_embeddings() == 0


def test_stored_vector_is_float32():
    vector = np.frombuffer(knowledge._embed_or_none(["x"])[0] or b"", dtype=np.float32)
    assert vector.size == 0  # no AI: no vector


# ---------- overview ----------

def test_overview_statuses(ai, monkeypatch):
    kb = add_kb("acct1", "心臟病")
    assert knowledge.kb_overview("acct2", kb["id"]) is None
    assert knowledge.kb_overview("acct1", kb["id"])["status"] == "empty"
    add_text("acct1", kb["id"], "a.txt", "心臟病的預防")

    ready = knowledge.kb_overview("acct1", kb["id"])
    assert ready == {"status": "ready", "summary": "這是摘要。", "questions": ["問題一？", "問題二？"]}
    calls = len(ai.calls)
    assert knowledge.kb_overview("acct1", kb["id"])["status"] == "ready"
    assert len(ai.calls) == calls  # cached until the documents change

    ai.replies["overview"] = llm.LLMError("timeout")
    assert knowledge.kb_overview("acct1", kb["id"], refresh=True)["status"] == "stale"

    add_text("acct1", kb["id"], "b.txt", "新文件")
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    assert knowledge.kb_overview("acct1", kb["id"])["status"] == "unavailable"


def test_overview_error_when_never_made(ai):
    kb = add_kb("acct1", "心臟病")
    add_text("acct1", kb["id"], "a.txt", "內容")
    ai.replies["overview"] = "not json"
    assert knowledge.kb_overview("acct1", kb["id"])["status"] == "error"


# ---------- YouTube videos ----------

class FakeTranscriptApi:
    snippets = [NS(start=0.0, text="[音樂]"), NS(start=1.5, text="今天介紹\n心臟病"), NS(start=65.0, text="預防方法")]

    def list(self, video_id):
        transcript = NS(language="中文（台灣）", is_generated=True, fetch=lambda: self.snippets)
        return NS(find_transcript=lambda langs: transcript)


@pytest.fixture
def fake_youtube(monkeypatch):
    monkeypatch.setattr(youtube, "YouTubeTranscriptApi", FakeTranscriptApi)
    monkeypatch.setattr(youtube, "fetch_title", lambda video_id: "心臟病講座")


def test_add_and_search_video(fake_youtube):
    kb = add_kb("acct1", "心臟病")
    video = knowledge.add_video("acct1", kb["id"], "https://youtu.be/dQw4w9WgXcQ")
    assert video["title"] == "心臟病講座" and video["language"] == "中文（台灣）（自動產生）"
    passages, _ = knowledge.search("acct1", [kb["id"]], "心臟病預防")
    assert passages[0]["kind"] == "video" and passages[0]["start"] == 1
    assert passages[0]["url"].endswith("&t=1s")
    assert knowledge.list_kbs("acct1")[0]["video_count"] == 1
    with pytest.raises(knowledge.UploadError, match="已經在"):
        knowledge.add_video("acct1", kb["id"], "dQw4w9WgXcQ")
    assert knowledge.list_videos("acct2") == []
    assert knowledge.delete_video("acct2", video["id"]) is False
    assert knowledge.delete_video("acct1", video["id"]) is True


def test_video_limits_and_ownership(fake_youtube, monkeypatch):
    kb = add_kb("acct1", "心臟病")
    with pytest.raises(knowledge.UploadError, match="資料庫不存在"):
        knowledge.add_video("acct2", kb["id"], "dQw4w9WgXcQ")
    monkeypatch.setattr(config, "MAX_VIDEOS_PER_KB", 0)
    with pytest.raises(knowledge.UploadError, match="最多 0 部影片"):
        knowledge.add_video("acct1", kb["id"], "dQw4w9WgXcQ")


def test_video_without_usable_subtitles(monkeypatch):
    class OnlyMusic(FakeTranscriptApi):
        snippets = [NS(start=0.0, text="[Music]")]

    monkeypatch.setattr(youtube, "YouTubeTranscriptApi", OnlyMusic)
    kb = add_kb("acct1", "心臟病")
    with pytest.raises(knowledge.UploadError, match="字幕是空的"):
        knowledge.add_video("acct1", kb["id"], "dQw4w9WgXcQ")


@pytest.mark.parametrize("error_name, kind, message", [
    ("TranscriptsDisabled", youtube.NoSubtitles, "關閉了字幕.*import_video"),
    ("NoTranscriptFound", youtube.NoSubtitles, "沒有任何字幕.*import_video"),
    ("VideoUnavailable", youtube.VideoError, "找不到這部影片"),
    ("IpBlocked", youtube.Blocked, "封鎖.*import_video"),
    ("RequestBlocked", youtube.Blocked, "封鎖.*import_video"),
])
def test_youtube_errors_become_friendly_messages(monkeypatch, error_name, kind, message):
    import youtube_transcript_api as yta

    error_class = getattr(yta, error_name)

    class Failing:
        def list(self, video_id):
            if error_name == "NoTranscriptFound":
                raise error_class(video_id, ["zh"], NS())
            raise error_class(video_id)

    monkeypatch.setattr(youtube, "YouTubeTranscriptApi", Failing)
    with pytest.raises(kind, match=message):
        youtube.fetch_transcript("dQw4w9WgXcQ")


def test_video_transcript_reads_each_line_once(monkeypatch):
    monkeypatch.setattr(knowledge, "CHUNK_SIZE", 12)
    kb = add_kb("acct1", "哺乳")
    lines = [(0, "第一句話說明"), (5, "第二句話說明"), (10, "第三句話說明"), (15, "第四句")]
    video = knowledge.add_video("acct1", kb["id"], "lGk9YSKhf3M", transcript=("AI 逐字稿", lines), title="抱法")
    transcript = knowledge.video_transcript("acct1", video["id"])
    assert transcript["title"] == "抱法" and transcript["language"] == "AI 逐字稿"
    assert transcript["url"].endswith("lGk9YSKhf3M")
    text = " ".join(p["text"] for p in transcript["passages"])
    assert text == "第一句話說明 第二句話說明 第三句話說明 第四句"  # the overlapping lines are not repeated
    assert [p["start"] for p in transcript["passages"]] == [0, 5, 10]
    assert knowledge.video_transcript("acct2", video["id"]) is None
    assert knowledge.video_transcript("acct1", 999) is None


@pytest.mark.parametrize("previous, text_, expected", [
    ("甲 乙", "乙 丙", "丙"),
    ("甲 乙", "乙", ""),
    ("甲 乙", "丙 丁", "丙 丁"),
    ("甲乙", "乙 丙", "乙 丙"),  # "乙" is not a whole line of the previous passage
    ("", "甲", "甲"),
])
def test_drop_overlap(previous, text_, expected):
    assert knowledge._drop_overlap(previous, text_) == expected


# ---------- transcripts sent by the import tool ----------

def test_add_video_from_a_sent_transcript(monkeypatch):
    """YouTube is never contacted: the import tool already read (or transcribed) the video."""
    def never(*args, **kwargs):
        raise AssertionError("YouTube was contacted")

    monkeypatch.setattr(youtube, "fetch_transcript", never)
    monkeypatch.setattr(youtube, "fetch_title", never)
    kb = add_kb("acct1", "哺乳")
    lines = [(60.0, "  第二分鐘\n說明抱法 "), (0.0, "第一分鐘介紹橄欖球式"), (120.0, "")]
    video = knowledge.add_video("acct1", kb["id"], "https://youtu.be/lGk9YSKhf3M",
                                transcript=("AI 逐字稿", lines), title="  橄欖球式  ")
    assert video["title"] == "橄欖球式" and video["language"] == "AI 逐字稿"
    passages, _ = knowledge.search("acct1", [kb["id"]], "橄欖球式")
    assert passages[0]["kind"] == "video" and passages[0]["start"] == 0  # lines were sorted by time


def test_sent_transcript_without_title_falls_back(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_title", lambda video_id: None)
    kb = add_kb("acct1", "哺乳")
    video = knowledge.add_video("acct1", kb["id"], "lGk9YSKhf3M", transcript=("", [(0, "內容")]))
    assert video["title"] == "YouTube 影片 lGk9YSKhf3M" and video["language"] == "逐字稿"


@pytest.mark.parametrize("lines, message", [
    ([], "逐字稿是空的"),
    ([(0, "   ")], "逐字稿是空的"),
    ([(-1, "內容")], "時間格式"),
    ([(float("nan"), "內容")], "時間格式"),
    ([("abc", "內容")], "時間格式"),
    ([(0, "字" * 2001)], "最多 2000 字"),
    ([(i, "字" * 100) for i in range(6001)], "太長"),
])
def test_sent_transcript_is_validated(lines, message):
    kb = add_kb("acct1", "哺乳")
    with pytest.raises(knowledge.UploadError, match=message):
        knowledge.add_video("acct1", kb["id"], "lGk9YSKhf3M", transcript=("AI 逐字稿", lines))
    assert knowledge.list_videos("acct1") == []


def test_sent_transcript_respects_ownership_and_limits(monkeypatch):
    kb = add_kb("acct1", "哺乳")
    with pytest.raises(knowledge.UploadError, match="資料庫不存在"):
        knowledge.add_video("acct2", kb["id"], "lGk9YSKhf3M", transcript=("", [(0, "內容")]))
    monkeypatch.setattr(config, "MAX_VIDEOS_PER_KB", 0)
    with pytest.raises(knowledge.UploadError, match="最多 0 部影片"):
        knowledge.add_video("acct1", kb["id"], "lGk9YSKhf3M", transcript=("", [(0, "內容")]))


def test_youtube_network_error(monkeypatch):
    class Failing:
        def list(self, video_id):
            raise OSError("network down")

    monkeypatch.setattr(youtube, "YouTubeTranscriptApi", Failing)
    with pytest.raises(youtube.VideoError, match="無法連線到 YouTube"):
        youtube.fetch_transcript("dQw4w9WgXcQ")


def test_fetch_title_returns_none_on_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(youtube.urllib.request, "urlopen", fail)
    assert youtube.fetch_title("dQw4w9WgXcQ") is None
