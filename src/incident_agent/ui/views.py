"""Turns alerts, audit entries, approval requests and the final state into Markdown and table rows. Owner: M3.

Pure functions with no Gradio import, so they can be tested on their own. All text shown here comes
from the run (already masked by the workflow). It is displayed, never executed.
"""
import json
from pathlib import Path

from pydantic import ValidationError

from contracts.schemas import Alert

ROOT = Path(__file__).resolve().parents[3]
INCIDENTS = ROOT / "data" / "incidents"
EVAL_SUMMARY = ROOT / "eval" / "results" / "summary.md"

STEPS = [("check_input", "Check alert"), ("triage", "Triage"), ("gather_evidence", "Gather evidence"),
         ("form_hypothesis", "Hypothesis"), ("verify", "Verify"), ("propose_fix", "Propose fix"),
         ("human_approval", "Approval"), ("execute", "Execute"), ("draft_postmortem", "Postmortem")]
STEP_NAMES = dict(STEPS)
DECISION_ICON = {"allow": "✅", "block": "⛔", "sanitized": "⚠️", "n/a": "•"}
STATUS_TEXT = {
    "resolved": "✅ Resolved: the cause was found and the approved fix was carried out or handed over",
    "rejected": "↩️ Rejected: the approver said no, so nothing was changed",
    "not_confident": "❓ Not confident: no cause was supported after the allowed checks",
    "blocked": "⛔ Blocked: a guardrail stopped the run or the action",
}
TIMELINE_HEADERS = ["Time (UTC)", "Step", "What happened", "Decision", "Details"]
EVIDENCE_HEADERS = ["ID", "Type", "Source", "Cited", "Flag", "Content"]
AUDIT_HEADERS = ["Time (UTC)", "Node", "Event", "Actor", "Decision", "Reason", "Detail"]


