"""DB Specialist Agent: a separate A2A 1.0 server. Owner: M3.

    python -m incident_agent.a2a.db_specialist            # http://localhost:9001 (DB_SPECIALIST_URL)

Endpoints:
    GET  /.well-known/agent-card.json   the Agent Card (agent_card.json): who it is, its skill, where to call it
    POST /                              JSON-RPC: SendMessage, GetTask, CancelTask ...

A request is a message with one data part, a DBInvestigationRequest. The agent creates a task and
moves it submitted -> working -> completed, attaching the DBFindings as an artifact named
"db_findings". Bad input ends the task as rejected, and an internal error as failed.
"""
import json
import logging
from pathlib import Path
from urllib.parse import urlparse

from a2a.client.card_resolver import parse_agent_card
from a2a.helpers.proto_helpers import (get_data_parts, new_data_part, new_task_from_user_message,
                                       new_text_message)
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events.event_queue_v2 import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCard
from pydantic import ValidationError
from starlette.applications import Starlette

from contracts.a2a import A2A_SKILL_ID, DBInvestigationRequest
from incident_agent.a2a.db_specialist.analysis import investigate_locally
from incident_agent.config import settings

logger = logging.getLogger(__name__)
CARD_FILE = Path(__file__).with_name("agent_card.json")
ARTIFACT_NAME = "db_findings"


def agent_card(url: str = settings.db_specialist_url) -> AgentCard:
    """The Agent Card from agent_card.json, advertising the URL this server really runs at."""
    data = json.loads(CARD_FILE.read_text(encoding="utf-8"))
    for interface in data["supportedInterfaces"]:
        interface["url"] = url.rstrip("/") + "/"
    return parse_agent_card(data)


class DBSpecialistExecutor(AgentExecutor):
    """Runs one investigation per task."""

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task = context.current_task or new_task_from_user_message(context.message)
        if not context.current_task:
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)

        data = [d for d in get_data_parts(context.message.parts) if isinstance(d, dict)]
        try:
            request = DBInvestigationRequest.model_validate(data[0] if data else {})
        except ValidationError as error:
            await updater.reject(new_text_message(
                f"Expected one data part with a DBInvestigationRequest: {error.error_count()} invalid field(s)",
                context_id=task.context_id, task_id=task.id))
            return

        await updater.start_work(new_text_message(
            f"Investigating the {request.service} database from {request.start} to {request.end}",
            context_id=task.context_id, task_id=task.id))
        try:
            findings = investigate_locally(request, task_id=task.id)
        except ValueError as error:           # unknown service, no data in the window ...
            await updater.reject(new_text_message(str(error), context_id=task.context_id, task_id=task.id))
            return
        except Exception:                     # noqa: BLE001  report, don't crash the server
            logger.exception("Investigation failed")
            await updater.failed(new_text_message("The investigation failed",
                                                  context_id=task.context_id, task_id=task.id))
            return
        await updater.add_artifact([new_data_part(findings.model_dump(mode="json"))], name=ARTIFACT_NAME)
        await updater.complete(new_text_message(f"Finding: {findings.finding_type}",
                                                context_id=task.context_id, task_id=task.id))

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await updater.cancel()


def create_app(url: str = settings.db_specialist_url) -> Starlette:
    card = agent_card(url)
    assert any(skill.id == A2A_SKILL_ID for skill in card.skills)
    handler = DefaultRequestHandler(agent_executor=DBSpecialistExecutor(),
                                    task_store=InMemoryTaskStore(), agent_card=card)
    return Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, rpc_url="/")])


def serve(url: str = settings.db_specialist_url) -> None:
    import uvicorn

    address = urlparse(url)
    uvicorn.run(create_app(url), host=address.hostname or "localhost", port=address.port or 9001,
                log_level="warning")
