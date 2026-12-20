"""tools/import_video.py: the import tool run on the user's own computer. Nothing here contacts YouTube or OpenAI."""

import importlib.util
import io
import subprocess
import urllib.error
from pathlib import Path
from types import SimpleNamespace as NS

import imageio_ffmpeg
import pytest

from app import config, youtube

_spec = importlib.util.spec_from_file_location("import_video", config.BASE_DIR / "tools" / "import_video.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

URL = "https://www.youtube.com/watch?v=lGk9YSKhf3M"


class FakeTranscriber:
    """Stands in for OpenAI's client.audio.transcriptions.create."""

    def __init__(self, texts: dict[str, str], fail_first: set[str] = frozenset(), always_fail: set[str] = frozenset()):
        self.texts, self.fail_first, self.always_fail = texts, set(fail_first), set(always_fail)
        self.calls = []
        self.audio = NS(transcriptions=NS(create=self.create))

    def create(self, model, file, **kwargs):
        name = Path(file.name).name
        self.calls.append((name, model, kwargs))
        if name in self.always_fail or name in self.fail_first:
            self.fail_first.discard(name)
            raise RuntimeError("timeout")
        return NS(text=self.texts[name], usage=NS(type="tokens", input_tokens=100, output_tokens=20))


class FakeSite:
    def __init__(self, kbs=({"id": 7, "name": "哺乳"},), login_error=None):
        self.kbs, self.login_error, self.uploaded = list(kbs), login_error, None

    def login(self, username, password):
        if self.login_error:
            raise tool.ToolError(self.login_error)

    def find_kb(self, name):
        return tool.Site.find_kb(NS(call=lambda method, path: self.kbs), name)

    def upload(self, kb_id, url, title, language, lines, duration=None, transcription=None):
        self.uploaded = {"kb_id": kb_id, "url": url, "title": title, "language": language, "lines": lines,
                         "duration": duration, "transcription": transcription}
        return {"title": title or "影片", "language": language, "chunks": 1, "url": url}


def _pieces(tmp_path, *names):
    pieces = []
    for i, name in enumerate(names):
        path = tmp_path / name
        path.write_bytes(b"audio")
        pieces.append((i * 60.0, path))
    return pieces


# ---------- transcribing ----------

def test_transcribe_keeps_each_piece_start_time(tmp_path):
    client = FakeTranscriber({"a.mp3": " 第一段\n說明 ", "b.mp3": "第二段", "c.mp3": "  "})
    lines = tool.transcribe(_pieces(tmp_path, "a.mp3", "b.mp3", "c.mp3"), client, model="m", languages=["zh"])
    assert lines == [(0.0, "第一段 說明"), (60.0, "第二段")]  # the silent piece is dropped
    assert {call[1] for call in client.calls} == {"m"} and client.calls[0][2] == {"languages": ["zh"]}


def test_transcribe_retries_a_failed_piece_once(tmp_path):
    client = FakeTranscriber({"a.mp3": "內容"}, fail_first={"a.mp3"})
    assert tool.transcribe(_pieces(tmp_path, "a.mp3"), client) == [(0.0, "內容")]
    assert len(client.calls) == 2


def test_transcribe_gives_up_after_the_retry(tmp_path):
    client = FakeTranscriber({"a.mp3": "內容", "b.mp3": "x"}, always_fail={"b.mp3"})
    with pytest.raises(tool.ToolError, match="第 2 分鐘失敗"):
        tool.transcribe(_pieces(tmp_path, "a.mp3", "b.mp3"), client)


# ---------- cutting the audio (real ffmpeg, a generated tone) ----------

def test_split_audio_into_minute_pieces(tmp_path):
    audio = tmp_path / "tone.wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=130", str(audio)], check=True)
    pieces = tool.split_audio(audio, tmp_path)
    assert [round(start) for start, _ in pieces] == [0, 60, 120]
    assert all(path.exists() and path.suffix == ".mp3" for _, path in pieces)


def test_split_audio_reports_ffmpeg_errors(tmp_path):
    broken = tmp_path / "broken.webm"
    broken.write_bytes(b"not audio")
    with pytest.raises(tool.ToolError, match="切割音訊失敗"):
        tool.split_audio(broken, tmp_path)


# ---------- subtitles ----------

def test_read_subtitles(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda video_id: ("中文", [(0.0, "字幕")]))
    assert tool.read_subtitles("lGk9YSKhf3M") == ("中文", [(0.0, "字幕")])


def test_no_subtitles_means_transcribe(monkeypatch):
    def none(video_id):
        raise youtube.NoSubtitles("沒有字幕")

    monkeypatch.setattr(youtube, "fetch_transcript", none)
    assert tool.read_subtitles("lGk9YSKhf3M") is None


def test_other_youtube_problems_stop_the_import(monkeypatch):
    def gone(video_id):
        raise youtube.VideoError("找不到這部影片")

    monkeypatch.setattr(youtube, "fetch_transcript", gone)
    with pytest.raises(tool.ToolError, match="找不到這部影片"):
        tool.read_subtitles("lGk9YSKhf3M")


# ---------- the whole import ----------

def test_run_with_subtitles_costs_nothing(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda video_id: ("中文", [(0.0, "字幕")]))
    monkeypatch.setattr(youtube, "fetch_title", lambda video_id: "橄欖球式")
    monkeypatch.setattr(tool, "download_audio", lambda *a: pytest.fail("audio downloaded"))
    site = FakeSite()
    tool.run(URL, "哺乳", site, "u", "p", say=lambda text: None)
    assert site.uploaded == {"kb_id": 7, "url": URL, "title": "橄欖球式", "language": "中文",
                             "lines": [(0.0, "字幕")], "duration": None, "transcription": None}


