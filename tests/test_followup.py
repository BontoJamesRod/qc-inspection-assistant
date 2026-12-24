"""Follow-up questions about numbers, and the checks on the model's rewriting. Needs no Ollama:
    python tests/test_followup.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import followup  # noqa: E402
from agent import agent_answer, answer_sample_plan  # noqa: E402
from followup import complete  # noqa: E402

passed = failed = 0
model_says = "MODEL"


def fake_chat(**_):
    return {"message": {"content": model_says}}


followup.ollama.chat = fake_chat
SAMPLE = {"question": "How many units do I sample for a lot of 600?", "answer": "For a lot of 600 units, sample 80 units."}
VERDICT = {"question": "A lot of 2,000 had 1 major and 11 minor defects. Does it pass?", "answer": "**FAIL.**"}
RULE = {"question": "What counts as a broken seam?", "answer": "Longer than 1 cm is major."}


def check(name: str, got, wanted) -> None:
    global passed, failed
    ok = got == wanted
    passed += ok
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      got {got!r}"))


def lot(n: str) -> str:
    return f"How many units do I sample for a lot of {n} units?"


check("no history: unchanged", complete("What about 2,000?", None), "What about 2,000?")
for q in ["What about 2,000?", "and 2,000 units?", "2000", "OK, and for a lot of 2,000?", "what if it is 2,000"]:
    check(f"new lot size: {q}", complete(q, SAMPLE), lot("2,000"))
check("counts use the lot from before", complete("I found 6 major defects. Does it pass?", SAMPLE),
      "A lot of 600 units had 6 major defects. Does it pass?")
check("changing one count keeps the others", complete("And with 3 minor?", VERDICT),
      "A lot of 2,000 units had 1 major, 3 minor defects. Does it pass?")
check("a level that isn't repeated is never dropped", complete("I found 2 major defects, does it pass?", VERDICT),
      "A lot of 2,000 units had 2 major, 11 minor defects. Does it pass?")
CRITICAL = {"question": "A lot of 600 had 2 critical and 3 major defects. Does it pass?", "answer": "**FAIL.**"}
for q, want in [("I recounted: 5 major. Does it pass?", "2 critical, 5 major"), ("and 3 more major?", "2 critical, 6 major"),
                ("And another 4 major?", "2 critical, 7 major"), ("plus another minor", "2 critical, 3 major, 1 minor"),
                ("and 0 critical?", "0 critical, 3 major")]:
    check(f"counts after 2 critical and 3 major: {q}", complete(q, CRITICAL), f"A lot of 600 units had {want} defects. Does it pass?")
for q in ["And with several major?", "and more than 5 major?"]:
    r = agent_answer(complete(q, CRITICAL))
    check(f"unclear counts are asked for: {q}", (r["mode"], r["answered"]), ("calculator", False))
for q in ["And what is a major defect?", "so is a hole a major defect?", "if a button is missing is that a major defect?"]:
    check(f"a rule question is not a count: {q}", complete(q, CRITICAL), "MODEL")
check("another document selected: the model doesn't judge",
      agent_answer("Lot of 600 with 6 major defects. Pass?", source="garment_inspection_checklist.pdf")["mode"], "calculator")
check("why: same calculation again", complete("Why?", VERDICT), VERDICT["question"])
check("a complete question is left alone", complete("Lot of 900 with 2 major defects, does it pass?", VERDICT),
      "Lot of 900 with 2 major defects, does it pass?")
check("counts after a rule question: the model doesn't touch them",
      complete("6 major and 11 minor, does it pass?", RULE), "6 major and 11 minor, does it pass?")
check("a question with its own lot is left alone", complete("And how many do I sample for a lot of 900?", VERDICT),
      "And how many do I sample for a lot of 900?")
check("level III is passed on", complete("What about level III?", SAMPLE),
      "How many units do I sample for a lot of 600 units at inspection level III?")
for q in ["Sample size for a lot of 600 at level III?", "How many do I sample for a lot of 600 at level III?"]:
    check(f"a sample size after a verdict is not a new verdict: {q}",
          "sample 125 units" in agent_answer(complete(q, VERDICT))["answer"], True)
BAD = {"question": "A lot of 2,000 units had 2 critical, 6 major, 11 minor defects. Does it pass?", "answer": "**FAIL.**"}
for q in ["Would it still pass if sampled at level III?", "Does it pass if I sample at level I?", "And with sampling level III does it fail?",
          "What about level III with the same sample?", "How many defects are allowed at level III?"]:
    check(f"still a verdict with every count: {q}", "2 critical, 6 major, 11 minor" in complete(q, BAD), True)
plan = complete("And how many units at level III?", BAD)
check("only the sample size", plan, "How many units do I sample for a lot of 2,000 units at inspection level III?")
after_plan = {"question": plan, "answer": "...", "last_verdict": BAD["question"]}
for q, want in [("And with 3 minor?", "2 critical, 6 major, 3 minor"), ("and 3 more major", "2 critical, 9 major, 11 minor")]:
    check(f"a sample size in between doesn't lose the critical defects: {q}", complete(q, after_plan),
          f"A lot of 2,000 units had {want} defects at inspection level III. Does it pass?")
check("counts of another lot are not used", complete("And with 3 minor?", {**after_plan, "question": "Sample size for a lot of 900?"}),
      "A lot of 900 units had 3 minor defects. Does it pass?")
check("level III is calculated", "sample 125 units" in answer_sample_plan(complete("What about level III?", SAMPLE))["answer"], True)

# The level and the AQLs stay until the user changes them
STRICT = {"question": "Lot of 600 at AQL 1.5 for major with 5 major defects. Does it pass?", "answer": "**FAIL.**"}
LEVEL3 = {"question": "How many units do I sample for a lot of 600 units at inspection level III?", "answer": "125"}
UNCLEAR = {"question": "Lot of 600 at AQL 1.5 with 5 major defects. Does it pass?", "answer": followup.ASK_AQL_TYPE}
NORMAL = {"question": "A lot of 600 had 3 major defects. Does it pass?", "answer": "**PASS.**"}


def verdict(n: str, counts: str, extra: str = "") -> str:
    return f"A lot of {n} units had {counts} defects{extra}. Does it pass?"


AT = " at AQL 1.5 for major"
for q, previous, want in [
    ("And with 4 major?", STRICT, verdict("600", "4 major", AT)),
    ("what about 2,000?", STRICT, verdict("2,000", "5 major", AT)),
    ("And for a lot of 900?", STRICT, verdict("900", "5 major", AT)),
    ("And a lot of 900 with 4 major?", STRICT, verdict("900", "4 major", AT)),
    ("And how many do I sample for a lot of 900?", STRICT, "And how many do I sample for a lot of 900 at AQL 1.5 for major?"),
    ("And at level III?", STRICT, verdict("600", "5 major", " at inspection level III, AQL 1.5 for major")),
    ("And with AQL 2.5 for major?", STRICT, verdict("600", "5 major", " at AQL 2.5 for major")),
    ("And with AQL 1.5 for major?", VERDICT, verdict("2,000", "1 major, 11 minor", AT)),
    ("and 6 major at level III?", NORMAL, verdict("600", "6 major", " at inspection level III")),
    ("What about 2,000?", LEVEL3, "How many units do I sample for a lot of 2,000 units at inspection level III?"),
    ("level II", LEVEL3, "How many units do I sample for a lot of 600 units at inspection level II?"),
    ("for major", UNCLEAR, verdict("600", "5 major", AT)),
    ("And with tightened inspection?", NORMAL, verdict("600", "3 major", " at tightened inspection")),
]:
    check(f"settings are kept: {q}", complete(q, previous), want)
for q in ["And with 4 major?", "what about 2,000?", "And for a lot of 900?"]:
    check(f"an unclear AQL stays unclear: {q}", agent_answer(complete(q, UNCLEAR))["answer"].startswith(followup.ASK_AQL_TYPE), True)
check("4 major at AQL 1.5 fails", agent_answer(complete("And with 4 major?", STRICT))["answer"].startswith("**FAIL.**"), True)
check("6 major at level III passes", agent_answer(complete("and 6 major at level III?", NORMAL))["answer"].startswith("**Not final.** It passes only"), True)
check("a question about a level is not a calculation", complete("What is level III?", SAMPLE), "What is level III?")
model_says = "How many units do I sample for a lot of 600 units if it is urgent?"
check("the model can't drop the level", complete("And if it is urgent?", LEVEL3),
      "How many units do I sample for a lot of 600 units if it is urgent at inspection level III?")
model_says = "MODEL"

asked = agent_answer("6 major and 11 minor defects, does it pass?")
check("without a lot size it asks", asked["answer"].startswith(followup.ASK_LOT), True)
full = complete("2,000", {"question": "6 major and 11 minor defects, does it pass?", "answer": asked["answer"]})
check("the reply completes the calculation", agent_answer(full)["answer"].startswith("**FAIL.** For a lot of 2,000"), True)
check("counts without any lot: asks, never lets the model judge",
      agent_answer("And if I found 6 major defects?")["mode"], "calculator")

check("a number in a rule question is not a lot size", complete("And 2 cm?", RULE), "MODEL")
check("a count of other things is not a lot size", complete("What about 5 loose threads?", SAMPLE), "MODEL")
check("a new topic never reaches the model", complete("What is the maximum carton weight?", RULE),
      "What is the maximum carton weight?")
model_says = "Is a broken seam of 7 cm major?"
check("a number nobody said is rejected", complete("And if it is longer?", RULE),
      "And if it is longer? (about: What counts as a broken seam?)")
model_says = "Sure!\nHere is the question"
check("chatter is rejected", complete("Why?", RULE), "Why? (about: What counts as a broken seam?)")

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
