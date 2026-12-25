"""Retrieval guardrail. Owner: M4."""
from typing import Optional

from contracts.guardrails import GuardDecision
from contracts.rag import RetrievedChunk


def check_retrieval(chunks: list[RetrievedChunk], service: str,
                    version: Optional[str]) -> GuardDecision:
    raise NotImplementedError
