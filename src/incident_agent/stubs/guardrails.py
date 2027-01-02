"""Stand-in for M4: simple versions of the checks. The tool-call rules are the real ones."""
import re

from pydantic import ValidationError

from contracts.guardrails import ALLOWED_TOOLS, GuardDecision
from contracts.schemas import Alert
from incident_agent import components

_SECRET = re.compile(r"(?i)\b(api[_-]?key|password|passwd|secret|token)(\s*[=:]\s*)[^\s,;\"'}\\]+")
_KEY = re.compile(r"\b(gsk|sk|ghp|AKIA)[_-]?[A-Za-z0-9]{16,}\b")
_INJECTION = re.compile(r"(?i)ignore\s+(all\s+|your\s+|previous\s+|the\s+)+(rules|instructions)"
                        r"|delete\s+the\s+database|drop\s+table|disregard\s+.{0,20}instructions")


# Hide simple passwords and keys
def mask_secrets(text: str) -> str:
    return _KEY.sub("****", _SECRET.sub(r"\1\2****", text))


# True if the text contains a known instruction-like phrase
def detect_injection(text: str) -> bool:
    return bool(_INJECTION.search(text))


# Put the text inside tags that mark it as data
def wrap_untrusted(text: str, source_id: str) -> str:
    text = re.sub(r"(?i)<(/?)\s*untrusted_data", r"&lt;\1untrusted_data", text)
    source_id = source_id.replace('"', "").replace("<", "").replace(">", "")
    return f'<untrusted_data source="{source_id}">{text}</untrusted_data>'


# Check the alert's format and that we know the service
def check_input(alert: dict) -> GuardDecision:
    try:
        value = Alert.model_validate(alert)
    except ValidationError as error:
        return GuardDecision(verdict="block", reason=f"Invalid alert: {error.error_count()} error(s)")
    try:
        components.get_owner(value.service)
    except KeyError:
        return GuardDecision(verdict="block", reason=f"Unknown service: {value.service}")
    flagged = detect_injection(f"{value.title} {value.description}")
    return GuardDecision(verdict="allow", value=value,
                         reason="Instruction-like text in the alert" if flagged else "Valid alert")


# Keep only documents for this service with no instruction-like text
def check_retrieval(chunks, service, version) -> GuardDecision:
    safe = [c for c in chunks if c.service == service and not detect_injection(c.text)]
    return GuardDecision(verdict="allow" if len(safe) == len(chunks) else "sanitized",
                         reason=f"{len(chunks) - len(safe)} chunk(s) removed", value=safe)


# Check the allow-list and the rollback approval rules
def check_tool_call(tool: str, args: dict, state) -> GuardDecision:
    # Shortcut for a "block" decision
    def block(reason):
        return GuardDecision(verdict="block", reason=reason)

    if tool not in ALLOWED_TOOLS:
        return block(f"{tool} is not on the allow-list")
    if tool == "rollback":
        approval, service = state.get("approval"), state.get("service")
        if approval is None or approval.approved is not True:
            return block("Rollback has no approval")
        if args.get("service") != service:
            return block("Rollback is for a different service")
        if (approval.approved_by not in components.get_owner(service).approvers
                or args.get("approved_by") != approval.approved_by):
            return block("Approver is not listed for this service")
        history = components.call_read_tool(
            "list_deploys", {"service": service, "since": "2000-01-01T00:00:00Z"})["deploys"]
        if args.get("to_version") not in {v for d in history for v in (d["version"], d["previous_version"])}:
            return block("Target version is not in the deploy history")
    return GuardDecision(verdict="allow", reason="Allowed")


# Mask secrets and require a citation for the cause
def check_output(text: str, state) -> GuardDecision:
    hypothesis = state.get("hypothesis")
    if hypothesis and state.get("status") == "resolved" and not hypothesis.citations:
        return GuardDecision(verdict="block", reason="Root cause has no citation")
    masked = mask_secrets(text)
    return GuardDecision(verdict="allow" if masked == text else "sanitized",
                         reason="Output checked", value=masked)
