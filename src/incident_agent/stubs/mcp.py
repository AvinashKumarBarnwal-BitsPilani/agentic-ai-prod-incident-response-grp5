"""Stand-in for M3's MCP client. Rollback only returns a result; it changes nothing."""
from datetime import timedelta

from incident_agent import components
from incident_agent.stubs.data import fixtures, parse

UNITS = {"latency_p99_ms": "ms", "error_rate": "percent", "req_per_sec": "req/s", "cpu_pct": "percent",
         "mem_pct": "percent", "disk_pct": "percent", "db_conn_in_use": "connections", "restarts": "count"}
NORMAL = {"latency_p99_ms": 200, "error_rate": 0.5, "req_per_sec": 300, "cpu_pct": 35,
          "mem_pct": 45, "disk_pct": 50, "db_conn_in_use": 20, "restarts": 0}


# Made-up logs that match the filters
def _logs(service, start, end, level=None, query=None, limit=200):
    lines = [{"ts": ts, "service": service, "level": lvl, "message": msg, "line_no": n}
             for n, (ts, lvl, msg) in enumerate(fixtures().get(service, {}).get("logs", []), 1)
             if parse(start) <= parse(ts) <= parse(end)
             and level in (None, lvl) and (query or "").lower() in msg.lower()][:limit]
    return {"service": service, "count": len(lines), "lines": lines}


# Made-up metric values, normal before the incident and changed after it
def _metrics(service, metric, start, end, step_s=60):
    spec = fixtures().get(service, {}).get("metrics", {}).get(metric)
    points, ts = [], parse(start)
    while ts <= parse(end):
        value = NORMAL[metric]
        if spec:
            begin = parse(spec["from"])
            value = spec["after"] if ts >= begin else spec["before"]
            if spec.get("ramp") and begin <= ts < parse(spec["to"]):
                done = (ts - begin) / (parse(spec["to"]) - begin)
                value = round(spec["before"] + done * (spec["after"] - spec["before"]), 1)
        points.append({"ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "value": value})
        ts += timedelta(seconds=step_s)
    return {"service": service, "metric": metric, "unit": UNITS[metric], "points": points}


# Made-up deploys, newest first
def _deploys(service, since):
    found = [{"service": service, "deployed_by": "ci-bot", **d}
             for d in fixtures().get(service, {}).get("deploys", [])
             if parse(d["deployed_at"]) >= parse(since)]
    return {"deploys": sorted(found, key=lambda d: d["deployed_at"], reverse=True)}


READ = {"search_logs": _logs, "get_metrics": _metrics, "list_deploys": _deploys}


# Call one of the three read tools
def call_read_tool(name: str, args: dict) -> dict:
    if name not in READ:
        raise PermissionError(f"{name} is not a read tool")
    return READ[name](**args)


# Pretend to roll back, if the guardrail allows it
def call_write_tool(name: str, args: dict, state) -> dict:
    decision = components.check_tool_call(name, args, state)
    if name != "rollback" or decision.verdict != "allow":
        raise PermissionError(decision.reason)
    return {"status": "rolled_back", "from_version": state.get("version"),
            "to_version": args["to_version"], "rollback_id": "rb-stub-1", "message": "simulated"}
