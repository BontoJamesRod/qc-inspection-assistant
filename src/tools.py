"""Step 1 (upskilling): calculator tools the agent can call.

Why tools? In the piece 9 evaluation the model read the wrong row of
the AQL sample-size table (lot of 600 -> it said 50, correct is 80).
Looking up a table row and comparing numbers is a job for code, not
for a language model. These functions do it exactly.

The numbers come from aql_sampling_guide.pdf, page 2 (General
Inspection Level II, default AQLs: critical 0, major 2.5, minor 4.0).
Lots outside the table are refused, never guessed.
"""
AQL_SOURCE = {"source": "aql_sampling_guide.pdf", "page": 2}

# (lowest lot, highest lot, sample size, (major accept, reject), (minor accept, reject))
LEVEL_II_TABLE = [
    (281, 500, 50, (3, 4), (5, 6)),
    (501, 1200, 80, (5, 6), (7, 8)),
    (1201, 3200, 125, (7, 8), (10, 11)),
    (3201, 10000, 200, (10, 11), (14, 15)),
    (10001, 35000, 315, (14, 15), (21, 22)),
]


class ToolError(ValueError):
    """A tool was called with arguments it can't handle."""


def find_row(lot_size: int) -> tuple:
    if not isinstance(lot_size, int) or isinstance(lot_size, bool):
        raise ToolError(f"lot_size must be a whole number, got {lot_size!r}")
    for row in LEVEL_II_TABLE:
        if row[0] <= lot_size <= row[1]:
            return row
    low, high = LEVEL_II_TABLE[0][0], LEVEL_II_TABLE[-1][1]
    raise ToolError(f"A lot of {lot_size:,} units is outside the AQL guide's table "
                    f"({low:,} to {high:,} units), so the documents don't give a sample size for it.")


def aql_sample_plan(lot_size: int) -> dict:
    """Sample size and accept/reject numbers for a lot (Level II, default AQLs)."""
    low, high, sample, major, minor = find_row(lot_size)
    return {
        "lot_size": lot_size,
        "lot_range": f"{low:,} to {high:,} units",
        "sample_size": sample,
        "critical": {"aql": 0, "accept": 0, "reject": 1},
        "major": {"aql": 2.5, "accept": major[0], "reject": major[1]},
        "minor": {"aql": 4.0, "accept": minor[0], "reject": minor[1]},
    }


def judge_inspection(lot_size: int, critical_found: int, major_found: int, minor_found: int) -> dict:
    """PASS or FAIL for an inspection result, with the reason for each defect level."""
    counts = {"critical": critical_found, "major": major_found, "minor": minor_found}
    for name, n in counts.items():
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ToolError(f"{name}_found must be a whole number of 0 or more, got {n!r}")
    plan = aql_sample_plan(lot_size)
    checks, failed = [], []
    for level in ("critical", "major", "minor"):
        found, reject = counts[level], plan[level]["reject"]
        ok = found < reject
        checks.append(f"{level}: {found} found, reject at {reject} -> {'OK' if ok else 'NOT OK'}")
        if not ok:
            failed.append(level)
    return {
        "lot_size": lot_size,
        "sample_size": plan["sample_size"],
        "result": "FAIL" if failed else "PASS",
        "checks": checks,
        "failed_levels": failed,
    }
