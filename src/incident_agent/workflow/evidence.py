"""Collects evidence and turns it into short, citable items. Owner: M1.

Everything collected here is untrusted data. Only read tools are used.
"""
import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import get_args

from contracts.a2a import A2A_SKILL_ID, DBInvestigationRequest
from contracts.rag import DocType
from contracts.schemas import Evidence
from contracts.state import IncidentState
from incident_agent import components
from incident_agent.guardrails.secrets import NEUTRALISED_NOTE
from incident_agent.workflow.recorder import allowed, read_tool, record

NODE = "gather_evidence"
METRICS = ("error_rate", "latency_p99_ms", "req_per_sec", "cpu_pct",
           "mem_pct", "disk_pct", "db_conn_in_use", "restarts")
MAX_LOG_ITEMS = 12
MAX_CONTENT = 700        # characters per item, to keep prompts small
LEVEL_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2, "DEBUG": 3}


# Turn a datetime into UTC text
def iso(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Turn a time text into a datetime
def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


# Make one evidence item: mask secrets, shorten it and flag suspicious text
def item(source_type: str, source_id: str, content: str, timestamp: str | None = None,
         trusted: bool = False) -> Evidence:
    content = components.mask_secrets(content)
    return Evidence(evidence_id="", source_type=source_type, source_id=source_id,
                    content=content[:MAX_CONTENT], timestamp=timestamp, trusted=trusted,
                    suspicious=components.detect_injection(content))


def number_new(state: IncidentState, found: Iterable[Evidence], node: str = NODE) -> list[Evidence]:
    """Drop items that are already in the state, then number the rest.

    Every new item that held instruction-like text gets an audit entry (M4): flagged items
    (suspicious) and documents that the retrieval guardrail cleaned."""
    seen = {e.source_id for e in state.get("evidence", [])}
    count, new = len(seen), []
    for evidence in found:
        if evidence.source_id in seen:
            continue
        seen.add(evidence.source_id)
        count += 1
        new.append(evidence.model_copy(update={"evidence_id": f"ev-{count:03d}"}))
    for e in new:
        if e.suspicious:
            record(state, node, "retrieval", "sanitized",
                   "Instruction-like text found. Treated as data and never followed.", source_id=e.source_id)
        elif NEUTRALISED_NOTE in e.content:
            record(state, node, "retrieval", "sanitized",
                   "Instruction-like text removed from a document by the retrieval guardrail.",
                   source_id=e.source_id)
    return new


# --- logs, metrics and deploys (MCP) ---

def logs(state: IncidentState, start: datetime, end: datetime, node: str = NODE,
         level: str | None = None, limit: int = MAX_LOG_ITEMS) -> list[Evidence]:
    """Group repeated log lines, and put errors and frequent messages first."""
    args = {"service": state["service"], "start": iso(start), "end": iso(end)}
    if level:
        args["level"] = level
    result = read_tool(state, node, "search_logs", args)
    groups: dict[tuple, list[dict]] = {}
    for line in (result or {}).get("lines", []):
        key = (line["level"], re.sub(r"\d+", "#", line["message"]))
        groups.setdefault(key, []).append(line)
    ranked = sorted(groups.values(), key=lambda g: (LEVEL_ORDER.get(g[0]["level"], 9), -len(g)))
    return [item("log", f"log:{state['service']}:{g[0]['ts']}#L{g[0]['line_no']}",
                 f"{g[0]['level']} seen {len(g)}x from {g[0]['ts']} to {g[-1]['ts']}: {g[0]['message']}",
                 g[0]["ts"])
            for g in ranked[:limit]]


def metric(state: IncidentState, name: str, start: datetime, end: datetime,
           split: datetime | None = None) -> list[Evidence]:
    """Summarise a metric. With `split`, compare the averages before and after that time."""
    step = max(60, int((end - start).total_seconds() // 60))
    result = read_tool(state, NODE, "get_metrics", {
        "service": state["service"], "metric": name, "start": iso(start), "end": iso(end), "step_s": step})
    points = (result or {}).get("points", [])
    if not points:
        return []
    values = [p["value"] for p in points]
    text = (f"{name} ({result.get('unit', '')}) from {iso(start)} to {iso(end)}: "
            f"first {values[0]}, last {values[-1]}, min {min(values)}, max {max(values)}")
    if split:
        before = [p["value"] for p in points if parse(p["ts"]) < split]
        after = [p["value"] for p in points if parse(p["ts"]) >= split]
        if before and after:
            text += (f". Average before {iso(split)}: {sum(before) / len(before):.1f}, "
                     f"after: {sum(after) / len(after):.1f}")
    return [item("metric", f"metric:{state['service']}:{name}@{iso(start)}..{iso(end)}", text)]


# Get recent deploys as evidence
def deploys(state: IncidentState, since: datetime, node: str = NODE) -> list[Evidence]:
    result = read_tool(state, node, "list_deploys", {"service": state["service"], "since": iso(since)})
    return [item("deploy", f"deploy:{state['service']}:{d['deploy_id']}",
                 f"{d['kind']} deploy of {d['version']} (previous {d['previous_version']}) "
                 f"at {d['deployed_at']}: {d['change_summary']}", d["deployed_at"])
            for d in (result or {}).get("deploys", [])]


# --- documents (RAG) ---

# Search runbooks and postmortems; a failed search does not stop the run
def documents(state: IncidentState, query: str, hint: DocType | None = None) -> list[Evidence]:
    try:
        result = components.retrieve(query, state["service"], state.get("version"), source_hint=hint)
    except Exception as error:
        record(state, NODE, "retrieval", reason=f"retrieve failed: {type(error).__name__}")
        return []
    record(state, NODE, "retrieval", "allow", result.status, query=query[:200],
           sources=[c.source_id for c in result.chunks])
    return [item(c.doc_type, c.source_id, c.text, trusted=True)
            for c in result.chunks if c.doc_type in get_args(DocType)]


# --- database specialist (A2A) ---

# Ask the DB specialist and turn its answer into evidence
def database_findings(state: IncidentState) -> list[Evidence]:
    alert = state["alert"]
    request = DBInvestigationRequest(
        incident_id=state["incident_id"], service=state["service"],
        symptom=f"{alert.title}. {alert.description}"[:500],
        start=iso(alert.fired_at - timedelta(hours=1)), end=iso(alert.fired_at))
    if not allowed(state, NODE, f"a2a:{A2A_SKILL_ID}", request.model_dump()):
        return []
    try:
        found = components.investigate(request)
    except Exception as error:
        record(state, NODE, "a2a_call", reason=f"DB specialist failed: {type(error).__name__}")
        return []
    queries = "; ".join(f"{q.sql} (avg {q.avg_ms:.0f} ms, {q.calls} calls, {q.plan_summary})"
                        for q in found.suspected_queries[:3])
    text = f"Finding: {found.finding_type}. {found.summary} Queries: {queries or 'none'}. " \
           f"Recommendation: {found.recommendation or 'none'}"
    return [item("db_specialist", c.source_id, text if n == 0 else c.quote)
            for n, c in enumerate(found.evidence)]


def together(*calls) -> list[Evidence]:
    """Run independent read calls at the same time, keeping the results in a fixed order."""
    with ThreadPoolExecutor(max_workers=6) as pool:
        return [e for result in [pool.submit(c) for c in calls] for e in result.result()]
