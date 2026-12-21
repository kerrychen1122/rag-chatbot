"""Measure how well retrieval finds the right passage, and what the relevance threshold trades off.

    python tools/eval_retrieval.py eval/questions.json --docs eval/docs [--rerank] [--out eval/report.md]

The documents in --docs/<knowledge base name>/ are loaded into a throwaway SQLite database (the production
database is never touched), then every question in the questions file is searched exactly as the app does.

Questions file (JSON):
    {"questions": [
        {"q": "加班費怎麼算？", "kbs": ["勞基法"], "expect": "勞動基準法.txt", "contains": "第 24 條"},
        {"q": "義大利麵怎麼煮？", "kbs": ["勞基法"], "expect": null}
    ]}
  - expect: the file the answer is in (null = the knowledge bases do not hold the answer);
  - contains (optional): words the right passage must contain, when the file has many passages.

Reported:
  - hit@1 / hit@4: the right passage is first / among the 4 given to the AI for the answer; MRR@10;
  - for each threshold: answerable questions kept (top score at or above it) and out-of-scope questions
    refused (top score below it). The threshold should keep the first high without letting the second fall.

With OPENAI_API_KEY (from .env) the search is hybrid, as in production, and --rerank adds the AI reranking;
both cost money (embeddings: a fraction of a cent; reranking: about US$0.0005 a question). The estimated
cost is printed at the end. Without a key, only keyword search is measured, for free.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THRESHOLDS = [round(0.20 + 0.05 * i, 2) for i in range(11)]  # 0.20 ~ 0.70
EVAL_ACCOUNT = "eval"


class EvalError(Exception):
    """A problem with the input; the message is shown to the user."""


@dataclass
class Question:
    q: str
    kbs: list[str]
    expect: str | None
    contains: str | None = None
    near: bool = False  # out of scope, but close to the knowledge base's subject


@dataclass
class Result:
    question: Question
    rank: int | None  # 1-based rank of the first right passage among the candidates, None = not found
    top_score: float  # relevance of the best candidate (0 when nothing was found)
    top_file: str | None = None
    search_rank: int | None = None  # the rank from the hybrid search alone, before AI reranking


@dataclass
class Report:
    results: list[Result] = field(default_factory=list)
    mode: str = ""
    cost_usd: float = 0.0

    @property
    def answerable(self) -> list[Result]:
        return [r for r in self.results if r.question.expect]

    @property
    def out_of_scope(self) -> list[Result]:
        return [r for r in self.results if not r.question.expect]

    @property
    def reranked(self) -> bool:
        return any(r.search_rank != r.rank for r in self.answerable) or "重新排序" in self.mode

    def _ranks(self, before_rerank: bool) -> list[int | None]:
        return [r.search_rank if before_rerank else r.rank for r in self.answerable]

    def hit_at(self, k: int, before_rerank: bool = False) -> float:
        ranks = self._ranks(before_rerank)
        return sum(1 for rank in ranks if rank and rank <= k) / len(ranks) if ranks else 0.0

    def mrr(self, before_rerank: bool = False) -> float:
        ranks = self._ranks(before_rerank)
        return sum(1 / rank for rank in ranks if rank) / len(ranks) if ranks else 0.0

    def sweep(self) -> list[tuple[float, float | None, float | None, float | None]]:
        """(threshold, share of answerable questions kept, share of unrelated questions refused,
        share of near-subject out-of-scope questions refused)."""
        def share(flags):
            return sum(flags) / len(flags) if flags else None

        rows = []
        for t in THRESHOLDS:
            rows.append((t, share([r.top_score >= t for r in self.answerable]),
                         share([r.top_score < t for r in self.out_of_scope if not r.question.near]),
                         share([r.top_score < t for r in self.out_of_scope if r.question.near])))
        return rows


def load_questions(path: Path) -> list[Question]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data["questions"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise EvalError(f"讀不到題目檔 {path}：{exc}")
    questions = []
    for i, item in enumerate(items, start=1):
        if not isinstance(item, dict) or not str(item.get("q", "")).strip() or not item.get("kbs"):
            raise EvalError(f"第 {i} 題缺少 q 或 kbs。")
        questions.append(Question(item["q"].strip(), list(item["kbs"]), item.get("expect") or None, item.get("contains"),
                                  near=item.get("note") == "near"))
    if not questions:
        raise EvalError("題目檔沒有題目。")
    return questions


def _setup_database(folder: Path) -> None:
    """Point the app at a throwaway SQLite database before it is imported (it reads the settings then)."""
    os.environ["DATA_DIR"] = str(folder)
    os.environ["DATABASE_URL"] = f"sqlite:///{(folder / 'eval.db').as_posix()}"
    os.environ["APP_ACCOUNTS"] = f"{EVAL_ACCOUNT}|eval|not-a-login-only-for-evaluation"


def load_documents(docs: Path, meter) -> dict[str, int]:
    """Every file in docs/<knowledge base>/ into that knowledge base. Returns {name: kb id}."""
    from app import knowledge

    folders = sorted(p for p in docs.iterdir() if p.is_dir()) if docs.is_dir() else []
    if not folders:
        raise EvalError(f"{docs} 底下沒有資料夾：每個資料夾是一個資料庫，裡面放它的文件。")
    kb_ids = {}
    for folder in folders:
        kb = knowledge.create_kb(EVAL_ACCOUNT, folder.name)
        kb_ids[folder.name] = kb["id"]
        for file in sorted(f for f in folder.iterdir() if f.is_file()):
            try:
                knowledge.add_document(EVAL_ACCOUNT, kb["id"], file.name, file.read_bytes(), meter=meter)
            except knowledge.UploadError as exc:
                raise EvalError(f"{folder.name}/{file.name} 匯入失敗：{exc}")
            print(f"  已匯入 {folder.name}/{file.name}", file=sys.stderr)
    return kb_ids


def _is_right(passage: dict, question: Question) -> bool:
    return passage.get("file_name") == question.expect and (
        not question.contains or question.contains in passage.get("text", ""))


def evaluate(questions: list[Question], kb_ids: dict[str, int], rerank: bool, meter) -> list[Result]:
    from app import knowledge, llm, qa

    results = []
    for question in questions:
        missing = [name for name in question.kbs if name not in kb_ids]
        if missing:
            raise EvalError(f"「{question.q}」用到的資料庫不存在：{'、'.join(missing)}")
        passages, _empty = knowledge.search(EVAL_ACCOUNT, [kb_ids[n] for n in question.kbs], question.q,
                                            top_k=qa.CANDIDATES, meter=meter)
        search_rank = next((i for i, p in enumerate(passages, start=1) if _is_right(p, question)), None)
        if rerank and len(passages) > 1:
            scores = llm.rerank(question.q, passages, meter)
            if scores:
                for p, s in zip(passages, scores):
                    p["rerank"] = s
                passages.sort(key=lambda p: (p["rerank"], p["score"]), reverse=True)
        rank = next((i for i, p in enumerate(passages, start=1) if _is_right(p, question)), None)
        top = max((p["score"] for p in passages), default=0.0)
        results.append(Result(question, rank, top, passages[0]["file_name"] if passages else None, search_rank))
    return results


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


def render(report: Report, threshold: float) -> str:
    lines = [
        "# 檢索品質評估",
        "",
        f"- 模式：{report.mode}",
        f"- 題目：{len(report.answerable)} 題有答案、{len(report.out_of_scope)} 題資料庫裡沒有答案",
        f"- 估計花費：US${report.cost_usd:.4f}",
        "",
        "## 找得到嗎",
        "",
    ]
    meaning = {1: "正確段落排第一", 4: "正確段落在交給 AI 回答的前 4 段裡"}
    if report.reranked:
        lines += ["| 指標 | 只有檢索 | 加上 AI 重新排序 | 意思 |", "|---|---|---|---|"]
        lines += [f"| hit@{k} | {_pct(report.hit_at(k, True))} | {_pct(report.hit_at(k))} | {meaning[k]} |" for k in (1, 4)]
        lines.append(f"| MRR@10 | {report.mrr(True):.2f} | {report.mrr():.2f} | 正確段落名次的倒數平均（1 = 每題都排第一） |")
    else:
        lines += ["| 指標 | 結果 | 意思 |", "|---|---|---|"]
        lines += [f"| hit@{k} | {_pct(report.hit_at(k))} | {meaning[k]} |" for k in (1, 4)]
        lines.append(f"| MRR@10 | {report.mrr():.2f} | 正確段落名次的倒數平均（1 = 每題都排第一） |")
    lines += [
        "",
        "## 相關度門檻的取捨",
        "",
        "最佳段落的相關度低於門檻，就當作資料庫找不到答案。「相近」是主題接近、但資料庫裡沒有答案的題目，"
        "門檻通常擋不下，要靠 AI 讀了段落後回覆找不到。",
        "",
        "| 門檻 | 有答案的題目被保留 | 無關題目被擋下 | 相近題目被擋下 |",
        "|---|---|---|---|",
    ]
    for t, kept, refused, near in report.sweep():
        mark = " ← 目前設定" if abs(t - threshold) < 1e-9 else ""
        lines.append(f"| {t:.2f}{mark} | {_pct(kept)} | {_pct(refused)} | {_pct(near)} |")
    lines += ["", "## 每一題", "", "名次：正確段落在候選段落中的名次（— 表示前 10 段裡沒有）。", "",
              "| 題目 | 應在 | 名次 | 最高相關度 |", "|---|---|---|---|"]
    for r in report.results:
        where = r.question.expect or ("（沒有答案，相近）" if r.question.near else "（沒有答案）")
        rank = f"{r.search_rank or '—'} → {r.rank or '—'}" if report.reranked and r.question.expect else (r.rank or "—")
        lines.append(f"| {r.question.q} | {where} | {rank} | {r.top_score:.2f} |")
    return "\n".join(lines) + "\n"


def run(questions_path: Path, docs: Path, rerank: bool = False, use_ai: bool = True) -> Report:
    questions = load_questions(questions_path)
    with tempfile.TemporaryDirectory(prefix="rag-eval-") as folder:
        _setup_database(Path(folder))
        if not use_ai:
            os.environ["OPENAI_API_KEY"] = ""
        from app import accounts, config, knowledge, usage

        if not use_ai:
            config.OPENAI_API_KEY = ""
        knowledge.init_db()
        accounts.init()
        meter = usage.Meter(EVAL_ACCOUNT)
        try:
            kb_ids = load_documents(docs, meter)
            report = Report(evaluate(questions, kb_ids, rerank and use_ai, meter))
        finally:
            knowledge.engine().dispose()  # Windows cannot delete an open database file
        ai = bool(config.OPENAI_API_KEY)
        report.mode = ("混合檢索（關鍵詞 + 語意）" if ai else "只有關鍵詞（沒有 OpenAI 金鑰）") + (
            " + AI 重新排序" if rerank and ai else "")
        report.cost_usd = sum(e.get("cost_usd", 0.0) for e in meter.events)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="評估檢索品質與相關度門檻。")
    parser.add_argument("questions", type=Path, help="題目檔（JSON）")
    parser.add_argument("--docs", type=Path, required=True, help="文件資料夾：每個子資料夾是一個資料庫")
    parser.add_argument("--rerank", action="store_true", help="加上 AI 重新排序（需要金鑰，會花一點錢）")
    parser.add_argument("--no-ai", action="store_true", help="不用 OpenAI，只測關鍵詞檢索（免費）")
    parser.add_argument("--out", type=Path, help="把報告存成 Markdown 檔")
    args = parser.parse_args(argv)
    try:
        report = run(args.questions, args.docs, rerank=args.rerank, use_ai=not args.no_ai)
    except EvalError as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        return 1
    from app import config

    text = render(report, config.RELEVANCE_THRESHOLD)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
