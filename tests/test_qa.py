"""One question, end to end through qa.py: KB answer, AI fallback, "no AI" KBs, errors, follow-ups."""

import pytest

from app import chats, llm, qa, usage

from .conftest import add_kb, add_text

QUESTION = "加班費怎麼計算？"


def _room(kb_ids, account="acct1"):
    return chats.create_room(account, "測試", kb_ids)["key"]


def _ask(room, question=QUESTION, account="acct1", spoken=False):
    turn = qa.prepare(account, room, question, None, spoken)
    events = list(qa.stream(turn))
    return events, next(e for e in events if e["event"] == "done")


def _labor_kb(**settings):
    kb = add_kb("acct1", "勞基法", **settings)
    add_text("acct1", kb["id"], "加班.txt", "延長工作時間的加班費計算：前兩小時加給三分之一以上。")
    return kb


# ---------- validation ----------

@pytest.mark.parametrize("question, message", [("  ", "請輸入問題"), ("問" * 2001, "太長")])
def test_question_validation(question, message):
    kb = _labor_kb()
    with pytest.raises(qa.QuestionError, match=message):
        qa.prepare("acct1", _room([kb["id"]]), question, None)


def test_room_must_exist_and_have_kbs():
    with pytest.raises(qa.QuestionError, match="找不到這個聊天室"):
        qa.prepare("acct1", "room:999", QUESTION, None)
    with pytest.raises(qa.QuestionError, match="還沒有勾選資料庫"):
        qa.prepare("acct1", _room([]), QUESTION, None)


def test_someone_elses_room_is_not_found():
    kb = _labor_kb()
    with pytest.raises(qa.QuestionError, match="找不到這個聊天室"):
        qa.prepare("acct2", _room([kb["id"]]), QUESTION, None)


# ---------- answers ----------

def test_kb_answer_with_sources(ai):
    kb = _labor_kb()
    events, done = _ask(_room([kb["id"]]))
    kinds = [e["event"] for e in events]
    assert kinds[0] == "start" and "answer" in kinds and kinds[-1] == "followups"
    assert kinds.index("answer") < kinds.index("delta") < kinds.index("done")
    assert done["type"] == "kb" and done["content"] == "根據資料，答案是這樣 [1]。"
    assert done["sources"][0]["file_name"] == "加班.txt" and done["sources"][0]["n"] == 1
    assert "label" not in done


def test_a_passage_cited_in_chinese_brackets_is_still_listed(ai):
    """The AI was told to write [2] but sometimes writes 【2】; the cited passage must not disappear."""
    assert qa._cited("可以【2】，也見 [3] 與【 1 】。") == {1, 2, 3}
    assert qa._cited("第 2 條、[a]、2024 年") == set()

    kb = _labor_kb()  # threshold 0.40
    turn = qa.prepare("acct1", _room([kb["id"]]), QUESTION, None)
    passages = [{"kb_id": kb["id"], "kb_name": "勞基法", "file_name": f"{n}.txt", "text": "加班費", "score": score}
                for n, score in [("above", 0.9), ("below", 0.1), ("uncited", 0.1)]]
    ai.replies["grounded"] = "可以，前兩小時加給三分之一【2】。"
    answer = qa._answer_from(turn, QUESTION, [], passages, [])
    with pytest.raises(StopIteration) as stop:
        while True:
            next(answer)
    assert [s["file_name"] for s in stop.value.value["sources"]] == ["above.txt", "below.txt"]


def test_answer_is_saved_to_todays_record(ai):
    kb = _labor_kb()
    room = _room([kb["id"]])
    _, done = _ask(room)
    conversation = chats.list_conversations("acct1", room)[0]
    messages = chats.get_messages("acct1", conversation["id"])
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert conversation["title"] == QUESTION
    assert messages[1]["meta"]["followups"] == ["追問一", "追問二", "追問三"]
    assert done["message_id"] == messages[1]["id"]


def test_no_relevant_passage_falls_back_to_ai_with_label(ai):
    kb = _labor_kb()
    events, done = _ask(_room([kb["id"]]), "今天台北天氣如何？")
    assert done["type"] == "ai" and done["label"] == "此為 AI 回復"
    assert done["content"] == "這是 AI 的一般知識回答。" and done["sources"] == []
    answer = next(e for e in events if e["event"] == "answer")
    assert answer["label"] == "此為 AI 回復"


def test_ai_reading_passages_and_finding_nothing_goes_to_fallback(ai):
    kb = _labor_kb()
    ai.replies["grounded"] = "NOT_FOUND"
    _, done = _ask(_room([kb["id"]]))
    assert done["type"] == "ai"
    assert ai.kinds().count("grounded") == 1 and "fallback" in ai.kinds()


def test_kb_with_ai_fallback_off_never_answers_from_outside(ai):
    kb = _labor_kb(ai_fallback=False)
    _, done = _ask(_room([kb["id"]]), "今天台北天氣如何？")
    assert done["type"] == "none" and done["content"] == "在資料庫中找不到相關答案。"
    assert "「勞基法」已關閉" in done["label"]
    assert "fallback" not in ai.kinds()


