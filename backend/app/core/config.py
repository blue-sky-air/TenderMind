"""Application settings loaded from environment variables and root `.env`.

P1-00 owns this baseline. All fields declared in the repository root
`.env.example` are read here; no connection strings or API keys are hardcoded
in business code.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    demo_mode: bool = False
    log_level: str = "INFO"

    # PostgreSQL / SQLAlchemy
    database_url: str = (
        "postgresql+psycopg://tendermind:tendermind_dev_password@localhost:5432/tendermind"
    )
    postgres_user: str = "tendermind"
    postgres_password: SecretStr = SecretStr("tendermind_dev_password")
    postgres_db: str = "tendermind"
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)

    # Local file storage / uploads / API
    upload_dir: Path = Path("data/uploads")
    max_upload_bytes: int = Field(default=50 * 1024 * 1024, gt=0)
    max_pdf_pages: int = Field(default=500, gt=0)
    cors_origins: str = "http://localhost:3000"

    # OpenAI-compatible LLM provider (configured via environment, never hardcoded)
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    # Reserved backup model id for manual switch/future A/B; never auto-fallback.
    llm_backup_model: str | None = None
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=10)
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    # Optional output cap sent as max_tokens; unset keeps provider/server default.
    llm_max_tokens: int | None = Field(default=None, gt=0)
    # Optional OpenAI-compatible extension (e.g. SiliconFlow): unset keeps the
    # provider default; false disables chain-of-thought for structured output.
    llm_enable_thinking: bool | None = None
    # Optional standard reasoning effort (e.g. "none"/"low"/"high"/"max").
    llm_reasoning_effort: str | None = None
    # Reserved local LLM route (OpenAI-compatible local endpoint such as a
    # self-hosted vLLM/Ollama). Interface is reserved; the route stays
    # unavailable for benchmark presets until an operator enables it here
    # after testing it on sufficient hardware.
    llm_local_base_url: str | None = None
    llm_local_api_key: SecretStr | None = None
    llm_local_model: str | None = None
    llm_local_tested: bool = False

    # Remote MinerU provider
    mineru_api_url: str | None = None
    mineru_api_key: SecretStr | None = None
    mineru_timeout_seconds: float = Field(default=120.0, gt=0)
    mineru_max_retries: int = Field(default=2, ge=0, le=10)
    mineru_poll_interval_seconds: float = Field(default=5.0, gt=0)
    mineru_poll_max_attempts: int = Field(default=60, ge=1)

    # Local ML subprocess interpreter for production local embedding/reranker.
    # Empty means the worker process interpreter (or P3_ML_PYTHON env).
    local_ml_python: str | None = None

    # Remote embedding / reranker (SiliconFlow; disabled by default)
    siliconflow_api_key: SecretStr | None = None
    remote_embedding_enabled: bool = False
    remote_embedding_base_url: str = "https://api.siliconflow.cn/v1"
    remote_embedding_api_key: SecretStr | None = None
    remote_embedding_model: str = "Qwen/Qwen3-Embedding-4B"
    remote_embedding_dimensions: int | None = Field(default=None, ge=1)
    remote_embedding_timeout_seconds: float = Field(default=30.0, gt=0)
    remote_embedding_max_retries: int = Field(default=2, ge=0, le=10)
    remote_embedding_batch_size: int = Field(default=16, ge=1, le=256)
    remote_embedding_query_instruction: str | None = None
    remote_reranker_enabled: bool = False
    remote_reranker_base_url: str = "https://api.siliconflow.cn/v1"
    remote_reranker_api_key: SecretStr | None = None
    remote_reranker_model: str = "Qwen/Qwen3-Reranker-4B"
    remote_reranker_instruction: str | None = None
    remote_reranker_timeout_seconds: float = Field(default=30.0, gt=0)
    remote_reranker_max_retries: int = Field(default=2, ge=0, le=10)
    remote_reranker_max_documents_per_request: int = Field(default=64, ge=1, le=512)

    @field_validator(
        "llm_base_url",
        "llm_api_key",
        "llm_model",
        "llm_backup_model",
        "llm_enable_thinking",
        "llm_reasoning_effort",
        "llm_max_tokens",
        "llm_local_base_url",
        "llm_local_api_key",
        "llm_local_model",
        "mineru_api_url",
        "mineru_api_key",
        "siliconflow_api_key",
        "remote_embedding_api_key",
        "remote_embedding_dimensions",
        "remote_embedding_query_instruction",
        "remote_reranker_api_key",
        "remote_reranker_instruction",
        mode="before",
    )
    @classmethod
    def _blank_optional_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_upload_dir(self) -> Path:
        if self.upload_dir.is_absolute():
            return self.upload_dir
        return REPO_ROOT / self.upload_dir

    @property
    def llm_configured(self) -> bool:
        return bool(
            self.llm_base_url
            and self.llm_model
            and self.llm_api_key is not None
            and self.llm_api_key.get_secret_value().strip()
        )

    @property
    def mineru_configured(self) -> bool:
        return bool(
            self.mineru_api_url
            and self.mineru_api_key is not None
            and self.mineru_api_key.get_secret_value().strip()
        )

    @staticmethod
    def _secret_value(value: SecretStr | None) -> str | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        return raw or None

    @property
    def remote_embedding_resolved_api_key(self) -> str | None:
        return self._secret_value(self.remote_embedding_api_key) or self._secret_value(
            self.siliconflow_api_key
        )

    @property
    def remote_reranker_resolved_api_key(self) -> str | None:
        return self._secret_value(self.remote_reranker_api_key) or self._secret_value(
            self.siliconflow_api_key
        )

    @property
    def llm_local_configured(self) -> bool:
        return bool(
            self.llm_local_base_url
            and self.llm_local_base_url.strip()
            and self.llm_local_model
            and self.llm_local_model.strip()
            and self.llm_local_api_key is not None
            and self.llm_local_api_key.get_secret_value().strip()
        )

    @property
    def remote_embedding_configured(self) -> bool:
        return bool(
            self.remote_embedding_enabled
            and self.remote_embedding_base_url.strip()
            and self.remote_embedding_model.strip()
            and self.remote_embedding_resolved_api_key
        )

    @property
    def remote_reranker_configured(self) -> bool:
        return bool(
            self.remote_reranker_enabled
            and self.remote_reranker_base_url.strip()
            and self.remote_reranker_model.strip()
            and self.remote_reranker_resolved_api_key
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
