"""Guardrail decision type and action allow-list (Roadmap 4.6)."""
from typing import Any, Literal

from pydantic import BaseModel

ALLOWED_TOOLS = frozenset({"search_logs", "get_metrics", "list_deploys",
                           "rollback", "a2a:investigate_slow_queries"})
READ_TOOLS = frozenset({"search_logs", "get_metrics", "list_deploys"})
WRITE_TOOLS = frozenset({"rollback"})


# A guardrail's answer: allow, block or sanitized, and why
class GuardDecision(BaseModel):
    verdict: Literal["allow", "block", "sanitized"]
    reason: str
    value: Any = None
