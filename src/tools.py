"""Step 1 (upskilling): calculator tools the agent can call.

Why tools? In the piece 9 evaluation the model read the wrong row of
the AQL sample-size table (lot of 600 -> it said 50, correct is 80).
Looking up a table row and comparing numbers is a job for code, not
for a language model. These functions do it exactly.

Two tables:
    the company's guide     aql_sampling_guide.pdf, page 2: Level II, AQL 0 / 2.5 / 4.0,
                            lots of 281 to 35,000. Always used when it covers the question.
    the general standard    aql_table.py: other lot sizes, levels and AQLs.
Anything in neither table is refused, never guessed.
"""
from aql_table import AQLS, LEVEL_NAMES, code_letter, plan

AQL_SOURCE = {"source": "aql_sampling_guide.pdf", "page": 2}
DEFAULT_LEVEL = "II"
DEFAULT_AQLS = {"critical": 0.0, "major": 2.5, "minor": 4.0}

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


def lot_range(low: int, high: int) -> str:
    return f"{low:,} to {high:,} units" if high < 10 ** 9 else f"{low:,} units and over"


def aql_text(value: float) -> str:
    """The way the tables write it: 0, 0.40, 1.0, 2.5, 10."""
    if value in (0, 10):
        return f"{value:g}"
    return f"{value:.2f}" if value < 1 else f"{value:.2f}".removesuffix("0")


def guide_plan(lot_size: int) -> dict | None:
    """The plan from the company's guide, or None when the lot is outside its table."""
    for low, high, sample, major, minor in LEVEL_II_TABLE:
        if low <= lot_size <= high:
            return {
                "lot_range": lot_range(low, high),
                "critical": {"aql": 0, "sample_size": sample, "accept": 0, "reject": 1},
                "major": {"aql": 2.5, "sample_size": sample, "accept": major[0], "reject": major[1]},
                "minor": {"aql": 4.0, "sample_size": sample, "accept": minor[0], "reject": minor[1]},
            }
    return None


def standard_plan(lot_size: int, level: str, aqls: dict) -> dict:
    """The plan from the general table. Each defect type can have its own sample size."""
    low, high, letter = code_letter(lot_size, level)
    result = {"lot_range": lot_range(low, high)}
    for name, aql in aqls.items():
        if name == "critical" and aql == 0:
            continue                                  # no table needed: nothing is accepted
        if aql not in AQLS:
            raise ToolError(f"My table has no AQL {aql_text(aql)} for {name} defects. "
                            f"It covers AQL {', '.join(aql_text(a) for a in AQLS)}, and AQL 0 for critical defects only.")
        sample, accept = plan(letter, aql)            # a sample as big as the lot means: check every unit
        result[name] = {"aql": aql, "sample_size": min(sample, lot_size), "accept": accept, "reject": accept + 1}
    if aqls["critical"] == 0:
        biggest = max(result[name]["sample_size"] for name in ("major", "minor"))
        result["critical"] = {"aql": 0, "sample_size": biggest, "accept": 0, "reject": 1}
    return result


def aql_sample_plan(lot_size: int, level: str = DEFAULT_LEVEL, aqls: dict | None = None) -> dict:
    """Sample size and accept/reject numbers for a lot. An AQL that isn't given is the guide's default."""
    if not isinstance(lot_size, int) or isinstance(lot_size, bool):
        raise ToolError(f"lot_size must be a whole number, got {lot_size!r}")
    if lot_size < 2:
        raise ToolError(f"A lot of {lot_size:,} is too small for the AQL table. It starts at 2 units.")
    if level not in LEVEL_NAMES:
        raise ToolError(f"I don't know inspection level {level}. The levels are {', '.join(LEVEL_NAMES)}.")
    aqls = {**DEFAULT_AQLS, **(aqls or {})}
    from_guide = guide_plan(lot_size) if (level, aqls) == (DEFAULT_LEVEL, DEFAULT_AQLS) else None
    found = from_guide or standard_plan(lot_size, level, aqls)
    return {"lot_size": lot_size, "level": level, "from_guide": from_guide is not None,
            "sample_size": max(found[name]["sample_size"] for name in DEFAULT_AQLS), **found}


def limits_source(plan: dict) -> str:
    """Where the limits of a plan come from, for the page and the report."""
    kind = "Special" if plan["level"].startswith("S") else "General"
    table = (f"{AQL_SOURCE['source']}, page {AQL_SOURCE['page']}" if plan["from_guide"] else
             "the general ISO 2859-1 / ANSI Z1.4 table (single sampling, normal inspection), not the company's guide")
    return f"{table} ({kind} Inspection Level {plan['level']}, lots of {plan['lot_range']})"


def limits_note(from_guide: bool) -> list[str]:
    return [] if from_guide else ["These limits come from a general AQL table, not from your company's guide. "
                                  "Check them against your own standard before you decide."]


def level_rows(plan: dict, found: dict | None = None) -> list[dict]:
    """One row per defect level, for the page and the report: limits, and the count if there is one."""
    rows = []
    for name in ("critical", "major", "minor"):
        row = {"level": name, "aql": aql_text(plan[name]["aql"]), "sample": plan[name]["sample_size"],
               "accept": plan[name]["accept"], "reject": plan[name]["reject"]}
        rows.append({**row, "found": found[name], "ok": found[name] < row["reject"]} if found else row)
    return rows


def judge_inspection(lot_size: int, critical_found: int, major_found: int, minor_found: int,
                     level: str = DEFAULT_LEVEL, aqls: dict | None = None) -> dict:
    """PASS or FAIL for an inspection result, with the reason for each defect level."""
    counts = {"critical": critical_found, "major": major_found, "minor": minor_found}
    for name, n in counts.items():
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            raise ToolError(f"{name}_found must be a whole number of 0 or more, got {n!r}")
    plan_used = aql_sample_plan(lot_size, level, aqls)
    checks, failed = [], []
    for name in ("critical", "major", "minor"):
        found, reject = counts[name], plan_used[name]["reject"]
        ok = found < reject
        checks.append(f"{name}: {found} found, reject at {reject} -> {'OK' if ok else 'NOT OK'}")
        if not ok:
            failed.append(name)
    return {
        "lot_size": lot_size,
        "sample_size": plan_used["sample_size"],
        "result": "FAIL" if failed else "PASS",
        "checks": checks,
        "failed_levels": failed,
        "plan": plan_used,
    }
