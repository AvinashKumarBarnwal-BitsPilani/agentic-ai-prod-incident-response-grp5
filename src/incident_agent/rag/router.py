"""Chooses which source(s) to search. Owner: M2."""
from contracts.rag import DocType


def route(query: str) -> list[DocType]:
    raise NotImplementedError
