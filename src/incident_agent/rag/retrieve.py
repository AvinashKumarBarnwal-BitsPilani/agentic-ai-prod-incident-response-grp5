"""route -> filtered retrieve -> grade -> rewrite -> cite / "I don't know". Owner: M2."""
from typing import Optional

from contracts.rag import DocType, RAGResult, ServiceOwner


def retrieve(query: str, service: str, version: Optional[str] = None,
             source_hint: Optional[DocType] = None, k: int = 5) -> RAGResult:
    raise NotImplementedError


def get_owner(service: str) -> ServiceOwner:
    """Raises KeyError if the service is unknown."""
    raise NotImplementedError
