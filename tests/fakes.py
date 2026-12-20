"""A stand-in for the OpenAI client: no network, no key, no cost.

Each kind of AI call is recognised by its system prompt, and answers from `FakeAI.replies[kind]`:
  - a string           -> that text (streamed in small pieces for streamed calls)
  - a callable(msgs)   -> its return value (string)
  - an Exception       -> raised
  - ToolCall(...)      -> (streamed calls) a tool call first, then the given text
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from types import SimpleNamespace as NS

import numpy as np

KINDS = {
    "你是語音辨識校正器": "correct",
    "你是知識庫搜尋的查詢改寫器": "rewrite",
    "你是搜尋結果的重新排序器": "rerank",
    "你會收到某個知識庫": "overview",
    "你會收到一張使用者上傳": "vision",
    "你是文件問答助理": "grounded",
    "你是一般知識助理": "fallback",
    "根據使用者剛才的提問": "followups",
}

USAGE = NS(prompt_tokens=10, completion_tokens=5)


@dataclass
class ToolCall:
    name: str
    arguments: str
    then: str


def embed_text(text: str, dims: int = 64) -> list[float]:
    """Deterministic vector: texts sharing characters point in similar directions."""
    vec = np.zeros(dims, dtype=np.float32)
    for ch in text:
        vec[int(hashlib.md5(ch.encode()).hexdigest(), 16) % dims] += 1.0
    if not vec.any():
        vec[0] = 1.0
    return vec.tolist()


class FakeAI:
    def __init__(self):
        self.replies: dict = {
            "correct": lambda msgs: msgs[-1]["content"].rsplit("語音辨識結果：", 1)[-1],
            "rewrite": json.dumps({"query": "改寫後的問題", "keywords": ["關鍵詞"]}, ensure_ascii=False),
            "rerank": lambda msgs: json.dumps(
                {"scores": [5] * int(re.search(r"共 (\d+) 段", msgs[-1]["content"]).group(1))}),
            "overview": json.dumps({"summary": "這是摘要。", "questions": ["問題一？", "問題二？"]},
                                   ensure_ascii=False),
            "vision": "照片裡的文字：心臟病預防",
            "grounded": "根據資料，答案是這樣 [1]。",
            "fallback": "這是 AI 的一般知識回答。",
            "followups": json.dumps({"questions": ["追問一", "追問二", "追問三"]}, ensure_ascii=False),
        }
        self.calls: list[tuple[str, dict]] = []
        self.embed_error: Exception | None = None
        self.speech_error: Exception | None = None
        self.embed_calls = 0
        # The OpenAI client surface that llm.py uses.
        self.chat = NS(completions=NS(create=self._chat))
        self.embeddings = NS(create=self._embed)
        self.audio = NS(speech=NS(create=self._speech))

    def kinds(self) -> list[str]:
        return [kind for kind, _ in self.calls]

    # ---- chat ----
    def _kind(self, messages) -> str:
        system = messages[0]["content"]
        for prefix, kind in KINDS.items():
            if system.startswith(prefix):
                return kind
        raise AssertionError(f"unknown prompt: {system[:30]}")

    def _reply(self, kind, messages):
        reply = self.replies[kind]
        if isinstance(reply, Exception):
            raise reply
        if callable(reply) and not isinstance(reply, ToolCall):
            reply = reply(messages)
        return reply

    def _chat(self, **kwargs):
        messages = kwargs["messages"]
        kind = self._kind(messages)
        self.calls.append((kind, kwargs))
        if kwargs.get("stream"):
            return self._streamed(kind, messages)
        reply = self._reply(kind, messages)
        return NS(usage=USAGE, choices=[NS(message=NS(content=reply))])

    def _streamed(self, kind, messages):
        reply = self._reply(kind, messages)
        if isinstance(reply, ToolCall) and messages[-1]["role"] != "tool":
            call = NS(index=0, id="call_1", function=NS(name=reply.name, arguments=reply.arguments))
            yield NS(usage=None, choices=[NS(delta=NS(content=None, tool_calls=[call]))])
            yield NS(usage=USAGE, choices=[])
            return
        if isinstance(reply, ToolCall):
            reply = reply.then
        for i in range(0, len(reply), 4):
            yield NS(usage=None, choices=[NS(delta=NS(content=reply[i:i + 4], tool_calls=None))])
        yield NS(usage=USAGE, choices=[])

    # ---- embeddings / speech ----
    def _embed(self, model, input):
        self.embed_calls += 1
        if self.embed_error:
            raise self.embed_error
        data = [NS(index=i, embedding=embed_text(t)) for i, t in enumerate(input)]
        return NS(data=list(reversed(data)), usage=NS(prompt_tokens=len(input)))

    def _speech(self, **kwargs):
        if self.speech_error:
            error, self.speech_error = self.speech_error, None
            raise error
        return NS(read=lambda: b"ID3fake-mp3")
