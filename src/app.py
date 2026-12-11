"""Piece 8: Chat interface (Streamlit).

A thin layer on top of the pipeline: it only calls answer(),
source_list() and check_citations(), so the AI logic stays in its
own files and the interface could be swapped later.

Run it (from the project folder, environment active):
    streamlit run src/app.py
"""
import json
from datetime import datetime
from pathlib import Path

import streamlit as st

from agent import agent_answer
from generate import NOT_FOUND, OLLAMA_MODEL, answer
from retrieve import MIN_SCORE, TOP_K
from sources import check_citations, source_list
from store import get_collection

FEEDBACK_FILE = Path(__file__).resolve().parent.parent / "feedback" / "feedback.jsonl"

st.set_page_config(page_title="QC Inspection Assistant", page_icon="🔍")


# ---------- helpers ----------

@st.cache_data
def document_names() -> list[str]:
    """All document names in the database, for the filter dropdown."""
    metadatas = get_collection().get(include=["metadatas"])["metadatas"]
    return sorted({m["source"] for m in metadatas})


def save_feedback(index: int) -> None:
    """Store a thumbs up/down with the question, answer and sources.

    Each line of feedback.jsonl is one JSON record. Thumbs-down answers
    become new test questions for evaluation (piece 9).
    """
    rating = st.session_state.get(f"feedback_{index}")
    if rating is None:
        return
    message = st.session_state.messages[index]
    record = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "rating": "up" if rating == 1 else "down",
        "question": message["question"],
        "answer": message["content"],
        "sources": [f"{s['source']} p.{s['page']}" for s in message["sources"]],
        "settings": message["settings"],
    }
    FEEDBACK_FILE.parent.mkdir(exist_ok=True)
    with FEEDBACK_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def show_answer_details(message: dict, index: int) -> None:
    """Sources, citation warnings and feedback under an assistant answer."""
    for check in message["checks"]:
        if check["status"] != "ok":
            st.warning(f"Check citation {check['source']} p.{check['page']}: {check['note']}")
    if message["sources"] and not message["checks"]:
        st.caption("ℹ️ The answer has no inline citation. Check the sources below.")
    if message["sources"]:
        with st.expander(f"📄 Sources ({len(message['sources'])})"):
            for s in message["sources"]:
                st.markdown(f"**{s['source']}, page {s['page']}** · match {s['score']:.2f}")
                st.caption(" ".join(s["text"].split()))
    if message.get("trace"):
        with st.expander(f"🔧 Tools used · {message['mode']}"):
            for t in message["trace"]:
                args = ", ".join(f"{k}={v}" for k, v in t["arguments"].items())
                status = "✅" if t["ok"] else "⚠️"
                st.markdown(f"{status} `{t['tool']}({args})`")
                st.caption(t["result"])
    st.feedback("thumbs", key=f"feedback_{index}", on_change=save_feedback, args=(index,))


# ---------- sidebar: settings ----------

with st.sidebar:
    st.header("⚙️ Settings")
    st.caption(f"Model: `{OLLAMA_MODEL}` (local, via Ollama)")
    top_k = st.slider("Chunks to retrieve (top-k)", 1, 8, TOP_K,
                      help="More chunks = more context, but more noise.")
    doc_filter = st.selectbox("Search in", ["All documents"] + document_names())
    use_agent = st.toggle("Use calculator tools (agent)", value=True,
                          help="The model can call exact AQL calculators for sample sizes "
                               "and pass/fail decisions instead of reading the table itself.")
    st.caption(f"Questions scoring below {MIN_SCORE} are refused without calling the model.")
    if st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()

# ---------- main chat ----------

st.title("🔍 QC Inspection Assistant")
st.caption("Answers questions from inspection checklists, with page-level sources. "
           "Sample documents are fictional.")

if "messages" not in st.session_state:
    st.session_state.messages = []

# Show the chat history (Streamlit re-runs this script on every click)
for i, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            show_answer_details(message, i)

# Example questions, shown until the first question is asked.
# st.empty() is a placeholder we can clear in the same run.
hint = st.empty()
if not st.session_state.messages:
    hint.info("Try: *What counts as a broken seam?* · *For a lot of 600 units how many "
              "do I sample?* · *A lot of 2,000 had 0 critical, 6 major and 11 minor "
              "defects. Does it pass?*")

if question := st.chat_input("Ask a question about the inspection documents..."):
    hint.empty()
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..." if use_agent else "Searching the documents..."):
            source = None if doc_filter == "All documents" else doc_filter
            if use_agent:
                result = agent_answer(question, top_k=top_k, source=source)
            else:
                result = answer(question, top_k=top_k, source=source)
        sources = source_list(result["chunks"]) if result["answered"] else []
        checks = check_citations(result["answer"], result["chunks"]) if result["answered"] else []
        message = {
            "role": "assistant",
            "content": result["answer"],
            "question": question,
            "sources": sources,
            "checks": checks,
            "trace": result.get("trace", []),
            "mode": result.get("mode", "rag"),
            "settings": {"top_k": top_k, "filter": doc_filter, "model": OLLAMA_MODEL,
                         "agent": use_agent},
        }
        st.session_state.messages.append(message)
        st.markdown(message["content"])
        show_answer_details(message, len(st.session_state.messages) - 1)
