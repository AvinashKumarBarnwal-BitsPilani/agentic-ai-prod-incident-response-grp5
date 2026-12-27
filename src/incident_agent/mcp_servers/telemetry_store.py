"""Reads the seeded telemetry in data/telemetry for the MCP servers. Owner: M3.

Plain Python with no MCP code, so it can be tested on its own. The servers turn the
ValueErrors raised here into MCP tool errors.
"""
import csv
import json
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[3]
TELEMETRY_DIR = Path(os.getenv("TELEMETRY_DIR", ROOT / "data" / "telemetry"))

LogLevel = Literal["DEBUG", "INFO", "WARN", "ERROR"]
MetricName = Literal["latency_p99_ms", "error_rate", "req_per_sec", "cpu_pct",
                     "mem_pct", "disk_pct", "db_conn_in_use", "restarts"]
UNITS = {"latency_p99_ms": "ms", "error_rate": "percent", "req_per_sec": "req/s", "cpu_pct": "percent",
         "mem_pct": "percent", "disk_pct": "percent", "db_conn_in_use": "connections", "restarts": "count"}
MAX_LOG_LINES = 1000
MAX_POINTS = 1000


def parse_time(value: str, name: str) -> datetime:
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValueError(f"{name} must be an ISO-8601 time such as 2026-12-30T02:15:00Z") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def window(start: str, end: str) -> tuple[datetime, datetime]:
    begin, finish = parse_time(start, "start"), parse_time(end, "end")
    if begin > finish:
        raise ValueError("start must not be after end")
    return begin, finish


@lru_cache
def folders() -> dict[str, Path]:
    """service -> incident folder. Every seeded incident has its own service."""
    found = {}
    for folder in sorted(TELEMETRY_DIR.glob("INC-*")):
        with open(folder / "deploys.json", encoding="utf-8") as f:
            found[json.load(f)[0]["service"]] = folder
    return found


def folder_for(service: str) -> Path:
    try:
        return folders()[service]
    except KeyError:
        raise ValueError(f"Unknown service: {service}") from None


@lru_cache
def _logs(service: str) -> list[dict]:
    lines = (folder_for(service) / "logs.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


@lru_cache
def _metrics(service: str) -> list[dict]:
    with open(folder_for(service) / "metrics.csv", encoding="utf-8") as f:
        return [{"ts": parse_time(row.pop("ts"), "ts"), **{k: float(v) for k, v in row.items()}}
                for row in csv.DictReader(f)]


def search_logs(service: str, start: str, end: str, level: LogLevel | None = None,
                query: str | None = None, limit: int = 200) -> dict:
    """Log lines in [start, end], optionally filtered by level and a case-insensitive text match.

    If more lines match than `limit`, the newest ones are returned (like `tail`), in time order.
    """
    if not 1 <= limit <= MAX_LOG_LINES:
        raise ValueError(f"limit must be between 1 and {MAX_LOG_LINES}")
    begin, finish = window(start, end)
    needle = (query or "").lower()
    matches = [line for line in _logs(service)
               if begin <= parse_time(line["ts"], "ts") <= finish
               and (level is None or line["level"] == level)
               and needle in line["message"].lower()]
    lines = matches[-limit:]
    return {"service": service, "count": len(lines), "total_matches": len(matches),
            "truncated": len(matches) > len(lines), "lines": lines}


def get_metrics(service: str, metric: MetricName, start: str, end: str, step_s: int = 60) -> dict:
    """One point every `step_s` seconds from start to end: the latest 1-minute sample at that time."""
    if metric not in UNITS:
        raise ValueError(f"Unknown metric: {metric}. Use one of {', '.join(UNITS)}")
    if step_s < 60:
        raise ValueError("step_s must be at least 60 (samples are 1 minute apart)")
    begin, finish = window(start, end)
    if (finish - begin) / timedelta(seconds=step_s) > MAX_POINTS:
        raise ValueError(f"Too many points: use a larger step_s (at most {MAX_POINTS} points)")
    samples = _metrics(service)
    points, index, moment = [], 0, begin
    while moment <= finish:
        while index + 1 < len(samples) and samples[index + 1]["ts"] <= moment:
            index += 1
        if samples[index]["ts"] <= moment:              # no data before the first sample
            value = samples[index][metric]
            points.append({"ts": iso(moment), "value": int(value) if value.is_integer() else value})
        moment += timedelta(seconds=step_s)
    return {"service": service, "metric": metric, "unit": UNITS[metric], "points": points}


@lru_cache
def _deploys(service: str) -> list[dict]:
    with open(folder_for(service) / "deploys.json", encoding="utf-8") as f:
        return json.load(f)


def list_deploys(service: str, since: str) -> dict:
    """Deploys of the service at or after `since`, newest first."""
    after = parse_time(since, "since")
    return {"deploys": [dict(d) for d in _deploys(service) if parse_time(d["deployed_at"], "deployed_at") >= after]}


def known_versions(service: str) -> set[str]:
    """Every version the deploy history mentions, including the one before the oldest deploy."""
    history = _deploys(service)
    return {d["version"] for d in history} | {d["previous_version"] for d in history}


def current_version(service: str) -> str:
    return _deploys(service)[0]["version"]
