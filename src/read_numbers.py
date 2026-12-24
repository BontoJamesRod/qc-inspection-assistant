"""Read lot sizes and defect counts out of a question. Used through question_parser.py.

A count that is missed can turn FAIL into PASS, so there is one strict rule: every defect level
that is mentioned must belong to exactly one clear number. If not, the level is unclear and the
app asks. The same goes for lot sizes.
"""
import re
from difflib import SequenceMatcher

LEVELS = ("critical", "major", "minor")
UNITS = r"(?:units?|pcs|pc|pieces?|shirts?|garments?|items?|products?|sets?|pairs?)"
LOT = r"(?:lot|order|shipment|batch|consignment)s?"

# ---------- words -> digits ----------

SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
NUMBER_WORDS = re.compile(rf"\b(?:(?:{'|'.join([*TENS, *SMALL, 'hundred', 'thousand', 'dozen'])})(?:[\s-]+(?:and\s+)?|\b))+(?![a-z-])")
SHORT = {"crit": "critical", "crits": "critical", "maj": "major", "majs": "major"}


def words_to_number(text: str) -> str:
    """"twenty-one" -> 21, "one hundred and five" -> 105. Two numbers in a row stay two: "one two" -> 1 2."""
    done, total, last = [], None, 0
    for w in re.findall(r"[a-z]+", text):
        if w in ("hundred", "thousand", "dozen"):
            total, last = (1 if total is None else total) * {"hundred": 100, "thousand": 1000, "dozen": 12}[w], 100
        elif w in TENS or w in SMALL:
            value = TENS.get(w, SMALL.get(w))
            if total is None:
                total = value
            elif last == 100 or (last in TENS.values() and 0 < value < 10):
                total += value
            else:
                done.append(total)
                total = value
            last = value
    return " ".join(map(str, [*done, total])) + " "


def share_zero(m: re.Match) -> str:
    """"0 critical, major or minor" -> "0 critical ; 0 major ; 0 minor"."""
    return " ; ".join(f"0 {level}" for level in re.findall("|".join(LEVELS), m.group())) + " "


def normal(question: str) -> str:
    q = question.lower().replace("’", "'").replace("–", " - ").replace("—", " - ")
    q = re.sub(r"\b(?:no|nr|number|num)\b\.?\s*of\b|#\s*of\b", " ", q)                        # "no. of major: 6"
    q = re.sub(r"\ba\s+(?:few|couple|lot|number|bunch)\s+of\b(?!\s*\d)|\ba\s+few\b", " several ", q)
    q = re.sub(r"\bhalf a dozen\b", "6", q)
    q = re.sub(r"\ba (?=dozen|hundred|thousand)", "", q)
    q = NUMBER_WORDS.sub(lambda m: words_to_number(m.group()), q)
    q = re.sub(r"(\d+)\s*\(\s*(\d+)\s*\)", lambda m: m[1] if m[1] == m[2] else m[0], q)       # "6 (six)"
    q = re.sub(r"\bsingle\b", "1", q)
    # 0 in words, but not "order no 4512" or "no more than 3"
    q = re.sub(r"\b(?:without|(?:did|do|does|could|can)(?:n't| not) (?:find|have|see))(?:\s+any)?\b|\bneither\b|\bnone\b|\bnil\b"
               r"|\bno\b(?!\s*[.#:]?\s*\d|\s+(?:more|less|fewer|idea))", " 0 ", q)
    q = re.sub(r"\b(critical|major|minor)s\b", r"\1", q)
    q = re.sub(r"\b(crits?|majs?)\b\.?", lambda m: SHORT[m[1]], q)
    if re.search(r"\b(?:critical|major)\b", q):
        q = re.sub(r"\bmins?\b\.?", "minor", q)          # next to other levels "3 min" is not minutes
    level = f"(?:{'|'.join(LEVELS)})"
    q = re.sub(rf"(?<![\d.,])0\s+{level}(?:\s*,\s*{level})*(?:\s+defects?)?\s*,?\s*n?or\s+(?:0\s+)?{level}\b", share_zero, q)
    return q


# ---------- numbers and what stands around them ----------

NUMBER = re.compile(r"(?<![\w.,/#-])\d[\d,.]*k?(?=$|[^\w])|(?<![\w.,/#-])\d+(?=x\b)")
NOT_EXACT_BEFORE = re.compile(r"(?:more than|less than|fewer than|over|under|above|below|at least|at most|up to|about|around|"
                              r"almost|nearly|approximately|approx\.?|maybe|between|out of|minimum|maximum|max|min|[<>≤≥~±])\s*$")
NOT_EXACT_AFTER = re.compile(r"\s*(?:\+|%|percent\b|/|or more\b|or less\b|or so\b|to \d|or \d|- ?\d|out of\b|of \d|"
                             r"(?:mm|cm|m|kg|g|inch|inches|days?|hours?|minutes?|°)\b)")


