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

# Default folder with our sample documents (relative to the project root)
DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "sample_docs"


def clean_text(text: str) -> str:
    """Tidy up raw PDF text: trim each line and drop empty lines."""
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def load_pdf(pdf_path: Path) -> list[dict]:
    """Read one PDF and return a list of page records."""
    reader = PdfReader(pdf_path)
    pages = []
    # enumerate(..., start=1) because people count pages from 1, not 0
    for page_number, page in enumerate(reader.pages, start=1):
        text = clean_text(page.extract_text() or "")
        if not text:
            # Scanned images have no text layer; skip them (and say so)
            print(f"  warning: no text found on {pdf_path.name} page {page_number}")
            continue
        pages.append({
            "text": text,
            "source": pdf_path.name,
            "page": page_number,
        })
    return pages


def load_folder(folder: Path = DOCS_DIR) -> list[dict]:
    """Read every PDF in a folder. Returns all page records together."""
    pdf_files = sorted(folder.glob("*.pdf"))
    if not pdf_files:
        raise FileNotFoundError(f"No PDF files found in {folder}")

    all_pages = []
    for pdf_path in pdf_files:
        pages = load_pdf(pdf_path)
        print(f"Loaded {pdf_path.name}: {len(pages)} pages")
        all_pages.extend(pages)
    return all_pages


if __name__ == "__main__":
    pages = load_folder()
    print(f"\nTotal: {len(pages)} pages from the sample documents")

    # Show one page so we can check the text came out cleanly
    example = pages[1]
    print(f"\n--- Example: {example['source']}, page {example['page']} ---")
    print(example["text"][:600])
