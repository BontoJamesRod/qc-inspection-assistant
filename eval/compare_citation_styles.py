"""Experiment: which citation style gives correct page citations?

    filename  the model writes [file.pdf, p.N] itself
    numbered  the model writes [1]; our code fills in file and page

Each answer is graded by the piece 7 citation checker. An answer counts
as correct only if it has at least one citation and ALL are "ok".
Every question runs twice per style, because answers vary between runs.

    python eval/compare_citation_styles.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from generate import answer  # noqa: E402
from sources import check_citations  # noqa: E402

QUESTIONS = [
    "What AQL is used for major defects?",
    "What AQL is used for minor defects?",
    "What inspection level is the default?",
    "How should zippers be tested?",
    "What is the maximum carton weight?",
    "When is a kettle a critical defect?",
    "How many shirts do I check from an order of 2000?",
    "What pull force must buttons on children's garments withstand?",
]
RUNS = 2


def main() -> None:
    for style in ("filename", "numbered"):
        correct = total = 0
        for run in range(RUNS):
            for q in QUESTIONS:
                result = answer(q, style=style)
                statuses = [c["status"] for c in check_citations(result["answer"], result["chunks"])]
                good = bool(statuses) and all(s == "ok" for s in statuses)
                correct += good
                total += 1
                if run == 0 and not good:
                    print(f"  [{style}] {statuses or 'no citation'}: {q}")
        print(f"{style:>9}: {correct}/{total} answers with all citations correct\n")


if __name__ == "__main__":
    main()
