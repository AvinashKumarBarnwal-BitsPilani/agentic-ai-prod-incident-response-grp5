"""Unit tests for the M4 audit log."""
import json
from datetime import datetime, timezone

import pytest

from contracts.audit import AuditEntry
from incident_agent.audit import logger


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(logger, "path_for", lambda run_id, folder=None: tmp_path / f"{run_id}.jsonl")
    logger._last_hash.clear()
    return tmp_path


def entry(n=0, **detail):
    return AuditEntry(ts=datetime.now(timezone.utc), run_id="run-1", incident_id="INC-10", node="gather_evidence",
                      event="tool_call", actor="agent", decision="allow", reason=f"step {n}", detail=detail)


def test_lines_are_appended_and_masked(folder):
    logger.log(entry(0, args={"query": "password=example-only-123 api_key=FAKE-KEY-0000"}))
    logger.log(entry(1))
    lines = (folder / "run-1.jsonl").read_text().splitlines()
    assert len(lines) == 2
    assert "example-only-123" not in lines[0] and "FAKE-KEY-0000" not in lines[0] and "****" in lines[0]
    assert json.loads(lines[1])["reason"] == "step 1"


def test_hash_chain_detects_edits_and_deletions(folder):
    for n in range(3):
        logger.log(entry(n))
    assert logger.verify("run-1") == (True, "chain intact")
    path = folder / "run-1.jsonl"
    lines = path.read_text().splitlines()
    path.write_text("\n".join([lines[0], lines[2]]) + "\n")
    assert logger.verify("run-1")[0] is False
    path.write_text("\n".join([lines[0], lines[1].replace("step 1", "step X"), lines[2]]) + "\n")
    assert logger.verify("run-1")[0] is False


def test_chain_continues_after_a_restart(folder):
    logger.log(entry(0))
    logger._last_hash.clear()          # a new process reads the last hash from the file
    logger.log(entry(1))
    assert logger.verify("run-1")[0]


@pytest.mark.parametrize("detail", [
    {"query": 'password="abc-123"'}, {"password": "abc-123"}, {"args": {"db_password": "abc-123"}},
    {"body": '{"token": "abc-123"}'}, {"items": ["token=abc-123"]}])
def test_secrets_in_any_shape_are_masked(folder, detail):
    logger.log(entry(0, **detail))
    line = (folder / "run-1.jsonl").read_text()
    assert "abc-123" not in line and "****" in line
    assert logger.verify("run-1")[0]


@pytest.mark.parametrize("text", ["token=", "password: ", "secret='", "-----BEGIN PRIVATE KEY-----"])
def test_text_that_ends_in_a_key_name_does_not_break_the_log(folder, text):
    logger.log(entry(0, first=text, second="kept"))
    saved = json.loads((folder / "run-1.jsonl").read_text())["detail"]
    assert saved == {"first": text, "second": "kept"}
