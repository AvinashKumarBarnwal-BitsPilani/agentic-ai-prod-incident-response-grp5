"""gather_evidence: a shared baseline, then one extra step that depends on the branch. Owner: M1."""
from datetime import timedelta

from langgraph.graph import END, START, StateGraph

from contracts.state import IncidentState
from incident_agent.workflow import evidence as ev

NODE = "gather_evidence"


def _query(state: IncidentState) -> str:
    """Search text: what verify said was missing, otherwise the alert and the top error."""
    check = state.get("verification")
    if check and check.missing_evidence:
        return " ".join(check.missing_evidence)[:400]
    errors = [e.content.split(": ", 1)[-1] for e in state.get("evidence", [])
              if e.source_type == "log" and not e.suspicious]
    return " ".join([state["alert"].title, state["alert"].description, *errors[:1]])[:400]


def baseline(state: IncidentState) -> dict:
    """Logs, metrics, deploys and documents. Each retry looks further back."""
    end, retries = state["alert"].fired_at, state.get("verify_attempts", 0)
    start = end - timedelta(hours=1 + 5 * retries)
    found = ev.together(
        lambda: ev.deploys(state, end - timedelta(days=1 + 6 * retries)),
        lambda: ev.logs(state, start, end),
        *[lambda name=name: ev.metric(state, name, start, end) for name in ev.METRICS],
        lambda: ev.documents(state, _query(state)))
    return {"evidence": ev.number_new(state, found)}


def deploy_checks(state: IncidentState) -> dict:
    """Compare metrics before and after the latest deploy."""
    times = [e.timestamp for e in state["evidence"] if e.source_type == "deploy" and e.timestamp]
    if not times:
        return {}
    split, end = max(times), state["alert"].fired_at
    names = dict.fromkeys([state["alert"].metric or "error_rate", "error_rate", "mem_pct", "req_per_sec"])
    found = ev.together(*[
        lambda name=name: ev.metric(state, name, split - timedelta(hours=1), end, split)
        for name in names if name in ev.METRICS])
    return {"evidence": ev.number_new(state, found)}


def database_checks(state: IncidentState) -> dict:
    """Ask the DB Specialist Agent through an A2A task."""
    if any(e.source_type == "db_specialist" for e in state["evidence"]):
        return {}
    return {"evidence": ev.number_new(state, ev.database_findings(state))}


def runbook_checks(state: IncidentState) -> dict:
    """Search runbooks and past postmortems separately."""
    query = _query(state)
    found = ev.together(lambda: ev.documents(state, query, "runbook"),
                        lambda: ev.documents(state, query, "postmortem"))
    return {"evidence": ev.number_new(state, found)}


# Collect the common evidence first, then what the branch needs
def build_gather_graph():
    graph = StateGraph(IncidentState)
    graph.add_node("baseline", baseline)
    for name, step in (("deploy", deploy_checks), ("database", database_checks), ("runbook", runbook_checks)):
        graph.add_node(f"{name}_checks", step)
        graph.add_edge(f"{name}_checks", END)
    graph.add_edge(START, "baseline")
    graph.add_conditional_edges("baseline", lambda state: state["branch"], {
        "deploy": "deploy_checks", "database": "database_checks", "runbook": "runbook_checks"})
    return graph.compile()


gather_graph = build_gather_graph()


# Run the evidence steps and return only the new items
def gather_evidence(state: IncidentState) -> dict:
    # The subgraph returns old and new evidence. Return only the new items, because the
    # main graph appends whatever this node returns.
    before = len(state.get("evidence", []))
    return {"evidence": gather_graph.invoke(state)["evidence"][before:]}
