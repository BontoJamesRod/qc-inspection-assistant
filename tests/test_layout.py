"""Pages with tables and columns. No database, no language model:
    python tests/test_layout.py
"""
import sys
import tempfile
from pathlib import Path

from fpdf import FPDF

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import layout  # noqa: E402
from layout import read_layouts  # noqa: E402
from loader import DOCS_DIR, load_pdf  # noqa: E402

passed = failed = 0
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
PDF = Path(tmp.name) / "page.pdf"


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def read(draw, pages: int = 1) -> str:
    """The text of a PDF made by draw(pdf), or "" when the page has no table or columns."""
    pdf = FPDF()
    pdf.set_font("Helvetica", size=11)
    pdf.add_page()
    draw(pdf)
    pdf.output(str(PDF))
    return "\n".join(read_layouts(PDF).values())


def put(pdf: FPDF, x: float, y: float, text: str, bold: bool = False) -> None:
    pdf.set_font("Helvetica", "B" if bold else "", 11)
    pdf.text(x, y, text)


def grid(rows, bold_first=True, **options):
    def draw(pdf):
        pdf.multi_cell(0, 8, "Limits for bags", new_x="LMARGIN", new_y="NEXT")
        with pdf.table(first_row_as_headings=bold_first, **options) as t:
            for row in rows:
                t.row(row)
    return draw


ROWS = [["Flaw", "Front", "Back"], ["Stain", "None", "4 mm"], ["Scratch", "", "9 mm"]]
text = read(grid(ROWS))
check("every value gets its row and header", "Flaw: Stain; Front: None; Back: 4 mm" in text)
check("an empty cell doesn't shift the next value", "Flaw: Scratch; Back: 9 mm" in text)
check("text above the table is kept", text.startswith("Limits for bags"))
text = read(grid([["Flaw", "Front", "Back"], ["A long scratch that needs more than one line in this cell " * 2, "3 mm", "9 mm"]]))
check("a cell with several lines stays one row", text.count("Flaw:") == 1 and text.endswith("Front: 3 mm; Back: 9 mm"))
text = read(grid([["Weight", "20 kg"], ["Colour", "Navy"], ["Boxes", "12"]], bold_first=False))
check("a list of names and values has no header", "Weight: 20 kg\nColour: Navy\nBoxes: 12" in text)
text = read(grid([["Tool", "Pull", "Wash"]] + [[f"Tool {i}", f"{i} N", f"{i * 10}"] for i in range(1, 60)], repeat_headings=0))
check("a table on the next page keeps its header", "Tool: Tool 59; Pull: 59 N; Wash: 590" in text)


def by_column(pdf):
    for c, col in enumerate((["Size", "Small", "Medium", "Large"], ["Length", "40 cm", "44 cm", "48 cm"], ["Checked", "5", "8", "13"])):
        for r, cell in enumerate(col):
            put(pdf, 20 + 50 * c, 30 + 8 * r, cell, bold=r == 0)


check("a table without lines, saved column by column", "Size: Medium; Length: 44 cm; Checked: 8" in read(by_column))

LEFT = ["Desk lamps are switched on for 45", "minutes and the base must stay cool.", "A lamp that flickers is a major", "defect in every market we sell to."]
RIGHT = ["Floor lamps are switched on for 90", "minutes and must not fall over when", "they are tilted. A lamp that falls is", "a critical defect in every market."]


def mixed(shift: float = 0):
    def draw(pdf):
        put(pdf, 20, 15, "LAMP CARD")
        for i, (a, b) in enumerate(zip(LEFT, RIGHT)):
            put(pdf, 20, 30 + 6 * i, a)
            put(pdf, 110, 30 + shift + 6 * i, b)
    return draw


in_order = "LAMP CARD\n" + "\n".join(LEFT + RIGHT)
check("two columns saved line by line are read one after the other", read(mixed()) == in_order)
check("the same when their lines are not on the same height", read(mixed(2.5)) == in_order)
check("the same when the right column starts higher", read(mixed(-6)) == in_order)


