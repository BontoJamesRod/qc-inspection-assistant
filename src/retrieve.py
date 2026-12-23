"""Piece 5: Retrieve the chunks most related to a question.

    question -> embed (same model) -> search ChromaDB -> top-k chunks

Two settings (from .env):
    TOP_K      how many chunks to return
    MIN_SCORE  guardrail: if the BEST match scores below this, we treat
               the question as "not covered by the documents"

Try it:
    python src/retrieve.py "What counts as a broken seam?"
    python src/retrieve.py            (asks questions in a loop)
"""
import os
import re
import sys

from dotenv import load_dotenv

from embedder import embed_query
from store import get_collection

load_dotenv()
TOP_K = int(os.getenv("TOP_K", 4))
MIN_SCORE = float(os.getenv("MIN_SCORE", 0.30))
NEAR_MISS = 0.10   # this far below MIN_SCORE, a question still counts if the passage has all its key words

SMALL_WORDS = set("""a an the and or of to in on at for from by with without as is are was were be been it its this
that these those there i we you my our your me us do does did can could should must may might will would shall have
has had what which who whom whose when where why how if then than not no any some much many""".split())


def retrieve(question: str, top_k: int = TOP_K, source: str | None = None) -> list[dict]:
    """Return the top-k chunks for a question, best first.

    Each result: {"id", "text", "source", "page", "score"}
    score is cosine similarity: about 1 = same meaning, 0 = unrelated.
    source (optional) limits the search to one document.
    """
    collection = get_collection()
    results = collection.query(
        query_embeddings=[embed_query(question)],
        n_results=top_k,
        where={"source": source} if source else None,
        include=["documents", "metadatas", "distances"],
    )
    chunks = []
    for chunk_id, text, meta, distance in zip(
        results["ids"][0], results["documents"][0],
        results["metadatas"][0], results["distances"][0],
    ):
        chunks.append({
            "id": chunk_id,
            "text": text,
            "source": meta["source"],
            "page": meta["page"],
            "scanned": meta.get("scanned", False),     # not saved by older versions
            # ChromaDB returns cosine DISTANCE (0 = identical);
            # 1 - distance turns it back into similarity (1 = identical)
            "score": round(1 - distance, 3),
        })
    return chunks


def key_words(text: str) -> set[str]:
    """The words that carry the meaning, without endings: "labels" and "label" are the same word."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {re.sub(r"(?<=\w{3})(ing|ed|es|s|e)$", "", w) for w in words if w not in SMALL_WORDS}


def is_answerable(chunks: list[dict], min_score: float = MIN_SCORE, question: str = "") -> bool:
    """Guardrail: do the documents seem to cover this question at all?

    No single score separates the two: "What should a rating label show?" scores 0.284 and is
    answered in the documents, "How long does a lab test take?" scores 0.292 and isn't. So just
    below the limit the words decide: all key words (at least two) must be in the best passage.
    """
    if not chunks:
        return False
    if chunks[0]["score"] >= min_score:
        return True
    words = key_words(question)
    return (chunks[0]["score"] >= min_score - NEAR_MISS and len(words) >= 2
            and words <= key_words(chunks[0]["text"]))


def show(question: str) -> None:
    """Print the retrieved chunks for a question (for testing)."""
    chunks = retrieve(question)
    print(f'\nQuestion: "{question}"')
    if not is_answerable(chunks, question=question):
        best = chunks[0]["score"] if chunks else 0
        print(f"  -> Not found in the documents (best score {best:.2f} < {MIN_SCORE})")
        return
    for rank, c in enumerate(chunks, start=1):
        preview = " ".join(c["text"].split())[:110]
        print(f"  {rank}. [{c['score']:.2f}] {c['source']} p.{c['page']}")
        print(f"     {preview}...")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        show(" ".join(sys.argv[1:]))
    else:
        print(f"Ask a question (top_k={TOP_K}, min_score={MIN_SCORE}). Press Enter on an empty line to quit.")
        while question := input("\n> ").strip():
            show(question)
