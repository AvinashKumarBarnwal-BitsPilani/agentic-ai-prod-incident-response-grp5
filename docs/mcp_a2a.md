# MCP servers and the A2A DB Specialist Agent

**Owner:** M3 (Avinash, 2025paml613)

M3 gives the workflow its tools and its second agent:

| Part | What it is | Rubric |
|---|---|---|
| `observability-mcp` | MCP server: `search_logs`, `get_metrics` (read only) | MCP: at least two servers, read and write separated |
| `deploy-mcp` | MCP server: `list_deploys` (read), `rollback` (write) | MCP |
| MCP client | Connects the workflow to both servers. Rollback only through the guardrail. | MCP |
| DB Specialist Agent | A separate agent with its own Agent Card, called through an A2A task | A2A: a second agent called through a task |
| Seeded data | Logs, metrics and deploys (`data/telemetry`), database telemetry (`data/db`) | Diagnosis accuracy |

## 1. How it fits together

```mermaid
flowchart LR
    subgraph WF["Workflow (M1)"]
        G["gather_evidence"]
        X["execute"]
    end
    GR{{"check_tool_call (M4)"}}
    subgraph CL["MCP client (M3)"]
        R["call_read_tool"]
        W["call_write_tool"]
    end
    subgraph S1["observability-mcp (subprocess)"]
        SL["search_logs · readOnly"]
        GM["get_metrics · readOnly"]
    end
    subgraph S2["deploy-mcp (subprocess)"]
        LD["list_deploys · readOnly"]
        RB["rollback · destructive"]
    end
    TEL[("data/telemetry")]
    A2AC["A2A client (M3)"]
    subgraph AG["DB Specialist Agent (HTTP :9001)"]
        CARD["Agent Card"]
        EX["investigate_slow_queries"]
    end
    DBD[("data/db")]

    G --> R
    R -- "MCP over stdio" --> SL & GM & LD
    X --> W --> GR
    GR -- "allow" --> RB
    SL & GM & LD --> TEL
    G -- "database branch" --> A2AC
    A2AC -- "1. GET card" --> CARD
    A2AC -- "2. SendMessage → task" --> EX
    EX --> DBD
```

## 2. MCP

**MCP (Model Context Protocol, revision 2026‑07‑28)** standardises how an AI application reaches tools:

- The **host** is our LangGraph workflow.
- The **client** inside it keeps one connection per **server**.
- Each server describes its tools: name, JSON Schema of the arguments, and **annotations** such as `readOnlyHint` and `destructiveHint`.

The LLM never speaks MCP. The workflow decides which tools to call, and the client makes the calls.

### Tools

| Server | Tool | Annotations | Arguments | Returns |
|---|---|---|---|---|
| `observability-mcp` | `search_logs` | readOnly, idempotent | `service, start, end, level?, query?, limit=200` | `{service, count, total_matches, truncated, lines[]}`. With more matches than `limit`, the **newest** lines are returned. |
| `observability-mcp` | `get_metrics` | readOnly, idempotent | `service, metric (enum), start, end, step_s=60` | `{service, metric, unit, points[{ts, value}]}` |
| `deploy-mcp` | `list_deploys` | readOnly, idempotent | `service, since` | `{deploys[]}` newest first |
| `deploy-mcp` | `rollback` | **destructive**, not read only | `service, to_version, incident_id, approved_by` | `{status: rolled_back \| rejected, from_version, to_version, rollback_id, message}` |

- Results are sent as **structured content** (a typed JSON object) and as text.
- Bad input becomes an MCP tool error (`isError: true`). Enum arguments are rejected by the schema before our code runs.

### Read/write separation: four layers

