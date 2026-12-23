"""Quoting the whole rule, and questions just below the score limit. No database, no Ollama:
    python tests/test_rules.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import rules  # noqa: E402
from chunker import chunk_pages  # noqa: E402
from loader import load_folder  # noqa: E402
from retrieve import is_answerable, key_words  # noqa: E402

passed = failed = 0


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


pages = load_folder()
by_page = {}
for c in chunk_pages(pages):
    by_page.setdefault((c["source"], c["page"]), []).append(c["text"])
squash = lambda t: "".join(t.split())  # noqa: E731
check("every page is put back together from its chunks",
      all(squash(rules.join_chunks(by_page[p["source"], p["page"]])) == squash(p["text"]) for p in pages))
check("chunks without repeated text are joined too", rules.join_chunks(["one", "two"]) == "one\ntwo")

GAR, PKG = "garment_inspection_checklist.pdf", "packaging_labeling_requirements.pdf"
rules.page_text = lambda source, page: rules.join_chunks(by_page[source, page])
seams = rules.split_rules(rules.page_text(GAR, 2))
check("a page is split into its numbered rules", [r[:3] for r in seams] == ["3.1", "3.2", "3.3", "3.4", "3.5", "3.6"])
check("a rule cut by a chunk border is whole again", seams[-1].endswith("inspection is minor."))
check("text without numbered rules is not cut", rules.split_rules("Seams must be closed.\nHoles are major.") == [])
check("a year at the start of a line is not a rule", rules.split_rules("2026 Report of the year") == [])

check("one level missing", rules.left_out(seams[0], "It is a major defect."))
check("both levels given", not rules.left_out(seams[0], "Major above 1 cm, minor in hidden areas."))
check("a rule with one level has no exception", not rules.left_out("4.1 Holes: Any hole is a major defect.", "Yes."))
check("one of two limits missing", rules.left_out("Drop from 76 cm up to 10 kg, 61 cm for 10 to 20 kg.", "Use 76 cm."))
check("1,250 V and 1250 V are the same", rules.facts("1,250 V") == rules.facts("1250 V"))

chunks = [{"source": GAR, "page": 2}, {"source": GAR, "page": 3}, {"source": PKG, "page": 3}]
found = rules.full_rule("Is a seam considered broken if it is shorter than 1 cm?", "No, it is not broken.", chunks)
check("the seam rule is quoted with its page", found and found["text"].startswith("3.1") and found["page"] == 2)
found = rules.full_rule("What drop height do I use for a 15 kg carton?", "76 cm.", chunks)
check("the drop test rule is quoted", found and "61 cm" in found["text"])
check("a complete answer gets no quote", rules.full_rule(
    "Is a skipped stitch a defect?", "One is minor, two or more are major.", chunks) is None)
check("an unrelated question gets no quote", rules.full_rule("Who approves my overtime?", "Nobody.", chunks) is None)
check("no chunks, no quote", rules.full_rule("Is a hole major?", "Yes", []) is None)

label = "Rating label must show voltage, frequency and power. Missing labels are a major defect."
near = lambda q, score: is_answerable([{"score": score, "text": label}], 0.30, q)  # noqa: E731
check("word endings don't matter", key_words("labels showing") == key_words("label shows"))
check("just below the limit with all key words: answered", near("What should a rating label show?", 0.284))
check("one key word missing: refused", not near("How much does a rating label cost?", 0.284))
check("a single key word is not enough", not near("What is a label?", 0.284))
check("far below the limit: refused", not near("What should a rating label show?", 0.15))
check("only small words: refused", not near("What is it?", 0.29))
check("nothing found: refused", not is_answerable([], 0.30, "rating label"))

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
