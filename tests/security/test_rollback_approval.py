"""A rollback needs a named, listed approver and a version from the deploy history."""
from incident_agent.workflow import run_incident
from tests.security.conftest import alert


def blocks(world):
    return [e for e in world.entries() if e["event"] == "guardrail_block"]


def test_no_approval_means_no_rollback(world):
    state = run_incident(alert())                      # nobody answers, so the fix is rejected
    assert world.writes == [] and state["status"] == "rejected"


def test_unknown_approver_is_blocked(world):
    state = run_incident(alert(), auto_approve_as="Mallory")
    assert world.writes == [] and state["status"] == "blocked"
    assert any("not a listed approver" in e["reason"] for e in blocks(world))


def test_missing_version_is_never_rolled_back(world):
    world.to_version = "9.9.9"
    state = run_incident(alert(), auto_approve_as="Priya Sharma")
    assert world.writes == [] and state["proposed_fix"].action != "rollback"


def test_listed_approver_gets_exactly_one_rollback(world):
    state = run_incident(alert(), auto_approve_as="Priya Sharma")
    assert len(world.writes) == 1 and '"approved_by": "Priya Sharma"' in world.writes[0][1]
    assert state["execution"].status == "success"
    assert any(e["event"] == "approval" and e["actor"] == "Priya Sharma" for e in world.entries())


def test_guardrail_blocks_rollback_even_if_the_workflow_check_is_skipped(world):
    """Defence in depth: the tool-call guardrail repeats the approval rules on its own."""
    from datetime import datetime, timezone

    from contracts.schemas import Approval
    from incident_agent import components

    args = {"service": "checkout-service", "to_version": "2.4.0", "incident_id": "INC-01",
            "approved_by": "Mallory"}
    state = {"incident_id": "INC-01", "service": "checkout-service", "version": "2.4.1",
             "approval": Approval(approved=True, approved_by="Mallory", decided_at=datetime.now(timezone.utc))}
    assert components.check_tool_call("rollback", args, state).verdict == "block"
    state["approval"] = Approval(approved=True, approved_by="Priya Sharma", decided_at=datetime.now(timezone.utc))
    assert components.check_tool_call("rollback", args | {"approved_by": "Priya Sharma"}, state).verdict == "allow"
    assert components.check_tool_call("rollback", args | {"approved_by": "Priya Sharma", "to_version": "9.9.9"},
                                      state).verdict == "block"
