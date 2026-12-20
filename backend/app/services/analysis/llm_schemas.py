"""Strict Pydantic envelopes for LLM JSON responses (internal to P1-02)."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.enums import MatchStatus, RequirementCategory
from app.schemas.evidence import EvidenceRef


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CandidateSelection(_StrictModel):
    block_ids: list[str] = Field(default_factory=list)

    @field_validator("block_ids")
    @classmethod
    def _unique_block_ids(cls, value: list[str]) -> list[str]:
        if any(not block_id.strip() for block_id in value):
            raise ValueError("block_ids must not contain blank values")
        if len(set(value)) != len(value):
            raise ValueError("block_ids must be unique")
        return value


class RequirementDraft(_StrictModel):
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    category: RequirementCategory
    mandatory: bool
    document_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    block_ids: list[str] = Field(min_length=1)
    source_text: str = Field(min_length=1)
    condition: dict[str, Any] | None = None
    extraction_warnings: list[str] = Field(default_factory=list)

    @field_validator("name", "description", "source_text")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value


class RequirementExtractionResponse(_StrictModel):
    requirements: list[RequirementDraft] = Field(default_factory=list)


class CertificateFact(_StrictModel):
    certificate_type: str = Field(min_length=1)
    standard: str | None = None
    certificate_no: str | None = None
    holder_name: str | None = None
    issuer: str | None = None
    scope: str | None = None
    valid_from: date | None = None
    valid_until: date | None = None
    evidence: list[EvidenceRef] = Field(min_length=1)


class ProjectFact(_StrictModel):
    project_name: str | None = None
    contract_no: str | None = None
    supplier_name: str | None = None
    supplier_credit_code: str | None = None
    buyer: str | None = None
    signed_date: date | None = None
    acceptance_date: date | None = None
    amount_cny: float | None = Field(default=None, ge=0)
    service_summary: str | None = None
    evidence: list[EvidenceRef] = Field(min_length=1)


class PersonnelFact(_StrictModel):
    person_name: str | None = None
    role: str | None = None
    certificate_name: str | None = None
    certificate_no: str | None = None
    issuer: str | None = None
    issue_date: date | None = None
    evidence: list[EvidenceRef] = Field(min_length=1)


class FinancialReportFact(_StrictModel):
    fiscal_year: int | None = None
    report_no: str | None = None
    auditor: str | None = None
    opinion: str | None = None
    completeness: str | None = None
    evidence: list[EvidenceRef] = Field(min_length=1)


class TechnicalParameterFact(_StrictModel):
    name: str = Field(min_length=1)
    requirement: str | None = None
    response: str | None = None
    evidence: list[EvidenceRef] = Field(min_length=1)


class MaterialExtractionResponse(_StrictModel):
    document_id: str = Field(min_length=1)
    company_name: str | None = None
    credit_code: str | None = None
    legal_representative: str | None = None
    identity_evidence: list[EvidenceRef] = Field(default_factory=list)
    certificates: list[CertificateFact] = Field(default_factory=list)
    projects: list[ProjectFact] = Field(default_factory=list)
    personnel: list[PersonnelFact] = Field(default_factory=list)
    financial_reports: list[FinancialReportFact] = Field(default_factory=list)
    technical_parameters: list[TechnicalParameterFact] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_identity_and_notes(self) -> MaterialExtractionResponse:
        if any(not note.strip() for note in self.notes):
            raise ValueError("notes must not contain blank values")
        if (
            self.company_name or self.credit_code or self.legal_representative
        ) and not self.identity_evidence:
            raise ValueError("identity fields require at least one identity_evidence reference")
        return self


class MatchDecision(_StrictModel):
    status: MatchStatus
    reasoning: str = Field(min_length=1)
    evidence: list[EvidenceRef] = Field(default_factory=list)

    @field_validator("reasoning")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reasoning must not be blank")
        return value
