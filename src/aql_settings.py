"""Read the inspection level and the AQLs out of a question, with code.

    "level III, AQL 1.5 for major"  ->  level "III", aqls {"major": 1.5}

If a level or an AQL is mentioned but can't be read for certain, it goes into `unclear` and the
calculator asks. It must never quietly use the defaults: a wrong AQL can turn FAIL into PASS.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from question_parser import LEVELS, UNITS
from tools import aql_text

TYPE = r"(?:critical|major|minor)s?\b(?:\s+defects?\b)?"
TYPES = rf"\b{TYPE}(?:\s*(?:,|/|&|and)\s*{TYPE})*"                      # "major and minor"
VALUE = rf"(?<![\w.,])(?:\d+\.\d+|\d{{1,2}},\d{{1,2}}|\d+)(?![\w]|[.,]\d)(?!\s*{UNITS}\b)\s*%?"
DECIMAL = r"(?<![\w.,-])\d+\.\d+(?![\w]|[.,]\d)\s*%?"
IS = r"(?:\s*(?:should be|must be|set to|limits?|values?|levels?|of|is|at|to|=|:|-))*\s*"
SMALL_NUMBER = r"(?:\d{1,2}(?:[.,]\d+)?(?![\d.,]*\d|\w)|(?:zero|one|two|three|four|five|six|ten|point|half)\b)"

ROMAN_OR_DIGIT = r"(?:iii|ii|i|one|two|three|[1-3](?![.,]?\d))"
SPECIAL = r"s\s*-?\s*[1-4]"
SAME_LEVEL = {"1": "I", "2": "II", "3": "III", "one": "I", "two": "II", "three": "III"}
# "level I need", "level I found": here "I" is probably the person
PERSON = r"\s+(?:should|need|must|have|had|has|can|am|use|used|want|do|did|found|find|check|will|would|sample|take)\b"
LEVEL_WORD = r"\b(?:inspection\s+)?level\s*(?:of|is|to|=|:|-)?\s*"
LEVEL_PATTERNS = [
    (rf"\bspecial\s+{LEVEL_WORD}(?:s\s*-?\s*)?([1-4])\b", "S-"),
    (rf"{LEVEL_WORD}({SPECIAL})\b", ""),
    (rf"\b({SPECIAL})\s+(?:inspection\s+)?level\b", ""),
    (r"\b(s-[1-4])\b", ""),
    (rf"(?:\bgeneral\s+)?{LEVEL_WORD}({ROMAN_OR_DIGIT})\b(?!(?<=i){PERSON})", ""),
    (r"\bg\s*\.?\s*i?\s*\.?\s*l\s*[-:]?\s*(iii|ii|i|[1-3])\b", ""),     # "GIL III", "GL3"
    (r"\bg-?(iii|ii|i)\b", ""),                                         # "GIII"
    (r"\b(iii|ii|first|second|third)\s+(?:inspection\s+)?level\b", ""),
]
SAME_LEVEL |= {"first": "I", "second": "II", "third": "III"}
UNREAD_LEVEL = (rf"\bl-?(?:iii|ii|[1-3])\b|(?<!default )(?<!standard )(?<!usual )(?<!what )(?<!which )\binspection\s+level\b"
                rf"(?:\s+(?:is\s+)?\w+)?|\b(?:g\s*i?\s*l\b|(?:special|general|higher|lower|stricter|normal)\s+(?:inspection\s+)?level)|"
                r"\b(?:inspection\s+)?level\W{0,3}(?:[ivx]+|\d+|zero|one|two|three|four|five|six|high|low|s)\b"
                rf"(?:{PERSON})?")
SECOND_LEVEL = rf"\s*(?:,|/|and|or|to|vs)\s*(?:level\s*)?(?:iii|ii|{SPECIAL}|[1-3](?!\s*(?:critical|major|minor|defect|\d|[.,]\d)))\b"
OTHER_PLAN = (r"\b(?:tightened|tighter|reduced)\b(?:\s+(?:inspection|sampling|plan))*|"
              r"\b(?:double|multiple|sequential|skip-lot)[\s-]+(?:sampling|inspection|sample|plan)s?\b")


@dataclass
class Settings:
    level: str | None = None
    aqls: dict[str, float] = field(default_factory=dict)
    unclear: dict[str, str] = field(default_factory=dict)       # "plan" / "level" / "aql": the words we couldn't use
    rest: str = ""                                              # the question without these words, for the counts

    def __bool__(self) -> bool:
        return bool(self.level or self.aqls or self.unclear)

    def text(self) -> str:
        """The same settings in words, to put into a follow-up question."""
        parts = [f"inspection level {self.level}"] if self.level else []
        parts += [f"AQL {aql_text(self.aqls[name])} for {name}" for name in LEVELS if name in self.aqls]
        parts += list(self.unclear.values())
        return " at " + ", ".join(parts) if parts else ""

    def updated(self, new: "Settings") -> "Settings":
        """These settings with the changes from a follow-up question."""
        unclear = dict(self.unclear)
        if new.level:
            unclear.pop("level", None)
        if new.aqls:
            unclear.pop("aql", None)
        return Settings(None if "level" in new.unclear else new.level or self.level,
                        {**self.aqls, **new.aqls}, {**unclear, **new.unclear})


def names_in(text: str) -> list[str]:
    return [name for name in LEVELS if name in text]


def number(text: str) -> float:
    return float(text.strip(" %").replace(",", "."))


def read_level(q: str, result: Settings) -> str:
    found = set()
    for pattern, prefix in LEVEL_PATTERNS:
        while m := re.search(pattern, q):
            name = re.sub(r"[\s-]", "", m.group(1))
            level = prefix + name if prefix else f"S-{name[1]}" if name[0] == "s" and name[1:].isdigit() \
                else SAME_LEVEL.get(name, name.upper())
            second = re.match(SECOND_LEVEL, q[m.end():])
            digit_then_type = m.group(1)[-1] not in "i" and re.match(r"\s+(?:critical|major|minor)", q[m.end():])
            if second or (digit_then_type and not name.startswith("s")):     # "level 3 major": is 3 the level or a count?
                end = m.end() + (second or digit_then_type).end()
                result.unclear["level"] = q[m.start():end].strip()
                found.add(level)
                q = q[:m.start()] + " , " + q[end:]
                continue
            found.add(level)
            q = q[:m.start()] + " , " + q[m.end():]
    if len(found) > 1:
        result.unclear["level"] = "level " + " and level ".join(sorted(found))
    elif m := re.search(UNREAD_LEVEL, q):
        result.unclear.setdefault("level", m.group())
    if found and "level" not in result.unclear:
        result.level = found.pop()
    return q


def read_aqls(q: str, result: Settings) -> str:
    found: dict[str, set] = {}
    loose: list[str] = []                                       # an AQL without a defect type

    def bind(types: str, value: str) -> None:
        for name in names_in(types):
            found.setdefault(name, set()).add(number(value))

    def aql_then_type(m: re.Match) -> str:                      # "major AQL 1.5", "AQL 1.5 for major"
        before, value, link, after = m.group(1), m.group(2), m.group(3), m.group(4)
        if before and after and names_in(before) != names_in(after):
            loose.append(value)                                 # "major AQL 1.5 minor": which one?
        elif before or after:
            bind(after or before, value)
        else:
            loose.append(value)
        return " , "

    # A type right after a number is a count: in "3 major at AQL 1.5" the AQL has no type.
    not_a_count = r"(?<!\d )(?<!\d)(?<!\bno )(?<!\bone )(?<!\btwo )(?<!\bthree )"
    q = re.sub(rf"\baql\s*(?:for\s+)?({TYPES}){IS}({VALUE})", lambda m: bind(m.group(1), m.group(2)) or " , ", q)
    q = re.sub(rf"(?:{not_a_count}({TYPES}){IS})?\baql{IS}({VALUE})(?:\s*(for|on)?\s*(?:the\s+)?({TYPES}))?",
               aql_then_type, q)
    q = re.sub(rf"(?:{not_a_count}({TYPES}){IS})?((?<![\w.,-])\d{{1,2}}(?:[.,]\d{{1,2}})?\s*%?)\s*aql\b"
               rf"(?:\s*(for|on)?\s*(?:the\s+)?({TYPES}))?", aql_then_type, q)
    # A number with a decimal point is never a count: "and 6.5 minor", "minor 4.0"
    q = re.sub(rf"({DECIMAL})\s*(?:for\s+|on\s+)?(?:the\s+)?({TYPES})", lambda m: bind(m.group(2), m.group(1)) or " , ", q)
    q = re.sub(rf"({TYPES}){IS}({DECIMAL})", lambda m: bind(m.group(1), m.group(2)) or " , ", q)

    if found or loose or "aql" in q:
        loose += re.findall(DECIMAL, q)
        q = re.sub(DECIMAL, " , ", q)
        # "AQL 2.5 major, 4 minor": 4 can be an AQL or a count
        m = re.search(rf",\s*(?:,|and|&|/|\s)*(?:(1|4|10|15)\s+({TYPES})|({TYPES})\s+(1|4|10|15)\b)", q) if found else None
        if m and not set(names_in(m.group())) & set(found) and not re.search(r"\b(?:found|had|with|defects?)\b", q):
            loose.append(m.group(1) or m.group(4))
    leftover = re.search(rf"\baql\b(?:(?!\b(?:lot|order|shipment|batch|with|found|major|minor|critical)\b)[^,.?!\d])"
                         rf"{{0,25}}?\b{SMALL_NUMBER}|\b(?:strict\w*|tight\w*|different|higher|lower)\s+aql\b", q)
    if any(len(values) > 1 for values in found.values()):
        loose += [aql_text(v) for v in sorted(set().union(*found.values()))]
        found = {}
    if loose:
        result.unclear["aql"] = "AQL " + "/".join(dict.fromkeys(v.strip(" %").replace(",", ".") for v in loose))
    elif leftover:
        result.unclear["aql"] = leftover.group()
    result.aqls = {name: values.pop() for name, values in found.items()}
    return q


def plain(question: str) -> str:
    """Lower case, with the different ways to write "AQL" and "level" made the same."""
    q = unicodedata.normalize("NFKC", question).lower()                 # the single character "Ⅲ" becomes "iii"
    q = re.sub("[\u2010-\u2015]", "-", q)                               # long dashes
    q = re.sub(r"\baccept(?:ance|able) quality (?:limit|level)s?\b", "aql", q)
    q = re.sub(r"\baql(?=\d)", "aql ", q)
    q = re.sub(r"\baql\s+levels?\b", "aql", q)                         # "AQL level 1.5" is not an inspection level
    q = re.sub(r"\b(?:lvl|lev)\b\.?", "level", q)
    q = re.sub(rf"\((\s*{TYPES}\s*)\)", r"\1", q)                      # "AQL 1.5 (major)"
    return " ".join(q.split())


def read_settings(question: str) -> Settings:
    result = Settings()
    q = plain(question)
    if m := re.search(OTHER_PLAN, q):
        result.unclear["plan"] = m.group()
        q = re.sub(OTHER_PLAN, " , ", q)
    result.rest = " ".join(read_aqls(read_level(q, result), result).split())
    return result


def bind_loose_aql(old: Settings, reply: str) -> Settings | None:
    """The user answers "for major" after we asked which defects AQL 1.5 is for."""
    m = re.fullmatch(r"AQL (\d+(?:\.\d+)?)", old.unclear.get("aql", ""))
    if m and re.fullmatch(rf"\W*(?:(?:it'?s|it is|for|the|only|both)\s+)*({TYPES})\W*", reply.lower().strip()):
        return Settings(aqls={name: float(m.group(1)) for name in names_in(reply.lower())})
    return None
