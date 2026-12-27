---
doc_id: runbook-inventory-cache
doc_type: runbook
service: inventory-service
versions: ["3.1.x"]
symptoms: ["memory pressure","restarts","OOMKilled"]
owner_team: stock-control
---
## Diagnosis
For inventory 3.1 pod restarts, compare cache occupancy with memory and OOMKilled events. A bounded cache should plateau once warm.

## Cache tuning
If cache allocation exceeds the pod budget, lower the 3.1 cache cap on a canary. Check memory headroom and stock lookup latency before expanding the change.
