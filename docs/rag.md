# M2 · Incident knowledge retrieval

Run from the repository root after installing the project and requirements. Chroma 1.5.9 or later supports the array filters used for versions.

```sh
python -m incident_agent ingest
python -m pytest tests/unit/test_rag.py -q
```

The current corpus produces 40 chunks from 10 runbooks, 9 postmortems and 10 ownership records. The first run may download MiniLM. If PyTorch cannot import, the default model can run through Chroma's ONNX backend with its own model cache. The index lives in the ignored `.chroma/` directory. Run ingestion again after edits to replace changed sections and remove stale IDs. Choose a fresh `CHROMA_DIR` when changing embedding models.

To use the index in the workflow, set `USE_STUBS=mcp,a2a,guardrails,audit` in `.env` and restart the CLI. The full workflow requires `GROQ_API_KEY`. The default configuration still selects the RAG stand-in.

## How the workflow uses M2

1. Input validation and human approval call `get_owner(service)` directly against `data/knowledge/ownership.yaml`. Unknown names raise `KeyError`. The fictional directory lists Priya Sharma across teams for the evaluation harness.
2. The baseline gather step searches using the alert and any available error context. Verification retries can request missing evidence. The runbook branch also searches runbooks and postmortems separately via `source_hint`. An explicit hint overrides routing.
3. Chroma filters by service, document type and version. For 3.2.0 the order is 3.2.0, 3.2.x, then *. Omitting a version permits all versions. Normalized vectors give exact cosine scores within this small subset. Ownership uses an exact service match.
4. The configured retrieval guard checks candidates before grading. The checkout runbook contains an isolated hostile ticket section for this check. The guardrail stand-in removes it. Only returned, guarded passages can become trusted workflow evidence.
5. With a Groq key, the fast model scores technical passages in one structured request. Without a key, standalone retrieval uses cosine scores. Scores below 0.5 are discarded. If all scores are weak, the search expands symptoms up to twice. A metadata miss or guard block ends immediately. The answer consists of accepted passages with matching citations. Each citation quotes at most 300 characters.

## Demo

```python
import logging
from incident_agent.rag import retrieve

logging.basicConfig(level=logging.INFO)
for query, service, version, hint in [
    ("slow", "payments-service", "5.1.0", None),
    ("checkout 5xx rollback", "checkout-service", "2.4.1", None),
    ("pods restarting", "inventory-service", "3.1.4", "runbook"),
    ("pods restarting", "inventory-service", "3.2.0", "runbook"),
    ("email delivery", "notification-service", "1.5.0", None),
    ("who is on call?", "notification-service", "1.5.0", None),
]:
    result = retrieve(query, service, version, hint)
    print(result.status, result.rewrites, [c.source_id for c in result.citations])
```

Example traces with local MiniLM and the guardrail stand-in. Model scores can vary.

| Query | Trace |
|---|---|
| slow | runbook + postmortem → 3 passages → 0.252 → rewrite to `payments-service symptoms high p99 latency slow` → 0.735 → found, including `runbook:payments-service:runbook-payments-index#diagnosis` |
| checkout 5xx rollback | runbook → sanitized → 2 passages → 0.558 → `runbook:checkout-service:runbook-checkout-5xx#rollback` |
| email delivery | runbook + postmortem → 0 passages → not_found → “I don't know” |

Inventory 3.1.x covers cache tuning and 3.2.x covers leak investigation and rollback. Notification ownership remains available as `ownership:notification-service` even though INC-07 has no matching technical document.
