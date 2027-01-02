"""triage, form_hypothesis and verify. Owner: M1."""
import re
import time
from datetime import timedelta
from typing import Literal

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from contracts.schemas import Citation, Evidence, Hypothesis, IncidentType, VerificationResult
from contracts.state import MAX_VERIFY_LOOPS, IncidentState
from incident_agent import components, llm
from incident_agent.config import settings
from incident_agent.guardrails.secrets import UNTRUSTED_SYSTEM_RULE
from incident_agent.workflow import evidence as ev
from incident_agent.workflow.recorder import record

ROLE = f"You help an on-call engineer diagnose a production incident. {UNTRUSTED_SYSTEM_RULE} "

# Log lines that offer an explanation instead of only reporting an event
GUESS = re.compile(r"\b(possibl[ey]|probabl[ey]|likely|suspect(ed|s)?|may be|might be|could be)\b", re.IGNORECASE)


# The reply format for triage
class TriageDraft(BaseModel):
    incident_type: IncidentType
    branch: Literal["deploy", "database", "runbook"]
    reason: str


# The reply format for the root cause
class HypothesisDraft(BaseModel):
    root_cause: str
    incident_type: IncidentType
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]


# Another possible cause, and the evidence that rules it out
class OtherCause(BaseModel):
    cause: str
    suggested_by: str
    relation: Literal["different_explanation", "same_as_proposed_cause"]
    ruled_out_by: list[str]
    check_needed: str


# The reply format for the check
class VerificationDraft(BaseModel):
    other_causes: list[OtherCause]
    supported: bool
    reason: str
    missing_evidence: list[str]


# The alert as safe text for a prompt
def alert_text(state: IncidentState) -> str:
    a = state["alert"]
    text = (f"{a.severity.value} on {a.service} {a.version or ''} at {ev.iso(a.fired_at)}. {a.title}. "
            f"{a.description} Metric {a.metric}: observed {a.observed}, threshold {a.threshold}.")
    return components.wrap_untrusted(components.mask_secrets(text), f"alert:{a.alert_id}")


# The evidence as safe text for a prompt, one item per line
def evidence_text(items: list[Evidence]) -> str:
    return "\n".join(f"{e.evidence_id}: {components.wrap_untrusted(e.content, e.source_id)}" for e in items)


def cite(state: IncidentState, evidence_ids: list[str]) -> list[Citation]:
    """Build citations from collected evidence, so a made-up source can never be cited."""
    known = {e.evidence_id: e for e in state.get("evidence", [])}
    return [Citation(source_id=known[i].source_id, quote=known[i].content[:300])
            for i in dict.fromkeys(evidence_ids) if i in known and not known[i].suspicious]


def triage(state: IncidentState) -> dict:
    """Take a quick look at recent deploys and errors, then choose a branch."""
    alert = state["alert"]
    state = {**state, "service": alert.service, "version": alert.version}
    found = ev.together(
        lambda: ev.deploys(state, alert.fired_at - timedelta(days=1), node="triage"),
        lambda: ev.logs(state, alert.fired_at - timedelta(hours=1), alert.fired_at,
                        node="triage", limit=6))
    items = ev.number_new(state, found, node="triage")
    draft = llm.ask(TriageDraft, ROLE + (
        "Choose the incident type and where to investigate next:\n"
        "- database: slow queries, lock waits, or timeouts waiting for database connections, "
        "even if there was a recent deploy\n"
        "- deploy: the problem started soon after a code or config deploy\n"
        "- runbook: neither applies, for example certificates, disk space or a third-party outage"),
        f"Alert:\n{alert_text(state)}\n\nRecent deploys and logs:\n{evidence_text(items) or 'None found.'}")
    record(state, "triage", "llm_call", reason=draft.reason, branch=draft.branch,
           incident_type=draft.incident_type.value)
    return {"service": alert.service, "version": alert.version, "severity": alert.severity,
            "incident_type": draft.incident_type, "branch": draft.branch, "evidence": items,
            "verify_attempts": 0, "status": "running"}


