"""Scores chunk relevance 0..1 (uses get_llm(fast=True)). Owner: M2."""
from contracts.rag import RetrievedChunk


def grade(query: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    raise NotImplementedError
