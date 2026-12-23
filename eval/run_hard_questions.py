"""Questions that need an exception, use unusual words, or must be refused.

    python eval/run_hard_questions.py dev            (needs Ollama)
    python eval/run_hard_questions.py test --totals  (hides the answers)

dev is for building. test was written before the fix; only its totals are looked at until the end.
Every question is asked 3 times, because the model's answers vary.
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from agent import agent_answer  # noqa: E402
from run_eval import is_correct  # noqa: E402

RUNS = 3


def correct(case: dict, result: dict) -> bool:
    if case["type"] == "off":
        return not result["answered"]
    return result["answered"] and is_correct(result["answer"], case["must"], case["must_not"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wanted, hide = sys.argv[1] if len(sys.argv) > 1 else "dev", "--totals" in sys.argv
    with (ROOT / "eval" / "hard_questions.csv").open(encoding="utf-8") as f:
        cases = [c for c in csv.DictReader(f) if c["set"] == wanted]
    right, total = defaultdict(lambda: [0] * RUNS), defaultdict(int)
    for c in cases:
        total[c["type"]] += 1
        results = [agent_answer(c["question"]) for _ in range(RUNS)]
        marks = [correct(c, r) for r in results]
        for i, ok in enumerate(marks):
            right[c["type"]][i] += ok
        if not hide:
            print(f"{sum(marks)}/{RUNS}  {c['type']:9}  {c['question']}")
            if not all(marks):
                print("      " + " ".join(results[marks.index(False)]["answer"].split())[:300])
    for kind, n in total.items():
        print(f"{wanted} {kind}: {right[kind]} correct of {n}, per run")
