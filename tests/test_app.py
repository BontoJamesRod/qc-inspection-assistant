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
    return [m.markdown[0].value for m in app.chat_message if m.name == "assistant"]


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    store.DB_DIR = Path(tmp) / "db"                # never the real database
    chunks = chunk_pages(load_folder())
    store.replace_document("samples", chunks, embed_texts([c["text"] for c in chunks]))

    app = AppTest.from_file(str(ROOT / "src" / "app.py"), default_timeout=120).run()
    check("the page opens", not app.exception and len(app.chat_input) == 1)

    app.chat_input[0].set_value("A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?").run()
    check("a calculation works without Ollama", replies(app)[-1].startswith("**FAIL.**"))
    check("the question box is unlocked again", not app.chat_input[0].disabled)

    app.chat_input[0].set_value("And with 3 minor?").run()
    check("a follow-up uses the numbers from before", replies(app)[-1].startswith("**PASS.** For a lot of 2,000"))
    check("the page shows how it was understood", any("Understood as: A lot of 2,000" in c.value for c in app.caption))

    app.chat_input[0].set_value("What counts as a broken seam?").run()
    check("without Ollama it says what to do", "Open the Ollama app" in replies(app)[-1])
    app.chat_input[0].set_value("And with 12 minor?").run()
    check("an error doesn't break the conversation", replies(app)[-1].startswith("**FAIL.** For a lot of 2,000"))

    app.session_state["messages"] = [{"role": "user", "content": "Lot of 600 with 9 major defects, does it pass?"}]
    app.session_state["pending"] = "Lot of 600 with 9 major defects, does it pass?"
    app.run()
    check("an interrupted question still gets its answer", replies(app) and replies(app)[-1].startswith("**FAIL.** For a lot of 600"))

    app.session_state["pending"] = "x"
    next(b for b in app.button if b.label == "Clear chat").click().run()
    check("clear chat empties everything", not replies(app) and app.session_state["pending"] is None)
    
    # ---------- saving the work ----------

    def button(label: str):
        return next(b for b in app.button if b.label == label)

    def downloads() -> list[str]:
        return [d.label for d in app.download_button]

    REPORT, CHAT = "📝 Inspection report", "💬 Chat"
    check("no chat to save when it is empty", "Save chat" not in downloads())
    app.chat_input[0].set_value("Lot of 600 with 9 major defects, does it pass?").run()
    check("the chat can be saved", "Save chat" in downloads())
    thumb = f"feedback_{app.session_state['messages'][-1]['id']}"
    app.session_state[thumb] = 1                   # set directly: a click would write to the feedback file
    app.run()

    app.radio[0].set_value(REPORT).run()
    check("the report page opens", not app.exception and app.title[0].value == REPORT and not app.chat_input)
    button("Make the report").click().run()
    check("an empty form says what is missing", "lot size" in app.error[0].value and "⬇️ Download the PDF" not in downloads())

    app.text_input(key="form_reference").set_value("PO 12/7")
    app.text_input(key="form_inspector").set_value("张伟")
    app.number_input(key="form_lot").set_value(2000)
    app.number_input(key="form_critical").set_value(0)
    app.number_input(key="form_major").set_value(6)
    app.text_area(key="form_notes").set_value("2 x broken seam")
    button("Make the report").click().run()
    check("an empty count isn't taken as 0", "minor defects" in app.error[0].value and "PDF" not in "".join(downloads()))
    app.number_input(key="form_minor").set_value(11)
    button("Make the report").click().run()
    check("the form gives a result", app.error[0].value.startswith("**FAIL.**") and "⬇️ Download the PDF" in downloads())
    check("the PDF is made", app.session_state["report"]["pdf"].startswith(b"%PDF"))

    app.number_input(key="form_minor").set_value(3).run()
    check("an old result disappears when a number changes", not app.error and "⬇️ Download the PDF" not in downloads()
          and "You changed the form" in app.info[0].value)
    button("Make the report").click().run()
    check("the new result is shown", app.success[0].value.startswith("**PASS.**"))
    app.download_button[-1].click().run()
    check("downloading keeps the form and the chat", app.number_input(key="form_lot").value == 2000
          and app.success[0].value.startswith("**PASS.**") and len(app.session_state["messages"]) == 2)

    app.radio[0].set_value(CHAT).run()
    check("the chat is still there", replies(app)[-1].startswith("**FAIL.** For a lot of 600")
          and app.feedback[0].value == 1)
    app.run()
    app.radio[0].set_value(REPORT).run()
    check("the form is still filled in", app.text_input(key="form_reference").value == "PO 12/7"
          and app.text_input(key="form_inspector").value == "张伟" and app.number_input(key="form_minor").value == 3
          and app.text_area(key="form_notes").value == "2 x broken seam" and app.success)

    app.number_input(key="form_lot").set_value(1)
    button("Make the report").click().run()
    check("outside the table: no result and no PDF", "too small for the AQL" in app.error[0].value and not app.success
          and "⬇️ Download the PDF" not in downloads() and "pdf" not in app.session_state["report"])

    # A question that still waits for its answer
    question = "A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?"
    app.session_state["messages"] = [*app.session_state["messages"], {"role": "user", "content": question}]
    app.session_state["pending"] = question
    app.run()
    button("Make the report").click().run()
    check("using the form doesn't lose a waiting question", app.session_state["pending"] == question
          and any("is waiting" in i.value for i in app.info))
    app.radio[0].set_value(CHAT).run()
    check("it is answered back in the chat, once", len(replies(app)) == 2 and len(app.session_state["messages"]) == 4
          and replies(app)[-1].startswith("**FAIL.** For a lot of 2,000") and app.session_state["pending"] is None)

    # Text from a PDF or the model may not load a picture from the internet
    picture = "![x](http://example.invalid/a.png)"
    message = {**app.session_state["messages"][-1], "id": "p", "content": picture,
               "rule": {"text": picture, "source": "a.pdf", "page": 1},
               "sources": [{"source": "a.pdf", "page": 1, "score": 0.5, "text": picture, "scanned": False}]}
    before = app.session_state["messages"]
    app.session_state["messages"] = [*before[:-1], message]
    app.run()
    shown = [e.value for kind in (app.markdown, app.caption, app.info) for e in kind if "example.invalid" in e.value]
    check("pictures in answers, rules and sources stay text", len(shown) == 3 and not any("![x]" in t for t in shown))
    app.session_state["messages"] = before
    app.run()

    app.radio[0].set_value(REPORT).run()
    button("Clear the form").click().run()
    check("the form can be cleared", app.text_input(key="form_inspector").value == ""
          and app.number_input(key="form_lot").value is None and app.session_state["report"] is None
          and len(app.session_state["messages"]) == 4)
    check("no errors on the page", not app.exception)

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
