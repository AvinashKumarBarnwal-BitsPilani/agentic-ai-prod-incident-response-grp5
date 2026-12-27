"""Generates the seeded database telemetry used by the A2A DB Specialist Agent. Owner: M3.

    python scripts/generate_db.py      # run after scripts/generate_telemetry.py

Writes, for every incident INC-01..INC-10, data/db/INC-XX/:
    schema.sql            current schema of the service's database (tables + indexes)
    schema_changes.jsonl  migration history                        (like a migrations table)
    query_stats.jsonl     per-query stats every 5 minutes           (like pg_stat_statements)
    sessions.jsonl        non-idle sessions every 5 minutes         (like pg_stat_activity + locks)
    pool.jsonl            connection pool every 5 minutes           (in_use = telemetry db_conn_in_use)

Deterministic (fixed seed per incident). Only INC-02, INC-05 and INC-09 have a database problem;
the other services get healthy data, so the specialist can answer "nothing found".
"""
import csv
import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "db"
TELEMETRY = ROOT / "data" / "telemetry"
INCIDENTS = ROOT / "data" / "incidents"

WINDOW_BEFORE = timedelta(hours=6)    # the specialist looks 1 h back
WINDOW_AFTER = timedelta(minutes=15)
SNAPSHOT = timedelta(minutes=5)
POOL_MAX = 100


def ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Query:
    query_id: str
    sql: str
    mean_ms: float            # normal mean latency
    calls: int                # normal calls per 5 minutes
    rows: int = 1             # rows per call
    slow_from: str | None = None   # from this time on the query is slow ...
    slow_ms: float = 0             # ... with this mean latency


@dataclass
class Database:
    incident_id: str
    service: str
    schema: str
    queries: list[Query]
    changes: list[tuple] = field(default_factory=list)     # (ts, migration, [statements])


