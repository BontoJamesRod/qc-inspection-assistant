"""Piece 8: Chat interface (Streamlit).

A thin layer on top of the pipeline: it only calls answer(),
source_list() and check_citations(), so the AI logic stays in its
own files and the interface could be swapped later.

Run it (from the project folder, environment active):
    streamlit run src/app.py
"""
import json
import uuid
from datetime import date, datetime
from pathlib import Path

import ollama
import streamlit as st

from agent import agent_answer
from aql_table import AQLS, LEVEL_NAMES
from followup import complete
from generate import NOT_FOUND, OLLAMA_MODEL, answer
from library import MAX_MB, MAX_SCANNED_PAGES, DocumentError, add_document, my_documents, remove_document
from report import answer_warnings, chat_markdown, file_name, formatted, inspection_pdf, make_report, plain, reason, sample_text
from retrieve import MIN_SCORE, TOP_K
from sources import check_citations, source_list
from store import get_collection
from tools import ToolError, aql_text

FEEDBACK_FILE = Path(__file__).resolve().parent.parent / "feedback" / "feedback.jsonl"

st.set_page_config(page_title="QC Inspection Assistant", page_icon="🔍")


# ---------- helpers ----------

def document_names() -> list[str]:
    """All document names in the database, for the filter dropdown."""
    metadatas = get_collection().get(include=["metadatas"])["metadatas"]
    return sorted({m["source"] for m in metadatas})


def previous_turn() -> dict | None:
    """The last question that got a reply, as it was understood, for follow-ups like "And for 2,000?"."""
    for m in reversed(st.session_state.messages):
        if m["role"] == "assistant" and m["mode"] != "error":
            return {"question": m["understood"], "answer": m["content"]}
    return None


def ask(question: str, top_k: int, source: str | None, use_agent: bool) -> dict:
    """Get an answer, or a message the user can act on when the local model isn't available."""
    try:
        full = complete(question, previous_turn())
        result = (agent_answer if use_agent else answer)(full, top_k=top_k, source=source)
        return {**result, "understood": full}
    except ConnectionError:
        problem = "The local model isn't running. Open the Ollama app, then ask again."
    except ollama.ResponseError as e:
        problem = (f"The model `{OLLAMA_MODEL}` isn't installed. Run `ollama pull {OLLAMA_MODEL}`, then ask again."
                   if e.status_code == 404 else f"The local model reported a problem: {e.error}")
    return {"answer": f"⚠️ {problem}", "chunks": [], "answered": False, "mode": "error", "understood": question}


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def upload_note(r: dict) -> str:
    """What the user should know about a document that was just added."""
    note = f"Added {r['source']} ({plural(r['pages'], 'page')})."
    if r["scanned"]:
        note += f" Read from a scan: {plural(r['scanned'], 'page')}. Check important numbers against the original."
    if r["unclear"]:
        note += f" {plural(r['unclear'], 'piece')} of text couldn't be read clearly."
    if r["skipped"]:
        note += f" Skipped because nothing could be read: {plural(r['skipped'], 'page')}."
    return note


def upload_documents() -> None:
    """Add every file the user picked. One bad file doesn't stop the others."""
    results = []
    bar = st.empty()

    def progress(done: int, total: int) -> None:
        bar.progress(done / total, text=f"Reading scanned pages: {done} of {total}")

    for f in st.session_state.get(f"upload_{st.session_state.upload_round}") or []:
        try:
            results.append(("ok", upload_note(add_document(f.name, f.getvalue(), progress))))
        except DocumentError as e:
            results.append(("error", str(e)))
    bar.empty()
    st.session_state.upload_results = results
    st.session_state.upload_round += 1          # empties the upload box


def submit_question() -> None:
    """Runs before the page is drawn again, so the question box is locked while the answer is written."""
    question = (st.session_state.question_box or "").strip()
    if question:
        st.session_state.pending = question
        st.session_state.messages.append({"role": "user", "content": question})


def save_feedback(index: int) -> None:
    """Store a thumbs up/down with the question, answer and sources.

    Each line of feedback.jsonl is one JSON record. Thumbs-down answers
    become new test questions for evaluation (piece 9).
    """
    rating = st.session_state.get(f"feedback_{st.session_state.messages[index]['id']}")
    if rating is None:
        return
    message = st.session_state.messages[index]
    record = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "rating": "up" if rating == 1 else "down",
        "question": message["question"],
        "understood": message["understood"],
        "answer": message["content"],
        "sources": [f"{s['source']} p.{s['page']}" for s in message["sources"]],
        "settings": message["settings"],
    }
    FEEDBACK_FILE.parent.mkdir(exist_ok=True)
    with FEEDBACK_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def show_answer_details(message: dict, index: int) -> None:
    """The whole rule if the answer skipped part of it, how a follow-up was understood, sources and feedback."""
    if rule := message["rule"]:
        st.info(f"**The rule in full** ({rule['source']}, p.{rule['page']}): {plain(rule['text'])}")
    if message["understood"] != message["question"]:
        st.caption(f"Understood as: {message['understood']}")
    for warning in answer_warnings(message):
        st.warning(warning)
    if message["sources"] and not message["checks"]:
        st.caption("ℹ️ The answer has no inline citation. Check the sources below.")
    if message["sources"]:
        with st.expander(f"📄 Sources ({len(message['sources'])})"):
            for s in message["sources"]:
                st.markdown(f"**{s['source']}, page {s['page']}** · match {s['score']:.2f}"
                            + (" · read from a scan" if s["scanned"] else ""))
                st.caption(plain(" ".join(s["text"].split())))     # as typed: a PDF must not add pictures or links here
    if message.get("trace"):
        with st.expander(f"🔧 Tools used · {message['mode']}"):
            for t in message["trace"]:
                args = ", ".join(f"{k}={v}" for k, v in t["arguments"].items())
                status = "✅" if t["ok"] else "⚠️"
                st.markdown(f"{status} `{t['tool']}({args})`")
                st.caption(t["result"])
    if message["mode"] != "error":
        # The id is unique, so a new chat never shows an old chat's thumbs
        st.feedback("thumbs", key=f"feedback_{message['id']}", on_change=save_feedback, args=(index,))


