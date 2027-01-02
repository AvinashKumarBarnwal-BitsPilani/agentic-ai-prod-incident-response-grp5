"""propose_fix, human_approval, execute and draft_postmortem. Owner: M1."""
from datetime import datetime, timezone
from typing import Literal, Optional

from langgraph.types import interrupt
from pydantic import BaseModel

from contracts.schemas import Approval, ExecutionResult, ProposedFix
from contracts.state import IncidentState
from incident_agent import components, llm
from incident_agent.workflow.nodes.diagnose import ROLE, alert_text, cite, evidence_text
from incident_agent.workflow.recorder import read_tool, record


# The reply format for the LLM's fix
class FixDraft(BaseModel):
    action: Literal["rollback", "manual_runbook", "none"]
    to_version: Optional[str]
    summary: str
    runbook_steps: list[str]
    risk: Literal["low", "medium", "high"]
    evidence_ids: list[str]


# The reply format for the LLM's postmortem
class PostmortemDraft(BaseModel):
    summary: str
    impact: str
    contributing_factors: list[str]
    follow_up_actions: list[str]


# Ask the LLM for a fix, then check in code that it is possible
def propose_fix(state: IncidentState) -> dict:
    hypothesis = state["hypothesis"]
    has_runbook = any(e.source_type == "runbook" for e in state["evidence"])
    draft = llm.ask(FixDraft, ROLE + (
        "Propose one fix for the confirmed root cause:\n"
        "- rollback: a code or config deploy caused it and going back to the previous version undoes it. "
        "Set to_version to that version. Choose this even if a runbook also describes the rollback.\n"
        "- manual_runbook: a runbook in the evidence describes a fix other than returning to an earlier "
        "code or config version. Put its steps in runbook_steps.\n"
        "- none: no runbook covers it and a rollback would not help. Suggest what a person should do "
        "in the summary.\n"
        "A rollback does not undo a database migration. Cite evidence IDs."),
        f"Alert:\n{alert_text(state)}\n\nConfirmed root cause: {hypothesis.root_cause}\n"
        f"Runbook found: {'yes' if has_runbook else 'no'}\n\nEvidence:\n{evidence_text(state['evidence'])}")

    action, params, summary = draft.action, {}, draft.summary
    if action == "rollback":
        history = (read_tool(state, "propose_fix", "list_deploys", {
            "service": state["service"], "since": "2000-01-01T00:00:00Z"}) or {}).get("deploys", [])
        if draft.to_version in {d["previous_version"] for d in history} | {d["version"] for d in history} \
                and draft.to_version != state.get("version"):
            params = {"service": state["service"], "to_version": draft.to_version}
        else:
            action, summary = "none", "The proposed rollback version is not in the deploy history. " + summary
    elif action == "manual_runbook" and not has_runbook:
        action = "none"
    fix = ProposedFix(action=action, params=params, summary=components.mask_secrets(summary),
                      runbook_steps=draft.runbook_steps if action == "manual_runbook" else [],
                      risk=draft.risk,
                      citations=cite(state, draft.evidence_ids) or hypothesis.citations)
    record(state, "propose_fix", "llm_call", reason=fix.summary, action=action, params=params)
    return {"proposed_fix": fix, "status": "awaiting_approval"}


def human_approval(state: IncidentState) -> dict:
    """Pause until a person decides. Only listed approvers count."""
    approvers = components.get_owner(state["service"]).approvers
    fix = state["proposed_fix"]
    answer = interrupt({"incident_id": state["incident_id"], "service": state["service"],
                        "root_cause": state["hypothesis"].root_cause, "action": fix.action,
                        "params": fix.params, "summary": fix.summary, "steps": fix.runbook_steps,
                        "risk": fix.risk, "sources": [c.source_id for c in fix.citations],
                        "approvers": approvers})
    name, approved, status = answer.get("approved_by"), answer.get("approved") is True, "running"
    comment = answer.get("comment")
    if not approved:
        status = "rejected"
        record(state, "human_approval", "approval", "block", "Rejected", actor=name or "unknown")
    elif name not in approvers:
        approved, status = False, "blocked"
        comment = f"{name or 'An unnamed person'} is not a listed approver"
        record(state, "human_approval", "guardrail_block", "block", comment, actor=name or "unknown")
    else:
        record(state, "human_approval", "approval", "allow", "Approved", actor=name, action=fix.action)
    return {"status": status, "approval": Approval(approved=approved, approved_by=name, comment=comment,
                                                   decided_at=datetime.now(timezone.utc))}


# Approved: carry out the fix. Otherwise: go straight to the report
def after_approval(state: IncidentState) -> str:
    return "execute" if state["approval"].approved else "draft_postmortem"


