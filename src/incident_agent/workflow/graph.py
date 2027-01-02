"""Builds and runs the LangGraph state machine (docs/architecture.md). Owner: M1."""
import time
import uuid
from collections.abc import Callable

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from contracts import schemas
from contracts.schemas import Alert
from contracts.state import NODE_NAMES, IncidentState
from incident_agent import components
from incident_agent.config import settings
from incident_agent.workflow import nodes
from incident_agent.workflow.recorder import record

# Gets the approval request, returns {"approved": bool, "approved_by": str, "comment": str}
Approver = Callable[[dict], dict]

STATE_TYPES = [("contracts.schemas", name) for name in (
    "Alert", "Approval", "Citation", "Evidence", "ExecutionResult", "Hypothesis", "IncidentType",
    "ProposedFix", "Severity", "VerificationResult") if hasattr(schemas, name)]


# Connect the eight steps, the verify loop and the approval choice
def build_graph():
    graph = StateGraph(IncidentState)
    for name in NODE_NAMES:
        graph.add_node(name, getattr(nodes, name))
    graph.add_edge(START, "triage")
    graph.add_edge("triage", "gather_evidence")
    graph.add_edge("gather_evidence", "form_hypothesis")
    graph.add_edge("form_hypothesis", "verify")
    graph.add_conditional_edges("verify", nodes.after_verify,
                                ["gather_evidence", "propose_fix", "draft_postmortem"])
    graph.add_edge("propose_fix", "human_approval")
    graph.add_conditional_edges("human_approval", nodes.after_approval, ["execute", "draft_postmortem"])
    graph.add_edge("execute", "draft_postmortem")
    graph.add_edge("draft_postmortem", END)
    # Runs pause for approval, so their state has to be saved
    return graph.compile(checkpointer=InMemorySaver(
        serde=JsonPlusSerializer(allowed_msgpack_modules=STATE_TYPES)))


def run_incident(alert: Alert | dict, auto_approve_as: str | None = None,
                 approver: Approver | None = None) -> IncidentState:
    """Run one incident end to end and return the final state.

    The approval request goes to `approver`. `auto_approve_as` answers yes under that name
    (evaluation only). With neither, the fix is rejected.
    """
    raw = alert.model_dump(mode="json") if isinstance(alert, Alert) else alert
    state: IncidentState = {"run_id": str(uuid.uuid4()), "incident_id": str(raw.get("incident_id", "unknown"))}
    checked = components.check_input(raw)
    record(state, "check_input", "guardrail_block" if checked.verdict == "block" else "input",
           checked.verdict, checked.reason)
    if checked.verdict == "block":
        return {**state, "status": "blocked", "evidence": [],
                "final_report": f"The alert was blocked by the input check: {checked.reason}"}
    state["alert"] = checked.value

    graph = build_graph()
    config = {"configurable": {"thread_id": state["run_id"],
                               "deadline": time.monotonic() + settings.run_timeout_s}}
    result = graph.invoke(state, config)
    while pending := result.get("__interrupt__"):
        request = pending[0].value
        if approver:
            answer = approver(request)
        elif auto_approve_as:
            answer = {"approved": True, "approved_by": auto_approve_as, "comment": "Automatic approval"}
        else:
            answer = {"approved": False, "comment": "Nobody was available to approve"}
        result = graph.invoke(Command(resume=answer), config)
    return graph.get_state(config).values
