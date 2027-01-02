"""Core schemas (Roadmap 4.1). Times are ISO-8601 UTC; versions are bare semver ("2.4.1")."""
from datetime import datetime
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


# How serious the incident is; SEV1 is the worst
class Severity(str, Enum):
    SEV1 = "SEV1"
    SEV2 = "SEV2"
    SEV3 = "SEV3"


# The kind of problem behind the incident
class IncidentType(str, Enum):
    DEPLOY_REGRESSION = "deploy_regression"
    DATABASE = "database"
    CONFIG = "config"
    INFRA = "infra"            # certs, disk, memory
    DEPENDENCY = "dependency"  # third-party outage
    UNKNOWN = "unknown"


SourceType = Literal["log", "metric", "deploy", "runbook",
                     "postmortem", "ownership", "db_specialist"]


# The production alert that starts a run
class Alert(BaseModel):
    alert_id: str                      # "ALERT-INC-01"
    incident_id: str                   # "INC-01"
    service: str                       # must exist in ownership.yaml
    version: Optional[str] = None      # version running when the alert fired
    severity: Severity
    title: str = Field(max_length=200)
    description: str = Field(max_length=2000)
    metric: Optional[str] = None
    threshold: Optional[float] = None
    observed: Optional[float] = None
    fired_at: datetime
    labels: dict[str, str] = {}


# One piece of collected information, with its source
class Evidence(BaseModel):
    evidence_id: str                   # "ev-003"
    source_type: SourceType
    source_id: str                     # citation key: "<source_type>:<service>:<locator>"
    content: str                       # raw (masked) text, ALWAYS untrusted
    timestamp: Optional[datetime] = None
    trusted: bool = False              # True only for curated KB docs that passed check_retrieval
    suspicious: bool = False           # set by guardrails when instruction-like text is found


# A source and a short quote from it
class Citation(BaseModel):
    source_id: str
    quote: str = Field(max_length=300)


# The likely root cause and the evidence for it
class Hypothesis(BaseModel):
    root_cause: str
    incident_type: IncidentType
    confidence: float = Field(ge=0, le=1)
    supporting_evidence: list[str]     # evidence_ids
    citations: list[Citation]


# Whether the evidence supports the root cause
class VerificationResult(BaseModel):
    supported: bool
    reason: str
    missing_evidence: list[str] = []


# The suggested fix, waiting for approval
class ProposedFix(BaseModel):
    action: Literal["rollback", "manual_runbook", "none"]
    params: dict = {}                  # rollback -> {"service": ..., "to_version": ...}
    summary: str
    runbook_steps: list[str] = []
    risk: Literal["low", "medium", "high"]
    citations: list[Citation]


# A person's decision on the fix
class Approval(BaseModel):
    approved: bool
    approved_by: Optional[str] = None  # must be a listed approver for the service
    decided_at: Optional[datetime] = None
    comment: Optional[str] = None


# What happened when the fix was carried out
class ExecutionResult(BaseModel):
    action: str
    status: Literal["success", "failed", "blocked", "skipped"]
    detail: str
