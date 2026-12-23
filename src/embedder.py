"""Piece 3: Embed text.

Turns text into a list of 384 numbers (a "vector") that captures its
meaning. Texts with similar meanings get vectors that point in similar
directions, even when they share no words.

The SAME model must embed both the documents and the user's question,
otherwise their vectors can't be compared.

Try it:
    python src/embedder.py
"""
import os
from functools import lru_cache

from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

load_dotenv()
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """Load the embedding model once and reuse it (loading takes seconds)."""
    try:
        # Use the copy on this computer. Without this, the library contacts Hugging Face
        # on every start, and with no internet that took about 2 minutes to give up.
        return SentenceTransformer(EMBEDDING_MODEL, local_files_only=True)
    except OSError:
        return SentenceTransformer(EMBEDDING_MODEL)   # first run: download it once


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed many texts at once (faster than one by one).

    normalize_embeddings=True scales every vector to length 1, so
    cosine similarity becomes a simple dot product.
    """
    vectors = get_model().encode(texts, normalize_embeddings=True)
    return vectors.tolist()


def embed_query(question: str) -> list[float]:
    """Embed a single question, using the same model as the documents."""
    return embed_texts([question])[0]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """How similar two normalized vectors are: about 1 = same meaning, 0 = unrelated."""
    return sum(x * y for x, y in zip(a, b))


if __name__ == "__main__":
    import contextlib
    import io

    from chunker import chunk_pages
    from loader import load_folder

    with contextlib.redirect_stdout(io.StringIO()):  # hide loader messages
        chunks = chunk_pages(load_folder())

    print(f"Embedding {len(chunks)} chunks with {EMBEDDING_MODEL}...")
    vectors = embed_texts([c["text"] for c in chunks])
    print(f"Done: {len(vectors)} vectors, each with {len(vectors[0])} numbers")
    print(f"First 5 numbers of chunk 1: {[round(x, 3) for x in vectors[0][:5]]}")

    # Preview of piece 5: which chunks are closest in meaning to a question?
    question = "What counts as a broken seam?"
    q_vec = embed_query(question)
    scored = sorted(
        ((cosine_similarity(q_vec, v), c) for v, c in zip(vectors, chunks)),
        key=lambda pair: pair[0],
        reverse=True,
    )
    print(f'\nQuestion: "{question}"')
    for score, chunk in scored[:3]:
        print(f"  {score:.2f}  {chunk['id']}")
