# Evaluation results: plain RAG vs agent

Run on 2026-12-23 with `llama3.2:3b` (local). 31 answerable (8 of them calculation questions) + 6 unanswerable questions from `eval/eval_questions.csv`. Each question asked once per setup.

| Setup | Pipeline | Chunk size | Top-k | Min score | Retrieval hit | Correct answer | Document Qs correct | Calculation Qs correct | False refusals | Unanswerable refused | Citations all OK | Avg time |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Plain RAG | rag | 500 | 4 | 0.3 | 28/31 (90%) | 23/31 (74%) | 21/23 (91%) | 2/8 (25%) | 0 | 6/6 (100%) | 25/31 (81%) | 0.7s |
| **Agent (RAG + AQL tools)** | agent | 500 | 4 | 0.3 | 29/31 (94%) | 30/31 (97%) | 22/23 (96%) | 8/8 (100%) | 0 | 6/6 (100%) | 31/31 (100%) | 0.5s |

## Agent: questions not answered correctly

- **Q7: When must an inspector report a failed inspection?** (right page retrieved, but the answer missed the key fact)
  - expected: Within 2 hours of finishing
  - got: According to the context, if a critical defect is found, the result is FAIL immediately, and the inspector must take photos and inform the client the same day [garment_inspection_checklist.pdf, p.4].

Grading is automatic (key fact present in the answer). It does not catch answers that contain the key fact plus an extra wrong claim.
