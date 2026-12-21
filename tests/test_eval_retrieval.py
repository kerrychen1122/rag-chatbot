"""The retrieval evaluation tool: metrics, the threshold sweep, input errors. No key, no cost."""

from __future__ import annotations

import json

import pytest

from app import config
from tools import eval_retrieval as ev


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    """Two knowledge bases on disk and a questions file; the evaluation runs in the test database."""
    monkeypatch.setattr(ev, "EVAL_ACCOUNT", "acct2")
    for name in ("DATA_DIR", "DATABASE_URL", "APP_ACCOUNTS", "OPENAI_API_KEY"):
        monkeypatch.setenv(name, "")  # restored after the test (run() changes them)
    docs = tmp_path / "docs"
    (docs / "勞基法").mkdir(parents=True)
    (docs / "心臟病").mkdir()
    (docs / "勞基法" / "加班.txt").write_text("第 24 條 延長工作時間的加班費計算方式", encoding="utf-8")
    (docs / "勞基法" / "休假.txt").write_text("第 38 條 特別休假的天數依年資計算", encoding="utf-8")
    (docs / "心臟病" / "心肌梗塞.txt").write_text("心肌梗塞的症狀包括胸痛與呼吸困難", encoding="utf-8")
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps({"questions": [
        {"q": "加班費怎麼計算？", "kbs": ["勞基法"], "expect": "加班.txt", "contains": "第 24 條"},
        {"q": "特別休假有幾天？", "kbs": ["勞基法"], "expect": "休假.txt"},
        {"q": "心肌梗塞有什麼症狀？", "kbs": ["勞基法", "心臟病"], "expect": "心肌梗塞.txt"},
        {"q": "火星有幾顆衛星？", "kbs": ["勞基法", "心臟病"], "expect": None},
        {"q": "加班費要繳稅嗎？", "kbs": ["勞基法"], "expect": None, "note": "near"},
    ]}, ensure_ascii=False), encoding="utf-8")
    return questions, docs


def test_keyword_only_run_finds_every_answer(corpus, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    report = ev.run(*corpus, use_ai=False)
    assert report.mode.startswith("只有關鍵詞")
    assert [r.rank for r in report.answerable] == [1, 1, 1]
    assert report.hit_at(1) == report.hit_at(4) == report.mrr() == 1.0
    assert report.out_of_scope[0].top_score < 0.4  # nothing in it about Mars
    assert report.cost_usd == 0.0


def test_hybrid_run_with_rerank_counts_the_cost(corpus, ai):
    report = ev.run(*corpus, rerank=True)
    assert report.mode == "混合檢索（關鍵詞 + 語意） + AI 重新排序"
    assert "rerank" in ai.kinds()
    assert report.cost_usd > 0
    assert all(r.rank and r.search_rank for r in report.answerable)
    text = ev.render(report, 0.4)
    assert "| 指標 | 只有檢索 | 加上 AI 重新排序 | 意思 |" in text


def test_reranking_that_moves_the_right_passage_shows_both_ranks():
    report = ev.Report([ev.Result(ev.Question("q", ["kb"], "a.txt"), 1, 0.7, search_rank=3)], mode="混合檢索")
    assert report.hit_at(1, before_rerank=True) == 0.0 and report.hit_at(1) == 1.0
    assert "| q | a.txt | 3 → 1 | 0.70 |" in ev.render(report, 0.4)


def test_contains_picks_the_right_passage_of_a_file():
    q = ev.Question("加班費？", ["勞基法"], "加班.txt", contains="第 24 條")
    assert ev._is_right({"file_name": "加班.txt", "text": "第 24 條 ……"}, q)
    assert not ev._is_right({"file_name": "加班.txt", "text": "第 32 條 ……"}, q)
    assert not ev._is_right({"file_name": "休假.txt", "text": "第 24 條"}, q)


def _report(*rows) -> ev.Report:
    return ev.Report([ev.Result(ev.Question(f"q{i}", ["kb"], expect, near=near), rank, score)
                      for i, (expect, rank, score, *rest) in enumerate(rows) for near in [bool(rest and rest[0])]])


def test_metrics_and_threshold_sweep():
    report = _report(("a.txt", 1, 0.8), ("b.txt", 3, 0.45), ("c.txt", None, 0.3), (None, None, 0.35), (None, None, 0.1),
                     (None, None, 0.6, True))
    assert report.hit_at(1) == pytest.approx(1 / 3)
    assert report.hit_at(4) == pytest.approx(2 / 3)
    assert report.mrr() == pytest.approx((1 + 1 / 3) / 3)
    sweep = {t: rest for t, *rest in report.sweep()}
    assert sweep[0.4] == [pytest.approx(2 / 3), 1.0, 0.0]  # the near-subject question is not stopped
    assert sweep[0.3] == [1.0, 0.5, 0.0]
    assert sweep[0.65] == [pytest.approx(1 / 3), 1.0, 1.0]


def test_a_set_with_only_one_kind_of_question_shows_a_dash():
    report = _report(("a.txt", 1, 0.8))
    assert report.sweep()[0][2] is None
    text = ev.render(report, 0.4)
    assert "| 0.40 ← 目前設定 | 100% | — | — |" in text


def test_render_lists_every_question(corpus, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    text = ev.render(ev.run(*corpus, use_ai=False), 0.4)
    assert "hit@4" in text and "火星有幾顆衛星？" in text and "（沒有答案）" in text and "（沒有答案，相近）" in text


@pytest.mark.parametrize("content, message", [
    ("not json", "讀不到題目檔"),
    (json.dumps({"questions": []}), "沒有題目"),
    (json.dumps({"questions": [{"q": "沒有資料庫"}]}), "缺少 q 或 kbs"),
])
def test_bad_questions_file(tmp_path, content, message):
    path = tmp_path / "q.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ev.EvalError, match=message):
        ev.load_questions(path)


def test_unknown_knowledge_base_or_empty_docs_folder(corpus, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    questions, docs = corpus
    data = json.loads(questions.read_text(encoding="utf-8"))
    data["questions"][0]["kbs"] = ["楓之谷"]
    questions.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ev.EvalError, match="不存在：楓之谷"):
        ev.run(questions, docs, use_ai=False)
    (tmp_path / "empty").mkdir()
    with pytest.raises(ev.EvalError, match="底下沒有資料夾"):
        ev.run(questions, tmp_path / "empty", use_ai=False)


def test_main_prints_and_saves_the_report(corpus, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    questions, docs = corpus
    out = tmp_path / "report" / "eval.md"
    assert ev.main([str(questions), "--docs", str(docs), "--no-ai", "--out", str(out)]) == 0
    assert "# 檢索品質評估" in capsys.readouterr().out
    assert "hit@1" in out.read_text(encoding="utf-8")
    assert ev.main([str(tmp_path / "missing.json"), "--docs", str(docs), "--no-ai"]) == 1
    assert "錯誤：讀不到題目檔" in capsys.readouterr().err
