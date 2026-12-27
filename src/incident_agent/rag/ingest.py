"""Parse the curated knowledge base and persist section embeddings."""
import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from contracts.rag import RetrievedChunk, ServiceOwner
from incident_agent.config import settings

COLLECTION = "incident_knowledge"
KNOWLEDGE = Path("data/knowledge")


class Header(BaseModel):
    doc_id: str = Field(pattern=r"^[a-z0-9-]+$")
    doc_type: str
    service: str
    versions: list[str] = Field(min_length=1)
    symptoms: list[str]
    owner_team: str


def owners(root: Path) -> dict[str, ServiceOwner]:
    records = yaml.safe_load((root / "ownership.yaml").read_text(encoding="utf-8"))
    return {name: ServiceOwner(service=name, **fields)
            for name, fields in records["services"].items()}


def sections(root: Path):
    directory = owners(root)
    for owner in directory.values():
        yield RetrievedChunk(
            service=owner.service, doc_type="ownership", doc_id="ownership", versions=["*"],
            source_id=f"ownership:{owner.service}", section="ownership", score=0,
            text=f"Team {owner.team}. On call {owner.on_call}. Approvers "
                 f"{', '.join(owner.approvers)}. Escalation {owner.escalation}."), owner.service

    for kind in ("runbook", "postmortem"):
        for path in sorted((root / f"{kind}s").glob("*.md")):
            start, header, body = path.read_text(encoding="utf-8").split("---", 2)
            doc = Header.model_validate(yaml.safe_load(header))
            if start.strip() or doc.doc_type != kind or directory[doc.service].team != doc.owner_team:
                raise ValueError(f"Inconsistent front matter in {path}")
            parts = re.split(r"^#{1,6}[ \t]+(.+)$", body, flags=re.M)
            if len(parts) == 1:
                raise ValueError(f"No sections in {path}")
            for title, text in zip(parts[1::2], parts[2::2]):
                slug = re.sub("[^a-z0-9]+", "-", title.lower()).strip("-")
                if not text.strip():
                    continue
                chunk = RetrievedChunk(
                    source_id=f"{kind}:{doc.service}:{doc.doc_id}#{slug}", section=slug,
                    text=text.strip(), score=0, **doc.model_dump(exclude={"symptoms", "owner_team"}))
                yield chunk, " ".join([doc.service, title, *doc.symptoms])


@lru_cache(maxsize=1)
def _model(name: str):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        if name != "sentence-transformers/all-MiniLM-L6-v2":
            raise
        # Chroma ships an ONNX runner for this same model on hosts without PyTorch.
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

        encoder = ONNXMiniLM_L6_V2()
        return lambda texts: [vector.tolist() for vector in encoder(texts)]

    try:
        model = SentenceTransformer(name, device="cpu", local_files_only=True)
    except OSError:
        model = SentenceTransformer(name, device="cpu")
    return lambda texts: model.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()


def embed(texts: list[str]) -> list[list[float]]:
    return _model(settings.embedding_model)(texts)


@lru_cache(maxsize=1)
def client(path: str):
    import chromadb

    return chromadb.PersistentClient(path=path)


def ingest(knowledge_dir: str = "data/knowledge") -> int:
    rows = list(sections(Path(knowledge_dir)))
    ids = [c.source_id for c, _ in rows]
    if len(set(ids)) != len(ids) or not ids:
        raise ValueError("Knowledge base must contain unique, nonempty source IDs")
    vectors = embed([f"{context}\n{c.text}" for c, context in rows])
    db = client(settings.chroma_dir)
    collection = db.get_or_create_collection(
        COLLECTION, embedding_function=None, metadata={"model": settings.embedding_model})
    if collection.metadata["model"] != settings.embedding_model:
        raise ValueError("Use a new CHROMA_DIR when changing EMBEDDING_MODEL")
    previous = set(collection.get(include=[])["ids"])
    collection.upsert(ids=ids, embeddings=vectors, documents=[c.text for c, _ in rows],
                      metadatas=[c.model_dump(exclude={"text", "score"}) for c, _ in rows])
    if stale := previous.difference(ids):
        collection.delete(ids=sorted(stale))
    return len(ids)
