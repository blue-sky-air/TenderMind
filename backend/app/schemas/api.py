"""API request/response schemas for Phase 1 (`/api/v1`)."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.document import DataPolicy, Document
from app.schemas.enums import DocumentRole, MaterialType, ReviewStatus, RiskStatus, TaskStatus
from app.schemas.project import Project


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    details: dict[str, Any] | None = None


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    project_code: str | None = None
    purchaser: str | None = None
    description: str | None = None

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("project name must not be blank")
        return value


class ProjectDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: Project
    documents: list[Document] = Field(default_factory=list)


class DocumentUploadMetadata(DataPolicy):
    model_config = ConfigDict(extra="forbid")

    document_role: DocumentRole
    material_type: MaterialType | None = None
    # When true, the server auto-classifies the material type from the PDF
    # text layer at upload; unrecognized documents fall back to ``other``.
    material_type_auto: bool = False

    @model_validator(mode="after")
    def _check_role_material_type(self) -> DocumentUploadMetadata:
        if self.document_role == DocumentRole.enterprise_material and (
            self.material_type is None and not self.material_type_auto
        ):
            raise ValueError("enterprise_material documents require material_type")
        if self.document_role == DocumentRole.enterprise_material and (
            self.material_type is not None and self.material_type_auto
        ):
            raise ValueError("material_type and material_type_auto are mutually exclusive")
        if self.document_role == DocumentRole.tender and (
            self.material_type is not None or self.material_type_auto
        ):
            raise ValueError("tender documents must not set material_type")
        return self


class DocumentMaterialTypeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_type: MaterialType


class AnalysisCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_date: date | None = None


class MatchReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_status: ReviewStatus
    review_note: str | None = None


class RiskStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: RiskStatus
    status_note: str | None = Field(default=None, max_length=2000)


class TaskStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TaskStatus


class DashboardSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_count: int = Field(ge=0)
    analyzed_project_count: int = Field(ge=0)
    pending_review_count: int = Field(ge=0)
    high_risk_count: int = Field(ge=0)


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    demo_mode: bool
