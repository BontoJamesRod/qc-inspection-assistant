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
from generate import NOT_FOUND, OLLAMA_MODEL
from library import MAX_MB, MAX_SCANNED_PAGES, DocumentError, add_document, my_documents, remove_document
from report import answer_warnings, chat_markdown, file_name, formatted, inspection_pdf, make_report, plain
from retrieve import TOP_K
from sources import check_citations, source_list
from store import get_collection
from tools import ToolError, aql_sample_plan, aql_text, level_rows, limits_note, limits_source
from view import CSS, files_html, record_html, rule_html, sources_html

FEEDBACK_FILE = Path(__file__).resolve().parent.parent / "feedback" / "feedback.jsonl"

st.set_page_config(page_title="QC Inspection Assistant", page_icon=":material/fact_check:", layout="centered")
st.html(f"<style>{CSS}</style>")

ASK, REPORT, DOCUMENTS = "Ask", "Inspection report", "Documents"
ALL_DOCUMENTS = "All documents"
EXAMPLES = ["How many units do I check for a lot of 600?",
            "A lot of 2,000 had 0 critical, 6 major and 11 minor defects. Does it pass?",
            "What counts as a broken seam?"]


# ---------- helpers ----------

def document_names() -> list[str]:
    """All document names in the database, for the filter dropdown."""
    metadatas = get_collection().get(include=["metadatas"])["metadatas"]
    return sorted({m["source"] for m in metadatas})


def previous_turn() -> dict | None:
    """The last question that got a reply, as it was understood, for follow-ups like "And for 2,000?"."""
    replies = [m for m in st.session_state.messages if m["role"] == "assistant" and m["mode"] != "error"]
    verdicts = [m["understood"] for m in replies if (m.get("record") or {}).get("result")]
    return {"question": replies[-1]["understood"], "answer": replies[-1]["content"],
            "last_verdict": verdicts[-1] if verdicts else None} if replies else None


def ask(question: str, source: str | None) -> dict:
    """Get an answer, or a message the user can act on when the local model isn't available."""
    try:
        full = complete(question, previous_turn())
        result = agent_answer(full, top_k=TOP_K, source=source)
        return {**result, "understood": full}
    except ConnectionError:
        problem = "The assistant isn't running. Open the Ollama app, then ask again."
    except ollama.ResponseError as e:
        problem = (f"The model `{OLLAMA_MODEL}` isn't installed. Run `ollama pull {OLLAMA_MODEL}`, then ask again."
                   if e.status_code == 404 else f"The local model reported a problem: {e.error}")
    return {"answer": problem, "chunks": [], "answered": False, "mode": "error", "understood": question}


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


def submit_question(example: str = "") -> None:
    """Runs before the page is drawn again, so the question box is locked while the answer is written."""
    question = example or (st.session_state.question_box or "").strip()
    if question:
        st.session_state.pending = question
        st.session_state.pending_in = st.session_state.search_in      # the choice may change while it waits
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


def show_answer(message: dict, index: int) -> None:
    """How the question was understood, then the result or the answer, then where it comes from."""
    if message["understood"] != message["question"]:
        st.markdown(f"Read as: {formatted(message['understood'])}")
    if message.get("record"):
        st.html(record_html(message["record"]))
    else:
        if rule := message["rule"]:
            st.html(rule_html(rule))
            st.caption("Explanation written by AI. If it is different from the rule, follow the rule.")
        if message["content"].strip() == NOT_FOUND:
            st.markdown("Not found in your documents. Try other words, or check that the right document has been added.")
        else:
            st.markdown(formatted(message["content"]))
        for warning in answer_warnings(message):
            st.warning(warning)
        if message["sources"] and not message["checks"]:
            st.warning("This answer doesn't name a page. Read the sources before you use it.")
        if message["sources"]:
            pages = list(dict.fromkeys(f"{s['source']} p.{s['page']}" for s in message["sources"]))
            more = f" and {len(pages) - 1} more" if len(pages) > 1 else ""
            with st.expander(f"Sources: {plain(pages[0])}{more}"):
                st.html(sources_html(message["sources"]))
    if message["mode"] != "error":
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.caption("Was this answer correct?", width="content")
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
    st.session_state.search_in = st.session_state.get("search_in", ALL_DOCUMENTS)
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


