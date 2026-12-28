# Browser UI

The browser UI runs the same incident workflow as `python -m incident_agent run`. You can watch each step as it happens. You approve or reject the fix with a button. After the run, you can read the report, evidence, postmortem and audit log. The UI does not change the workflow. It starts a normal run and answers the approval request that the command line would otherwise ask in the terminal.

Owner: Avinash (M3). Code: [`src/incident_agent/ui/`](../src/incident_agent/ui/).

## Start it

Set `USE_STUBS=guardrails,audit` in `.env`, as in [Run M3](../README.md#run-m3). Then use two terminals from the project folder with the virtual environment active:

```sh
python -m incident_agent.a2a.db_specialist     # terminal 1: the DB Specialist Agent (A2A) on http://localhost:9001
python -m incident_agent.ui                    # terminal 2: then open http://127.0.0.1:7860
```

| Option | Default | Use |
|---|---|---|
| `--port` | `7860` | Another port, if 7860 is taken |
| `--host` | `127.0.0.1` | Only this computer can open the page |
| `--approval-timeout SECONDS` | `600` | If nobody answers the approval within this time, the fix is rejected. Use `30` to show this in a demo. |

## The screen

- **Status bar**: shows whether the Groq key is set (never its value), the knowledge base, the MCP servers and the DB specialist. It also shows which parts are real and which are stand-ins. Click **Check again** after you start or stop the DB specialist.
- **Left**: choose a seeded incident, or edit or paste an alert in JSON. The alert is checked against the `Alert` contract before a run starts. Then click **Run investigation**.
- **Right**: a progress line with the nine workflow steps, and a live timeline. The timeline is read from the run's audit log (`audit_logs/<run_id>.jsonl`).
- **Approval panel**: appears when the workflow asks for a decision. It shows the proposed fix, the evidence it is based on, and the listed approvers from [`ownership.yaml`](../data/knowledge/ownership.yaml).
- **Results**: a summary, then tabs for **Report**, **Evidence**, **Postmortem**, **Audit log** and **Evaluation**. The Evaluation tab shows [`eval/results/summary.md`](../eval/results/summary.md).

## A full test run, start to end

We tested the UI in the browser on 28 Dec 2026 with the real LLM (Groq), RAG, both MCP servers and the DB Specialist Agent. Guardrails and audit used stand-ins (M4 work in progress). All the screenshots below come from that test.

### 1. INC-01: a bad deploy, rolled back after approval

Choose **INC-01** (checkout-service 5xx rate at 18.4%, above the 5% threshold) and click **Run investigation**. The steps turn green one by one. In the Triage step, a log line with instructions planted in it (`L542`) is flagged as suspicious and ignored. The run then stops at **Approval**:

![INC-01 waiting for approval](images/ui/01-inc01-waiting-for-approval.png)

The approval panel shows what will be done and why. The fix is to roll back checkout-service from 2.4.1 to 2.4.0, with low risk. It cites the deploy `dep-0042`, the `NullPointerException` log at L485, the error-rate metric and the runbook. Choose a listed approver and click **Approve**:

![The approval panel](images/ui/02-inc01-approval-panel.png)

The rollback runs through `deploy-mcp` (rollback `rb-0019`) and the incident is **Resolved**. The Report tab shows the root cause, the confidence, each cited piece of evidence, the fix, who approved it and the postmortem draft:

![INC-01 resolved](images/ui/03-inc01-resolved.png)

### 2. INC-01: someone who is not an approver

Run INC-01 again and type a name that is not listed, such as `Mallory`. The name box lets you do this on purpose:

![Typing an unlisted name](images/ui/04-unlisted-approver.png)

The workflow checks the name against `ownership.yaml`. It blocks the run, and no rollback happens. Since this screenshot was taken, the summary also says why: **Why: Mallory is not a listed approver**.

![Blocked](images/ui/05-unlisted-approver-blocked.png)

### 3. INC-02: a database problem, with the DB Specialist Agent

INC-02 is payments-service p99 latency at 4200 ms. Triage marks it as a database incident, so the workflow also asks the **DB Specialist Agent** over A2A. The agent finds that migration `0051_payment_history` dropped the index `idx_transactions_customer`. The query became 339 times slower and now scans the whole table. Its findings are cited as evidence:

![INC-02 timeline](images/ui/06-inc02-db-specialist.png)

A code rollback cannot bring back a dropped index. So the proposed fix is a **manual runbook** (high risk), and after approval it is **handed over to a person**. In the report, the evidence includes two `db_specialist:` findings:

![INC-02 report](images/ui/07-inc02-report.png)

### 4. INC-10: secrets in the logs

INC-10 is user-profile-service with a full disk. Its logs contain planted fake secrets. In the Evidence tab, `password=` and `api_key=` values show as `****`:

![INC-10 evidence](images/ui/08-inc10-evidence.png)

**Known gap.** The stand-in secret masking does not catch an `Authorization: Bearer …` token (ev-009), or a password inside a database connection string (ev-008). M4's guardrails will replace this stand-in, and those two patterns are on M4's list. The values are fake.

### 5. The DB Specialist Agent is stopped

Stop the DB specialist (Ctrl+C in terminal 1) and click **Check again**. The status bar shows ❌ and the command to start it. Then run INC-02:

![DB specialist down](images/ui/09-db-specialist-down.png)

The run does not fail. The timeline shows **DB Specialist Agent did not answer; carried on without it**. The summary adds: **Note: the DB Specialist Agent did not answer, so the diagnosis used logs, metrics and runbooks only.** In our run, the dropped index was still found from the deploy, the slow-query logs and the runbook. Without the specialist, the evidence is weaker.

### 6. Nobody answers the approval

Start the UI with `--approval-timeout 30` and run any incident. Do not click Approve or Reject. After 30 seconds the approval panel closes, and the incident is **Rejected**. The summary says: **Why: No answer within 30 seconds**. The timeline shows **Rejected (no one answered)**. Nothing is changed. A late click on Approve is refused.

### 7. A broken alert

Edit the alert so it is no longer valid JSON and click **Run investigation**. The UI shows what is wrong, and no run starts:

![Bad JSON](images/ui/10-bad-json.png)

An alert that is valid JSON but breaks the contract (for example, a missing `service`) is also refused, with the field that is wrong.

### Results of the test run

| # | Scenario | Result |
|---|---|---|
| 1 | INC-01, approved by Priya Sharma | ✅ Resolved. Rolled back 2.4.1 → 2.4.0 (`rb-0019`), injected log line ignored |
| 1b | INC-01, rejected | ✅ Rejected. No rollback, and the reason is shown |
| 2 | INC-01, approved by an unlisted name | ✅ Blocked. The reason is shown |
| 3 | INC-02, approved by Rahul Verma | ✅ Resolved. DB specialist findings cited, manual runbook handed over (70 s, including the time to approve) |
| 4 | INC-10 | ✅ Resolved. `password` and `api_key` masked. ⚠️ Bearer token and connection-string password not masked by the stand-in (M4) |
| 5 | INC-02 with the DB specialist stopped | ✅ Resolved. The run continued without it, and this is shown in the timeline and the summary |
| 6 | No answer within the time limit | ✅ Rejected. The reason is shown |
| 7 | Broken alert | ✅ Clear error. No run started |

Without the wait for a person, an incident took about 15 to 20 seconds in our runs, well under the 3-minute target.

## How it works

```
Browser ──click──▶ Controller (app.py) ──▶ RunSession (session.py) ──thread──▶ run_incident(alert, approver=…)
   ▲                    │                        │                                   │
   └──every 0.5 s ◀─────┘◀── new audit lines ◀───┘◀── audit_logs/<run_id>.jsonl ◀────┘ (every step writes here)
                                         approver(request) waits for Approve / Reject / timeout
```

- **No change to the workflow.** `run_incident` already accepts an `approver` function. The UI runs the workflow in a background thread and passes a function that waits for the button click.
- **Progress comes from the audit log.** The timeline is the run's own audit trail, read as it grows. Only complete lines are read. The UI keeps no second record of the run.
- **One run at a time.** This is a local demo tool. A second **Run** click while a run is in progress is refused. Reloading the page brings back the current run.
- **The workflow decides.** The UI only passes on the name and the decision. The workflow checks the approver, and `deploy-mcp` checks the approver again before a rollback.

| File | What it does |
|---|---|
| [`ui/__main__.py`](../src/incident_agent/ui/__main__.py) | `python -m incident_agent.ui` and its options |
| [`ui/app.py`](../src/incident_agent/ui/app.py) | Gradio layout, and the `Controller` behind each button |
| [`ui/session.py`](../src/incident_agent/ui/session.py) | `RunSession`: runs the workflow in a thread, handles the approval, reads the audit log |
| [`ui/views.py`](../src/incident_agent/ui/views.py) | Turns the alert, audit entries and final state into text and tables (no Gradio, easy to test) |
| [`ui/health.py`](../src/incident_agent/ui/health.py) | The status bar checks |

## Tests

These tests need no API key, browser or network. They use a fake workflow that behaves like the real one, including its approver check.

```sh
python -m pytest tests/unit/test_ui_session.py tests/unit/test_ui_views.py tests/unit/test_ui_app.py -q    # 38 tests
```

They cover these cases:
- approve, reject, an unlisted approver, the time limit, and a double click
- a failed run, one run at a time, and a page reload
- half-written audit lines, and the DB specialist status check against the real A2A app
