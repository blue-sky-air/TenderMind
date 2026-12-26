from __future__ import annotations

from app.schemas.enums import MatchStatus, RuleResultStatus
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult, RuleResult
from app.services.analysis.matching import (
    detect_negated_elements,
    normalize_match_status,
)


def _evidence(doc_id: str, text: str) -> EvidenceRef:
    return EvidenceRef(
        document_id=doc_id,
        page_number=1,
        block_ids=[f"{doc_id}_b1"],
        source_text=text,
    )


def test_r008_regression_negation_not_treated_as_matched() -> None:
    requirement = "投标人须提供类似项目合同协议书和中标通知书"
    evidence_text = "本公司提供类似项目合同协议书一份，未附中标通知书。"
    findings = detect_negated_elements(requirement, evidence_text)
    assert findings
    assert any("未附中标通知书" in item for item in findings)
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.matched,
        reasoning="出现全部要点（合同协议书、中标通知书）",
        requirement_text=requirement,
        evidence=[_evidence("mat_004", evidence_text)],
        rule_results=[],
    )
    assert status == MatchStatus.partially_matched
    assert review is True
    assert "否定/缺失语境" in reasoning
    assert "未附中标通知书" in reasoning


def test_r013_regression_negated_configuration_section() -> None:
    requirement = "投标人须提供项目实施方案，包含进度计划和人员配置"
    evidence_text = "本方案节选未包含人员配置章节，仅提供进度计划。"
    findings = detect_negated_elements(requirement, evidence_text)
    assert findings
    assert any("未包含人员配置" in item for item in findings)
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.matched,
        reasoning="出现全部要点（进度计划、人员配置）",
        requirement_text=requirement,
        evidence=[_evidence("mat_007", evidence_text)],
        rule_results=[],
    )
    assert status == MatchStatus.partially_matched
    assert review is True
    assert "人员配置" in reasoning


def test_negation_guard_handles_general_cases_not_only_two_sentences() -> None:
    assert detect_negated_elements(
        "投标人须提供有效的社保缴纳证明",
        "材料袋中缺少社保缴纳证明文件。",
    )
    assert detect_negated_elements(
        "提供ISO9001质量管理体系认证证书",
        "现有证照不含ISO9001质量管理体系认证。",
    )
    # Positive negative-sounding requirement should not be flagged against its
    # own wording.
    assert (
        detect_negated_elements(
            "提供参加政府采购活动前3年内在经营活动中没有重大违法记录的声明函",
            "本公司出具没有重大违法记录的声明函。",
        )
        == []
    )


def test_failed_deterministic_rule_overrides_model_matched() -> None:
    failed_rule = RuleResult(
        rule_type="certificate_validity",
        result=RuleResultStatus.fail,
        reason="证书有效期至 2025-06-30，早于基准日期 2025-08-28，证书已过期",
        inputs={},
    )
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.matched,
        reasoning="模型认为证书满足要求",
        requirement_text="提供ISO27001认证证书",
        evidence=[_evidence("mat", "有效期至 2025-06-30")],
        rule_results=[failed_rule],
    )
    assert status == MatchStatus.expired
    assert review is True
    assert "确定性规则判定 expired" in reasoning


def test_empty_evidence_on_non_missing_status_downgrades_to_pending_review() -> None:
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.matched,
        reasoning="声称满足",
        requirement_text="提供营业执照",
        evidence=[],
        rule_results=[],
        rejected_citation_count=1,
    )
    assert status == MatchStatus.pending_review
    assert review is True
    assert "没有可回查的有效证据" in reasoning
    assert "已丢弃 1 条" in reasoning


def test_missing_with_evidence_is_contradictory_and_routed_to_review() -> None:
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.missing,
        reasoning="未找到",
        requirement_text="提供营业执照",
        evidence=[_evidence("mat", "营业执照副本")],
        rule_results=[],
    )
    assert status == MatchStatus.pending_review
    assert review is True
    assert "矛盾" in reasoning


def test_expired_without_failing_rule_downgrades_to_pending_review() -> None:
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.expired,
        reasoning="模型自报已过期",
        requirement_text="提供ISO27001认证证书",
        evidence=[_evidence("mat", "有效期至 2025-06-30")],
        rule_results=[],
    )
    assert status == MatchStatus.pending_review
    assert review is True
    assert "没有失败的证书有效期规则" in reasoning


def test_pending_review_requires_human_review_even_if_prior_flag_false() -> None:
    status, _, review = normalize_match_status(
        proposed_status=MatchStatus.partially_matched,
        reasoning="部分满足",
        requirement_text="提供营业执照和授权委托书",
        evidence=[_evidence("mat", "营业执照副本")],
        rule_results=[],
    )
    assert status == MatchStatus.partially_matched
    assert review is True


def test_table_source_warning_downgrades_matched_to_manual_review() -> None:
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.matched,
        reasoning="模型认为匹配",
        requirement_text="提供营业执照",
        evidence=[_evidence("mat", "营业执照副本")],
        rule_results=[],
        requirement_warnings=["table_block_requires_manual_review"],
    )
    assert status == MatchStatus.pending_review
    assert review is True
    assert "表格/版面 warning" in reasoning


