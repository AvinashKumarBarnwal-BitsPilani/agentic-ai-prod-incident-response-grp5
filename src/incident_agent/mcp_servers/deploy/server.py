"""deploy-mcp: deploy history (READ) and rollback (WRITE). Owner: M3.

    python -m incident_agent.mcp_servers.deploy.server     # MCP over stdio

Tools:
    list_deploys  readOnlyHint=True                       reads data/telemetry
    rollback      readOnlyHint=False, destructiveHint=True  simulated, see actions.py

The workflow's MCP client exposes only the read tool for evidence gathering. rollback is
reached only through call_write_tool after the tool-call guardrail (M4) allows it, and
actions.rollback checks the approval again here.
"""
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from incident_agent.mcp_servers import telemetry_store as store
from incident_agent.mcp_servers.deploy import actions

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                            idempotent_hint=True, open_world_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True,
                              idempotent_hint=False, open_world_hint=False)

server = MCPServer(
    name="deploy-mcp",
    version="1.0.0",
    instructions="Deploy history (read) and rollback (write, needs a named approver).",
    log_level="WARNING",
)


@server.tool(title="List deploys", annotations=READ_ONLY, structured_output=True)
def list_deploys(service: str, since: str) -> dict:
    """Return the service's deploys at or after `since` (ISO-8601 UTC), newest first."""
    try:
        return store.list_deploys(service, since)
    except ValueError as error:
        raise ToolError(str(error)) from None


@server.tool(title="Roll back a service", annotations=DESTRUCTIVE, structured_output=True)
def rollback(service: str, to_version: str, incident_id: str, approved_by: str) -> dict:
    """Roll a service back to an earlier version from its deploy history (simulated).

    Requires `approved_by`: a person listed as an approver for the service.
    Returns status "rolled_back", or "rejected" with the reason in `message`.
    """
    return actions.rollback(service, to_version, incident_id, approved_by)


if __name__ == "__main__":
    server.run("stdio")
