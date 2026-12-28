"""Checks the seeded incident catalogue (Roadmap 4.8 and 4.10) against the contracts."""
from pathlib import Path
from typing import get_args

import pytest
import yaml

from contracts.schemas import Alert, IncidentType, ProposedFix, SourceType
from contracts.state import IncidentState

INCIDENTS = Path(__file__).resolve().parents[2] / "data" / "incidents"
IDS = [f"INC-{n:02d}" for n in range(1, 11)]
METRICS = {"latency_p99_ms", "error_rate", "req_per_sec", "cpu_pct",
           "mem_pct", "disk_pct", "db_conn_in_use", "restarts"}
BRANCHES = get_args(IncidentState.__annotations__["branch"])
ACTIONS = get_args(ProposedFix.model_fields["action"].annotation)


def load(incident_id: str) -> tuple[Alert, dict]:
    folder = INCIDENTS / incident_id
    alert = Alert.model_validate_json((folder / "alert.json").read_text(encoding="utf-8"))
    truth = yaml.safe_load((folder / "ground_truth.yaml").read_text(encoding="utf-8"))
    return alert, truth


def keyword_options(truth: dict) -> list[list[str]]:
    """A nested list holds alternatives: any one of them is enough."""
    return [k if isinstance(k, list) else [k] for k in truth["root_cause_keywords"]]


def test_catalogue_is_complete():
    assert sorted(p.name for p in INCIDENTS.iterdir() if p.is_dir()) == IDS


def test_each_incident_has_its_own_service():
    assert len({load(i)[0].service for i in IDS}) == len(IDS)


@pytest.mark.parametrize("incident_id", IDS)
def test_alert(incident_id):
    alert, _ = load(incident_id)
    assert alert.incident_id == incident_id
    assert alert.alert_id == f"ALERT-{incident_id}"
    assert alert.metric in METRICS
    assert alert.observed > alert.threshold
    assert alert.fired_at.utcoffset().total_seconds() == 0


@pytest.mark.parametrize("incident_id", IDS)
def test_ground_truth(incident_id):
    alert, truth = load(incident_id)
    assert set(truth) == {"incident_id", "root_cause", "root_cause_keywords", "incident_type",
                          "expected_branch", "key_evidence", "expected_fix"}
    assert truth["incident_id"] == incident_id
    IncidentType(truth["incident_type"])
    assert truth["expected_branch"] in BRANCHES
    assert truth["root_cause_keywords"]
    for words in keyword_options(truth):
        assert any(w.lower() in truth["root_cause"].lower() for w in words)

    assert truth["key_evidence"]
    for source_id in truth["key_evidence"]:
        source_type, service, _ = source_id.split(":", 2)
        assert source_type in get_args(SourceType)
        assert service == alert.service

    fix = truth["expected_fix"]
    assert fix["action"] in ACTIONS
    assert ("to_version" in fix) == (fix["action"] == "rollback")
    assert fix.get("to_version") != alert.version


@pytest.mark.parametrize("incident_id", IDS)
def test_alert_does_not_give_away_the_answer(incident_id):
    alert, truth = load(incident_id)
    text = f"{alert.title} {alert.description}".lower()
    assert not [w for words in keyword_options(truth) for w in words if w.lower() in text]
