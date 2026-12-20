"""Matching and deterministic rule result contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.enums import MatchStatus, ReviewStatus, RuleResultStatus
from app.schemas.evidence import EvidenceRef


class RuleResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_type: str = Field(min_length=1)
    result: RuleResultStatus
    reason: str = Field(min_length=1)
    inputs: dict[str, Any] = Field(default_factory=dict)
    provider: str = Field(default="deterministic_rule", min_length=1)

    @field_validator("rule_type", "reason", "provider")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    requirement_id: str = Field(min_length=1)
    status: MatchStatus
    reasoning: str = Field(min_length=1)
    evidence: list[EvidenceRef] = Field(default_factory=list)
    rule_results: list[RuleResult] = Field(default_factory=list)
    requires_human_review: bool
    review_status: ReviewStatus = ReviewStatus.unreviewed
    review_note: str | None = None
    reviewed_at: datetime | None = None
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    provider_run_id: str = Field(min_length=1)

    @field_validator("reasoning", "provider", "model", "prompt_version", "provider_run_id")
    @classmethod
    def _check_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value

    @model_validator(mode="after")
    def _check_evidence_and_rule_contract(self) -> MatchResult:
        if self.status == MatchStatus.missing and self.evidence:
            raise ValueError("missing match must not cite material evidence")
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
            raise ValueError(f"status={self.status.value} must set requires_human_review=true")

        failed_rules = [r for r in self.rule_results if r.result == RuleResultStatus.fail]
        if failed_rules and self.status == MatchStatus.matched:
            raise ValueError("matched status is inconsistent with failing rule_results")
        if failed_rules and not self.requires_human_review:
            raise ValueError("failing rule_results require requires_human_review=true")
        if self.status == MatchStatus.expired and not failed_rules:
            raise ValueError(
                "expired status requires at least one failing deterministic rule_result"
            )
        if self.status == MatchStatus.matched and any(
            r.result != RuleResultStatus.pass_ for r in self.rule_results
        ):
            raise ValueError("matched status requires all rule_results to pass")
        return self
