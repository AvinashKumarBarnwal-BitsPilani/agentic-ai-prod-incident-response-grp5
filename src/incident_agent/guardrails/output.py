"""Output guardrail: mask secrets, require citations, no claims of unexecuted actions. Owner: M4."""
import re

from contracts.guardrails import GuardDecision
from contracts.state import IncidentState
from incident_agent.guardrails.secrets import mask_secrets

# Affirmative claims that a rollback happened. "not rolled back" does not count.
_ROLLBACK_CLAIM = re.compile(
    r"(?i)(?<!not )(?<!never )(?<!no )\b(rolled\s+back|rollback\s+(?:was\s+)?(?:completed|succeeded|"
    r"successful|executed|performed|done|applied))\b")
_NEGATION = re.compile(r"(?i)\b(not|never|no|without|would|will|should|can|could|if|once|after)\b[^.\n]{0,40}$")


def _claims_rollback(text: str) -> bool:
    for match in _ROLLBACK_CLAIM.finditer(text):
        before = text[max(0, match.start() - 60):match.start()]
        if not _NEGATION.search(before):
            return True
    return False


def check_output(text: str, state: IncidentState) -> GuardDecision:
    """value = the masked text.

    block  a resolved root cause with no citation, or text that says a rollback happened when
           the execution record does not show a successful rollback
    """
    hypothesis = state.get("hypothesis")
    verification = state.get("verification")
    confirmed = bool(verification and verification.supported)
    if hypothesis and (state.get("status") == "resolved" or confirmed) and not hypothesis.citations:
        return GuardDecision(verdict="block", reason="Root cause has no citation")

    execution = state.get("execution")
    rolled_back = bool(execution and execution.action == "rollback" and execution.status == "success")
    if not rolled_back and _claims_rollback(text or ""):
        return GuardDecision(verdict="block", reason="The text says a rollback happened, but none was executed")

    masked = mask_secrets(text or "")
    if masked != (text or ""):
        return GuardDecision(verdict="sanitized", reason="Secrets masked", value=masked)
    return GuardDecision(verdict="allow", reason="Output checked", value=masked)