DATABASES = [
    Database("INC-01", "checkout-service", """
CREATE TABLE carts (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, updated_at TEXT);
CREATE TABLE checkout_orders (id INTEGER PRIMARY KEY, cart_id INTEGER NOT NULL, status TEXT, created_at TEXT);
CREATE INDEX idx_carts_customer ON carts(customer_id);
CREATE INDEX idx_checkout_orders_cart ON checkout_orders(cart_id);""",
             [Query("q-03", "SELECT * FROM carts WHERE customer_id = ?", 3, 2600),
              Query("q-05", "INSERT INTO checkout_orders (cart_id, status, created_at) VALUES (?, ?, ?)", 4, 900),
              Query("q-08", "SELECT * FROM checkout_orders WHERE cart_id = ?", 2, 1500)],
             [("2026-12-22T09:55:00Z", "0039_gift_cards", ["ALTER TABLE carts ADD COLUMN gift_card TEXT"])]),
    Database("INC-02", "payments-service", """
CREATE TABLE transactions (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, amount_cents INTEGER,
                           status TEXT, created_at TEXT);
CREATE TABLE payment_history (id INTEGER PRIMARY KEY, transaction_id INTEGER NOT NULL, event TEXT, at TEXT);
CREATE INDEX idx_transactions_created ON transactions(created_at);
CREATE INDEX idx_payment_history_tx ON payment_history(transaction_id);""",
             [Query("q-17", "SELECT * FROM transactions WHERE customer_id = ?", 12, 1840, 8,
                    slow_from="2026-12-30T02:42:00Z", slow_ms=3950),
              Query("q-12", "INSERT INTO transactions (customer_id, amount_cents, status, created_at) "
                            "VALUES (?, ?, ?, ?)", 5, 1200),
              Query("q-21", "SELECT * FROM transactions WHERE id = ?", 1, 2100)],
             [("2026-12-14T09:25:00Z", "0047_currency_column", ["ALTER TABLE transactions ADD COLUMN currency TEXT"]),
              ("2026-12-30T02:40:30Z", "0051_payment_history",
               ["CREATE TABLE payment_history (...)", "CREATE INDEX idx_payment_history_tx ON payment_history(transaction_id)",
                "DROP INDEX idx_transactions_customer"])]),
    Database("INC-03", "auth-service", """
CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT);
CREATE TABLE sessions (id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at TEXT);
CREATE INDEX idx_sessions_user ON sessions(user_id);""",
             [Query("q-01", "SELECT * FROM users WHERE email = ?", 2, 3400),
              Query("q-02", "INSERT INTO sessions (id, user_id, expires_at) VALUES (?, ?, ?)", 3, 3100)]),
    Database("INC-04", "inventory-service", """
CREATE TABLE stock (sku TEXT PRIMARY KEY, warehouse_id INTEGER, quantity INTEGER);
CREATE TABLE reservations (id INTEGER PRIMARY KEY, sku TEXT NOT NULL, quantity INTEGER, created_at TEXT);
CREATE INDEX idx_reservations_sku ON reservations(sku);""",
             [Query("q-07", "SELECT * FROM stock WHERE sku = ?", 1, 4200),
              Query("q-09", "INSERT INTO reservations (sku, quantity, created_at) VALUES (?, ?, ?)", 3, 700)]),
    Database("INC-05", "orders-service", """
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, status TEXT, total_cents INTEGER,
                     updated_at TEXT);
CREATE TABLE invoices (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, sent_at TEXT);
CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_invoices_order ON invoices(order_id);""",
             [Query("q-31", "UPDATE orders SET status = ? WHERE id = ?", 12, 930),
              Query("q-33", "SELECT * FROM orders WHERE customer_id = ?", 4, 1600, 6),
              Query("q-36", "INSERT INTO invoices (order_id, sent_at) VALUES (?, ?)", 3, 400)],
             [("2026-12-09T09:55:00Z", "0024_split_invoices", ["CREATE TABLE invoices (...)"])]),
    Database("INC-06", "search-service", """
CREATE TABLE saved_searches (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, query TEXT);
CREATE INDEX idx_saved_searches_user ON saved_searches(user_id);""",
             [Query("q-51", "SELECT * FROM saved_searches WHERE user_id = ?", 2, 800, 4)]),
    Database("INC-07", "notification-service", """
CREATE TABLE outbox (id INTEGER PRIMARY KEY, channel TEXT, recipient TEXT, status TEXT, created_at TEXT);
CREATE INDEX idx_outbox_status ON outbox(status);""",
             [Query("q-61", "SELECT * FROM outbox WHERE status = ? LIMIT 100", 6, 600, 100),
              Query("q-62", "UPDATE outbox SET status = ? WHERE id = ?", 2, 1500)]),
    Database("INC-08", "api-gateway", """
CREATE TABLE api_clients (id TEXT PRIMARY KEY, name TEXT, rate_limit_per_min INTEGER);""",
             [Query("q-71", "SELECT * FROM api_clients WHERE id = ?", 1, 300)]),
    Database("INC-09", "reporting-service", """
CREATE TABLE report_runs (id INTEGER PRIMARY KEY, report_id INTEGER NOT NULL, status TEXT, finished_at TEXT);
CREATE TABLE report_archive (id INTEGER PRIMARY KEY, report_id INTEGER, status TEXT, finished_at TEXT);
CREATE INDEX idx_report_runs_report ON report_runs(report_id);""",
             [Query("q-41", "UPDATE report_runs SET status = ? WHERE id = ?", 6, 300,
                    slow_from="2026-12-30T07:01:00Z", slow_ms=48000),
              Query("q-42", "SELECT * FROM report_runs WHERE report_id = ?", 15, 500, 40)],
             [("2026-12-22T13:55:00Z", "0040_report_archive", ["CREATE TABLE report_archive (...)"])]),
    Database("INC-10", "user-profile-service", """
CREATE TABLE profiles (id INTEGER PRIMARY KEY, email TEXT UNIQUE, display_name TEXT, updated_at TEXT);""",
             [Query("q-81", "SELECT * FROM profiles WHERE id = ?", 1, 2500),
              Query("q-82", "UPDATE profiles SET display_name = ?, updated_at = ? WHERE id = ?", 3, 300)]),
]

# INC-09: the archive job that holds the locks, and INC-05: the leaked transactions
ARCHIVE_SESSION, ARCHIVE_SQL, ARCHIVE_START = 4417, "INSERT INTO report_archive SELECT * FROM report_runs", "2026-12-30T07:00:00Z"
POOL_LEAK_FROM = "2026-12-30T12:00:00Z"


def telemetry_conn(incident_id: str) -> dict[str, int]:
    with open(TELEMETRY / incident_id / "metrics.csv", encoding="utf-8") as f:
        return {row["ts"]: int(float(row["db_conn_in_use"])) for row in csv.DictReader(f)}


