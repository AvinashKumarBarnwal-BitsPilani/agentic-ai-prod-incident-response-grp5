"""Checks the seeded database telemetry in data/db (input of the A2A DB specialist). Owner: M3."""
import csv
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "data" / "db"
IDS = [f"INC-{n:02d}" for n in range(1, 11)]
DB_INCIDENTS = {"INC-02", "INC-05", "INC-09"}
FILES = {"schema.sql", "schema_changes.jsonl", "query_stats.jsonl", "sessions.jsonl", "pool.jsonl"}


def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def rows(incident_id: str, name: str) -> list[dict]:
    text = (DB / incident_id / name).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def fired(incident_id: str) -> datetime:
    alert = json.loads((ROOT / "data" / "incidents" / incident_id / "alert.json").read_text(encoding="utf-8"))
    return parse(alert["fired_at"])


def at(items: list[dict], moment: datetime) -> list[dict]:
    return [r for r in items if parse(r["ts"]) == moment]


def plan(incident_id: str, sql: str) -> str:
    """EXPLAIN QUERY PLAN on an in-memory copy of the service's schema."""
    db = sqlite3.connect(":memory:")
    db.executescript((DB / incident_id / "schema.sql").read_text(encoding="utf-8"))
    steps = db.execute(f"EXPLAIN QUERY PLAN {sql}", [None] * sql.count("?")).fetchall()
    return " | ".join(step[-1] for step in steps)


def last_snapshot(incident_id: str) -> datetime:
    """The last 5-minute snapshot at or before the alert."""
    moment = fired(incident_id)
    return moment.replace(minute=moment.minute - moment.minute % 5, second=0)


@pytest.mark.parametrize("incident_id", IDS)
def test_files_and_schema(incident_id):
    assert {p.name for p in (DB / incident_id).iterdir()} == FILES
    for query in {r["query"] for r in rows(incident_id, "query_stats.jsonl")}:
        plan(incident_id, query)          # every query is valid against the schema (raises if not)
    window = [parse(r["ts"]) for r in rows(incident_id, "pool.jsonl")]
    assert window[0] <= fired(incident_id) - timedelta(hours=1) and window[-1] >= fired(incident_id)


@pytest.mark.parametrize("incident_id", IDS)
def test_pool_matches_telemetry(incident_id):
    with open(ROOT / "data" / "telemetry" / incident_id / "metrics.csv", encoding="utf-8") as f:
        metric = {row["ts"]: int(float(row["db_conn_in_use"])) for row in csv.DictReader(f)}
    for snapshot in rows(incident_id, "pool.jsonl"):
        assert snapshot["in_use"] == metric[snapshot["ts"]] <= snapshot["max_connections"]


def test_inc02_missing_index():
    when = fired("INC-02")
    stats = [r for r in rows("INC-02", "query_stats.jsonl") if r["query_id"] == "q-17"]
    before = [r["mean_ms"] for r in stats if parse(r["ts"]) < parse("2026-12-30T02:40:00Z")]
    after = [r["mean_ms"] for r in stats if parse("2026-12-30T02:45:00Z") <= parse(r["ts"]) <= when]
    assert max(before) < 50 and min(after) > 3000
    assert "SCAN transactions" in plan("INC-02", stats[0]["query"])          # full table scan, no index
    change = rows("INC-02", "schema_changes.jsonl")[-1]
    assert change["migration"] == "0051_payment_history"
    assert "DROP INDEX idx_transactions_customer" in change["statements"]


def test_inc05_connection_pool_exhausted():
    snapshot = at(rows("INC-05", "pool.jsonl"), last_snapshot("INC-05"))[0]
    assert snapshot["in_use"] == snapshot["max_connections"] and snapshot["waiting_requests"] > 0
    idle_tx = [s for s in at(rows("INC-05", "sessions.jsonl"), last_snapshot("INC-05"))
               if s["state"] == "idle in transaction"]
    assert len(idle_tx) == snapshot["idle_in_transaction"] == 72
    update = next(r for r in rows("INC-05", "query_stats.jsonl") if r["query_id"] == "q-31")
    assert update["mean_ms"] < 50                                             # the queries themselves are fast
    assert "PRIMARY KEY" in plan("INC-05", update["query"])


def test_inc09_lock_contention():
    now = at(rows("INC-09", "sessions.jsonl"), last_snapshot("INC-09"))
    blocker = next(s for s in now if s["session_id"] == 4417)
    assert blocker["query"].startswith("INSERT INTO report_archive SELECT") and blocker["query_start"] == "2026-12-30T07:00:00Z"
    waiting = [s for s in now if s["blocked_by"] == 4417]
    assert len(waiting) >= 30 and {s["wait_event"] for s in waiting} == {"Lock"}


@pytest.mark.parametrize("incident_id", IDS)
def test_healthy_unless_it_is_a_database_incident(incident_id):
    """In the hour before the alert, only INC-02/05/09 show a database problem."""
    end = fired(incident_id)
    start = end - timedelta(hours=1)
    recent = lambda name: [r for r in rows(incident_id, name) if start <= parse(r["ts"]) <= end]  # noqa: E731
    slow = [r for r in recent("query_stats.jsonl") if r["mean_ms"] > 1000]
    blocked = [s for s in recent("sessions.jsonl") if s["blocked_by"] or s["state"] == "idle in transaction"]
    full = [p for p in recent("pool.jsonl") if p["in_use"] >= p["max_connections"]]
    assert bool(slow or blocked or full) == (incident_id in DB_INCIDENTS)


@pytest.mark.parametrize("incident_id", sorted(DB_INCIDENTS))
def test_database_incidents_were_healthy_two_hours_earlier(incident_id):
    earlier = fired(incident_id) - timedelta(hours=2)
    assert all(r["mean_ms"] < 1000 for r in at(rows(incident_id, "query_stats.jsonl"), earlier))
    assert not [s for s in at(rows(incident_id, "sessions.jsonl"), earlier) if s["blocked_by"]]


def test_generator_is_deterministic():
    before = {p: p.read_bytes() for p in DB.rglob("*") if p.is_file()}
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_db.py")], check=True, capture_output=True)
    assert before == {p: p.read_bytes() for p in DB.rglob("*") if p.is_file()}
