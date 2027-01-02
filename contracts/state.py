"""LangGraph workflow state (Roadmap 4.2)."""
import operator
from typing import Annotated, Literal, Optional, TypedDict

from contracts.schemas import (Alert, Approval, Evidence, ExecutionResult, Hypothesis,
                               IncidentType, ProposedFix, Severity, VerificationResult)

MAX_VERIFY_LOOPS = 3

NODE_NAMES = ("triage", "gather_evidence", "form_hypothesis", "verify",
              "propose_fix", "human_approval", "execute", "draft_postmortem")


# The data that every workflow step reads and updates
class IncidentState(TypedDict, total=False):
    run_id: str
    incident_id: str
    alert: Alert
    service: str
    version: Optional[str]
    severity: Severity
    incident_type: IncidentType
    branch: Literal["deploy", "database", "runbook"]
    evidence: Annotated[list[Evidence], operator.add]   # nodes append, never overwrite
    hypothesis: Optional[Hypothesis]
    verification: Optional[VerificationResult]
    verify_attempts: int
    proposed_fix: Optional[ProposedFix]
    approval: Optional[Approval]
    execution: Optional[ExecutionResult]
    postmortem: Optional[str]
    final_report: Optional[str]
    status: Literal["running", "awaiting_approval", "resolved",
                    "not_confident", "rejected", "blocked"]
