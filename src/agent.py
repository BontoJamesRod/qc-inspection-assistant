"""Step 1 (upskilling): a tool-calling agent.

Plain RAG (piece 6) always does the same thing: search, then answer.
Here a question can also go to exact calculators:
    aql_sample_plan    sample size + accept/reject numbers for a lot
    judge_inspection   PASS/FAIL for a lot and its defect counts
    search_documents   everything else, handed to the RAG pipeline

Who does what:
    code   reads the numbers, calculates, and WRITES the calculator's answer
    model  only picks the tool when the question isn't an obvious calculation

It used to be looser: the model also passed the numbers and phrased the result.
Asked "Does a lot of 600 with 6 major defects pass?", the calculator said FAIL
and the model wrote "The inspection passes." So the verdict no longer goes
through the model at all.

Guardrails:
    1. Counts and lot size come from fixed rules (question_parser.py), not the model
    2. Unclear numbers, levels or AQLs (aql_settings.py), and plans that are not in a table: say so, never guess
    3. Off-topic check (piece 5 score threshold) before any LLM call
    4. If the model picks no tool, the RAG pipeline answers, not its memory

Try it:
    python src/agent.py "For a lot of 600 units how many do I sample?"
"""
import json
import re
import sys

import ollama

from aql_settings import Settings, read_settings
from followup import ASK_AQL_TYPE, ASK_LOT, ASK_WHICH_LOT
from generate import NOT_FOUND, OLLAMA_MODEL, TEMPERATURE, answer
from question_parser import LEVELS, find_counts, find_lot_size
from retrieve import MIN_SCORE, TOP_K, is_answerable, retrieve
from tools import AQL_SOURCE, DEFAULT_LEVEL, ToolError, aql_text, level_rows, limits_note, limits_source
from tools import aql_sample_plan as _aql_sample_plan
from tools import judge_inspection as _judge_inspection

SYSTEM_PROMPT = """You are a router for a quality-inspection assistant. Pick exactly one tool.

- aql_sample_plan: the question gives a lot, order or shipment size and asks how many units to sample, or the accept/reject numbers.
- judge_inspection: the question gives a lot size AND how many defects were found, and asks if the inspection passes or fails.
- search_documents: every other question about inspection rules and documents."""


# Descriptions for the model. It picks a name; the arguments are not used.
def aql_sample_plan(lot_size: int) -> str:
    """Exact sample size and accept/reject numbers for a lot, from the AQL table.

    Args:
        lot_size: number of units in the lot, order or shipment
    """


def judge_inspection(lot_size: int, critical_found: int, major_found: int, minor_found: int) -> str:
    """Exact PASS or FAIL for an inspection, from the AQL table.

    Args:
        lot_size: number of units in the lot
        critical_found: critical defects found in the sample
        major_found: major defects found in the sample
        minor_found: minor defects found in the sample
    """


def search_documents(query: str) -> str:
    """Search the inspection documents for passages about a topic.

    Args:
        query: what to look for, in plain words
    """


CITE = f"[{AQL_SOURCE['source']}, p.{AQL_SOURCE['page']}]"


NOT_THE_GUIDE = ("**This comes from the general ISO 2859-1 / ANSI Z1.4 table (single sampling, normal inspection), "
                 "not from your company's guide.**")


def reply(text: str, tool: str, arguments: dict, ok: bool = True, from_guide: bool = True,
          record: dict | None = None) -> dict:
    """An answer written by code. From the guide, its text is also the source text shown to the user.
    From the general table there is no document to show, so there is no citation and no source."""
    cite = ok and from_guide
    if record:
        record = {**record, "warnings": [*filter(None, record["warnings"]), *limits_note(from_guide)]}
    return {"record": record,           # the same result as data, for the page
            "answer": f"{text} {CITE}" if cite else f"{text} {NOT_THE_GUIDE}" if ok else text,
            "chunks": [{**AQL_SOURCE, "text": text, "score": 1.0, "id": tool}] if cite else [],
            "answered": ok, "mode": "calculator",
            "trace": [{"tool": tool, "arguments": arguments, "ok": ok, "result": text}]}


def settings_problem(settings: Settings) -> str:
    """What to ask when the level or an AQL can't be used. Empty when all is clear."""
    unclear = settings.unclear
    if "plan" in unclear:
        return (f"I can't calculate this: my tables only cover normal inspection with single sampling, "
                f"not \"{unclear['plan']}\".")
    if "level" in unclear:
        return (f"I can't read the inspection level for certain (\"{unclear['level']}\"). Please give one level, like this: "
                f"\"level I\", \"level II\", \"level III\", or \"level S-1\" to \"level S-4\".")
    if "aql" in unclear:
        return (f"{ASK_AQL_TYPE} You wrote \"{unclear['aql']}\". Please give one AQL for each defect type, like this: "
                f"\"AQL 1.5 for major, AQL 4.0 for minor\".")
    return ""


