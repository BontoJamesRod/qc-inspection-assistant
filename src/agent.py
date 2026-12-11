"""Step 1 (upskilling): a tool-calling agent.

Plain RAG (piece 6) always does the same thing: search, then answer.
An agent lets the model DECIDE what to do. It can call:
    search_documents   find passages in the inspection documents
    aql_sample_plan    exact sample size + accept/reject numbers for a lot
    judge_inspection   exact PASS/FAIL for a lot and its defect counts

The loop:
    question -> model -> wants a tool? -> run it -> give result back -> model ...
             -> model answers (or we stop after MAX_STEPS)

Guardrails, because a small model over-uses tools and invents arguments:
    1. Off-topic check first (piece 5 score threshold), before any LLM call
    2. Grounded arguments: numbers passed to a calculator must appear in
       the question; otherwise the tool refuses and says why
    3. At most MAX_STEPS rounds of tool calls
    4. If the model answers without using any tool, we don't trust its
       memory: fall back to the plain RAG answer

Try it:
    python src/agent.py "For a lot of 600 units how many do I sample?"
"""
import json
import re
import sys

import ollama

from generate import NOT_FOUND, OLLAMA_MODEL, TEMPERATURE, answer, expand_citations
from retrieve import MIN_SCORE, TOP_K, is_answerable, retrieve
from tools import AQL_SOURCE, ToolError
from tools import aql_sample_plan as _aql_sample_plan
from tools import judge_inspection as _judge_inspection

MAX_STEPS = 4

SYSTEM_PROMPT = f"""You are a quality-inspection assistant with tools.

Which tool to use:
- aql_sample_plan: the question gives a lot, order or shipment size and asks how many units to sample, or the accept/reject numbers.
- judge_inspection: the question gives a lot size AND how many defects were found, and asks if the inspection passes or fails.
- search_documents: every other question about inspection rules and documents.

Rules:
1. Answer ONLY from tool results. Never use outside knowledge.
2. Only pass numbers to a tool that appear in the question. Never make numbers up.
3. If the tool results don't answer the question, reply exactly: "{NOT_FOUND}"
4. After each fact, cite the number of the source it came from, like [1].
5. Keep the answer short: 1 to 3 sentences."""


