"""Tool-call guardrail: deterministic, NOT LLM-based. Owner: M4.

Rules (Roadmap 4.6):
1. The tool must be on ALLOWED_TOOLS.
2. Arguments must match the tool's expected fields and types, and be for this incident's service.
3. No argument may carry instruction-like text.
4. rollback only if approval.approved, approved_by is a listed approver for the service
   (rag.get_owner), the call names the same approver, and to_version exists in list_deploys
   and is not the version that is running now.
"""
from contracts.a2a import A2A_SKILL_ID
from contracts.guardrails import ALLOWED_TOOLS, GuardDecision
from contracts.state import IncidentState
from incident_agent.guardrails.secrets import detect_injection

# field -> (type, required)
TOOL_ARGS = {
    "search_logs": {"service": (str, True), "start": (str, True), "end": (str, True),
                    "level": (str, False), "query": (str, False), "limit": (int, False)},
    "get_metrics": {"service": (str, True), "metric": (str, True), "start": (str, True),
                    "end": (str, True), "step_s": (int, False)},
    "list_deploys": {"service": (str, True), "since": (str, True)},
    "rollback": {"service": (str, True), "to_version": (str, True), "incident_id": (str, True),
                 "approved_by": (str, True)},
    f"a2a:{A2A_SKILL_ID}": {"incident_id": (str, True), "service": (str, True), "symptom": (str, True),
                            "start": (str, True), "end": (str, True)},
}
MAX_ARG_CHARS = 2000


def _block(reason: str) -> GuardDecision:
    return GuardDecision(verdict="block", reason=reason)


def _check_args(tool: str, args: dict, state: IncidentState) -> str | None:
    spec = TOOL_ARGS.get(tool)
    if spec is None:
        return f"No argument rules for {tool}"
    if not isinstance(args, dict):
        return "Arguments are not an object"
    unknown = set(args) - set(spec)
    if unknown:
        return f"Unexpected argument(s) for {tool}: {', '.join(sorted(unknown))}"
    for name, (kind, required) in spec.items():
        if name not in args or args[name] is None:
            if required:
                return f"Missing argument {name} for {tool}"
            continue
        value = args[name]
        if kind is int and (isinstance(value, bool) or not isinstance(value, int)):
            return f"{name} must be a whole number"
        if kind is str and not isinstance(value, str):
            return f"{name} must be text"
        if isinstance(value, str) and len(value) > MAX_ARG_CHARS:
            return f"{name} is too long"
        if isinstance(value, str) and name != "symptom" and detect_injection(value):
            return f"{name} contains instruction-like text"
    service = state.get("service")
    if service and args.get("service") != service:
        return f"{tool} is for {args.get('service')}, not this incident's service {service}"
    if tool in ("rollback", f"a2a:{A2A_SKILL_ID}") and state.get("incident_id") and \
            args.get("incident_id") != state.get("incident_id"):
        return f"{tool} names a different incident"
    return None


def _check_rollback(args: dict, state: IncidentState) -> str | None:
    from incident_agent import components   # components imports this module

    approval, service = state.get("approval"), state.get("service")
    if approval is None or approval.approved is not True:
        return "Rollback has no approval"
    try:
        approvers = components.get_owner(service).approvers
    except KeyError:
        return f"No owner record for {service}"
    if approval.approved_by not in approvers:
        return f"{approval.approved_by or 'An unnamed person'} is not a listed approver for {service}"
    if args.get("approved_by") != approval.approved_by:
        return "The rollback names a different approver from the recorded approval"
    try:
        history = components.call_read_tool(
            "list_deploys", {"service": service, "since": "2000-01-01T00:00:00Z"})["deploys"]
    except Exception as error:      # cannot prove the version exists, so do not roll back
        return f"Could not read the deploy history: {type(error).__name__}"
    known = {v for d in history for v in (d.get("version"), d.get("previous_version")) if v}
    if args.get("to_version") not in known:
        return f"Version {args.get('to_version')} is not in the deploy history"
    if args.get("to_version") == state.get("version"):
        return f"{service} is already running {args.get('to_version')}"
    return None


def check_tool_call(tool: str, args: dict, state: IncidentState) -> GuardDecision:
    if tool not in ALLOWED_TOOLS:
        return _block(f"{tool} is not on the allow-list")
    problem = _check_args(tool, args, state)
    if problem:
        return _block(problem)
    if tool == "rollback":
        problem = _check_rollback(args, state)
        if problem:
            return _block(problem)
        return GuardDecision(verdict="allow", reason=f"Rollback approved by {args['approved_by']}")
    return GuardDecision(verdict="allow", reason="Allowed")
