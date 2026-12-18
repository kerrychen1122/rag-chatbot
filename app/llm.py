"""The only connection to the external AI (OpenAI). The key comes from the environment.

Every function takes an optional `meter` (usage.Meter) that records tokens for the usage dashboard.
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from . import config, weather

log = logging.getLogger("llm")


class LLMError(Exception):
    """Unified AI failure. `kind` is one of: unavailable, timeout, auth, connection, other."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def available() -> bool:
    return bool(config.OPENAI_API_KEY)


def _client():
    from openai import OpenAI

    return OpenAI(api_key=config.OPENAI_API_KEY, timeout=config.LLM_TIMEOUT_SECONDS, max_retries=0)


def _error(exc: Exception) -> LLMError:
    """Map an OpenAI exception to an LLMError (never log the key, only the error type)."""
    import openai

    if isinstance(exc, LLMError):
        return exc
    if isinstance(exc, openai.APITimeoutError):
        log.warning("AI request timed out")
        return LLMError("timeout")
    if isinstance(exc, openai.AuthenticationError):
        log.warning("AI authentication failed (check OPENAI_API_KEY)")
        return LLMError("auth")
    if isinstance(exc, openai.APIConnectionError):
        log.warning("AI connection failed")
        return LLMError("connection")
    log.warning("AI request failed: %s", type(exc).__name__)
    return LLMError("other")


def _record(meter, kind: str, model: str, usage) -> None:
    if meter is not None and usage is not None:
        meter.tokens(kind, model, getattr(usage, "prompt_tokens", 0) or 0, getattr(usage, "completion_tokens", 0) or 0)


TAIPEI = timezone(timedelta(hours=8))  # Taiwan has no daylight saving time; works on Windows without tzdata
WEEKDAYS = "一二三四五六日"


def now_text() -> str:
    """Current date and time in Taiwan, e.g. 2026年12月17日 星期四 17:45。"""
    now = datetime.now(TAIPEI)
    return f"{now.year}年{now.month}月{now.day}日 星期{WEEKDAYS[now.weekday()]} {now:%H:%M}（台灣時間）"


WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_taiwan_weather",
        "description": "查詢台灣某個縣市目前的天氣與未來最多 7 天的天氣預報（天氣狀況、最高／最低溫、降雨機率）。"
                       "要查多個縣市時，對每個縣市各呼叫一次。",
        "parameters": {
            "type": "object",
            "properties": {
                "county": {
                    "type": "string",
                    "description": "台灣 22 個縣市之一，例如 臺北市、新北市、臺中市、高雄市、花蓮縣、澎湖縣。",
                },
                "days": {"type": "integer", "description": "要查幾天（1～7），預設 7", "minimum": 1, "maximum": 7},
            },
            "required": ["county"],
        },
    },
}


def _run_tool(name: str, arguments: str) -> str:
    try:
        args = json.loads(arguments or "{}")
        if name == "get_taiwan_weather":
            return json.dumps(weather.forecast(args.get("county", ""), args.get("days", 7)), ensure_ascii=False)
        return json.dumps({"error": f"unknown tool {name}"})
    except weather.WeatherError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
    except Exception as exc:
        log.warning("tool %s failed: %s", name, type(exc).__name__)
        return json.dumps({"error": "查詢失敗"}, ensure_ascii=False)


def _messages(system: str, user, history: list[dict] | None) -> list[dict]:
    messages = [{"role": "system", "content": system}]
    messages += [{"role": m["role"], "content": m["content"]} for m in (history or [])]
    messages.append({"role": "user", "content": user})
    return messages


def _complete(system: str, user, history: list[dict] | None = None, meter=None, kind: str = "answer",
              model: str | None = None, **extra) -> str:
    """One chat completion (no tools)."""
    if not available():
        raise LLMError("unavailable")
    model = model or config.OPENAI_MODEL
    try:
        response = _client().chat.completions.create(
            model=model, messages=_messages(system, user, history), temperature=0.2, **extra)
        _record(meter, kind, model, response.usage)
        content = (response.choices[0].message.content or "").strip()
    except Exception as exc:
        raise _error(exc) from exc
    if not content:
        raise LLMError("other")
    return content


