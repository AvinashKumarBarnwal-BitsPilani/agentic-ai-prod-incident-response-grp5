"""LLM factory: all components get their Groq chat model from here. Owner: M1."""
import logging
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from incident_agent.config import settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

MAX_RETRIES = 6          # rate limits, timeouts and server errors, with increasing delays (Groq SDK)
REQUEST_TIMEOUT_S = 60
FORMAT_ATTEMPTS = 3      # replies that do not match the requested schema


def get_llm(fast: bool = False):
    """Return a ChatGroq model. fast=True -> LLM_MODEL_FAST (grading, rewriting, routing)."""
    from langchain_groq import ChatGroq

    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not set. Copy .env.example to .env and add your key.")
    model = settings.llm_model_fast if fast else settings.llm_model
    extra = {"reasoning_effort": settings.llm_reasoning_effort} if "gpt-oss" in model else {}
    return ChatGroq(model=model, temperature=settings.llm_temperature, api_key=settings.groq_api_key,
                    max_retries=MAX_RETRIES, timeout=REQUEST_TIMEOUT_S, **extra)


def ask(schema: type[T], system: str, user: str, fast: bool = False) -> T:
    """Ask for a reply in the given schema. Tries again if the reply does not match it.

    Strict mode makes Groq enforce the schema. It needs every field to be required, so
    schemas passed here must not have default values.
    """
    from groq import BadRequestError
    from langchain_core.exceptions import OutputParserException

    model = get_llm(fast).with_structured_output(schema, method="json_schema", strict=True)
    for attempt in range(1, FORMAT_ATTEMPTS + 1):
        try:
            reply = model.invoke([("system", system), ("human", user)])
            if reply is not None:
                return reply
            error: Exception = ValueError("empty reply")
        except (OutputParserException, ValidationError) as exc:
            error = exc
        except BadRequestError as exc:
            if "json_validate_failed" not in str(exc):
                raise
            error = exc
        logger.warning("%s reply was not valid (attempt %d of %d)", schema.__name__, attempt, FORMAT_ATTEMPTS)
    raise RuntimeError(f"The LLM did not return a valid {schema.__name__}") from error
