from __future__ import annotations

from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = "postgresql://docucite:docucite_dev_pass@localhost:5432/docucite"
    lm_studio_url: str = Field(
        default="http://127.0.0.1:18080/v1",
        validation_alias=AliasChoices("LM_STUDIO_BASE_URL", "LM_STUDIO_URL"),
    )
    lm_studio_timeout_sec: float = 60.0

    default_generation_model: str = "qwen3.8-9b-distill-uncensored-heretic"
    default_embedding_model: str = "text-embedding-qwen3-embedding-0.6b"
    alt_embedding_model: str = "text-embedding-nomic-embed-text-v1.5"
    enable_cpu_reranker: bool = True
    cpu_reranker_name: str = "local-cpu-cross-scorer-v1"

    session_ttl_hours: int = 8
    app_timezone: str = "Asia/Yekaterinburg"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    max_file_bytes: int = 20 * 1024 * 1024
    max_body_chars: int = 20_000_000
    max_batch_files: int = 20
    max_context_tokens: int = 3072
    max_output_tokens: int = 256
    rrf_k: int = 60
    branch_limit: int = 20
    rerank_limit: int = 10
    top_k: int = 5
    bm25_k1: float = 1.2
    bm25_b: float = 0.75

    indexer_poll_interval_sec: float = 1.0
    schema_sql_path: str = ""

    seed_admin_email: str = "admin@docucite.local"
    seed_admin_password: str = "AdminPass2026!"
    seed_editor_email: str = "editor@docucite.local"
    seed_editor_password: str = "EditorPass2026!"
    seed_employee_email: str = "employee@docucite.local"
    seed_employee_password: str = "EmployeePass2026!"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
