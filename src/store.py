"""Piece 4: Store chunks in a vector database (ChromaDB).

Each saved record holds:
    id        "garment_inspection_checklist_p2_c1"
    document  the chunk text
    embedding the 384 numbers from piece 3
    metadata  {"source": "garment_inspection_checklist.pdf", "page": 2, "scanned": False}

ChromaDB saves everything in the chroma_db/ folder, so the data survives
restarts and we don't have to re-embed every time the app starts.
(chroma_db/ is in .gitignore: anyone can rebuild it with ingest.py.)
"""
from pathlib import Path

import chromadb

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_DIR = PROJECT_ROOT / "chroma_db"
COLLECTION_NAME = "qc_documents"


def get_client() -> chromadb.PersistentClient:
    """Open (or create) the database folder on disk."""
    return chromadb.PersistentClient(path=str(DB_DIR))


def get_collection():
    """Open the collection of QC documents (like a table in MySQL).

    - "hnsw:space": "cosine" makes ChromaDB compare vectors with cosine
      distance, matching how we measured similarity in piece 3.
    - embedding_function=None because we embed ourselves (piece 3),
      so ChromaDB never uses a different model by accident.
    """
    return get_client().get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
        embedding_function=None,
    )


def metadata(chunk: dict) -> dict:
    return {"source": chunk["source"], "page": chunk["page"], "scanned": chunk.get("scanned", False)}


def save(collection, chunks: list[dict], vectors: list[list[float]]) -> None:
    """Add or overwrite chunks. ChromaDB refuses more than a few thousand in one call."""
    size = get_client().get_max_batch_size()
    for i in range(0, len(chunks), size):
        part = chunks[i:i + size]
        collection.upsert(
            ids=[c["id"] for c in part],
            documents=[c["text"] for c in part],
            embeddings=vectors[i:i + size],
            metadatas=[metadata(c) for c in part],
        )


def replace_document(source: str, chunks: list[dict], vectors: list[list[float]]) -> None:
    """Add one document, or swap in its new version, without touching the others.

    Leftovers of the old version go last, so a problem halfway never loses the document."""
    collection = get_collection()
    old = set(collection.get(where={"source": source}, include=[])["ids"])
    save(collection, chunks, vectors)
    left = list(old - {c["id"] for c in chunks})
    size = get_client().get_max_batch_size()
    for i in range(0, len(left), size):
        collection.delete(ids=left[i:i + size])


def delete_document(source: str) -> None:
    get_collection().delete(where={"source": source})


def rebuild_collection(chunks: list[dict], vectors: list[list[float]]):
    """Delete the old collection and save all chunks fresh.

    Rebuilding from scratch keeps things simple and avoids stale chunks
    from documents that were edited or removed.
    """
    client = get_client()
    if COLLECTION_NAME in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION_NAME)
    collection = get_collection()
    save(collection, chunks, vectors)
    return collection