# ---------- inspection report ----------

EMPTY_FORM = {"form_reference": "", "form_inspector": "", "form_date": None, "form_lot": None,
              "form_critical": None, "form_major": None, "form_minor": None, "form_notes": "",
              "form_level": "II", "form_major_aql": 2.5, "form_minor_aql": 4.0}


def keep_values() -> None:
    """Streamlit forgets a field that isn't on the page. Setting it again keeps the form while the
    chat is open, and the thumbs while the form is open."""
    for key, empty in EMPTY_FORM.items():
        st.session_state[key] = st.session_state.get(key, empty)
    st.session_state.form_date = st.session_state.form_date or date.today()
    for m in st.session_state.messages:
        if (key := f"feedback_{m.get('id')}") in st.session_state:
            st.session_state[key] = st.session_state[key]


def form_values() -> dict:
    return {key: st.session_state[key] for key in EMPTY_FORM}


def create_report() -> None:
    """Calculate the result and make the PDF, or say what is missing. No result means no PDF."""
    form = form_values()
    needed = {"form_reference": "product or order reference", "form_lot": "lot size",
              "form_critical": "critical defects", "form_major": "major defects", "form_minor": "minor defects"}
    missing = [name for key, name in needed.items() if form[key] is None or not str(form[key]).strip()]
    made = {"form": form, "error": None}
    if missing:
        made["error"] = f"Please fill in: {', '.join(missing)}. Type 0 if you found no defects of a level."
    else:
        try:
            made["report"] = make_report(*form.values())
            made["pdf"], made["unshown"] = inspection_pdf(made["report"])
        except ToolError as e:
            made["error"] = f"No result, so no report was made. {e}"
    st.session_state.report = made


def clear_form() -> None:
    st.session_state.update(EMPTY_FORM)
    st.session_state.report = None


def report_page() -> None:
    st.title("📝 Inspection report")
    st.caption("Fill in one inspection and download it as a PDF. The app doesn't save what you type here: "
               "it is gone when you close or reload the page.")
    if st.session_state.pending:
        st.info("Your question in the chat is waiting. It is answered when you go back to the chat.")
    st.text_input("Product or order reference", key="form_reference", max_chars=200)
    left, right = st.columns(2)
    left.text_input("Inspector name (optional)", key="form_inspector", max_chars=100)
    right.date_input("Inspection date", key="form_date")
    st.number_input("Lot size (units in the whole order)", key="form_lot", min_value=1, step=1, value=None)
    for column, level in zip(st.columns(3), ("critical", "major", "minor")):
        column.number_input(f"{level.capitalize()} defects found", key=f"form_{level}", min_value=0, step=1,
                            value=None, placeholder="Type 0 if none")
    left, middle, right = st.columns(3)
    left.selectbox("Inspection level", LEVEL_NAMES, key="form_level", help="Level II is the normal choice.")
    middle.selectbox("AQL for major", AQLS, key="form_major_aql", format_func=aql_text)
    right.selectbox("AQL for minor", AQLS, key="form_minor_aql", format_func=aql_text)
    st.text_area("Defects and notes (optional)", key="form_notes", max_chars=20000, height=160,
                 placeholder="One per line, for example: 2 x broken seam, left sleeve")
    left, right = st.columns([3, 1])
    left.button("Make the report", type="primary", on_click=create_report)
    right.button("Clear the form", on_click=clear_form)

    made = st.session_state.report
    if not made:
        return
    if made["form"] != form_values():
        # An old result next to new numbers would be misleading
        st.info("You changed the form. Press **Make the report** again to get the new result.")
    elif made["error"]:
        st.error(made["error"])
    else:
        report = made["report"]
        box = st.success if report["result"] == "PASS" else st.error
        box(f"**{report['result']}.** {reason(report)} Lot of {report['lot_size']:,} units, "
            f"sample: {sample_text(report)}.")
        st.caption(f"Limits from {report['source']}.")
        if made["unshown"]:
            st.warning("The PDF can't show these characters and has a code in their place: "
                       + ", ".join(f"{c} = U+{ord(c):04X}" for c in made["unshown"][:20])
                       + (" and more." if len(made["unshown"]) > 20 else "."))
        st.download_button("⬇️ Download the PDF", made["pdf"], file_name(report), "application/pdf", on_click="ignore")


