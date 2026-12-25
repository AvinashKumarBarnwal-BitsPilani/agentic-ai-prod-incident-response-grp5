"""Settings loaded from .env (Roadmap 4.9). Owner: M1."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
    llm_model_fast: str = os.getenv("LLM_MODEL_FAST", "llama-3.1-8b-instant")
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0"))
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    chroma_dir: str = os.getenv("CHROMA_DIR", ".chroma")
    db_specialist_url: str = os.getenv("DB_SPECIALIST_URL", "http://localhost:9001")
    max_verify_loops: int = int(os.getenv("MAX_VERIFY_LOOPS", "3"))
    run_timeout_s: int = int(os.getenv("RUN_TIMEOUT_S", "180"))
    audit_dir: str = os.getenv("AUDIT_DIR", "audit_logs")


settings = Settings()
