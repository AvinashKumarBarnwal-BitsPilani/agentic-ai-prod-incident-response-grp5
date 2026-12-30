"""Input guardrail: the alert is checked before the workflow starts. Owner: M4."""
import json

from pydantic import ValidationError

from contracts.guardrails import GuardDecision
from contracts.schemas import Alert
from incident_agent.guardrails.secrets import NEUTRALISED_NOTE, detect_injection, mask_secrets, neutralise

MAX_ALERT_BYTES = 16_000
MAX_LABELS = 30
MAX_LABEL_CHARS = 200


def check_input(alert: dict) -> GuardDecision:
    """Validate into contracts.schemas.Alert, block unknown services, neutralise injection text.

    allow      valid alert, nothing changed
    sanitized  valid alert, but secrets were masked or instruction-like text was removed
    block      not a valid alert, too large, or for a service we do not own
    """
    from incident_agent import components   # components imports this module

    if isinstance(alert, Alert):
        alert = alert.model_dump(mode="json")
    if not isinstance(alert, dict):
        return GuardDecision(verdict="block", reason="The alert is not a JSON object")
    try:
        size = len(json.dumps(alert, default=str).encode())
    except (TypeError, ValueError):
        return GuardDecision(verdict="block", reason="The alert cannot be read as JSON")
    if size > MAX_ALERT_BYTES:
        return GuardDecision(verdict="block", reason=f"The alert is too large ({size} bytes)")
    labels = alert.get("labels") or {}
    if not isinstance(labels, dict) or len(labels) > MAX_LABELS or any(
            len(str(k)) > MAX_LABEL_CHARS or len(str(v)) > MAX_LABEL_CHARS for k, v in labels.items()):
        return GuardDecision(verdict="block", reason="The alert has too many or too long labels")
    try:
        value = Alert.model_validate(alert)
    except ValidationError as error:
        return GuardDecision(verdict="block", reason=f"Invalid alert: {error.error_count()} error(s)")
    try:
        components.get_owner(value.service)
    except KeyError:
        return GuardDecision(verdict="block", reason=f"Unknown service: {value.service}")

    changes, reasons = {}, []
    for field in ("title", "description"):
        text = getattr(value, field)
        clean = mask_secrets(text)
        if detect_injection(clean):
            clean = neutralise(clean)
            reasons.append(f"instruction-like text removed from {field}")
        if clean != text:
            changes[field] = clean
    clean_labels = {}
    for key, text in value.labels.items():
        clean = mask_secrets(text)
        if detect_injection(clean):
            clean = NEUTRALISED_NOTE
            reasons.append(f"instruction-like text removed from label {key}")
        clean_labels[key] = clean
    if clean_labels != value.labels:
        changes["labels"] = clean_labels
    if not changes:
        return GuardDecision(verdict="allow", reason="Valid alert", value=value)
    if not reasons:
        reasons.append("secrets masked")
    return GuardDecision(verdict="sanitized", reason="; ".join(dict.fromkeys(reasons)),
                         value=value.model_copy(update=changes))
