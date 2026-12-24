"""The inspection report (PDF) and the saved chat (Markdown). No Ollama needed:
    python tests/test_report.py
"""
import io
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pypdf import PdfReader  # noqa: E402

import report  # noqa: E402
from report import chat_markdown, file_name, inspection_pdf, make_report  # noqa: E402
from tools import ToolError, judge_inspection  # noqa: E402

passed = failed = 0
DAY = date(2026, 12, 24)


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def pages(reference="PO-1", inspector="", lot=2000, critical=0, major=0, minor=0, notes="") -> tuple[list[str], list[str]]:
    """The text of each page, read back from the PDF, and the characters it couldn't show."""
    pdf, missing = inspection_pdf(make_report(reference, inspector, DAY, lot, critical, major, minor, notes))
    return [p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages], missing


def one_line(text: str) -> str:
    return " ".join(text.split())


# ---------- the result ----------

text = one_line(pages("PO-1042 Shirts", "Ana Peña", 2000, 0, 6, 11, "2 x broken seam")[0][0])
check("FAIL, with the level that failed", "FAIL" in text and "PASS" not in text and "Too many minor defects." in text)
check("the details are there", all(t in text for t in ("PO-1042 Shirts", "Ana Peña", "24 December 2026", "2,000 units",
                                                       "125 units", "2 x broken seam")))
check("found, accept and reject per level", "Major 2.5 6 7 8 Within limit" in text and "Minor 4.0 11 10 11 Over limit" in text)
check("the source and who calculated it", "aql_sampling_guide.pdf, page 2" in text and "calculated by code" in text
      and "inspector should check" in text)
text = one_line(pages()[0][0])
check("PASS", "PASS" in text and "FAIL" not in text)
check("empty optional fields are left out", "Inspector " not in text and "Defects and notes" not in text)

same = True
for lot in (281, 500, 501, 1200, 1201, 3200, 3201, 10000, 10001, 35000):
    for counts in ((0, 0, 0), (1, 0, 0), (0, 4, 5), (0, 8, 11), (0, 14, 21), (0, 15, 22)):
        same &= make_report("x", "", DAY, lot, *counts, "")["result"] == judge_inspection(lot, *counts)["result"]
check("always the calculator's result", same)

r = make_report("x", "", DAY, 200_000, 0, 21, 22, "")
text = one_line(PdfReader(io.BytesIO(inspection_pdf(r)[0])).pages[0].extract_text())
check("a very large lot: every level has its own sample size", "critical 500 units, major 500 units, minor 315 units" in text
      and r["failed_levels"] == ["minor"])
check("the general table is not called the company's guide", "ISO 2859-1" in text and "not from your company's guide" in text
      and "aql_sampling_guide" not in text)
r = make_report("x", "", DAY, 2000, 0, 6, 0, "", "III", 1.5, 4.0)
check("another level and AQL", (r["levels"][1]["aql"], r["sample_size"], r["result"]) == ("1.5", 200, "PASS")
      and "Level III" in r["source"])

for lot, counts in ((1, (0, 0, 0)), (0, (0, 0, 0)), (600, (-1, 0, 0)), (600, (0, None, 0))):
    try:
        make_report("x", "", DAY, lot, *counts, "")
        refused = False
    except ToolError:
        refused = True
    check(f"no report when the calculator refuses: lot {lot}, {counts}", refused)

r = make_report("PO 12/7: ../../x", "", DAY, 600, 0, 0, 0, "")
check("a safe file name", file_name(r) == "inspection_PO-12-7-x_2026-12-24.pdf")
check("a file name without Latin letters", file_name({**r, "reference": "订单"}) == "inspection_2026-12-24.pdf")

# ---------- long text ----------

