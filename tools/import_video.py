"""Add a YouTube video to a knowledge base from your own computer.

YouTube blocks most cloud servers (Render included), so the website cannot read subtitles itself there.
This tool does that part on your computer, whose home connection is not blocked, then sends the result
to the website, where it is stored exactly like a video the website read itself:

  1. Read the video's subtitles (Chinese first, then English, then any).
  2. No subtitles (or --audio): download the audio with yt-dlp, cut it into 60-second pieces with ffmpeg,
     and have OpenAI transcribe each piece. Each piece's start time becomes the source's time stamp.
  3. Log in to the website with your account and upload the transcript to the knowledge base you name.

Usage (from the project folder, with the virtual environment):
    pip install -r requirements-tools.txt
    python tools/import_video.py https://www.youtube.com/watch?v=... --kb 勞基法 --site https://<your-site>

The account is read from RAG_USERNAME / RAG_PASSWORD, or asked for. Transcribing needs OPENAI_API_KEY
(from the environment or .env) and is charged by OpenAI by audio length; reading subtitles costs nothing.
"""

from __future__ import annotations

import argparse
import csv
import getpass
import http.cookiejar
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, youtube  # noqa: E402  (also loads .env, for OPENAI_API_KEY)

PIECE_SECONDS = 60
TRANSCRIBE_MODEL = os.getenv("TRANSCRIBE_MODEL", "gpt-transcribe")
AI_TRANSCRIPT = "AI 逐字稿"


class ToolError(Exception):
    """A reason, worded for the user, why the video could not be added."""


# ---------- the website ----------

class Site:
    """The website's API, logged in with a session cookie like the browser."""

    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body=None, timeout: float = 120):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={"Content-Type": "application/json"} if data else {})
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read().decode("utf-8")).get("error")
            except Exception:
                message = None
            raise ToolError(message or f"網站回應 {exc.code}。") from exc
        except urllib.error.URLError as exc:
            raise ToolError(f"連不到網站 {self.base}：{exc.reason}（Render 免費方案可能正在喚醒，請稍後再試）") from exc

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
        """`transcription`: what the AI transcription cost ({model, seconds, input_tokens, output_tokens}),
        so the website's usage dashboard includes it."""
        return self.call("POST", "/api/videos/transcript",
                         {"kb_id": kb_id, "url": url, "title": title, "language": language, "lines": lines,
                          "duration": duration, "transcription": transcription}, timeout=300)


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
    """Transcribe every piece (a few at a time); each piece becomes one line starting at its start time.
    The tokens OpenAI reports (when it bills by token) are added to `spent`."""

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


# ---------- the whole import ----------

def run(url: str, kb_name: str, site: Site, username: str, password: str, *, force_audio: bool = False,
        languages: list[str] | None = None, client=None, say=print) -> dict:
    video_id = youtube.parse_video_id(url)  # raises VideoError for a bad link
    site.login(username, password)  # fail fast: before downloading or paying for anything
    kb = site.find_kb(kb_name)

    subtitles = None if force_audio else read_subtitles(video_id)
    title, duration, transcription = "", None, None
    if subtitles:
        language, lines = subtitles
        title = youtube.fetch_title(video_id) or ""  # read here too: the server may be blocked from it
        say(f"讀到影片字幕（{language}），共 {len(lines)} 行。")
    else:
        if not force_audio:
            say("這部影片沒有字幕，改由 AI 聽音訊轉成逐字稿。")
        if client is None:
            if not config.OPENAI_API_KEY:
                raise ToolError("AI 轉錄需要 OPENAI_API_KEY（設在環境變數或 .env）。")
            from openai import OpenAI
            client = OpenAI(api_key=config.OPENAI_API_KEY, timeout=120)
        with tempfile.TemporaryDirectory(prefix="rag-import-") as folder:
            say("下載音訊中…")
            audio, title, duration = download_audio(youtube.watch_url(video_id), Path(folder))
            pieces = split_audio(audio, Path(folder))
            say(f"音訊約 {len(pieces)} 分鐘，AI 轉錄中（依長度計費）…")
            transcription = {"model": TRANSCRIBE_MODEL, "seconds": duration or len(pieces) * PIECE_SECONDS}
            lines = transcribe(pieces, client, languages=languages, spent=transcription)
        if not lines:
            raise ToolError("AI 沒有聽到任何話語，無法加入資料庫。")
        language = AI_TRANSCRIPT

    say(f"上傳到「{kb['name']}」…")
    return site.upload(kb["id"], youtube.watch_url(video_id), title, language, lines, duration, transcription)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Chinese text on a Windows console
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="從你的電腦把 YouTube 影片加入資料庫（字幕，或由 AI 轉成逐字稿）。")
    parser.add_argument("url", help="YouTube 影片網址")
    parser.add_argument("--kb", required=True, help="要加入的資料庫名稱")
    parser.add_argument("--site", default=os.getenv("RAG_SITE", f"http://127.0.0.1:{config.PORT}"),
                        help="網站網址（預設 RAG_SITE，或本機 http://127.0.0.1:8765）")
    parser.add_argument("--audio", action="store_true", help="就算有字幕也改用 AI 轉錄音訊")
    parser.add_argument("--lang", action="append", help="AI 轉錄時提示語言，例如 --lang zh（可重複）")
    args = parser.parse_args(argv)

    username = os.getenv("RAG_USERNAME") or input("帳號：").strip()
    password = os.getenv("RAG_PASSWORD") or getpass.getpass("密碼：")
    try:
        video = run(args.url, args.kb, Site(args.site), username, password,
                    force_audio=args.audio, languages=args.lang)
    except (ToolError, youtube.VideoError) as exc:
        print(f"加入失敗：{exc}", file=sys.stderr)
        return 1
    print(f"完成：已加入「{video['title']}」（{video['language']}，{video['chunks']} 段），{video['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
