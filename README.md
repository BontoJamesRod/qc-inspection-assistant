# QC Inspection Assistant (RAG)

An AI assistant that answers quality-inspection questions from company documents, with page-level sources. It runs fully locally: no API key, and documents never leave the computer.

![An inspection: defects are logged with their rule and counted, and the result beside them shows each level against its limit](docs/screenshot.jpg)

## The problem

Inspectors and back-office staff work from hundreds of pages of checklists, sampling tables and client packaging rules. Finding the right rule takes time, and different people read the same rule differently. In quality control, every decision must also be traceable to a document.

This assistant lets someone ask a question in their own words and get a short answer with the exact document and page it came from. If the documents don't cover the question, it says so instead of guessing.

**Why not just ask a chatbot?** The same local model, asked without documents, said AQL might mean "American Quality Laboratories". With this system it answers "Acceptance Quality Limit" and cites the page (`eval/before_after_rag.py`).

## How it works

```
Phase A: prepare the library (src/ingest.py, run once)
  PDFs -> load pages -> split into chunks -> embed (384 numbers each) -> ChromaDB

Phase B: answer a question (src/server.py)
  question -> embed -> find the 4 closest chunks -> score check -> LLM answer -> cited answer
```

| Step | File | What it does |
|---|---|---|
| 1. Load | `src/loader.py`, `src/layout.py` | Reads each PDF page, including tables and columns, and keeps its file name and page number |
| 2. Chunk | `src/chunker.py` | Splits each page into ~500-character chunks with overlap, cutting at natural breaks. Chunks never cross pages, so each has one exact page number |
| 3. Embed | `src/embedder.py` | Turns text into vectors with `all-MiniLM-L6-v2`, so search works by meaning, not exact words |
| 4. Store | `src/store.py` | Saves chunks, vectors and metadata in a local ChromaDB collection |
| 5. Retrieve | `src/retrieve.py` | Finds the top-k chunks for a question; refuses early if the best match is too weak |
| 6. Generate | `src/generate.py` | Prompts the local LLM to answer only from the retrieved chunks, cite them, and refuse otherwise |
| 7. Sources | `src/sources.py` | Lists the sources and checks every citation the model wrote |
| 8. Interface | `web/`, `src/server.py` | The pages, in plain HTML, CSS and JavaScript, and the small server behind them (see below) |
| 9. Evaluation | `eval/run_eval.py` | Grades the system on a fixed question set and compares settings |
| 10. Agent | `src/agent.py`, `src/read_numbers.py`, `src/aql_settings.py`, `src/aql_table.py`, `src/tools.py` | Sends sample-size and pass/fail questions to exact AQL calculators (see below) |
| 11. Your documents | `src/library.py`, `src/ocr.py` | Checks, saves and indexes PDFs added in the app, and reads scanned pages |
| 12. Follow-ups | `src/followup.py` | Turns "What about 2,000?" into a complete question (see below) |
| 13. Whole rule | `src/rules.py` | Quotes the exact rule when an answer leaves part of it out (see below) |
| 14. Report | `src/report.py` | Makes an inspection report as a PDF, and saves the chat as a file |
| 15. Inspections | `src/inspections.py` | Saves inspections and logged defects in a small database file (SQLite), and calculates their result |
| 16. Page view | `src/page_view.py` | Draws the real page of a document and finds where a rule stands on it |

## Calculator tools: code decides, not the model

The evaluation showed the model reading the wrong row of the AQL sample-size table (a lot of 600 units: it said 50, the table says 80). Looking up a table row and comparing counts is a job for code, so those questions go to exact calculators:

| Tool | What it does |
|---|---|
| `aql_sample_plan` | Exact sample size and accept/reject numbers from the AQL table |
| `judge_inspection` | Exact PASS/FAIL, with the check for each defect level |
| `search_documents` | Everything else goes to the RAG pipeline above |

