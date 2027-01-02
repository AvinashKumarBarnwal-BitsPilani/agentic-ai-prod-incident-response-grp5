"""Writes audit entries and runs tool calls through the tool-call guardrail. Owner: M1."""
from datetime import datetime, timezone

from contracts.audit import AuditEntry
from contracts.state import IncidentState
from incident_agent import components


# Write one entry to the audit log
def record(state: IncidentState, node: str, event: str, decision: str = "n/a", reason: str = "",
           actor: str = "agent", **detail) -> None:
    components.log(AuditEntry(ts=datetime.now(timezone.utc), run_id=state["run_id"],
                              incident_id=state["incident_id"], node=node, event=event, actor=actor,
                              decision=decision, reason=reason, detail=detail))


def allowed(state: IncidentState, node: str, tool: str, args: dict) -> bool:
    """Check a read tool or A2A call and record the decision."""
    decision = components.check_tool_call(tool, args, state)
    event = "guardrail_block" if decision.verdict == "block" else (
        "a2a_call" if tool.startswith("a2a:") else "tool_call")
    record(state, node, event, decision.verdict, decision.reason, tool=tool, args=args)
    return decision.verdict != "block"


def read_tool(state: IncidentState, node: str, tool: str, args: dict) -> dict | None:
    """Call a read tool. A failure is recorded as a gap and returns None, so the run continues."""
    if not allowed(state, node, tool, args):
        return None
    try:
        return components.call_read_tool(tool, args)
    except Exception as error:
        record(state, node, "tool_call", reason=f"{tool} failed: {type(error).__name__}", tool=tool)
        return None
