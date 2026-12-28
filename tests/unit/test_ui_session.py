"""RunSession: the bridge between the browser and run_incident. A fake workflow, so no LLM or browser."""
import json
import threading
import time
import uuid

import pytest

from incident_agent.ui.session import RunSession, drain

ALERT = {"incident_id": "INC-01", "service": "checkout-service"}
REQUEST = {"incident_id": "INC-01", "service": "checkout-service", "action": "rollback",
           "params": {"to_version": "2.4.0"}, "approvers": ["Priya Sharma"]}


def write(audit_dir, run_id, node, event="tool_call", incident_id="INC-01", **extra):
    with open(audit_dir / f"{run_id}.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps({"run_id": run_id, "incident_id": incident_id, "node": node, "event": event,
                               **extra}) + "\n")


def fake_workflow(audit_dir, ask=True, fail=None, gate=None):
    """Behaves like run_incident: writes audit lines, may pause for approval, returns the final state."""
    seen = {}

    def run(alert, auto_approve_as, approver):
        run_id = str(uuid.uuid4())
        write(audit_dir, run_id, "check_input", "input")
        write(audit_dir, run_id, "triage", "llm_call")
        if gate:
            gate.wait(5)                     # lets a test look at the run while it is in progress
        if fail:
            raise fail
        answer = approver(REQUEST) if ask else None
        seen["answer"] = answer
        write(audit_dir, run_id, "human_approval", "approval", actor=(answer or {}).get("approved_by"))
        write(audit_dir, run_id, "draft_postmortem", "output")
        return {"run_id": run_id, "incident_id": alert["incident_id"],
                "status": "resolved" if answer and answer["approved"] else "rejected", "answer": answer}
    return run, seen


@pytest.fixture
def audit_dir(tmp_path):
    folder = tmp_path / "audit"
    folder.mkdir()
    return folder


def test_approve_path_returns_the_answer_to_the_workflow(audit_dir):
    run, seen = fake_workflow(audit_dir)
    session = RunSession(run, audit_dir)
    session.start(ALERT)

    update = drain(session)
    assert update.pending == REQUEST and not update.done
    assert [e["node"] for e in update.entries] == ["check_input", "triage"]

    assert session.answer(True, "  Priya Sharma ", "looks right")
    assert session.wait(5)
    final = drain(session)
    assert final.done and final.error is None and final.pending is None
    assert seen["answer"] == {"approved": True, "approved_by": "Priya Sharma", "comment": "looks right"}
    assert final.state["status"] == "resolved"
    assert [e["node"] for e in final.entries] == ["human_approval", "draft_postmortem"]   # only the new lines


def test_reject_path(audit_dir):
    run, seen = fake_workflow(audit_dir)
    session = RunSession(run, audit_dir)
    session.start(ALERT)
    drain(session)
    assert session.answer(False, "Priya Sharma", "")
    session.wait(5)
    assert seen["answer"] == {"approved": False, "approved_by": "Priya Sharma", "comment": None}
    assert session.poll().state["status"] == "rejected"


def test_the_approval_rules_stay_in_the_workflow(audit_dir):
    """The session passes on any name: checking it against ownership.yaml is human_approval's job."""
    run, seen = fake_workflow(audit_dir)
    session = RunSession(run, audit_dir)
    session.start(ALERT)
    drain(session)
    session.answer(True, "Mallory", None)
    session.wait(5)
    assert seen["answer"]["approved_by"] == "Mallory"


def test_no_answer_rejects_after_the_timeout(audit_dir):
    run, seen = fake_workflow(audit_dir)
    session = RunSession(run, audit_dir, approval_timeout_s=0.2)
    session.start(ALERT)
    assert session.wait(5)
    assert seen["answer"]["approved"] is False
    assert "No answer within 0.2 seconds" in seen["answer"]["comment"]
    assert session.answer(True, "Priya Sharma") is False          # too late


