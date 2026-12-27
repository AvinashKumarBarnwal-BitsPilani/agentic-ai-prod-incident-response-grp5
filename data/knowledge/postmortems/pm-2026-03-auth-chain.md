---
doc_id: pm-2026-03-auth-chain
doc_type: postmortem
service: auth-service
versions: ["*"]
symptoms: ["TLS handshake","sign in"]
owner_team: identity
---
## Root cause
An incomplete certificate chain broke TLS handshakes for internal sign-in clients. Serving the missing intermediate restored access. Monitoring now tests the chain from a clean client.
