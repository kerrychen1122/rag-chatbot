"""One Q&A turn, streamed: search the KBs of the chat room, then stream a KB answer or the AI fallback.

The answer arrives as a sequence of events (one JSON object per line):
  start     -> the (possibly speech-corrected) question
  answer    -> the answer type is known: kb / ai / none / error, plus notices and label
  delta     -> a piece of the answer text
  done      -> the full answer with its sources (saved to the conversation)
  followups -> suggested follow-up questions
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

from . import chats, knowledge, llm, usage

log = logging.getLogger("qa")

ERROR_MESSAGES = {
    "unavailable": "找不到相關內容，且尚未設定 AI 服務（OPENAI_API_KEY），無法提供 AI 回答。",
    "timeout": "AI 服務回應逾時（超過 30 秒），請稍後再試。",
    "auth": "AI 服務的金鑰無效，請檢查 OPENAI_API_KEY 設定。",
    "connection": "無法連線到 AI 服務，請檢查網路後再試。",
    "other": "AI 服務暫時無法回應，請稍後再試。",
}
WEATHER_SOURCE = "天氣資料來源：Open-Meteo 預報"


class QuestionError(Exception):
    pass


class Turn:
    """Everything one question needs, validated before streaming starts."""

    def __init__(self, account_id: str, conversation: dict, question: str, kb_ids: list[int],
                 kbs: dict, spoken: bool):
        self.account_id = account_id
        self.conversation = conversation
        self.question = question
        self.kb_ids = kb_ids
        self.kbs = kbs
        self.selected = [kbs[k] for k in kb_ids]
        self.spoken = spoken
        self.meter = usage.Meter(account_id)


def prepare(account_id: str, room: str, question: str, kb_ids: list | None, spoken: bool = False) -> Turn:
    """Questions always go into the room's record for today (Taiwan date)."""
    question = (question or "").strip()
    if not question:
        raise QuestionError("請輸入問題。")
    if len(question) > 2000:
        raise QuestionError("問題太長，請縮短到 2000 字以內。")
    kbs = {kb["id"]: kb for kb in knowledge.list_kbs(account_id)}
    chat_room = chats.get_room(account_id, room)
    if chat_room is None:
        raise QuestionError("找不到這個聊天室，可能已被刪除，請重新整理頁面。")
    # The room's own ticked KBs decide what is searched (kb_ids from the request is ignored).
    kb_ids = [kb for kb in chat_room["kb_ids"] if kb in kbs]
    if not kb_ids:
        raise QuestionError("這個聊天室還沒有勾選資料庫，請在左側聊天室勾選至少一個資料庫。")
    conversation = chats.today_conversation(account_id, room, kb_ids)
    return Turn(account_id, conversation, question, kb_ids, kbs, spoken)


def _topics(turn: Turn) -> list[str]:
    ids = set(turn.kb_ids)
    topics = [f"資料庫：{kb['name']}" for kb in turn.selected]
    topics += [d["file_name"].rsplit(".", 1)[0] for d in knowledge.list_documents(turn.account_id) if d["kb_id"] in ids]
    topics += [v["title"] for v in knowledge.list_videos(turn.account_id) if v["kb_id"] in ids]
    return topics


CANDIDATES = 10  # passages gathered before reranking
CONTEXT_SIZE = 4  # passages given to the AI for the answer


def _key(p: dict) -> tuple:
    return (p["kind"], p.get("document_id") or p.get("url"), p.get("page"), p["text"][:80])


