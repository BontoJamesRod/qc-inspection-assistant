"""Experiment: the same model, with and without RAG.

Asks each question twice:
    WITHOUT RAG  the model answers from memory
    WITH RAG     the model answers from our documents (piece 6)

    python eval/before_after_rag.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from generate import TEMPERATURE, answer, call_llm  # noqa: E402

QUESTIONS = [
    "What does AQL stand for?",
    "What AQL is used for major defects?",
    "What counts as a broken seam?",
    "How many shirts do I check from an order of 2000?",
    "What is the inspection fee for a factory audit?",
]


def without_rag(question: str) -> str:
    """Plain LLM, no documents: whatever it remembers."""
    return call_llm([{"role": "user", "content": f"Answer in 1-3 sentences: {question}"}])


def main() -> None:
    print(f"(temperature {TEMPERATURE})")
    for q in QUESTIONS:
        print("=" * 70)
        print(f"Q: {q}\n")
        print(f"WITHOUT RAG:\n  {without_rag(q)}\n")
        start = time.time()
        result = answer(q)
        print(f"WITH RAG ({time.time() - start:.1f}s):\n  {result['answer']}")
    print("=" * 70)


if __name__ == "__main__":
    main()