```
question has a lot size and defect counts -> calculator, no model involved
question has only a lot size              -> model picks: calculator or documents
anything else                             -> score check -> RAG pipeline (pieces 5-7)
```

**Why the model no longer touches the verdict.** In the first version the model passed the numbers and phrased the result. Asked "Does a lot of 600 with 6 major defects pass?", the calculator returned FAIL and the model wrote "The inspection passes." For lots outside the table, it made up an answer. The evaluation set didn't contain these cases, so the score was still 100%. Now:

- **Fixed rules read the numbers** (`src/read_numbers.py`), including "twenty-one major", "minor: 15", "1 crit" and "3.5k units".
- **Code writes the answer**, so it can't contradict the calculation.
- **Unclear means ask.** Every defect level you mention must match one clear number. Two possible lot sizes, two counts for one level, or an AQL without a defect type: it asks and gives no verdict. If you leave a level out and the rest is within the limits, the result is "Not final", never PASS.

**A bug this fixed.** An earlier version skipped a level it couldn't read. "Lot of 600, 2 majors and 1 crit" became 0 critical and PASS. The new rules were tried on 36,288 generated sentences: 29,151 read right, 7,137 answered with a question, 0 read wrong. Those sentences come from my own patterns, so real wording can still surprise it.

**Other lots, levels and AQLs.** The sample company guide covers lots of 281 to 35,000 units at Level II with AQL 0 / 2.5 / 4.0. For everything else the calculator uses the general ISO 2859-1 / ANSI Z1.4 table (single sampling, normal inspection): lots from 2 units, all seven inspection levels, AQL 0.10 to 10. The answer then says it doesn't come from the company guide.

I couldn't check that table against the official standard, which is paid. It comes from several public copies. One of them differed in 15 cells; I followed the others, because only they fit the table's regular pattern, and a test checks that pattern. A 2026 edition of the standard exists and wasn't compared. **Check the limits against your own copy before a real inspection.**

Measured on 31 answerable questions (8 of them calculations) and 6 unanswerable ones ([`eval/results_agent.md`](eval/results_agent.md), three runs on 2026-12-23; the file shows the last one):

| | Plain RAG | With calculators |
|---|---|---|
| Calculation questions correct | 25 to 50% | **100% (8/8)** |
| Document questions correct | 91% | **96%** |
| Real questions wrongly refused | 0 to 1 | **0** |
| Unanswerable questions refused | 6/6 | **6/6** |
| Answers with every citation correct | 80 to 93% | **94 to 100% (29 to 31 of 31)** |
| Average time per answer | 0.7 s | **0.4 s** |

The model's wording changes between runs, so the table gives the range. The offline tests in `tests/test_agent.py` keep every wording that has gone wrong before.

## Follow-up questions

"What about 2,000?", "And with 11 minor?" and "Why?" work, because `src/followup.py` turns each follow-up into one complete question first. The page shows it ("Understood as: ..."), so a wrong guess is visible.

- **Numbers are combined by code.** Before this, "And if I found 6 major defects?" went to the model, which judged the lot by itself.
- **Document questions are rewritten by the model.** A rewrite with a number nobody mentioned is rejected.

| 15 held-back conversations ([`eval/followups.csv`](eval/followups.csv), one run) | Correct |
|---|---|
| Without memory | 4 |
| With follow-ups | **14** (all 8 about numbers) |

The miss: "And for heavier ones?" after a drop test question lost the drop test. Only the last question is remembered, not the whole chat.

## When an answer skips the exception

Asked "Is a seam considered broken if it is shorter than 1 cm?", the model says no and stops, although the same rule calls it a minor defect in hidden areas. Two prompts that told it to read further made its other answers worse (22 of 24 correct fell to 17 and 20), so code does it: `src/rules.py` finds the numbered rule the question is about, and notices when the answer skips one of its levels or limits. The page always shows the closest rule above the AI's explanation; the table below was measured on rules quoted because something was skipped.

