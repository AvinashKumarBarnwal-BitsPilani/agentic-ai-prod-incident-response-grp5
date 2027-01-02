"""Stand-in for M2: returns every fixture document that fits the service and version."""
from contracts.rag import RAGResult, RetrievedChunk, ServiceOwner
from contracts.schemas import Citation
from incident_agent import components
from incident_agent.stubs.data import fixtures

APPROVERS = ["Priya Sharma", "Rahul Verma"]


# True if the document fits this version
def _version_matches(versions: list[str], version: str | None) -> bool:
    if version is None or "*" in versions or version in versions:
        return True
    return f"{version.rsplit('.', 1)[0]}.x" in versions


# Return the made-up documents for the service
def retrieve(query, service, version=None, source_hint=None, k=5) -> RAGResult:
    chunks = [
        RetrievedChunk(source_id=f"{d['doc_type']}:{service}:{d['doc_id']}#{d['section']}",
                       service=service, score=0.9, **d)
        for d in fixtures().get(service, {}).get("docs", [])
        if _version_matches(d["versions"], version) and source_hint in (None, d["doc_type"])
    ][:k]
    if chunks:
        decision = components.check_retrieval(chunks, service, version)
        chunks = [] if decision.verdict == "block" else decision.value
    return RAGResult(
        status="found" if chunks else "not_found",
        answer=chunks[0].text if chunks else None,
        chunks=chunks,
        citations=[Citation(source_id=c.source_id, quote=c.text[:300]) for c in chunks],
        sources_searched=[source_hint] if source_hint else ["runbook", "postmortem"],
        original_query=query, grade=max((c.score for c in chunks), default=0.0))


# Return the same made-up owner for every known service
def get_owner(service: str) -> ServiceOwner:
    if service not in fixtures():
        raise KeyError(service)
    return ServiceOwner(service=service, team="stand-in-team", on_call=APPROVERS[0],
                        approvers=APPROVERS, escalation="#stand-in-oncall")
