"""Add YouTube videos to a knowledge base from your own computer.

YouTube blocks most cloud servers (Render included), so the website cannot read subtitles itself there.
This tool does that part on your computer, whose home connection is not blocked, then sends the result
to the website, where it is stored exactly like a video the website read itself:

  1. Read the video's subtitles (Chinese first, then English, then any).
  2. No subtitles (or --audio): download the audio with yt-dlp and transcribe it into a transcript with time
     stamps: by default with Whisper on this computer's NVIDIA GPU (free), or with --engine openai.
  3. Send the transcript to the website.

Two ways to run it (from the project folder, with the virtual environment):

  Worker (recommended): paste video links on the website as usual. Videos YouTube blocks the website from
  reading wait in a queue; this keeps running, asks the website for queued videos every few seconds, and
  handles them. It only connects out to the website: no open port or public IP needed.
      pip install -r requirements-whisper.txt
      python tools/import_video.py --worker --site https://<your-site>
  It signs in with WORKER_TOKEN (from the environment or .env), the same value as on the website.

  One video: python tools/import_video.py https://www.youtube.com/watch?v=... --kb 勞基法 --site https://<your-site>
  This signs in with your account (RAG_USERNAME / RAG_PASSWORD, or asked for).

--engine openai transcribes with OpenAI instead (needs OPENAI_API_KEY, charged by audio length).
"""

from __future__ import annotations

import argparse
import csv
import getpass
import http.cookiejar
import importlib.util
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, youtube  # noqa: E402  (also loads .env, for OPENAI_API_KEY / WORKER_TOKEN)

PIECE_SECONDS = 60
TRANSCRIBE_MODEL = os.getenv("TRANSCRIBE_MODEL", "gpt-transcribe")
ENGINE = os.getenv("TRANSCRIBE_ENGINE", "local")  # local (Whisper on this computer) | openai
# large-v3 rather than the faster large-v3-turbo: in Chinese, turbo writes many more wrong homophones
# (橄欖求是 for 橄欖球式, 深側 for 身側); large-v3 still takes only seconds a minute on a GPU.
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "large-v3")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto")  # auto (GPU if it works, else CPU) | cuda | cpu
LOCAL_MODEL_LABEL = "whisper-local"  # how the website's usage dashboard lists it (free)
AI_TRANSCRIPT = "AI 逐字稿"
LOCAL_TRANSCRIPT = "AI 逐字稿（本機 Whisper）"
# Whisper writes Chinese in Simplified characters unless the text before it is Traditional.
TRADITIONAL_PROMPT = "以下是繁體中文的逐字稿，包含標點符號。"
POLL_SECONDS = 15

log = logging.getLogger("import_video")


class ToolError(Exception):
    """A reason, worded for the user, why the video could not be added."""


# ---------- the website ----------

class Site:
    """The website's API: logged in with a session cookie like the browser, or as the worker with its token."""

    def __init__(self, base_url: str, token: str | None = None):
        self.base = base_url.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    def call(self, method: str, path: str, body=None, timeout: float = 120):
        data = json.dumps(body).encode() if body is not None else None
        headers = {**self.headers, **({"Content-Type": "application/json"} if data else {})}
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read().decode("utf-8")).get("error")
            except Exception:
                message = None
            raise SiteError(message or f"網站回應 {exc.code}。", exc.code) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            reason = getattr(exc, "reason", exc)
            raise SiteError(f"連不到網站 {self.base}：{reason}（Render 免費方案可能正在喚醒，請稍後再試）", 0) from exc

    def login(self, username: str, password: str) -> None:
        self.call("POST", "/api/login", {"username": username, "password": password})

    def find_kb(self, name: str) -> dict:
        kbs = self.call("GET", "/api/kbs")
        for kb in kbs:
            if kb["name"] == name:
                return kb
        names = "、".join(kb["name"] for kb in kbs) or "（沒有任何資料庫）"
        raise ToolError(f"找不到名為「{name}」的資料庫。你的資料庫有：{names}")

    def upload(self, kb_id: int, url: str, title: str, language: str, lines: list[tuple[float, str]],
               duration: float | None = None, transcription: dict | None = None) -> dict:
        """`transcription`: what the AI transcription used ({model, seconds, input_tokens, output_tokens}),
        so the website's usage dashboard includes it."""
        return self.call("POST", "/api/videos/transcript",
                         {"kb_id": kb_id, "url": url, "title": title, "language": language, "lines": lines,
                          "duration": duration, "transcription": transcription}, timeout=300)

    # the worker's side
    def claim(self) -> dict | None:
        return self.call("POST", "/api/worker/claim", {}, timeout=60)["job"]

    def done(self, job_id: int, result: dict) -> dict:
        return self.call("POST", f"/api/worker/jobs/{job_id}/done", result, timeout=300)

    def fail(self, job_id: int, error: str) -> None:
        self.call("POST", f"/api/worker/jobs/{job_id}/fail", {"error": error[:2000]}, timeout=60)


