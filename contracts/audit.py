"""Audit log entry (Roadmap 4.7)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

AuditEvent = Literal["input", "retrieval", "tool_call", "a2a_call", "llm_call",
                     "approval", "execution", "output", "guardrail_block"]


# One line in the audit log
class AuditEntry(BaseModel):
    ts: datetime
    run_id: str
    incident_id: str
    node: str
    event: AuditEvent
    actor: str
    decision: Literal["allow", "block", "sanitized", "n/a"]
    reason: str = ""
    detail: dict = {}
