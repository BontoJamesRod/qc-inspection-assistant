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
import sys

from dotenv import load_dotenv

from retrieve import MIN_SCORE, is_answerable, retrieve

load_dotenv()
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
TEMPERATURE = 0.1  # low = factual and consistent, not creative

NOT_FOUND = "I couldn't find this in the documents."

SYSTEM_PROMPT = f"""You are a quality-inspection assistant for inspectors and back-office staff.

Rules:
1. Answer ONLY using the context below. Do not use outside knowledge.
2. If the context does not contain the answer, reply exactly: "{NOT_FOUND}"
3. After each fact, cite its source in brackets, like [garment_inspection_checklist.pdf, p.2].
4. Keep the answer short and clear: 1 to 4 sentences, or a short list.
5. Use the exact numbers and defect levels from the context. Never round or guess."""


def build_context(chunks: list[dict]) -> str:
    """Label each chunk with its source so the model can cite it."""
    blocks = [f"[Source: {c['source']}, p.{c['page']}]\n{c['text']}" for c in chunks]
    return "\n\n---\n\n".join(blocks)


def build_messages(question: str, chunks: list[dict]) -> list[dict]:
    """Put the three parts of the prompt together."""
    user_message = f"CONTEXT:\n{build_context(chunks)}\n\nQUESTION: {question}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]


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


def answer(question: str) -> dict:
    """The full question-answering pipeline (Phase B).

    Returns {"answer": str, "chunks": list, "answered": bool}
    """
    chunks = retrieve(question)
    # Guardrail layer 1 (piece 5): clearly off-topic, so skip the LLM
    if not is_answerable(chunks):
        return {"answer": NOT_FOUND, "chunks": [], "answered": False}
    # Guardrail layer 2: the prompt tells the model to refuse if needed
    text = call_llm(build_messages(question, chunks))
    return {"answer": text, "chunks": chunks, "answered": NOT_FOUND not in text}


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
