"""Experiment: pick MIN_SCORE from real scores, not a guess.

Compares the BEST retrieval score for questions the documents answer
against questions they don't. A good threshold sits in the gap between.

    python eval/choose_threshold.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from retrieve import retrieve  # noqa: E402

ANSWERABLE = [
    "What counts as a broken seam?",
    "How heavy can a shipping box be?",
    "What if the kettle doesn't turn itself off?",
    "How many shirts do I check from an order of 2000?",
    "Is a missing plastic bag warning serious?",
    "Can the box get wet during sea transport?",
    "What AQL is used for minor defects?",
    "How strong must buttons be on kids' clothes?",
    "What does the barcode check involve?",
    "When must an inspector escalate a failed inspection?",
]

OFF_TOPIC = [
    "What's the weather in Cebu today?",
    "Who won the NBA finals?",
    "How do I cook adobo?",
    "What is the capital of France?",
    "Recommend a good laptop for gaming",
    "How do I reset my email password?",
    # Tricky: sounds related, but the documents don't cover it
    "What is the inspection fee for a factory audit?",
    "How do I inspect furniture for wood cracks?",
]


def best_score(question: str) -> float:
    return retrieve(question, top_k=1)[0]["score"]


def main() -> None:
    answerable = [(best_score(q), q) for q in ANSWERABLE]
    off_topic = [(best_score(q), q) for q in OFF_TOPIC]

    print("ANSWERABLE (should be HIGH):")
    for s, q in sorted(answerable):
        print(f"  {s:.2f}  {q}")
    print("\nOFF-TOPIC (should be LOW):")
    for s, q in sorted(off_topic, reverse=True):
        print(f"  {s:.2f}  {q}")

    lowest_good = min(s for s, _ in answerable)
    highest_bad = max(s for s, _ in off_topic)
    print(f"\nLowest answerable score: {lowest_good:.2f}")
    print(f"Highest off-topic score: {highest_bad:.2f}")
    if lowest_good > highest_bad:
        print(f"Clean gap: any threshold between {highest_bad:.2f} and {lowest_good:.2f} separates them")
    else:
        print("Overlap: no single threshold separates them perfectly")

    print("\nThreshold  answerable kept  off-topic blocked")
    for t in [0.20, 0.25, 0.30, 0.35, 0.40]:
        kept = sum(s >= t for s, _ in answerable)
        blocked = sum(s < t for s, _ in off_topic)
        print(f"   {t:.2f}        {kept:>2}/{len(answerable)}            {blocked:>2}/{len(off_topic)}")


if __name__ == "__main__":
    main()
