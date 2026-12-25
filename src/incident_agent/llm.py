"""LLM factory: all components get their Groq chat model from here. Owner: M1."""
from incident_agent.config import settings


def get_llm(fast: bool = False):
    """Return a ChatGroq model. fast=True -> LLM_MODEL_FAST (grading, rewriting, routing).

    TODO(M1): add retry with backoff for Groq rate limits.
    """
    from langchain_groq import ChatGroq

    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not set. Copy .env.example to .env and add your key.")
    return ChatGroq(
        model=settings.llm_model_fast if fast else settings.llm_model,
        temperature=settings.llm_temperature,
        api_key=settings.groq_api_key,
    )
