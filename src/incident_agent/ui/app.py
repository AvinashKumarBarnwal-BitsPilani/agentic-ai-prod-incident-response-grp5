"""Gradio layout and event wiring. Owner: M3.

    python -m incident_agent.ui        then open http://127.0.0.1:7860

Run starts the incident in a RunSession (background thread). A 0.5 s timer then asks the session
what changed and updates the page: progress, timeline, the approval panel while a request waits,
and the results once the run ends. Approve and Reject only pass the decision on: the workflow
checks the name against ownership.yaml and guards the rollback exactly as it does for the CLI.

Controller holds the logic, so tests can press every button without a browser.
"""
import threading
import time

import gradio as gr

from incident_agent.ui import health, views
from incident_agent.ui.session import RunSession

TITLE = "Incident Response Assistant"
POLL_S = 0.5
CUSTOM = "Custom alert"
CSS = """
#approval {border: 2px solid #9673a6; border-radius: 10px; padding: 8px; background: #f7f2fa;}
#progress p {font-size: 15px;}
"""


class Controller:
    """Button and timer handlers. Each returns the values for its outputs, in order."""

    def __init__(self, session: RunSession | None = None):
        self.session = session or RunSession()
        self.audit_dir = self.session.audit_dir
        self._lock = threading.Lock()
        self.entries: list[dict] = []
        self.request: dict | None = None        # the approval request on screen
        self.finished = True                    # no run in progress
        self.started = False                    # at least one run was started
        self.state: dict | None = None          # final state of the last run
        self.error: str | None = None
        self.incident_id = ""
        self.started_at = 0.0
        self.seconds = 0.0                      # how long the last run took

    def _message(self, finished: bool) -> str:
        if not self.started:
            return ""
        if finished:
            return f"Finished {self.incident_id} in {self.seconds:.0f} s."
        return f"Investigating {self.incident_id}… {time.monotonic() - self.started_at:.0f} s"

    # ---------------------------------------------------------------- alert

    def select_incident(self, incident_id: str):
        if not incident_id or incident_id == CUSTOM:
            return gr.skip(), gr.skip()
        text = views.load_alert_text(incident_id)
        return text, views.alert_card(views.parse_alert(text))

    # ---------------------------------------------------------------- run

    def run(self, alert_text: str):
        """Outputs: card, message, decision, progress, timeline, approval panel, results..., run button, timer."""
        try:
            alert = views.parse_alert(alert_text or "")
        except ValueError as error:
            return (gr.skip(), f"❌ {error}", *[gr.skip()] * 12)
        with self._lock:
            if self.session.running:
                return (gr.skip(), "⏳ A run is already in progress. Wait for it to finish.", *[gr.skip()] * 12)
            self.entries, self.request, self.finished, self.started = [], None, False, True
            self.state = self.error = None
            self.incident_id, self.started_at = alert["incident_id"], time.monotonic()
            self.session.start(alert)
        return (views.alert_card(alert), self._message(False), "", views.progress([]), [],
                gr.update(visible=False), "", "", [], "", [], "",
                gr.update(interactive=False), gr.update(active=True))

    def tick(self):
        """Outputs: message, progress, timeline, approval panel, approval card, approver, results...,
        run button, timer."""
        update = self.session.poll()
        with self._lock:
            self.entries += update.entries
            entries = list(self.entries)
            changed = bool(update.entries)
            new_request = update.pending is not None and update.pending is not self.request
            gone_request = update.pending is None and self.request is not None
            self.request = update.pending
            finishing = update.done and not self.finished
            self.finished = self.finished or update.done
            if finishing:
                self.state, self.error = update.state, update.error
                self.seconds = time.monotonic() - self.started_at
            message = self._message(self.finished)
        status = (update.state or {}).get("status")

        progress = views.progress(entries, update.pending, update.done, status) \
            if changed or new_request or gone_request or finishing else gr.skip()
        timeline = views.timeline_rows(entries) if changed else gr.skip()
        if new_request:
            panel = gr.update(visible=True)
            card = views.approval_card(update.pending)
            names = gr.update(choices=views.approvers(update.pending), value=None)
        elif gone_request:
            panel, card, names = gr.update(visible=False), gr.skip(), gr.skip()
        else:
            panel = card = names = gr.skip()

        if not finishing:
            return (message, progress, timeline, panel, card, names, *[gr.skip()] * 8)
        state = update.state
        return (message, progress, timeline, gr.update(visible=False), card, names,
                views.result_summary(state, update.error, entries), views.report(state), views.evidence_rows(state),
                views.postmortem(state), views.audit_rows(entries),
                f"Audit log file: `{views.audit_path(state, self.audit_dir)}`" if state else "",
                gr.update(interactive=True), gr.update(active=False))

    # ---------------------------------------------------------------- approval

    def approve(self, name: str, comment: str):
        if not (name or "").strip():
            return "✋ Choose or type your name first. Only a listed approver can approve.", gr.skip()
        return self._answer(True, name, comment)

    def reject(self, name: str, comment: str):
        return self._answer(False, name, comment)

    def _answer(self, approved: bool, name: str, comment: str):
        if not self.session.answer(approved, name, comment):
            return "Nothing is waiting for a decision (it may have timed out).", gr.update(visible=False)
        verb = "Approval" if approved else "Rejection"
        return (f"{verb} sent as **{(name or 'an unnamed person').strip()}**. The workflow checks the name "
                "against ownership.yaml.", gr.update(visible=False))

    # ---------------------------------------------------------------- page load

    def status(self):
        return health.status_line(health.run_checks())

    def snapshot(self):
        """Everything on screen, redrawn from what is stored: for a page that is (re)loaded.

        Same outputs as tick(). The run lives in this process, so a reload during a run picks it up.
        """
        with self._lock:
            entries, request, finished = list(self.entries), self.request, self.finished
            state, error, started = self.state, self.error, self.started
            message = self._message(finished)
        status = (state or {}).get("status")
        done = finished and started
        results = [views.result_summary(state, error, entries), views.report(state), views.evidence_rows(state),
                   views.postmortem(state), views.audit_rows(entries),
                   f"Audit log file: `{views.audit_path(state, self.audit_dir)}`" if state else ""] \
            if done else ["", "", [], "", [], ""]
        return (message, views.progress(entries, request, done, status), views.timeline_rows(entries),
                gr.update(visible=request is not None), views.approval_card(request) if request else "",
                gr.update(choices=views.approvers(request), value=None), *results,
                gr.update(interactive=finished), gr.update(active=not finished))

    def eval_results(self):
        return views.eval_summary()