| 28 held-back questions ([`eval/hard_questions.csv`](eval/hard_questions.csv), 3 runs) | Before | After |
|---|---|---|
| Exceptions: the model's answer is right | 9-10 of 12 | 10 of 12 |
| Exceptions: right, or the rule is quoted under it | not shown | **12 of 12** |
| Unusual wording: answered | 7 of 8 | 7 of 8 |
| Not in the documents: refused | 8 of 8 | 8 of 8 |

The model itself is not better: it still called a missing manual a major defect in every run, above a quoted rule that says minor. The quote also appears under some answers that were already right.

## The app

The first interface was a chat page made with Streamlit. An inspector's work isn't a chat, so the app is now built around an inspection.

- **Inspections.** Enter the order and lot size, and the app says how many units to check. Log each defect by picking the rule it breaks, then count with + and −. The result beside it updates every time: Not final, Pass or Fail.
- **Ask.** The answer is on the left. On the right is the real page of the document, with the rule marked on it.
- **Documents.** Add, open and remove PDFs.

How it behaves:

- **The result is never saved, only the counts.** It is calculated again each time, so an old PASS can't stay next to new numbers.
- **Not final until the whole sample is checked.** Only a failure can be final earlier, because checking more units can't undo it.
- **The app doesn't choose between levels.** If a rule says both major and minor, the inspector has to pick one.
- **Quick taps are all counted.** Each + is sent as "one more", not as a new total. A test sends 40 at the same time.
- **Green and red only mean pass and fail**, and the word is always there too.
- **The report** is a PDF with the result, the limits, each defect with its rule, and the notes.

![An answer: the rule is quoted on the left and marked on the document page on the right](docs/screenshot_ask.jpg)

This picture shows why the rule comes first. The AI's explanation is wrong here: it says that a seam under 1 cm is no defect, while the rule above it says minor.

**Private by design.** Everything runs on this computer, and the pages load nothing from the internet. The server only accepts connections from the same computer, and refuses changes that come from another website. There is no login, so it shouldn't be opened to a network. This also means that the phone layout can't be used from a real phone yet.

## Your own documents

Add PDFs on the Documents page and ask about them straight away. They are stored in `data/my_docs/`, which Git ignores, and never leave the computer. Damaged and password-protected files are refused with a reason. Uploading a file with the same name replaces the old version.