def table_at(pdf, rows, y=30, widths=(50, 40, 40), bold=True):
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            put(pdf, 20 + sum(widths[:c]), y + 7 * r, cell, bold=bold and r == 0)


text = read(lambda pdf: table_at(pdf, [["Type", "AQL", "Reject"], ["Critical", "-", "1"], ["Major", "2.5", "8"], ["Minor", "4.0", "11"]],
                                 widths=(30, 14, 14)))
check("AQL values and dashes are cells, not bullets", "Type: Major; AQL: 2.5; Reject: 8" in text and "Type: Critical; AQL: -; Reject: 1" in text)
text = read(lambda pdf: table_at(pdf, [["Check", "Pass", "Fail"], ["Carton marks", "X", ""], ["Barcode scan", "", "X"], ["Polybag", "X", ""]], bold=False))
check("a tick keeps its column", "Check: Barcode scan; Fail: X" in text and "Check: Polybag; Pass: X" in text)
text = read(grid([["Report no", "QC-118"], ["Buyer", "Northline"], ["Pieces", "600"]], bold_first=False))
check("the first line of a form is not a header", "Report no: QC-118\nBuyer: Northline" in text)


class WithHeader(FPDF):
    def header(self):
        self.set_font("Helvetica", size=9)
        self.cell(0, 8, "Northline inspection manual", new_x="LMARGIN", new_y="NEXT")

    def footer(self):
        self.set_y(-12)
        self.cell(0, 8, f"Page {self.page_no()}")


pdf = WithHeader()
pdf.add_page()
pdf.set_font("Helvetica", size=11)
with pdf.table(repeat_headings=0) as t:
    for row in [["Point", "Class", "Limit"]] + [[f"Point {i}", "Major" if i % 2 else "Minor", f"{i} mm"] for i in range(1, 60)]:
        t.row(row)
pdf.output(str(PDF))
text = "\n".join(read_layouts(PDF).values())
check("a table goes on under a page header", all(f"Point: Point {i}; Class: {'Major' if i % 2 else 'Minor'}; Limit: {i} mm" in text
                                                 for i in range(1, 60)))


def bullets(pdf):
    for i, t in enumerate(["Check the seams for holes.", "Check the zipper.", "Pull every button."]):
        put(pdf, 20, 30 + 7 * i, f"{i + 1}.")
        put(pdf, 32, 30 + 7 * i, t)


check("a numbered list is not a table", read(bullets) == "")
check("normal text is left to the normal reader", read(lambda pdf: pdf.multi_cell(0, 6, "Seams must be closed. " * 60)) == "")


def framed(pdf):
    pdf.rect(15, 20, 180, 40)
    put(pdf, 20, 30, "Important: read this first.")


check("a box around some text is not a table", read(framed) == "")
check("an empty page is fine", read(lambda pdf: None) == "")


def drawing(pdf):
    for i in range(1500):
        pdf.line(10, 20 + i * 0.1, 100, 20 + i * 0.1)
        pdf.line(10 + i * 0.05, 20, 10 + i * 0.05, 200)
    put(pdf, 20, 250, "Drawing of the frame")


check("a drawing with thousands of lines is not a table", read(drawing) == "")
check("the sample documents don't change", all(not read_layouts(p) for p in DOCS_DIR.glob("*.pdf")))

read(grid(ROWS))
good = layout.table_text
layout.table_text = lambda t: good(t).replace("9", "")
check("a lost number: the normal reader does the page", read_layouts(PDF) == {} and "9 mm" in load_pdf(PDF)[0]["text"])
layout.table_text = lambda t: 1 / 0
check("a crash: the normal reader does the page", read_layouts(PDF) == {} and "9 mm" in load_pdf(PDF)[0]["text"])
layout.table_text = good
check("the loader uses it", "Flaw: Stain; Front: None; Back: 4 mm" in load_pdf(PDF)[0]["text"])
check("scanned pages are skipped", read_layouts(PDF, skip={1}) == {})
PDF.write_bytes(b"not a pdf")
try:
    read_layouts(PDF)
    check("a damaged file gives a clear error", False)
except ValueError:
    check("a damaged file gives a clear error", True)

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
