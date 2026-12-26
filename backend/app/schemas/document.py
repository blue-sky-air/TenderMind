"""Document metadata and external-processing data policy."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.policy_targets import EXTERNAL_TARGETS, ExternalTarget
from app.schemas.enums import DataOrigin, DocumentRole, MaterialType, ParseStatus


class ExternalTargets(BaseModel):
    """Per-target external-processing consent for one document.

    A target permission never implies another target: LLM consent does not
    authorize remote embedding or reranking, and MinerU consent does not
    authorize LLM calls.
    """

    model_config = ConfigDict(extra="forbid")

    mineru: bool = False
    llm: bool = False
    embedding: bool = False
    reranker: bool = False

    def allows(self, target: ExternalTarget | str) -> bool:
        return bool(getattr(self, str(target), False))

    def any_allowed(self) -> bool:
        return any(self.allows(target) for target in EXTERNAL_TARGETS)

    def enabled_targets(self) -> list[str]:
        return [target for target in EXTERNAL_TARGETS if self.allows(target)]


class DataPolicy(BaseModel):
    """External-processing policy saved with every document.

    `public_real` is not automatically allowed to leave the machine. Turning
    on `external_processing_allowed` requires an authorization note. When the
    master switch is on and no per-target selection is supplied, all four
    targets default to allowed (the upload UI may then uncheck individual
    targets); an explicit per-target selection is always respected.
    """

    model_config = ConfigDict(extra="forbid")

    data_origin: DataOrigin
    external_processing_allowed: bool = False
    external_processing_note: str | None = None
    external_targets: ExternalTargets = Field(default_factory=ExternalTargets)

    @model_validator(mode="before")
    @classmethod
    def _default_targets_from_master(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = dict(data)
            targets = data.get("external_targets")
            if targets is None:
                if data.get("external_processing_allowed"):
                    data["external_targets"] = {target: True for target in EXTERNAL_TARGETS}
            elif data.get("external_processing_allowed") is None:
                if isinstance(targets, ExternalTargets):
                    data["external_processing_allowed"] = targets.any_allowed()
                elif isinstance(targets, dict):
                    data["external_processing_allowed"] = any(
                        bool(targets.get(target)) for target in EXTERNAL_TARGETS
                    )
        return data

    @model_validator(mode="after")
    def _check_external_note(self) -> DataPolicy:
        if self.external_targets.any_allowed():
            self.external_processing_allowed = True
        if self.external_processing_allowed and not self.external_targets.any_allowed():
            raise ValueError(
                "external_processing_allowed requires at least one allowed external target"
            )
        if self.external_targets.any_allowed() and not (
            self.external_processing_note and self.external_processing_note.strip()
        ):
            raise ValueError(
                "external_processing_note is required when external processing is allowed"
            )
        return self


class Document(DataPolicy):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    file_name: str = Field(min_length=1)
    file_type: Literal["pdf"] = "pdf"
    document_role: DocumentRole
    material_type: MaterialType | None = None
    # Automatic material-type recognition at upload (local text-layer rules).
    # Null for manually typed uploads and tender documents.
    material_type_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    classification_status: Literal["auto_detected", "auto_uncertain", "auto_unknown"] | None = None
    classification_signals: list[str] = Field(default_factory=list)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    storage_path: str = Field(min_length=1)
    page_count: int | None = Field(default=None, ge=1)
    parse_status: ParseStatus = ParseStatus.uploaded
    created_at: datetime | None = None

    @field_validator("file_name", "storage_path")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @model_validator(mode="after")
    def _check_role_material_type(self) -> Document:
        if self.document_role == DocumentRole.enterprise_material and self.material_type is None:
            raise ValueError("enterprise_material documents require material_type")
        if self.document_role == DocumentRole.tender and self.material_type is not None:
            raise ValueError("tender documents must not set material_type")
        return self
