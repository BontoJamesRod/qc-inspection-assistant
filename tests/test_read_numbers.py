"""Reading lot sizes and defect counts. A wrong number can turn FAIL into PASS, so "ask" is always fine
where it is written, but a wrong number never is. No model, runs at once:
    python tests/test_read_numbers.py
"""
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from read_numbers import find_counts, find_lot_size  # noqa: E402

ASK = "ask"
C, J, N = "critical", "major", "minor"
COUNTS = [   # question, expected counts (ASK = must be unclear)
    ("A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?", {C: 0, J: 6, N: 11}),
    ("Lot of 600: 1x critical, 3 major. Pass?", {C: 1, J: 3}),
    ("Lot of 600, 3 major, 1 defect is critical. Pass?", {C: 1, J: 3}),
    ("Lot of 600 has 2 majors and 1 crit. Pass?", {C: 1, J: 2}),
    ("Lot of 600, critical defects (1), minor 2. pass?", {C: 1, N: 2}),
    ("Lot of 600, critical - 1, major - 3, 2 minor. Pass?", {C: 1, J: 3, N: 2}),
    ("Lot of 600, critical count 1, minor 2. pass?", {C: 1, N: 2}),
    ("Lot of 600, major defects total 6, minor 2. pass?", {J: 6, N: 2}),
    ("Lot of 600, minor: 2, major: six. Pass?", {J: 6, N: 2}),
    ("Lot of 600 with 6 (six) major, 2 minor. pass?", {J: 6, N: 2}),
    ("Lot of 600: 3 minor, 7 maj. Pass?", {J: 7, N: 3}),
    ("Lot of 600, 8 defects (2 minor, 6 of them major). Pass?", {J: 6, N: 2}),
    ("Lot of 600, twenty-one major. Pass?", {J: 21}),
    ("Lot of 600, twenty one major. Pass?", {J: 21}),
    ("Lot of 600, one hundred major. Pass?", {J: 100}),
    ("Lot of 600, a dozen major. Pass?", {J: 12}),
    ("Lot of 600, thirteen minor defects and 1 major. Pass?", {N: 13, J: 1}),
    ("Lot of 600: critical zero major six minor three", {C: 0, J: 6, N: 3}),
    ("600 pcs major 6 minor 3 ok?", {J: 6, N: 3}),
    ("lot 600 6 major pass?", {J: 6}),
    ("The 600 unit lot had 6 majors", {J: 6}),
    ("Our 2,000 pcs order had 1 critical and 3 minor", {C: 1, N: 3}),
    ("Lot of 600 no major defects but one critical. Pass?", {J: 0, C: 1}),
    ("Lot of 600, no critical or major, 7 minor. Pass?", {C: 0, J: 0, N: 7}),
    ("Lot of 600 without any critical defects, 4 major. Pass?", {C: 0, J: 4}),
    ("We didn't find any critical, 4 major in a lot of 600. Pass?", {C: 0, J: 4}),
    ("Lot of 600 and we found a critical defect. Pass?", {C: 1}),
    ("lot of 600, minor 15 major 2", {N: 15, J: 2}),
    ("lot of 600, no. of major 6", {J: 6}),
    ("Order 4512: 600 units, 9 major. Pass?", {J: 9}),
    ("AQL 2.5 for major, 6 major found in a lot of 600", {J: 6}),
    ("Lot of 600 at AQL 4.0, 6 minor. Pass?", {N: 6}),
    ("For a lot of 900 units, how many major defects can we accept?", {}),
    ("For a lot of 3,000 units, at how many minor defects do we reject?", {}),
    ("Is a hole a major defect?", {}),
    ("What is a major defect?", {}),
    ("Lot of 600, critical defect found, 2 major. Pass?", ASK),
    ("Lot of 600, 3 major, broken needle (critical). Pass?", ASK),
    ("Lot of 600: 3 minor, 6 majr. Pass?", ASK),
    ("Lot of 600: 3 minor, 6 mayor. Pass?", ASK),
    ("Lot of 600 with several major defects and 3 minor, pass?", ASK),
    ("Lot of 600 with a few major defects and 3 minor, pass?", ASK),
    ("Lot of 600, critical, major, minor: 1, 3, 2. Pass?", ASK),
    ("Lot of 600, critical/major/minor 0/6/3. Pass?", ASK),
    ("Lot of 600, line 1 had 5 major, line 2 had 5 major. Pass?", ASK),
    ("Lot of 600, more than 5 major. Pass?", ASK),
    ("Lot of 600, at least 5 major. Pass?", ASK),
    ("Lot of 600, less than 6 major. Pass?", ASK),
    ("Lot of 600, a major defect was found on 7 units. Pass?", ASK),
    ("Lot of 600, 7 out of 80 major. Pass?", ASK),
    ("Lot of 600, 7/80 major. Pass?", ASK),
    ("Lot of 600, 5 or 6 major. Pass?", ASK),
    ("Lot of 600, 5-6 major. Pass?", ASK),
    ("Lot of 600, 5% major. Pass?", ASK),
    ("Lot of 600, 6 shirts have major defects. Pass?", ASK),
]
LOTS = [
    ("And for a lot of 900 sampled at level I, does it pass?", 900), ("A lot of 900 units inspected, 3 major", 900),
    ("In the lot 80 were checked, 3 major", None),
    ("The lot had 6 major defects", None), ("The 600 unit lot had 6 majors", 600), ("The lot has 600 units", 600),
    ("Lot of 600 with 6 major", 600), ("lot size: 2,000", 2000), ("a 2k lot", 2000), ("An order of 1.2k units", 1200),
    ("80 units from a lot of 600", 600), ("Lot of 600, 80 units checked, 6 major", 600),
    ("We have 15,000 units. What is the sample size?", 15000), ("order no 4512, 600 units", 600),
    ("Batch 2024 of 600 units with 6 major. pass?", 600), ("500 units checked out of 5000, 4 major found", 5000),
    ("How many shirts do I check from an order of 2000?", 2000), ("Order 2000 shirts, how many to sample?", 2000),
    ("Order 4512: 600 units, 9 major. Pass?", ASK), ("Lot 1234, 600 units, 6 major. Pass?", ASK),
    ("How many to sample for 10 500 units?", ASK), ("How many to sample for 1 600 pcs?", ASK),
    ("Sample for a lot of 500 to 1200 units?", ASK), ("Sample for a lot of 600 or 2000 units?", ASK),
    ("Lot of 2.000, how many to sample?", ASK), ("A lot of 600 and a lot of 900", ASK), ("A lot of about 600", None),
    ("We sampled 315 units and found 6 major. Pass?", None), ("Sample size 315 units, 12 major. Pass?", None),
    ("What is AQL 2.5?", None), ("6 major and 11 minor, does it pass?", None),
]

