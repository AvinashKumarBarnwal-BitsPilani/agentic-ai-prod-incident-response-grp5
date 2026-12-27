"""What the DB Specialist Agent actually does: investigate a service's database. Owner: M3.

Plain Python over data/db (no A2A code), so it can be tested on its own. Rule-based on
purpose: deterministic, fast and explainable. It looks at the latest snapshot in the
requested window, the way a DBA would, and checks in this order:

    1. lock contention          one session blocks 5+ others
    2. connection pool exhausted pool full and many sessions "idle in transaction"
    3. missing index            a query became 10x slower and its plan is a full table SCAN
    4. none                     nothing of the above

EXPLAIN QUERY PLAN runs on a real in-memory SQLite database built from the service's schema.sql.
"""
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from statistics import median

from contracts.a2a import DBFindings, DBInvestigationRequest, SuspectQuery
from contracts.schemas import Citation
from incident_agent.mcp_servers import telemetry_store

DB_DIR = Path(os.getenv("DB_DATA_DIR", telemetry_store.ROOT / "data" / "db"))
MIN_BLOCKED = 5           # sessions waiting on one blocker
IDLE_TX_SHARE = 0.3       # share of the pool idle in transaction
SLOWDOWN = 10             # times slower than before the window
SLOW_MS = 500             # and at least this slow


def parse(ts: str) -> datetime:
    return telemetry_store.parse_time(ts, "time")


def folder(service: str) -> Path:
    """data/db uses the same INC-XX folders as data/telemetry."""
    path = DB_DIR / telemetry_store.folder_for(service).name      # ValueError for an unknown service
    if not path.is_dir():
        raise ValueError(f"No database data for {service}")
    return path


@lru_cache
def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def query_plan(service: str, sql: str) -> str:
    db = sqlite3.connect(":memory:")
    try:
        db.executescript((folder(service) / "schema.sql").read_text(encoding="utf-8"))
        steps = db.execute(f"EXPLAIN QUERY PLAN {sql}", [None] * sql.count("?")).fetchall()
    finally:
        db.close()
    return "; ".join(step[-1] for step in steps) or "SQLite reports no plan steps"


def _quote(text: str) -> str:
    return text if len(text) <= 300 else text[:297] + "..."


