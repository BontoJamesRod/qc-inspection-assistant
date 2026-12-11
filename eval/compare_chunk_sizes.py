"""Experiment: how does chunk size change the chunks we get?

Checks two things for several settings:
- how many chunks we get and how long they are
- whether some important rules stay whole inside a single chunk

    python eval/compare_chunk_sizes.py
"""
import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from chunker import chunk_pages  # noqa: E402
from loader import load_folder  # noqa: E402

# Complete rules we would like to find in ONE chunk (not cut in half)
RULES = [
    "Broken thread at stress points such as crotch seams, armholes and pocket "
    "corners is always a major defect, regardless of length.",
    "Lot size 1,201 to 3,200 units: sample size 125 units. Major (AQL 2.5): "
    "accept 7, reject 8. Minor (AQL 4.0): accept 10, reject 11.",
    "A missing suffocation warning is a critical defect.",
]
SETTINGS = [(300, 50), (500, 100), (800, 150), (1200, 200)]


def normalize(text: str) -> str:
    """Join PDF line wraps so a rule can be found even if it wraps lines."""
    return " ".join(text.split())


def main() -> None:
    with contextlib.redirect_stdout(io.StringIO()):  # hide loader messages
        pages = load_folder()

    print(f"{'size':>5} {'overlap':>8} {'chunks':>7} {'avg len':>8}   rules kept whole")
    for size, overlap in SETTINGS:
        chunks = chunk_pages(pages, size, overlap)
        texts = [normalize(c["text"]) for c in chunks]
        whole = sum(any(rule in t for t in texts) for rule in RULES)
        avg = sum(len(c["text"]) for c in chunks) // len(chunks)
        print(f"{size:>5} {overlap:>8} {len(chunks):>7} {avg:>8}   {whole} of {len(RULES)}")


if __name__ == "__main__":
    main()