passed = failed = 0


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    if not condition:
        print(f"FAIL  {name}")


for q, want in COUNTS:
    got, unclear = find_counts(q)
    check(f"{q}  wanted {want}, got {got} {unclear}", bool(unclear) if want == ASK else (got == want and not unclear))
for q, want in LOTS:
    got = find_lot_size(q)
    check(f"{q}  wanted {want}, got {got}", got == ((None, True) if want == ASK else (want, False)))

# Thousands of ways to write the same thing: always right, or a question back. Never another number.
WORDS = {0: "zero", 1: "one", 6: "six", 13: "thirteen", 21: "twenty-one"}
lots = ["lot of 600", "Lot size 600", "600 pcs", "order of 600 units", "Lot 600", "a 600-unit lot"]
styles = ["{n} {l}", "{l} {n}", "{l}: {n}", "{n} {l} defects", "{l} defects: {n}", "{n}x {l}", "{l} = {n}", "{n} {l}s", "{l} - {n}",
          "{n} were {l}", "{l} ({n})", "{n} pcs {l}"]
joins = [", ", " and ", "; ", " ", " / ", ", and ", "\n"]
wrong = asked = total = 0
for lot, a, b, j in itertools.product(lots, styles, styles, joins):
    for (c1, x), (c2, y) in (((C, 1), (J, 6)), ((J, 13), (N, 0)), ((N, 6), (C, 21))):
        for word in (str, lambda n: WORDS[n]):
            q = f"{lot}{', ' if j != ' ' else ' '}{a.format(n=word(x), l=c1)}{j}{b.format(n=word(y), l=c2)}. Does it pass?"
            got, unclear = find_counts(q)
            size, lot_unclear = find_lot_size(q)
            total += 1
            bad = (not unclear and got != {c1: x, c2: y}) or (size != 600 and not lot_unclear)
            asked += not bad and bool(unclear or lot_unclear)
            wrong += bad
            if bad and wrong <= 8:
                print("WRONG", repr(q), got, unclear, size, lot_unclear)
print(f"{total} generated sentences: {total - wrong - asked} read right, {asked} asked back, {wrong} wrong")
check("no generated sentence is read wrong", wrong == 0)
check("most of them are understood", asked < 0.25 * total)
print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
