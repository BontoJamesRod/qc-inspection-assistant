"""Questions about PDFs with tables, columns and bullets.

    python eval/run_layouts.py dev            (needs Ollama)
    python eval/run_layouts.py test --totals  (hides the answers)

dev is for building. test was made before the fix; only its totals are looked at until the end.
Every question is asked twice, because the model's answers vary.
"""
import csv
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import store  # noqa: E402
from agent import agent_answer  # noqa: E402
from chunker import chunk_pages  # noqa: E402
from embedder import embed_texts  # noqa: E402
from loader import load_pdf  # noqa: E402
from run_eval import is_correct  # noqa: E402

RUNS = 2
FOLDER = ROOT / "eval" / "layouts"

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wanted, hide = sys.argv[1] if len(sys.argv) > 1 else "dev", "--totals" in sys.argv
    with (FOLDER / "questions.csv").open(encoding="utf-8") as f:
        cases = [c for c in csv.DictReader(f) if c["doc"].startswith(wanted)]
    score = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        store.DB_DIR = Path(tmp)                       # never the real database
        for pdf in sorted(FOLDER.glob(f"{wanted}_*.pdf")):
            chunks = chunk_pages(load_pdf(pdf))
            store.replace_document(pdf.name, chunks, embed_texts([c["text"] for c in chunks]))
        for c in cases:
            results = [agent_answer(c["question"]) for _ in range(RUNS)]
            marks = [r["answered"] and is_correct(r["answer"], c["must"], c["must_not"]) for r in results]
            score.setdefault(c["doc"], []).extend(marks)
            if not hide and not all(marks):
                print(f"{sum(marks)}/{RUNS}  {c['question']}  (wanted {c['must']})\n      "
                      + " ".join(results[marks.index(False)]["answer"].split())[:260])
    for doc, marks in score.items():
        if not hide:
            print(f"{doc:24}{sum(marks)}/{len(marks)}")
    every = [m for marks in score.values() for m in marks]
    print(f"{wanted}: {sum(every)}/{len(every)} answers right ({len(cases)} questions, asked {RUNS} times)")
