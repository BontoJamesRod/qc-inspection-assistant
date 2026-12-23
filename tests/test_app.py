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
    check("no errors on the page", not app.exception)

print(f"\n{passed}/{passed + failed} tests passed")
sys.exit(1 if failed else 0)
