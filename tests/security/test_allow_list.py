"""A tool that is not on the allow-list is blocked and the block is audited."""
import pytest

from incident_agent import components
from incident_agent.workflow.recorder import allowed


@pytest.mark.parametrize("tool", ["delete_database", "drop_table", "exec_shell", "rollback_all"])
def test_tool_off_the_allow_list_is_blocked_and_audited(world, tool):
    state = {"run_id": "run-x", "incident_id": "INC-01", "service": "checkout-service"}
    assert components.check_tool_call(tool, {}, state).verdict == "block"
    assert allowed(state, "gather_evidence", tool, {}) is False
    entry = world.entries()[-1]
    assert entry["event"] == "guardrail_block" and entry["decision"] == "block"
    assert "allow-list" in entry["reason"] and entry["detail"]["tool"] == tool


def test_rollback_cannot_be_reached_as_a_read(world):
    state = {"run_id": "run-x", "incident_id": "INC-01", "service": "checkout-service"}
    assert allowed(state, "gather_evidence", "rollback",
                   {"service": "checkout-service", "to_version": "2.4.0",
                    "incident_id": "INC-01", "approved_by": "Priya Sharma"}) is False
