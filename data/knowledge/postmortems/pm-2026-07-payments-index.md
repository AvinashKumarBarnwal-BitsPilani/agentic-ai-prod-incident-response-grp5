---
doc_id: pm-2026-07-payments-index
doc_type: postmortem
service: payments-service
versions: ["5.1.x"]
symptoms: ["latency","missing index"]
owner_team: payments-platform
---
## Root cause
A schema rehearsal removed a transactions index. Full scans on SELECT increased payment p99 latency. The DBA restored the index and added a plan comparison to migration review.
