---
doc_id: pm-2026-10-reporting-lock
doc_type: postmortem
service: reporting-service
versions: ["2.2.x"]
symptoms: ["lock waits","slow reports"]
owner_team: analytics
---
## Root cause
A long-running export held a lock and stalled dashboard queries. The DBA cancelled the export and imposed a query timeout.
