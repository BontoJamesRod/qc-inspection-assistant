"""Piece 7: Show sources and check the model's citations.

Two ways sources reach the user:
    1. Inline citations the LLM writes, like [aql_sampling_guide.pdf, p.2]
       (easy to read, but a small model sometimes cites the wrong page)
    2. A source list built by OUR code from the retrieved chunks
       (always accurate)

check_citations() flags inline citations that look wrong:
    - "not retrieved": the cited page wasn't in the context at all
    - "numbers not on page": numbers in the cited sentence don't appear
      on that page (and we say which retrieved page does have them)

Try it:
    python src/sources.py "What AQL is used for major defects?"
"""
import re
import sys

from generate import answer

# Matches [file.pdf, p.2] and small variations like [file.pdf p. 2]
CITATION = re.compile(r"\[([^\[\]\n]+?\.pdf),?\s*p(?:age)?\.?\s*(\d+)\]", re.IGNORECASE)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def page_texts(chunks: list[dict]) -> dict[tuple[str, int], str]:
    """Join retrieved chunks by (source, page), with line wraps removed."""
    pages: dict[tuple[str, int], str] = {}
    for c in chunks:
        key = (c["source"], c["page"])
        pages[key] = pages.get(key, "") + " " + " ".join(c["text"].split())
    return pages


# End of a sentence: ".", "!" or "?" followed by a space/end, or a line break.
# ("2.5" is not an ending: its "." is followed by a digit.)
SENTENCE_END = re.compile(r"[.!?](?=\s|$)|\n")


def numbers_in(text: str) -> set[str]:
    """Numbers in a piece of text, ignoring list markers like "1. " or "2) "."""
    text = re.sub(r"(^|\n)\s*(?:[-*]\s*)?\d+[.)]\s+", " ", text)
    return set(NUMBER.findall(text))


def claim_numbers(answer_text: str, match: re.Match) -> set[str]:
    """Numbers in the claim that a citation supports.

    Handles both styles:
        "Major AQL is 2.5. [cite]"          -> claim is BEFORE the citation
        "According to [cite], it is 2.5."   -> claim is AFTER the citation
    """
    # Text before: back to the previous citation or sentence ending.
    # Strip this sentence's own ending first ("...is 2.5. [cite]").
    before = answer_text[:match.start()].rstrip().rstrip(".").rstrip()
    stops = [m.end() for m in SENTENCE_END.finditer(before)]
    stops += [m.end() for m in CITATION.finditer(before)]
    claim_before = before[max(stops, default=0):]
    if numbers_in(claim_before):
        return numbers_in(claim_before)

    # Nothing before it, so the claim comes after: up to the next
    # citation or the end of the sentence
    after = answer_text[match.end():]
    ends = [m.start() for m in SENTENCE_END.finditer(after)]
    ends += [m.start() for m in CITATION.finditer(after)]
    return numbers_in(after[:min(ends, default=len(after))])


def check_citations(answer_text: str, chunks: list[dict]) -> list[dict]:
    """Return one result per inline citation: ok / not retrieved / numbers not on page."""
    pages = page_texts(chunks)
    results = []
    for match in CITATION.finditer(answer_text):
        source, page = match.group(1).strip(), int(match.group(2))
        cited = {"source": source, "page": page, "status": "ok", "note": ""}
        key = (source, page)
        if key not in pages:
            cited["status"] = "not retrieved"
            cited["note"] = "this page was not in the context given to the model"
        else:
            numbers = claim_numbers(answer_text, match)
            # Compare whole numbers, so "9" does not match inside "90"
            page_numbers = {k: set(NUMBER.findall(text)) for k, text in pages.items()}
            missing = numbers - page_numbers[key]
            if missing:
                cited["status"] = "numbers not on page"
                # Suggest the retrieved page that does contain those numbers
                better = [k for k, nums in page_numbers.items() if missing <= nums]
                hint = f"; found on {better[0][0]} p.{better[0][1]}" if better else ""
                cited["note"] = f"{', '.join(sorted(missing))} not on this page{hint}"
        results.append(cited)
    return results


def source_list(chunks: list[dict]) -> list[dict]:
    """Unique (source, page) pairs from retrieved chunks, best score first."""
    seen: dict[tuple[str, int], dict] = {}
    for c in chunks:
        key = (c["source"], c["page"])
        if key not in seen or c["score"] > seen[key]["score"]:
            seen[key] = {"source": c["source"], "page": c["page"],
                         "score": c["score"], "text": c["text"],
                         "scanned": c.get("scanned", False)}
    return sorted(seen.values(), key=lambda s: s["score"], reverse=True)


def show(question: str) -> None:
    result = answer(question)
    print(f"\nQ: {question}")
    print(f"A: {result['answer']}")
    # No sources for a refusal: listing pages under "not found" is confusing
    if not result["answered"]:
        return
    print("\nSources (from retrieval):")
    for s in source_list(result["chunks"]):
        print(f"  - {s['source']} p.{s['page']}  (match {s['score']:.2f})")
    checks = check_citations(result["answer"], result["chunks"])
    if not checks and result["answered"]:
        print("\n  warning: the answer has no inline citation")
    for c in checks:
        mark = "OK" if c["status"] == "ok" else "WARNING"
        note = f" - {c['note']}" if c["note"] else ""
        print(f"  [{mark}] cited {c['source']} p.{c['page']}{note}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        show(" ".join(sys.argv[1:]))
    else:
        while question := input("\n> ").strip():
            show(question)
