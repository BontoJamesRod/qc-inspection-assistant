"""Follow-up questions, each after one earlier question.

    python eval/run_followups.py [dev|test]     (needs Ollama)

dev was used while building; test was written before the code and run once at the end.
"""
import csv
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from agent import agent_answer  # noqa: E402
from followup import complete  # noqa: E402


def correct(case: dict, result: dict) -> bool:
    text = result["answer"].lower()
    needed = [p for p in case["must"].lower().split(";") if p]
    return (result["mode"] == case["mode"] and all(any(o in text for o in p.split("|")) for p in needed)
            and not (case["must_not"] and case["must_not"].lower() in text)
            ) or (case["mode"] == "refused" and not result["answered"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wanted = sys.argv[1] if len(sys.argv) > 1 else "dev"
    cases = [c for c in csv.DictReader((ROOT / "eval" / "followups.csv").open(encoding="utf-8")) if c["set"] == wanted]
    before = after = 0
    for c in cases:
        first = agent_answer(c["previous"])
        alone = correct(c, agent_answer(c["question"]))
        start = time.time()
        q = complete(c["question"], {"question": c["previous"], "answer": first["answer"]})
        seconds = time.time() - start
        r = agent_answer(q)
        ok = correct(c, r)
        before, after = before + alone, after + ok
        print(f"{'OK   ' if ok else 'WRONG'} {c['question']}  ->  {q}  ({seconds:.1f} s)")
        if not ok:
            print(f"      wanted {c['mode']}: {c['must']} | got {r['mode']}: {r['answer'][:260]!r}")
    print(f"\n{wanted}: {before}/{len(cases)} without memory, {after}/{len(cases)} with it")
