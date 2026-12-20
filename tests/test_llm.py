"""The AI layer (llm.py) against the fake client: parsing, guards, NOT_FOUND handling, errors."""

import json

import httpx2
import openai
import pytest

from app import llm, usage, weather

from .fakes import ToolCall


def test_unavailable_without_key():
    assert llm.available() is False
    with pytest.raises(llm.LLMError) as info:
        list(llm.fallback_stream("hi"))
    assert info.value.kind == "unavailable"
    with pytest.raises(llm.LLMError):
        llm.embed(["x"])
    with pytest.raises(llm.LLMError):
        llm.speech("hi")
    assert llm.rewrite_query("q", [], []) is None
    assert llm.rerank("q", [{"text": "a"}]) is None
    assert llm.followups("q", "a", []) == []
    assert llm.correct_transcript("相片", []) == "相片"


_REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")


@pytest.mark.parametrize("exc, kind", [
    (openai.APITimeoutError(request=_REQUEST), "timeout"),
    (openai.AuthenticationError("bad key", response=httpx2.Response(401, request=_REQUEST), body=None), "auth"),
    (openai.APIConnectionError(request=_REQUEST), "connection"),
    (RuntimeError("boom"), "other"),
])
def test_openai_errors_map_to_kinds(ai, exc, kind):
    ai.replies["fallback"] = exc
    with pytest.raises(llm.LLMError) as info:
        list(llm.fallback_stream("hi"))
    assert info.value.kind == kind


def test_grounded_stream_hides_not_found(ai):
    ai.replies["grounded"] = "NOT_FOUND"
    assert "".join(llm.grounded_stream("q", [_passage()])) == ""
    ai.replies["grounded"] = "  not_found  "
    assert "".join(llm.grounded_stream("q", [_passage()])) == ""


def test_grounded_stream_releases_real_answers(ai):
    ai.replies["grounded"] = "加班費是平日工資的 1.34 倍 [1]。"
    assert "".join(llm.grounded_stream("q", [_passage()])) == "加班費是平日工資的 1.34 倍 [1]。"
    ai.replies["grounded"] = "NO"  # a very short real answer that starts like NOT_FOUND
    assert "".join(llm.grounded_stream("q", [_passage()])) == "NO"


def test_grounded_prompt_contains_passages_with_their_source(ai):
    video = {**_passage(), "kind": "video", "file_name": "講座", "start": 75}
    list(llm.grounded_stream("q", [_passage(page=3), video], history=[{"role": "user", "content": "前一題"}],
                             spoken=True))
    messages = ai.calls[-1][1]["messages"]
    assert "勞基法／法規.txt，第 3 頁" in messages[-1]["content"]
    assert "約 1:15 處" in messages[-1]["content"]
    assert messages[1] == {"role": "user", "content": "前一題"}
    assert "念出來" in messages[0]["content"]


def test_fallback_can_call_the_weather_tool(ai, monkeypatch):
    monkeypatch.setattr(weather, "forecast", lambda county, days: {"county": county, "daily": []})
    ai.replies["fallback"] = ToolCall("get_taiwan_weather", '{"county": "台北"}', "台北明天晴。")
    used = set()
    assert "".join(llm.fallback_stream("台北明天天氣？", used_tools=used)) == "台北明天晴。"
    assert used == {"get_taiwan_weather"}
    tool_message = ai.calls[-1][1]["messages"][-1]
    assert tool_message["role"] == "tool" and json.loads(tool_message["content"])["county"] == "台北"


def test_tool_errors_are_returned_to_the_ai():
    assert "找不到" in json.loads(llm._run_tool("get_taiwan_weather", '{"county": "東京"}'))["error"]
    assert "unknown tool" in json.loads(llm._run_tool("other", "{}"))["error"]
    assert json.loads(llm._run_tool("get_taiwan_weather", "not json"))["error"] == "查詢失敗"


def test_weather_forecast_parses_open_meteo(monkeypatch):
    payload = {"current": {"temperature_2m": 20, "weather_code": 1},
               "daily": {"time": ["2026-12-21"], "weather_code": [61], "temperature_2m_max": [22],
                         "temperature_2m_min": [15], "precipitation_probability_max": [70]}}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(payload).encode()

    monkeypatch.setattr(weather.urllib.request, "urlopen", lambda url, timeout: Response())
    result = weather.forecast("台北", 3)
    assert result["county"] == "臺北市" and result["now"]["weather"] == "大致晴朗"
    assert result["daily"][0] == {"date": "12月21日（星期一）", "weather": "小雨", "max_temp_c": 22,
                                  "min_temp_c": 15, "rain_chance_percent": 70}


