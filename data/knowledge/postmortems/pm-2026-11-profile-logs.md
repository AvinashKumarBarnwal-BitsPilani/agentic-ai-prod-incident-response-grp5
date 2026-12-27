---
doc_id: pm-2026-11-profile-logs
doc_type: postmortem
service: user-profile-service
versions: ["*"]
symptoms: ["disk full","failed writes"]
owner_team: profiles
---
## Root cause
Debug logs filled the profile disk and writes failed while reads continued. Rotating logs recovered space and the team added a volume forecast alert.
