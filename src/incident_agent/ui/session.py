"""Runs one incident in a background thread and lets the browser answer the approval. Owner: M3.

run_incident() calls an approver function and waits for its answer when the graph pauses at
human_approval. RunSession gives it an approver that parks the request until answer() is called,
so the UI can show the request and send back the decision. All approval rules stay in the
workflow: this module only carries the request and the answer.

Progress comes from the run's audit log (<AUDIT_DIR>/<run_id>.jsonl), read as it grows.
No Gradio import here, so this can be tested without a browser.
"""
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_APPROVAL_TIMEOUT_S = 600

# run_incident(alert, auto_approve_as, approver) -> final state
Runner = Callable[[dict, str | None, Callable[[dict], dict]], dict]


@dataclass
class Update:
    """What changed since the last poll()."""
    entries: list[dict] = field(default_factory=list)   # new audit entries, oldest first
    pending: dict | None = None                          # approval request waiting for an answer
    done: bool = False
    state: dict | None = None                            # final state once done, if the run succeeded
    error: str | None = None                             # "ExceptionType: message" if the run failed


def _default_runner(alert: dict, auto_approve_as: str | None, approver: Callable[[dict], dict]) -> dict:
    from incident_agent.workflow import run_incident    # heavy import: only when a real run starts
    return run_incident(alert, auto_approve_as, approver)


def _default_audit_dir() -> Path:
    from incident_agent.config import settings
    return Path(settings.audit_dir)


class RunSession:
    """One incident run at a time. Thread-safe: the worker thread and the UI share it."""

    def __init__(self, runner: Runner | None = None, audit_dir: Path | str | None = None,
                 approval_timeout_s: float = DEFAULT_APPROVAL_TIMEOUT_S):
        self._runner = runner or _default_runner
        self._audit_dir = Path(audit_dir) if audit_dir else _default_audit_dir()
        self._timeout = approval_timeout_s
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._reset()

    def _reset(self) -> None:
        self._incident_id: str | None = None
        self._existing: set[str] = set()
        self._audit_file: Path | None = None
        self._offset = 0
        self._pending: dict | None = None
        self._answer: dict | None = None
        self._answered = threading.Event()
        self._done = threading.Event()
        self._state: dict | None = None
        self._error: str | None = None

    # ---------------------------------------------------------------- control

    @property
    def audit_dir(self) -> Path:
        return self._audit_dir

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, alert: dict) -> None:
        if self.running:
            raise RuntimeError("A run is already in progress")
        with self._lock:
            self._reset()
            self._incident_id = str(alert.get("incident_id", "unknown"))
            self._existing = self._audit_files()
        self._thread = threading.Thread(target=self._work, args=(alert,), name="incident-run", daemon=True)
        self._thread.start()

    def answer(self, approved: bool, approved_by: str | None, comment: str | None = None) -> bool:
        """Send the decision for the waiting request. False if nothing is waiting (or it was answered)."""
        with self._lock:
            if self._pending is None or self._answered.is_set():
                return False
            self._answer = {"approved": bool(approved), "approved_by": (approved_by or "").strip() or None,
                            "comment": (comment or "").strip() or None}
            self._answered.set()
            return True

    def wait(self, timeout: float | None = None) -> bool:
        """Block until the run ends. True if it ended."""
        return self._done.wait(timeout)

    # ---------------------------------------------------------------- reading

    def poll(self) -> Update:
        done = self._done.is_set()          # check first: once done, every audit line is already on disk
        entries = self._read_new_entries()
        with self._lock:
            return Update(entries=entries, pending=None if done else self._pending, done=done,
                          state=self._state, error=self._error)

    # ---------------------------------------------------------------- worker side

    def _work(self, alert: dict) -> None:
        try:
            state = self._runner(alert, None, self._approve)
            with self._lock:
                self._state = state
                if state and state.get("run_id"):        # exact file, also for runs that stop early
                    self._audit_file = self._audit_dir / f"{state['run_id']}.jsonl"
        except Exception as error:                        # shown in the UI instead of killing the thread
            with self._lock:
                self._error = f"{type(error).__name__}: {error}"
        finally:
            with self._lock:
                self._pending = None
            self._done.set()

    def _approve(self, request: dict) -> dict:
        """Called by run_incident on the worker thread. Waits for answer() or the timeout."""
        with self._lock:
            self._pending, self._answer = request, None
            self._answered.clear()
        self._answered.wait(self._timeout)
        with self._lock:
            self._pending = None
            if self._answer is not None:                 # also a click that landed as the timeout expired
                return self._answer
            self._answered.set()                         # a late click is now ignored
            return {"approved": False, "approved_by": None,
                    "comment": f"No answer within {self._timeout:g} seconds"}

    # ---------------------------------------------------------------- audit log

    def _audit_files(self) -> set[str]:
        return {p.name for p in self._audit_dir.glob("*.jsonl")} if self._audit_dir.is_dir() else set()

    def _find_audit_file(self) -> Path | None:
        """The new audit file whose first entry belongs to this incident."""
        for path in sorted(self._audit_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime):
            if path.name in self._existing:
                continue
            try:
                with open(path, encoding="utf-8") as file:
                    first = json.loads(file.readline() or "{}")
            except (OSError, json.JSONDecodeError):
                continue                                  # not written completely yet
            if first.get("incident_id") == self._incident_id:
                return path
        return None

    def _read_new_entries(self) -> list[dict]:
        with self._lock:
            if self._incident_id is None:
                return []
            if self._audit_file is None and self._audit_dir.is_dir():
                self._audit_file = self._find_audit_file()
            path, offset = self._audit_file, self._offset
        if path is None or not path.is_file():
            return []
        with open(path, "rb") as file:
            file.seek(offset)
            data = file.read()
        complete = data[:data.rfind(b"\n") + 1]           # leave a half-written last line for next time
        entries = []
        for line in complete.decode("utf-8", errors="replace").splitlines():
            if line.strip():
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    entries.append({"event": "unreadable", "reason": line[:200]})
        with self._lock:
            self._offset = offset + len(complete)
        return entries


def drain(session: RunSession, interval_s: float = 0.05, timeout_s: float = 30) -> Update:
    """Poll until something is pending or the run is done. Collects entries on the way (tests, scripts)."""
    collected, deadline = [], time.monotonic() + timeout_s
    while True:
        update = session.poll()
        collected += update.entries
        if update.pending or update.done or time.monotonic() > deadline:
            update.entries = collected
            return update
        time.sleep(interval_s)