# Ask the LLM for the root cause, using its last mistake if this is a retry
def form_hypothesis(state: IncidentState) -> dict:
    previous, check = state.get("hypothesis"), state.get("verification")
    retry = ""
    if previous and check:
        retry = (f"\n\nA reviewer did not accept this yet: {previous.root_cause}\nWhy: {check.reason}\n"
                 f"Evidence asked for: {'; '.join(check.missing_evidence) or 'none'}\n"
                 "Propose a better supported root cause. If the cause still holds, keep it, and add the IDs "
                 "of the evidence that disproves the other causes to evidence_ids.")
    draft = llm.ask(HypothesisDraft, ROLE + (
        "State the most likely root cause in one or two sentences. Say what changed or failed, and name "
        "the version, error, table, resource or setting involved when the evidence shows it. "
        "Explain the underlying cause, not only the symptom: if a deploy caused it, say whether it was a "
        "code or config deploy, and if a resource such as disk, memory or "
        "connections ran out, name what used it up. "
        "In evidence_ids, list the IDs that support it, such as ev-001. "
        "Use low confidence if the evidence is weak."),
        f"Alert:\n{alert_text(state)}\n\nEvidence:\n{evidence_text(state['evidence'])}{retry}")
    citations = cite(state, draft.evidence_ids)
    cited = {c.source_id for c in citations}
    hypothesis = Hypothesis(
        root_cause=components.mask_secrets(draft.root_cause), incident_type=draft.incident_type,
        confidence=draft.confidence, citations=citations,
        supporting_evidence=[e.evidence_id for e in state["evidence"] if e.source_id in cited])
    record(state, "form_hypothesis", "llm_call", root_cause=hypothesis.root_cause,
           confidence=hypothesis.confidence, cited=sorted(cited))
    return {"hypothesis": hypothesis, "incident_type": draft.incident_type}


def guesses(state: IncidentState) -> list[str]:
    """IDs of log lines whose own words offer an explanation, such as 'Possible traffic spike'."""
    return [e.evidence_id for e in state["evidence"]
            if e.source_type == "log" and not e.suspicious and GUESS.search(e.content)]


def unanswered(state: IncidentState, causes: list[OtherCause]) -> list[OtherCause]:
    """Guesses in the logs that compete with the proposed cause and that no cited evidence rules out."""
    lines, cited = set(guesses(state)), set(state["hypothesis"].supporting_evidence)
    measured = {e.evidence_id for e in state["evidence"] if e.source_type in ("metric", "db_specialist")}
    return [c for c in causes if c.suggested_by in lines and c.relation == "different_explanation"
            and not set(c.ruled_out_by) & cited & measured]


# Check the root cause against the evidence; code adds its own rule about other causes
def verify(state: IncidentState) -> dict:
    hypothesis, attempts = state["hypothesis"], state.get("verify_attempts", 0) + 1
    if not hypothesis.citations:
        result = VerificationResult(supported=False, reason="No collected evidence was cited.")
    else:
        draft = llm.ask(VerificationDraft, ROLE + (
            "Check another engineer's root cause against the evidence. Set supported to true only if the "
            "evidence directly backs the cause, the timing fits and nothing contradicts it. "
            "A symptom alone is not a root cause. "
            "First fill in other_causes with one entry for each log line listed under 'Guesses in the logs', "
            "even if you think the guess is wrong. In suggested_by give the line's ID. relation is "
            "same_as_proposed_cause only if the guess names the same trigger as the proposed cause. In "
            "ruled_out_by give the IDs of metrics or database findings that measure the guessed thing itself and "
            "show it did not happen, not evidence that only supports the proposed cause. In check_needed name "
            "the measurement that would settle it. "
            "If no guesses are listed, leave other_causes empty. "
            "If it is not supported, list the missing evidence as short search phrases."),
            f"Alert:\n{alert_text(state)}\n\nProposed root cause: {hypothesis.root_cause}\n"
            f"Cited: {', '.join(hypothesis.supporting_evidence)}\n"
            f"Guesses in the logs: {', '.join(guesses(state)) or 'none'}\n\n"
            f"Evidence:\n{evidence_text(state['evidence'])}")
        result = VerificationResult(**draft.model_dump(exclude={"other_causes"}))
        if result.supported and (still_open := unanswered(state, draft.other_causes)):
            result = VerificationResult(
                supported=False, missing_evidence=[c.check_needed for c in still_open],
                reason="The cited evidence does not rule out: " + "; ".join(
                    f"{c.cause} (suggested by {c.suggested_by}, disproved by "
                    f"{', '.join(c.ruled_out_by) or 'nothing yet'})" for c in still_open))
    record(state, "verify", "llm_call", reason=result.reason, supported=result.supported, attempt=attempts)
    update = {"verification": result, "verify_attempts": attempts}
    if not result.supported and hypothesis.incident_type == IncidentType.DATABASE:
        update["branch"] = "database"     # the next attempt asks the DB specialist
    return update


def after_verify(state: IncidentState, config: RunnableConfig) -> str:
    """Bounded loop: the attempt limit and the time budget are enforced here, not by the LLM."""
    if state["verification"].supported:
        return "propose_fix"
    limit = min(settings.max_verify_loops, MAX_VERIFY_LOOPS)
    deadline = config.get("configurable", {}).get("deadline", float("inf"))
    if state["verify_attempts"] >= limit or time.monotonic() >= deadline:
        return "draft_postmortem"
    return "gather_evidence"
