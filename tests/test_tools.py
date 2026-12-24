"""Tests for the AQL calculator tools. Offline and instant:
    python tests/test_tools.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aql_table import AQLS, CODE_LETTERS, LAST, LEVEL_NAMES, ORDER, PLANS, plan as table_plan  # noqa: E402
from tools import LEVEL_II_TABLE, ToolError, aql_sample_plan, judge_inspection  # noqa: E402

passed = failed = 0


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += condition
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def raises(fn, *args) -> bool:
    try:
        fn(*args)
    except ToolError:
        return True
    return False


# Sample sizes, including every table boundary
for lot, sample in [(281, 50), (500, 50), (501, 80), (600, 80), (1200, 80), (1201, 125),
                    (2000, 125), (3200, 125), (3201, 200), (10000, 200), (10001, 315), (35000, 315)]:
    check(f"lot {lot} -> sample {sample}", aql_sample_plan(lot)["sample_size"] == sample)

plan = aql_sample_plan(2000)
check("lot 2000 major accept 7 / reject 8", (plan["major"]["accept"], plan["major"]["reject"]) == (7, 8))
check("lot 2000 minor accept 10 / reject 11", (plan["minor"]["accept"], plan["minor"]["reject"]) == (10, 11))

# Bad input: refuse, never guess
check("a lot of 1 is refused (the table starts at 2)", raises(aql_sample_plan, 1))
check("an unknown level is refused", raises(aql_sample_plan, 600, "IV"))
check("an AQL that isn't in the table is refused", raises(aql_sample_plan, 600, "II", {"major": 3.0}))
check("AQL 0 is only for critical defects", raises(aql_sample_plan, 600, "II", {"major": 0.0}))
check("lot '600' as text is refused", raises(aql_sample_plan, "600"))
check("negative defect count is refused", raises(judge_inspection, 2000, 0, -1, 0))

# The worked example from the AQL guide, page 3
r = judge_inspection(2000, 0, 6, 11)
check("guide example (0/6/11) -> FAIL on minor", r["result"] == "FAIL" and r["failed_levels"] == ["minor"])
check("one fewer minor (0/6/10) -> PASS", judge_inspection(2000, 0, 6, 10)["result"] == "PASS")
check("any critical defect -> FAIL", judge_inspection(2000, 1, 0, 0)["failed_levels"] == ["critical"])
check("major at reject number (8) -> FAIL", judge_inspection(2000, 0, 8, 0)["failed_levels"] == ["major"])



# ---------- the general ISO 2859-1 table ----------

def numbers(lot: int, name: str, level: str = "II", **aqls) -> tuple:
    p = aql_sample_plan(lot, level, aqls)
    return p[name]["sample_size"], p[name]["accept"], p[name]["reject"]


# The company's guide and the standard must give the same numbers, and the guide is the one used
for low, high, sample, major, minor in LEVEL_II_TABLE:
    for lot in (low, high):
        p = aql_sample_plan(lot)
        check(f"lot {lot}: answered from the guide", p["from_guide"] and p["sample_size"] == sample)
        same = aql_sample_plan(lot, "II", {"critical": 0.65} if low > 500 else {"critical": 1.0})
        check(f"lot {lot}: the standard agrees with the guide", not same["from_guide"] and
              same["major"] == {"aql": 2.5, "sample_size": sample, "accept": major[0], "reject": major[1]} and
              same["minor"] == {"aql": 4.0, "sample_size": sample, "accept": minor[0], "reject": minor[1]})
check("lot 280 and 35,001 are not from the guide",
      not aql_sample_plan(280)["from_guide"] and not aql_sample_plan(35001)["from_guide"])

# The whole table against a second source, copied separately: the R package AQLSchemes, where the
# arrows are already followed. One "sample accept" pair for each code letter A to R.
SECOND_SOURCE = {
    0.10: [(125, 0)] * 11 + [(500, 1), (500, 1), (800, 2), (1250, 3), (2000, 5)],
    0.15: [(80, 0)] * 10 + [(315, 1), (315, 1), (500, 2), (800, 3), (1250, 5), (2000, 7)],
    0.25: [(50, 0)] * 9 + [(200, 1), (200, 1), (315, 2), (500, 3), (800, 5), (1250, 7), (2000, 10)],
    0.40: [(32, 0)] * 8 + [(125, 1), (125, 1), (200, 2), (315, 3), (500, 5), (800, 7), (1250, 10), (2000, 14)],
    0.65: [(20, 0)] * 7 + [(80, 1), (80, 1), (125, 2), (200, 3), (315, 5), (500, 7), (800, 10), (1250, 14), (2000, 21)],
    1.0: [(13, 0)] * 6 + [(50, 1), (50, 1), (80, 2), (125, 3), (200, 5), (315, 7), (500, 10), (800, 14)] + [(1250, 21)] * 2,
    1.5: [(8, 0)] * 5 + [(32, 1), (32, 1), (50, 2), (80, 3), (125, 5), (200, 7), (315, 10), (500, 14)] + [(800, 21)] * 3,
    2.5: [(5, 0)] * 4 + [(20, 1), (20, 1), (32, 2), (50, 3), (80, 5), (125, 7), (200, 10), (315, 14)] + [(500, 21)] * 4,
    4.0: [(3, 0)] * 3 + [(13, 1), (13, 1), (20, 2), (32, 3), (50, 5), (80, 7), (125, 10), (200, 14)] + [(315, 21)] * 5,
    6.5: [(2, 0)] * 2 + [(8, 1), (8, 1), (13, 2), (20, 3), (32, 5), (50, 7), (80, 10), (125, 14)] + [(200, 21)] * 6,
    10.0: [(5, 1)] * 3 + [(8, 2), (13, 3), (20, 5), (32, 7), (50, 10), (80, 14)] + [(125, 21)] * 7,
}
check("the second source covers every AQL", tuple(SECOND_SOURCE) == AQLS)
for aql, cells in SECOND_SOURCE.items():
    wrong = [letter for letter, cell in zip(ORDER, cells, strict=True)
             if table_plan(letter, aql) != cell]
    check(f"AQL {aql}: every cell matches the second source", not wrong)

# Structure: sizes and accept numbers only go up, and lot ranges have no holes
sizes = [size for size, _ in PLANS.values()]
check("sample sizes go up", sizes == sorted(set(sizes)) and len(sizes) == 16)
check("every row has every AQL", all(len(cells.split()) == len(AQLS) for _, cells in PLANS.values()))
check("lot ranges follow each other", CODE_LETTERS[0][0] == 2 and CODE_LETTERS[-1][1] == LAST and
      all(a[1] + 1 == b[0] for a, b in zip(CODE_LETTERS, CODE_LETTERS[1:])))
rows = [letters.split() for _, _, letters in CODE_LETTERS]
for i, level in enumerate(LEVEL_NAMES):
    letters = [ORDER.index(row[i]) for row in rows if row[i] != "?"]
    check(f"level {level}: letters never go down for bigger lots", letters == sorted(letters))
check("higher levels never have a smaller letter", all(
    [ORDER.index(x) for x in row if x != "?"] == sorted(ORDER.index(x) for x in row if x != "?") for row in rows))
for column, aql in enumerate(AQLS):
    accepts = [int(c) for c in (cells.split()[column] for _, cells in PLANS.values()) if c.isdigit()]
    check(f"AQL {aql}: accept numbers go up with the sample", accepts == sorted(set(accepts)))
for lot in (2, 8, 9, 280, 281, 35001, 500000, 500001, 3_000_000):
    for level in LEVEL_NAMES:
        for aql in AQLS:
            try:
                p = aql_sample_plan(lot, level, {"critical": aql, "major": aql, "minor": aql})
            except ToolError:
                continue
            if any(p[n]["reject"] != p[n]["accept"] + 1 or p[n]["sample_size"] > lot for n in ("critical", "major", "minor")):
                check(f"lot {lot}, level {level}, AQL {aql}: reject = accept + 1, sample not above the lot", False)

# Arrows: the sample size changes too
check("arrow up: lot 40, major 2.5 -> letter D uses plan C (5, 0/1)", numbers(40, "major", minor=6.5) == (5, 0, 1))
check("arrow down: lot 20, major 1.5 -> letter C uses plan D (8, 0/1)", numbers(20, "major", major=1.5) == (8, 0, 1))
check("arrow up at the bottom: lot 200,000, major 2.5 -> 500, 21/22", numbers(200000, "major") == (500, 21, 22))
check("the same lot, minor 4.0 -> 315, 21/22", numbers(200000, "minor") == (315, 21, 22))
check("critical AQL 0 is checked on the biggest sample", numbers(200000, "critical") == (500, 0, 1))

# Lot size boundaries outside the guide
for lot, want in [(150, 20), (151, 32), (280, 32), (35001, 500), (150000, 500), (150001, 500), (900000, 500)]:
    check(f"lot {lot}: major sample {want}", numbers(lot, "major")[0] == want)
check("level III, lot 2,000 -> 200, major 10/11", numbers(2000, "major", "III") == (200, 10, 11))
check("level S-2, lot 2,000 at AQL 4.0 -> letter D uses plan E (13, 1/2)", numbers(2000, "minor", "S-2") == (13, 1, 2))
check("level S-4, lot 2,000 -> 32, major 2/3", numbers(2000, "major", "S-4") == (32, 2, 3))

# A sample as big as the lot: check every unit
check("lot 4: check all 4", numbers(4, "major") == (4, 0, 1))
check("lot 5: check all 5", numbers(5, "major") == (5, 0, 1))
check("lot 6: sample 5", numbers(6, "major") == (5, 0, 1))

# One web source differs in 15 cells (see aql_table.py). The tables are regular, which shows who is right.
def cell(row: int, column: int) -> str:
    return PLANS[ORDER[row]][1].split()[column]


shifted = [(ORDER[r], AQLS[c]) for r in range(len(ORDER) - 1) for c in range(1, len(AQLS))
           if cell(r, c) != cell(r + 1, c - 1) and not (r == 0 and cell(1, c - 1) == "^")]      # nothing is above row A
check(f"every row is the row above moved one step to the left {shifted}", not shifted)
check("from 51 units up, Level I is two letters before Level II",
      all(ORDER.index(row[4]) == ORDER.index(row[5]) - 2 for row in rows[4:]))
for lot, level, name, want in [(60, "II", "major", (20, 1, 2)), (30, "II", "minor", (13, 1, 2)), (400, "I", "major", (20, 1, 2)),
                               (2000, "I", "major", (50, 3, 4)), (200, "I", "major", (20, 1, 2)), (600000, "I", "major", (500, 21, 22))]:
    check(f"lot {lot}, level {level}, {name} -> {want}", numbers(lot, name, level) == want)

check("standard table: 2 major in lot 200 -> PASS", judge_inspection(200, 0, 2, 0)["result"] == "PASS")
check("standard table: 3 major in lot 200 -> FAIL", judge_inspection(200, 0, 3, 0)["failed_levels"] == ["major"])
check("AQL 1.5 is stricter: 6 major in lot 2,000 -> FAIL",
      judge_inspection(2000, 0, 6, 0, "II", {"major": 1.5})["failed_levels"] == ["major"])

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
