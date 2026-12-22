"""YouTube videos as knowledge: read the subtitles (no API key) so they can be searched like documents."""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request

from youtube_transcript_api import (
    AgeRestricted, InvalidVideoId, IpBlocked, NoTranscriptFound, RequestBlocked,
    TranscriptsDisabled, VideoUnavailable, VideoUnplayable, YouTubeTranscriptApi,
    YouTubeTranscriptApiException,
)

from . import config

log = logging.getLogger("youtube")

_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


class VideoError(Exception):
    """A user-facing reason why a video could not be added."""


class NoSubtitles(VideoError):
    """The video has no (usable) subtitles: the import tool can transcribe its audio instead."""


class Blocked(VideoError):
    """YouTube refused the request: it blocks most cloud servers' addresses."""


class Unreadable(VideoError):
    """YouTube could not be read from here for another reason (an odd reply, a rate limit, no connection).
    From a home network the same video often works."""


BLOCKED_MESSAGE = ("YouTube 封鎖了這台伺服器讀取字幕（雲端主機的 IP 大多會被 YouTube 擋）。"
                   "請改用本機匯入工具：在你的電腦執行 python tools/import_video.py <影片網址> --kb <資料庫名稱>"
                   "（說明見 docs/videos.md）。")
_USE_TOOL = "可改用本機匯入工具 tools/import_video.py，由 AI 聽音訊轉成逐字稿後加入（說明見 docs/videos.md）。"
NO_SUBTITLES_MESSAGE = "這部影片沒有任何字幕，網站無法直接加入。" + _USE_TOOL


def parse_video_id(url: str) -> str:
    """Accept watch / youtu.be / shorts / embed / live links, or a bare 11-character video id."""
    url = (url or "").strip()
    if _ID.match(url):
        return url
    if url and "://" not in url:
        url = "https://" + url
    try:
        parts = urllib.parse.urlparse(url)
    except ValueError:
        parts = None
    if parts and parts.hostname:
        host = parts.hostname.lower().removeprefix("www.").removeprefix("m.")
        path = [p for p in parts.path.split("/") if p]
        candidate = None
        if host == "youtu.be" and path:
            candidate = path[0]
        elif host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
            if path[:1] == ["watch"] or not path:
                candidate = urllib.parse.parse_qs(parts.query).get("v", [None])[0]
            elif len(path) >= 2 and path[0] in ("shorts", "embed", "live", "v"):
                candidate = path[1]
        if candidate and _ID.match(candidate):
            return candidate
    raise VideoError("這不是有效的 YouTube 影片網址，請貼上像 https://www.youtube.com/watch?v=... 的連結。")


def watch_url(video_id: str, start: float | None = None) -> str:
    url = f"https://www.youtube.com/watch?v={video_id}"
    return f"{url}&t={int(start)}s" if start else url


def fetch_title(video_id: str) -> str | None:
    """Video title from YouTube's public oEmbed endpoint; None if it cannot be read."""
    query = urllib.parse.urlencode({"url": watch_url(video_id), "format": "json"})
    try:
        with urllib.request.urlopen(f"https://www.youtube.com/oembed?{query}", timeout=10) as res:
            return (json.loads(res.read().decode("utf-8")).get("title") or "").strip() or None
    except Exception as exc:  # title is cosmetic: fall back to the id
        log.info("oEmbed title failed for %s: %s", video_id, exc)
        return None


def fetch_transcript(video_id: str) -> tuple[str, list[tuple[float, str]]]:
    """Return (subtitle language name, [(start_seconds, text)]). Prefers Chinese, then English, then any."""
    api = YouTubeTranscriptApi()
    try:
        available = api.list(video_id)
        try:
            transcript = available.find_transcript(config.TRANSCRIPT_LANGUAGES)
        except NoTranscriptFound:
            transcript = next(iter(available), None)
            if transcript is None:
                raise NoSubtitles(NO_SUBTITLES_MESSAGE)
        fetched = transcript.fetch()
    except VideoError:
        raise
    except TranscriptsDisabled as exc:
        raise NoSubtitles("這部影片關閉了字幕，網站無法直接加入。" + _USE_TOOL) from exc
    except NoTranscriptFound as exc:
        raise NoSubtitles(NO_SUBTITLES_MESSAGE) from exc
    except (VideoUnavailable, InvalidVideoId) as exc:
        raise VideoError("找不到這部影片，可能已被刪除、設為私人，或網址有誤。") from exc
    except (AgeRestricted, VideoUnplayable) as exc:
        raise VideoError("這部影片有年齡或播放限制，無法讀取字幕。") from exc
    except (IpBlocked, RequestBlocked) as exc:
        raise Blocked(BLOCKED_MESSAGE) from exc
    except YouTubeTranscriptApiException as exc:
        log.warning("transcript failed for %s: %s: %s", video_id, type(exc).__name__, exc)
        raise Unreadable("讀取影片字幕失敗，請稍後再試。") from exc
    except Exception as exc:  # network errors etc.
        log.warning("transcript failed for %s: %s: %s", video_id, type(exc).__name__, exc)
        raise Unreadable("無法連線到 YouTube 讀取字幕，請檢查網路後再試。") from exc

    lines = []
    for snippet in fetched:
        text = " ".join((snippet.text or "").replace("\n", " ").split())
        if text and not re.fullmatch(r"\[[^\]]*\]", text):  # skip "[音樂]" / "[Music]" markers
            lines.append((float(snippet.start), text))
    if not lines:
        raise NoSubtitles("這部影片的字幕是空的，網站無法直接加入。" + _USE_TOOL)
    language = transcript.language + ("（自動產生）" if transcript.is_generated else "")
    return language, lines