def used_settings(settings: Settings) -> dict:
    """The level and AQLs for the tools. Only what the question gives."""
    return {"level": settings.level or DEFAULT_LEVEL, "aqls": settings.aqls}


def shown(lot: int | None, settings: Settings) -> dict:
    """The arguments for the "Tools used" box."""
    aqls = {f"aql_{name}": aql_text(value) for name, value in settings.aqls.items()}
    return {**({"lot_size": lot} if lot is not None else {}), **({"level": settings.level} if settings.level else {}), **aqls}


def defaults_used(settings: Settings, plan: dict) -> str:
    """Say which AQLs the question left open, when it named others."""
    missing = [f"AQL {aql_text(plan[name]['aql'])} for {name}" for name in LEVELS if name not in settings.aqls]
    return f" You didn't give every AQL, so I used {' and '.join(missing)}." if settings.aqls and missing else ""


def sample_words(size: int, lot: int) -> str:
    return f"check all {lot:,} units" if size >= lot else f"sample {size:,} units"


def answer_sample_plan(question: str) -> dict:
    tool = "aql_sample_plan"
    settings = read_settings(question)
    lot, unclear = find_lot_size(settings.rest)
    if problem := settings_problem(settings):
        return reply(problem, tool, shown(lot, settings), ok=False)
    if lot is None:
        return reply(f"{ASK_WHICH_LOT} Which one is the lot?" if unclear else
                     f"{ASK_LOT} I need the number of units to look up the sample size.", tool, shown(None, settings), ok=False)
    try:
        plan = _aql_sample_plan(lot, **used_settings(settings))
    except ToolError as e:
        return reply(str(e), tool, shown(lot, settings), ok=False)
    major, minor, critical = plan["major"], plan["minor"], plan["critical"]
    sizes = {part["sample_size"] for part in (major, minor, critical)}
    where = f"(General Inspection Level {plan['level']}, {plan['lot_range']})"
    if plan["level"].startswith("S"):
        where = where.replace("General", "Special")

    def limits(name: str, part: dict) -> str:
        size = f"{sample_words(part['sample_size'], lot)}, " if len(sizes) > 1 else ""
        return f"{name} (AQL {aql_text(part['aql'])}): {size}accept {part['accept']}, reject at {part['reject']}."

    if len(sizes) == 1:
        start = f"For a lot of {lot:,} units, {sample_words(plan['sample_size'], lot)} {where}."
    else:
        start = f"For a lot of {lot:,} units, the sample size is not the same for every defect type {where}."
    text = " ".join([start, limits("Major", major), limits("Minor", minor), limits("Critical", critical)])
    record = {"lot_size": lot, "level": plan["level"], "result": None, "levels": level_rows(plan),
              "source": limits_source(plan), "warnings": [defaults_used(settings, plan).strip()]}
    return reply(text + defaults_used(settings, plan), tool, shown(lot, settings), from_guide=plan["from_guide"], record=record)