class SiteError(ToolError):
    """The website refused (status = its HTTP code) or could not be reached (status 0)."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


# ---------- subtitles, or audio transcribed by AI ----------

def read_subtitles(video_id: str) -> tuple[str, list[tuple[float, str]]] | None:
    """The video's own subtitles, or None when it has none. Other problems (deleted video...) are raised."""
    try:
        return youtube.fetch_transcript(video_id)
    except youtube.NoSubtitles:
        return None
    except youtube.VideoError as exc:
        raise ToolError(str(exc)) from exc


def download_audio(url: str, folder: Path) -> tuple[Path, str, float | None]:
    """Download the video's audio track only. Returns (file, title, duration in seconds)."""
    import yt_dlp

    options = {"format": "bestaudio/best", "outtmpl": str(folder / "audio.%(ext)s"),
               "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True}
    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
            return Path(downloader.prepare_filename(info)), info.get("title") or "", info.get("duration")
    except yt_dlp.utils.DownloadError as exc:
        raise ToolError(f"下載影片音訊失敗：{exc}") from exc


def split_audio(audio: Path, folder: Path, seconds: int = PIECE_SECONDS) -> list[tuple[float, Path]]:
    """Cut the audio into pieces of `seconds` (mono, 16 kHz, small mp3). Returns [(start_seconds, file)]."""
    import imageio_ffmpeg

    listing = folder / "pieces.csv"
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(audio),
               "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", "-f", "segment", "-segment_time", str(seconds),
               "-reset_timestamps", "1", "-segment_list", str(listing), "-segment_list_type", "csv",
               str(folder / "piece%04d.mp3")]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise ToolError(f"切割音訊失敗：{result.stderr.strip()[-300:]}")
    with listing.open(encoding="utf-8") as f:
        return [(float(row[1]), folder / row[0]) for row in csv.reader(f) if row]


def transcribe(pieces: list[tuple[float, Path]], client, model: str = TRANSCRIBE_MODEL,
               languages: list[str] | None = None, workers: int = 4,
               spent: dict | None = None) -> list[tuple[float, str]]:
    """OpenAI: transcribe every piece (a few at a time); each piece becomes one line starting at its start
    time. The tokens OpenAI reports (when it bills by token) are added to `spent`."""

    def one(piece: tuple[float, Path]) -> tuple[float, str, int, int]:
        start, path = piece
        extra = {"languages": languages} if languages else {}
        last_error = None
        for _attempt in range(2):  # one retry: a single failed piece should not lose the whole video
            try:
                with path.open("rb") as audio:
                    result = client.audio.transcriptions.create(model=model, file=audio, **extra)
                used = getattr(result, "usage", None)
                return (start, " ".join((getattr(result, "text", "") or "").split()),
                        getattr(used, "input_tokens", 0) or 0, getattr(used, "output_tokens", 0) or 0)
            except Exception as exc:
                last_error = exc
        raise ToolError(f"AI 轉錄第 {int(start // 60) + 1} 分鐘失敗：{last_error}")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, pieces))
    if spent is not None:
        spent["input_tokens"] = spent.get("input_tokens", 0) + sum(r[2] for r in results)
        spent["output_tokens"] = spent.get("output_tokens", 0) + sum(r[3] for r in results)
    return [(start, text) for start, text, _, _ in results if text]


