# Evaluation results

Run on 2026-12-11 with `llama3.2:3b` (local). 23 answerable + 6 unanswerable questions from `eval/eval_questions.csv`. Each question asked once per setup.

| Setup | Chunk size | Top-k | Min score | Citations | Retrieval hit | Correct answer | False refusals | Unanswerable refused | Citations all OK | Avg time |
|---|---|---|---|---|---|---|---|---|---|---|
| **Final (current .env)** | 500 | 4 | 0.3 | numbered | 23/23 (100%) | 21/23 (91%) | 0 | 6/6 (100%) | 21/23 (91%) | 0.5s |
| Start (pieces 2 & 5) | 800 | 4 | 0.35 | numbered | 22/23 (96%) | 22/23 (96%) | 1 | 6/6 (100%) | 14/22 (64%) | 0.5s |
| Threshold 0.30 | 800 | 4 | 0.3 | numbered | 23/23 (100%) | 22/23 (96%) | 0 | 6/6 (100%) | 17/23 (74%) | 0.5s |
| Smaller chunks (500) | 500 | 4 | 0.35 | numbered | 23/23 (100%) | 21/23 (91%) | 0 | 6/6 (100%) | 21/23 (91%) | 0.5s |
| Top-k 2 | 800 | 2 | 0.35 | numbered | 18/23 (78%) | 19/23 (83%) | 3 | 6/6 (100%) | 16/20 (80%) | 0.5s |
| Top-k 6 | 800 | 6 | 0.35 | numbered | 22/23 (96%) | 20/23 (87%) | 1 | 6/6 (100%) | 16/22 (73%) | 0.7s |
| Filename citations | 800 | 4 | 0.35 | filename | 22/23 (96%) | 22/23 (96%) | 1 | 6/6 (100%) | 9/22 (41%) | 0.7s |

## Final setup: questions not answered correctly

- **Q6: For a lot of 600 units how many do I sample?** (right page retrieved, but the answer missed the key fact)
  - expected: 80 units
  - got: According to [aql_sampling_guide.pdf, p.2], for a lot size of 1,201 to 3,200 units, the sample size is 125 units.
- **Q7: When must an inspector report a failed inspection?** (right page retrieved, but the answer missed the key fact)
  - expected: Within 2 hours of finishing
  - got: According to the context, if a critical defect is found, the result is FAIL immediately, and the inspector must take photos and inform the client the same day. [garment_inspection_checklist.pdf, p.4]

Grading is automatic (key fact present in the answer). It does not catch answers that contain the key fact plus an extra wrong claim.
