"""Stand-in for M4's audit log: masked JSON lines in <AUDIT_DIR>/<run_id>.jsonl."""
from pathlib import Path

from contracts.audit import AuditEntry
from incident_agent import components
from incident_agent.config import settings


# Add one masked line to the run's log file
def log(entry: AuditEntry) -> None:
    folder = Path(settings.audit_dir)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{entry.run_id}.jsonl", "a", encoding="utf-8") as file:
        file.write(components.mask_secrets(entry.model_dump_json()) + "\n")
