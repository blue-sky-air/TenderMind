"""Tender requirement contract."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.enums import RequirementCategory
from app.schemas.evidence import EvidenceRef


class Requirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    category: RequirementCategory
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    mandatory: bool
    condition: dict[str, Any] | None = None
    source: EvidenceRef
    extraction_warnings: list[str] = Field(default_factory=list)

    @field_validator("name", "description")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("extraction_warnings")
    @classmethod
    def _check_warnings(cls, value: list[str]) -> list[str]:
        if any(not warning.strip() for warning in value):
            raise ValueError("extraction_warnings must not contain blank values")
        return value
