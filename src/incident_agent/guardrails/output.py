"""Output guardrail: mask secrets, require citations, no claims of unexecuted actions. Owner: M4."""
from contracts.guardrails import GuardDecision
from contracts.state import IncidentState


def check_output(text: str, state: IncidentState) -> GuardDecision:
    raise NotImplementedError