def decode_audio(audio: Path):
    """The audio as 16 kHz mono float samples, which Whisper takes. Decoded with the bundled ffmpeg
    (faster-whisper's own decoder breaks with newer PyAV versions)."""
    import imageio_ffmpeg
    import numpy as np

    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", str(audio),
               "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"]
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        raise ToolError(f"讀取音訊失敗：{result.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return np.frombuffer(result.stdout, dtype=np.float32)


def _add_cuda_dlls() -> None:
    """On Windows the CUDA libraries come from pip packages (nvidia-cublas-cu12, nvidia-cudnn-cu12): let the
    GPU code find their DLLs."""
    if os.name != "nt":
        return
    spec = importlib.util.find_spec("nvidia")
    for base in (spec.submodule_search_locations or []) if spec else []:
        for bin_dir in Path(base).glob("*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


class LocalWhisper:
    """Whisper (faster-whisper) on this computer: the NVIDIA GPU when it works, otherwise the CPU (slower).
    The model is loaded once and reused for every video; the first use downloads it (about 3 GB)."""

    def __init__(self, model_name: str = WHISPER_MODEL, device: str = WHISPER_DEVICE):
        self.model_name, self.device, self.model = model_name, device, None
        self.where = ""

    def load(self, say=print):
        if self.model is not None:
            return self.model
        _add_cuda_dlls()
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # Windows: the model cache copies instead
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ToolError("本機轉錄需要 faster-whisper：pip install -r requirements-whisper.txt") from exc
        say(f"載入 Whisper 模型 {self.model_name}（第一次使用會先下載）…")
        if self.device in ("auto", "cuda"):
            try:
                self.model = WhisperModel(self.model_name, device="cuda", compute_type="float16")
                self.where = "GPU"
            except Exception as exc:
                if self.device == "cuda":
                    raise ToolError(f"無法使用 NVIDIA GPU：{exc}") from exc
                say(f"無法使用 NVIDIA GPU（{exc}），改用 CPU，速度會比較慢。")
        if self.model is None:
            self.model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            self.where = "CPU"
        say(f"Whisper 已就緒（{self.where}）。")
        return self.model

    def transcribe(self, audio: Path, languages: list[str] | None = None, say=print) -> tuple[list, float]:
        """Returns ([(start_seconds, text)], audio length in seconds). Each spoken sentence keeps its own time."""
        model = self.load(say)
        samples = decode_audio(audio)
        try:
            language = (languages or [""])[0][:2].lower() or None
            if language is None:
                language, _probability, _all = model.detect_language(samples)
            segments, info = model.transcribe(samples, language=language, vad_filter=True, beam_size=5,
                                              initial_prompt=TRADITIONAL_PROMPT if language == "zh" else None)
            lines = [(round(s.start, 2), " ".join(s.text.split())) for s in segments]
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError(f"本機 Whisper 轉錄失敗：{exc}") from exc
        return [line for line in lines if line[1]], float(info.duration)


def get_transcript(video_id: str, *, force_audio: bool = False, languages: list[str] | None = None,
                   engine: str = ENGINE, client=None, whisper: LocalWhisper | None = None, say=print) -> dict:
    """The video's subtitles, or its audio transcribed by AI. Returns the fields the website stores:
    {title, language, lines, duration, transcription}."""
    subtitles = None if force_audio else read_subtitles(video_id)
    if subtitles:
        language, lines = subtitles
        title = youtube.fetch_title(video_id) or ""  # read here too: the server may be blocked from it
        say(f"讀到影片字幕（{language}），共 {len(lines)} 行。")
        return {"title": title, "language": language, "lines": lines, "duration": None, "transcription": None}

    if not force_audio:
        say("這部影片沒有字幕，改由 AI 聽音訊轉成逐字稿。")
    if engine == "openai" and client is None:
        if not config.OPENAI_API_KEY:
            raise ToolError("OpenAI 轉錄需要 OPENAI_API_KEY（設在環境變數或 .env）。")
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY, timeout=120)
    with tempfile.TemporaryDirectory(prefix="rag-import-") as folder:
        say("下載音訊中…")
        audio, title, duration = download_audio(youtube.watch_url(video_id), Path(folder))
        if engine == "openai":
            pieces = split_audio(audio, Path(folder))
            say(f"音訊約 {len(pieces)} 分鐘，OpenAI 轉錄中（依長度計費）…")
            transcription = {"model": TRANSCRIBE_MODEL, "seconds": duration or len(pieces) * PIECE_SECONDS}
            lines = transcribe(pieces, client, languages=languages, spent=transcription)
            language = AI_TRANSCRIPT
        else:
            whisper = whisper or LocalWhisper()
            say("本機 Whisper 轉錄中（免費）…")
            started = time.monotonic()
            lines, heard = whisper.transcribe(audio, languages, say)
            duration = duration or heard or None
            say(f"轉錄完成：{len(lines)} 句，花了 {time.monotonic() - started:.0f} 秒。")
            transcription = {"model": LOCAL_MODEL_LABEL, "seconds": min(duration or 1, 24 * 3600)}
            language = LOCAL_TRANSCRIPT
    if not lines:
        raise ToolError("AI 沒有聽到任何話語，無法加入資料庫。")
    return {"title": title, "language": language, "lines": lines, "duration": duration,
            "transcription": transcription}


# ---------- one video, with the user's account ----------

def run(url: str, kb_name: str, site: Site, username: str, password: str, *, force_audio: bool = False,
        languages: list[str] | None = None, engine: str = ENGINE, client=None, whisper=None, say=print) -> dict:
    video_id = youtube.parse_video_id(url)  # raises VideoError for a bad link
    site.login(username, password)  # fail fast: before downloading anything
    kb = site.find_kb(kb_name)
    result = get_transcript(video_id, force_audio=force_audio, languages=languages, engine=engine,
                            client=client, whisper=whisper, say=say)
    say(f"上傳到「{kb['name']}」…")
    return site.upload(kb["id"], youtube.watch_url(video_id), result["title"], result["language"],
                       result["lines"], result["duration"], result["transcription"])


# ---------- the worker: handle the videos queued on the website ----------

def work_once(site: Site, *, engine: str = ENGINE, client=None, whisper=None, say=print) -> bool:
    """Ask the website for one queued video and handle it. Returns False when there was nothing to do."""
    job = site.claim()
    if not job:
        return False
    say(f"收到工作 #{job['id']}：{job['url']}")
    try:
        result = get_transcript(job["video_id"], engine=engine, client=client, whisper=whisper, say=say)
    except (ToolError, youtube.VideoError) as exc:
        say(f"工作 #{job['id']} 失敗：{exc}")
        site.fail(job["id"], str(exc))
        return True
    except Exception as exc:  # an unexpected bug: report it, keep the worker running
        log.exception("job %s failed", job["id"])
        site.fail(job["id"], f"你的電腦處理時發生錯誤：{exc}")
        return True
    try:
        video = site.done(job["id"], result)
    except SiteError as exc:
        if exc.status == 404:
            say(f"工作 #{job['id']} 在處理時被取消了，結果不上傳。")
        else:  # the website refused it (already added, too long...) and marked the job failed with the reason
            say(f"工作 #{job['id']} 無法加入：{exc}")
        return True
    say(f"完成：已加入「{video['title']}」（{video['language']}，{video['chunks']} 段）。")
    return True


def run_worker(site: Site, *, interval: float = POLL_SECONDS, engine: str = ENGINE, client=None, whisper=None,
               say=print, sleep=time.sleep, max_rounds: int | None = None) -> None:
    """Keep asking for work. The website being unreachable (asleep, restarting) is waited out, not fatal."""
    if engine == "local":
        whisper = whisper or LocalWhisper()
        whisper.load(say)  # load now: a GPU problem shows at once, not at the first video
    say(f"worker 已啟動，每 {interval:g} 秒向 {site.base} 詢問一次新工作（Ctrl+C 結束）。")
    wait, rounds = interval, 0
    while max_rounds is None or rounds < max_rounds:
        rounds += 1
        try:
            busy = work_once(site, engine=engine, client=client, whisper=whisper, say=say)
            wait = interval
        except SiteError as exc:
            if exc.status == 401:
                raise ToolError("網站拒絕了 worker 通行碼：請確認 WORKER_TOKEN 和網站上設定的一樣。") from exc
            say(f"{exc} {min(wait * 2, 120):g} 秒後再試。")
            busy, wait = False, min(wait * 2, 120)
        if not busy:
            sleep(wait)


# ---------- command line ----------

def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Chinese text on a Windows console
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="從你的電腦把 YouTube 影片加入資料庫（字幕，或由 AI 轉成逐字稿）。")
    parser.add_argument("url", nargs="?", help="YouTube 影片網址（--worker 時不用）")
    parser.add_argument("--kb", help="要加入的資料庫名稱（--worker 時不用）")
    parser.add_argument("--worker", action="store_true", help="持續處理網站上排隊的影片")
    parser.add_argument("--site", default=os.getenv("RAG_SITE", f"http://127.0.0.1:{config.PORT}"),
                        help="網站網址（預設 RAG_SITE，或本機 http://127.0.0.1:8765）")
    parser.add_argument("--engine", choices=["local", "openai"], default=ENGINE,
                        help="AI 轉錄方式：local＝本機 Whisper（免費，預設），openai＝OpenAI（計費）")
    parser.add_argument("--audio", action="store_true", help="就算有字幕也改用 AI 轉錄音訊")
    parser.add_argument("--lang", action="append", help="AI 轉錄時提示語言，例如 --lang zh（可重複）")
    parser.add_argument("--interval", type=float, default=POLL_SECONDS, help="worker 詢問新工作的間隔秒數")
    args = parser.parse_args(argv)

    if args.worker:
        if not config.WORKER_TOKEN:
            print("worker 需要 WORKER_TOKEN（至少 32 個字元，設在 .env，和網站上的一樣）。", file=sys.stderr)
            return 1
        try:
            run_worker(Site(args.site, config.WORKER_TOKEN), interval=max(args.interval, 5), engine=args.engine)
        except ToolError as exc:
            print(f"worker 停止：{exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("worker 已結束。")
        return 0

    if not args.url or not args.kb:
        parser.error("請給影片網址和 --kb 資料庫名稱，或用 --worker。")
    username = os.getenv("RAG_USERNAME") or input("帳號：").strip()
    password = os.getenv("RAG_PASSWORD") or getpass.getpass("密碼：")
    try:
        video = run(args.url, args.kb, Site(args.site), username, password,
                    force_audio=args.audio, languages=args.lang, engine=args.engine)
    except (ToolError, youtube.VideoError) as exc:
        print(f"加入失敗：{exc}", file=sys.stderr)
        return 1
    print(f"完成：已加入「{video['title']}」（{video['language']}，{video['chunks']} 段），{video['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