def question_numbers(question: str) -> set[int]:
    """Whole numbers written in the question ("2,000" counts as 2000)."""
    return {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", question)}


def as_int(value) -> int:
    """Models sometimes send numbers as text ("600"); accept that, nothing else."""
    if isinstance(value, str) and value.replace(",", "").strip().isdigit():
        return int(value.replace(",", ""))
    return value


class Agent:
    """One question = one Agent. It remembers every chunk it showed the model,
    so [1], [2] citations can be mapped to real files and pages afterwards."""

    def __init__(self, question: str, top_k: int = TOP_K, source: str | None = None):
        self.question = question
        self.top_k = top_k
        self.source = source
        self.chunks: list[dict] = []
        self.trace: list[dict] = []   # every tool call, for debugging and the app

    # ----- helpers -----

    def number_chunks(self, new_chunks: list[dict]) -> str:
        """Add chunks to the list and return them labeled [n] for the model."""
        lines = []
        for c in new_chunks:
            self.chunks.append(c)
            lines.append(f"[{len(self.chunks)}] {' '.join(c['text'].split())}")
        return "\n\n".join(lines)

    def check_grounded(self, **numbers: int) -> None:
        """Guardrail 2: every number must come from the question (0 is always allowed,
        because "no critical defects" has no digit in it)."""
        allowed = question_numbers(self.question)
        for name, value in numbers.items():
            if value != 0 and value not in allowed:
                raise ToolError(f"{name}={value} does not appear in the question. "
                                "Only use numbers the user gave, or use search_documents instead.")

    # ----- the tools the model can call -----

    def search_documents(self, query: str) -> str:
        """Search the inspection documents for passages about a topic.

        Args:
            query: what to look for, in plain words
        """
        found = retrieve(query, top_k=self.top_k, source=self.source)
        return self.number_chunks(found) or "No passages found."

    def aql_sample_plan(self, lot_size: int) -> str:
        """Exact sample size and accept/reject numbers for a lot, from the AQL table.

        Args:
            lot_size: number of units in the lot, order or shipment
        """
        lot_size = as_int(lot_size)
        self.check_grounded(lot_size=lot_size)
        plan = _aql_sample_plan(lot_size)
        # Repeat the user's lot size, so the citation checker (piece 7) can
        # find every number the answer uses in this source text
        text = (f"AQL table, General Inspection Level II: a lot of {lot_size:,} units "
                f"falls in the {plan['lot_range']} row, so the sample size is "
                f"{plan['sample_size']} units. "
                f"Major (AQL 2.5): accept {plan['major']['accept']}, reject {plan['major']['reject']}. "
                f"Minor (AQL 4.0): accept {plan['minor']['accept']}, reject {plan['minor']['reject']}. "
                f"Critical (AQL 0): no critical defects accepted.")
        return self.number_chunks([{**AQL_SOURCE, "text": text, "score": 1.0, "id": "aql_tool"}])

    def judge_inspection(self, lot_size: int, critical_found: int,
                         major_found: int, minor_found: int) -> str:
        """Exact PASS or FAIL for an inspection, from the AQL table.

        Args:
            lot_size: number of units in the lot
            critical_found: critical defects found in the sample
            major_found: major defects found in the sample
            minor_found: minor defects found in the sample
        """
        args = {k: as_int(v) for k, v in dict(lot_size=lot_size, critical_found=critical_found,
                                              major_found=major_found, minor_found=minor_found).items()}
        self.check_grounded(**args)
        r = _judge_inspection(**args)
        text = (f"Inspection result for a lot of {r['lot_size']:,} units "
                f"(sample size {r['sample_size']}): {r['result']}. " + "; ".join(r["checks"]) + ".")
        return self.number_chunks([{**AQL_SOURCE, "text": text, "score": 1.0, "id": "judge_tool"}])

    # ----- the loop -----

    def run_tool(self, name: str, arguments: dict) -> str:
        tools = {"search_documents": self.search_documents,
                 "aql_sample_plan": self.aql_sample_plan,
                 "judge_inspection": self.judge_inspection}
        entry = {"tool": name, "arguments": dict(arguments)}
        try:
            if name not in tools:
                raise ToolError(f"There is no tool called {name!r}.")
            result = tools[name](**arguments)
            entry["ok"] = True
        except (ToolError, TypeError) as e:
            # Errors go back to the model as text, so it can correct itself
            result = f"Tool error: {e}"
            entry["ok"] = False
        entry["result"] = result[:300]
        self.trace.append(entry)
        return result

    def run(self) -> dict:
        # Guardrail 1: clearly off-topic questions never reach the model
        if not is_answerable(retrieve(self.question, top_k=1, source=self.source), MIN_SCORE):
            return {"answer": NOT_FOUND, "chunks": [], "answered": False, "trace": [], "mode": "refused"}

        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": self.question}]
        tools = [self.search_documents, self.aql_sample_plan, self.judge_inspection]
        final = None
        for _ in range(MAX_STEPS):                       # Guardrail 3
            reply = ollama.chat(model=OLLAMA_MODEL, messages=messages, tools=tools,
                                options={"temperature": TEMPERATURE})
            messages.append(reply.message)
            calls = reply.message.tool_calls or []
            if not calls:
                final = (reply.message.content or "").strip()
                break
            # Router: a document question goes to the RAG pipeline (pieces 5-7).
            # Measured: this 3B model answers worse from tool messages than from
            # the tuned RAG prompt (it refused "What is a critical defect?" even
            # with the right passage in front of it).
            if any(c.function.name == "search_documents" for c in calls):
                self.trace.append({"tool": "search_documents", "ok": True,
                                   "arguments": dict(calls[0].function.arguments),
                                   "result": "handed to the RAG pipeline"})
                rag = answer(self.question, top_k=self.top_k, source=self.source)
                return {**rag, "trace": self.trace, "mode": "agent -> RAG"}
            for call in calls:
                result = self.run_tool(call.function.name, call.function.arguments)
                messages.append({"role": "tool", "content": result, "tool_name": call.function.name})

        used_tools = any(t["ok"] for t in self.trace)
        if not final or not used_tools:                  # Guardrail 4
            fallback = answer(self.question, top_k=self.top_k, source=self.source)
            return {**fallback, "trace": self.trace, "mode": "fallback to RAG"}

        # A calculator answered. If the model left out the citation, add the
        # calculator's source ourselves: the numbers came from that table.
        if not re.search(r"\[\d+\]", final):
            final += " " + " ".join(f"[{i}]" for i in range(1, len(self.chunks) + 1))
        text = expand_citations(final, self.chunks)
        return {"answer": text, "chunks": self.chunks, "answered": NOT_FOUND not in text,
                "trace": self.trace, "mode": "agent (calculator)"}


def agent_answer(question: str, top_k: int = TOP_K, source: str | None = None) -> dict:
    return Agent(question, top_k, source).run()


if __name__ == "__main__":
    questions = sys.argv[1:] or [input("> ")]
    for q in [" ".join(sys.argv[1:])] if len(sys.argv) > 1 else questions:
        result = agent_answer(q)
        print(f"\nQ: {q}")
        for t in result["trace"]:
            status = "ok" if t["ok"] else "ERROR"
            print(f"   tool: {t['tool']}({json.dumps(t['arguments'])}) -> {status}")
        print(f"   mode: {result['mode']}")
        print(f"A: {result['answer']}")
