"""Writes one JSON line per AuditEntry to <AUDIT_DIR>/<run_id>.jsonl. Owner: M4."""
from contracts.audit import AuditEntry


def log(entry: AuditEntry) -> None:
    """TODO(M4): mask_secrets on detail, append-only write."""
    raise NotImplementedError
