"""Piece 9: Evaluate the assistant on a fixed question set.

Metrics (all graded automatically):
    retrieval hit   the expected page is among the retrieved chunks
    correct         answer contains the key fact (must_contain column;
                    "a|b" means either a or b is accepted)
    false refusal   said "not found" for a question the documents answer
    refused         said "not found" for an unanswerable question (good)
    citations ok    every inline citation passed the piece 7 checker

Experiments change ONE setting at a time against the baseline.
Results are written to eval/results.md.

    python eval/run_eval.py            (all experiments, ~10 minutes)
    python eval/run_eval.py --quick    (baseline only, ~2 minutes)
    python eval/run_eval.py --agent    (plain RAG vs agent -> eval/results_agent.md)

Limitation: keyword grading checks that the key fact is present. It
cannot tell if the answer ALSO says something wrong (for example
calling a major defect critical). That still needs a human or an
LLM judge.
"""
import contextlib
import csv
import io
import re
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from chunker import CHUNK_OVERLAP, CHUNK_SIZE, chunk_pages  # noqa: E402
from embedder import embed_texts  # noqa: E402
from agent import agent_answer  # noqa: E402
from generate import CITATION_STYLE, OLLAMA_MODEL, answer  # noqa: E402
from loader import load_folder  # noqa: E402
from retrieve import MIN_SCORE, TOP_K  # noqa: E402
from sources import check_citations  # noqa: E402
import store  # noqa: E402
from store import rebuild_collection  # noqa: E402

QUESTIONS_FILE = ROOT / "eval" / "eval_questions.csv"
RESULTS_FILE = ROOT / "eval" / "results.md"


def load_questions() -> list[dict]:
    with QUESTIONS_FILE.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def rebuild_index(chunk_size: int, chunk_overlap: int) -> None:
    """Re-run ingestion with different chunk settings."""
    with contextlib.redirect_stdout(io.StringIO()):
        chunks = chunk_pages(load_folder(), chunk_size, chunk_overlap)
    rebuild_collection(chunks, embed_texts([c["text"] for c in chunks]))


def contains(text: str, option: str) -> bool:
    """Case-insensitive match. Numbers match only as whole numbers,
    so "5" does not match inside "2.5" or "50"."""
    option = option.strip().lower()
    if re.fullmatch(r"[\d.,]+", option):
        return re.search(rf"(?<![\d.,]){re.escape(option)}(?![\d]|[.,]\d)", text) is not None
    return option in text


def is_correct(answer_text: str, must_contain: str, must_not_contain: str = "") -> bool:
    text = answer_text.lower()
    if must_not_contain and any(contains(text, o) for o in must_not_contain.split("|")):
        return False
    return any(contains(text, o) for o in must_contain.split("|"))


def evaluate(questions: list[dict], top_k: int, style: str, min_score: float,
             pipeline: str = "rag") -> dict:
    """Ask every question once and grade the results."""
    answerable = [q for q in questions if q["type"] != "unanswerable"]
    rows, seconds = [], 0.0
    for q in questions:
        start = time.time()
        if pipeline == "agent":
            result = agent_answer(q["question"], top_k=top_k)
        else:
            result = answer(q["question"], style=style, top_k=top_k, min_score=min_score)
        seconds += time.time() - start
        row = {"q": q, "answer": result["answer"], "answered": result["answered"]}
        if q["type"] != "unanswerable":
            pages = {(c["source"], c["page"]) for c in result["chunks"]}
            row["hit"] = (q["expected_source"], int(q["expected_page"])) in pages
            row["correct"] = result["answered"] and is_correct(
                result["answer"], q["must_contain"], q.get("must_not_contain", ""))
            checks = check_citations(result["answer"], result["chunks"])
            row["cites_ok"] = bool(checks) and all(c["status"] == "ok" for c in checks)
        rows.append(row)

    graded = [r for r in rows if r["q"]["type"] != "unanswerable"]
    unanswerable = [r for r in rows if r["q"]["type"] == "unanswerable"]
    answered = [r for r in graded if r["answered"]]
    calc = [r for r in graded if r["q"]["type"] == "calculation"]
    docs = [r for r in graded if r["q"]["type"] != "calculation"]
    return {
        "rows": rows,
        "calc_correct": sum(r["correct"] for r in calc), "n_calc": len(calc),
        "doc_correct": sum(r["correct"] for r in docs), "n_doc": len(docs),
        "hit": sum(r["hit"] for r in graded),
        "correct": sum(r["correct"] for r in graded),
        "false_refusals": sum(not r["answered"] for r in graded),
        "refused": sum(not r["answered"] for r in unanswerable),
        "cites_ok": sum(r["cites_ok"] for r in answered),
        "n_answered": len(answered),
        "n": len(answerable),
        "n_unans": len(unanswerable),
        "avg_s": seconds / len(questions),
    }


