"""Phase A: prepare the library (pieces 1 to 4 in one go).

    PDFs -> load -> chunk -> embed -> save to ChromaDB

Run this once, and again whenever you add or change documents:
    python src/ingest.py
"""
import time

import sys

from chunker import CHUNK_OVERLAP, CHUNK_SIZE, chunk_pages
from embedder import EMBEDDING_MODEL, embed_texts
from loader import load_library
from store import DB_DIR, rebuild_collection


def main() -> None:
    start = time.time()

    print("1. Loading PDFs...")
    pages = load_library()

    print(f"\n2. Chunking (size {CHUNK_SIZE}, overlap {CHUNK_OVERLAP})...")
    chunks = chunk_pages(pages)
    print(f"   {len(pages)} pages -> {len(chunks)} chunks")

    print(f"\n3. Embedding with {EMBEDDING_MODEL}...")
    vectors = embed_texts([c["text"] for c in chunks])
    print(f"   {len(vectors)} vectors of {len(vectors[0])} numbers")

    print("\n4. Saving to ChromaDB...")
    collection = rebuild_collection(chunks, vectors)
    print(f"   {collection.count()} chunks saved in {DB_DIR.name}/")

    print(f"\nDone in {time.time() - start:.1f} seconds. The library is ready.")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")     # a file name the console can't show must not stop this
    main()
