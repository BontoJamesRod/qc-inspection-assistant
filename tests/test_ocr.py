"""Reading scanned pages. Makes its own scans, needs no Ollama:
    python tests/test_ocr.py
"""
import sys
import tempfile
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from fpdf import FPDF
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import library  # noqa: E402
import ocr  # noqa: E402
import store  # noqa: E402
from retrieve import retrieve  # noqa: E402
from sources import source_list  # noqa: E402

passed = failed = 0
TEXT = ("Client rules for style 4417\nEach button needs 16 stitches.\nSleeve length must be 63.5 cm.\n"
        "Reject the lot if more than 7 major defects are found.")


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def new_pdf() -> FPDF:
    doc = FPDF()
    doc.set_font("Helvetica", size=14)
    return doc


def text_page(doc: FPDF, text: str) -> None:
    doc.add_page()
    doc.multi_cell(0, 9, text)


def picture(text: str, turn: int = 0) -> Image.Image:
    doc = new_pdf()
    text_page(doc, text)
    return pdfium.PdfDocument(bytes(doc.output()))[0].render(scale=2).to_pil().rotate(turn, expand=True)


def scan_page(doc: FPDF, image: Image.Image, stamp: str = "") -> None:
    doc.add_page(orientation="L" if image.width > image.height else "P")
    doc.image(image, x=0, y=0, w=doc.w)
    if stamp:
        doc.set_xy(10, 5)
        doc.cell(text=stamp)


def in_order(text: str) -> bool:
    places = [text.find(w) for w in ["4417", "16 stitches", "63.5", "7 major"]]
    return -1 not in places and places == sorted(places)


def box(x, y, w=100, h=20):
    return np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=float)


words = [(box(0, 0), "accept", 0.99), (box(120, 1), "14", 0.40), (box(240, 0), "defects", 0.99),
         (box(0, 40), "next line", 0.99)]
check("an uncertain number is marked, never shown",
      ocr.page_text(words) == {"text": "accept (unclear) defects\nnext line", "unclear": 1})
check("a page with nothing readable has no text", ocr.page_text(words[1:2])["text"] == "")
check("an empty page is fine", ocr.page_text([]) == {"text": "", "unclear": 0})

for turn in [0, 90, 180, 270]:
    found = ocr.page_text(ocr.find_words(np.array(picture(TEXT, turn))[:, :, ::-1].copy()))
    check(f"turned {turn} degrees: numbers right, lines in order", in_order(found["text"]))

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    library.MY_DOCS_DIR = Path(tmp) / "my_docs"
    store.DB_DIR = Path(tmp) / "db"              # never the real database

    doc = new_pdf()
    text_page(doc, "Shipping marks: every carton shows the purchase order number and the carton number.")
    scan_page(doc, picture(TEXT))
    scan_page(doc, picture("Carton weight must stay under 18 kg."), stamp="Scanned with an app")
    scan_page(doc, picture(""))
    steps = []
    r = library.add_document("mixed.pdf", bytes(doc.output()), lambda *s: steps.append(s))
    check("text and scanned pages in one file", (r["pages"], r["scanned"], r["skipped"]) == (3, 2, 1))
    check("progress is reported", steps == [(1, 3), (2, 3), (3, 3)])
    best = retrieve("How many stitches does a button need?")[0]
    check("a scanned page can be searched, with its page number", best["page"] == 2 and "16 stitches" in best["text"])
    check("its source is marked as a scan", source_list([best])[0]["scanned"])
    best = retrieve("What is on the shipping marks?")[0]
    check("a text page is not marked", best["page"] == 1 and not source_list([best])[0]["scanned"])
    best = retrieve("What is the maximum carton weight?")[0]
    check("a scanner app's stamp doesn't hide the scan", best["page"] == 3 and "18 kg" in best["text"])

    library.MAX_SCANNED_PAGES = 2
    try:
        library.add_document("long.pdf", bytes(doc.output()))
        message = ""
    except library.DocumentError as e:
        message = str(e)
    check("too many scanned pages: refused with a reason", "3 scanned pages" in message)

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
