"""Follow-up questions: "What about 2,000?", "And if it is shorter?", "Why?".

Everything after this file sees one complete question, so nothing else needs a memory.

    numbers     code combines them with the previous question. The model is not involved:
                a lot size it remembered wrongly could turn FAIL into PASS.
    documents   the model rewrites the question. A number that was not said before is rejected.

The app shows the completed question, so a wrong guess is visible.
"""
import re

import ollama

from generate import OLLAMA_MODEL
from question_parser import LEVELS, NUM, UNITS, find_counts, find_lot_size, special_terms, to_int

ASK_LOT = "What is the lot size?"
ASK_WHICH_LOT = "I found more than one possible lot size."

OPENER = re.compile(r"^(?:ok(?:ay)?|and|but|so|then|also|what about|how about|what if|if|why|for how|with)\b", re.I)
POINTS_BACK = re.compile(r"\b(it|its|that|this|those|these|they|them|ones?)\b", re.I)
ONLY_A_NUMBER = re.compile(rf"^(?:(?:ok(?:ay)?|and|but|so|what|how|about|if|for|with|it'?s|it is|the|a|lot|order|shipment|"
                           rf"size|is|was|of)[\s,]+)*({NUM})\s*(?:{UNITS})?\s*[?.!]*$", re.I)
MAX_WORDS = 10      # a longer question with "it" usually explains itself

REWRITE = """Rewrite the user's follow-up as one complete question that makes sense without the conversation.
Replace words like "it", "that" and "what about" with what they refer to. Keep the user's meaning.
Do not answer. Do not add facts. If the follow-up starts a new topic, repeat it unchanged. Reply with the question only."""
EXAMPLES = [
    ("Question: How long is the warranty on a drill?\nAnswer: 2 years.\nFollow-up: What about saws?",
     "How long is the warranty on saws?"),
    ("Question: Can I return a used drill?\nAnswer: Yes, within 14 days.\nFollow-up: And if it is broken?",
     "Can I return a used drill if it is broken?"),
    ("Question: Can I return a used drill?\nAnswer: Yes, within 14 days.\nFollow-up: What are the opening hours?",
     "What are the opening hours?"),
]


def is_followup(question: str) -> bool:
    q = question.strip()
    return bool(OPENER.search(q) or (POINTS_BACK.search(q) and len(q.split()) <= MAX_WORDS))


def sample_question(lot: int, extra: str = "") -> str:
    return f"How many units do I sample for a lot of {lot:,} units{extra}?"


def verdict_question(lot: int, counts: dict[str, int], extra: str = "") -> str:
    found = ", ".join(f"{counts[level]} {level}" for level in LEVELS if level in counts)
    return f"A lot of {lot:,} units had {found} defects{extra}. Does it pass?"


def combine_numbers(question: str, previous: dict) -> str | None:
    """The complete calculation, or None when this isn't about the previous numbers."""
    from agent import asks_for_verdict
    old_lot, _ = find_lot_size(previous["question"])
    old_counts, _ = find_counts(previous["question"])
    was_asked = previous["answer"].startswith((ASK_LOT, ASK_WHICH_LOT))
    lot, lot_unclear = find_lot_size(question)
    counts, counts_unclear = find_counts(question)
    if lot_unclear or counts_unclear or (lot and counts) or (old_lot is None and not was_asked):
        return None                       # complete already, unclear, or nothing to build on

    only = ONLY_A_NUMBER.match(question.strip())
    if only and not counts and (new_lot := to_int(only.group(1))) is not None:
        return verdict_question(new_lot, old_counts) if old_counts else sample_question(new_lot)
    if old_lot is None:
        return None
    if lot is not None:
        return question                   # names its own lot, so it is complete
    if counts and OPENER.search(question.strip()):   # "and with 11 minor?" changes one count, the rest stay
        return verdict_question(old_lot, {**old_counts, **counts})
    if counts and asks_for_verdict(question):
        return verdict_question(old_lot, counts)     # a new list of counts for the same lot
    if is_followup(question):
        other = special_terms(question)
        if other:                         # the calculator then says it doesn't cover this
            extra = f" with {other}"
            return verdict_question(old_lot, old_counts, extra) if old_counts else sample_question(old_lot, extra)
        if old_counts and re.match(r"(?:ok(?:ay)?|and|but|so)?[\s,]*why\b", question, re.I):
            return previous["question"]   # the verdict lists its reasons
    return None


def is_calculation(question: str) -> bool:
    """Defect counts with a lot size or a pass/fail question. The model must not touch these."""
    from agent import asks_for_verdict
    lot, lot_unclear = find_lot_size(question)
    counts, unclear = find_counts(question)
    return bool(counts or unclear) and bool(lot is not None or lot_unclear or asks_for_verdict(question))


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)*", text)}


def rewrite(question: str, previous: dict) -> str:
    def turn(q: str, a: str, follow_up: str) -> str:
        return f"Question: {q}\nAnswer: {a}\nFollow-up: {follow_up}"

    messages = [{"role": "system", "content": REWRITE}]
    for asked, wanted in EXAMPLES:
        messages += [{"role": "user", "content": asked}, {"role": "assistant", "content": wanted}]
    messages.append({"role": "user", "content": turn(previous["question"], previous["answer"][:600], question)})
    text = ollama.chat(model=OLLAMA_MODEL, messages=messages, options={"temperature": 0})["message"]["content"]
    text = text.strip().strip('"').strip()
    known = numbers(f"{previous['question']} {previous['answer']} {question}")
    if not text or "\n" in text or len(text.split()) > 40 or not numbers(text) <= known:
        return f"{question} (about: {previous['question']})"
    return text


def complete(question: str, previous: dict | None) -> str:
    """The question to answer. previous = {"question" (already completed), "answer"} or None."""
    if not previous:
        return question
    combined = combine_numbers(question, previous)
    if combined:
        return combined
    if is_calculation(question):
        return question                   # its "it" is the lot ("does it pass?"), not something said before
    return rewrite(question, previous) if is_followup(question) else question
