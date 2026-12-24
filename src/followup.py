"""Follow-up questions: "What about 2,000?", "And if it is shorter?", "Why?".

Everything after this file sees one complete question, so nothing else needs a memory.

    numbers     code combines them with the previous question. The model is not involved:
                a lot size it remembered wrongly could turn FAIL into PASS.
                The inspection level and the AQLs stay the same until the user changes them.
    documents   the model rewrites the question. A number that was not said before is rejected.

The app shows the completed question, so a wrong guess is visible.
"""
import re

import ollama

from aql_settings import Settings, bind_loose_aql, read_settings
from generate import OLLAMA_MODEL
from question_parser import LEVELS, NUM, UNITS, find_counts, find_lot_size, to_int

ASK_LOT = "What is the lot size?"
ASK_WHICH_LOT = "I found more than one possible lot size."
ASK_AQL_TYPE = "I can't read the AQL for certain: is it for critical, major or minor defects?"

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


ABOUT_A_RULE = re.compile(r"\b(why|what (?:is|are|does)|when|which|who|mean|means|used for)\b", re.I)


def changes_settings(question: str) -> bool:
    """"What about level III?" or only "level III", but not "What is level III?"."""
    return not ABOUT_A_RULE.search(question) and (is_followup(question) or len(question.split()) <= MAX_WORDS)


def with_settings(question: str, settings: Settings) -> str:
    """The question with the level and AQLs from before, when it gives none of its own."""
    return f"{question.strip().rstrip('?.! ')}{settings.text()}?" if settings else question


ADDS = re.compile(r"(?<!or )\b(?:more(?! than| or)|extra|additional|further|another|plus)\b", re.I)


def added(question: str) -> dict[str, int]:
    """"3 more major", "another 4 major", "another critical": counts to add to the old ones."""
    if not ADDS.search(question):
        return {}
    q = re.sub(r"\b(?:another|an extra|an additional)\s+(?=(?:critical|major|minor)\b)", "1 ", question, flags=re.I)
    counts, unclear = find_counts(ADDS.sub(" ", q))
    return {} if unclear else counts


# "How many units at level III?", but not "does it still pass if I sample at level III?"
ONLY_THE_SAMPLE = re.compile(r"^(?!.*\b(?:pass|passes|fail|fails|ok|okay|ship)\b).*\b(?:sample size|how many\b(?!.*\b(?:defects?|critical|major|minor)\b))", re.I | re.S)


def counts_before(previous: dict, lot: int | None) -> dict[str, int]:
    """The counts of the last verdict, if it was about the same lot."""
    earlier = read_settings(previous.get("last_verdict") or "").rest
    return find_counts(earlier)[0] if lot and find_lot_size(earlier)[0] == lot else {}


def combine_numbers(question: str, previous: dict) -> str | None:
    """The complete calculation, or None when this isn't about the previous numbers."""
    from agent import asks_for_verdict
    old, new = read_settings(previous["question"]), read_settings(question)
    old_lot, _ = find_lot_size(old.rest)
    old_counts, _ = find_counts(old.rest)
    was_asked = previous["answer"].startswith((ASK_LOT, ASK_WHICH_LOT, ASK_AQL_TYPE))
    lot, lot_unclear = find_lot_size(new.rest)
    counts, counts_unclear = find_counts(new.rest)
    if not new:
        new = bind_loose_aql(old, question) or new
    if lot_unclear or (old_lot is None and not was_asked):
        return None                       # unclear, or nothing to build on
    settings = old.updated(new)
    extra = settings.text()
    judge_again = old_counts and not ONLY_THE_SAMPLE.search(question)
    # A sample size question in between ("how many units at level III?") must not make the app forget "2 critical".
    known = {**counts_before(previous, old_lot), **old_counts}
    if old_lot and known and lot is None and (more := added(new.rest)):
        return verdict_question(old_lot, {**known, **{k: known.get(k, 0) + n for k, n in more.items()}}, extra)
    if counts_unclear:                    # with the lot, the calculator asks for the counts. The model stays out of it.
        about_numbers = OPENER.search(question.strip()) or re.search(r"\d", question)
        return f"{question.strip().rstrip('?.! ')} (lot of {old_lot:,}){extra}?" if old_lot and lot is None and about_numbers else None

    if lot and counts:                    # complete, but "and a lot of 900 with 4 major?" keeps the level and AQLs
        return verdict_question(lot, counts, extra) if extra and OPENER.search(question.strip()) else None
    only = ONLY_A_NUMBER.match(question.strip())
    if only and not counts and not new and (new_lot := to_int(only.group(1))) is not None:
        return verdict_question(new_lot, old_counts, extra) if old_counts else sample_question(new_lot, extra)
    if lot is not None and new and changes_settings(question):          # "and 900 units at level III?"
        return verdict_question(lot, old_counts, extra) if judge_again else sample_question(lot, extra)
    if lot is not None:                   # names its own lot, so only the level and AQLs can be missing
        return question if new or not is_followup(question) else with_settings(question, old)
    if old_lot is None:
        return None
    # "and with 11 minor?" changes one count, the rest stay. A level that isn't repeated stays too:
    # dropping "2 critical" could turn FAIL into PASS. The page shows how the question was understood.
    if counts and (OPENER.search(question.strip()) or asks_for_verdict(question)):
        return verdict_question(old_lot, {**known, **counts}, extra)
    if new and changes_settings(question):
        return verdict_question(old_lot, old_counts, extra) if judge_again else sample_question(old_lot, extra)
    if old_counts and re.match(r"(?:ok(?:ay)?|and|but|so)?[\s,]*why\b", question, re.I):
        return previous["question"]       # the verdict lists its reasons
    return None


def is_calculation(question: str) -> bool:
    """Defect counts with a lot size or a pass/fail question. The model must not touch these."""
    from agent import asks_for_verdict
    rest = read_settings(question).rest
    lot, lot_unclear = find_lot_size(rest)
    counts, unclear = find_counts(rest)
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
    if not is_followup(question):
        return question
    text = rewrite(question, previous)
    old = read_settings(previous["question"])
    if old and find_lot_size(text)[0] is not None and not read_settings(text):
        return with_settings(text, old)   # the model left out the level or AQL
    return text
