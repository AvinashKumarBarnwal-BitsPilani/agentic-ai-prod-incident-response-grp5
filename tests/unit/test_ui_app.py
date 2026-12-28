"""The UI: builds without a server, and every button works through the Controller (fake workflow, no LLM)."""
import json
import time
import uuid

import gradio as gr

from contracts.schemas import Approval
from incident_agent.ui import views
from incident_agent.ui.app import CUSTOM, TITLE, Controller, build_app
from incident_agent.ui.session import RunSession

# Positions in the outputs of tick() and snapshot()
(MSG, PROGRESS, TIMELINE, PANEL, CARD, NAMES, SUMMARY, REPORT, EVIDENCE, POSTMORTEM, AUDIT, AUDIT_FILE,
 RUN_BUTTON, TIMER) = range(14)
# Positions in the outputs of run()
R_CARD, R_MSG, R_DECISION = 0, 1, 2

REQUEST = {"incident_id": "INC-01", "service": "checkout-service", "root_cause": "2.4.1 broke payments",
           "action": "rollback", "params": {"service": "checkout-service", "to_version": "2.4.0"},
           "summary": "Roll back", "steps": [], "risk": "low", "sources": ["deploy:checkout-service:dep-0042"],
           "approvers": ["Priya Sharma", "Rahul Verma"]}


def fake_workflow(audit_dir, fail=None):
    """Like run_incident, including the approver check that human_approval does."""
    seen = {}

    def run(alert, auto_approve_as, approver):
        run_id = str(uuid.uuid4())

        def write(node, event, decision="allow", **detail):
            with open(audit_dir / f"{run_id}.jsonl", "a", encoding="utf-8") as file:
                file.write(json.dumps({"ts": "2026-12-28T06:45:24Z", "run_id": run_id,
                                       "incident_id": alert["incident_id"], "node": node, "event": event,
                                       "actor": "agent", "decision": decision, "reason": "", "detail": detail}) + "\n")
        write("check_input", "input")
        write("triage", "llm_call", "n/a")
        if fail:
            raise fail
        answer = seen["answer"] = approver(REQUEST)
        name, comment = answer["approved_by"], answer["comment"]
        if not answer["approved"]:
            status, ok = "rejected", False
        elif name not in REQUEST["approvers"]:
            status, ok, comment = "blocked", False, f"{name} is not a listed approver"
        else:
            status, ok = "resolved", True
        write("human_approval", "approval" if status != "blocked" else "guardrail_block", "allow" if ok else "block")
        write("draft_postmortem", "output")
        return {"run_id": run_id, "incident_id": alert["incident_id"], "status": status, "evidence": [],
                "approval": Approval(approved=ok, approved_by=name, comment=comment),
                "final_report": f"# report ({status})", "postmortem": "## Postmortem draft"}
    return run, seen


def controller(tmp_path, fail=None, approval_timeout_s=600):
    run, seen = fake_workflow(tmp_path, fail)
    return Controller(RunSession(run, tmp_path, approval_timeout_s)), seen


