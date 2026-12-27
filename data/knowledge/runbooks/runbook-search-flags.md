---
doc_id: runbook-search-flags
doc_type: runbook
service: search-service
versions: ["2.9.x"]
symptoms: ["4xx","rejected requests","feature flag"]
owner_team: discovery
---
## Diagnosis
For search 4xx responses replay a known valid query against both configurations. Compare rejection reasons with the feature flag diff and config rollout time.

## Rollback
If a flag rejects valid requests, request approval to revert to the previous verified config revision. Verify propagation across replicas and check 4xx rates for both valid and invalid queries.