st.session_state.setdefault("messages", [])
st.session_state.setdefault("report", None)      # the last report made with the form
st.session_state.setdefault("pending", None)     # a question that still needs its answer
st.session_state.setdefault("upload_round", 0)
st.session_state.setdefault("upload_results", [])
keep_values()

names = document_names()
if not names:
    st.title("🔍 QC Inspection Assistant")
    st.info("The document library is empty. Run `python src/ingest.py` in the project folder, then reload this page.")
    st.stop()

# ---------- sidebar: settings ----------

with st.sidebar:
    page = st.radio("Page", ["💬 Chat", "📝 Inspection report"])

    st.header("⚙️ Settings")
    st.caption(f"Model: `{OLLAMA_MODEL}` (local, via Ollama)")
    top_k = st.slider("Chunks to retrieve (top-k)", 1, 8, TOP_K,
                      help="More chunks = more context, but more noise.")
    doc_filter = st.selectbox("Search in", ["All documents"] + names)
    use_agent = st.toggle("Use calculator tools (agent)", value=True,
                          help="Sample sizes and pass/fail decisions are calculated by code, "
                               "not by the language model.")
    st.caption(f"Questions scoring below {MIN_SCORE} are refused without calling the model, "
               "unless the best passage has all their key words.")
    if st.session_state.messages:
        # "ignore" = the page doesn't restart, so an answer being written isn't disturbed
        st.download_button("Save chat", chat_markdown(st.session_state.messages, date.today()),
                           f"qc_chat_{date.today().isoformat()}.md", "text/markdown", on_click="ignore",
                           help="Download the questions, answers and sources as a text file (Markdown).")
    if st.button("Clear chat"):
        st.session_state.messages = []
        st.session_state.pending = None
        st.rerun()

    st.header("📚 Your documents")
    st.file_uploader("Add PDFs", type="pdf", accept_multiple_files=True,
                     key=f"upload_{st.session_state.upload_round}", on_change=upload_documents,
                     help=f"PDFs up to {MAX_MB} MB, with text or up to {MAX_SCANNED_PAGES} scanned pages."
                          " They stay on this computer.")
    for kind, text in st.session_state.upload_results:
        (st.success if kind == "ok" else st.error)(text)
    for name in my_documents():
        left, right = st.columns([4, 1], vertical_alignment="center")
        left.caption(name)
        if right.button("✕", key=f"remove_{name}", help=f"Remove {name}"):
            try:
                remove_document(name)
                st.session_state.upload_results = []
            except DocumentError as e:
                st.session_state.upload_results = [("error", str(e))]
            st.rerun()

if page != "💬 Chat":
    report_page()
    st.stop()                                       # a pending question waits until the chat is open again

# ---------- main chat ----------

st.title("🔍 QC Inspection Assistant")
st.caption("Answers questions from inspection checklists, with page-level sources. "
           "Sample documents are fictional.")

# Show the chat history (Streamlit re-runs this script on every click)
for i, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(formatted(message["content"]))
        if message["role"] == "assistant":
            show_answer_details(message, i)

# Example questions, shown until the first question is asked.
# st.empty() is a placeholder we can clear in the same run.
hint = st.empty()
if not st.session_state.messages:
    hint.info("Try: *What counts as a broken seam?* · *For a lot of 600 units how many "
              "do I sample?* · *A lot of 2,000 had 0 critical, 6 major and 11 minor "
              "defects. Does it pass?*")

st.chat_input("Ask a question about the inspection documents...", key="question_box",
              on_submit=submit_question, disabled=st.session_state.pending is not None)

# The question stays pending until its answer is saved. If a click on a setting restarts the
# page halfway, the answer is simply made again instead of getting lost.
if question := st.session_state.pending:
    with st.chat_message("assistant"):
        with st.spinner("Thinking..." if use_agent else "Searching the documents..."):
            source = None if doc_filter == "All documents" else doc_filter
            try:
                result = ask(question, top_k, source, use_agent)
            except Exception:
                st.session_state.pending = None     # don't repeat a question that crashes
                raise
        sources = source_list(result["chunks"]) if result["answered"] else []
        checks = check_citations(result["answer"], result["chunks"]) if result["answered"] else []
        message = {
            "id": uuid.uuid4().hex,
            "role": "assistant",
            "content": result["answer"],
            "question": question,
            "understood": result["understood"],
            "rule": result.get("rule"),
            "sources": sources,
            "checks": checks,
            "trace": result.get("trace", []),
            "mode": result.get("mode", "rag"),
            "settings": {"top_k": top_k, "filter": doc_filter, "model": OLLAMA_MODEL,
                         "agent": use_agent},
        }
        st.session_state.messages.append(message)
        st.session_state.pending = None
    st.rerun()                                      # draws the answer and unlocks the box
