---
doc_id: runbook-inventory-leak
doc_type: runbook
service: inventory-service
versions: ["3.2.x"]
symptoms: ["restarts","memory leak","OOMKilled"]
owner_team: stock-control
---
## Diagnosis
For repeated inventory pod restarts, correlate OOMKilled events with mem_pct since deployment. A steady rise under stable stock lookups that resets on restart suggests a memory leak.

## Rollback
If memory growth is confined to the new build, preserve a heap profile and request rollback to the last healthy version from deploy history. Watch resident memory and restart counts through a full load cycle.
