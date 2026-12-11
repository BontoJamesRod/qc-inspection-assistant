# Evaluation results: plain RAG vs agent

Run on 2026-12-11 with `llama3.2:3b` (local). 31 answerable (8 of them calculation questions) + 6 unanswerable questions from `eval/eval_questions.csv`. Each question asked once per setup.

| Setup | Pipeline | Chunk size | Top-k | Min score | Retrieval hit | Correct answer | Document Qs correct | Calculation Qs correct | False refusals | Unanswerable refused | Citations all OK | Avg time |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Plain RAG | rag | 500 | 4 | 0.3 | 28/31 (90%) | 24/31 (77%) | 21/23 (91%) | 3/8 (38%) | 1 | 6/6 (100%) | 26/30 (87%) | 0.7s |
| **Agent (RAG + AQL tools)** | agent | 500 | 4 | 0.3 | 29/31 (94%) | 30/31 (97%) | 22/23 (96%) | 8/8 (100%) | 0 | 6/6 (100%) | 28/31 (90%) | 0.9s |

## Agent: questions not answered correctly

- **Q7: When must an inspector report a failed inspection?** (right page retrieved, but the answer missed the key fact)
  - expected: Within 2 hours of finishing
  - got: According to the context, an inspector must inform the client of a failed inspection immediately, and take photos, on the same day the critical defect is found [garment_inspection_checklist.pdf, p.4].

Grading is automatic (key fact present in the answer). It does not catch answers that contain the key fact plus an extra wrong claim.