def _stream(system: str, user: str, history: list[dict] | None = None, tools: list[dict] | None = None,
            used_tools: set | None = None, meter=None, kind: str = "answer") -> Iterator[str]:
    """Streamed chat completion: yields pieces of text as they arrive.
    With `tools`, tool calls are run in between (up to 4 rounds) and their names added to `used_tools`."""
    if not available():
        raise LLMError("unavailable")
    model = config.OPENAI_MODEL
    messages = _messages(system, user, history)
    try:
        client = _client()
        for _ in range(5):
            kwargs = {"model": model, "messages": messages, "temperature": 0.2, "stream": True,
                      "stream_options": {"include_usage": True}}
            if tools:
                kwargs["tools"] = tools
            calls: dict[int, dict] = {}
            for chunk in client.chat.completions.create(**kwargs):
                if chunk.usage is not None:
                    _record(meter, kind, model, chunk.usage)
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content
                for tc in delta.tool_calls or []:
                    call = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
                    call["id"] = tc.id or call["id"]
                    if tc.function:
                        call["name"] += tc.function.name or ""
                        call["arguments"] += tc.function.arguments or ""
            if not calls:
                return
            ordered = [calls[i] for i in sorted(calls)]
            messages.append({"role": "assistant", "content": "", "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
                for c in ordered]})
            for c in ordered:
                if used_tools is not None:
                    used_tools.add(c["name"])
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": _run_tool(c["name"], c["arguments"])})
    except Exception as exc:
        raise _error(exc) from exc


# ---------- speech recognition correction ----------

_CORRECT_SYSTEM = (
    "你是語音辨識校正器。使用者用麥克風說中文提問，辨識結果可能有同音或近音錯字"
    "（例如把「心臟病」聽成「相片」、「勞基法」聽成「老雞發」）。\n"
    "請參考使用者勾選的資料庫主題與檔名，以及先前的對話，修正明顯的辨識錯誤，讓問題符合原本想問的意思。\n"
    "規則：只修正辨識錯字，不要改寫語氣、不要補充內容、不要回答問題；沒有錯字就原樣輸出。"
    "只輸出修正後的問題本身，不要加引號或任何說明。"
)


def correct_transcript(question: str, topics: list[str], history: list[dict] | None = None, meter=None) -> str:
    """Fix likely speech-recognition mistakes in a spoken question, using the ticked KBs' topics as hints.
    Returns the original question if the AI is unavailable or the result looks unreliable."""
    if not available() or not question.strip():
        return question
    recent = [m["content"][:200] for m in (history or []) if m["role"] == "user"][-3:]
    user = (
        "資料庫主題與檔名：\n" + "\n".join(f"- {t}" for t in topics[:40])
        + ("\n\n先前的提問：\n" + "\n".join(f"- {q}" for q in recent) if recent else "")
        + f"\n\n語音辨識結果：{question}"
    )
    try:
        corrected = _complete(_CORRECT_SYSTEM, user, meter=meter, kind="correct").strip().strip("「」\"'")
    except LLMError:
        return question
    corrected = corrected.splitlines()[0].strip() if corrected else ""
    # Guard against the model answering or rewriting instead of correcting.
    if not corrected or len(corrected) > len(question) * 2 + 10 or len(corrected) < len(question) / 2:
        return question
    return corrected


# ---------- query rewriting & reranking (better retrieval) ----------

_REWRITE_SYSTEM = (
    "你是知識庫搜尋的查詢改寫器。根據先前的對話與使用者這次的提問，產生最適合拿去搜尋文件的查詢：\n"
    "1. query：把提問改寫成一個不依賴上下文、意思完整的問題（把「它」「那個」「第二點」等指代換成實際的名稱）；"
    "提問本身已經完整時，保持原意、只做必要的潤飾。\n"
    "2. keywords：3 到 6 個文件中可能出現的關鍵詞或同義詞（例如「胸口悶痛」可補上「胸悶」「心絞痛」）。\n"
    "不要回答問題。使用繁體中文（專有名詞保留原文）。"
    '只輸出 JSON：{"query": "...", "keywords": ["...", "..."]}'
)


