"""The other roles' functions, as used by the workflow. Owner: M1.

USE_STUBS lists the parts that still use a stand-in. Everything else is the real component.
Call these as `components.name(...)`, so that tests can replace them.
"""
from incident_agent.config import settings

PARTS = ("rag", "mcp", "a2a", "guardrails", "audit")
stubs = tuple(p.strip() for p in settings.use_stubs.split(",") if p.strip())
if unknown := set(stubs) - set(PARTS):
    raise ValueError(f"Unknown name in USE_STUBS: {', '.join(sorted(unknown))}")

if "rag" in stubs:
    from incident_agent.stubs.rag import get_owner, retrieve  # noqa: F401
else:
    from incident_agent.rag import get_owner, retrieve  # noqa: F401

if "mcp" in stubs:
    from incident_agent.stubs.mcp import call_read_tool, call_write_tool  # noqa: F401
else:
    from incident_agent.mcp_client import call_read_tool, call_write_tool  # noqa: F401

if "a2a" in stubs:
    from incident_agent.stubs.a2a import investigate  # noqa: F401
else:
    from incident_agent.a2a.db_specialist.client import investigate  # noqa: F401

if "guardrails" in stubs:
    from incident_agent.stubs.guardrails import (  # noqa: F401
        check_input, check_output, check_retrieval, check_tool_call, detect_injection, mask_secrets,
        wrap_untrusted)
else:
    from incident_agent.guardrails import (  # noqa: F401
        check_input, check_output, check_retrieval, check_tool_call, detect_injection, mask_secrets,
        wrap_untrusted)

if "audit" in stubs:
    from incident_agent.stubs.audit import log  # noqa: F401
else:
    from incident_agent.audit import log  # noqa: F401
