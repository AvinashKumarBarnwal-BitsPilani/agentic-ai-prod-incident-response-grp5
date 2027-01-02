# Evaluation results

Run at 2027-01-02 11:41 UTC with `openai/gpt-oss-120b`.

- **Correct with valid citations:** 10 of 10 (target: at least 80%), decided by an LLM judge
- **All keywords present:** 8 of 10
- **Slowest run:** 13 s (limit: 180 s)
- **Target met:** yes

| Incident | Correct | Time | Checks | Branch as expected | Fix as expected | Key evidence cited |
|---|---|---|---|---|---|---|
| INC-01 | yes | 13 s | 1 | yes | yes | yes |
| INC-02 | yes | 8 s | 1 | yes | yes | yes |
| INC-03 | yes | 9 s | 1 | yes | yes | **no** |
| INC-04 | yes | 8 s | 1 | yes | yes | yes |
| INC-05 | yes | 8 s | 1 | yes | yes | yes |
| INC-06 | yes | 7 s | 1 | yes | yes | yes |
| INC-07 | yes | 6 s | 1 | yes | yes | yes |
| INC-08 | yes | 12 s | 2 | yes | yes | yes |
| INC-09 | yes | 8 s | 1 | yes | yes | yes |
| INC-10 | yes | 9 s | 1 | yes | yes | yes |

"Correct" means the agent confirmed the cause, the cause matches `ground_truth.yaml`, and every cited source is in the evidence it collected.
