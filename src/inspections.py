"""Save inspections and the defects found, in one small database file on this computer.

    an inspection   order, lot size, level, AQLs, units checked so far
    a defect        what it is, its level, the rule it breaks, how many were found

The result is never saved. It is calculated from the counts every time (tools.py), so a result
can't be left over from older numbers:
    too many of any level      FAIL       more checking can't change that
    sample not finished        NOT FINAL
    everything within limits   PASS
"""
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from report import make_report
from tools import ToolError, aql_sample_plan

DB_FILE = Path(__file__).resolve().parent.parent / "data" / "inspections.db"
LEVELS = ("critical", "major", "minor")
MAX_LOT = 1_000_000_000
MAX_COUNT = 100_000
TEXT_LIMITS = {"reference": 200, "product": 200, "inspector": 100, "notes": 20_000}

TABLES = """
CREATE TABLE IF NOT EXISTS inspections (
    id INTEGER PRIMARY KEY AUTOINCREMENT, reference TEXT NOT NULL, product TEXT NOT NULL, inspector TEXT NOT NULL,
    day TEXT NOT NULL, lot_size INTEGER NOT NULL, level TEXT NOT NULL, major_aql REAL NOT NULL, minor_aql REAL NOT NULL,
    units_checked INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS defects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inspection_id INTEGER NOT NULL REFERENCES inspections(id) ON DELETE CASCADE,
    name TEXT NOT NULL, level TEXT NOT NULL CHECK (level IN ('critical', 'major', 'minor')),
    count INTEGER NOT NULL CHECK (count >= 0),
    rule_number TEXT NOT NULL DEFAULT '', rule_source TEXT NOT NULL DEFAULT '', rule_page INTEGER, rule_text TEXT NOT NULL DEFAULT '');
"""


class InspectionError(ValueError):
    """The change can't be saved. The message says why."""


class NotFound(InspectionError):
    pass


def connect() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_FILE, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(TABLES)
    db.execute("PRAGMA foreign_keys = ON")
    return db


# ---------- checking what comes in ----------