def build_app(controller: Controller | None = None) -> gr.Blocks:
    c = controller or Controller()
    incidents = views.list_incidents()
    first = incidents[0] if incidents else None
    first_text = views.load_alert_text(first) if first else "{}"

    with gr.Blocks(title=TITLE) as app:
        gr.Markdown(f"# 🚨 {TITLE}\nAlert → evidence → hypothesis → verify → fix → **your approval** → "
                    "execute → postmortem. Group 5, Agentic AI.")
        with gr.Row():
            status = gr.Markdown("Checking the setup…")
            refresh = gr.Button("Check again", size="sm", scale=0, min_width=120)

        with gr.Row():
            with gr.Column(scale=2):
                incident = gr.Dropdown(incidents + [CUSTOM], value=first, label="Seeded incident")
                alert_box = gr.Code(first_text, language="json", label="Alert (edit it or paste your own)",
                                    interactive=True, lines=14)
                card = gr.Markdown(views.alert_card(views.parse_alert(first_text)) if first else "")
                run_button = gr.Button("▶ Run investigation", variant="primary")
                message = gr.Markdown()
            with gr.Column(scale=3):
                progress = gr.Markdown(views.progress([]), elem_id="progress")
                timeline = gr.Dataframe(headers=views.TIMELINE_HEADERS, value=[], interactive=False, wrap=True,
                                        max_height=460, column_widths=["9%", "13%", "30%", "11%", "37%"],
                                        label="Live timeline (from the audit log)")

        with gr.Group(visible=False, elem_id="approval") as approval:
            approval_card = gr.Markdown()
            with gr.Row():
                approver = gr.Dropdown([], label="Your name", allow_custom_value=True,
                                       info="Pick a listed approver or type another name (it will be blocked)")
                comment = gr.Textbox(label="Comment (optional)")
            with gr.Row():
                approve_button = gr.Button("✅ Approve", variant="primary")
                reject_button = gr.Button("✋ Reject", variant="stop")
        decision = gr.Markdown()

        summary = gr.Markdown()
        with gr.Tabs():
            with gr.Tab("Report"):
                report = gr.Markdown()
            with gr.Tab("Evidence"):
                evidence = gr.Dataframe(headers=views.EVIDENCE_HEADERS, value=[], interactive=False, wrap=True,
                                        max_height=500, column_widths=["7%", "9%", "28%", "6%", "11%", "39%"])
            with gr.Tab("Postmortem"):
                postmortem = gr.Markdown()
            with gr.Tab("Audit log"):
                audit_file = gr.Markdown()
                audit = gr.Dataframe(headers=views.AUDIT_HEADERS, value=[], interactive=False, wrap=True,
                                     max_height=500)
            with gr.Tab("Evaluation"):
                reload_eval = gr.Button("Reload", size="sm")
                eval_md = gr.Markdown(views.eval_summary())

        timer = gr.Timer(POLL_S, active=False)
        results = [summary, report, evidence, postmortem, audit, audit_file]

        # What tick() and snapshot() update, in order
        live = [message, progress, timeline, approval, approval_card, approver, *results, run_button, timer]

        incident.change(c.select_incident, incident, [alert_box, card])
        run_button.click(c.run, alert_box, [card, message, decision, progress, timeline, approval, *results,
                                            run_button, timer], concurrency_limit=1)
        timer.tick(c.tick, None, live, show_progress="hidden")
        approve_button.click(c.approve, [approver, comment], [decision, approval])
        reject_button.click(c.reject, [approver, comment], [decision, approval])
        refresh.click(c.status, None, status)
        reload_eval.click(c.eval_results, None, eval_md)
        app.load(c.status, None, status)
        app.load(c.snapshot, None, live)
    return app
