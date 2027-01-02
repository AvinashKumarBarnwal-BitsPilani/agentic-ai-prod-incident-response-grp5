"""Agentic RAG schemas (Roadmap 4.3)."""
from typing import Literal, Optional

from pydantic import BaseModel

from contracts.schemas import Citation

DocType = Literal["runbook", "postmortem", "ownership"]
REWRITE_THRESHOLD = 0.5
MAX_REWRITES = 2


# One section of a knowledge base document, with its relevance score
class RetrievedChunk(BaseModel):
    source_id: str
    doc_id: str
    doc_type: DocType
    service: str
    versions: list[str]
    section: str
    text: str
    score: float


# The result of a document search, with citations
class RAGResult(BaseModel):
    status: Literal["found", "not_found"]
    answer: Optional[str]
    chunks: list[RetrievedChunk]
    citations: list[Citation]
    sources_searched: list[DocType]
    original_query: str
    rewrites: list[str] = []
    grade: float


# Who owns a service and who can approve a fix for it
class ServiceOwner(BaseModel):
    service: str
    team: str
    on_call: str
    approvers: list[str]
    escalation: str