def pct(a: int, b: int) -> str:
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "-"


def main() -> None:
    # Its own collection: the evaluation never touches the library the app uses.
    store.COLLECTION_NAME = "qc_evaluation"
    quick = "--quick" in sys.argv
    agent_mode = "--agent" in sys.argv
    questions = load_questions()
    # "Final" = the current settings from .env. The other rows start from
    # the first settings chosen in pieces 2 and 5, changing one thing each.
    final = {"name": "**Final (current .env)**", "chunk": (CHUNK_SIZE, CHUNK_OVERLAP),
             "top_k": TOP_K, "style": CITATION_STYLE, "min_score": MIN_SCORE, "pipeline": "rag"}
    start = {"name": "Start (pieces 2 & 5)", "chunk": (800, 150),
             "top_k": 4, "style": "numbered", "min_score": 0.35, "pipeline": "rag"}
    if agent_mode:
        # Step 1 (upskilling): same settings, plain RAG vs the tool-calling agent
        experiments = [{**final, "name": "Plain RAG"},
                       {**final, "name": "**Agent (RAG + AQL tools)**", "pipeline": "agent"}]
    elif quick:
        experiments = [final]
    else:
        experiments = [
            final,
            start,
            {**start, "name": "Threshold 0.30", "min_score": 0.30},
            {**start, "name": "Smaller chunks (500)", "chunk": (500, 100)},
            {**start, "name": "Top-k 2", "top_k": 2},
            {**start, "name": "Top-k 6", "top_k": 6},
            {**start, "name": "Filename citations", "style": "filename"},
        ]
    results_file = ROOT / "eval" / "results_agent.md" if agent_mode else RESULTS_FILE

    results = []
    try:
        for exp in experiments:
            print(f"Running: {exp['name']}...", flush=True)
            rebuild_index(*exp["chunk"])
            results.append((exp, evaluate(questions, exp["top_k"], exp["style"],
                                          exp["min_score"], exp["pipeline"])))
    finally:
        store.get_client().delete_collection(store.COLLECTION_NAME)

    # ---------- write the results file ----------
    first = results[-1][1] if agent_mode else results[0][1]
    lines = [
        "# Evaluation results" + (": plain RAG vs agent" if agent_mode else ""),
        "",
        f"Run on {date.today()} with `{OLLAMA_MODEL}` (local). "
        f"{first['n']} answerable ({first['n_calc']} of them calculation questions) + "
        f"{first['n_unans']} unanswerable questions from `eval/eval_questions.csv`. "
        f"Each question asked once per setup.",
        "",
        "| Setup | Pipeline | Chunk size | Top-k | Min score | Retrieval hit | Correct answer | "
        "Document Qs correct | Calculation Qs correct | False refusals | Unanswerable refused | "
        "Citations all OK | Avg time |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for exp, r in results:
        lines.append(
            f"| {exp['name']} | {exp['pipeline']} | {exp['chunk'][0]} | {exp['top_k']} | "
            f"{exp['min_score']} | "
            f"{pct(r['hit'], r['n'])} | {pct(r['correct'], r['n'])} | "
            f"{pct(r['doc_correct'], r['n_doc'])} | {pct(r['calc_correct'], r['n_calc'])} | "
            f"{r['false_refusals']} | "
            f"{pct(r['refused'], r['n_unans'])} | {pct(r['cites_ok'], r['n_answered'])} | "
            f"{r['avg_s']:.1f}s |")

    title = "Agent" if agent_mode else "Final setup"
    lines += ["", f"## {title}: questions not answered correctly", ""]
    misses = [row for row in first["rows"]
              if row["q"]["type"] != "unanswerable" and not row["correct"]]
    misses += [row for row in first["rows"]
               if row["q"]["type"] == "unanswerable" and row["answered"]]
    if not misses:
        lines.append("None.")
    for row in misses:
        q = row["q"]
        if q["type"] == "unanswerable":
            cause = "answered a question the documents don't cover"
        elif not row["answered"]:
            cause = "refused, but the documents answer it"
        elif not row["hit"]:
            cause = "retrieval miss: expected page not retrieved"
        else:
            cause = "right page retrieved, but the answer missed the key fact"
        answer_text = " ".join(row["answer"].split())[:200]
        lines += [f"- **Q{q['id']}: {q['question']}** ({cause})",
                  f"  - expected: {q['expected_answer']}",
                  f"  - got: {answer_text}"]

    lines += ["", "Grading is automatic (key fact present in the answer). It does not catch "
              "answers that contain the key fact plus an extra wrong claim."]
    results_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
