"""Piece 1: Load documents.

Reads every PDF in a folder and returns one record per page:
    {"text": "...", "source": "garment_inspection_checklist.pdf", "page": 2}

We keep "source" and "page" now so that piece 7 can show users exactly
where an answer came from.

Try it:
    python src/loader.py
"""
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from layout import read_layouts

# Default folder with our sample documents (relative to the project root)
DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "sample_docs"
# Your own PDFs, added in the app. Ignored by Git, so they are never pushed.
MY_DOCS_DIR = DOCS_DIR.parent / "my_docs"
MIN_TEXT = 50    # characters; a page with less text than this and a picture is treated as a scan


def clean_text(text: str) -> str:
    """Tidy up raw PDF text: trim each line and drop empty lines."""
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def is_scan(page, text: str) -> bool:
    """A picture with no text, or only a short stamp such as "Scanned with ..."."""
    return len(text) < MIN_TEXT and len(page.images.keys()) > 0


def scanned_pages(reader: PdfReader) -> list[int]:
    return [n for n, page in enumerate(reader.pages, start=1)
            if is_scan(page, clean_text(page.extract_text() or ""))]


def load_pdf(pdf_path: Path, progress=None) -> list[dict]:
    """Read one PDF and return a list of page records. Scanned pages are read with OCR."""
    reader = PdfReader(pdf_path)
    numbers = scanned_pages(reader)
    scans = {}
    if numbers:
        from ocr import read_scans      # only loaded when a document needs it
        scans = read_scans(pdf_path, numbers, progress)
    layouts = read_layouts(pdf_path, skip=set(numbers))      # pages with tables or columns
    pages = []
    # enumerate(..., start=1) because people count pages from 1, not 0
    for page_number, page in enumerate(reader.pages, start=1):
        scan = scans.get(page_number)
        text = scan["text"] if scan else clean_text(layouts.get(page_number) or page.extract_text() or "")
        if not text:
            # Blank, or a scan with nothing readable: skip it (and say so)
            print(f"  warning: no text found on {pdf_path.name} page {page_number}")
            continue
        pages.append({
            "text": text,
            "source": pdf_path.name,
            "page": page_number,
            "scanned": bool(scan),
            "unclear": scan["unclear"] if scan else 0,
        })
    return pages


def load_folder(folder: Path = DOCS_DIR) -> list[dict]:
    """Read every PDF in a folder. Returns all page records together."""
    pdf_files = sorted(p for p in folder.glob("*") if p.suffix.lower() == ".pdf")
    if not pdf_files:
        raise FileNotFoundError(f"No PDF files found in {folder}")

    all_pages = []
    for pdf_path in pdf_files:
        pages = load_pdf(pdf_path)
        print(f"Loaded {pdf_path.name}: {len(pages)} pages")
        all_pages.extend(pages)
    return all_pages


def load_library() -> list[dict]:
    """The sample documents plus your own. An unreadable file of yours is skipped, not fatal."""
    pages = load_folder(DOCS_DIR)
    for pdf_path in sorted(MY_DOCS_DIR.glob("*.pdf")):
        try:
            pages.extend(load_pdf(pdf_path))
            print(f"Loaded {pdf_path.name}")
        except (PyPdfError, OSError, ValueError) as e:
            print(f"  warning: skipped {pdf_path.name}: {e}")
    return pages


if __name__ == "__main__":
    pages = load_folder()
    print(f"\nTotal: {len(pages)} pages from the sample documents")

    # Show one page so we can check the text came out cleanly
    example = pages[1]
    print(f"\n--- Example: {example['source']}, page {example['page']} ---")
    print(example["text"][:600])
