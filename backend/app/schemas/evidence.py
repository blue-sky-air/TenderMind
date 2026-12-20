"""Evidence references and normalized bounding boxes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class BBox(BaseModel):
    """Shared bbox coordinate system: top-left origin, normalized to 0..1000."""

    model_config = ConfigDict(extra="forbid")

    x0: float = Field(ge=0, le=1000)
    y0: float = Field(ge=0, le=1000)
    x1: float = Field(ge=0, le=1000)
    y1: float = Field(ge=0, le=1000)
    origin: Literal["top_left"] = "top_left"
    unit: Literal["normalized_1000"] = "normalized_1000"

    @model_validator(mode="after")
    def _check_order(self) -> BBox:
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("bbox requires x1 > x0 and y1 > y0")
        return self


class EvidenceRef(BaseModel):
    """A traceable citation to persisted parsed blocks on a physical page.

    `source_text` is checked against persisted parsed blocks by
    `app.schemas.validation.verify_evidence_ref`; it is never trusted just
    because a model or fixture supplied it.
    """

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    block_ids: list[str] = Field(min_length=1)
    source_text: str = Field(min_length=1)
    bbox: BBox | None = None
    quality_flags: list[str] = Field(default_factory=list)

    @field_validator("block_ids")
    @classmethod
    def _check_block_ids(cls, value: list[str]) -> list[str]:
        if any(not block_id.strip() for block_id in value):
            raise ValueError("block_ids must not contain blank values")
        if len(set(value)) != len(value):
            raise ValueError("block_ids must be unique")
        return value

    @field_validator("source_text")
    @classmethod
    def _check_source_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source_text must not be blank")
        return value

    @field_validator("quality_flags")
    @classmethod
    def _check_quality_flags(cls, value: list[str]) -> list[str]:
        if any(not flag.strip() for flag in value):
            raise ValueError("quality_flags must not contain blank values")
        return value
