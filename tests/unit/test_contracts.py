"""Smoke test: the shared contracts import and validate."""
import pytest
from pydantic import ValidationError

from contracts.guardrails import ALLOWED_TOOLS, READ_TOOLS, WRITE_TOOLS
from contracts.schemas import Alert, Hypothesis
from contracts.state import MAX_VERIFY_LOOPS


def _alert(**overrides):
    data = dict(alert_id="ALERT-INC-01", incident_id="INC-01", service="checkout-service",
                version="2.4.1", severity="SEV2", title="checkout-service 5xx rate > 5%",
                description="5xx error rate above threshold", fired_at="2026-12-30T02:15:00Z")
    data.update(overrides)
    return data


def test_alert_validates():
    assert Alert(**_alert()).service == "checkout-service"


def test_alert_rejects_oversized_description():
    with pytest.raises(ValidationError):
        Alert(**_alert(description="x" * 2001))


def test_hypothesis_confidence_bounds():
    with pytest.raises(ValidationError):
        Hypothesis(root_cause="x", incident_type="database", confidence=1.5,
                   supporting_evidence=[], citations=[])


def test_tool_sets_are_consistent():
    assert READ_TOOLS | WRITE_TOOLS <= ALLOWED_TOOLS
    assert not READ_TOOLS & WRITE_TOOLS
    assert "delete_database" not in ALLOWED_TOOLS


def test_verify_loop_cap():
    assert MAX_VERIFY_LOOPS == 3
