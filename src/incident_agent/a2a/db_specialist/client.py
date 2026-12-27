"""A2A client used by the workflow's database branch. Owner: M3.

investigate() is what the workflow calls (components.investigate). It is synchronous, like the
rest of the workflow, and does the A2A exchange:

    1. discover  GET <DB_SPECIALIST_URL>/.well-known/agent-card.json, check the skill exists
    2. send      SendMessage with one data part: the DBInvestigationRequest  -> creates a task
    3. read      the finished task: state COMPLETED + artifact "db_findings" -> DBFindings

A task that ends REJECTED or FAILED, or no answer in time, raises A2ATaskError. The workflow
records that as a gap in the evidence and continues.
"""
import asyncio
import concurrent.futures
import uuid

import httpx
from a2a.client import A2ACardResolver, ClientConfig, ClientFactory
from a2a.helpers.proto_helpers import get_data_parts, get_message_text, new_data_part
from a2a.types import Message, Role, SendMessageRequest, TaskState

from contracts.a2a import A2A_SKILL_ID, DBFindings, DBInvestigationRequest
from incident_agent.config import settings

ARTIFACT_NAME = "db_findings"


class A2ATaskError(RuntimeError):
    """The DB specialist did not complete the task."""


async def investigate_async(request: DBInvestigationRequest, url: str | None = None, timeout_s: float = 60,
                            http: httpx.AsyncClient | None = None) -> DBFindings:
    """The A2A exchange. `http` lets tests talk to the server app in-process (no port)."""
    url = url or settings.db_specialist_url
    async with (http or httpx.AsyncClient(timeout=timeout_s)) as http:
        card = await A2ACardResolver(http, url).get_agent_card()
        if not any(skill.id == A2A_SKILL_ID for skill in card.skills):
            raise A2ATaskError(f"{card.name} does not offer the skill {A2A_SKILL_ID}")

        client = ClientFactory(ClientConfig(streaming=False, httpx_client=http)).create(card)
        message = Message(role=Role.ROLE_USER, message_id=str(uuid.uuid4()),
                          parts=[new_data_part(request.model_dump(mode="json"))])
        task = None
        try:
            async for response in client.send_message(SendMessageRequest(message=message)):
                if response.HasField("task"):
                    task = response.task
        finally:
            await client.close()

    if task is None:
        raise A2ATaskError("The DB specialist answered without a task")
    if task.status.state != TaskState.TASK_STATE_COMPLETED:
        reason = get_message_text(task.status.message) if task.status.HasField("message") else ""
        raise A2ATaskError(f"Task {task.id} ended {TaskState.Name(task.status.state)}: {reason}")
    for artifact in task.artifacts:
        if artifact.name == ARTIFACT_NAME:
            data = [d for d in get_data_parts(artifact.parts) if isinstance(d, dict)]
            if data:
                return DBFindings.model_validate(data[0])
    raise A2ATaskError(f"Task {task.id} completed without a {ARTIFACT_NAME} artifact")


def investigate(request: DBInvestigationRequest, timeout_s: int = 60, url: str | None = None) -> DBFindings:
    """Send an investigation task to the DB Specialist Agent and return its findings."""
    coroutine = asyncio.wait_for(investigate_async(request, url, timeout_s), timeout_s)
    try:
        asyncio.get_running_loop()
    except RuntimeError:                 # the normal case: called from the sync workflow
        return asyncio.run(coroutine)
    with concurrent.futures.ThreadPoolExecutor(1) as pool:   # called from async code: own loop
        return pool.submit(asyncio.run, coroutine).result()