def show_plan() -> None:
    """What to check, before anything is counted."""
    form = form_values()
    if form["form_lot"] is None:
        return
    try:
        plan = aql_sample_plan(form["form_lot"], form["form_level"],
                               {"major": form["form_major_aql"], "minor": form["form_minor_aql"]})
    except ToolError:
        return                                     # "Make report" explains what is wrong
    st.html(record_html({"lot_size": form["form_lot"], "level": plan["level"], "result": None, "levels": level_rows(plan),
                         "source": limits_source(plan), "warnings": limits_note(plan["from_guide"])}))


def report_page() -> None:
    st.title(REPORT)
    st.markdown("Fill this in and download it as a PDF. Nothing you type here is saved after you close the page.")
    if st.session_state.pending:
        st.info("Your question is waiting. It is answered when you go back to Ask.")

    st.header("Order")
    left, right = st.columns([2, 1])
    left.text_input("Product or order reference", key="form_reference", max_chars=200)
    right.number_input("Lot size (units in the whole order)", key="form_lot", min_value=1, step=1, value=None)
    left, right = st.columns([2, 1])
    left.text_input("Inspector name (optional)", key="form_inspector", max_chars=100)
    right.date_input("Inspection date", key="form_date")

    st.header("Sample to check")
    left, middle, right = st.columns(3)
    left.selectbox("Inspection level (normally II)", LEVEL_NAMES, key="form_level")
    middle.selectbox("AQL for major defects", AQLS, key="form_major_aql", format_func=aql_text)
    right.selectbox("AQL for minor defects", AQLS, key="form_minor_aql", format_func=aql_text)
    if st.session_state.form_lot is None:
        st.markdown("Enter the lot size to see how many units to check.")
    show_plan()

    st.header("Defects found in the sample")
    st.markdown("Type 0 if you found none.")
    for column, level in zip(st.columns(3), ("critical", "major", "minor")):
        column.number_input(level.capitalize(), key=f"form_{level}", min_value=0, step=1, value=None)
    st.text_area("Defects and notes (optional), one per line", key="form_notes", max_chars=20000, height=130)
    with st.container(horizontal=True):
        st.button("Make report", type="primary", on_click=create_report)
        with st.popover("Clear form"):
            st.markdown("This empties every field.")
            st.button("Clear every field", on_click=clear_form)

    made = st.session_state.report
    if not made:
        return
    if made["form"] != form_values():
        # An old result next to new numbers would be misleading
        st.info("You changed the form. Press **Make report** again to get the new result.")
    elif made["error"]:
        st.error(made["error"])
    else:
        report = made["report"]
        st.header("Result")
        st.html(record_html(report))
        if made["unshown"]:
            st.warning("The PDF can't show these characters and has a code in their place: "
                       + ", ".join(f"{c} = U+{ord(c):04X}" for c in made["unshown"][:20])
                       + (" and more." if len(made["unshown"]) > 20 else "."))
        st.download_button("Download PDF", made["pdf"], file_name(report), "application/pdf", type="primary", on_click="ignore")


# ---------- documents ----------

def remove(name: str) -> None:
    try:
        remove_document(name)
        st.session_state.upload_results = []
    except DocumentError as e:
        st.session_state.upload_results = [("error", str(e))]


def documents_page(names: list[str]) -> None:
    st.title(DOCUMENTS)
    st.markdown("Answers come only from these files. They stay on this computer.")
    st.file_uploader(f"Add PDFs (up to {MAX_MB} MB each, up to {MAX_SCANNED_PAGES} scanned pages)", type="pdf",
                     accept_multiple_files=True, key=f"upload_{st.session_state.upload_round}", on_change=upload_documents)
    for kind, text in st.session_state.upload_results:
        (st.info if kind == "ok" else st.error)(text)          # green is kept for PASS
    mine = my_documents()
    if mine:
        st.header("Your documents")
    for name in mine:
        with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute", key=f"doc_{name}"):
            st.markdown(plain(name))
            with st.popover("Remove"):
                st.markdown(f"This deletes the app's copy of {plain(name)}.")
                st.button("Delete this copy", key=f"remove_{name}", on_click=remove, args=(name,))
    samples = [n for n in names if n not in mine]
    if samples:
        st.header("Sample documents")
        st.markdown("Fictional examples that come with the app.")
        st.html(files_html(samples))


