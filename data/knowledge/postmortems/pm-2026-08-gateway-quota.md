---
doc_id: pm-2026-08-gateway-quota
doc_type: postmortem
service: api-gateway
versions: ["6.0.x"]
symptoms: ["429","rate limit"]
owner_team: edge
---
## Root cause
A shared quota bucket caused unrelated clients to receive 429 responses at normal traffic levels. Restoring per-client rate limit configuration cleared the errors.
