"""Tool-call guardrail: deterministic, NOT LLM-based. Owner: M4.

Rules: tool in ALLOWED_TOOLS; rollback only if approval.approved, approved_by is a
listed approver for the service (rag.get_owner) and to_version exists in list_deploys.
"""
from contracts.guardrails import GuardDecision
from contracts.state import IncidentState


def check_tool_call(tool: str, args: dict, state: IncidentState) -> GuardDecision:
    raise NotImplementedError
