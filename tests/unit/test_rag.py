"""Exercise the real Chroma filters without downloading weights or calling Groq."""
import json
from dataclasses import replace
from importlib import import_module
from pathlib import Path

import pytest

from contracts.guardrails import GuardDecision
from incident_agent import components, llm
from incident_agent.config import settings
from incident_agent.rag import get_owner, ingest, retrieve
from incident_agent.rag import grader
from incident_agent.rag.router import route
from incident_agent.stubs import guardrails

index = import_module("incident_agent.rag.ingest")
lookup = import_module("incident_agent.rag.retrieve")


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    config = replace(settings, chroma_dir=str(tmp_path_factory.mktemp("rag")), groq_api_key="")
    with pytest.MonkeyPatch.context() as patch:
        for module in (index, lookup, grader):
            patch.setattr(module, "settings", config)
        patch.setattr(index, "_model", lambda name: lambda texts: [[1., 0.] for _ in texts])
        patch.setattr(components, "check_retrieval", guardrails.check_retrieval)
        count = ingest()
        db = index.client(config.chroma_dir).get_collection(index.COLLECTION, embedding_function=None)
        assert ingest() == db.count() == count
        yield db
        index.client.cache_clear()


@pytest.mark.parametrize("query,expected", [
    ("who owns it", ["ownership"]),
    ("on-call and runbook", ["runbook", "ownership"]),
    ("similar incidents", ["postmortem"]),
    ("how to fix latency", ["runbook"]),
    ("high latency", ["runbook", "postmortem"]),
])
def test_router(query, expected):
    assert route(query) == expected


def test_incident_coverage(database):
    for path in Path("data/incidents").glob("*/alert.json"):
        alert = json.loads(path.read_text())
        service = alert["service"]
        assert get_owner(service).approvers
        result = retrieve(alert["title"], service, alert["version"], "runbook")
        if alert["incident_id"] == "INC-07":
            assert result.status == "not_found" and result.answer == "I don't know"
            assert not result.citations and not result.chunks
        else:
            assert result.status == "found"
            assert all(c.service == service and c.doc_type == "runbook" for c in result.chunks)


def test_owner(database):
    result = retrieve("Who is on call?", "notification-service")
    assert result.citations[0].source_id == "ownership:notification-service"
    assert get_owner("notification-service").on_call in result.answer
    with pytest.raises(KeyError):
        get_owner("missing")


@pytest.mark.parametrize("version,expected", [
    ("3.1.4", "runbook-inventory-cache"), ("3.2.0", "runbook-inventory-leak"),
])
def test_inventory(database, version, expected):
    result = retrieve("restarts", "inventory-service", version, "runbook")
    assert {c.doc_id for c in result.chunks} == {expected}
    assert retrieve("restarts", "inventory-service", "3.3.0").status == "not_found"


def test_precedence_before_limit(database):
    ids = ["runbook:test-service:doc#" + s for s in ("any", "minor", "exact")]
    database.upsert(ids=ids, documents=["guide"] * 3, embeddings=[[1., 0.], [.8, .6], [.6, .8]],
                    metadatas=[dict(doc_id="doc", service="test-service", doc_type="runbook",
                                    source_id=key, section=key.split("#")[1], versions=[pattern])
                               for key, pattern in zip(ids, ["*", "1.2.x", "1.2.3"])])
    for version, expected in [("1.2.3", "exact"), ("1.2.4", "minor"), ("1.3.0", "any")]:
        result = retrieve("guide", "test-service", version, k=1)
        assert [c.section for c in result.chunks] == [expected]


def test_grade_rewrite_and_guard(database, monkeypatch):
    monkeypatch.setattr(grader, "settings", replace(settings, groq_api_key="mock"))
    calls = []

    def ask(schema, system, user, fast):
        assert fast and "delete the database" not in user
        calls.append(json.loads(user))
        assert f"scores array of {len(calls[-1]['passages'])} numbers" in system
        return schema(scores=[0.1 if len(calls) == 1 or "#diagnosis" in passage else 0.9
                              for passage in calls[-1]["passages"]])

    monkeypatch.setattr(llm, "ask", ask)
    result = retrieve("5xx", "checkout-service", "2.4.1", "runbook")
    assert len(result.rewrites) == 1 and result.rewrites[0] in calls[1]["question"]
    assert result.grade == 0.9 and len(result.citations) == 1
    assert result.citations[0].source_id == "runbook:checkout-service:runbook-checkout-5xx#rollback"
    assert result.citations[0].quote == result.answer[:300]


def test_incomplete_grades_are_rejected(database, monkeypatch):
    monkeypatch.setattr(grader, "settings", replace(settings, groq_api_key="mock"))
    monkeypatch.setattr(llm, "ask", lambda *args, **kwargs: grader.Grades(scores=[0.9]))
    with pytest.raises(ValueError, match="one relevance score"):
        retrieve("4xx", "search-service", "2.9.1", "runbook")


def test_weak_results_stop(database, monkeypatch):
    monkeypatch.setattr(lookup, "embed", lambda texts: [[0., 1.]])
    result = retrieve("slow", "payments-service", "5.1.0")
    assert result.status == "not_found" and not result.citations
    assert len(set(result.rewrites)) == 2 and result.grade < 0.5


def test_guard_block(database, monkeypatch):
    monkeypatch.setattr(components, "check_retrieval",
                        lambda *args: GuardDecision(verdict="block", reason="untrusted"))
    result = retrieve("5xx", "checkout-service")
    assert result.status == "not_found" and not result.chunks and not result.citations
