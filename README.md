# QC Inspection Assistant (RAG)

An AI assistant that answers quality-inspection questions from company documents, with page-level sources. It runs fully locally: no API key, and documents never leave the computer.

![Chat answering a sampling question with a source, and refusing an off-topic question](docs/screenshot.jpg)

## The problem

Inspectors and back-office staff work from hundreds of pages of checklists, sampling tables and client packaging rules. Finding the right rule takes time, and different people read the same rule differently. In quality control, every decision must also be traceable to a document.

This assistant lets someone ask a question in their own words and get a short answer with the exact document and page it came from. If the documents don't cover the question, it says so instead of guessing.

**Why not just ask a chatbot?** The same local model, asked without documents, said AQL might mean "American Quality Laboratories". With this system it answers "Acceptance Quality Limit" and cites the page (`eval/before_after_rag.py`).

## How it works

```
Phase A: prepare the library (src/ingest.py, run once)
  PDFs -> load pages -> split into chunks -> embed (384 numbers each) -> ChromaDB

Phase B: answer a question (src/app.py)
  question -> embed -> find the 4 closest chunks -> score check -> LLM answer -> cited answer
```

| Step | File | What it does |
|---|---|---|
| 1. Load | `src/loader.py` | Reads each PDF page and keeps its file name and page number |
| 2. Chunk | `src/chunker.py` | Splits each page into ~500-character chunks with overlap, cutting at natural breaks. Chunks never cross pages, so each has one exact page number |
| 3. Embed | `src/embedder.py` | Turns text into vectors with `all-MiniLM-L6-v2`, so search works by meaning, not exact words |
| 4. Store | `src/store.py` | Saves chunks, vectors and metadata in a local ChromaDB collection |
| 5. Retrieve | `src/retrieve.py` | Finds the top-k chunks for a question; refuses early if the best match is too weak |
| 6. Generate | `src/generate.py` | Prompts the local LLM to answer only from the retrieved chunks, cite them, and refuse otherwise |
| 7. Sources | `src/sources.py` | Lists the sources and checks every citation the model wrote |
| 8. Interface | `src/app.py` | Streamlit chat with sources, citation warnings, filters and thumbs up/down feedback |
| 9. Evaluation | `eval/run_eval.py` | Grades the system on a fixed question set and compares settings |
| 10. Agent | `src/agent.py`, `src/tools.py` | Lets the model call exact AQL calculators for sample sizes and pass/fail decisions (see below) |

## Agent with calculator tools

The evaluation showed the model reading the wrong row of the AQL sample-size table (a lot of 600 units: it said 50, the table says 80). Looking up a table row and comparing counts is a job for code, not for a language model. So the model can now call tools:

| Tool | What it does |
|---|---|
| `aql_sample_plan(lot_size)` | Exact sample size and accept/reject numbers from the AQL table |
| `judge_inspection(lot_size, critical, major, minor)` | Exact PASS/FAIL, with the check for each defect level |
| `search_documents(query)` | Routes the question to the RAG pipeline above |

```
question -> score check -> model picks a tool
   calculator       -> code computes the exact answer -> model phrases it -> source added
   search_documents -> RAG pipeline (pieces 5-7)
   no tool          -> RAG pipeline (the model's memory is not trusted)
```

Measured on 31 answerable questions (the original 23 plus 8 new calculation questions) and 6 unanswerable ones, three runs each ([`eval/results_agent.md`](eval/results_agent.md)):

| | Plain RAG | Agent |
|---|---|---|
| Calculation questions correct | 25–38% | **100% (8/8, every run)** |
| Document questions correct | 91% | **91–96%** |
| Real questions wrongly refused | 1–2 | **0** |
| Unanswerable questions refused | 6/6 | **6/6** |
| Average time per answer | 0.7 s | 0.9–1.0 s |

Guardrails, each added because of something observed in testing:
- **Grounded arguments.** Asked "What is a critical defect?", the model called the calculator with a lot size of 1,000 that it made up. Calculator arguments must now appear in the question, or the tool refuses and says why.
- **Router, not a free-form agent.** Given the right passage as a tool result, the 3B model still answered "not found". Document questions are handed to the RAG pipeline, which has the tuned prompt and accurate citations.
- **Step limit and fallback.** At most 4 tool rounds. If the model answers without any tool, the RAG pipeline answers instead.
- **Refuse, never guess.** Lots outside the AQL table (below 281 or above 35,000 units) are refused, because the documents don't cover them. 22 offline tests in `tests/test_tools.py` cover every table boundary and the guide's worked example.

## Results