1. **Two servers.** Logs and metrics live on a server that has no write tool at all.
2. **Annotations.** `rollback` is the only tool marked destructive.
3. **The client.** `call_read_tool()` accepts a tool only if our contract lists it as read **and** the server marks it read only. `call_write_tool()` accepts only contract write tools marked destructive, and calls the tool-call guardrail (M4) first.
4. **The server itself.** `rollback` checks again that `approved_by` is a listed approver of the service (`data/knowledge/ownership.yaml`), that `incident_id` is set, and that `to_version` is in the deploy history and is not the running version. A test bypasses the guardrail and shows the server still refuses.

The rollback is **simulated**. It is recorded in `data/db/deploy_state.json` (git-ignored) and never changes the deploy history, so every eval run starts the same way.

### The client: a sync workflow, async MCP

The workflow is synchronous and gathers evidence from a thread pool. The MCP SDK is async, and its sessions must stay open in one task. The client runs one background thread with an asyncio loop:
- That thread holds one long-lived session per server. Each server runs as a subprocess over stdio.
- On the first call it does the handshake and `tools/list`, then routes each tool by name.
- Calls from any thread are handed to that loop.
- The servers are stopped at exit.

```mermaid
sequenceDiagram
    participant W as Workflow thread
    participant C as MCP client (loop thread)
    participant O as observability-mcp
    participant D as deploy-mcp
    W->>C: call_read_tool("search_logs", args)
    Note over C,D: first call only: start both, initialize (2026-07-28), tools/list
    C->>O: tools/call search_logs
    O-->>C: structured result
    C-->>W: dict
    W->>C: call_write_tool("rollback", args, state)
    C->>C: check_tool_call (M4) → allow
    C->>D: tools/call rollback
    D->>D: re-check approver, version, incident
    D-->>C: {status: rolled_back, rollback_id: rb-0001}
    C-->>W: dict
```

## 3. A2A: the DB Specialist Agent

**A2A (Agent2Agent, version 1.0)** lets one agent delegate work to another agent that runs independently.
- **Agent Card:** the other agent describes itself, listing its skills, where to call it, and which protocol binding and version it uses.
- **Task:** the work is sent as a message, which creates a task with a lifecycle (`submitted → working → completed`, or `rejected` / `failed`). Results come back as **artifacts**.

MCP versus A2A: with MCP, a client calls a *tool*. With A2A, an agent hands a *task* to another *agent*, which decides how to do it.

### Agent Card

Served at `/.well-known/agent-card.json` ([agent_card.json](../src/incident_agent/a2a/db_specialist/agent_card.json)):

| Field | Value |
|---|---|
| name | DB Specialist Agent |
| supportedInterfaces | `{url: DB_SPECIALIST_URL, protocolBinding: JSONRPC, protocolVersion: 1.0}` |
| capabilities | streaming false, push notifications false |
| input / output modes | `application/json` |
| skill | `investigate_slow_queries`: input `DBInvestigationRequest`, output a `DBFindings` artifact |

### One task, step by step

```mermaid
sequenceDiagram
    participant W as Workflow (database branch)
    participant C as A2A client
    participant A as DB Specialist Agent
    W->>C: investigate(DBInvestigationRequest)
    C->>A: GET /.well-known/agent-card.json
    A-->>C: Agent Card (skill investigate_slow_queries)
    C->>A: SendMessage (data part = request)
    Note over A: task submitted → working
    A->>A: analyse data/db (stats, plans, sessions, pool)
    Note over A: artifact "db_findings", task completed
    A-->>C: Task (COMPLETED + artifact)
    C-->>W: DBFindings
```

- **Bad input:** an unknown service, an empty window, or a message without the request data part ends the task as **REJECTED**, with the reason in the status message.
- **Internal errors:** these end the task as **FAILED**.
- **What the workflow sees:** the client raises `A2ATaskError`, and the workflow records the gap and continues without database evidence.

### What the agent does

[analysis.py](../src/incident_agent/a2a/db_specialist/analysis.py) is rule-based on purpose: deterministic, fast (0.1–0.2 s) and explainable. It reads the latest snapshot in the requested window and checks, in order:

