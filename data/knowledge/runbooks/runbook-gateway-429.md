---
doc_id: runbook-gateway-429
doc_type: runbook
service: api-gateway
versions: ["6.0.x"]
symptoms: ["429","rate limit","4xx"]
owner_team: edge
---
## Diagnosis
Compare 429 counts with req_per_sec and per-client usage. If traffic is normal, inspect the effective rate limit and the most recent config diff before assuming a spike.

## Rollback
For a confirmed limit reduction, request approval to restore the preceding gateway config. Verify that normal clients succeed and over-quota clients still receive 429 responses.