class Num:
    def __init__(self, m: re.Match, q: str):
        self.start, self.end = m.span()
        text = m.group().rstrip(".,")
        self.end = self.start + len(text)
        before, after = q[:self.start], q[self.end:]
        self.value, exact = None, True
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d+", text):
            self.value = int(text.replace(",", ""))
        elif re.fullmatch(r"\d+(?:\.\d+)?k", text) and float(text[:-1]) * 1000 % 1 == 0:
            self.value = int(float(text[:-1]) * 1000)
        # "2.000" and "10 500" may be thousands. Nobody can tell for certain.
        if self.value is None or re.match(r" \d{3}(?![\d.,])", after) and len(text) <= 3 or \
                len(text) == 3 and re.search(r"(?<![\w.,])\d{1,3} $", before):
            exact = False
        if NOT_EXACT_BEFORE.search(before) or NOT_EXACT_AFTER.match(after) or re.search(r"\d\s*(?:to|or|/)\s*$", before):
            exact = False
        self.exact = exact


def find_numbers(q: str) -> list[Num]:
    return [Num(m, q) for m in NUMBER.finditer(q)]


# ---------- lot size ----------

SAMPLED = r"(?:sampled|inspected|checked|examined|tested|picked|pulled|opened)"


def read_lot(q: str, nums: list[Num]) -> tuple[int | None, bool, set[int]]:
    """(lot size, unclear?, the numbers that are lots or samples and so never defect counts)"""
    strong, weak, loose, used = [], [], [], set()
    for i, n in enumerate(nums):
        before, after = q[:n.start], q[n.end:]
        unit = re.match(rf"[\s-]*{UNITS}\b", after)
        if re.search(rf"\b{SAMPLED}\s+(?:only\s+|a total of\s+)?$|\bsamples?(?:\s+(?:size|of|is|was|were|:|=))*\s*[:=]?\s*$", before) \
                or re.match(rf"\s*(?:{UNITS}\s+)?(?:(?:were|was|are|is)\s+)?(?:{SAMPLED}|samples?)\b", after) \
                and not re.search(rf"\b{LOT}\s+(?:size\s+)?of\s+$", before):         # but "a lot of 900 sampled at level I" is the lot
            used.add(i)                                        # "80 units checked" is the sample
        elif re.search(rf"\b{LOT}\b(?:\s+(?:size|quantity|qty|of|is|was))+\s*[:=]?\s*$", before) \
                or (unit and re.search(rf"\b{LOT}\s+(?:has|had|contains)\s+$", before) and not re.match(rf"\s*{UNITS}\s+(?:with\s+|of\s+)?(?:critical|major|minor)", after)) \
                or re.search(rf"\b{LOT}\s+(?:no\.?\s*|number\s*|#\s*)?\S*\d\S*\s+of\s+$", before) \
                or re.search(r"\b(?:lot|order)\s*(?:size|quantity|qty)\s*[:=]?\s*$", before) \
                or re.match(rf"[\s-]*(?:{UNITS}[\s-]+)?{LOT}\b", after) \
                or (re.search(rf"\b(?:{SAMPLED}|samples?)\s+(?:out of|from|of)\s+(?:a total of\s+)?$", before)):
            strong.append(i)
        elif re.search(rf"\b{LOT}\s*[:=]?\s*$", before):
            (strong if unit else weak).append(i)
        elif unit:
            loose.append(i)
    if strong:
        # "6 pcs major" next to "lot of 600" is a count, so loose numbers stay free here
        candidates = strong
        used.update(weak)
    else:
        candidates = weak + loose
    used.update(candidates)
    if not candidates:
        return None, False, used
    # "600 or 2000 units", "lots 600, 2000". A small number after a comma is more likely a count.
    ranges = any(re.fullmatch(r"\s*(?:to|or|and|,|-|/)\s*", q[n.end:after.start]) and (after.value or 0) >= 50 and i + 1 not in used
                 for i, (n, after) in enumerate(zip(nums, nums[1:])) if i in candidates)
    values = {nums[i].value for i in candidates}
    readable = all(nums[i].exact or _only_out_of(q, nums[i]) for i in candidates)
    if len(values) != 1 or not readable or ranges:
        return None, True, used
    return values.pop(), False, used


def _only_out_of(q: str, n: Num) -> bool:
    """"80 checked out of 2000": the words "out of" make a count unclear, but they point at the lot."""
    return n.value is not None and bool(re.search(r"out of\s*(?:a total of\s*)?$", q[:n.start])) and not NOT_EXACT_AFTER.match(q[n.end:])


# ---------- defect counts ----------

LEVEL = re.compile(r"\b(critical|major|minor)\b")
WORD_BETWEEN = (r"(?!(?:and|or|to|than|out|plus|but|per|in|on|at|have|has|had|with|other|more|another|additional|extra|percent|"
                r"mm|cm|kg|days?|hours?|minutes?|lots?|orders?|critical|major|minor|aql|level|not|0)\b)[a-z-]+")
BEFORE = re.compile(rf"\s*x?\s*(?:(?:pcs|pieces?|units?|defects?|issues?|of (?:them|these|those|which)|were|was|are|is|found|"
                    rf"(?:as|classified|rated|counted)|{WORD_BETWEEN})\s+){{0,2}}")