def rewrite_query(question: str, history: list[dict] | None, topics: list[str], meter=None) -> dict | None:
    """A standalone search query plus extra keywords for the question. None if the AI is unavailable or fails."""
    if not available():
        return None
    recent = [f"{'使用者' if m['role'] == 'user' else '助理'}：{m['content'][:300]}" for m in (history or [])][-6:]
    user = (f"資料庫主題：{'、'.join(topics[:20])}\n\n"
            + ("先前的對話：\n" + "\n".join(recent) + "\n\n" if recent else "")
            + f"這次的提問：{question}")
    try:
        data = json.loads(_complete(_REWRITE_SYSTEM, user, meter=meter, kind="rewrite",
                                    response_format={"type": "json_object"}))
    except (LLMError, ValueError):
        return None
    query = str(data.get("query") or "").strip()
    keywords = [str(k).strip()[:30] for k in data.get("keywords") or [] if str(k).strip()][:6]
    if not query or len(query) > 300:
        return None
    return {"query": query, "keywords": keywords}


_RERANK_SYSTEM = (
    "你是搜尋結果的重新排序器。請判斷每一段文件內容對回答使用者問題有多大幫助，給 0 到 10 分："
    "10 = 直接包含答案；6~8 = 部分相關、有幫助；3~5 = 同主題但沒回答到；0~2 = 無關。\n"
    '只輸出 JSON：{"scores": [分數1, 分數2, ...]}，分數順序與段落編號相同，數量必須等於段落數。'
)


def rerank(question: str, passages: list[dict], meter=None) -> list[float] | None:
    """A 0~10 usefulness score per passage, judged by the AI. None if unavailable or the reply is unusable."""
    if not available() or not passages:
        return None
    body = "\n\n".join(f"[{i}] {p['text'][:450]}" for i, p in enumerate(passages, start=1))
    user = f"問題：{question}\n\n共 {len(passages)} 段：\n\n{body}"
    try:
        scores = json.loads(_complete(_RERANK_SYSTEM, user, meter=meter, kind="rerank", max_tokens=120,
                                      response_format={"type": "json_object"})).get("scores")
    except (LLMError, ValueError, AttributeError):
        return None
    if not isinstance(scores, list) or len(scores) != len(passages):
        return None
    try:
        return [min(10.0, max(0.0, float(s))) for s in scores]
    except (TypeError, ValueError):
        return None


# ---------- knowledge base overview ----------

_OVERVIEW_SYSTEM = (
    "你會收到某個知識庫中各文件與影片的節錄。請用繁體中文整理：\n"
    "1. summary：用 2 到 4 句話說明這個知識庫涵蓋哪些主題、適合問什麼（不要逐一列檔名）。\n"
    "2. questions：5 個使用者可以問、而且能從這些內容找到答案的具體問題（每題 25 字以內）。\n"
    "只根據節錄內容，不要加入外部知識，不要使用 Markdown 符號。"
    '只輸出 JSON：{"summary": "...", "questions": ["...", "..."]}'
)


def kb_overview(kb_name: str, excerpts: str, meter=None) -> dict:
    """Summary and suggested questions for a knowledge base. Raises LLMError on failure."""
    raw = _complete(_OVERVIEW_SYSTEM, f"知識庫名稱：{kb_name}\n\n{excerpts}", meter=meter, kind="overview",
                    response_format={"type": "json_object"})
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise LLMError("other") from exc
    summary = str(data.get("summary") or "").replace("**", "").strip()
    questions = [str(q).strip()[:60] for q in data.get("questions") or [] if str(q).strip()][:5]
    if not summary:
        raise LLMError("other")
    return {"summary": summary, "questions": questions}


# ---------- embeddings (semantic search) ----------

