"""Provider run metadata contract.

Full prompts and raw responses are intentionally not part of this schema; only
hashes, usage, latency and safe error metadata are persisted.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class ProviderRunMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    input_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    call_count: int = Field(default=1, ge=0)
    token_usage: TokenUsage | None = None
    latency_ms: int | None = Field(default=None, ge=0)
    success: bool
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("provider", "model", "prompt_version")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @model_validator(mode="after")
    def _check_failure_error(self) -> ProviderRunMeta:
        if not self.success:
            if not (self.error_code and self.error_code.strip()):
                raise ValueError("failed provider run requires error_code")
            if not (self.error_message and self.error_message.strip()):
                raise ValueError("failed provider run requires error_message")
        return self


class ProviderRun(ProviderRunMeta):
    project_id: str = Field(min_length=1)
    analysis_job_id: str | None = None
    created_at: datetime