def whole(value, name: str, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise InspectionError(f"{name} must be a whole number.")
    if not low <= value <= high:
        raise InspectionError(f"{name} must be between {low:,} and {high:,}.")
    return value


def text(value, name: str, limit: int, needed: bool = False) -> str:
    if not isinstance(value, str):
        raise InspectionError(f"{name} must be text.")
    value = value.strip()
    if needed and not value:
        raise InspectionError(f"{name} is missing.")
    if len(value) > limit:
        raise InspectionError(f"{name} is too long. The limit is {limit:,} characters.")
    return value


def checked(values: dict) -> dict:
    """A complete, valid inspection, or an error that says what to fix."""
    v = {key: text(values[key], key.capitalize(), limit) for key, limit in TEXT_LIMITS.items()}
    v["reference"] = text(values["reference"], "Order reference", 200, needed=True)
    try:
        v["day"] = date.fromisoformat(values["day"]).isoformat()
    except (TypeError, ValueError) as e:
        raise InspectionError("The inspection date isn't a real date.") from e
    v["lot_size"] = whole(values["lot_size"], "Lot size", 2, MAX_LOT)
    v["level"] = values["level"]
    for key in ("major_aql", "minor_aql"):
        if not isinstance(values[key], (int, float)) or isinstance(values[key], bool):
            raise InspectionError("The AQL must be a number.")
        v[key] = float(values[key])
    try:
        sample = plan_of(v)["sample_size"]
    except ToolError as e:
        raise InspectionError(str(e)) from e
    v["units_checked"] = whole(values["units_checked"], "Units checked", 0, MAX_LOT)
    if v["units_checked"] > sample:
        raise InspectionError(f"The sample is {sample:,} units, so units checked can't be more than {sample:,}. "
                              "Checking extra units would change what the limits mean.")
    return v


def plan_of(inspection: dict) -> dict:
    return aql_sample_plan(inspection["lot_size"], inspection["level"],
                           {"major": inspection["major_aql"], "minor": inspection["minor_aql"]})


# ---------- the result ----------

def with_result(inspection: dict, defects: list[dict]) -> dict:
    """The inspection with its defects, limits and result."""
    found = {level: sum(d["count"] for d in defects if d["level"] == level) for level in LEVELS}
    report = make_report(", ".join(filter(None, (inspection["reference"], inspection["product"]))), inspection["inspector"],
                         date.fromisoformat(inspection["day"]), inspection["lot_size"], *found.values(), inspection["notes"],
                         inspection["level"], inspection["major_aql"], inspection["minor_aql"])
    left = report["sample_size"] - inspection["units_checked"]
    result = "FAIL" if report["result"] == "FAIL" else "NOT FINAL" if left else "PASS"
    return {**inspection, "defects": defects, "sample_size": report["sample_size"], "left": left, "result": result,
            "failed_levels": report["failed_levels"], "levels": report["levels"], "source": report["source"],
            "warnings": report["warnings"]}


def report_of(inspection_id: int) -> dict:
    """What the PDF shows. Only for a result that can't change any more by checking the rest of the sample."""
    i = get(inspection_id)
    if i["result"] == "NOT FINAL":
        raise InspectionError(f"The result isn't final. Check {i['left']:,} more units first.")
    return {**i, "reference": ", ".join(filter(None, (i["reference"], i["product"]))), "date": date.fromisoformat(i["day"])}


# ---------- reading and changing ----------

def _get(db, inspection_id: int) -> dict:
    row = db.execute("SELECT * FROM inspections WHERE id = ?", (inspection_id,)).fetchone()
    if not row:
        raise NotFound("This inspection doesn't exist any more.")
    defects = db.execute("SELECT * FROM defects WHERE inspection_id = ? ORDER BY id", (inspection_id,))
    return with_result(dict(row), [dict(d) for d in defects])


def get(inspection_id: int) -> dict:
    with closing(connect()) as db:
        return _get(db, inspection_id)


def every() -> list[dict]:
    """All inspections, the newest first."""
    with closing(connect()) as db:
        return [_get(db, row["id"]) for row in db.execute("SELECT id FROM inspections ORDER BY day DESC, id DESC").fetchall()]


def create(values: dict) -> dict:
    empty = {"reference": "", "product": "", "inspector": "", "notes": "", "day": date.today().isoformat(), "lot_size": None,
             "level": "II", "major_aql": 2.5, "minor_aql": 4.0, "units_checked": 0}
    v = checked({**empty, **{k: values[k] for k in empty if k in values}})
    with closing(connect()) as db, db:
        new = db.execute(f"INSERT INTO inspections ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})", tuple(v.values()))
        return _get(db, new.lastrowid)


def update(inspection_id: int, changes: dict) -> dict:
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")              # two open windows can't save over each other's fields
        old = _get(db, inspection_id)
        fields = (*TEXT_LIMITS, "day", "lot_size", "level", "major_aql", "minor_aql", "units_checked")
        v = checked({k: changes.get(k, old[k]) for k in fields})
        db.execute(f"UPDATE inspections SET {', '.join(f'{k} = ?' for k in v)} WHERE id = ?", (*v.values(), inspection_id))
        return _get(db, inspection_id)


def remove(inspection_id: int) -> None:
    with closing(connect()) as db, db:
        if not db.execute("DELETE FROM inspections WHERE id = ?", (inspection_id,)).rowcount:
            raise NotFound("This inspection doesn't exist any more.")


def add_defect(inspection_id: int, values: dict) -> dict:
    """The level is always the inspector's choice. Nothing is filled in for them here."""
    if values.get("level") not in LEVELS:
        raise InspectionError("Choose a level: critical, major or minor.")
    rule = values.get("rule") or {}
    if not isinstance(rule, dict):
        raise InspectionError("The rule can't be read.")
    page = rule.get("page")
    row = {"inspection_id": inspection_id, "name": text(values.get("name"), "Defect", 300, needed=True), "level": values["level"],
           "count": whole(values.get("count", 1), "Count", 1, MAX_COUNT),
           "rule_number": text(rule.get("number", ""), "Rule number", 20), "rule_source": text(rule.get("source", ""), "Document", 200),
           "rule_page": whole(page, "Page", 1, 100_000) if page is not None else None,
           "rule_text": text(rule.get("text", ""), "Rule", 5000)}
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _get(db, inspection_id)
        db.execute(f"INSERT INTO defects ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        return _get(db, inspection_id)


def _defect(db, defect_id: int) -> dict:
    row = db.execute("SELECT * FROM defects WHERE id = ?", (defect_id,)).fetchone()
    if not row:
        raise NotFound("This defect doesn't exist any more.")
    return dict(row)


def count_defect(defect_id: int, by: int | None = None, to: int | None = None) -> dict:
    """"One more" is sent as by=1, not as the new total: quick taps, or two people, then never lose a count."""
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        d = _defect(db, defect_id)
        new = whole(to, "Count", 0, MAX_COUNT) if to is not None else d["count"] + whole(by, "Change", -MAX_COUNT, MAX_COUNT)
        db.execute("UPDATE defects SET count = ? WHERE id = ?", (max(0, min(new, MAX_COUNT)), defect_id))
        return _get(db, d["inspection_id"])


def remove_defect(defect_id: int) -> dict:
    with closing(connect()) as db, db:
        d = _defect(db, defect_id)
        db.execute("DELETE FROM defects WHERE id = ?", (defect_id,))
        return _get(db, d["inspection_id"])