def _search(turn: Turn, question: str, history: list[dict]):
    """Generator: yields "status" events and returns (passages, empty KB names, info). Retrieval in three steps:
    1. Query rewriting (follow-ups only): the AI turns "那要怎麼預防？" into a standalone question plus keywords.
    2. Hybrid search with both the original and the rewritten query; candidates are merged.
    3. Reranking: the AI scores how useful each candidate is, and the best ones go first.
    Without an AI key, falls back to searching with the previous question attached."""
    info: dict = {}

    def run(query: str):
        return knowledge.search(turn.account_id, turn.kb_ids, query, top_k=CANDIDATES, meter=turn.meter)

    rewrite = None
    if history and llm.available():
        yield {"event": "status", "text": "🔎 理解追問、改寫查詢中…"}
        # The rewrite and the search with the original question run at the same time.
        with ThreadPoolExecutor(max_workers=2) as pool:
            original = pool.submit(run, question)
            rewrite = llm.rewrite_query(question, history, _topics(turn), turn.meter)
            results = [original.result()]
    else:
        yield {"event": "status", "text": "🔎 搜尋資料庫中…"}
        results = [run(question)]
    if rewrite:
        results.append(run(" ".join([rewrite["query"], *rewrite["keywords"]])))
        if rewrite["query"].strip("？?。 ") != question.strip("？?。 "):
            info["rewritten"] = rewrite["query"]
        if rewrite["keywords"]:
            info["keywords"] = rewrite["keywords"]
    else:
        previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), None)
        if previous:
            results.append(run(f"{previous} {question}"))

    merged: dict[tuple, dict] = {}
    empty_kbs: list[str] = results[0][1]
    for found, _empty in results:
        for p in found:
            key = _key(p)
            if key not in merged or p["score"] > merged[key]["score"]:
                merged[key] = p
    passages = sorted(merged.values(), key=lambda p: p["score"], reverse=True)[:CANDIDATES]
    # Highlight the user's own words in the sources, plus the extra keywords.
    own_terms = knowledge._query_terms(question)
    for p in passages:
        p["terms"] = list(dict.fromkeys(own_terms + info.get("keywords", [])))

    if len(passages) > 1 and llm.available():
        yield {"event": "status", "text": f"📑 AI 重新排序 {len(passages)} 段候選內容…"}
        scores = llm.rerank(rewrite["query"] if rewrite else question, passages, turn.meter)
        if scores:
            for p, s in zip(passages, scores):
                p["rerank"] = round(s, 1)
            passages.sort(key=lambda p: (p["rerank"], p["score"]), reverse=True)
            info["reranked"] = len(passages)
    return passages, empty_kbs, info


def _search_note(info: dict) -> str | None:
    parts = []
    if info.get("rewritten"):
        parts.append(f"以「{info['rewritten']}」搜尋")
    if info.get("reranked"):
        parts.append(f"AI 從 {info['reranked']} 段候選內容重新排序")
    return "🔎 " + "・".join(parts) if parts else None


def stream(turn: Turn) -> Iterator[dict]:
    """Run the turn and yield events. The question and the answer are saved to the conversation."""
    conversation_id = turn.conversation["id"]
    history = chats.history(conversation_id)
    heard = turn.question
    question = turn.question
    result = {"type": "error", "content": ERROR_MESSAGES["other"], "sources": [], "notices": []}
    try:
        if turn.spoken:
            # Voice questions may contain misheard words ("相片" for "心臟病"): fix them first,
            # using the room's KB names, document names and video titles as hints.
            question = llm.correct_transcript(question, _topics(turn), history, turn.meter)
        start = {"event": "start", "question": question}
        if question != heard:
            start["heard"] = heard
        yield start
        chats.add_message(conversation_id, "user", question, {"heard": heard} if question != heard else None,
                          title=question, kb_ids=turn.kb_ids)

        result = yield from _answer(turn, question, history)
    except Exception:
        log.exception("answer failed")
        result = {"type": "error", "content": "處理問題時發生錯誤，請再試一次。", "sources": [], "notices": []}
        yield {"event": "answer", "type": "error", "notices": []}
        yield {"event": "delta", "text": result["content"]}
    finally:
        turn.meter.question(result["type"], turn.spoken)

    if question != heard:
        result["heard"] = heard
    result["question"] = question
    message_id = chats.add_message(conversation_id, "assistant", result["content"], _meta(result))
    yield {"event": "done", **result, "message_id": message_id}

    # Suggested follow-up questions (after the answer is already on screen).
    if result["type"] in ("kb", "ai"):
        questions = llm.followups(question, result["content"], _topics(turn), turn.meter)
        if questions:
            result["followups"] = questions
            chats.update_meta(message_id, _meta(result))
            yield {"event": "followups", "questions": questions}
    turn.meter.flush()


def _meta(result: dict) -> dict:
    return {k: result[k] for k in ("type", "label", "data_source", "sources", "notices", "followups", "heard",
                                   "search_note") if result.get(k)}


def _answer(turn: Turn, question: str, history: list[dict]):
    """Generator: yields answer/delta events and returns the final result dict."""
    passages, empty_kbs, info = yield from _search(turn, question, history)
    # For the browser console (testers): what the search found, before the answer is written.
    yield {"event": "debug", "search": {
        "rewritten": info.get("rewritten"), "keywords": info.get("keywords"), "reranked": info.get("reranked"),
        "candidates": len(passages), "empty_kbs": empty_kbs,
        "top": [{"kb": p.get("kb_name"), "file": p.get("file_name"), "page": p.get("page"), "score": p["score"],
                 "rerank": p.get("rerank"), "threshold": turn.kbs[p["kb_id"]]["threshold"]} for p in passages[:5]],
    }}
    result = yield from _answer_from(turn, question, history, passages, empty_kbs)
    note = _search_note(info)
    if note and result["type"] == "kb":
        result["search_note"] = note
    return result


