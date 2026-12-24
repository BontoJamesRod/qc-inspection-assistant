"""Saving inspections and calculating their result, in a temporary database:
    python tests/test_inspections.py
Needs no model.
"""
import io
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import inspections as ins  # noqa: E402
from report import inspection_pdf  # noqa: E402
from tools import judge_inspection  # noqa: E402

passed = failed = 0


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def refused(work, *words: str) -> bool:
    try:
        work()
    except ins.InspectionError as e:
        return all(w in str(e) for w in words)
    return False


def new(lot: int = 2000, **more) -> int:
    return ins.create({"reference": "PO-1", "lot_size": lot, **more})["id"]


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    ins.DB_FILE = Path(folder) / "test.db"

    # ---------- the result ----------
    a = new(product="Shirts")
    i = ins.get(a)
    check("a new inspection isn't final", i["result"] == "NOT FINAL" and i["left"] == 125 and i["units_checked"] == 0)
    i = ins.update(a, {"units_checked": 124})
    check("one unit left is still not final", i["result"] == "NOT FINAL" and i["left"] == 1)
    check("no report before the result is final", refused(lambda: ins.report_of(a), "1 more"))
    check("a full sample without defects passes", ins.update(a, {"units_checked": 125})["result"] == "PASS")
    i = ins.add_defect(a, {"name": "Loose thread", "level": "minor", "count": 10})
    check("at the limit it still passes", i["result"] == "PASS")
    i = ins.add_defect(a, {"name": "Stain", "level": "minor", "count": 1})
    check("two kinds of one level are added up", i["result"] == "FAIL" and i["failed_levels"] == ["minor"])
    b = new()
    i = ins.add_defect(b, {"name": "Needle", "level": "critical"})
    check("one critical defect fails at once, before the sample is finished", i["result"] == "FAIL" and i["left"] == 125)
    i = ins.count_defect(i["defects"][0]["id"], by=-1)
    check("taking a mistake back takes the result back", i["result"] == "NOT FINAL")

    # The page and the calculator must never disagree
    same = True
    for lot in (2, 90, 300, 600, 2000, 5000, 20000, 90000):
        for level, count in (("major", 0), ("major", 5), ("major", 8), ("minor", 11), ("critical", 1)):
            n = new(lot)
            size = ins.get(n)["sample_size"]
            ins.update(n, {"units_checked": size})
            got = ins.add_defect(n, {"name": "x", "level": level, "count": count}) if count else ins.get(n)
            counts = {"critical": 0, "major": 0, "minor": 0, level: count}
            same &= got["result"] == judge_inspection(lot, *counts.values())["result"]
            ins.remove(n)
    check("40 inspections agree with the calculator", same)

    # ---------- what is refused ----------
    check("no reference", refused(lambda: ins.create({"reference": " ", "lot_size": 5}), "reference"))
    check("no lot size", refused(lambda: ins.create({"reference": "x"}), "Lot size"))
    check("a lot of 1", refused(lambda: new(1), "Lot size"))
    check("text as a lot size", refused(lambda: new("2000"), "whole number"))
    check("true isn't a number", refused(lambda: new(True), "whole number"))
    check("an unknown level", refused(lambda: new(level="IV"), "level"))
    check("an AQL that isn't in the table", refused(lambda: new(major_aql=3.0), "AQL"))
    check("a date that doesn't exist", refused(lambda: new(day="2026-02-30"), "date"))
    check("more units than the sample", refused(lambda: ins.update(b, {"units_checked": 126}), "125"))
    check("a plan with a smaller sample than already checked",
          refused(lambda: ins.update(a, {"lot_size": 600}), "80") and ins.get(a)["lot_size"] == 2000)
    check("a defect without a level", refused(lambda: ins.add_defect(a, {"name": "Hole"}), "level"))
    check("a defect without a name", refused(lambda: ins.add_defect(a, {"name": "", "level": "major"}), "Defect"))
    check("a count of zero or less", refused(lambda: ins.add_defect(a, {"name": "Hole", "level": "major", "count": 0}), "Count"))
    check("an inspection that doesn't exist", refused(lambda: ins.get(999), "doesn't exist"))
    check("fields that aren't ours are ignored", "result" not in ins.checked(ins.get(b)) and ins.update(b, {"id": 77})["id"] == b)

    # ---------- counting ----------
    c = new()
    d = ins.add_defect(c, {"name": "Hole", "level": "major", "count": 1})["defects"][0]["id"]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: ins.count_defect(d, by=1), range(40)))
    check("40 taps at the same time are all counted", ins.get(c)["defects"][0]["count"] == 41)
    check("a count never goes below zero", ins.count_defect(d, by=-500)["defects"][0]["count"] == 0)
    check("a count can be typed", ins.count_defect(d, to=3)["defects"][0]["count"] == 3)
    check("a typed count can't be negative", refused(lambda: ins.count_defect(d, to=-1), "Count"))
    check("a defect can be deleted", ins.remove_defect(d)["defects"] == [] and refused(lambda: ins.count_defect(d, by=1), "exist"))
    ins.update(c, {"notes": "first"})
    ins.update(c, {"units_checked": 3})
    check("changing one field keeps the others", ins.get(c)["notes"] == "first" and ins.get(c)["units_checked"] == 3)

    # ---------- the report ----------
    rule = {"number": "3.1", "source": "garment.pdf", "page": 2, "text": "3.1 Open seams"}
    ins.add_defect(b, {"name": "Open seam 缝", "level": "major", "count": 8, "rule": rule})
    ins.update(b, {"units_checked": 97, "notes": "Carton 4", "product": "Men's shirts"})
    pdf, _ = inspection_pdf(ins.report_of(b))
    page = " ".join("".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages).split())
    check("the report names the defect, rule and count", all(w in page for w in ("Open seam", "3.1, garment.pdf, page 2", "FAIL", "Carton 4", "Men's shirts")))
    check("the report says that the sample wasn't finished", "97 of 125" in page and "already failed" in page)
    check("a defect counted back to zero isn't in the report", "Needle" not in page)

    ins.remove(b)
    with ins.closing(ins.connect()) as db:
        left = db.execute("SELECT COUNT(*) FROM defects WHERE inspection_id = ?", (b,)).fetchone()[0]
    check("deleting an inspection deletes its defects", left == 0 and refused(lambda: ins.get(b), "exist"))
    old = new(day="2026-01-05")
    check("the newest day is first", ins.every()[-1]["id"] == old)

print(f"\n{passed} of {passed + failed} tests passed")
sys.exit(bool(failed))