def embed(texts: list[str], meter=None) -> list[list[float]]:
    """Embedding vectors for the texts (batched). Raises LLMError on failure."""
    if not available():
        raise LLMError("unavailable")
    model = config.EMBEDDING_MODEL
    vectors: list[list[float]] = []
    try:
        client = _client()
        for i in range(0, len(texts), 100):
            batch = [t[:6000] or " " for t in texts[i:i + 100]]
            response = client.embeddings.create(model=model, input=batch)
            vectors += [item.embedding for item in sorted(response.data, key=lambda d: d.index)]
            if meter is not None and response.usage is not None:
                meter.tokens("embedding", model, response.usage.prompt_tokens or 0, 0)
    except Exception as exc:
        raise _error(exc) from exc
    return vectors


# ---------- photos ----------

_VISION_SYSTEM = (
    "你會收到一張使用者上傳到知識庫的照片或圖片。請把圖片內容轉成可搜尋的繁體中文文字：\n"
    "1. 若圖片中有文字（文件、表格、海報、截圖、手寫），請完整、逐字轉錄，保留原本的段落與表格順序。\n"
    "2. 接著用一段文字描述圖片的主要內容（人物、物品、場景、圖表重點）。\n"
    "不要加入圖片以外的推測，不要使用 Markdown 符號。"
)

_IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def describe_image(data: bytes, file_type: str, meter=None) -> str:
    """Text found in a photo plus a short description, so the photo can be searched like a document."""
    if not available():
        raise LLMError("unavailable")
    url = f"data:{_IMAGE_TYPES.get(file_type, 'image/jpeg')};base64,{base64.b64encode(data).decode()}"
    content = [{"type": "text", "text": "請處理這張圖片。"}, {"type": "image_url", "image_url": {"url": url}}]
    return _complete(_VISION_SYSTEM, content, meter=meter, kind="vision", max_tokens=3000)


# ---------- answers ----------

def _format_passages(passages: list[dict]) -> str:
    parts = []
    for i, p in enumerate(passages, start=1):
        if p.get("kind") == "video":
            where = f"YouTube 影片字幕「{p['file_name']}」，約 {p['start'] // 60}:{p['start'] % 60:02d} 處"
        else:
            where = p["file_name"] + (f"，第 {p['page']} 頁" if p.get("page") else "")
        parts.append(f"[{i}]（{p['kb_name']}／{where}）\n{p['text']}")
    return "\n\n".join(parts)


NOT_FOUND = "NOT_FOUND"

_SPOKEN_STYLE = (
    "這個回答會被念出來給使用者聽：請用自然、親切的口語回答，像真人在聊天，"
    "簡短扼要（大約 3 到 5 句），不要用條列、編號、表格、Markdown 符號或 [1] 之類的引用標記。"
)
_HISTORY_NOTE = "先前的對話只用來理解使用者在問什麼（例如「它」、「那第二點呢」指的是什麼）。"


def grounded_stream(question: str, passages: list[dict], history: list[dict] | None = None,
                    spoken: bool = False, meter=None) -> Iterator[str]:
    """Answer only from the passages, streamed. Yields nothing at all when the passages
    do not contain the answer (the model's NOT_FOUND reply is held back, never shown)."""
    system = (
        "你是文件問答助理。只能根據提供的文件段落回答，不得加入段落以外的知識。"
        f"如果所有段落合起來都不足以回答問題，只輸出 {NOT_FOUND} 這個字，不要輸出其他內容。"
        "請使用與使用者問題相同的語言回答，可以用 [1]、[2] 標示引用的段落編號。"
        "回答不要使用 Markdown 符號（例如 ** 或 #），條列時用「・」或數字即可。"
        + (_HISTORY_NOTE if history else "")
        + (_SPOKEN_STYLE if spoken else "")
    )
    user = f"文件段落：\n{_format_passages(passages)}\n\n問題：{question}"
    held = ""
    released = False
    for piece in _stream(system, user, history, meter=meter, kind="answer"):
        if released:
            yield piece
            continue
        held += piece
        start = held.lstrip().upper()
        if NOT_FOUND.startswith(start[:len(NOT_FOUND)]) and len(start) <= len(NOT_FOUND) + 10:
            continue  # could still be "NOT_FOUND": keep waiting
        released = True
        yield held
    # Ended while still held: either NOT_FOUND (yield nothing) or a very short real answer.
    if not released and held.strip() and NOT_FOUND not in held.upper():
        yield held


