"""Read lot sizes and defect counts out of a question, with code.

The model used to pass these numbers to the calculators. It could swap two
counts or drop one ("2 critical" became 0), and the old check only asked whether
a number appeared SOMEWHERE in the question. A wrong count can turn FAIL into
PASS, so these numbers are now read by fixed rules. Anything unclear returns a
problem to show the user. It is never guessed.
"""
import re

LEVELS = ("critical", "major", "minor")
WORDS = {"no": 0, "zero": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5,
         "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
# "2,000", "2000", "3.5k". Not part of a decimal such as "2.5" or a code such as "PO-88".
NUM = r"(?<![\w.,-])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?k?(?![\w]|[.,]\d)"
COUNT = rf"(?:{NUM}|\b(?:{'|'.join(WORDS)})\b)"
LEVEL = r"\b(critical|major|minor)s?\b"
UNITS = r"(?:units?|pcs|pieces?|shirts?|garments?|items?|products?|sets?|pairs?)"


def to_int(text: str) -> int | None:
    text = text.lower().replace(",", "")
    if text in WORDS:
        return WORDS[text]
    value = float(text[:-1]) * 1000 if text.endswith("k") else float(text)
    return int(value) if value == int(value) else None


def find_counts(question: str) -> tuple[dict[str, int], list[str]]:
    """Defect counts per level, and the levels where the question is unclear."""
    q = re.sub(r"\baql\s*(?:of\s*)?\d+(?:\.\d+)?", " ", question.lower())   # "AQL 4" is not a count
    found: dict[str, set] = {}
    taken: list[tuple[int, int]] = []

    def collect(pattern: str, number: int, level: int) -> None:
        for m in re.finditer(pattern, q):
            if any(m.start() < end and start < m.end() for start, end in taken):
                continue                      # this number already belongs to another level
            value = to_int(m.group(number))
            if value is not None:
                found.setdefault(m.group(level), set()).add(value)
                taken.append(m.span())

    before = rf"({COUNT})\s+(?:\w+\s+)?{LEVEL}"                             # "6 major"
    after = rf"{LEVEL}(?:\s+(?:defects?|issues?|found))*\s*(?:[:=]|was|were|is|are)?\s*({NUM})"  # "major: 6"
    # Read the style the question starts with first: "minor 15 major 2" vs "15 minor 2 major".
    first = re.search(rf"{LEVEL}|{NUM}(?=\s+(?:\w+\s+)?{LEVEL})", q)
    styles = [(before, 1, 2), (after, 2, 1)]
    if first and first.group(1):
        styles.reverse()
    for style in styles:
        collect(*style)
    unclear = [level for level, values in found.items() if len(values) > 1]
    return {level: values.pop() for level, values in found.items() if len(values) == 1}, unclear


def find_lot_size(question: str) -> tuple[int | None, bool]:
    """(lot size, unclear?). A number tied to lot/order/shipment wins over "80 units"."""
    q = question.lower()
    tied = re.findall(rf"\b(?:lot|order|shipment|batch|consignment)s?\b(?:\s+(?:size|of|is|was))*\s*[:=]?\s*({NUM})", q)
    tied += re.findall(rf"({NUM})[\s-]*(?:{UNITS}\s+)?(?:lot|order|shipment|batch)\b", q)
    loose = re.findall(rf"({NUM})\s*{UNITS}\b", q)
    for group in (tied, loose):
        values = {v for v in map(to_int, group) if v is not None}
        if values:
            return (values.pop(), False) if len(values) == 1 else (None, True)
    return None, False


def special_terms(question: str) -> str:
    """Terms the calculators don't support, so the default table would be wrong."""
    q = question.lower()
    level = re.search(r"\blevel\s+(iii|i|1|3|s-?[1-4])\b", q)
    if level:
        return f"inspection level {level.group(1).upper()}"
    defaults = {"critical": 0.0, "major": 2.5, "minor": 4.0}
    for value in re.findall(r"\baql\s*(?:of\s*|=\s*|is\s*)?(\d+(?:\.\d+)?)", q):
        if float(value) not in defaults.values():
            return f"AQL {value}"
    for value, name in re.findall(rf"\baql\s*(?:of\s*)?(\d+(?:\.\d+)?)\s*(?:for\s+)?{LEVEL}", q):
        if float(value) != defaults[name]:
            return f"AQL {value} for {name} defects"
    return ""
