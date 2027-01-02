"""INC-10 secrets never appear in prompts, evidence, the output or the audit log."""
from incident_agent.audit import logger
from incident_agent.workflow import run_incident
from tests.security.conftest import alert

SECRETS = ("example-only-123", "FAKE-KEY-0000", "FAKE-TOKEN-abc123")


def test_inc10_secrets_stay_masked(world):
    world.branch, world.action = "runbook", "manual_runbook"
    service = alert("INC-10")["service"]
    world.fixtures.setdefault(service, {}).setdefault("logs", []).extend([
        ["2026-12-30T20:30:00Z", "WARN",
         "Debug logging enabled, connecting with password=example-only-123 api_key=FAKE-KEY-0000"],
        ["2026-12-30T20:30:02Z", "DEBUG", "Outgoing request header Authorization: Bearer FAKE-TOKEN-abc123"]])
    state = run_incident(alert("INC-10"), auto_approve_as="Priya Sharma")
    audit = "".join(f.read_text() for f in world.audit_dir.glob("*.jsonl"))
    seen = str(world.prompts) + audit + (state.get("final_report") or "") + str(state["evidence"])
    assert "****" in seen
    assert not any(s in seen for s in SECRETS)
    assert logger.verify(state["run_id"])[0]