| Check | Rule | Example |
|---|---|---|
| Lock contention | one session blocks ≥ 5 others | INC‑09: session 4417 (`INSERT INTO report_archive SELECT …`) blocks 38 |
| Connection pool exhausted | pool full and ≥ 30% *idle in transaction* | INC‑05: 100/100, 72 idle in transaction |
| Missing index | a query became ≥ 10× slower (≥ 500 ms), **and** `EXPLAIN QUERY PLAN` on an in-memory SQLite copy of the schema shows a full `SCAN` | INC‑02: `q-17` 12 → 4034 ms, `SCAN transactions`, migration 0051 dropped `idx_transactions_customer` |
| none | none of the above | the other 7 incidents |

Each citation carries the A2A task ID, `db_specialist:<service>:task-<id>#finding-N`, so a report can be traced back to the task.

## 4. Seeded data

The seeded data is **generated** by deterministic scripts. Don't edit it by hand. Formats are in [data/telemetry/README.md](../data/telemetry/README.md) and [data/db/README.md](../data/db/README.md).

```sh
python scripts/generate_telemetry.py    # logs.jsonl, metrics.csv, deploys.json per incident
python scripts/generate_db.py           # schema.sql, query_stats, sessions, pool, schema_changes
```

- **Planted on purpose:** the injection line in INC‑01, misleading "traffic spike" warnings in INC‑08, and **fake** secrets in INC‑10.
- **Consistency:** each alert's metric equals its `observed` value at `fired_at`. The pool's `in_use` equals the telemetry metric `db_conn_in_use`.
- **Healthy services:** services without a database problem have healthy database data.

## 5. How to run

Select the real components in `.env`:

```dotenv
USE_STUBS=guardrails,audit
```

Terminal 1, the DB Specialist Agent (it must be running for the database branch):

```sh
python -m incident_agent.a2a.db_specialist         # serves on DB_SPECIALIST_URL, default http://localhost:9001
```

Terminal 2:

```sh
python -m incident_agent run --incident INC-02     # missing index, through MCP + A2A
python eval/run_eval.py                            # all 10 incidents
```

The MCP servers need no terminal: the client starts them as subprocesses. To look at them yourself:

```sh
npx @modelcontextprotocol/inspector python -m incident_agent.mcp_servers.observability.server
```

### Tests (no API key needed)

```sh
python -m pytest tests/unit/test_telemetry.py tests/unit/test_db_seed.py \
    tests/unit/test_observability_mcp.py tests/unit/test_deploy_mcp.py \
    tests/unit/test_mcp_client.py tests/unit/test_db_specialist.py -q
```

| File | Checks |
|---|---|
| `test_telemetry.py` | data format, windows, versions vs deploys, alert values, plants, determinism |
| `test_db_seed.py` | schema validity, pool = telemetry, the three DB problems, healthy elsewhere |
| `test_observability_mcp.py` | the store, the tools over MCP in-process, a real stdio subprocess |
| `test_deploy_mcp.py` | annotations, 9 rollback rejections, simulated state, stdio subprocess |
| `test_mcp_client.py` | discovery, read/write split, threads, guardrail, a bypassed guardrail |
| `test_db_specialist.py` | analysis for all 10 incidents, Agent Card, task round trips, rejected tasks, a real server process |

## 6. Results

Eval with real MCP and A2A (`USE_STUBS=guardrails,audit`, 27 Dec): **9 of 10 correct**, slowest run 13 s.
- **INC‑02, 05 and 09** are diagnosed through the DB specialist.
- **The deploy-branch incidents (INC‑01, 04, 06, 08)** are rolled back through `deploy-mcp` to the expected version.
- **INC‑09** reaches the right cause (session 4417's long `INSERT … SELECT` holding locks) but misses the keyword "query" required by its ground truth.

## Related documents

[Architecture](architecture.md) · [Agentic RAG](rag.md) · [Guardrails](guardrails.md) · [Roadmap](../Production_Incident_Response_Roadmap.md)