def fallback_stream(question: str, history: list[dict] | None = None, spoken: bool = False,
                    used_tools: set | None = None, meter=None) -> Iterator[str]:
    """General-knowledge answer, streamed. Only the question (and chat history) is sent: no document passages.
    The AI knows the current Taiwan date/time and can look up Taiwan weather forecasts."""
    system = (
        "你是一般知識助理。使用者的文件中找不到足夠相關的內容，請用你的一般知識回答。"
        "請使用與使用者問題相同的語言回答，內容簡潔。"
        f"現在是 {now_text()}。被問到日期、星期、時間時，直接依此回答（可包含年月日、星期、時與分）；"
        "「明天」「下週一」等相對日期也以此推算；「週末」指星期六和星期日，只回答那兩天。"
        "被問到台灣任何縣市的天氣、氣溫或會不會下雨時，一定要直接呼叫 get_taiwan_weather 查詢後再回答，"
        "不要先向使用者確認、也不要自己猜；問到多個縣市就每個縣市都查。"
        "只有完全沒提到任何地點時，才問使用者想查哪個縣市。預報最多 7 天，超過的日期要說明查不到。"
        "回答不要使用 Markdown 符號（例如 ** 或 #），條列時用「・」或數字即可。"
        + (_HISTORY_NOTE if history else "")
        + (_SPOKEN_STYLE if spoken else "")
    )
    yield from _stream(system, f"問題：{question}", history, tools=[WEATHER_TOOL], used_tools=used_tools,
                       meter=meter, kind="fallback")


def followups(question: str, answer: str, topics: list[str], meter=None) -> list[str]:
    """Three short follow-up questions the user may want to ask next. Empty list on any failure."""
    if not available():
        return []
    system = (
        "根據使用者剛才的提問與得到的回答，提出 3 個使用者接下來可能想問的追問。"
        "每個追問要簡短（20 字以內）、具體、用繁體中文，並且能在相同主題的資料中找到答案。"
        '只輸出 JSON，格式為 {"questions": ["...", "...", "..."]}。'
    )
    user = (f"資料庫主題：{'、'.join(topics[:15])}\n\n提問：{question}\n\n回答：{answer[:1500]}")
    try:
        raw = _complete(system, user, meter=meter, kind="followups", response_format={"type": "json_object"})
        items = json.loads(raw).get("questions", [])
    except (LLMError, ValueError, AttributeError):
        return []
    return [q.strip()[:60] for q in items if isinstance(q, str) and q.strip()][:3]


# ---------- text to speech ----------

TTS_MODEL = "gpt-4o-mini-tts"
TTS_VOICE = "coral"
TTS_INSTRUCTIONS = (
    "用台灣華語、溫暖親切的語氣說話，像一位有耐心的朋友在面對面聊天。"
    "語速自然、適度停頓，語調有起伏，不要像在念稿。"
)


def speech(text: str, meter=None) -> bytes:
    """Turn text into natural-sounding speech (MP3) with OpenAI TTS."""
    if not available():
        raise LLMError("unavailable")
    import openai

    client = _client()
    try:
        try:
            response = client.audio.speech.create(
                model=TTS_MODEL, voice=TTS_VOICE, input=text,
                instructions=TTS_INSTRUCTIONS, response_format="mp3",
            )
            model = TTS_MODEL
        except openai.NotFoundError:  # older accounts: fall back to tts-1 (no tone instructions)
            response = client.audio.speech.create(model="tts-1", voice="nova", input=text, response_format="mp3")
            model = "tts-1"
        audio = response.read()
    except Exception as exc:
        raise _error(exc) from exc
    if meter is not None:
        meter.tts(model, len(text))
    return audio