def query_stats(db: Database, moment: datetime, rng: random.Random) -> list[dict]:
    rows = []
    for q in db.queries:
        slow = q.slow_from and moment >= ts(q.slow_from)
        mean = (q.slow_ms if slow else q.mean_ms) * (1 + rng.gauss(0, 0.08))
        calls = max(1, round(q.calls * (1 + rng.gauss(0, 0.06))))
        rows.append({"ts": iso(moment), "service": db.service, "query_id": q.query_id, "query": q.sql,
                     "calls": calls, "mean_ms": round(mean, 1), "max_ms": round(mean * rng.uniform(1.6, 2.6), 1),
                     "rows": calls * q.rows})
    return rows


def sessions(db: Database, moment: datetime, in_use: int, rng: random.Random) -> list[dict]:
    """Non-idle sessions at this moment. Normal: a few short active queries."""
    snapshot = []
    base = 5000 + int(moment.timestamp()) % 1000

    def add(session_id, state, sql, started, wait_event=None, blocked_by=None):
        snapshot.append({"ts": iso(moment), "service": db.service, "session_id": session_id, "state": state,
                         "query": sql, "query_start": iso(started), "wait_event": wait_event,
                         "blocked_by": blocked_by})

    leak = db.incident_id == "INC-05" and moment >= ts(POOL_LEAK_FROM)
    archive = db.incident_id == "INC-09" and moment >= ts(ARCHIVE_START)
    slow = [q for q in db.queries if q.slow_from and moment >= ts(q.slow_from)]

    if leak:                    # transactions opened and never committed: they keep their connection
        for n in range(72):
            add(6100 + n, "idle in transaction", "UPDATE orders SET status = ? WHERE id = ?",
                ts(POOL_LEAK_FROM) + timedelta(seconds=n * 4))
    if archive:                 # one long statement holding locks, everything else waits for it
        add(ARCHIVE_SESSION, "active", ARCHIVE_SQL, ts(ARCHIVE_START))
        waiting = min(38, int((moment - ts(ARCHIVE_START)).total_seconds() // 20))
        for n in range(waiting):
            add(4500 + n, "active", "UPDATE report_runs SET status = ? WHERE id = ?",
                moment - timedelta(seconds=rng.uniform(5, 600)), wait_event="Lock", blocked_by=ARCHIVE_SESSION)
    for q in slow:              # many copies of the slow query running at once
        if db.incident_id == "INC-02":
            for n in range(int(in_use * 0.7)):
                add(base + n, "active", q.sql, moment - timedelta(milliseconds=rng.uniform(200, 4400)))
    for n in range(rng.randint(2, 5)):     # normal short-lived activity
        q = rng.choice(db.queries)
        add(base + 900 + n, "active", q.sql, moment - timedelta(milliseconds=rng.uniform(1, 40)))
    return snapshot


def pool(db: Database, moment: datetime, in_use: int, sessions_now: list[dict], rng: random.Random) -> dict:
    idle_tx = sum(s["state"] == "idle in transaction" for s in sessions_now)
    full = in_use >= POOL_MAX
    return {"ts": iso(moment), "service": db.service, "max_connections": POOL_MAX, "in_use": in_use,
            "idle_in_transaction": idle_tx, "idle": max(0, POOL_MAX - in_use),
            "waiting_requests": rng.randint(20, 90) if full else 0}


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(row) + "\n" for row in rows)


def main() -> None:
    for db in DATABASES:
        alert = json.loads((INCIDENTS / db.incident_id / "alert.json").read_text(encoding="utf-8"))
        assert alert["service"] == db.service, db.incident_id
        fired = ts(alert["fired_at"])
        start, end = fired - WINDOW_BEFORE, fired + WINDOW_AFTER
        rng = random.Random(f"grp5-db-{db.incident_id}")
        conn = telemetry_conn(db.incident_id)

        stats, activity, pools, moment = [], [], [], start
        while moment <= end:
            in_use = conn[iso(moment)]
            stats += query_stats(db, moment, rng)
            now = sessions(db, moment, in_use, rng)
            activity += now
            pools.append(pool(db, moment, in_use, now, rng))
            moment += SNAPSHOT

        folder = OUT / db.incident_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "schema.sql").write_text(db.schema.strip() + "\n", encoding="utf-8", newline="\n")
        write_jsonl(folder / "schema_changes.jsonl",
                    [{"ts": when, "service": db.service, "migration": name, "statements": statements}
                     for when, name, statements in db.changes])
        write_jsonl(folder / "query_stats.jsonl", stats)
        write_jsonl(folder / "sessions.jsonl", activity)
        write_jsonl(folder / "pool.jsonl", pools)
        print(f"{db.incident_id} {db.service:22} {len(stats):4} query stats, "
              f"{len(activity):5} session rows, {len(pools)} pool snapshots")


if __name__ == "__main__":
    main()