def tick_until(c, check, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        outputs = c.tick()
        if check(outputs):
            return outputs
        time.sleep(0.05)
    raise AssertionError("condition not reached")


def visible(update):
    return isinstance(update, dict) and update.get("visible")


def is_skip(value):
    return isinstance(value, dict) and set(value) == {"__type__"}


def waiting(outputs):
    return visible(outputs[PANEL])


def finished(outputs):
    return isinstance(outputs[TIMER], dict) and outputs[TIMER].get("active") is False


ALERT = views.load_alert_text("INC-01")


def test_app_builds():
    app = build_app()
    assert isinstance(app, gr.Blocks) and app.title == TITLE


def test_choosing_an_incident_loads_its_alert(tmp_path):
    c, _ = controller(tmp_path)
    text, card = c.select_incident("INC-02")
    assert json.loads(text)["incident_id"] == "INC-02" and "INC-02" in card
    assert all(is_skip(v) for v in c.select_incident(CUSTOM))


def test_a_bad_alert_does_not_start_a_run(tmp_path):
    c, _ = controller(tmp_path)
    outputs = c.run('{"incident_id": "INC-99"}')
    assert len(outputs) == 14 and "Alert contract" in outputs[R_MSG]
    assert not c.session.running and c.started is False


def test_approve_flow_end_to_end(tmp_path):
    c, seen = controller(tmp_path)
    started = c.run(ALERT)
    assert len(started) == 14 and started[R_MSG].startswith("Investigating INC-01")
    assert started[R_DECISION] == ""                       # an old decision message is cleared
    assert started[-1]["active"] is True and started[-2]["interactive"] is False

    out = tick_until(c, waiting)
    assert len(out) == 14 and out[MSG].startswith("Investigating INC-01")
    assert "Approval needed: rollback" in out[CARD] and out[NAMES]["choices"] == REQUEST["approvers"]
    assert "⏸️ Approval" in out[PROGRESS]
    assert is_skip(c.tick()[TIMELINE])                     # nothing new: the timeline is not redrawn

    message, panel = c.approve("", "")
    assert "Choose or type your name" in message and is_skip(panel)            # nothing sent yet
    message, panel = c.approve("Priya Sharma", "looks right")
    assert "Approval sent as **Priya Sharma**" in message and panel["visible"] is False
    assert c.approve("Priya Sharma", "")[0].startswith("Nothing is waiting")    # double click

    done = tick_until(c, finished)
    assert seen["answer"] == {"approved": True, "approved_by": "Priya Sharma", "comment": "looks right"}
    assert done[MSG].startswith("Finished INC-01 in ")
    assert "Resolved" in done[SUMMARY] and "Why" not in done[SUMMARY]
    assert done[REPORT] == "# report (resolved)" and done[POSTMORTEM] == "## Postmortem draft"
    assert [r[1] for r in done[AUDIT]] == ["check_input", "triage", "human_approval", "draft_postmortem"]
    assert "Audit log file" in done[AUDIT_FILE] and done[RUN_BUTTON]["interactive"] is True
    assert "✅ Postmortem" in done[PROGRESS]


def test_an_unlisted_approver_is_blocked_and_the_reason_shown(tmp_path):
    c, seen = controller(tmp_path)
    c.run(ALERT)
    tick_until(c, waiting)
    c.approve("Mallory", "")
    done = tick_until(c, finished)
    assert "Blocked" in done[SUMMARY] and "**Why:** Mallory is not a listed approver" in done[SUMMARY]


def test_reject_flow(tmp_path):
    c, seen = controller(tmp_path)
    c.run(ALERT)
    tick_until(c, waiting)
    message, _ = c.reject("Priya Sharma", "not now")
    assert message.startswith("Rejection sent")
    done = tick_until(c, finished)
    assert seen["answer"]["approved"] is False
    assert "Rejected" in done[SUMMARY] and "**Why:** Rejected by Priya Sharma: not now" in done[SUMMARY]


def test_no_answer_in_time_rejects_and_hides_the_panel(tmp_path):
    c, seen = controller(tmp_path, approval_timeout_s=0.3)
    c.run(ALERT)
    tick_until(c, waiting)
    done = tick_until(c, finished)
    assert seen["answer"] == {"approved": False, "approved_by": None, "comment": "No answer within 0.3 seconds"}
    assert "Rejected" in done[SUMMARY] and "**Why:** No answer within 0.3 seconds" in done[SUMMARY]
    assert c.snapshot()[PANEL]["visible"] is False
    assert c.approve("Priya Sharma", "")[0].startswith("Nothing is waiting")    # a late click is refused


def test_only_one_run_at_a_time(tmp_path):
    c, _ = controller(tmp_path)
    c.run(ALERT)
    assert "already in progress" in c.run(ALERT)[R_MSG]
    tick_until(c, waiting)
    c.reject("Priya Sharma", "")
    tick_until(c, finished)


def test_a_failed_run_is_shown(tmp_path):
    c, _ = controller(tmp_path, fail=RuntimeError("Groq is down"))
    c.run(ALERT)
    done = tick_until(c, finished)
    assert "The run failed" in done[SUMMARY] and "Groq is down" in done[SUMMARY]
    assert done[MSG].startswith("Finished INC-01")


def test_a_reloaded_page_gets_everything_back(tmp_path):
    c, _ = controller(tmp_path)
    fresh = c.snapshot()
    assert len(fresh) == 14 and fresh[MSG] == "" and fresh[TIMELINE] == []
    assert fresh[PANEL]["visible"] is False and fresh[TIMER]["active"] is False

    c.run(ALERT)
    tick_until(c, waiting)
    during = c.snapshot()
    assert during[PANEL]["visible"] is True and "Approval needed" in during[CARD]
    assert during[TIMER]["active"] is True and len(during[TIMELINE]) == 2
    assert during[MSG].startswith("Investigating INC-01")

    c.session.answer(True, "Priya Sharma")
    tick_until(c, finished)
    after = c.snapshot()
    assert "Resolved" in after[SUMMARY] and after[REPORT] == "# report (resolved)" and len(after[TIMELINE]) == 4
    assert after[RUN_BUTTON]["interactive"] is True and after[TIMER]["active"] is False
    assert after[MSG].startswith("Finished INC-01")


def test_status_and_eval_tab(tmp_path):
    c, _ = controller(tmp_path)
    assert "LLM key" in c.status()
    assert c.eval_results().startswith("# Evaluation results")
