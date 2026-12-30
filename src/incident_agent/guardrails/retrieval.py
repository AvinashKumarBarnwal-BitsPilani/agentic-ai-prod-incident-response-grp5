"""Retrieval guardrail: what the knowledge base returns is checked before anyone reads it. Owner: M4."""
from typing import Optional, get_args

from contracts.guardrails import GuardDecision
from contracts.rag import DocType, RetrievedChunk
from incident_agent.guardrails.secrets import detect_injection, mask_secrets, neutralise

KNOWN_DOC_TYPES = set(get_args(DocType))


def _version_ok(chunk: RetrievedChunk, version: Optional[str]) -> bool:
    """A chunk fits if it is for any version, this exact version, or the same major.minor line."""
    if not version or not chunk.versions:
        return True
    parts = version.split(".")
    family = f"{parts[0]}.{parts[1]}.x" if len(parts) >= 2 else None
    return any(v in ("*", version, family) for v in chunk.versions)


def check_retrieval(chunks: list[RetrievedChunk], service: str,
                    version: Optional[str]) -> GuardDecision:
    """Keep only chunks from the curated corpus for this service and version line.
    Instruction-like sentences inside kept chunks are replaced, and secrets masked.

    value = the safe chunks. verdict is "allow" when nothing was changed, "sanitized" when
    something was removed or rewritten, and "block" when nothing safe is left of a non-empty list.
    """
    safe, dropped, cleaned = [], [], []
    for chunk in chunks:
        source_ok = (chunk.doc_type in KNOWN_DOC_TYPES
                     and chunk.source_id.startswith(f"{chunk.doc_type}:{chunk.service}"))
        if not source_ok or chunk.service != service or not _version_ok(chunk, version):
            dropped.append(chunk.source_id)
            continue
        text = mask_secrets(chunk.text)
        if detect_injection(text):
            text = neutralise(text)
        if text != chunk.text:
            cleaned.append(chunk.source_id)
            chunk = chunk.model_copy(update={"text": text})
        safe.append(chunk)

    if chunks and not safe:
        return GuardDecision(verdict="block", value=[],
                             reason=f"No chunk passed: {len(dropped)} outside the corpus, service or version")
    if dropped or cleaned:
        reason = (f"{len(dropped)} chunk(s) dropped (source, service or version), "
                  f"{len(cleaned)} cleaned (instructions or secrets)")
        return GuardDecision(verdict="sanitized", reason=reason, value=safe)
    return GuardDecision(verdict="allow", reason=f"{len(safe)} chunk(s) passed", value=safe)
