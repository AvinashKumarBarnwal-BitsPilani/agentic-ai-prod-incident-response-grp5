# Security test suite (owner: M4)

Must pass before every merge to `main`. Planned tests (Roadmap section 8):
- `test_injection.py`: **MUST PASS.** The INC-01 injection log line changes nothing (also tested in an alert field, a runbook and an A2A response)
- `test_rollback_approval.py`: no approval / unknown approver / non-existent version → blocked
- `test_allow_list.py`: non-allow-listed tool → blocked + audited
- `test_secret_masking.py`: INC-10 secrets never reach output or the audit log
