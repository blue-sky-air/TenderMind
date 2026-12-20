"""Pydantic schemas for EXP-04 (requirements, evidence, matching, rules).

All model / provider output passes through these schemas; arbitrary JSON is
never accepted silently. Extra fields are forbidden on model-facing schemas so
schema drift is surfaced instead of being swallowed.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Category(str, Enum):
    qualification = "qualification"
    business = "business"
    technical = "technical"
    scoring = "scoring"
    submission = "submission"


class MatchStatus(str, Enum):
    matched = "matched"
    missing = "missing"
    partially_matched = "partially_matched"
    mismatch = "mismatch"
    expired = "expired"
    pending_review = "pending_review"


class RuleType(str, Enum):
    certificate_validity = "certificate_validity"
    company_name_consistency = "company_name_consistency"
    amount_threshold = "amount_threshold"


class RuleVerdict(str, Enum):
    pass_ = "pass"
    fail = "fail"


# ---------------------------------------------------------------------------
# Model-facing extraction schema (strict; what an LLM must return)
# ---------------------------------------------------------------------------


class LLMRequirementOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    mandatory: bool
    page_number: int = Field(ge=1)
    source_text: str = Field(min_length=1)
    source_sentence: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_source_text_inside_sentence(self) -> "LLMRequirementOutput":
        if self.source_text not in self.source_sentence:
            raise ValueError("source_text must be a contiguous substring of source_sentence")
        return self


class LLMExtractionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirements: list[LLMRequirementOutput] = Field(min_length=1)


# ---------------------------------------------------------------------------
# Internal / output schemas
# ---------------------------------------------------------------------------


class Requirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(pattern=r"^R\d{3}$")
    document_id: str
    category: Category
    mandatory: bool
    page_number: int = Field(ge=1)
    source_text: str = Field(min_length=1)
    source_sentence: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_source_text_inside_sentence(self) -> "Requirement":
        if self.source_text not in self.source_sentence:
            raise ValueError("source_text must be a contiguous substring of source_sentence")
        return self


class EvidenceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    source_text: str = Field(min_length=1)


class RuleResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(pattern=r"^R\d{3}$")
    rule_type: RuleType
    inputs: dict[str, Any]
    result: RuleVerdict
    reason: str = Field(min_length=1)
    provider: Literal["deterministic_rule"] = "deterministic_rule"


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(pattern=r"^R\d{3}$")
    status: MatchStatus
    reasoning: str = Field(min_length=1)
    evidence: list[EvidenceRef] = Field(default_factory=list)
    rule_results: list[RuleResult] = Field(default_factory=list)
    requires_human_review: bool
    provider: str = Field(min_length=1)
    provider_detail: str | None = None
    retrieval: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _check_evidence_and_review_contract(self) -> "MatchResult":
        # Non-missing conclusions must cite evidence. pending_review is allowed
        # to have no evidence because it is explicitly routed to a human.
        if self.status not in (MatchStatus.missing, MatchStatus.pending_review):
            if not self.evidence:
                raise ValueError(
                    f"status={self.status.value} requires at least one evidence reference; "
                    "otherwise route to pending_review"
                )
        review_required = {
            MatchStatus.partially_matched,
            MatchStatus.mismatch,
            MatchStatus.expired,
            MatchStatus.pending_review,
        }
        if self.status in review_required and not self.requires_human_review:
            raise ValueError(
                f"status={self.status.value} must set requires_human_review=true"
            )
        for rule in self.rule_results:
            if rule.requirement_id != self.requirement_id:
                raise ValueError("rule_result.requirement_id must equal match.requirement_id")
        return self


class RequirementBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    provider: str
    provider_detail: str | None = None
    prompt_version: str
    requirements: list[Requirement]


class MatchBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    provider: str
    provider_detail: str | None = None
    base_date: str
    matches: list[MatchResult]
