"""Show the whole rule when the answer left part of it out.

"Is a seam broken if it is shorter than 1 cm?" -> the small model answers "no" and stops,
although the same rule says such a seam is a minor defect in hidden areas. Telling the model
to read further made its other answers worse, so code finds the rule and quotes it instead.

    the pages of the retrieved chunks -> split into numbered rules -> the one closest to the question
    -> quoted only if it has several levels or limits and the answer skipped one
"""
import re

from embedder import cosine_similarity, embed_texts
from store import get_collection

MIN_MATCH = 0.40          # below this the rule is about something else
MAX_LENGTH = 700          # longer than this is a table or running text, not one rule
RULE_START = re.compile(r"^(?=\d{1,2}(?:\.\d{1,2})?\.? +[A-Z])", re.M)      # "3.1 Open seams", "5. COSMETIC CHECKS"
LEVEL = re.compile(r"\b(critical|major|minor)\b", re.I)
LIMIT = re.compile(r"\b(\d+(?:[.,]\d+)?) ?(cm|mm|kg|%|minutes?|seconds?|V|degrees)(?![a-z])")


def join_chunks(texts: list[str]) -> str:
    """Put a page back together. Neighbouring chunks repeat some text, which is kept once."""
    page = ""
    for text in texts:
        longest = min(len(page), len(text))
        overlap = next((n for n in range(longest, 0, -1) if page.endswith(text[:n])), 0)
        page += text[overlap:] if overlap else ("\n" if page else "") + text
    return page


def page_text(source: str, page: int) -> str:
    found = get_collection().get(where={"$and": [{"source": source}, {"page": page}]}, include=["documents"])
    number = lambda pair: int(pair[0].rsplit("_c", 1)[-1])  # noqa: E731  ("..._p2_c10" comes after "..._p2_c9")
    return join_chunks([text for _, text in sorted(zip(found["ids"], found["documents"]), key=number)])


def split_rules(page: str) -> list[str]:
    """The numbered rules of a page. Text without numbered rules gives nothing: there is no safe place to cut."""
    parts = [" ".join(p.split()) for p in RULE_START.split(page) if RULE_START.match(p)]
    return [p for p in parts if len(p) <= MAX_LENGTH and p != p.upper()]     # not "3. SEAMS", a bare heading


def facts(text: str) -> set[str]:
    """The defect levels and limits in a text."""
    limits = {f"{n.replace(',', '')} {unit.rstrip('s').lower()}" for n, unit in LIMIT.findall(text)}
    return {level.lower() for level in LEVEL.findall(text)} | limits


def left_out(rule: str, answer: str) -> bool:
    """Does the rule have several levels, or no level but several limits, and did the answer skip one?"""
    in_rule, in_answer = facts(rule), facts(answer)
    levels = in_rule & {"critical", "major", "minor"}
    wanted = levels if len(levels) > 1 else in_rule - levels
    return len(wanted) > 1 and not wanted <= in_answer


def full_rule(question: str, answer: str, chunks: list[dict]) -> dict | None:
    """The rule the question is about, if the answer left part of it out: {"text", "source", "page"}."""
    pages = list(dict.fromkeys((c["source"], c["page"]) for c in chunks))
    rules = [{"text": r, "source": s, "page": p} for s, p in pages for r in split_rules(page_text(s, p))]
    if not rules:
        return None
    asked, *vectors = embed_texts([question] + [r["text"] for r in rules])
    score, best = max(((cosine_similarity(asked, v), i) for i, v in enumerate(vectors)))
    return rules[best] if score >= MIN_MATCH and left_out(rules[best]["text"], answer) else None
