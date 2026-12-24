"""The general ISO 2859-1 / ANSI Z1.4 tables: single sampling, normal inspection.

Used only for what the company's guide doesn't cover. Every number was read from web pages on
2026-12-24, none from memory, and is confirmed by at least two of them:

    [1] https://raw.githubusercontent.com/cran/AQLSchemes/master/R/AAZ14Single.R   (R package; arrows already followed)
    [2] https://raw.githubusercontent.com/Sreenivas-Sadhu-Prabhakara/aql-finished-garment-inspection-logger/main/assets/aql.js
    [3] https://tetrainspection.com/aql-guide/                 (all levels; AQL up to 6.5; arrows shown as blanks)
    [4] https://scanerp.pro/aql/                               (all levels; AQL 0.65 to 4.0)
    [5] https://www.slideshare.net/mluthfan2/table-mil-std105e (letters from MIL-STD-105E, the older US standard)
    [6] https://cleartoload.com/guides/aql-sampling-explained/ (AQL 2.5 and 4.0, with the arrows)
    [7] https://raw.githubusercontent.com/drmcoder/aql-sample-size/main/data/code-letters.json and plans.json

"?" marks a cell where the sources do NOT all agree, so the calculator refuses it. In every one of
them only [7] is different: [7] gives other Level I letters from 281 units up, and in six arrow cells
it gives accept 0 where the others follow the arrow down to accept 1. After checking a cell in the
standard itself, replace its "?" (the others' reading is in the comments).
"""
LEVEL_NAMES = ("S-1", "S-2", "S-3", "S-4", "I", "II", "III")
LAST = 10 ** 12                       # "500,001 and over"

# (lowest lot, highest lot, code letter for each level in LEVEL_NAMES)
CODE_LETTERS = [
    (2, 8,             "A A A A A A B"),
    (9, 15,            "A A A A A B C"),
    (16, 25,           "A A B B B C D"),
    (26, 50,           "A B B C C D E"),
    (51, 90,           "B B C C C E F"),
    (91, 150,          "B B C D D F G"),
    (151, 280,         "B C D E E G H"),
    (281, 500,         "B C D E ? H J"),    # Level I: F, but [7] says E
    (501, 1200,        "C C E F ? J K"),    # G, [7] F
    (1201, 3200,       "C D E G ? K L"),    # H, [7] G
    (3201, 10000,      "C D F G ? L M"),    # J, [7] G
    (10001, 35000,     "C D F H ? M N"),    # K, [7] H
    (35001, 150000,    "D E G J ? N P"),    # L, [7] J
    (150001, 500000,   "D E G J ? P Q"),    # M, [7] K
    (500001, LAST,     "D E H K ? Q R"),    # N, [7] L
]

AQLS = (0.10, 0.15, 0.25, 0.40, 0.65, 1.0, 1.5, 2.5, 4.0, 6.5, 10.0)

# Code letter: (sample size, accept number for each AQL). Reject is always accept + 1.
# v = use the first plan below, ^ = use the first plan above, both with THAT plan's sample size.
# Each "?" here is "v" in the other sources.
PLANS = {   #     0.10 0.15 0.25 0.40 0.65 1.0  1.5  2.5  4.0  6.5  10
    "A": (2,    "v    v    v    v    v    v    v    v    v    0    v"),
    "B": (3,    "v    v    v    v    v    v    v    v    0    ^    v"),
    "C": (5,    "v    v    v    v    v    v    v    0    ^    ?    1"),
    "D": (8,    "v    v    v    v    v    v    0    ^    ?    1    2"),
    "E": (13,   "v    v    v    v    v    0    ^    ?    1    2    3"),
    "F": (20,   "v    v    v    v    0    ^    ?    1    2    3    5"),
    "G": (32,   "v    v    v    0    ^    ?    1    2    3    5    7"),
    "H": (50,   "v    v    0    ^    ?    1    2    3    5    7    10"),
    "J": (80,   "v    0    ^    v    1    2    3    5    7    10   14"),
    "K": (125,  "0    ^    v    1    2    3    5    7    10   14   21"),
    "L": (200,  "^    v    1    2    3    5    7    10   14   21   ^"),
    "M": (315,  "v    1    2    3    5    7    10   14   21   ^    ^"),
    "N": (500,  "1    2    3    5    7    10   14   21   ^    ^    ^"),
    "P": (800,  "2    3    5    7    10   14   21   ^    ^    ^    ^"),
    "Q": (1250, "3    5    7    10   14   21   ^    ^    ^    ^    ^"),
    "R": (2000, "5    7    10   14   21   ^    ^    ^    ^    ^    ^"),
}
ORDER = list(PLANS)


def code_letter(lot_size: int, level: str) -> tuple[int, int, str]:
    """(lowest lot, highest lot, letter). The letter is "?" where the sources disagree."""
    for low, high, letters in CODE_LETTERS:
        if low <= lot_size <= high:
            return low, high, letters.split()[LEVEL_NAMES.index(level)]
    raise ValueError(f"no row for a lot of {lot_size}")


def plan(letter: str, aql: float) -> tuple[int, int] | None:
    """(sample size, accept number) after following the arrows. None where the sources disagree."""
    row, column = ORDER.index(letter), AQLS.index(aql)
    while True:
        size, cells = PLANS[ORDER[row]]
        cell = cells.split()[column]
        if cell == "?":
            return None
        if cell.isdigit():
            return size, int(cell)
        row += 1 if cell == "v" else -1
