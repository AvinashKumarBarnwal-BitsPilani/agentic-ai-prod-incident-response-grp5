"""Read tools by default; the write tool only via call_write_tool -> check_tool_call. Owner: M3."""
from contracts.state import IncidentState


def get_read_tools() -> list:
    raise NotImplementedError


def call_read_tool(name: str, args: dict) -> dict:
    raise NotImplementedError


def call_write_tool(name: str, args: dict, state: IncidentState) -> dict:
    """Must call guardrails.check_tool_call() first and refuse unless verdict == 'allow'."""
    raise NotImplementedError
