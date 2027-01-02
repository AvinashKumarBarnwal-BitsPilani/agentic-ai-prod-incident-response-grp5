"""Settings loaded from .env (Roadmap 4.9). Owner: M1."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


# All settings, read from .env or set to a default
@dataclass(frozen=True)
class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    llm_model_fast: str = os.getenv("LLM_MODEL_FAST", "openai/gpt-oss-20b")
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0"))
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    chroma_dir: str = os.getenv("CHROMA_DIR", ".chroma")
    db_specialist_url: str = os.getenv("DB_SPECIALIST_URL", "http://localhost:9001")
    max_verify_loops: int = int(os.getenv("MAX_VERIFY_LOOPS", "3"))
    run_timeout_s: int = int(os.getenv("RUN_TIMEOUT_S", "180"))
    audit_dir: str = os.getenv("AUDIT_DIR", "audit_logs")
    llm_reasoning_effort: str = os.getenv("LLM_REASONING_EFFORT", "low")
    use_stubs: str = os.getenv("USE_STUBS", "rag,mcp,a2a,guardrails,audit")


settings = Settings()
