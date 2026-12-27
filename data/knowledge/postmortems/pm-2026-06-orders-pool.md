---
doc_id: pm-2026-06-orders-pool
doc_type: postmortem
service: orders-service
versions: ["4.3.x"]
symptoms: ["connection pool","timeouts"]
owner_team: commerce
---
## Root cause
Cancelled order requests held connections until pool exhaustion. Order creation timed out. Releasing abandoned sessions restored capacity and a cleanup handler prevented recurrence.
