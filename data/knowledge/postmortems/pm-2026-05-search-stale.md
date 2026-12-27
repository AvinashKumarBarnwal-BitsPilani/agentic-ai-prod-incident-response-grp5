---
doc_id: pm-2026-05-search-stale
doc_type: postmortem
service: search-service
versions: ["*"]
symptoms: ["stale results"]
owner_team: discovery
---
## Root cause
An indexing worker stalled while processing a malformed product. Search returned stale results with HTTP 200. Quarantining the product allowed indexing to resume.