# ---------- questions ----------

def clear_chat() -> None:
    st.session_state.messages = []
    st.session_state.pending = None


def ask_page(names: list[str]) -> None:
    if not st.session_state.messages:
        st.title("What do you need to check?")
        st.markdown("Ask about sample sizes, defects or inspection rules. Every answer shows where it comes from.")
        for n, example in enumerate(EXAMPLES):
            st.button(example, key=f"example_{n}", on_click=submit_question, args=(example,))

    options = [ALL_DOCUMENTS, *names]
    if st.session_state.search_in not in options:              # that document was removed
        st.session_state.search_in = ALL_DOCUMENTS
    with st.container(horizontal=True, vertical_alignment="bottom", key="tools"):
        st.selectbox("Search in", options, key="search_in", width=280)
        if st.session_state.messages:
            # "ignore" = the page doesn't restart, so an answer being written isn't disturbed
            st.download_button("Save chat", chat_markdown(st.session_state.messages, date.today()),
                               f"qc_chat_{date.today().isoformat()}.md", "text/markdown", on_click="ignore")
            with st.popover("Clear chat"):
                st.markdown("This deletes the questions and answers on this page.")
                st.button("Delete this chat", on_click=clear_chat)

    # Streamlit runs this script again on every click, so the whole chat is drawn each time
    for i, message in enumerate(st.session_state.messages):
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                show_answer(message, i)
            else:
                st.markdown(formatted(message["content"]))

    st.chat_input("Type your question", key="question_box", on_submit=submit_question,
                  disabled=st.session_state.pending is not None)
    if st.session_state.pending:
        answer_pending()


def answer_pending() -> None:
    """The question stays pending until its answer is saved. If a click restarts the page halfway,
    the answer is simply made again instead of getting lost."""
    question = st.session_state.pending
    searched = st.session_state.get("pending_in", st.session_state.search_in)
    with st.chat_message("assistant"), st.spinner("Finding the answer"):
        try:
            result = ask(question, None if searched == ALL_DOCUMENTS else searched)
        except Exception:
            st.session_state.pending = None                    # don't repeat a question that crashes
            raise
    st.session_state.messages.append({
        "id": uuid.uuid4().hex,
        "role": "assistant",
        "content": result["answer"],
        "record": result.get("record"),
        "question": question,
        "understood": result["understood"],
        "rule": result.get("rule"),
        "sources": source_list(result["chunks"]) if result["answered"] else [],
        "checks": check_citations(result["answer"], result["chunks"]) if result["answered"] else [],
        "trace": result.get("trace", []),
        "mode": result.get("mode", "rag"),
        "settings": {"top_k": TOP_K, "filter": searched, "model": OLLAMA_MODEL, "agent": True},
    })
    st.session_state.pending = None
    st.rerun()                                                 # draws the answer and unlocks the box


# ---------- the page ----------

st.session_state.setdefault("messages", [])
st.session_state.setdefault("report", None)      # the last report made with the form
st.session_state.setdefault("pending", None)     # a question that still needs its answer
st.session_state.setdefault("upload_round", 0)
st.session_state.setdefault("upload_results", [])
keep_values()

st.html("<div class='brand'>QC Inspection Assistant</div>")
page = st.radio("Page", [ASK, REPORT, DOCUMENTS], horizontal=True, label_visibility="collapsed", key="page")
all_names = document_names()
if page == REPORT:
    report_page()
elif page == DOCUMENTS or not all_names:
    if not all_names:
        st.info("There are no documents yet. Add a PDF to start.")
    documents_page(all_names)
else:
    ask_page(all_names)