def investigate_locally(request: DBInvestigationRequest, task_id: str = "local") -> DBFindings:
    service = request.service
    path = folder(service)
    start, end = parse(request.start), parse(request.end)
    if start > end:
        raise ValueError("start must not be after end")

    pool = [p for p in _rows(path / "pool.jsonl") if start <= parse(p["ts"]) <= end]
    if not pool:
        raise ValueError(f"No database snapshots for {service} between {request.start} and {request.end}")
    latest = pool[-1]["ts"]
    sessions = [s for s in _rows(path / "sessions.jsonl") if s["ts"] == latest]
    stats = _rows(path / "query_stats.jsonl")
    now_stats = {r["query_id"]: r for r in stats if r["ts"] == latest}
    source = lambda n: f"db_specialist:{service}:task-{task_id}#finding-{n}"   # noqa: E731

    def result(finding_type, summary, queries, details, recommendation, confidence):
        evidence = [Citation(source_id=source(n), quote=_quote(text))
                    for n, text in enumerate([summary, *details], 1)]
        return DBFindings(incident_id=request.incident_id, service=service, finding_type=finding_type,
                          summary=summary, suspected_queries=queries, evidence=evidence,
                          recommendation=recommendation, confidence=confidence)

    # 1. lock contention
    waiting: dict[int, list[dict]] = {}
    for s in sessions:
        if s["blocked_by"]:
            waiting.setdefault(s["blocked_by"], []).append(s)
    if waiting:
        blocker_id, waiters = max(waiting.items(), key=lambda kv: len(kv[1]))
        blocker = next((s for s in sessions if s["session_id"] == blocker_id), None)
        if blocker and len(waiters) >= MIN_BLOCKED:
            running = parse(latest) - parse(blocker["query_start"])
            minutes = int(running.total_seconds() // 60)
            summary = (f"Session {blocker_id} has been running one long-running query since "
                       f"{blocker['query_start']} ({minutes} min) and holds locks. "
                       f"{len(waiters)} sessions are waiting for it.")
            waited = waiters[0]["query"]
            return result(
                "lock_contention", summary,
                [SuspectQuery(query_id=f"session-{blocker_id}", sql=blocker["query"],
                              avg_ms=running.total_seconds() * 1000, calls=1,
                              plan_summary=query_plan(service, blocker["query"]))],
                [f"Blocking statement (session {blocker_id}): {blocker['query']}",
                 f"Waiting sessions run: {waited} (wait_event Lock)"],
                f"Terminate session {blocker_id} and set a statement timeout for batch queries.",
                0.91)

    # 2. connection pool exhausted
    snapshot = pool[-1]
    idle_tx = [s for s in sessions if s["state"] == "idle in transaction"]
    if snapshot["in_use"] >= snapshot["max_connections"] and \
            len(idle_tx) >= IDLE_TX_SHARE * snapshot["max_connections"]:
        held = max({s["query"] for s in idle_tx}, key=lambda q: sum(s["query"] == q for s in idle_tx))
        held_stats = next((r for r in now_stats.values() if r["query"] == held), None)
        slowest = max((r["mean_ms"] for r in now_stats.values()), default=0)
        summary = (f"All {snapshot['max_connections']} connections in the pool are in use. "
                   f"{len(idle_tx)} of them are idle in transaction, and {snapshot['waiting_requests']} "
                   f"requests are waiting for a connection. The queries themselves are fast "
                   f"(slowest mean {slowest:.0f} ms).")
        queries = [SuspectQuery(query_id=held_stats["query_id"] if held_stats else "unknown", sql=held,
                                avg_ms=held_stats["mean_ms"] if held_stats else 0,
                                calls=held_stats["calls"] if held_stats else 0,
                                plan_summary=query_plan(service, held))]
        return result(
            "connection_pool_exhausted", summary, queries,
            [f"Pool at {latest}: in_use {snapshot['in_use']}/{snapshot['max_connections']}, "
             f"idle_in_transaction {snapshot['idle_in_transaction']}, waiting {snapshot['waiting_requests']}",
             f"Idle-in-transaction sessions last ran: {held}"],
            "Close the connections that are idle in transaction and raise the pool size; set an "
            "idle-in-transaction timeout so leaked transactions are closed automatically.",
            0.9)

    # 3. missing index: a query that became much slower, with a full table scan
    before: dict[str, list[float]] = {}
    for r in stats:
        if parse(r["ts"]) < start:
            before.setdefault(r["query_id"], []).append(r["mean_ms"])
    slow = []
    for query_id, r in now_stats.items():
        baseline = median(before.get(query_id, [r["mean_ms"]]))
        if r["mean_ms"] >= SLOW_MS and r["mean_ms"] >= SLOWDOWN * baseline:
            slow.append((r["mean_ms"] / baseline, baseline, r))
    if slow:
        ratio, baseline, r = max(slow, key=lambda item: item[0])
        plan = query_plan(service, r["query"])
        scan = re.search(r"\bSCAN (\w+)$", plan) or re.search(r"\bSCAN (\w+)(?!.*USING)", plan)
        if scan:
            table = scan.group(1)
            column = re.search(r"WHERE\s+(\w+)\s*=", r["query"], re.IGNORECASE)
            column = column.group(1) if column else "the filtered column"
            since = [r2 for r2 in stats if r2["query_id"] == r["query_id"] and r2["mean_ms"] >= SLOW_MS]
            began = since[0]["ts"] if since else latest
            dropped = [c for c in _rows(path / "schema_changes.jsonl")
                       if parse(c["ts"]) <= parse(began) + timedelta(minutes=5)
                       and any(s.upper().startswith("DROP INDEX") for s in c["statements"])]
            summary = (f"{r['query']} got {ratio:.0f}x slower ({baseline:.0f} ms -> {r['mean_ms']:.0f} ms, "
                       f"{r['calls']} calls per 5 min). It now does a full table scan of {table}: "
                       f"there is no index on {table}({column}).")
            details = [f"Query plan: {plan}"]
            if dropped:
                change = dropped[-1]
                drops = "; ".join(s for s in change["statements"] if s.upper().startswith("DROP INDEX"))
                summary += f" Migration {change['migration']} at {change['ts']} ran {drops}."
                details.append(f"Migration {change['migration']} at {change['ts']}: {'; '.join(change['statements'])}")
            return result(
                "missing_index", summary,
                [SuspectQuery(query_id=r["query_id"], sql=r["query"], avg_ms=r["mean_ms"], calls=r["calls"],
                              plan_summary=f"{plan} (no index)")],
                details,
                f"Recreate the index on {table}({column}) (CREATE INDEX CONCURRENTLY), then check the "
                f"query plan. Rolling back the code does not restore a dropped index.",
                0.93)

    # 4. nothing found
    slowest = max(now_stats.values(), key=lambda r: r["mean_ms"], default=None)
    detail = (f"Slowest query at {latest}: {slowest['query']} (mean {slowest['mean_ms']:.0f} ms)"
              if slowest else "No query statistics in the window.")
    return result("none", "No slow queries, lock waits or connection-pool problems found between "
                          f"{request.start} and {request.end}.",
                  [], [detail, f"Pool at {latest}: in_use {snapshot['in_use']}/{snapshot['max_connections']}"],
                  "", 0.85)
