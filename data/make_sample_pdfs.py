"""Turn the sample .txt documents into multi-page PDFs.

Each "=== PAGE BREAK ===" line in a .txt file starts a new PDF page,
so the assistant can later cite real page numbers.

Run from the project folder:
    python data/make_sample_pdfs.py
"""
from pathlib import Path

from fpdf import FPDF

DATA_DIR = Path(__file__).parent
SOURCE_DIR = DATA_DIR / "source_text"
OUTPUT_DIR = DATA_DIR / "sample_docs"
PAGE_BREAK = "=== PAGE BREAK ==="


def text_to_pdf(txt_path: Path, pdf_path: Path) -> int:
    pages = txt_path.read_text(encoding="utf-8").split(PAGE_BREAK)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    for page_text in pages:
        pdf.add_page()
        pdf.set_font("Helvetica", size=11)
        for line in page_text.strip().splitlines():
            # Headings: lines in ALL CAPS or starting with a section number
            is_heading = line.isupper() or (line[:2].strip(".").isdigit() and line.isupper())
            pdf.set_font("Helvetica", style="B" if is_heading else "", size=11)
            pdf.multi_cell(0, 6, line if line else " ")
            pdf.set_x(pdf.l_margin)
    pdf.output(str(pdf_path))
    return len(pages)


def main() -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)
    for txt_path in sorted(SOURCE_DIR.glob("*.txt")):
        pdf_path = OUTPUT_DIR / f"{txt_path.stem}.pdf"
        n_pages = text_to_pdf(txt_path, pdf_path)
        print(f"Created {pdf_path.name} ({n_pages} pages)")


if __name__ == "__main__":
    main()