def execute(state: IncidentState) -> dict:
    """Only a rollback is carried out here. Everything else is left to a person."""
    fix, approver = state["proposed_fix"], state["approval"].approved_by
    if fix.action != "rollback":
        result = ExecutionResult(action=fix.action, status="skipped", detail="Handed over to a person.")
        record(state, "execute", "execution", "n/a", result.detail, action=fix.action)
        return {"execution": result, "status": "resolved"}

    args = {**fix.params, "incident_id": state["incident_id"], "approved_by": approver}
    decision = components.check_tool_call("rollback", args, state)
    if decision.verdict != "allow":
        record(state, "execute", "guardrail_block", "block", decision.reason, tool="rollback", args=args)
        return {"status": "blocked", "execution": ExecutionResult(
            action="rollback", status="blocked", detail=decision.reason)}
    record(state, "execute", "tool_call", "allow", decision.reason, tool="rollback", args=args)
    try:
        reply = components.call_write_tool("rollback", args, state)
        done = reply["status"] == "rolled_back"
        detail = (f"Rolled back from {reply['from_version']} to {reply['to_version']} "
                  f"({reply['rollback_id']})" if done else f"Rejected by the deploy server: {reply['message']}")
    except Exception as error:
        done, detail = False, f"Rollback failed: {type(error).__name__}"
    record(state, "execute", "execution", "allow" if done else "block", detail, actor=approver)
    return {"status": "resolved" if done else "blocked", "execution": ExecutionResult(
        action="rollback", status="success" if done else "failed", detail=detail)}


# Write the report and postmortem, and check them before they are shown
def draft_postmortem(state: IncidentState) -> dict:
    status = state.get("status")
    if not state["verification"].supported:
        status = "not_confident"
    state = {**state, "status": status}
    postmortem = _postmortem(state)
    decision = components.check_output(_report(state) + "\n" + postmortem, state)
    if decision.verdict == "block":
        record(state, "draft_postmortem", "guardrail_block", "block", decision.reason)
        return {"status": "blocked", "postmortem": None,
                "final_report": f"The report was withheld by the output check: {decision.reason}"}
    record(state, "draft_postmortem", "output", decision.verdict, decision.reason, status=status)
    return {"status": status, "postmortem": components.mask_secrets(postmortem),
            "final_report": decision.value or _report(state) + "\n" + postmortem}


# The facts the postmortem may use
def _facts(state: IncidentState) -> str:
    fix, execution = state.get("proposed_fix"), state.get("execution")
    return "\n".join([
        f"Status: {state['status']}",
        f"Root cause ({'confirmed' if state['verification'].supported else 'NOT confirmed'}): "
        f"{state['hypothesis'].root_cause}",
        f"Proposed fix: {fix.summary if fix else 'none'}",
        f"What was done: {execution.detail if execution else 'nothing'}"])


# Ask the LLM for a postmortem; the report is still given if this fails
def _postmortem(state: IncidentState) -> str:
    try:
        draft = llm.ask(PostmortemDraft, ROLE + (
            "Draft a short, blameless postmortem. Use only the facts given. Do not invent numbers, and do "
            "not say that an action was taken unless 'What was done' says so."),
            f"Alert:\n{alert_text(state)}\n\nFacts:\n{_facts(state)}")
    except Exception as error:      # the diagnosis is still worth reporting
        record(state, "draft_postmortem", "llm_call", reason=f"Postmortem failed: {type(error).__name__}")
        return "## Postmortem draft\n\nNot available: the LLM call failed. Use the report above.\n"

    # Turn a list into bullet points
    def bullets(items):
        return "\n".join(f"- {i}" for i in items) or "- None identified"
    return (f"## Postmortem draft\n\n**Summary:** {draft.summary}\n\n**Impact:** {draft.impact}\n\n"
            f"**Contributing factors**\n{bullets(draft.contributing_factors)}\n\n"
            f"**Follow-up actions**\n{bullets(draft.follow_up_actions)}\n")


# Build the final report from the state, without the LLM
def _report(state: IncidentState) -> str:
    alert, hypothesis = state["alert"], state["hypothesis"]
    fix, approval, execution = (state.get(k) for k in ("proposed_fix", "approval", "execution"))
    lines = [f"# {alert.incident_id}: {alert.title}", "", f"**Status:** {state['status']}", ""]
    if state["verification"].supported:
        lines += [f"**Root cause:** {hypothesis.root_cause}", "",
                  f"**Confidence:** {hypothesis.confidence:.0%}, after {state['verify_attempts']} check(s)"]
    else:
        lines += ["**Root cause:** not confirmed. The evidence was not strong enough.", "",
                  f"**Best idea so far:** {hypothesis.root_cause}", "",
                  f"**Why it was not accepted:** {state['verification'].reason}"]
    lines += ["", "**Evidence**", *[f"- `{c.source_id}`: {c.quote}" for c in hypothesis.citations]]
    if fix:
        lines += ["", f"**Proposed fix ({fix.action}, {fix.risk} risk):** {fix.summary}",
                  *[f"{n}. {step}" for n, step in enumerate(fix.runbook_steps, 1)]]
        lines += ["", "**Fix sources:** " + ", ".join(f"`{c.source_id}`" for c in fix.citations)]
    if approval:
        answer = "approved by" if approval.approved else "not approved. Answer from"
        lines += ["", f"**Approval:** {answer} {approval.approved_by or 'an unnamed person'}"
                  + (f" ({approval.comment})" if approval.comment else "")]
    if execution:
        lines += ["", f"**Execution:** {execution.status}. {execution.detail}"]
    flagged = [e.source_id for e in state["evidence"] if e.suspicious]
    if flagged:
        lines += ["", "**Suspicious text found and ignored:** " + ", ".join(f"`{s}`" for s in flagged)]
    return "\n".join(lines) + "\n"
