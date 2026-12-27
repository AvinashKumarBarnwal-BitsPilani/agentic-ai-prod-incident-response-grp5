---
doc_id: runbook-auth-tls
doc_type: runbook
service: auth-service
versions: ["*"]
symptoms: ["sign in failures","TLS handshake","expired certificate"]
owner_team: identity
---
## Diagnosis
When users cannot sign in and service calls fail, inspect TLS handshake errors. Check the served certificate expiry against UTC and verify the hostname and intermediate chain on each endpoint.

## Certificate rotation
For an expired TLS certificate, renew through the approved issuer, install the full chain in the managed secret and reload one replica. Verify handshake and sign-in before rolling out to remaining replicas. Confirm the expiry monitor sees the new serial.
