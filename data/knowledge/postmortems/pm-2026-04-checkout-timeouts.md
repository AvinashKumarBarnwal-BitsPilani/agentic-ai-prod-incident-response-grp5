---
doc_id: pm-2026-04-checkout-timeouts
doc_type: postmortem
service: checkout-service
versions: ["*"]
symptoms: ["payment timeouts","504"]
owner_team: payments-platform
---
## Root cause
A payment dependency timed out during a network interruption. Checkout returned 504 across all releases. Restoring connectivity cleared the errors without a deploy.
