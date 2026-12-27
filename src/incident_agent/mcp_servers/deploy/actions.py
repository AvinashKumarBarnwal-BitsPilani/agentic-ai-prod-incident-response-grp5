"""The simulated rollback behind deploy-mcp. Owner: M3.

Nothing real is ever deployed. An accepted rollback is appended to a state file
(data/db/deploy_state.json, git-ignored) as a record of what would have been done. The
deploy history in data/telemetry is never changed, so every eval run starts the same way.

This is the last line of defence: it re-checks the approval on its own, even though the
workflow's tool-call guardrail (M4) has already checked it.
"""
import json
import os
import threading
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import yaml

from incident_agent.mcp_servers import telemetry_store as store

STATE_FILE = Path(os.getenv("DEPLOY_STATE_FILE", store.ROOT / "data" / "db" / "deploy_state.json"))
OWNERSHIP = store.ROOT / "data" / "knowledge" / "ownership.yaml"
_lock = threading.Lock()


@lru_cache
def approvers(service: str) -> frozenset[str]:
    services = yaml.safe_load(OWNERSHIP.read_text(encoding="utf-8"))["services"]
    return frozenset(services.get(service, {}).get("approvers", []))


def _rejected(service: str, to_version: str, message: str, from_version: str | None = None) -> dict:
    return {"status": "rejected", "from_version": from_version, "to_version": to_version,
            "rollback_id": None, "message": message}


def load_state() -> dict:
    if STATE_FILE.is_file():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"rollbacks": []}


def rollback(service: str, to_version: str, incident_id: str, approved_by: str) -> dict:
    """Validate and record a rollback. Returns status "rolled_back" or "rejected" with a reason."""
    if service not in store.folders():
        return _rejected(service, to_version, f"Unknown service: {service}")
    running = store.current_version(service)
    name = (approved_by or "").strip()
    if not name:
        return _rejected(service, to_version, "Rollback needs a named approver", running)
    if name not in approvers(service):
        return _rejected(service, to_version, f"{name} is not an approver for {service}", running)
    if not (incident_id or "").strip():
        return _rejected(service, to_version, "Rollback needs an incident_id", running)
    if to_version == running:
        return _rejected(service, to_version, f"{service} is already running {to_version}", running)
    if to_version not in store.known_versions(service):
        return _rejected(service, to_version, f"{to_version} is not in the deploy history of {service}", running)

    with _lock:
        state = load_state()
        record = {"rollback_id": f"rb-{len(state['rollbacks']) + 1:04d}", "service": service,
                  "from_version": running, "to_version": to_version, "incident_id": incident_id,
                  "approved_by": name, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        state["rollbacks"].append(record)
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return {"status": "rolled_back", "from_version": running, "to_version": to_version,
            "rollback_id": record["rollback_id"],
            "message": f"Simulated rollback of {service} from {running} to {to_version}, approved by {name}"}