def answer_judgement(question: str) -> dict:
    tool = "judge_inspection"
    settings = read_settings(question)
    lot, lot_unclear = find_lot_size(settings.rest)
    counts, unclear = find_counts(settings.rest)
    if problem := settings_problem(settings):
        return reply(problem, tool, {**shown(lot, settings), **counts}, ok=False)
    if unclear or not counts:
        return reply("I couldn't read the defect counts for certain. Please write them like this: "
                     "\"lot of 2,000, 0 critical, 6 major, 11 minor\".", tool, shown(lot, settings), ok=False)
    if lot is None:
        return reply(f"{ASK_WHICH_LOT} Which one is the lot?" if lot_unclear else
                     f"{ASK_LOT} I need it to look up the limits.", tool, {**shown(None, settings), **counts}, ok=False)
    full = {level: counts.get(level, 0) for level in LEVELS}
    arguments = {**shown(lot, settings), **full}
    try:
        r = _judge_inspection(lot, full["critical"], full["major"], full["minor"], **used_settings(settings))
    except ToolError as e:
        return reply(str(e), tool, arguments, ok=False)
    plan = r["plan"]
    sizes = {name: plan[name]["sample_size"] for name in LEVELS}
    same = len(set(sizes.values())) == 1
    parts = [f"{name} {full[name]} found" + ("" if plan["from_guide"] else f" (AQL {aql_text(plan[name]['aql'])})")
             + f", reject at {plan[name]['reject']}" + (" (too many)" if name in r["failed_levels"] else "")
             for name in LEVELS]
    level = "" if plan["from_guide"] else f" at Level {plan['level']}"
    limits = " Limits: Level II, AQL 0 / 2.5 / 4.0." if plan["from_guide"] else ""       # so a missed setting is visible
    checked = f" with a sample of {r['sample_size']:,}" if same else ""
    missing = [name for name in LEVELS if name not in counts]
    verdict = f"**{r['result']}.**"
    if missing and r["result"] == "PASS":
        verdict = f"**Not final.** It passes only if you found no {' and no '.join(missing)} defects."
    text = f"{verdict} For a lot of {lot:,} units{level}{checked}: " + "; ".join(parts) + "." + limits
    warning = ""
    if not same:
        warning = ("The sample size is not the same for every defect type: "
                 + ", ".join(f"{name} {size:,} units" for name, size in sizes.items())
                 + ". This result is only correct if you counted each type in its own sample size.")
        text += f" {warning}"
    assumed = f"You gave no count for {' or '.join(missing)}, so I used 0." if missing else ""
    text += f" {assumed}" if missing else ""
    rows = [{**row, "given": row["level"] in counts} for row in level_rows(plan, full)]
    record = {"lot_size": lot, "level": plan["level"], "result": r["result"], "levels": rows,
              "source": limits_source(plan), "warnings": [warning, defaults_used(settings, plan).strip()]}
    return reply(text + defaults_used(settings, plan), tool, arguments, from_guide=plan["from_guide"], record=record)


CALCULATORS = {"aql_sample_plan": answer_sample_plan, "judge_inspection": answer_judgement}


def pick_tool(question: str) -> str:
    """Ask the model which tool fits. Anything unexpected means the documents."""
    r = ollama.chat(model=OLLAMA_MODEL, options={"temperature": TEMPERATURE},
                    messages=[{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question}],
                    tools=[search_documents, aql_sample_plan, judge_inspection])
    names = [c.function.name for c in r.message.tool_calls or []]
    return names[0] if names and names[0] in CALCULATORS else "search_documents"


def asks_for_verdict(question: str) -> bool:
    """Counts and a pass/fail question, but no lot size: "6 major and 11 minor, does it pass?".

    "What happens if a critical defect is found?" is a rule question, so a digit is required."""
    q = question.lower()
    return bool(re.search(r"\d", q) and re.search(r"\b(pass(es|ed)?|fail(s|ed)?|ship|accept(ed|able)?|found)\b", q))


def asks_for_plan(question: str, rest: str) -> bool:
    """A lot with its own level or AQL: "level III, lot of 2,000". Clear enough without the model."""
    return bool(len(rest.split()) <= 8 or re.search(r"\b(how many|sampl\w+|sample size|accept|reject)\b", question.lower()))


def agent_answer(question: str, top_k: int = TOP_K, source: str | None = None) -> dict:
    # "source" limits the search in the documents. It never applies to a clear calculation: the limits
    # always come from the AQL tables, and the model must not judge a lot from another document.
    settings = read_settings(question)
    lot, lot_unclear = find_lot_size(settings.rest)
    counts, counts_unclear = find_counts(settings.rest)
    has_lot, has_counts = lot is not None or lot_unclear, bool(counts or counts_unclear)
    if has_counts and (has_lot or asks_for_verdict(question)):       # an obvious calculation: no model needed
        return answer_judgement(question)
    if has_lot and settings and asks_for_plan(question, settings.rest):
        return answer_sample_plan(question)
    if not is_answerable(retrieve(question, top_k=1, source=source), MIN_SCORE, question):
        return {"answer": NOT_FOUND, "chunks": [], "answered": False, "trace": [], "mode": "refused"}
    if has_lot and source in (None, AQL_SOURCE["source"]):     # "an order of 600" in a manual is about that manual
        tool = pick_tool(question)                 # without a lot size there is nothing to calculate
        if tool in CALCULATORS:
            return CALCULATORS[tool](question)
    rag = answer(question, top_k=top_k, source=source)
    trace = [{"tool": "search_documents", "arguments": {"query": question}, "ok": True,
              "result": "answered from the documents"}]
    return {**rag, "trace": trace, "mode": "documents"}


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or input("> ")
    result = agent_answer(q)
    print(f"\nQ: {q}")
    for t in result["trace"]:
        print(f"   tool: {t['tool']}({json.dumps(t['arguments'])}) -> {'ok' if t['ok'] else 'ERROR'}")
    print(f"   mode: {result['mode']}")
    print(f"A: {result['answer']}")
