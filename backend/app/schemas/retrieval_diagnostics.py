"""Read-only production retrieval and citation diagnostics schemas.

These schemas intentionally contain only locators, counts, configuration
identity and bounded diagnostic values. They never store full query text,
candidate/passage text, OCR text, evidence excerpts or provider credentials.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RETRIEVAL_DIAGNOSTIC_SCHEMA_VERSION = "p2_retrieval_diagnostics_v1"
RETRIEVAL_ROUTES = ("retrieved", "submission_route")
CITATION_REJECTION_REASON_CODES = (
    "parse_verify_failed",
    "out_of_project",
    "not_in_candidates",
    "source_text_mismatch",
)


class CandidateDiagnostic(BaseModel):
    """Non-sensitive locator and score summary for one ranked candidate."""

    model_config = ConfigDict(extra="forbid")

    rank: int = Field(ge=1)
    document_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    block_ids: list[str] = Field(default_factory=list)
    anchor_block_id: str | None = None
    anchor_block_type: str | None = None
    material_type: str = Field(min_length=1)
    score: float
    score_components: dict[str, float] = Field(default_factory=dict)
    matched_terms: list[str] = Field(default_factory=list)
    channel_hits: list[str] = Field(default_factory=list)
    context_expanded: bool = False


class CitationRejection(BaseModel):
    """One rejected citation locator with a stable machine-readable reason."""

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    block_ids: list[str] = Field(default_factory=list)
    reason_code: Literal[
        "parse_verify_failed",
        "out_of_project",
        "not_in_candidates",
        "source_text_mismatch",
    ]
    candidate_rank: int | None = Field(default=None, ge=1)


class CitationDiagnostic(BaseModel):
    """Structured citation recheck counts for one affected match."""

    model_config = ConfigDict(extra="forbid")

    proposed_count: int = Field(ge=0)
    accepted_count: int = Field(ge=0)
    dropped_count: int = Field(ge=0)
    duplicate_ignored_count: int = Field(ge=0, default=0)
    reason_counts: dict[str, int] = Field(default_factory=dict)
    rejected: list[CitationRejection] = Field(default_factory=list)

    @field_validator("reason_counts")
    @classmethod
    def _check_reason_counts(cls, value: dict[str, int]) -> dict[str, int]:
        for code, count in value.items():
            if code not in CITATION_REJECTION_REASON_CODES:
                raise ValueError(f"unsupported citation rejection reason code: {code}")
            if count < 0:
                raise ValueError("citation rejection reason counts must be non-negative")
        return value

    @model_validator(mode="after")
    def _check_totals(self) -> CitationDiagnostic:
        if self.proposed_count != (
            self.accepted_count + self.dropped_count + self.duplicate_ignored_count
        ):
            raise ValueError(
                "proposed_count must equal accepted + dropped + duplicate_ignored"
            )
        if self.reason_counts and sum(self.reason_counts.values()) != self.dropped_count:
            raise ValueError("reason_counts must sum to dropped_count")
        if len(self.rejected) != self.dropped_count:
            raise ValueError("rejected locator count must equal dropped_count")
        return self


class RetrievalDiagnostic(BaseModel):
    """Persisted per-requirement retrieval diagnostic snapshot."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    analysis_job_id: str = Field(min_length=1)
    job_attempt: int = Field(ge=1)
    requirement_id: str = Field(min_length=1)
    match_id: str | None = None
    requirement_category: str
    requirement_mandatory: bool
    route: Literal["retrieved", "submission_route"]
    diagnostic_schema_version: str = RETRIEVAL_DIAGNOSTIC_SCHEMA_VERSION
    created_at: datetime

    config_version: str
    retrieval_policy_hash: str = Field(min_length=1)
    retrieval_config_hash: str = Field(min_length=1)
    implementation_sha256: str | None = None
    release_version: str | None = None
    top_k: int = Field(ge=0)
    min_score: float
    facts_summary_enabled: bool
    facts_version: str | None = None
    config_missing_fields: dict[str, str] = Field(default_factory=dict)

    latency_ms: int = Field(ge=0)
    trace: dict[str, Any] | None = None
    candidates: list[CandidateDiagnostic] = Field(default_factory=list)
    citation: CitationDiagnostic | None = None
