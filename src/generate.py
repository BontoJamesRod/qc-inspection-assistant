"""Piece 6: Generate an answer from the retrieved chunks.

    question + chunks -> prompt -> LLM (Ollama) -> answer

The prompt has three parts:
    1. SYSTEM rules   how to answer (only from context, cite, refuse)
    2. CONTEXT        the chunks from piece 5, labeled with source + page
    3. QUESTION       what the user asked

Try it:
    python src/generate.py "What counts as a broken seam?"
    python src/generate.py            (asks questions in a loop)
"""
import os
import re
import sys

from dotenv import load_dotenv

from retrieve import MIN_SCORE, is_answerable, retrieve
from rules import closest_rule, left_out

load_dotenv()
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
TEMPERATURE = 0.1  # low = factual and consistent, not creative

# How the model cites sources (piece 7 experiment, eval/compare_citation_styles.py):
#   "numbered"  model writes [1], [2]; OUR code turns them into [file, p.N]
#   "filename"  model writes [file, p.N] itself (small models often get pages wrong)
CITATION_STYLE = os.getenv("CITATION_STYLE", "numbered")

NOT_FOUND = "I couldn't find this in the documents."

CITE_RULE = {
    "numbered": "After each fact, cite the number of the source it came from, like [1] or [2].",
    "filename": "After each fact, cite its source in brackets, like [garment_inspection_checklist.pdf, p.2].",
}


def system_prompt(style: str = CITATION_STYLE) -> str:
    return f"""You are a quality-inspection assistant for inspectors and back-office staff.

Rules:
1. Answer ONLY using the context below. Do not use outside knowledge.
2. If the context does not contain the answer, reply exactly: "{NOT_FOUND}"
3. {CITE_RULE[style]}
4. Keep the answer short and clear: 1 to 4 sentences, or a short list.
5. Use the exact numbers and defect levels from the context. Never round or guess."""


def build_context(chunks: list[dict], style: str = CITATION_STYLE) -> str:
    """Label each chunk so the model can cite it."""
    if style == "numbered":
        blocks = [f"[{i}]\n{c['text']}" for i, c in enumerate(chunks, start=1)]
    else:
        blocks = [f"[Source: {c['source']}, p.{c['page']}]\n{c['text']}" for c in chunks]
    return "\n\n---\n\n".join(blocks)


def build_messages(question: str, chunks: list[dict], style: str = CITATION_STYLE) -> list[dict]:
    """Put the three parts of the prompt together."""
    user_message = f"CONTEXT:\n{build_context(chunks, style)}\n\nQUESTION: {question}"
    return [
        {"role": "system", "content": system_prompt(style)},
        {"role": "user", "content": user_message},
    ]


def expand_citations(text: str, chunks: list[dict]) -> str:
    """Turn [1], [2] into [file, p.N] using the chunks we actually sent.

    The model only picks a number; the real file and page come from our
    own data, so the model can no longer invent a page number.
    Numbers that don't match a source are left as they are.
    """
    def replace(match: re.Match) -> str:
        i = int(match.group(1))
        if 1 <= i <= len(chunks):
            c = chunks[i - 1]
            return f"[{c['source']}, p.{c['page']}]"
        return match.group(0)
    return re.sub(r"\[(\d+)\]", replace, text)


def call_llm(messages: list[dict]) -> str:
    """Send the prompt to the chosen LLM. Only this function knows which one."""
    if LLM_PROVIDER == "ollama":
        import ollama
        reply = ollama.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            options={"temperature": TEMPERATURE},
        )
        return reply["message"]["content"].strip()
    # An online API (Claude, Gemini, Groq...) can be added here later
    # without changing anything else in the project.
    raise ValueError(f"Unknown LLM_PROVIDER: {LLM_PROVIDER!r} (supported: 'ollama')")


def answer(question: str, style: str = CITATION_STYLE, top_k: int | None = None,
           source: str | None = None, min_score: float = MIN_SCORE) -> dict:
    """The full question-answering pipeline (Phase B).

    Returns {"answer": str, "chunks": list, "answered": bool, "rule": dict or None}
    closest is the exact text of the rule the question is about (rules.py), or None
    rule is the same rule, but only when the answer left part of it out
    """
    chunks = retrieve(question, source=source) if top_k is None else \
        retrieve(question, top_k=top_k, source=source)
    # Guardrail layer 1 (piece 5): clearly off-topic, so skip the LLM
    if not is_answerable(chunks, min_score, question):
        return {"answer": NOT_FOUND, "chunks": [], "answered": False}
    # Guardrail layer 2: the prompt tells the model to refuse if needed
    text = call_llm(build_messages(question, chunks, style))
    if style == "numbered":
        text = expand_citations(text, chunks)
    answered = NOT_FOUND not in text
    closest = closest_rule(question, chunks) if answered else None
    return {"answer": text, "chunks": chunks, "answered": answered, "closest": closest,
            "rule": closest if closest and left_out(closest["text"], text) else None}


def show(question: str) -> None:
    result = answer(question)
    print(f'\nQ: {question}')
    print(f"A: {result['answer']}")
    if not result["chunks"]:
        print(f"   (blocked by score guardrail, MIN_SCORE={MIN_SCORE})")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        show(" ".join(sys.argv[1:]))
    else:
        print(f"Ask a question ({OLLAMA_MODEL}). Press Enter on an empty line to quit.")
        while question := input("\n> ").strip():
            show(question)
