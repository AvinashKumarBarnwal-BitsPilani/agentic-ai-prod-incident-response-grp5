"""deploy-mcp: list_deploys (READ, readOnlyHint=True), rollback (WRITE, destructiveHint=True). Owner: M3.

rollback rejects an empty approved_by or an unknown to_version, and only updates a
simulated deploy state file (data/db/deploy_state.json).
Run: python -m incident_agent.mcp_servers.deploy.server
"""

if __name__ == "__main__":
    raise NotImplementedError
