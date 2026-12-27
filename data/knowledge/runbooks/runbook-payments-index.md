---
doc_id: runbook-payments-index
doc_type: runbook
service: payments-service
versions: ["5.1.x"]
symptoms: ["p99 latency","slow SELECT","missing index"]
owner_team: payments-platform
---
## Diagnosis
For slow /pay requests compare p99 with migration time. Ask the DB specialist to check whether SELECTs scan transactions and compare the index catalogue with the prior schema.

## Restore index
If a migration removed the transactions index, have the DBA recreate it from reviewed DDL using an online build where supported. A code rollback alone cannot restore it. Refresh statistics and verify the query plan and p99 latency.
