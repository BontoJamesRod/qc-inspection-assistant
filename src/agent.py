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
    2. Unclear numbers, other AQLs and lots outside the table: say so, never guess
    3. Off-topic check (piece 5 score threshold) before any LLM call
    4. If the model picks no tool, the RAG pipeline answers, not its memory

Try it:
    python src/agent.py "For a lot of 600 units how many do I sample?"
"""
import json
import re
import sys

import ollama

from generate import NOT_FOUND, OLLAMA_MODEL, TEMPERATURE, answer
from question_parser import LEVELS, find_counts, find_lot_size, special_terms
from retrieve import MIN_SCORE, TOP_K, is_answerable, retrieve
from tools import AQL_SOURCE, ToolError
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


def reply(text: str, tool: str, arguments: dict, ok: bool = True) -> dict:
    """An answer written by code. Its text is also the source text shown to the user."""
    return {"answer": f"{text} {CITE}" if ok else text,
            "chunks": [{**AQL_SOURCE, "text": text, "score": 1.0, "id": tool}] if ok else [],
            "answered": ok, "mode": "calculator",
            "trace": [{"tool": tool, "arguments": arguments, "ok": ok, "result": text}]}


def answer_sample_plan(question: str) -> dict:
    tool = "aql_sample_plan"
    lot, unclear = find_lot_size(question)
    other = special_terms(question)
    if other:
        return reply(f"I can't calculate this: my table only covers General Inspection Level II with AQL 0 / 2.5 / 4.0, "
                     f"not {other}.", tool, {}, ok=False)
    if lot is None:
        return reply("I found more than one possible lot size. Which one is the lot?" if unclear else
                     "What is the lot size? I need the number of units to look up the sample size.", tool, {}, ok=False)
    try:
        plan = _aql_sample_plan(lot)
    except ToolError as e:
        return reply(str(e), tool, {"lot_size": lot}, ok=False)
    return reply(f"For a lot of {lot:,} units, sample {plan['sample_size']} units "
                 f"(General Inspection Level II, {plan['lot_range']}). "
                 f"Major (AQL 2.5): accept {plan['major']['accept']}, reject at {plan['major']['reject']}. "
                 f"Minor (AQL 4.0): accept {plan['minor']['accept']}, reject at {plan['minor']['reject']}. "
                 f"Critical (AQL 0): accept 0, reject at 1.", tool, {"lot_size": lot})


def answer_judgement(question: str) -> dict:
    tool = "judge_inspection"
    lot, lot_unclear = find_lot_size(question)
    counts, unclear = find_counts(question)
    other = special_terms(question)
    if other:
        return reply(f"I can't judge this: my table only covers General Inspection Level II with AQL 0 / 2.5 / 4.0, "
                     f"not {other}.", tool, {}, ok=False)
    if unclear or not counts:
        return reply("I couldn't read the defect counts for certain. Please write them like this: "
                     "\"lot of 2,000, 0 critical, 6 major, 11 minor\".", tool, {}, ok=False)
    if lot is None:
        return reply("I found more than one possible lot size. Which one is the lot?" if lot_unclear else
                     "What is the lot size? I need it to look up the limits.", tool, counts, ok=False)
    full = {level: counts.get(level, 0) for level in LEVELS}
    try:
        r = _judge_inspection(lot, full["critical"], full["major"], full["minor"])
    except ToolError as e:
        return reply(str(e), tool, {"lot_size": lot, **full}, ok=False)
    plan = _aql_sample_plan(lot)
    parts = [f"{level} {full[level]} found, reject at {plan[level]['reject']}"
             + (" (too many)" if level in r["failed_levels"] else "") for level in LEVELS]
    text = (f"**{r['result']}.** For a lot of {lot:,} units with a sample of {r['sample_size']}: "
            + "; ".join(parts) + ".")
    missing = [level for level in LEVELS if level not in counts]
    if missing:
        text += f" You gave no count for {' or '.join(missing)}, so I used 0."
    return reply(text, tool, {"lot_size": lot, **full})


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
    return bool(re.search(r"\d", q) and re.search(r"\b(pass(es|ed)?|fail(s|ed)?|ship|accept(ed|able)?)\b", q))


def agent_answer(question: str, top_k: int = TOP_K, source: str | None = None) -> dict:
    # The calculators use the AQL guide, so they stay out of a search limited to another document.
    calculators_allowed = source in (None, AQL_SOURCE["source"])
    lot, lot_unclear = find_lot_size(question)
    counts, counts_unclear = find_counts(question)
    has_lot, has_counts = lot is not None or lot_unclear, bool(counts or counts_unclear)
    if calculators_allowed and has_counts and (has_lot or asks_for_verdict(question)):
        return answer_judgement(question)          # an obvious calculation: no model needed
    if not is_answerable(retrieve(question, top_k=1, source=source), MIN_SCORE):
        return {"answer": NOT_FOUND, "chunks": [], "answered": False, "trace": [], "mode": "refused"}
    if calculators_allowed and has_lot:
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
