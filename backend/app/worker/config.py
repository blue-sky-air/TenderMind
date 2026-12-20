"""Worker loop configuration (P1-03 independent settings).

`.env.example` does not define worker-specific keys (owned by P1-00), so
these optional defaults are read from `WORKER_*` environment variables.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WORKER_",
        case_sensitive=False,
        extra="ignore",
    )

    poll_interval_seconds: float = Field(default=2.0, gt=0)
    heartbeat_timeout_seconds: float = Field(default=600.0, gt=0)
    max_attempts: int = Field(default=2, ge=1)
