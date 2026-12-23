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
check("a new list of counts replaces the old one", complete("I found 2 major defects, does it pass?", VERDICT),
      "A lot of 2,000 units had 2 major defects. Does it pass?")
check("why: same calculation again", complete("Why?", VERDICT), VERDICT["question"])
check("a complete question is left alone", complete("Lot of 900 with 2 major defects, does it pass?", VERDICT),
      "Lot of 900 with 2 major defects, does it pass?")
check("counts after a rule question: the model doesn't touch them",
      complete("6 major and 11 minor, does it pass?", RULE), "6 major and 11 minor, does it pass?")
check("a question with its own lot is left alone", complete("And how many do I sample for a lot of 900?", VERDICT),
      "And how many do I sample for a lot of 900?")
check("level III is passed on, so it gets refused",
      answer_sample_plan(complete("What about level III?", SAMPLE))["answered"], False)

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