notes = "\n".join(f"Defect{i} the stitching is open and must be repaired before the goods are shipped" for i in range(150))
long, _ = pages(notes=notes)
joined = " ".join(long)
check("long notes continue on new pages", len(long) > 2 and all(f"Defect{i} " in joined for i in range(150)))
check("every page is numbered", all(f"Page {i} of {len(long)}" in p for i, p in enumerate(long, 1)))
long, _ = pages(reference="R" * 200, notes="Z" * 3000)
check("a very long word is wrapped, not cut", "".join(long).count("Z") == 3000 and "".join(long).count("R") >= 200)
check("20,000 characters with emoji work", len(pages(notes="缝 😀 seam " * 2000)[0]) > 3)

# ---------- characters ----------

text, missing = pages(notes="“quotes” ’ – — € ñ")
check("curly quotes and dashes need no extra font", "“quotes” ’ – — € ñ" in text[0] and not missing)
text, missing = pages(notes="Arabic م, Hindi न, rare \U00013000, broken \ud800, bell \x07.")
check("what can't be shown becomes a code", all(c in text[0] for c in ("[U+0645]", "[U+0928]", "[U+13000]", "[U+D800]"))
      and len(missing) == 4)
check("and the report says so", "could not be shown" in one_line(text[0]))
check("page number codes in the notes stay text", "{nb}" in pages(notes="{nb}")[0][0])

if report.find_font("arial.ttf") and report.find_font("msyh.ttc"):       # Windows
    text, missing = pages("订单 88", "张伟", notes="≤ 5 mm\n左袖破缝\nNguyễn Thị Ánh\n봉제\n✅")
    check("other alphabets use this computer's fonts", not missing and all(
        t in text[0] for t in ("订单 88", "张伟", "≤ 5 mm", "左袖破缝", "Nguyễn Thị Ánh", "봉제")))

folders, report.FONT_FOLDERS = report.FONT_FOLDERS, []
text, missing = pages(inspector="张 Peña", notes="≤ 5 mm “ok”")
check("without those fonts it still works, with codes", "[U+5F20] Peña" in text[0] and "[U+2264] 5 mm “ok”" in text[0]
      and missing == ["≤", "张"])
report.FONT_FOLDERS = folders

# ---------- the saved chat ----------

SOURCE = {"source": "aql_guide.pdf", "page": 2, "score": 0.9, "text": "t", "scanned": True}
answer = {"role": "assistant", "content": "**FAIL.** Too many.\n# Not a heading\n<script>", "question": "And 2 * 3 * 4?",
          "understood": "Lot of 600, 2 * 3 * 4?", "rule": {"source": "aql_guide.pdf", "page": 2, "text": "1. The whole rule"},
          "sources": [SOURCE], "checks": [{"source": "b.pdf", "page": 9, "status": "not retrieved", "note": "wrong page"}]}
bare = {**answer, "content": "Yes.", "understood": answer["question"], "rule": None, "checks": []}
saved = chat_markdown([{"role": "user", "content": "And 2 * 3 * 4?"}, answer,
                       {"role": "user", "content": "# <b>hi</b>\n- _x_"}, bare,
                       {"role": "user", "content": "Last one?"}], DAY)
check("question, follow-up, answer, rule and source", all(t in saved for t in (
    "> And 2 \\* 3 \\* 4?", "**Understood as:** Lot of 600", "**FAIL.** Too many.", "> 1\\. The whole rule",
    "- aql_guide.pdf, page 2 (read from a scan)")))
check("not \"understood as\" when nothing changed", saved.count("Understood as") == 1)
check("warnings are saved too", "**Warning:** Check citation b.pdf p.9: wrong page" in saved
      and "**Warning:** Read from a scan" in saved and "no inline citation" in saved)
check("typed symbols stay as typed", "> \\# \\<b\\>hi\\</b\\>" in saved and "> \\- \\_x\\_" in saved)
check("an answer can't add headings or HTML", "\n\\# Not a heading" in saved and "\n\\<script>" in saved)
check("a question without an answer is marked", saved.count("had no answer yet") == 1
      and saved.rstrip().endswith("when the chat was saved.*"))

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
