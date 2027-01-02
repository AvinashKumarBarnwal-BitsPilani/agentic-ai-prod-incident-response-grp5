"""A2A DB specialist task payloads (Roadmap 4.5)."""
from typing import Literal

from pydantic import BaseModel

from contracts.schemas import Citation

A2A_SKILL_ID = "investigate_slow_queries"


# The task we send to the DB specialist
class DBInvestigationRequest(BaseModel):
    incident_id: str
    service: str
    symptom: str
    start: str
    end: str


# One query that may be causing the problem
class SuspectQuery(BaseModel):
    query_id: str
    sql: str
    avg_ms: float
    calls: int
    plan_summary: str


# The DB specialist's answer, with evidence
class DBFindings(BaseModel):
    incident_id: str
    service: str
    finding_type: Literal["missing_index", "lock_contention",
                          "connection_pool_exhausted", "none"]
    summary: str
    suspected_queries: list[SuspectQuery]
    evidence: list[Citation]
    recommendation: str
    confidence: float
