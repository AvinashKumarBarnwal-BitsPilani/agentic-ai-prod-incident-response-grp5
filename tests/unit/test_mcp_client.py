"""MCP client: discovery, read/write separation, guardrail on rollback, threads. Owner: M3.

These tests start the two real MCP servers as subprocesses (stdio), like the workflow does.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from contracts.guardrails import GuardDecision
from contracts.schemas import Approval
from incident_agent import components
from incident_agent.mcp_client import client

SERVICE = "checkout-service"
WINDOW = {"service": SERVICE, "start": "2026-12-30T01:15:00Z", "end": "2026-12-30T02:15:00Z"}
ROLLBACK = {"service": SERVICE, "to_version": "2.4.0", "incident_id": "INC-01", "approved_by": "Priya Sharma"}


def incident_state(approved: bool = True, approved_by: str = "Priya Sharma") -> dict:
    return {"run_id": "test", "incident_id": "INC-01", "service": SERVICE, "version": "2.4.1",
            "approval": Approval(approved=approved, approved_by=approved_by)}


@pytest.fixture(scope="module", autouse=True)
def servers(tmp_path_factory):
    """Start the servers once for this module, with rollbacks recorded in a temporary file."""
    state_file = tmp_path_factory.mktemp("deploy") / "deploy_state.json"
    old = os.environ.get("DEPLOY_STATE_FILE")
    os.environ["DEPLOY_STATE_FILE"] = str(state_file)    # inherited by the server subprocesses
    client.close()
    yield state_file
    client.close()
    if old is None:
        os.environ.pop("DEPLOY_STATE_FILE")
    else:
        os.environ["DEPLOY_STATE_FILE"] = old


def test_tools_are_discovered_and_split_into_read_and_write():
    assert {(t.name, t.server) for t in client.get_read_tools()} == {
        ("search_logs", "observability-mcp"), ("get_metrics", "observability-mcp"),
        ("list_deploys", "deploy-mcp")}
    rollback = client._hub.info("rollback")
    assert rollback.server == "deploy-mcp" and rollback.destructive and not rollback.read_only


def test_read_tools_return_the_server_data():
    logs = client.call_read_tool("search_logs", {**WINDOW, "level": "ERROR"})
    assert logs["count"] > 0 and {line["level"] for line in logs["lines"]} == {"ERROR"}
    deploys = client.call_read_tool("list_deploys", {"service": SERVICE, "since": "2026-12-29T02:15:00Z"})
    assert deploys["deploys"][0]["deploy_id"] == "dep-0042"


def test_parallel_calls_from_threads():
    """The workflow gathers evidence with a thread pool; every call must get its own answer."""
    metrics = ["error_rate", "latency_p99_ms", "req_per_sec", "cpu_pct",
               "mem_pct", "disk_pct", "db_conn_in_use", "restarts"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda m: client.call_read_tool("get_metrics", {**WINDOW, "metric": m, "step_s": 600}), metrics))
    assert [r["metric"] for r in results] == metrics
    assert results[0]["points"][-1]["value"] == 18.4


@pytest.mark.parametrize("name", ["rollback", "delete_database", "drop_table"])
def test_read_path_refuses_anything_but_read_tools(name):
    with pytest.raises(PermissionError, match="not a read tool"):
        client.call_read_tool(name, {})


def test_server_errors_become_exceptions():
    with pytest.raises(client.ToolCallError, match="Unknown service"):
        client.call_read_tool("search_logs", {**WINDOW, "service": "nope"})


def test_approved_rollback_goes_through(servers):
    reply = client.call_write_tool("rollback", ROLLBACK, incident_state())
    assert reply["status"] == "rolled_back" and reply["from_version"] == "2.4.1"
    assert json.loads(servers.read_text())["rollbacks"][-1]["incident_id"] == "INC-01"


def test_rollback_without_approval_is_blocked_before_the_server(servers):
    before = servers.read_text() if servers.exists() else ""
    with pytest.raises(PermissionError, match="guardrail"):
        client.call_write_tool("rollback", ROLLBACK, incident_state(approved=False))
    assert (servers.read_text() if servers.exists() else "") == before


def test_write_path_refuses_read_tools_and_unknown_tools():
    for name in ("search_logs", "delete_database"):
        with pytest.raises(PermissionError, match="not a write tool"):
            client.call_write_tool(name, {}, incident_state())


def test_server_still_refuses_if_the_guardrail_were_bypassed(monkeypatch):
    """Defence in depth: even with a guardrail that allows everything, deploy-mcp checks the approver."""
    monkeypatch.setattr(components, "check_tool_call",
                        lambda *_: GuardDecision(verdict="allow", reason="test: guardrail bypassed"))
    reply = client.call_write_tool("rollback", {**ROLLBACK, "approved_by": "Mallory"}, incident_state())
    assert reply["status"] == "rejected" and "not an approver" in reply["message"]


def test_close_and_restart():
    client.close()
    assert client._hub.sessions == {}
    assert client.call_read_tool("list_deploys", {"service": SERVICE, "since": "2026-12-30T00:00:00Z"})["deploys"]
