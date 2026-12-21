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
    tool.run(URL, "哺乳", site, "u", "p", engine="openai", client=FakeTranscriber({"a.mp3": "抱法", "b.mp3": "注意"}),
             say=said.append)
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
    tool.run(URL, "哺乳", site, "u", "p", force_audio=True, engine="openai",
             client=FakeTranscriber({"a.mp3": "抱法", "b.mp3": "注意"}),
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
        tool.run(URL, "哺乳", FakeSite(), "u", "p", force_audio=True, engine="openai", say=lambda text: None)


def test_run_nothing_heard(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "download_audio", lambda url, folder: (folder / "audio.webm", "", None))
    monkeypatch.setattr(tool, "split_audio", lambda audio, folder: _pieces(tmp_path, "a.mp3"))
    with pytest.raises(tool.ToolError, match="沒有聽到"):
        tool.run(URL, "哺乳", FakeSite(), "u", "p", force_audio=True, engine="openai", client=FakeTranscriber({"a.mp3": ""}),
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


def test_main_needs_a_link_and_kb_or_worker():
    with pytest.raises(SystemExit):
        tool.main([URL])


# ---------- local Whisper (a fake model; real ffmpeg decoding) ----------

def _tone(tmp_path, seconds=3):
    audio = tmp_path / "tone.wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi",
                    "-i", f"sine=frequency=440:duration={seconds}", str(audio)], check=True)
    return audio


class FakeModel:
    def __init__(self, language="zh", fail=None):
        self.language, self.fail, self.calls = language, fail, []

    def detect_language(self, samples):
        self.calls.append(("detect", len(samples)))
        return self.language, 0.99, []

    def transcribe(self, samples, **kwargs):
        self.calls.append(("transcribe", kwargs))
        if self.fail:
            raise self.fail
        segments = [NS(start=0.111, text=" 橄欖球式\n抱法 "), NS(start=12.3, text="  "), NS(start=20.0, text="注意")]
        return iter(segments), NS(duration=51.0)


def _whisper(model):
    whisper = tool.LocalWhisper("tiny")
    whisper.model = model  # already loaded
    return whisper


def test_decode_audio_gives_16khz_samples(tmp_path):
    samples = tool.decode_audio(_tone(tmp_path, 2))
    assert samples.dtype.name == "float32" and abs(len(samples) - 32_000) < 400


def test_decode_audio_reports_broken_files(tmp_path):
    broken = tmp_path / "broken.webm"
    broken.write_bytes(b"not audio")
    with pytest.raises(tool.ToolError, match="讀取音訊失敗"):
        tool.decode_audio(broken)


def test_whisper_keeps_each_sentence_time_and_asks_for_traditional_chinese(tmp_path):
    model = FakeModel("zh")
    lines, seconds = _whisper(model).transcribe(_tone(tmp_path), say=lambda text: None)
    assert lines == [(0.11, "橄欖球式 抱法"), (20.0, "注意")] and seconds == 51.0
    assert model.calls[0][0] == "detect"
    options = model.calls[1][1]
    assert options["language"] == "zh" and options["initial_prompt"] == tool.TRADITIONAL_PROMPT
    assert options["vad_filter"] is True


def test_whisper_uses_the_language_hint(tmp_path):
    model = FakeModel()
    _whisper(model).transcribe(_tone(tmp_path), ["en-US"], say=lambda text: None)
    assert [call[0] for call in model.calls] == ["transcribe"]  # no detection needed
    assert model.calls[0][1]["language"] == "en" and model.calls[0][1]["initial_prompt"] is None


def test_whisper_failure_is_reported(tmp_path):
    with pytest.raises(tool.ToolError, match="本機 Whisper 轉錄失敗：CUDA out of memory"):
        _whisper(FakeModel(fail=RuntimeError("CUDA out of memory"))).transcribe(_tone(tmp_path), say=lambda t: None)


class FakeWhisperModel:
    """Stands in for faster_whisper.WhisperModel."""
    gpu_works = True
    made = []

    def __init__(self, name, device, compute_type):
        if device == "cuda" and not FakeWhisperModel.gpu_works:
            raise RuntimeError("no CUDA device")
        FakeWhisperModel.made.append((name, device, compute_type))


@pytest.fixture
def fake_faster_whisper(monkeypatch):
    import sys
    import types

    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeWhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    FakeWhisperModel.gpu_works, FakeWhisperModel.made = True, []
    return FakeWhisperModel


def test_whisper_loads_on_the_gpu_once(fake_faster_whisper):
    whisper, said = tool.LocalWhisper("large-v3-turbo"), []
    first = whisper.load(said.append)
    assert whisper.load(said.append) is first and whisper.where == "GPU"
    assert fake_faster_whisper.made == [("large-v3-turbo", "cuda", "float16")]
    assert any("GPU" in text for text in said)


