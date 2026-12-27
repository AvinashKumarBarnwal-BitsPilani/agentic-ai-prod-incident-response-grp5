---
doc_id: runbook-orders-pool
doc_type: runbook
service: orders-service
versions: ["4.3.x"]
symptoms: ["order creation timeout","connection pool exhaustion"]
owner_team: commerce
---
## Diagnosis
For order creation timeouts compare db_conn_in_use with the connection pool limit. Ask the DB specialist for acquisition wait times, idle sessions and open transactions.

## Release connections
If the pool is exhausted, ask the DBA to release confirmed abandoned idle connections. Raise pool size only within the database connection budget across all replicas. Verify acquisition latency and order creation recover.
