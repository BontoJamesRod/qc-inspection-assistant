"""The chat page, without a browser and without Ollama:
    python tests/test_app.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["OLLAMA_HOST"] = "127.0.0.1:9"          # nothing listens here
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from streamlit.testing.v1 import AppTest  # noqa: E402

import store  # noqa: E402
from chunker import chunk_pages  # noqa: E402
from embedder import embed_texts  # noqa: E402
from loader import load_folder  # noqa: E402

passed = failed = 0


def check(name: str, condition: bool) -> None:
    global passed, failed
    passed += bool(condition)
    failed += not condition
    print(f"{'PASS' if condition else 'FAIL'}  {name}")


def replies(app: AppTest) -> list[str]:
    return [m["content"] for m in app.session_state["messages"] if m["role"] == "assistant"]


def pages_html(app: AppTest) -> list[str]:
    """What the page draws itself: results, rules and sources."""
    return [h.proto.body for h in app.get("html") if "<style>" not in h.proto.body]


def record(app: AppTest) -> str:
    """The last inspection record on the page."""
    return next((h for h in reversed(pages_html(app)) if "class='record" in h), "")

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    store.DB_DIR = Path(tmp) / "db"                # never the real database
    chunks = chunk_pages(load_folder())
    store.replace_document("samples", chunks, embed_texts([c["text"] for c in chunks]))

    app = AppTest.from_file(str(ROOT / "src" / "app.py"), default_timeout=120).run()
    check("the page opens", not app.exception and len(app.chat_input) == 1)

    app.chat_input[0].set_value("A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?").run()
    check("a calculation works without Ollama", replies(app)[-1].startswith("**FAIL.**")
          and "record fail" in record(app) and "Too many minor defects" in record(app))
    check("the question box is unlocked again", not app.chat_input[0].disabled)

    app.chat_input[0].set_value("And with 3 minor?").run()
    check("a follow-up uses the numbers from before", replies(app)[-1].startswith("**PASS.** For a lot of 2,000"))
    check("the page shows how it was understood", any("Read as: A lot of 2,000" in m.value for m in app.markdown))

    app.chat_input[0].set_value("What counts as a broken seam?").run()
    check("without Ollama it says what to do", "Open the Ollama app" in replies(app)[-1])
    app.chat_input[0].set_value("And with 12 minor?").run()
    check("an error doesn't break the conversation", replies(app)[-1].startswith("**FAIL.** For a lot of 2,000"))

    app.session_state["messages"] = [{"role": "user", "content": "Lot of 600 with 9 major defects, does it pass?"}]
    app.session_state["pending"] = "Lot of 600 with 9 major defects, does it pass?"
    app.run()
    check("an interrupted question still gets its answer", replies(app) and replies(app)[-1].startswith("**FAIL.** For a lot of 600"))

    app.session_state["pending"] = "x"
    next(b for b in app.button if b.label == "Delete this chat").click().run()
    check("clear chat empties everything", not replies(app) and app.session_state["pending"] is None)
    
    # ---------- saving the work ----------

    def button(label: str):
        return next(b for b in app.button if b.label == label)

    def downloads() -> list[str]:
        return [d.label for d in app.download_button]

    REPORT, CHAT = "Inspection report", "Ask"
    check("no chat to save when it is empty", "Save chat" not in downloads())
    app.chat_input[0].set_value("Lot of 600 with 9 major defects, does it pass?").run()
    check("the chat can be saved", "Save chat" in downloads())
    thumb = f"feedback_{app.session_state['messages'][-1]['id']}"
    app.session_state[thumb] = 1                   # set directly: a click would write to the feedback file
    app.run()

    app.radio[0].set_value(REPORT).run()
    check("the report page opens", not app.exception and app.title[0].value == REPORT and not app.chat_input)
    button("Make report").click().run()
    check("an empty form says what is missing", "lot size" in app.error[0].value and "Download PDF" not in downloads())

    app.text_input(key="form_reference").set_value("PO 12/7")
    app.text_input(key="form_inspector").set_value("张伟")
    app.number_input(key="form_lot").set_value(2000)
    app.number_input(key="form_critical").set_value(0)
    app.number_input(key="form_major").set_value(6)
    app.text_area(key="form_notes").set_value("2 x broken seam")
    button("Make report").click().run()
    check("an empty count isn't taken as 0", "minor defects" in app.error[0].value and "PDF" not in "".join(downloads()))
    app.number_input(key="form_minor").set_value(11)
    button("Make report").click().run()
    check("the form gives a result", "record fail" in record(app) and "Download PDF" in downloads())
    check("the PDF is made", app.session_state["report"]["pdf"].startswith(b"%PDF"))

    app.number_input(key="form_minor").set_value(3).run()
    check("an old result disappears when a number changes", "Found" not in record(app) and "Download PDF" not in downloads()
          and "You changed the form" in app.info[0].value)
    button("Make report").click().run()
    check("the new result is shown", "record pass" in record(app))
    app.download_button[-1].click().run()
    check("downloading keeps the form and the chat", app.number_input(key="form_lot").value == 2000
          and "record pass" in record(app) and len(app.session_state["messages"]) == 2)

    app.radio[0].set_value(CHAT).run()
    check("the chat is still there", replies(app)[-1].startswith("**FAIL.** For a lot of 600")
          and app.feedback[0].value == 1)
    app.run()
    app.radio[0].set_value(REPORT).run()
    check("the form is still filled in", app.text_input(key="form_reference").value == "PO 12/7"
          and app.text_input(key="form_inspector").value == "张伟" and app.number_input(key="form_minor").value == 3
          and app.text_area(key="form_notes").value == "2 x broken seam" and "record pass" in record(app))

    app.number_input(key="form_lot").set_value(1)
    button("Make report").click().run()
    check("outside the table: no result and no PDF", "too small for the AQL" in app.error[0].value and not record(app)
          and "Download PDF" not in downloads() and "pdf" not in app.session_state["report"])

    # A question that still waits for its answer
    question = "A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?"
    app.session_state["messages"] = [*app.session_state["messages"], {"role": "user", "content": question}]
    app.session_state["pending"] = question
    app.run()
    button("Make report").click().run()
    check("using the form doesn't lose a waiting question", app.session_state["pending"] == question
          and any("is waiting" in i.value for i in app.info))
    app.radio[0].set_value(CHAT).run()
    check("it is answered back in the chat, once", len(replies(app)) == 2 and len(app.session_state["messages"]) == 4
          and replies(app)[-1].startswith("**FAIL.** For a lot of 2,000") and app.session_state["pending"] is None)

    # Text from a PDF or the model may not load a picture from the internet
    picture = "![x](http://example.invalid/a.png)"
    message = {**app.session_state["messages"][-1], "id": "p", "content": picture, "record": None,
               "rule": {"text": picture, "source": "a.pdf", "page": 1},
               "sources": [{"source": "a.pdf", "page": 1, "score": 0.5, "text": picture, "scanned": False}]}
    before = app.session_state["messages"]
    app.session_state["messages"] = [*before[:-1], message]
    app.run()
    in_markdown = [m.value for m in app.markdown if "example.invalid" in m.value]
    in_html = [h for h in pages_html(app) if "example.invalid" in h]
    check("pictures in answers, rules and sources stay text", len(in_markdown) == 1 and "![x]" not in in_markdown[0]
          and len(in_html) == 2 and not any("<img" in h for h in in_html))
    message["rule"] = {"text": "<img src=x onerror=alert(1)>", "source": "<b>.pdf", "page": 1}
    app.session_state["messages"] = [*before[:-1], message]
    app.run()
    check("HTML from a PDF stays text", not any("<img" in h or "<b>." in h for h in pages_html(app)))
    app.session_state["messages"] = before
    app.run()

    app.radio[0].set_value(REPORT).run()
    button("Clear every field").click().run()
    check("the form can be cleared", app.text_input(key="form_inspector").value == ""
          and app.number_input(key="form_lot").value is None and app.session_state["report"] is None
          and len(app.session_state["messages"]) == 4)
    app.number_input(key="form_lot").set_value(2000).run()
    check("the report page says how many to check before the counts", "125" in record(app) and "Found" not in record(app))
    app.radio[0].set_value("Documents").run()
    check("the documents page lists the files", any("<li>aql_sampling_guide.pdf</li>" in h for h in pages_html(app)))
    app.radio[0].set_value(CHAT).run()
    button("Delete this chat").click().run()
    app.button(key="example_1").click().run()
    check("an example answers itself", "record fail" in record(app))
    app.chat_input[0].set_value("Sample size for a lot of 600 at level II?").run()
    check("a sample size is shown as a number to check", ">80<" in record(app) and "units to check" in record(app))
    app.chat_input[0].set_value("Lot of 600 with 2 major defects, does it pass?").run()
    check("a missing count never shows PASS", "NOT FINAL" in record(app) and "PASS" not in record(app)
          and "only if you found no critical and no minor defects" in record(app) and record(app).count("Not given") == 2)
    for q in ["Lot of 600 with 2 critical and 6 major defects, does it pass?", "And how many units at level III?", "And with 3 minor?"]:
        app.chat_input[0].set_value(q).run()
    check("critical defects survive a sample size question", "record fail" in record(app) and "Too many critical defects" in record(app))
    check("no errors on the page", not app.exception)

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
