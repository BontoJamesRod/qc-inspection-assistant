"""Tests for the citation checker (piece 7).

Uses fixed fake chunks, so it needs no database or LLM and runs instantly:
    python tests/test_citation_checker.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sources import check_citations, source_list  # noqa: E402

AQL = "aql_sampling_guide.pdf"
GAR = "garment_inspection_checklist.pdf"
CHUNKS = [
    {"source": AQL, "page": 1, "score": 0.60,
     "text": "General Inspection Level II is the default level."},
    {"source": AQL, "page": 2, "score": 0.65,
     "text": "- Critical defects: AQL 0\n- Major defects: AQL 2.5\n- Minor defects: AQL 4.0"},
    {"source": GAR, "page": 4, "score": 0.40,
     "text": "Every zipper must open and close smoothly 5 times. Buttons: 90 Newtons."},
    {"source": GAR, "page": 4, "score": 0.30, "text": "Labels must be present."},
]

CASES = [
    # (description, answer text, expected status of each citation)
    ("made-up page", f"Major AQL is 2.5. [{AQL}, p.3]", ["not retrieved"]),
    ("right page", f"Major AQL is 2.5. [{AQL}, p.2]", ["ok"]),
    ("wrong retrieved page", f"Major AQL is 2.5. [{GAR}, p.4]", ["numbers not on page"]),
    ("single digit ok", f"Zippers must work 5 times. [{GAR}, p.4]", ["ok"]),
    ("9 is not inside 90", f"Zippers must work 9 times. [{GAR}, p.4]", ["numbers not on page"]),
    ("list marker ignored", f"1. Critical defects use AQL 0. [{AQL}, p.2]", ["ok"]),
    ("two citations", f"Major is 2.5 [{AQL}, p.2] and minor is 4.0 [{AQL}, p.1]",
     ["ok", "numbers not on page"]),
    ("page word variant", f"Level II is the default [{AQL} page 1]", ["ok"]),
    # Citation BEFORE the claim ("According to [cite], ...")
    ("cite-first, right page", f"According to [{AQL}, p.2], major AQL is 2.5.", ["ok"]),
    ("cite-first, wrong page", f"According to [{GAR}, p.4], major AQL is 2.5.", ["numbers not on page"]),
    ("cite-first, then next sentence",
     f"According to [{AQL}, p.2], major AQL is 2.5. Zippers work 9 times.", ["ok"]),
    ("no citation", "Major AQL is 2.5.", []),
    # Uploaded files can have any name; these used to be skipped without a warning
    ("name with symbols", "Major AQL is 9.9. [Client's AQL (v2) & notes.pdf, p.1]", ["not retrieved"]),
]


def test_citations() -> int:
    failures = 0
    for name, text, expected in CASES:
        got = [c["status"] for c in check_citations(text, CHUNKS)]
        ok = got == expected
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}: expected {expected}, got {got}")
    return failures


def test_source_list() -> int:
    sources = source_list(CHUNKS)
    # GAR p.4 appears twice: it should be listed once, with its best score
    ok = (len(sources) == 3
          and [(s["source"], s["page"]) for s in sources] == [(AQL, 2), (AQL, 1), (GAR, 4)]
          and sources[2]["score"] == 0.40)
    print(f"{'PASS' if ok else 'FAIL'}  source_list: unique pages, best score first")
    return not ok


if __name__ == "__main__":
    failures = test_citations() + test_source_list()
    print(f"\n{len(CASES) + 1 - failures}/{len(CASES) + 1} tests passed")
    sys.exit(1 if failures else 0)