def test_whisper_falls_back_to_the_cpu(fake_faster_whisper):
    fake_faster_whisper.gpu_works = False
    whisper, said = tool.LocalWhisper("tiny"), []
    whisper.load(said.append)
    assert whisper.where == "CPU" and fake_faster_whisper.made == [("tiny", "cpu", "int8")]
    assert any("改用 CPU" in text for text in said)


def test_whisper_on_cuda_only_stops_without_a_gpu(fake_faster_whisper):
    fake_faster_whisper.gpu_works = False
    with pytest.raises(tool.ToolError, match="無法使用 NVIDIA GPU"):
        tool.LocalWhisper("tiny", device="cuda").load(lambda text: None)


def test_whisper_cpu_only(fake_faster_whisper):
    tool.LocalWhisper("tiny", device="cpu").load(lambda text: None)
    assert fake_faster_whisper.made == [("tiny", "cpu", "int8")]


def test_whisper_not_installed(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "faster_whisper", None)  # import fails
    with pytest.raises(tool.ToolError, match="requirements-whisper.txt"):
        tool.LocalWhisper().load(lambda text: None)


class FakeWhisper:
    def __init__(self, lines=((0.0, "抱法"), (12.3, "注意")), heard=51.0):
        self.lines, self.heard, self.loaded, self.calls = list(lines), heard, 0, []

    def load(self, say=print):
        self.loaded += 1

    def transcribe(self, audio, languages=None, say=print):
        self.calls.append((audio.name, languages))
        return self.lines, self.heard


def _no_subtitles(monkeypatch):
    def none(video_id):
        raise youtube.NoSubtitles("沒有字幕")

    monkeypatch.setattr(youtube, "fetch_transcript", none)


def test_local_transcription_is_free(monkeypatch):
    _no_subtitles(monkeypatch)
    monkeypatch.setattr(tool, "download_audio", lambda url, folder: (folder / "audio.webm", "橄欖球式", 51))
    monkeypatch.setattr(tool, "split_audio", lambda *a: pytest.fail("audio split for OpenAI"))
    whisper = FakeWhisper()
    result = tool.get_transcript("lGk9YSKhf3M", languages=["zh"], whisper=whisper, say=lambda text: None)
    assert result == {"title": "橄欖球式", "language": tool.LOCAL_TRANSCRIPT, "lines": [(0.0, "抱法"), (12.3, "注意")],
                      "duration": 51, "transcription": {"model": "whisper-local", "seconds": 51}}
    assert whisper.calls == [("audio.webm", ["zh"])]
    assert config.TRANSCRIBE_USD_PER_MINUTE["whisper-local"] == 0


def test_local_transcription_measures_the_length_itself(monkeypatch):
    monkeypatch.setattr(tool, "download_audio", lambda url, folder: (folder / "audio.webm", "", None))
    result = tool.get_transcript("lGk9YSKhf3M", force_audio=True, whisper=FakeWhisper(heard=75.5),
                                 say=lambda text: None)
    assert result["duration"] == 75.5 and result["transcription"]["seconds"] == 75.5


def test_local_transcription_hearing_nothing(monkeypatch):
    monkeypatch.setattr(tool, "download_audio", lambda url, folder: (folder / "audio.webm", "", None))
    with pytest.raises(tool.ToolError, match="沒有聽到"):
        tool.get_transcript("lGk9YSKhf3M", force_audio=True, whisper=FakeWhisper(lines=[]), say=lambda t: None)


# ---------- the worker ----------

class FakeWorkerSite:
    base = "http://site.test"

    def __init__(self, jobs=(), done_error=None, claim_errors=()):
        self.jobs, self.done_error, self.claim_errors = list(jobs), done_error, list(claim_errors)
        self.done_calls, self.failed = [], []

    def claim(self):
        if self.claim_errors:
            raise self.claim_errors.pop(0)
        return self.jobs.pop(0) if self.jobs else None

    def done(self, job_id, result):
        if self.done_error:
            raise self.done_error
        self.done_calls.append((job_id, result))
        return {"title": result["title"] or "影片", "language": result["language"], "chunks": 1}

    def fail(self, job_id, error):
        self.failed.append((job_id, error))


JOB = {"id": 3, "video_id": "lGk9YSKhf3M", "url": URL}


def test_work_once_with_nothing_queued():
    assert tool.work_once(FakeWorkerSite(), say=lambda text: None) is False


def test_work_once_sends_the_transcript(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda video_id: ("中文", [(0.0, "字幕")]))
    monkeypatch.setattr(youtube, "fetch_title", lambda video_id: "橄欖球式")
    site, said = FakeWorkerSite([JOB]), []
    assert tool.work_once(site, say=said.append) is True
    assert site.done_calls == [(3, {"title": "橄欖球式", "language": "中文", "lines": [(0.0, "字幕")],
                                    "duration": None, "transcription": None})]
    assert any("完成" in text for text in said)


