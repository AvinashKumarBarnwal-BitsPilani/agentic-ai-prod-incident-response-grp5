"""Append-only audit log: one JSON line per AuditEntry in <AUDIT_DIR>/<run_id>.jsonl. Owner: M4.

Every line is masked with mask_secrets() before it is written. Lines are hash-chained:
each carries the SHA-256 of the previous line, so an edited or deleted line breaks the chain
(verify() finds it).
"""
import hashlib
import json
import re
import threading
from pathlib import Path

from contracts.audit import AuditEntry
from incident_agent.config import settings
from incident_agent.guardrails.secrets import mask_secrets

GENESIS = "0" * 64
_lock = threading.Lock()
_last_hash: dict[str, str] = {}
_SAFE_ID = re.compile(r"[^A-Za-z0-9._-]")


def path_for(run_id: str, folder: str | None = None) -> Path:
    return Path(folder or settings.audit_dir) / f"{_SAFE_ID.sub('_', run_id) or 'run'}.jsonl"


def _tail_hash(path: Path) -> str:
    if not path.exists() or path.stat().st_size == 0:
        return GENESIS
    last = path.read_text(encoding="utf-8").rstrip("\n").rsplit("\n", 1)[-1]
    try:
        return json.loads(last).get("hash", GENESIS)
    except json.JSONDecodeError:
        return GENESIS


def _digest(prev: str, body: str) -> str:
    return hashlib.sha256((prev + body).encode("utf-8")).hexdigest()


def log(entry: AuditEntry) -> None:
    """Append one masked, hash-chained line. Never rewrites earlier lines."""
    path = path_for(entry.run_id)
    body = mask_secrets(entry.model_dump_json())
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        key = str(path.resolve())
        prev = _last_hash.get(key) or _tail_hash(path)
        record = {**json.loads(body), "prev_hash": prev}
        record["hash"] = _digest(prev, json.dumps(record, sort_keys=True))
        with open(path, "a", encoding="utf-8") as file:
            file.write(json.dumps(record, sort_keys=True) + "\n")
        _last_hash[key] = record["hash"]


def read(run_id: str, folder: str | None = None) -> list[dict]:
    path = path_for(run_id, folder)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def verify(run_id: str, folder: str | None = None) -> tuple[bool, str]:
    """Check the hash chain. Returns (ok, reason)."""
    prev = GENESIS
    for n, record in enumerate(read(run_id, folder), 1):
        stored = record.pop("hash", None)
        if record.get("prev_hash") != prev:
            return False, f"line {n}: chain broken (a line was removed or reordered)"
        if _digest(prev, json.dumps(record, sort_keys=True)) != stored:
            return False, f"line {n}: content changed"
        prev = stored
    return True, "chain intact"
