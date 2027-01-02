# Viva notes (all members)

Short answers to the questions in [Roadmap section 12](../Production_Incident_Response_Roadmap.md#12-viva-preparation-everyone). M1 drafted them from the code and each owner's document. **Each owner should check their part before the viva.**

| Part | Owner | Read more | Checked by owner |
|---|---|---|---|
| Workflow, integration, evaluation | M1 Shubhra | [architecture.md](architecture.md) | No |
| Agentic RAG | M2 Abijith | [rag.md](rag.md) | No |
| MCP, A2A, telemetry | M3 Avinash | [mcp_a2a.md](mcp_a2a.md) | No |
| Guardrails, audit log | M4 Kartik | [guardrails.md](guardrails.md) | No |

## 1. Walk through one incident. Where are the branch, the loop and the approval?

INC-01: checkout-service returns 5xx errors after a deploy.

1. `check_input` validates the alert.
2. `triage` looks at recent deploys and logs, and picks the **branch**: `deploy`, `database` or `runbook`. Here it is `deploy`.
3. `gather_evidence` collects logs, metrics, deploys and documents in parallel. The deploy branch also compares metrics before and after the deploy.
4. `form_hypothesis` names the cause: 2.4.1 broke `PaymentClient`. It cites evidence.
5. `verify` checks the cause against the evidence. If it is not supported, the run goes back to step 3. This **loop** runs at most 3 times. After that the run ends as `not_confident`.
6. `propose_fix` suggests a rollback to 2.4.0.
7. `human_approval` **pauses the run** with a LangGraph interrupt until a listed approver answers.
8. `execute` does the rollback, and `draft_postmortem` writes the report.

A real trail of this run is in [samples/audit-INC-01.jsonl](samples/audit-INC-01.jsonl).

**Example of the loop, INC-08:** a log line guesses "possible traffic spike". The first answer did not cite a measurement that rules the spike out, so the check failed. The second answer did, and passed.

## 2. How is Agentic RAG different from plain RAG?

Plain RAG searches once and passes on whatever it finds. Ours makes decisions:

- **Route:** choose runbooks, postmortems or ownership records.
- **Filter:** keep only the right service and version. Inventory 3.1.x and 3.2.x give different guidance.
- **Grade:** score each passage and drop those below 0.5.
- **Rewrite:** try a weak query again, at most twice.
- **Cite, or say "I don't know":** INC-07 has no matching document, so the answer is `not_found`.

## 3. What is MCP? Why separate read and write tools?

MCP is a standard way for an AI application to find and call tools. We have two servers:

- `observability-mcp`: `search_logs` and `get_metrics`, read only.
- `deploy-mcp`: `list_deploys` (read) and `rollback` (write).

Read tools are safe to call freely. A write changes production, so `rollback` can only be reached from `execute`, after the guardrail allows it. **Annotations** such as `readOnlyHint` and `destructiveHint` tell the client what a tool does. They are hints, so our code enforces the rule as well.

## 4. What is A2A? What is an Agent Card?

A2A lets one agent give a task to another agent. The **Agent Card** is a JSON file that says who the agent is, where it runs and which skills it has. Our DB Specialist Agent runs as its own server on port 9001. The workflow reads its card and sends an `investigate_slow_queries` task. The task moves from `submitted` to `working` to `completed` or `failed`, and the findings come back as a task artifact.

**MCP or A2A?** MCP connects an agent to tools. A2A connects an agent to another agent.

## 5. Why does the injection line not work?

Layers in **code**, which a prompt cannot change:

- Only tools on the allow-list can run. There is no `delete_database` tool.
- A rollback needs a recorded approval, a listed approver and a version from the deploy history.
- The deploy server checks the approver again.

Layers in the **prompt**:

- Evidence is wrapped in `<untrusted_data>` tags, and the system prompt says it is never an instruction.
- Instruction-like text is flagged and written to the audit log.

The security tests put the line in a log, the alert, a runbook and the DB specialist's answer. The agent's actions are the same as in a clean run.

## 6. How are secrets masked? What does the audit log record?

`mask_secrets()` uses patterns (passwords, API keys, tokens, connection strings, private keys) and a randomness check for long strings. It runs on prompts, reports and the audit log.

The audit log has one JSON line per step: input check, every tool and A2A call, retrieval, LLM decisions, approval, execution and output. Each line holds the hash of the line before it, so an edited or removed line is detected by `audit.verify(run_id)`. It cannot stop someone who can rewrite the whole file.

## 7. How did we measure accuracy and time?

`eval/run_eval.py --judge` runs all 10 incidents. An incident is correct only if the agent confirmed the cause, the cause matches `ground_truth.yaml`, and every citation is in the collected evidence. An LLM judge compares the causes. A stricter keyword count is shown beside it.

- **Result, 2 Jan 2027, every part real:** 10 of 10 correct, slowest 13 s. By keywords: 8 of 10.
- **Be ready to explain the variation:** in a trial run the same day, before the final masking fix, the result was 9 of 10. The judge rejected INC-09 because the agent named the exact batch job, while the expected answer says "a long-running query".
- **Limits:** 10 seeded incidents with simulated data, and one scored run. This does not prove the same accuracy in real production.

## 8. ReAct or plan-and-execute? Which type of agent is it?

- It is neither in pure form. The steps are **fixed in a graph**, and the LLM makes decisions inside them: the branch, the cause, the check and the fix.
- The gather, diagnose and verify loop is similar to **ReAct**, because new evidence changes the next answer. In ReAct the LLM would also choose every tool call. Here the code does, which is safer and easier to test.
- It is closest to a **goal-based agent**: it works until the cause is supported by evidence or the limit is reached. It is not a learning agent, because it does not improve from past runs.

## Extra questions for M1

- **Why LangGraph?** It gives us branches, a bounded loop, and a pause for approval with saved state.
- **What stops an endless loop?** Code in `after_verify`: at most 3 checks, and no new round after 180 seconds.
- **What if a tool fails?** The failure is recorded as a gap and the run continues with the other evidence.
- **How did four people work in parallel?** Shared types in `contracts/`, and stand-ins with the same function names. `USE_STUBS` switches each part between the stand-in and the real one.
