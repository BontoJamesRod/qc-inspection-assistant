"""Tests for the AQL calculator tools. Offline and instant:
    python tests/test_tools.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tools import ToolError, aql_sample_plan, judge_inspection  # noqa: E402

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

# Outside the table or bad input: refuse, never guess
check("lot 100 is refused (below table)", raises(aql_sample_plan, 100))
check("lot 50,000 is refused (above table)", raises(aql_sample_plan, 50000))
check("lot '600' as text is refused", raises(aql_sample_plan, "600"))
check("negative defect count is refused", raises(judge_inspection, 2000, 0, -1, 0))

# The worked example from the AQL guide, page 3
r = judge_inspection(2000, 0, 6, 11)
check("guide example (0/6/11) -> FAIL on minor", r["result"] == "FAIL" and r["failed_levels"] == ["minor"])
check("one fewer minor (0/6/10) -> PASS", judge_inspection(2000, 0, 6, 10)["result"] == "PASS")
check("any critical defect -> FAIL", judge_inspection(2000, 1, 0, 0)["failed_levels"] == ["critical"])
check("major at reject number (8) -> FAIL", judge_inspection(2000, 0, 8, 0)["failed_levels"] == ["major"])

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
