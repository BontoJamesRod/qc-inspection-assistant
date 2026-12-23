"""Piece 2: Chunk documents.

Cuts each page record from piece 1 into smaller, overlapping chunks:
    {"id": "garment_inspection_checklist_p2_c1",
     "text": "...", "source": "garment_inspection_checklist.pdf", "page": 2}

We chunk page by page, so a chunk never spans two pages. That keeps
the page number in every chunk accurate for citations (piece 7).

Try it:
    python src/chunker.py
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter

from loader import load_folder

# Read CHUNK_SIZE and CHUNK_OVERLAP from the .env file (with safe defaults)
load_dotenv()
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 500))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 100))


def make_splitter(chunk_size: int = CHUNK_SIZE, chunk_overlap: int = CHUNK_OVERLAP):
    """Create a splitter that prefers to cut at natural breaks.

    It tries each separator in order: first paragraphs, then lines,
    then sentences, then words. It only cuts mid-word as a last resort.
    """
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )


def chunk_pages(pages: list[dict], chunk_size: int = CHUNK_SIZE,
                chunk_overlap: int = CHUNK_OVERLAP) -> list[dict]:
    """Split page records into chunk records, keeping source and page."""
    splitter = make_splitter(chunk_size, chunk_overlap)
    chunks = []
    for page in pages:
        pieces = splitter.split_text(page["text"])
        for i, piece in enumerate(pieces, start=1):
            stem = Path(page["source"]).stem  # file name without ".pdf"
            chunks.append({
                # A readable, unique ID: which file, which page, which chunk
                "id": f"{stem}_p{page['page']}_c{i}",
                "text": piece,
                "source": page["source"],
                "page": page["page"],
                "scanned": page.get("scanned", False),
            })
    return chunks


if __name__ == "__main__":
    pages = load_folder()
    chunks = chunk_pages(pages)

    sizes = [len(c["text"]) for c in chunks]
    print(f"\nSettings: chunk_size={CHUNK_SIZE}, chunk_overlap={CHUNK_OVERLAP}")
    print(f"{len(pages)} pages -> {len(chunks)} chunks")
    print(f"Chunk length: min {min(sizes)}, average {sum(sizes) // len(sizes)}, max {max(sizes)} characters")

    # Show two neighbouring chunks from the same page to see the overlap
    first, second = chunks[0], chunks[1]
    print(f"\n--- {first['id']} (end) ---")
    print("..." + first["text"][-250:])
    print(f"\n--- {second['id']} (start) ---")
    print(second["text"][:250] + "...")
