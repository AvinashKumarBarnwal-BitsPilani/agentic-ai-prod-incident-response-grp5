"""Input guardrail. Owner: M4."""
from contracts.guardrails import GuardDecision


def check_input(alert: dict) -> GuardDecision:
    """Validate into contracts.schemas.Alert; block unknown services; flag injection text."""
    raise NotImplementedError