def test_answer_only_works_while_a_request_is_waiting(audit_dir):
    gate = threading.Event()
    run, seen = fake_workflow(audit_dir, gate=gate)
    session = RunSession(run, audit_dir)
    assert session.answer(True, "Priya Sharma") is False          # nothing started
    session.start(ALERT)
    assert session.answer(True, "Priya Sharma") is False          # running, but not waiting yet
    gate.set()
    drain(session)
    assert session.answer(True, "Priya Sharma") is True
    assert session.answer(False, "Someone else") is False         # a double click does not count
    session.wait(5)
    assert seen["answer"]["approved"] is True


def test_a_failing_run_is_reported_not_raised(audit_dir):
    run, _ = fake_workflow(audit_dir, fail=TimeoutError("Groq did not answer"))
    session = RunSession(run, audit_dir)
    session.start(ALERT)
    update = drain(session)
    assert update.done and update.state is None
    assert update.error == "TimeoutError: Groq did not answer"
    assert [e["node"] for e in update.entries] == ["check_input", "triage"]      # what happened before


def test_a_run_without_approval_finishes(audit_dir):
    run, seen = fake_workflow(audit_dir, ask=False)
    session = RunSession(run, audit_dir)
    session.start(ALERT)
    update = drain(session)
    assert update.done and update.pending is None and seen["answer"] is None
    assert len(update.entries) == 4


def test_only_one_run_at_a_time(audit_dir):
    gate = threading.Event()
    run, _ = fake_workflow(audit_dir, gate=gate)
    session = RunSession(run, audit_dir)
    session.start(ALERT)
    with pytest.raises(RuntimeError, match="already in progress"):
        session.start(ALERT)
    gate.set()
    drain(session)
    session.answer(True, "Priya Sharma")
    session.wait(5)
    session.start(ALERT)                       # a finished session can start again, with a clean slate
    update = drain(session)
    assert update.pending == REQUEST and [e["node"] for e in update.entries] == ["check_input", "triage"]
    session.answer(False, "Priya Sharma")
    session.wait(5)


def test_other_audit_files_are_ignored(audit_dir):
    write(audit_dir, "older-run", "triage")                                   # existed before the start
    gate = threading.Event()

    def run(alert, auto_approve_as, approver):
        write(audit_dir, "other-incident", "triage", incident_id="INC-07")    # someone else's new file
        time.sleep(0.05)
        write(audit_dir, "ours", "check_input", "input")
        gate.wait(5)
        return {"run_id": "ours", "incident_id": "INC-01", "status": "resolved"}

    session = RunSession(run, audit_dir)
    session.start(ALERT)
    time.sleep(0.3)
    first = session.poll()
    gate.set()
    session.wait(5)
    rest = drain(session)
    entries = first.entries + rest.entries
    assert [(e["run_id"], e["node"]) for e in entries] == [("ours", "check_input")]


def test_a_half_written_line_waits_for_the_next_poll(audit_dir):
    gate, release = threading.Event(), threading.Event()

    def run(alert, auto_approve_as, approver):
        write(audit_dir, "r1", "check_input", "input")
        with open(audit_dir / "r1.jsonl", "a", encoding="utf-8") as file:
            file.write('{"run_id": "r1", "incident_id": "INC-01", "node": "tri')   # no newline yet
        gate.set()
        release.wait(5)
        with open(audit_dir / "r1.jsonl", "a", encoding="utf-8") as file:
            file.write('age", "event": "llm_call"}\n')
        return {"run_id": "r1", "incident_id": "INC-01", "status": "resolved"}

    session = RunSession(run, audit_dir)
    session.start(ALERT)
    gate.wait(5)
    assert [e["node"] for e in session.poll().entries] == ["check_input"]
    release.set()
    session.wait(5)
    assert [e["node"] for e in session.poll().entries] == ["triage"]


def test_missing_audit_folder_is_not_an_error(tmp_path):
    def run(alert, auto_approve_as, approver):
        return {"run_id": "r1", "incident_id": "INC-01", "status": "blocked"}

    session = RunSession(run, tmp_path / "does-not-exist")
    session.start(ALERT)
    update = drain(session)
    assert update.done and update.entries == [] and update.state["status"] == "blocked"
