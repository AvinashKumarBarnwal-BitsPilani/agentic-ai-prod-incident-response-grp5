"""A2A server: serves agent_card.json and handles investigate_slow_queries tasks. Owner: M3."""
from contracts.a2a import DBFindings, DBInvestigationRequest


def investigate_locally(request: DBInvestigationRequest) -> DBFindings:
    """TODO(M3): analyse data/db slow-query log + EXPLAIN QUERY PLAN."""
    raise NotImplementedError


def serve(host: str = "localhost", port: int = 9001) -> None:
    """TODO(M3): A2A SDK server; task states submitted -> working -> completed."""
    raise NotImplementedError
