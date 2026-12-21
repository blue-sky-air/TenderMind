"""Risk contract."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.enums import RiskSeverity, RiskStatus
from app.schemas.evidence import EvidenceRef


class Risk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    requirement_id: str = Field(min_length=1)
    match_id: str = Field(min_length=1)
    risk_type: str = Field(min_length=1)
    severity: RiskSeverity
    description: str = Field(min_length=1)
    evidence: list[EvidenceRef] = Field(default_factory=list)
    suggestion: str = Field(min_length=1)
    requires_human_review: bool
    status: RiskStatus = RiskStatus.open
    status_note: str | None = None
    status_updated_at: datetime | None = None

    @field_validator("risk_type", "description", "suggestion")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value