def _get(obj, name, default=None):
    """Read a field from a Pydantic object or a dict (state values can be either)."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _short(text, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _cell(text) -> str:
    """Text for a Markdown table cell or a line: no pipes or line breaks."""
    return str(text or "").replace("|", "\\|").replace("\n", " ")


# ---------------------------------------------------------------- alerts

def list_incidents(folder: Path = INCIDENTS) -> list[str]:
    return sorted(p.name for p in folder.glob("INC-*") if (p / "alert.json").is_file())


def load_alert_text(incident_id: str, folder: Path = INCIDENTS) -> str:
    return (folder / incident_id / "alert.json").read_text(encoding="utf-8")


def parse_alert(text: str) -> dict:
    """The alert as a dict, or ValueError with a message a person can act on."""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"The alert is not valid JSON: {error.msg} (line {error.lineno}, column {error.colno})")
    if not isinstance(raw, dict):
        raise ValueError("The alert must be a JSON object")
    try:
        Alert.model_validate(raw)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'alert'}: {e['msg']}" for e in error.errors()[:5])
        raise ValueError(f"The alert does not match the Alert contract: {problems}")
    return raw


def alert_card(alert: dict) -> str:
    metric = ""
    if alert.get("metric"):
        metric = f"**{alert['metric']}** = {alert.get('observed')} (threshold {alert.get('threshold')})  \n"
    return (f"### {_cell(alert.get('incident_id'))}: {_cell(alert.get('title'))}\n"
            f"**{_cell(alert.get('severity'))}** · `{_cell(alert.get('service'))}` "
            f"{_cell(alert.get('version') or '')} · fired {_cell(alert.get('fired_at'))}  \n"
            f"{metric}{_cell(alert.get('description'))}")


# ---------------------------------------------------------------- progress and timeline

def progress(entries: list[dict], pending: dict | None = None, done: bool = False,
             status: str | None = None) -> str:
    """One line of steps: done, current or not reached."""
    seen = {e.get("node") for e in entries}
    last = next((e.get("node") for e in reversed(entries) if e.get("node") in STEP_NAMES), None)
    if pending:
        last = "human_approval"
    parts = []
    for node, name in STEPS:
        if node == last and not done:
            icon = "⏸️" if pending else "⏳"
        elif node in seen or (node == last):
            icon = "✅"
        else:
            icon = "○"
        parts.append(f"{icon} {name}")
    line = " → ".join(parts)
    if done and status:
        line += f"\n\n**{STATUS_TEXT.get(status, status)}**"
    elif pending:
        line += "\n\n**Waiting for a person to approve or reject the fix below.**"
    return line


def describe(entry: dict) -> str:
    """What one audit entry means, in a few words."""
    event, decision, detail = entry.get("event"), entry.get("decision"), entry.get("detail") or {}
    tool = detail.get("tool", "")
    if event == "input":
        return "Alert checked"
    if event == "tool_call":
        if entry.get("node") == "execute" and tool == "rollback":
            return "Rollback requested"
        return f"Called {tool}" if tool else "Tool call"
    if event == "a2a_call":
        if _a2a_failed(entry):                         # the run carries on without its findings
            return "DB Specialist Agent did not answer; carried on without it"
        return "Asked the DB Specialist Agent (A2A)"
    if event == "retrieval":
        if decision == "sanitized":
            return f"Suspicious text flagged and ignored: {detail.get('source_id', '')}".strip()
        return "Searched the knowledge base" + (f" ({len(detail['sources'])} sources)" if detail.get("sources") else "")
    if event == "llm_call":
        return {"triage": "LLM classified the incident", "form_hypothesis": "LLM proposed a root cause",
                "verify": "LLM checked the root cause: " + ("supported" if detail.get("supported") else "not supported"),
                "propose_fix": f"LLM proposed a fix: {detail.get('action', '')}".strip(),
                "draft_postmortem": "LLM drafted the postmortem"}.get(entry.get("node"), "LLM call")
    if event == "approval":
        verb = "Approved" if decision == "allow" else "Rejected"
        actor = entry.get("actor")
        if not actor or actor == "unknown":
            return f"{verb} (no one answered)" if verb == "Rejected" else verb
        return f"{verb} by {actor}"
    if event == "execution":
        return "Fix carried out" if decision == "allow" else ("Handed over to a person" if decision == "n/a"
                                                             else "Fix not carried out")
    if event == "output":
        return "Report checked"
    if event == "guardrail_block":
        return f"Blocked by a guardrail{': ' + tool if tool else ''}"
    return str(event or "")


def _details(entry: dict) -> str:
    detail = entry.get("detail") or {}
    if entry.get("event") == "tool_call" and detail.get("args"):
        return ", ".join(f"{k}={v}" for k, v in detail["args"].items())
    if entry.get("node") == "form_hypothesis" and detail.get("root_cause"):
        return f"{detail['root_cause']} (confidence {detail.get('confidence')})"
    return entry.get("reason") or ""


def _time(ts) -> str:
    text = str(ts or "")
    return text[11:19] if len(text) >= 19 else text


def timeline_rows(entries: list[dict]) -> list[list[str]]:
    return [[_time(e.get("ts")), STEP_NAMES.get(e.get("node"), e.get("node") or ""), describe(e),
             f"{DECISION_ICON.get(e.get('decision'), '')} {e.get('decision', '')}".strip(),
             _short(_details(e), 220)] for e in entries]


def audit_rows(entries: list[dict]) -> list[list[str]]:
    return [[str(e.get("ts", "")), e.get("node", ""), e.get("event", ""), e.get("actor", ""),
             e.get("decision", ""), _short(e.get("reason"), 300),
             _short(json.dumps(e.get("detail") or {}, ensure_ascii=False), 300)] for e in entries]


# ---------------------------------------------------------------- approval

def approval_card(request: dict) -> str:
    params = request.get("params") or {}
    target = ", ".join(f"{k} = {v}" for k, v in params.items())
    lines = [f"### Approval needed: {_cell(request.get('action'))}"
             + (f" ({_cell(target)})" if target else ""),
             f"**Service:** `{_cell(request.get('service'))}` · **Risk:** {_cell(request.get('risk'))}", "",
             f"**Root cause:** {_cell(request.get('root_cause'))}", "",
             f"**Fix:** {_cell(request.get('summary'))}"]
    steps = request.get("steps") or []
    if steps:
        lines += ["", *[f"{n}. {_cell(step)}" for n, step in enumerate(steps, 1)]]
    sources = request.get("sources") or []
    if sources:
        lines += ["", "**Sources:** " + ", ".join(f"`{_cell(s)}`" for s in sources)]
    lines += ["", "**Listed approvers:** " + (", ".join(map(_cell, request.get("approvers") or [])) or "none"),
              "", "_Only a listed approver can approve. Any other name is blocked by the workflow._"]
    return "\n".join(lines)


def approvers(request: dict | None) -> list[str]:
    return list((request or {}).get("approvers") or [])


# ---------------------------------------------------------------- results

def why(state: dict | None) -> str:
    """The reason a run did not resolve, from the state the workflow returned."""
    state = state or {}
    status, approval, execution = state.get("status"), state.get("approval"), state.get("execution")
    if status == "not_confident":
        return _get(state.get("verification"), "reason", "") or ""
    if approval is not None and not _get(approval, "approved"):
        name = _get(approval, "approved_by")
        who = name or "an unnamed person"
        comment = _get(approval, "comment")
        if status == "rejected":
            if not name and comment:       # nobody answered in time: the comment says so
                return comment
            return f"Rejected by {who}" + (f": {comment}" if comment else "")
        return comment or f"The approval by {who} was not accepted"
    if execution is not None and _get(execution, "status") in ("blocked", "failed"):
        return _get(execution, "detail", "") or ""
    if status == "blocked":            # the alert or the report was stopped: the report says by what
        return (state.get("final_report") or "").strip().splitlines()[0] if state.get("final_report") else ""
    return ""


def _a2a_failed(entry: dict) -> bool:
    return entry.get("event") == "a2a_call" and "failed" in (entry.get("reason") or "")


def notes(entries: list[dict] | None) -> list[str]:
    """Things that went wrong on the way but did not stop the run, from the audit log."""
    if any(_a2a_failed(e) for e in entries or []):
        return ["the DB Specialist Agent did not answer, so the diagnosis used logs, metrics and runbooks only"]
    return []


def result_summary(state: dict | None, error: str | None = None, entries: list[dict] | None = None) -> str:
    if error:
        return f"### ❌ The run failed\n\n`{_cell(error)}`\n\nThe timeline shows how far it got."
    if not state:
        return ""
    status = state.get("status", "")
    lines = [f"### {STATUS_TEXT.get(status, status)}"]
    reason = why(state)
    if reason:
        lines.append(f"**Why:** {_cell(reason)}")
    lines += [f"**Note:** {_cell(note)}" for note in notes(entries)]
    execution = state.get("execution")
    if execution:
        lines.append(f"**Execution:** {_get(execution, 'status')}. {_cell(_get(execution, 'detail'))}")
    lines.append(f"**Run ID:** `{state.get('run_id', '')}`")
    return "\n\n".join(lines)


def report(state: dict | None) -> str:
    return (state or {}).get("final_report") or ""


def postmortem(state: dict | None) -> str:
    return (state or {}).get("postmortem") or "_No postmortem was drafted for this run._"


def evidence_rows(state: dict | None) -> list[list[str]]:
    state = state or {}
    cited = set(_get(state.get("hypothesis"), "supporting_evidence", []) or [])
    rows = []
    for e in state.get("evidence") or []:
        eid = _get(e, "evidence_id", "")
        rows.append([eid, _get(e, "source_type", ""), _get(e, "source_id", ""), "✅" if eid in cited else "",
                     "⚠️ suspicious" if _get(e, "suspicious") else ("trusted" if _get(e, "trusted") else ""),
                     _short(_get(e, "content", ""), 300)])
    return rows


def audit_path(state: dict | None, audit_dir: Path | str) -> str:
    run_id = (state or {}).get("run_id")
    return str(Path(audit_dir) / f"{run_id}.jsonl") if run_id else ""


def eval_summary(path: Path = EVAL_SUMMARY) -> str:
    if not path.is_file():
        return "_No evaluation results yet. Run `python eval/run_eval.py --judge` to create them._"
    return path.read_text(encoding="utf-8")