def test_one_blocked_kb_among_several_blocks_the_fallback(ai):
    open_kb = _labor_kb()
    closed = add_kb("acct1", "心臟病", ai_fallback=False)
    add_text("acct1", closed["id"], "a.txt", "心臟病的症狀")
    _, done = _ask(_room([open_kb["id"], closed["id"]]), "楓之谷怎麼練功？")
    assert done["type"] == "none" and "「心臟病」" in done["label"] and "勞基法" not in done["label"]


def test_threshold_decides_relevance():
    kb = _labor_kb(threshold=1.0)  # only a passage containing every key term counts
    _, done = _ask(_room([kb["id"]]), "加班費和特休假")
    assert done["type"] == "error"  # not relevant, and without AI there is no fallback
    assert done["content"] == qa.ERROR_MESSAGES["unavailable"]


def test_without_ai_relevant_passages_are_listed():
    kb = _labor_kb()
    _, done = _ask(_room([kb["id"]]))
    assert done["type"] == "kb"
    assert done["content"].startswith("以下是資料庫中最相關的內容：")
    assert "followups" not in done


def test_empty_kb_gets_a_notice(ai):
    kb = _labor_kb()
    empty = add_kb("acct1", "心臟病")
    _, done = _ask(_room([kb["id"], empty["id"]]))
    assert done["notices"] == ["「心臟病」資料庫沒有文件或影片，未納入查詢。"]


# ---------- AI failures ----------

def test_grounded_failure_before_any_text_shows_passages(ai):
    kb = _labor_kb()
    ai.replies["grounded"] = llm.LLMError("timeout")
    _, done = _ask(_room([kb["id"]]))
    assert done["type"] == "kb" and done["content"].startswith("以下是資料庫中最相關的內容")


@pytest.mark.parametrize("kind", ["timeout", "auth", "connection", "other"])
def test_fallback_failure_shows_a_clear_error(ai, kind):
    kb = _labor_kb()
    ai.replies["fallback"] = llm.LLMError(kind)
    _, done = _ask(_room([kb["id"]]), "今天台北天氣如何？")
    assert done["type"] == "error" and done["content"] == qa.ERROR_MESSAGES[kind]


def test_unexpected_error_is_caught_and_recorded(ai, monkeypatch):
    kb = _labor_kb()

    def boom(*args, **kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(qa, "_answer", boom)
    _, done = _ask(_room([kb["id"]]))
    assert done["type"] == "error" and done["content"] == "處理問題時發生錯誤，請再試一次。"
    assert usage.summary("acct1")["answer_types"]["error"] == 1


# ---------- follow-up questions, voice ----------

def test_follow_up_question_is_rewritten_and_reranked(ai):
    kb = _labor_kb()
    room = _room([kb["id"]])
    _ask(room)
    ai.replies["rewrite"] = '{"query": "加班費如何計算", "keywords": ["加班費"]}'
    events, done = _ask(room, "那假日呢？")
    assert "rewrite" in ai.kinds()
    debug = next(e for e in events if e["event"] == "debug")["search"]
    assert debug["rewritten"] == "加班費如何計算" and debug["keywords"] == ["加班費"]
    assert done["type"] == "kb"


def test_rerank_reorders_candidates(ai):
    kb = _labor_kb()
    add_text("acct1", kb["id"], "特休.txt", "加班費以外：特別休假依年資計算")
    ai.replies["rerank"] = '{"scores": [1, 9]}'
    _, done = _ask(_room([kb["id"]]))
    assert done["search_note"] == "🔎 AI 從 2 段候選內容重新排序"
    assert done["sources"][0]["rerank"] == 9.0


def test_follow_up_without_ai_searches_with_previous_question():
    kb = _labor_kb()
    room = _room([kb["id"]])
    _ask(room)
    _, done = _ask(room, "那假日呢？")  # alone this finds nothing; with the previous question it does
    assert done["type"] == "kb"


def test_spoken_question_is_corrected(ai):
    kb = _labor_kb()
    ai.replies["correct"] = QUESTION
    events, done = _ask(_room([kb["id"]]), "加班飛怎麼計算？", spoken=True)
    assert events[0] == {"event": "start", "question": QUESTION, "heard": "加班飛怎麼計算？"}
    assert done["heard"] == "加班飛怎麼計算？"
    assert usage.summary("acct1")["spoken"] == 1


def test_error_answers_are_left_out_of_history(ai):
    kb = _labor_kb()
    room = _room([kb["id"]])
    ai.replies["fallback"] = llm.LLMError("timeout")
    _ask(room, "今天台北天氣如何？")
    conversation = chats.list_conversations("acct1", room)[0]
    assert [m["role"] for m in chats.history(conversation["id"])] == ["user"]