def test_weather_network_failure(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(weather.urllib.request, "urlopen", fail)
    with pytest.raises(weather.WeatherError, match="暫時無法連線"):
        weather.forecast("臺北市")


def test_rewrite_query(ai):
    assert llm.rewrite_query("那要怎麼預防？", [{"role": "user", "content": "心臟病"}], ["心臟病"]) == {
        "query": "改寫後的問題", "keywords": ["關鍵詞"]}
    for bad in ("not json", json.dumps({"query": ""}), json.dumps({"query": "x" * 301})):
        ai.replies["rewrite"] = bad
        assert llm.rewrite_query("q", [], []) is None


def test_rerank_scores_are_clamped_and_validated(ai):
    passages = [{"text": "a"}, {"text": "b"}]
    ai.replies["rerank"] = json.dumps({"scores": [12, -3]})
    assert llm.rerank("q", passages) == [10.0, 0.0]
    for bad in (json.dumps({"scores": [1]}), json.dumps({"scores": ["x", 1]}), "[]", "oops"):
        ai.replies["rerank"] = bad
        assert llm.rerank("q", passages) is None
    assert llm.rerank("q", []) is None


def test_correct_transcript_guards_against_rewrites(ai):
    ai.replies["correct"] = "「心臟病的症狀」"
    assert llm.correct_transcript("相片的症狀", ["心臟病"], [{"role": "user", "content": "前一題"}]) == "心臟病的症狀"
    ai.replies["correct"] = "這是一段很長的回答，模型沒有照指示只修正錯字，而是直接開始回答問題了"
    assert llm.correct_transcript("相片", []) == "相片"
    ai.replies["correct"] = llm.LLMError("timeout")
    assert llm.correct_transcript("相片", []) == "相片"


def test_followups_are_trimmed_to_three(ai):
    ai.replies["followups"] = json.dumps({"questions": ["一", " ", 5, "二", "三", "四"]})
    assert llm.followups("q", "a", []) == ["一", "二", "三"]
    ai.replies["followups"] = "oops"
    assert llm.followups("q", "a", []) == []


def test_kb_overview_validation(ai):
    ai.replies["overview"] = json.dumps({"summary": "**重點**摘要", "questions": ["q1"]})
    assert llm.kb_overview("kb", "text") == {"summary": "重點摘要", "questions": ["q1"]}
    ai.replies["overview"] = json.dumps({"summary": ""})
    with pytest.raises(llm.LLMError):
        llm.kb_overview("kb", "text")


def test_empty_completion_is_an_error(ai):
    ai.replies["overview"] = ""
    with pytest.raises(llm.LLMError):
        llm.kb_overview("kb", "text")


def test_usage_is_metered(ai):
    meter = usage.Meter("acct1")
    list(llm.fallback_stream("hi", meter=meter))
    llm.embed(["a", "b"], meter=meter)
    assert [e["kind"] for e in meter.events] == ["fallback", "embedding"]
    assert meter.events[0]["cost_usd"] > 0


def test_embed_keeps_input_order(ai):
    vectors = llm.embed(["心臟", "勞基法"])
    assert len(vectors) == 2 and vectors[0] != vectors[1]


def test_speech_falls_back_to_tts_1(ai):
    meter = usage.Meter("acct1")
    assert llm.speech("你好", meter) == b"ID3fake-mp3"
    ai.speech_error = openai.NotFoundError("no model", response=httpx2.Response(404, request=_REQUEST), body=None)
    assert llm.speech("你好", meter) == b"ID3fake-mp3"
    assert [e["model"] for e in meter.events] == ["gpt-4o-mini-tts", "tts-1"]


def test_now_text_is_taiwan_time():
    assert llm.now_text().endswith("（台灣時間）")


def _passage(page=None) -> dict:
    return {"kind": "document", "file_name": "法規.txt", "kb_name": "勞基法", "page": page, "text": "加班費"}