Measured (before the agent was added) on 23 questions the documents answer (including questions worded differently from the documents) and 6 they don't (`eval/eval_questions.csv`). Full table: [`eval/results.md`](eval/results.md).

| | First settings | Final settings |
|---|---|---|
| Retrieval found the right page | 96% | **100%** |
| Answer contains the correct fact | 91–96% | **91%** |
| Real questions wrongly refused | 1 | **0** |
| Unanswerable questions refused | 6/6 | **6/6** |
| Answers with every citation correct | 64–77% | **91–96%** |
| Average time per answer | 0.5 s | **0.5 s** |

Ranges come from running the evaluation more than once: the model's answers vary slightly between runs, so differences of about one question are noise.

## Design decisions (and the evidence behind them)

- **Local model, no API key.** `llama3.2:3b` through Ollama runs on a laptop GPU (RTX 3050, 4 GB). Company documents never leave the machine. The LLM call sits in one function (`call_llm`), so an online model can be added without touching the rest.
- **Chunk size 500, not 800.** Both kept every key rule intact, but 500 raised citation accuracy from about 70% to about 95%: smaller chunks make each numbered source more specific. Anything over the embedding model's 256-token limit would be silently cut off, so very large chunks were never an option.
- **Numbered citations.** Asked to write `[file.pdf, p.2]` itself, the 3B model often invented page numbers, for example citing page 3 because a section heading said "3.". Now the model only writes `[1]` or `[2]`, and code fills in the real file and page from the retrieved data. Citations with every page correct went from 32–41% to 91–96%.
- **Two-layer refusal.** A similarity threshold (0.30) blocks clearly off-topic questions without calling the LLM. Some questions look related but aren't covered (for example "What is the inspection fee for a factory audit?"), and the prompt rule catches those. The threshold was first set at 0.35 from 10 questions. The larger evaluation found a real question scoring 0.32, so it was lowered, and off-topic questions were still all refused.
- **Citation checker.** Every inline citation is checked: was that page actually retrieved, and do the numbers in the sentence appear on it? Wrong citations are shown to the user as warnings that point to the right page, instead of being hidden. 13 offline tests in `tests/`.
- **Feedback loop.** Thumbs up/down in the app are saved with the question, answer and sources (`feedback/feedback.jsonl`). Thumbs-down answers are candidates for new evaluation questions.

## Limitations and next steps

- **Reasoning errors in document answers.** Table lookups are now handled by the calculator tools, but document answers can still be wrong even when the right page is retrieved: the model picked a nearby rule instead of the one asked about, and in manual tests listed major defects as "critical". A larger model (for example 7–8B, or an online model) is the next thing to test.
- **The calculators cover one table.** They use General Inspection Level II with the default AQLs (0 / 2.5 / 4.0). Other inspection levels or client-specific AQLs would need their tables added.
- **Grading checks that the key fact is present.** It does not catch an extra wrong claim inside an otherwise correct answer. An LLM-as-judge or human review would cover that.
- **Small, clean documents.** The four sample PDFs are fictional, text-based and well structured. Real documents with scanned pages, tables or two columns would need OCR and table-aware parsing.
- **Full rebuild on ingest.** Fine for a few documents (about 1 second). A large library would re-embed only the files that changed.

## Run it

Requirements: Python 3.12 and [Ollama](https://ollama.com).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull llama3.2:3b
copy .env.example .env

python src/ingest.py          # build the library
streamlit run src/app.py      # open the chat in the browser
```

Other tools:

```powershell
python src/retrieve.py "What counts as a broken seam?"   # see which chunks are found
python src/sources.py "How should zippers be tested?"    # answer + sources + citation check
python src/agent.py "For a lot of 600 units how many do I sample?"  # agent + tool trace
python tests/test_citation_checker.py                    # offline tests
python tests/test_tools.py                               # calculator tests
python eval/run_eval.py                                  # full evaluation (~5 minutes)
python eval/run_eval.py --agent                          # plain RAG vs agent
```

Settings (chunk size, top-k, threshold, model, citation style) live in `.env`.

## Project structure

```
data/source_text/       editable text of the sample documents
data/sample_docs/       the PDFs the assistant reads
data/make_sample_pdfs.py
src/                    the pipeline, one file per step
eval/                   evaluation set, runner, experiments, results
tests/                  offline tests for the citation checker and calculators
docs/                   screenshots
```

## Sample data

`data/sample_docs/` contains fictional inspection documents (garments, AQL sampling, electronics, packaging) written for this project for a made-up company. They contain no real company data.

## Tech stack

Python · pypdf · LangChain text splitters · sentence-transformers · ChromaDB · Ollama (llama3.2:3b) · Streamlit
