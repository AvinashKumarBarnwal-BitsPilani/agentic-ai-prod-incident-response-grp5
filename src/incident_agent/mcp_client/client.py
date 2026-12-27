"""MCP client used by the workflow: read tools by default, rollback only through the guardrail. Owner: M3.

The workflow is synchronous and calls tools from several threads at once. The MCP SDK is async
and keeps one long-lived session per server. This module bridges the two:

    workflow thread ──call_read_tool()──► background thread with an asyncio loop
                                            ├─ session ── stdio ──► observability-mcp (subprocess)
                                            └─ session ── stdio ──► deploy-mcp        (subprocess)

On the first call it starts both servers, does the MCP handshake and asks each one for its
tools (tools/list). A tool counts as READ only if our contract lists it as a read tool AND the
server annotates it readOnlyHint=true. It counts as WRITE only if the contract lists it as a
write tool AND the server annotates it destructiveHint=true. Anything else cannot be called.
"""
import asyncio
import atexit
import json
import os
import sys
import threading
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from pathlib import Path

from mcp import Client, StdioServerParameters

from contracts.guardrails import READ_TOOLS, WRITE_TOOLS
from contracts.state import IncidentState

ROOT = Path(__file__).resolve().parents[3]
SERVERS = {   # name -> module run as `python -m <module>`
    "observability-mcp": "incident_agent.mcp_servers.observability.server",
    "deploy-mcp": "incident_agent.mcp_servers.deploy.server",
}
CONNECT_TIMEOUT_S = 30
CALL_TIMEOUT_S = 30


class ToolCallError(RuntimeError):
    """The server answered with an MCP tool error (is_error=true)."""


@dataclass(frozen=True)
class ToolInfo:
    name: str
    server: str
    description: str
    input_schema: dict
    read_only: bool
    destructive: bool


class _Hub:
    """Owns the event loop thread and one open session per server."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._closing: asyncio.Event | None = None
        self._holders: list[asyncio.Future] = []
        self.sessions: dict[str, Client] = {}
        self.tools: dict[str, ToolInfo] = {}

    # --- lifecycle ---

    def start(self) -> None:
        with self._lock:
            if self._loop is not None:
                return
            loop = asyncio.new_event_loop()
            thread = threading.Thread(target=loop.run_forever, name="mcp-client", daemon=True)
            thread.start()
            self._loop, self._thread = loop, thread
            try:
                self._submit(self._connect_all(), CONNECT_TIMEOUT_S)
            except BaseException:
                self._stop_loop()
                raise

    async def _connect_all(self) -> None:
        self._closing = asyncio.Event()
        for name, module in SERVERS.items():
            ready = asyncio.get_running_loop().create_future()
            self._holders.append(asyncio.ensure_future(self._hold(name, module, ready)))
            await ready

    async def _hold(self, name: str, module: str, ready: asyncio.Future) -> None:
        """Keep one server's session open until close(). The `async with` must live in one task."""
        params = StdioServerParameters(command=sys.executable, args=["-m", module],
                                       cwd=str(ROOT), env=dict(os.environ))
        try:
            async with Client(params, read_timeout_seconds=CALL_TIMEOUT_S) as session:
                for tool in (await session.list_tools()).tools:
                    notes = tool.annotations
                    self.tools[tool.name] = ToolInfo(
                        name=tool.name, server=name, description=tool.description or "",
                        input_schema=tool.input_schema,
                        read_only=bool(notes and notes.read_only_hint),
                        destructive=bool(notes and notes.destructive_hint))
                self.sessions[name] = session
                ready.set_result(None)
                await self._closing.wait()
        except BaseException as error:
            if not ready.done():
                ready.set_exception(error)
                return
            raise

    def close(self) -> None:
        with self._lock:
            if self._loop is None:
                return
            try:
                self._submit(self._close_all(), CONNECT_TIMEOUT_S)
            except Exception:   # noqa: BLE001  closing must not raise at exit
                pass
            self._stop_loop()

    async def _close_all(self) -> None:
        self._closing.set()
        await asyncio.gather(*self._holders, return_exceptions=True)

    def _stop_loop(self) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)
        self._loop, self._thread, self._holders = None, None, []
        self.sessions, self.tools = {}, {}

    # --- calls ---

    def _submit(self, coroutine, timeout: float):
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        try:
            return future.result(timeout)
        except FutureTimeout:
            future.cancel()
            raise TimeoutError(f"MCP call timed out after {timeout} s") from None

    def call(self, name: str, args: dict) -> dict:
        self.start()
        session = self.sessions[self.tools[name].server]
        result = self._submit(session.call_tool(name, args), CALL_TIMEOUT_S + 5)
        text = " ".join(getattr(block, "text", "") for block in result.content)
        if result.is_error:
            raise ToolCallError(f"{name}: {text}")
        if isinstance(result.structured_content, dict):
            return result.structured_content
        return json.loads(text)

    def info(self, name: str) -> ToolInfo | None:
        self.start()
        return self.tools.get(name)


_hub = _Hub()
atexit.register(_hub.close)


def _is_read(tool: ToolInfo | None) -> bool:
    return tool is not None and tool.name in READ_TOOLS and tool.read_only and not tool.destructive


def _is_write(tool: ToolInfo | None) -> bool:
    return tool is not None and tool.name in WRITE_TOOLS and tool.destructive


def get_read_tools() -> list[ToolInfo]:
    """The tools evidence gathering may use, as discovered from the servers."""
    _hub.start()
    return [tool for tool in _hub.tools.values() if _is_read(tool)]


def call_read_tool(name: str, args: dict) -> dict:
    """Call a read-only tool. Refuses anything that is not a read tool, such as rollback."""
    if not _is_read(_hub.info(name)):
        raise PermissionError(f"{name} is not a read tool")
    return _hub.call(name, args)


def call_write_tool(name: str, args: dict, state: IncidentState) -> dict:
    """Call a write tool, only if the tool-call guardrail (M4) allows it for this state."""
    from incident_agent import components   # imported here: components imports this module

    if not _is_write(_hub.info(name)):
        raise PermissionError(f"{name} is not a write tool")
    decision = components.check_tool_call(name, args, state)
    if decision.verdict != "allow":
        raise PermissionError(f"Blocked by the tool-call guardrail: {decision.reason}")
    return _hub.call(name, args)


def close() -> None:
    """Stop both server processes (also done automatically at exit)."""
    _hub.close()
