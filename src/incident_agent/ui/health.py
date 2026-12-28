"""Quick checks for the UI status bar: is everything a real run needs in place? Owner: M3.

Each check is fast (the network check has a short timeout), so a stopped server shows ✗ instead
of freezing the page. Secrets are never shown: only whether the key is set.
"""
from dataclasses import dataclass
from pathlib import Path

import httpx

from incident_agent.config import Settings, settings as default_settings

AGENT_CARD_PATH = "/.well-known/agent-card.json"    # A2A 1.0 well-known location
PARTS = ("rag", "mcp", "a2a", "guardrails", "audit")


@dataclass
class Check:
    name: str
    ok: bool | None          # True ok, False problem, None information only
    detail: str


def stand_ins(config: Settings) -> list[str]:
    return [p.strip() for p in config.use_stubs.split(",") if p.strip()]


def db_specialist(url: str, timeout_s: float = 1.5, http: httpx.Client | None = None) -> Check:
    target = url.rstrip("/") + AGENT_CARD_PATH
    try:
        response = (http or httpx).get(target, timeout=timeout_s)
        response.raise_for_status()
        name = response.json().get("name", "agent")
        return Check("DB specialist", True, f"{name} at {url}")
    except Exception as error:
        return Check("DB specialist", False, f"not reachable at {url} ({type(error).__name__}). Start it with "
                                             "`python -m incident_agent.a2a.db_specialist`")


def run_checks(config: Settings = default_settings, http: httpx.Client | None = None) -> list[Check]:
    stubs = stand_ins(config)
    checks = [Check("LLM key", bool(config.groq_api_key),
                    f"set, model {config.llm_model}" if config.groq_api_key else "GROQ_API_KEY is not set in .env")]

    if "rag" in stubs:
        checks.append(Check("Knowledge base", None, "stand-in"))
    else:
        index = Path(config.chroma_dir)
        built = index.is_dir() and any(index.iterdir())
        checks.append(Check("Knowledge base", built, f"index in {index}" if built
                            else f"no index in {index}. Run `python -m incident_agent ingest`"))

    checks.append(Check("MCP servers", None, "stand-in" if "mcp" in stubs
                        else "real, started on the first tool call (stdio)"))
    checks.append(Check("DB specialist", None, "stand-in") if "a2a" in stubs
                  else db_specialist(config.db_specialist_url, http=http))

    real = [p for p in PARTS if p not in stubs]
    checks.append(Check("Parts", None if stubs else True,
                        f"real: {', '.join(real) or 'none'} · stand-ins: {', '.join(stubs) or 'none'}"))
    return checks


def status_line(checks: list[Check]) -> str:
    icon = {True: "✅", False: "❌", None: "ℹ️"}
    return " · ".join(f"{icon[c.ok]} **{c.name}:** {c.detail}" for c in checks)