AFTER = re.compile(r"(?:\s+(?:defects?|issues?|ones?|found|counts?|total|number|qty|were|was|is|are|of))*\s*[:=(-]?\s*")
ONE = re.compile(r"(?:^|[,;:.(+&-]|\b(?:had|has|have|with|found|and|plus|but|only|just|got|see|saw|is there|was there|there is|there was))\s*"
                 r"\b(an?)\s+(?:(?!is|was|or|and)[a-z]+\s+)?(?:critical|major|minor)\b(?!\s+(?:defects?\s+)?(?:\w+\s+)*?on\s+\d)")
AQL_VALUE = r"\d+(?:\.\d+)?"
AQL = re.compile(rf"\baql\b(?:\s*(?:of|for|is|at|=|:|-))*\s*(?:(?:critical|major|minor)(?:\s+defects?)?\s*[:=]?\s*)?{AQL_VALUE}"
                 rf"(?:\s*(?:for\s+)?(?:all\s+)?(?:critical|major|minor)(?:\s+defects?)?)?"
                 rf"(?:\s*(?:,|and|/|&)\s*(?:(?:critical|major|minor)\s+)?(?:\d+\.\d+|0(?=\s+(?:for\s+)?critical))(?:\s*(?:for\s+)?(?:critical|major|minor)(?:\s+defects?)?)?)*"
                 rf"|\b\d+\.\d+\s+aql\b(?:\s+for\s+(?:critical|major|minor)(?:\s+defects?)?)?")
LIMIT_QUESTION = re.compile(r"\b(?:how many|how much|what|which|when|limits?|allowed|maximum|can we|can i|could|accept(?:ance)? number|reject(?:ion)? number)\b")
FOUND = re.compile(r"\b(?:found|had|has|have|with|pass(?:es|ed)?|fail(?:s|ed)?|ok(?:ay)?|ship|accept(?:ed|able)?|reject(?:ed)?)\b")


def misspelled(q: str) -> list[str]:
    """Words that look like a level: "majr", "mayor", "criticle"."""
    return [level for w in re.findall(r"[a-z]{4,9}", q) if w not in LEVELS and w not in ("mirror", "miner", "motor")
            for level in LEVELS if w[0] == level[0] and SequenceMatcher(None, w, level).ratio() >= 0.79]


def pair(options: list[list[int]]) -> list[int] | None:
    """One number for every level, never the same one twice. None if that fails or works in several ways."""
    answers = []

    def go(chosen: list[int]) -> None:
        if len(answers) > 1:
            return
        if len(chosen) == len(options):
            answers.append(chosen)
            return
        for number in options[len(chosen)]:
            if number not in chosen:
                go([*chosen, number])

    go([])
    return answers[0] if len(answers) == 1 else None


def find_counts(question: str) -> tuple[dict[str, int], list[str]]:
    """Defect counts per level, and the levels where the question is unclear."""
    q = normal(question)
    q = AQL.sub(lambda m: " ; ".ljust(len(m.group())), q)          # "AQL 4 for minor" is not a count
    q = re.sub(r"\b(?:the )?(?:critical|major|minor) (?:limits?|aql)\b", " ; ", q)
    # "a critical defect" is 1 after "found" or "with". In "is that a major defect?" it is nothing.
    for m in reversed(list(ONE.finditer(q))):
        q = q[:m.start(1)] + "1" + q[m.end(1):]
    q = re.sub(r"\b(?:is|as|it|that|this|was|be|considered|called|(?<!found )[a-z]+)\s+an?\s+(?:critical|major|minor)\b(?!\s+(?:defects?\s+)?(?:was|were|is)?\s*(?:found|on))",
               lambda m: re.sub(r"critical|major|minor", "", m.group()), q)
    nums = find_numbers(q)
    lots = read_lot(q, nums)[2]
    counts = [(i, n) for i, n in enumerate(nums) if i not in lots]
    mentions = list(LEVEL.finditer(q))
    options = []
    for m in mentions:
        near = [i for i, n in counts if (n.end <= m.start() and BEFORE.fullmatch(q[n.end:m.start()]))
                or (n.start >= m.end() and AFTER.fullmatch(q[m.end():n.start]))]
        options.append(near)
    names = [m.group() for m in mentions]
    doubtful = misspelled(q)
    if not any(options) and (not FOUND.search(q) or LIMIT_QUESTION.search(q)):
        return {}, []                                              # "how many major defects can we accept?"
    chosen = pair(options)
    if chosen is None or len(set(names)) < len(names) or not all(nums[i].exact for i in chosen) or doubtful:
        return {}, list(dict.fromkeys(names + doubtful))
    return {name: nums[i].value for name, i in zip(names, chosen)}, []


def find_lot_size(question: str) -> tuple[int | None, bool]:
    """(lot size, unclear?)"""
    q = AQL.sub(lambda m: " ; ".ljust(len(m.group())), normal(question))
    lot, unclear, _ = read_lot(q, find_numbers(q))
    return lot, unclear
