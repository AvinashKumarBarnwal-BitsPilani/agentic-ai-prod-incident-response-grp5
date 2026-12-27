---
doc_id: runbook-reporting-locks
doc_type: runbook
service: reporting-service
versions: ["2.2.x"]
symptoms: ["dashboard hangs","p99 latency","lock contention"]
owner_team: analytics
---
## Diagnosis
When reports hang and dashboard latency rises, ask the DB specialist for the lock wait graph. Identify the blocking transaction and distinguish a long-running query from its waiters.

## Cancel blocker
Have the DBA confirm the blocking query is safe to cancel, cancel it and ensure the transaction releases its locks. Set a reporting statement timeout and verify queue depth and p99 return to baseline.
