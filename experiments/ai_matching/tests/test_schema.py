from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.schemas import (
    EvidenceRef,
    LLMRequirementOutput,
    MatchResult,
    MatchStatus,
    Requirement,
    RuleResult,
    RuleType,
    RuleVerdict,
)


def _requirement(**overrides) -> dict:
    base = {
        "requirement_id": "R001",
        "document_id": "doc_1",
        "category": "qualification",
        "mandatory": True,
        "page_number": 1,
        "source_text": "须提供营业执照",
        "source_sentence": "投标人须提供营业执照。",
    }
    base.update(overrides)
    return base


def test_valid_requirement_accepts_substring_source_text():
    req = Requirement(**_requirement())
    assert req.category.value == "qualification"
    assert req.page_number == 1


def test_requirement_rejects_source_text_not_in_sentence():
    with pytest.raises(ValidationError, match="contiguous substring"):
        Requirement(**_requirement(source_text="模型补写的原文"))


def test_requirement_rejects_page_zero_and_bad_category():
    with pytest.raises(ValidationError):
        Requirement(**_requirement(page_number=0))
    with pytest.raises(ValidationError):
        Requirement(**_requirement(category="other"))


def test_llm_requirement_output_forbids_extra_fields():
    with pytest.raises(ValidationError):
        LLMRequirementOutput(
            category="qualification",
            mandatory=True,
            page_number=1,
            source_text="须提供营业执照",
            source_sentence="投标人须提供营业执照。",
            hallucinated_note="extra",
        )


def test_match_result_rejects_non_missing_without_evidence():
    with pytest.raises(ValidationError, match="requires at least one evidence"):
        MatchResult(
            requirement_id="R001",
            status=MatchStatus.matched,
            reasoning="没有证据的结论",
            evidence=[],
            rule_results=[],
            requires_human_review=False,
            provider="mock",
        )


def test_match_result_requires_review_flag_for_risky_statuses():
    evidence = [EvidenceRef(document_id="m1", page_number=1, source_text="原文")]
    with pytest.raises(ValidationError, match="requires_human_review=true"):
        MatchResult(
            requirement_id="R001",
            status=MatchStatus.mismatch,
            reasoning="冲突",
            evidence=evidence,
            rule_results=[],
            requires_human_review=False,
            provider="mock",
        )


def test_pending_review_and_missing_may_have_empty_evidence():
    pending = MatchResult(
        requirement_id="R015",
        status=MatchStatus.pending_review,
        reasoning="提交类要求转人工",
        evidence=[],
        rule_results=[],
        requires_human_review=True,
        provider="mock",
    )
    missing = MatchResult(
        requirement_id="R006",
        status=MatchStatus.missing,
        reasoning="当前材料未找到证据",
        evidence=[],
        rule_results=[],
        requires_human_review=False,
        provider="mock",
    )
    assert pending.status is MatchStatus.pending_review
    assert missing.status is MatchStatus.missing


def test_rule_result_requires_reason_and_valid_verdict():
    with pytest.raises(ValidationError):
        RuleResult(
            requirement_id="R001",
            rule_type=RuleType.certificate_validity,
            inputs={},
            result=RuleVerdict.pass_,
            reason="",
        )
    with pytest.raises(ValidationError):
        RuleResult(
            requirement_id="R001",
            rule_type=RuleType.certificate_validity,
            inputs={},
            result="unknown",  # type: ignore[arg-type]
            reason="x",
        )


def test_rule_result_requirement_id_must_match_match_result():
    evidence = [EvidenceRef(document_id="m1", page_number=1, source_text="原文")]
    rule = RuleResult(
        requirement_id="R002",
        rule_type=RuleType.amount_threshold,
        inputs={"threshold_wan": 100},
        result=RuleVerdict.fail,
        reason="低于阈值",
    )
    with pytest.raises(ValidationError, match="requirement_id must equal"):
        MatchResult(
            requirement_id="R001",
            status=MatchStatus.mismatch,
            reasoning="冲突",
            evidence=evidence,
            rule_results=[rule],
            requires_human_review=True,
            provider="mock",
        )
