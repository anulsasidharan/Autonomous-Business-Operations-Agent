"""Central configuration for the Meridian Operations Agent (Project 3).

TEACHING POINT: every environment-specific value lives here and is read from
environment variables (or a .env file) via pydantic-settings. Code never reads
os.environ directly, so the same code runs locally, in Docker, and on any cloud.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

LLMProvider = Literal[
    "openai", "anthropic", "gemini", "openrouter", "groq", "openai_compatible", "euri", "fake"
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ---- application ----
    app_name: str = "Meridian Operations Agent"
    project_slug: str = "project-03-business-operations"
    environment: str = "development"
    demo_mode: bool = True
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3002"

    # ---- security ----
    jwt_secret: str = "change-me-in-production-this-is-only-for-demo-use-32-bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 8
    rate_limit_per_minute: int = 120

    # ---- database (SQLite for zero-setup demo, Supabase Postgres in real use) ----
    database_url: str = "sqlite+aiosqlite:///./data/operations.db"
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""  # backend only, never shipped to the browser
    supabase_jwt_secret: str = ""

    # ---- cache / memory ----
    redis_url: str = ""  # empty => fakeredis (in-process)
    use_fake_redis: bool = False

    # ---- vector store ----
    vector_store: Literal["qdrant", "memory"] = "memory"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    qdrant_collection: str = "meridian_knowledge"

    # ---- LLM ----
    llm_provider: LLMProvider = "fake"
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_temperature: float = 0.0
    llm_max_tokens: int = 2048

    # ---- embeddings ----
    embedding_provider: LLMProvider = "fake"
    embedding_model: str = ""
    embedding_api_key: str = ""
    embedding_base_url: str = ""
    embedding_dimensions: int = 384

    # ---- observability ----
    langchain_tracing_v2: bool = False
    langchain_api_key: str = ""
    langchain_project: str = "meridian-operations"

    # ---- integrations (mock now, real adapters later) ----
    crm_mode: Literal["mock", "hubspot", "salesforce"] = "mock"
    email_mode: Literal["mock", "gmail", "graph"] = "mock"
    calendar_mode: Literal["mock", "google", "microsoft"] = "mock"
    research_mode: Literal["mock", "tavily"] = "mock"
    research_api_key: str = ""

    # ---- approval policy ----
    approval_required_send_email: bool = True
    approval_required_crm_update: bool = True
    approval_required_create_meeting: bool = True
    high_value_threshold: float = 50000.0
    demo_auto_approve_meetings: bool = False

    # ---- workflow / tools / resilience ----
    tool_timeout_seconds: float = 10.0
    tool_max_retries: int = 2
    tool_retry_backoff_seconds: float = 0.1
    # File path => a paused workflow survives a backend restart (":memory:" for unit tests)
    checkpoint_db_path: str = "./data/checkpoints.db"
    sample_data_dir: str = "./sample_data"
    auto_seed: bool = True
    business_hours_start: int = 9
    business_hours_end: int = 17

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def effective_jwt_secret(self) -> str:
        return self.supabase_jwt_secret or self.jwt_secret

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