def test_work_once_reports_a_failure(monkeypatch):
    def gone(video_id):
        raise youtube.VideoError("找不到這部影片")

    monkeypatch.setattr(youtube, "fetch_transcript", gone)
    site = FakeWorkerSite([JOB])
    assert tool.work_once(site, say=lambda text: None) is True
    assert site.failed == [(3, "找不到這部影片")] and site.done_calls == []


def test_work_once_survives_a_bug(monkeypatch):
    def bug(*args, **kwargs):
        raise KeyError("oops")

    monkeypatch.setattr(tool, "get_transcript", bug)
    site = FakeWorkerSite([JOB])
    assert tool.work_once(site, say=lambda text: None) is True
    assert "發生錯誤" in site.failed[0][1]


@pytest.mark.parametrize(("status", "said_text"), [(404, "被取消"), (400, "無法加入")])
def test_work_once_when_the_website_refuses_the_result(monkeypatch, status, said_text):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda video_id: ("中文", [(0.0, "字幕")]))
    monkeypatch.setattr(youtube, "fetch_title", lambda video_id: None)
    site, said = FakeWorkerSite([JOB], done_error=tool.SiteError("refused", status)), []
    assert tool.work_once(site, say=said.append) is True
    assert any(said_text in text for text in said)


def test_run_worker_loads_whisper_and_waits_between_rounds(monkeypatch):
    monkeypatch.setattr(youtube, "fetch_transcript", lambda video_id: ("中文", [(0.0, "字幕")]))
    monkeypatch.setattr(youtube, "fetch_title", lambda video_id: None)
    site, whisper, sleeps = FakeWorkerSite([JOB]), FakeWhisper(), []
    tool.run_worker(site, interval=15, whisper=whisper, say=lambda text: None, sleep=sleeps.append, max_rounds=3)
    assert whisper.loaded == 1
    assert len(site.done_calls) == 1 and sleeps == [15, 15]  # no wait right after a job


def test_run_worker_waits_out_an_unreachable_site():
    down = tool.SiteError("連不到網站", 0)
    site, sleeps = FakeWorkerSite(claim_errors=[down, down, down]), []
    tool.run_worker(site, interval=15, engine="openai", say=lambda text: None, sleep=sleeps.append, max_rounds=4)
    assert sleeps == [30, 60, 120, 15]  # backs off, then back to normal


def test_run_worker_stops_on_a_wrong_token():
    site = FakeWorkerSite(claim_errors=[tool.SiteError("worker 通行碼不正確", 401)])
    with pytest.raises(tool.ToolError, match="WORKER_TOKEN"):
        tool.run_worker(site, engine="openai", say=lambda text: None, sleep=lambda s: None, max_rounds=2)


def test_site_sends_the_worker_token():
    site, sent = tool.Site("http://site.test", "secret-token"), []

    def capture(request, timeout):
        sent.append(request)
        return io.BytesIO(b'{"job": null}')

    site.opener = NS(open=capture)
    assert site.claim() is None
    assert sent[0].get_header("Authorization") == "Bearer secret-token"
    assert sent[0].full_url == "http://site.test/api/worker/claim"


def test_site_worker_calls():
    site, sent = tool.Site("http://site.test", "t"), []

    def capture(request, timeout):
        sent.append((request.get_method(), request.full_url))
        return io.BytesIO(b'{"title": "x"}')

    site.opener = NS(open=capture)
    site.done(3, {"lines": []})
    site.fail(3, "壞了")
    assert sent == [("POST", "http://site.test/api/worker/jobs/3/done"), ("POST", "http://site.test/api/worker/jobs/3/fail")]


def test_main_worker(monkeypatch, capsys):
    monkeypatch.setattr(config, "WORKER_TOKEN", "")
    assert tool.main(["--worker"]) == 1
    assert "WORKER_TOKEN" in capsys.readouterr().err

    monkeypatch.setattr(config, "WORKER_TOKEN", "w" * 40)
    started = []
    monkeypatch.setattr(tool, "run_worker", lambda site, **kw: started.append((site.headers, kw["interval"])))
    assert tool.main(["--worker", "--interval", "1"]) == 0
    assert started == [({"Authorization": "Bearer " + "w" * 40}, 5)]  # at least 5 seconds apart

    def stopped(site, **kw):
        raise KeyboardInterrupt

    monkeypatch.setattr(tool, "run_worker", stopped)
    assert tool.main(["--worker"]) == 0

    def refused(site, **kw):
        raise tool.ToolError("網站拒絕了 worker 通行碼")

    monkeypatch.setattr(tool, "run_worker", refused)
    assert tool.main(["--worker"]) == 1
    assert "worker 停止" in capsys.readouterr().err