CITATION = re.compile(r"[\[【]\s*(\d+)\s*[\]】]")


def _cited(text: str) -> set[int]:
    """The passage numbers an answer cites: [2], and also 【2】, which the AI sometimes writes in Chinese."""
    return {int(n) for n in CITATION.findall(text)}


def _answer_from(turn: Turn, question: str, history: list[dict], passages: list[dict], empty_kbs: list[str]):
    notices = [f"「{name}」資料庫沒有文件或影片，未納入查詢。" for name in empty_kbs]
    for p in passages:  # the threshold of the KB the passage comes from
        p["threshold"] = turn.kbs[p["kb_id"]]["threshold"]
    relevant = [p for p in passages if p["score"] >= p["threshold"]]

    if relevant and llm.available():
        # Give the AI the best passages (after reranking; neighbouring passages often hold the actual answer).
        context = passages[:CONTEXT_SIZE]
        yield {"event": "status", "text": "✍️ 根據資料整理回答中…"}
        text = ""
        try:
            for piece in llm.grounded_stream(question, context, history, turn.spoken, turn.meter):
                if not text:
                    yield {"event": "answer", "type": "kb", "notices": notices}
                text += piece
                yield {"event": "delta", "text": piece}
        except llm.LLMError:
            if text:  # failed half way: keep what arrived
                text += "\n（回答中斷，請再問一次）"
                yield {"event": "delta", "text": "\n（回答中斷，請再問一次）"}
            else:
                text = None  # AI failed before answering: show the raw passages below
        if text:
            # Show only passages at or above the threshold, plus any lower one the AI actually cited.
            cited = _cited(text)
            sources = [{**p, "n": i} for i, p in enumerate(context, start=1)
                       if p["score"] >= p["threshold"] or i in cited]
            return {"type": "kb", "content": text.strip(), "sources": sources, "notices": notices}
        if text == "":
            # The AI read the passages and found no answer: treat as "not in the database".
            return (yield from _not_found(turn, question, notices, history))

    if relevant:  # no AI available (or it failed): list the passages themselves
        sources = [{**p, "n": i} for i, p in enumerate(relevant[:3], start=1)]
        content = "以下是資料庫中最相關的內容：\n\n" + "\n\n".join(f"[{p['n']}] {p['text']}" for p in sources)
        yield {"event": "answer", "type": "kb", "notices": notices}
        yield {"event": "delta", "text": content}
        return {"type": "kb", "content": content, "sources": sources, "notices": notices}

    return (yield from _not_found(turn, question, notices, history))


def _not_found(turn: Turn, question: str, notices: list[str], history: list[dict]):
    """Nothing relevant in the KBs. The AI answers only if every searched KB allows it,
    so a KB set to "no AI reply" is never answered from outside its own content."""
    blocked = [kb["name"] for kb in turn.selected if not kb["ai_fallback"]]
    if blocked:
        names = "、".join(f"「{n}」" for n in blocked)
        result = {"type": "none", "content": "在資料庫中找不到相關答案。",
                  "label": f"{names}已關閉「無資料時用 AI 回復」，所以沒有改用 AI 回答。",
                  "sources": [], "notices": notices}
        yield {"event": "answer", "type": "none", "label": result["label"], "notices": notices}
        yield {"event": "delta", "text": result["content"]}
        return result

    used_tools: set = set()
    text = ""
    try:
        for piece in llm.fallback_stream(question, history, turn.spoken, used_tools, turn.meter):
            if not text:
                yield {"event": "answer", "type": "ai", "label": "此為 AI 回復", "notices": notices}
            text += piece
            yield {"event": "delta", "text": piece}
    except llm.LLMError as exc:
        if not text:
            content = ERROR_MESSAGES.get(exc.kind, ERROR_MESSAGES["other"])
            yield {"event": "answer", "type": "error", "notices": notices}
            yield {"event": "delta", "text": content}
            return {"type": "error", "content": content, "sources": [], "notices": notices}
        text += "\n（回答中斷，請再問一次）"
        yield {"event": "delta", "text": "\n（回答中斷，請再問一次）"}
    return {"type": "ai", "content": text.strip(), "label": "此為 AI 回復",
            "data_source": WEATHER_SOURCE if "get_taiwan_weather" in used_tools else None,
            "sources": [], "notices": notices}