**Scanned pages are read on your computer too** (OCR with [RapidOCR](https://github.com/RapidAI/RapidOCR)), at about 2 seconds a page and up to 60 scanned pages per file. Because OCR can misread a number:

- An answer that cites a scanned page says so and asks you to check the original.
- Text the reader isn't sure about becomes "(unclear)", so a sentence never looks complete when it isn't.
- Sideways and upside-down pages are turned first. Without that, every word was right but the lines came out in reverse order. My first measurement counted words only and scored those pages 99.8%, so it now checks the order too.

Measured on the sample documents turned into simulated scans ([`eval/results_ocr.md`](eval/results_ocr.md)):

| Scan | Words right and in order | Numbers right |
|---|---|---|
| Clean, tilted 2 degrees, blurry, or 75 dpi | 99.5% or more | 178/178 |
| Upside down or sideways | 99.8% | 178/178 |
| 50 dpi (very low quality) | 67.9%, mostly words stuck together | 178/178 |

These are simulated. Stamps, handwriting, folds and shadows weren't tested, so expect worse on real scans.

**Tables and columns.** A PDF stores only where each piece of text goes, so a table can lose its headers. `src/layout.py` uses the places and drawn lines to write each row as "Flaw: Oil stain; Zone A: Not allowed; Zone C: 6 mm", and reads columns one after the other. If a number on the page is missing from the result, the normal reader does that page.

| Questions about pages with tables or columns, asked twice ([`eval/layouts`](eval/layouts)) | Before | After |
|---|---|---|
| Practice questions | 42 of 46 | 44 of 46 |
| Held-back questions | 46 of 54 | **49 of 54** |

That is a small gain, because the model often coped with the unordered text. The reader itself was also tried on 640 random tables: 1 came out wrong (so tight that its columns touched) and 10 lost their header names or a cell's place. All of these files were made for testing. Real factory PDFs haven't been tried.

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
- **Two-layer refusal.** A similarity threshold (0.30) blocks clearly off-topic questions without calling the LLM. Some questions look related but aren't covered (for example "What is the inspection fee for a factory audit?"), and the prompt rule catches those. Just below it (0.20 to 0.30), a question still counts if the best passage has all its key words, which lets "What should a rating label show?" (0.284) through but not "How long does a lab test take?" (0.292). The threshold was first set at 0.35 from 10 questions. The larger evaluation found a real question scoring 0.32, so it was lowered, and off-topic questions were still all refused.
- **Citation checker.** Every inline citation is checked: was that page actually retrieved, and do the numbers in the sentence appear on it? Wrong citations are shown to the user as warnings that point to the right page, instead of being hidden. 14 offline tests.
- **Feedback loop.** "Report a wrong answer" saves the question, answer and sources (`feedback/feedback.jsonl`). Reported answers are candidates for new evaluation questions.

## Limitations and next steps

- **Reasoning errors in document answers.** Table lookups are now handled by the calculator tools, but document answers can still be wrong even when the right page is retrieved: the model picked a nearby rule instead of the one asked about, and in manual tests listed major defects as "critical". A larger model (for example 7–8B, or an online model) is the next thing to test.
- **The AQL table isn't checked against the official standard.** Double sampling and tightened or reduced inspection aren't covered: the app says so and gives no verdict.
- **Grading checks that the key fact is present.** It does not catch an extra wrong claim inside an otherwise correct answer. An LLM-as-judge or human review would cover that.
- **Small, clean documents.** The four sample PDFs are fictional and well structured. Tables on scanned or rotated pages, check boxes that are drawn, and tables with almost no space between columns can still lose their headers.
- **The small model can miss an exception or get a level wrong.** The quoted rule above the answer is the part to trust. It needs numbered rules ("3.1 ..."), so documents without them get no quote.
- **Unusual wording can still be refused.** The key word check fixed the one known case, but changed nothing in the held-back questions.
- **Scans were only tested with simulated pages.** Handwriting isn't supported, and a rebuild with `ingest.py` reads every scan again.
- **One computer, no accounts.** Inspections are in `data/inspections.db` on one computer, without a backup or a list of who changed what. Use from a phone or by a team needs a login first.
- **English wording only for counts.** The number rules know "critical", "major" and "minor". Other wording gets a question back, not a guess.

## Run it

Requirements: Python 3.12 and [Ollama](https://ollama.com).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull llama3.2:3b
copy .env.example .env

python src/ingest.py          # build the library
python src/server.py          # open the app in the browser
```

Other tools:

```powershell
python src/retrieve.py "What counts as a broken seam?"   # see which chunks are found
python src/sources.py "How should zippers be tested?"    # answer + sources + citation check
python src/agent.py "For a lot of 600 units how many do I sample?"  # agent + tool trace
python tests/run_all.py                                  # all 641 tests, no Ollama needed
python eval/run_followups.py test                        # follow-up accuracy (needs Ollama)
python eval/run_hard_questions.py test                   # exceptions and refusals (needs Ollama)
python eval/run_layouts.py dev                           # tables and columns (needs Ollama)
python eval/run_ocr.py                                   # scan accuracy, a few minutes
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
web/                    the pages of the app
eval/                   evaluation set, runner, experiments, results
tests/                  tests that need no language model; GitHub runs them on every push to main
docs/                   screenshots
```

## Sample data

`data/sample_docs/` contains fictional inspection documents (garments, AQL sampling, electronics, packaging) written for this project for a made-up company. They contain no real company data.

## Tech stack

Python · pypdf · LangChain text splitters · sentence-transformers · ChromaDB · Ollama (llama3.2:3b) · Starlette · SQLite · plain HTML, CSS and JavaScript