def test_mismatch_on_counterparty_name_only_downgrades_to_pending_review() -> None:
    # Past-performance buyer differs from the current purchaser; the
    # requirement does not restrict the buyer, so this is role variance.
    status, reasoning, review = normalize_match_status(
        proposed_status=MatchStatus.mismatch,
        reasoning="证据采购人与要求不一致：证据采购人为演示媒体集团，要求采购人为河南广播电视台",
        requirement_text="投标人须提供类似项目业绩合同",
        evidence=[_evidence("mat_perf", "采购人 演示媒体集团（虚构）")],
        rule_results=[],
    )
    assert status == MatchStatus.pending_review
    assert review is True
    assert "未明示限定" in reasoning


def test_mismatch_on_contact_role_downgrades_and_explicit_restriction_keeps_mismatch() -> None:
    contact_status, contact_reasoning, contact_review = normalize_match_status(
        proposed_status=MatchStatus.mismatch,
        reasoning="联系人不一致：要求联系人为张老师，证据项目联系人为演示联系人",
        requirement_text="采购人信息 联系人：张老师",
        evidence=[_evidence("mat_perf", "项目联系人 演示联系人（虚构）")],
        rule_results=[],
    )
    assert contact_status == MatchStatus.pending_review
    assert contact_review is True
    assert "实体角色不同" in contact_reasoning

    # Explicitly restricted buyer: name difference really is non-responsiveness.
    restricted_status, _, restricted_review = normalize_match_status(
        proposed_status=MatchStatus.mismatch,
        reasoning="证据采购人为演示媒体集团，与采购人签订的合同要求不符",
        requirement_text="投标人须提供与采购人签订的类似项目业绩合同",
        evidence=[_evidence("mat_perf", "采购人 演示媒体集团（虚构）")],
        rule_results=[],
    )
    assert restricted_status == MatchStatus.mismatch
    assert restricted_review is True


def test_counterparty_guard_does_not_override_failed_deterministic_rule() -> None:
    failed_rule = RuleResult(
        rule_type="amount_threshold",
        result=RuleResultStatus.fail,
        reason="证据中合同金额合计 10 万元，低于要求阈值 100 万元",
        inputs={},
    )
    status, _, review = normalize_match_status(
        proposed_status=MatchStatus.mismatch,
        reasoning="采购人不一致且金额不达标",
        requirement_text="投标人须提供类似项目业绩合同，金额不低于100万元",
        evidence=[_evidence("mat_perf", "采购人 演示媒体集团 100000元")],
        rule_results=[failed_rule],
    )
    assert status == MatchStatus.mismatch
    assert review is True


def test_match_construction_contract_checked_with_schema() -> None:
    evidence = _evidence("mat", "营业执照副本")
    match = MatchResult(
        id="m1",
        requirement_id="r1",
        status=MatchStatus.matched,
        reasoning="ok",
        evidence=[evidence],
        rule_results=[],
        requires_human_review=False,
        provider="openai_compatible",
        model="test-model",
        prompt_version="match_evidence_v1",
        provider_run_id="run_1",
    )
    assert match.status == MatchStatus.matched


def test_filter_candidate_evidence_accepts_subset_of_expanded_candidate() -> None:
    from app.schemas.enums import DocumentRole, MaterialType
    from app.services.analysis.matching import filter_candidate_evidence
    from app.services.analysis.retrieval import RetrievedCandidate
    from tests.analysis.helpers import make_parsed_document

    parsed = make_parsed_document(
        "mat_expanded",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[[("b1", "营业执照副本"), ("b2", "登记机关 市场监督管理局")]],
    )
    candidate = RetrievedCandidate(
        document_id="mat_expanded",
        page_number=1,
        block_ids=["b1", "b2"],
        source_text="营业执照副本\n登记机关 市场监督管理局",
        score=1.0,
        material_type=MaterialType.business_license,
        matched_terms=["营业"],
        context_expanded=True,
        anchor_block_id="b1",
    )
    valid_ref = EvidenceRef(
        document_id="mat_expanded",
        page_number=1,
        block_ids=["b2"],
        source_text="登记机关 市场监督管理局",
    )
    filtered = filter_candidate_evidence(
        [valid_ref],
        candidates=[candidate],
        parsed_docs={"mat_expanded": parsed},
    )
    assert filtered.dropped_count == 0
    assert len(filtered.evidence) == 1

    wrong_text_ref = EvidenceRef(
        document_id="mat_expanded",
        page_number=1,
        block_ids=["b2"],
        source_text="不存在的原文",
    )
    filtered_wrong = filter_candidate_evidence(
        [wrong_text_ref],
        candidates=[candidate],
        parsed_docs={"mat_expanded": parsed},
    )
    assert filtered_wrong.dropped_count == 1
    assert filtered_wrong.evidence == []