def test_run_without_subtitles_transcribes_the_audio(monkeypatch, tmp_path):
    def none(video_id):
        raise youtube.NoSubtitles("沒有字幕")

    monkeypatch.setattr(youtube, "fetch_transcript", none)
    monkeypatch.setattr(tool, "download_audio", lambda url, folder: (folder / "audio.webm", "橄欖球式", 51))
    monkeypatch.setattr(tool, "split_audio", lambda audio, folder: _pieces(tmp_path, "a.mp3", "b.mp3"))
    site, said = FakeSite(), []
    tool.run(URL, "哺乳", site, "u", "p", client=FakeTranscriber({"a.mp3": "抱法", "b.mp3": "注意"}), say=said.append)
    assert site.uploaded["language"] == tool.AI_TRANSCRIPT and site.uploaded["title"] == "橄欖球式"
    assert site.uploaded["lines"] == [(0.0, "抱法"), (60.0, "注意")] and site.uploaded["duration"] == 51
    assert any("AI 聽音訊" in text for text in said)
    # what the transcription cost goes along, so the website's usage dashboard includes it
    assert site.uploaded["transcription"] == {"model": tool.TRANSCRIBE_MODEL, "seconds": 51,
                                              "input_tokens": 200, "output_tokens": 40}


def test_run_reports_whole_minutes_when_the_length_is_unknown(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "download_audio", lambda url, folder: (folder / "audio.webm", "", None))
    monkeypatch.setattr(tool, "split_audio", lambda audio, folder: _pieces(tmp_path, "a.mp3", "b.mp3"))
    site = FakeSite()
    tool.run(URL, "哺乳", site, "u", "p", force_audio=True, client=FakeTranscriber({"a.mp3": "抱法", "b.mp3": "注意"}),
             say=lambda text: None)
    assert site.uploaded["transcription"]["seconds"] == 120


def test_transcribe_without_usage_counts_no_tokens(tmp_path):
    client = FakeTranscriber({"a.mp3": "內容"})
    client.create = lambda model, file, **kwargs: NS(text="內容")  # e.g. a model that bills by duration
    client.audio = NS(transcriptions=NS(create=client.create))
    spent = {}
    assert tool.transcribe(_pieces(tmp_path, "a.mp3"), client, spent=spent) == [(0.0, "內容")]
    assert spent == {"input_tokens": 0, "output_tokens": 0}


def test_run_audio_needs_an_openai_key(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    with pytest.raises(tool.ToolError, match="OPENAI_API_KEY"):
        tool.run(URL, "哺乳", FakeSite(), "u", "p", force_audio=True, say=lambda text: None)


def test_run_nothing_heard(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "download_audio", lambda url, folder: (folder / "audio.webm", "", None))
    monkeypatch.setattr(tool, "split_audio", lambda audio, folder: _pieces(tmp_path, "a.mp3"))
    with pytest.raises(tool.ToolError, match="沒有聽到"):
        tool.run(URL, "哺乳", FakeSite(), "u", "p", force_audio=True, client=FakeTranscriber({"a.mp3": ""}),
                 say=lambda text: None)


def test_run_logs_in_before_downloading_anything(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda video_id: pytest.fail("YouTube contacted"))
    with pytest.raises(tool.ToolError, match="帳號或密碼錯誤"):
        tool.run(URL, "哺乳", FakeSite(login_error="帳號或密碼錯誤"), "u", "p", say=lambda text: None)


def test_run_unknown_kb_lists_the_real_ones(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda video_id: pytest.fail("YouTube contacted"))
    with pytest.raises(tool.ToolError, match="找不到名為「勞基法」.*哺乳"):
        tool.run(URL, "勞基法", FakeSite(), "u", "p", say=lambda text: None)


def test_run_rejects_a_bad_link():
    with pytest.raises(youtube.VideoError):
        tool.run("not a link", "哺乳", FakeSite(), "u", "p", say=lambda text: None)


# ---------- the website client ----------

def test_site_shows_the_servers_error_message():
    site = tool.Site("http://example.test/")

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "", {}, io.BytesIO('{"error": "帳號或密碼錯誤。"}'.encode()))

    site.opener = NS(open=refuse)
    with pytest.raises(tool.ToolError, match="帳號或密碼錯誤"):
        site.login("u", "p")


def test_site_unreachable():
    site = tool.Site("http://example.test")

    def down(request, timeout):
        raise urllib.error.URLError("refused")

    site.opener = NS(open=down)
    with pytest.raises(tool.ToolError, match="連不到網站"):
        site.call("GET", "/api/kbs")


def test_main_exit_codes(monkeypatch, capsys):
    monkeypatch.setenv("RAG_USERNAME", "u")
    monkeypatch.setenv("RAG_PASSWORD", "p")
    monkeypatch.setattr(tool, "run", lambda *a, **k: {"title": "橄欖球式", "language": "AI 逐字稿", "chunks": 2, "url": URL})
    assert tool.main([URL, "--kb", "哺乳"]) == 0
    assert "完成" in capsys.readouterr().out

    def fail(*a, **k):
        raise tool.ToolError("找不到資料庫")

    monkeypatch.setattr(tool, "run", fail)
    assert tool.main([URL, "--kb", "哺乳"]) == 1
    assert "加入失敗：找不到資料庫" in capsys.readouterr().err
