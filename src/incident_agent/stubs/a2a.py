"""Stand-in for M3's A2A client: returns a fixed finding, with no agent or network call."""
from contracts.a2a import DBFindings, DBInvestigationRequest, SuspectQuery
from contracts.schemas import Citation
from incident_agent.stubs.data import fixtures


# Return the ready-made database finding for a service
def investigate(request: DBInvestigationRequest, timeout_s: int = 60) -> DBFindings:
    found = fixtures().get(request.service, {}).get("db")
    base = {"incident_id": request.incident_id, "service": request.service}
    source_id = f"db_specialist:{request.service}:task-stub#finding-1"
    if not found:
        text = "No slow queries, lock contention or pool problems found."
        return DBFindings(**base, finding_type="none", summary=text, suspected_queries=[],
                          evidence=[Citation(source_id=source_id, quote=text)],
                          recommendation="", confidence=0.8)
    return DBFindings(**base, finding_type=found["finding_type"], summary=found["summary"],
                      suspected_queries=[SuspectQuery(**found["query"])],
                      evidence=[Citation(source_id=source_id, quote=found["summary"][:300])],
                      recommendation=found["recommendation"], confidence=found["confidence"])
