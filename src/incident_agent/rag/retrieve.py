"""Route, filter, guard, grade and cite incident knowledge."""
import logging
from typing import Optional

from contracts.rag import (MAX_REWRITES, REWRITE_THRESHOLD, DocType, RAGResult,
                           RetrievedChunk, ServiceOwner)
from contracts.schemas import Citation
from incident_agent.config import settings
from incident_agent.rag.grader import grade
from incident_agent.rag.ingest import COLLECTION, KNOWLEDGE, client, embed, owners
from incident_agent.rag.rewriter import rewrite
from incident_agent.rag.router import route

logger = logging.getLogger(__name__)


def get_owner(service: str) -> ServiceOwner:
    """Approval checks read the maintained directory without loading a model."""
    return owners(KNOWLEDGE)[service]


def version_order(version: str | None) -> list[str]:
    if not version:
        return []
    parts = version.split(".")
    patterns = [version]
    if len(parts) >= 2:
        patterns.append(f"{parts[0]}.{parts[1]}.x")
    return list(dict.fromkeys([*patterns, "*"]))


def search(query: str, service: str, version: str | None,
           sources: list[DocType], k: int) -> list[RetrievedChunk]:
    # components selects the RAG implementation at import time.
    from incident_agent import components

    collection = client(settings.chroma_dir).get_collection(COLLECTION, embedding_function=None)
    if collection.metadata["model"] != settings.embedding_model:
        raise ValueError("EMBEDDING_MODEL differs from the indexed model")
    filters = [{"service": service}, {"doc_type": {"$in": sources}}]
    order = version_order(version)
    matches = [{"versions": {"$contains": v}} for v in order]
    if matches:
        filters.append(matches[0] if len(matches) == 1 else {"$or": matches})
    # Each service has only a few sections. Exact cosine ranking avoids approximate
    # nearest-neighbour misses when multiple versions have nearly identical text.
    result = collection.get(where={"$and": filters}, include=["embeddings", "metadatas", "documents"])
    if not result["ids"]:
        return []
    vector = None if sources == ["ownership"] else embed([query])[0]
    candidates = []
    for fields, text, stored in zip(result["metadatas"], result["documents"], result["embeddings"]):
        score = 1.0 if fields["doc_type"] == "ownership" else max(0, min(1, stored @ vector))
        candidates.append(RetrievedChunk(**fields, text=text, score=score))
    decision = components.check_retrieval(candidates, service, version)
    logger.info("guard=%s", decision.verdict)
    if decision.verdict == "block":
        return []
    safe = decision.value or []
    return sorted(safe, key=lambda c: rank(c, order))[:k]


def rank(chunk: RetrievedChunk, order: list[str]) -> tuple[int, float]:
    tier = min((order.index(v) for v in chunk.versions if v in order), default=len(order))
    return tier, -chunk.score


def retrieve(query: str, service: str, version: Optional[str] = None,
             source_hint: Optional[DocType] = None, k: int = 5) -> RAGResult:
    if k < 1:
        raise ValueError("k must be positive")
    sources = [source_hint] if source_hint else route(query)
    logger.info("route=%s service=%s version=%s", sources, service, version)
    rewrites = []
    current = query
    best = 0.0
    accepted = []
    for attempt in range(MAX_REWRITES + 1):
        candidates = search(current, service, version, sources, k)
        logger.info("retrieve=%d", len(candidates))
        question = query if not attempt else f"{query}\nSearch expansion (not evidence): {current}"
        graded = grade(question, candidates)
        score = max((c.score for c in graded), default=0.0)
        best = max(best, score)
        logger.info("grade=%.3f", score)
        accepted = [c for c in graded if c.score >= REWRITE_THRESHOLD]
        if accepted or attempt == MAX_REWRITES or not candidates:
            break  # Rewriting cannot change a metadata miss or a guardrail block.
        current = rewrite(query, service, attempt + 1)
        rewrites.append(current)
        logger.info("rewrite=%d", attempt + 1)

    order = version_order(version)
    accepted.sort(key=lambda c: rank(c, order))
    citations = [Citation(source_id=c.source_id, quote=c.text[:300]) for c in accepted]
    status = "found" if accepted else "not_found"
    logger.info("answer=%s citations=%s", status, [c.source_id for c in accepted])
    return RAGResult(status=status, answer="\n\n".join(c.text for c in accepted) or "I don't know",
                     chunks=accepted, citations=citations, sources_searched=sources,
                     original_query=query, rewrites=rewrites, grade=best)
