"""Experiment: keyword search vs meaning (embedding) search.

1. Checks that no chunk is too long for the embedding model.
   The model only reads the first N tokens; anything after is ignored.
2. Asks questions worded DIFFERENTLY from the documents and checks
   which search method finds the right page first.

    python eval/compare_keyword_vs_meaning.py
"""
import contextlib
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from chunker import chunk_pages  # noqa: E402
from embedder import cosine_similarity, embed_query, embed_texts, get_model  # noqa: E402
from loader import load_folder  # noqa: E402

# Questions phrased in everyday words, with the page that holds the answer
TESTS = [
    ("What counts as a broken seam?", "garment_inspection_checklist.pdf", 2),
    ("How heavy can a shipping box be?", "packaging_labeling_requirements.pdf", 1),
    ("What if the kettle doesn't turn itself off?", "electronics_inspection_checklist.pdf", 2),
    ("How many shirts do I check from an order of 2000?", "aql_sampling_guide.pdf", 3),
    ("Is a missing plastic bag warning serious?", "packaging_labeling_requirements.pdf", 3),
    ("Can the box get wet during sea transport?", "packaging_labeling_requirements.pdf", 3),
]

STOPWORDS = {"a", "an", "the", "is", "do", "i", "of", "if", "can", "be", "what",
             "how", "many", "from", "get", "itself", "doesn't", "during", "counts", "as"}


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in STOPWORDS}


def main() -> None:
    with contextlib.redirect_stdout(io.StringIO()):
        chunks = chunk_pages(load_folder())

    # --- Check 1: token length limit ---
    model = get_model()
    limit = model.max_seq_length
    lengths = [len(model.tokenizer.tokenize(c["text"])) for c in chunks]
    too_long = sum(n > limit for n in lengths)
    print(f"Token limit of the model: {limit}")
    print(f"Chunk token lengths: min {min(lengths)}, max {max(lengths)}")
    print(f"Chunks cut off by the limit: {too_long} of {len(chunks)}\n")

    # --- Check 2: keyword vs meaning ---
    vectors = embed_texts([c["text"] for c in chunks])
    keyword_hits = meaning_hits = 0
    for question, source, page in TESTS:
        q_words = words(question)
        kw_best = max(chunks, key=lambda c: len(q_words & words(c["text"])))
        q_vec = embed_query(question)
        mn_best = max(zip(vectors, chunks), key=lambda vc: cosine_similarity(q_vec, vc[0]))[1]

        kw_ok = (kw_best["source"], kw_best["page"]) == (source, page)
        mn_ok = (mn_best["source"], mn_best["page"]) == (source, page)
        keyword_hits += kw_ok
        meaning_hits += mn_ok
        print(f'"{question}"')
        print(f"   keyword: {'OK ' if kw_ok else 'MISS'} {kw_best['id']}")
        print(f"   meaning: {'OK ' if mn_ok else 'MISS'} {mn_best['id']}")

    print(f"\nRight page found first: keyword {keyword_hits}/{len(TESTS)}, "
          f"meaning {meaning_hits}/{len(TESTS)}")


if __name__ == "__main__":
    main()
