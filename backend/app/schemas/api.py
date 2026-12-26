"""API request/response schemas for Phase 1 (`/api/v1`)."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.document import DataPolicy, Document
from app.schemas.enums import DocumentRole, MaterialType, ReviewStatus, RiskStatus, TaskStatus
from app.schemas.pipeline import PipelineBlocker, PipelineConfig, PipelineDowngrade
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


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    project_code: str | None = None
    purchaser: str | None = None
    description: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _normalize_name(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            if not normalized:
                raise ValueError("project name must not be blank")
            return normalized
        return value

    @field_validator("project_code", "purchaser", "description", mode="before")
    @classmethod
    def _normalize_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @model_validator(mode="after")
    def _check_optional_name(self) -> ProjectUpdate:
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("project name must not be blank")
        return self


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


class PipelineConfigPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config: PipelineConfig | None = None


class PipelineConfigPreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(min_length=1)
    selected: PipelineConfig
    effective: PipelineConfig | None = None
    preset_id: str | None = None
    customized: bool = False
    effective_config_hash: str | None = None
    outbound_targets: list[str] = Field(default_factory=list)
    downgrades: list[PipelineDowngrade] = Field(default_factory=list)
    blockers: list[PipelineBlocker] = Field(default_factory=list)


class AnalysisCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_date: date | None = None
    # None follows the project's saved consent-conflict policy.
    consent_resolution: Literal["block", "auto_downgrade"] | None = None
    remember_consent_resolution: bool = False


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
