---
doc_id: pm-2026-09-inventory-memory
doc_type: postmortem
service: inventory-service
versions: ["3.2.x"]
symptoms: ["OOMKilled","restarts"]
owner_team: stock-control
---
## Root cause
A canary retained stock lookup results indefinitely. Memory climbed to the pod limit and caused OOMKilled restarts. Rolling back the canary stopped the growth.
