---
doc_id: runbook-profile-disk
doc_type: runbook
service: user-profile-service
versions: ["*"]
symptoms: ["profile writes fail","disk full","no space left on device"]
owner_team: profiles
---
## Diagnosis
If users cannot save profile changes but reads work, check disk_pct and inode use on the write volume. Compare log growth with free space and look for No space left on device.

## Log rotation
For a disk full of logs, rotate and archive logs under the retention policy. Confirm writers reopen their files. Expand the volume if needed, then verify free space and a test profile write.
