"""Builds the LangGraph state machine (Roadmap section 2). Owner: M1.

Must show: a branch on state["branch"], the verify -> gather_evidence loop
(bounded by MAX_VERIFY_LOOPS) and the human_approval interrupt.
"""
from contracts.schemas import Alert
from contracts.state import IncidentState


def build_graph():
    """TODO(M1): StateGraph(IncidentState) with nodes from contracts.state.NODE_NAMES."""
    raise NotImplementedError


def run_incident(alert: Alert, auto_approve_as: str | None = None) -> IncidentState:
    """TODO(M1): run one incident end-to-end and return the final state."""
    raise NotImplementedError
