# Evaluation results

Run at 2026-12-25 10:49 UTC with `openai/gpt-oss-120b`.

> **Not a real result.** These parts used stand-ins with made-up data: rag, mcp, a2a, guardrails, audit.

- **Correct with valid citations:** 10 of 10 (target: at least 80%), decided by an LLM judge
- **All keywords present:** 9 of 10
- **Slowest run:** 7 s (limit: 180 s)
- **Target met:** not measured, because stand-ins were used

| Incident | Correct | Time | Checks | Branch as expected | Fix as expected | Key evidence cited |
|---|---|---|---|---|---|---|
| INC-01 | yes | 6 s | 1 | yes | yes | yes |
| INC-02 | yes | 5 s | 1 | yes | yes | yes |
| INC-03 | yes | 6 s | 1 | yes | yes | **no** |
| INC-04 | yes | 6 s | 1 | yes | yes | yes |
| INC-05 | yes | 6 s | 1 | yes | yes | yes |
| INC-06 | yes | 7 s | 1 | yes | yes | yes |
| INC-07 | yes | 6 s | 1 | yes | yes | yes |
| INC-08 | yes | 7 s | 1 | yes | yes | **no** |
| INC-09 | yes | 6 s | 1 | yes | yes | yes |
| INC-10 | yes | 7 s | 1 | yes | yes | yes |

"Correct" means the agent confirmed the cause, the cause matches `ground_truth.yaml`, and every cited source is in the evidence it collected.
