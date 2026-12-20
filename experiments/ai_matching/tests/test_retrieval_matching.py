from __future__ import annotations

from src.extract import build_requirements, extract_outputs
from src.match import (
    build_material_index,
    enforce_evidence_grounding,
    match_requirements,
)
from src.retrieve import tokenize_requirement
from src.schemas import EvidenceRef, MatchResult, MatchStatus, Requirement


def run_mock(tender, materials, base_date="2026-12-20"):
    requirements = build_requirements(tender, extract_outputs(tender))
    return requirements, match_requirements(requirements, materials, base_date)


def test_lexical_recall_selects_expected_pages(tender, materials):
    requirements, matches = run_mock(tender, materials)
    by_id = {m.requirement_id: m for m in matches}
    expected_pages = {
        "R001": ("material_001", 1),
        "R003": ("material_002", 1),
        "R005": ("material_005", 1),
        "R007": ("material_006", 1),
        "R008": ("material_004", 2),
        "R009": ("material_004", 1),
        "R010": ("material_004", 1),
        "R011": ("material_007", 2),
        "R013": ("material_007", 1),
    }
    for req_id, (doc_id, page) in expected_pages.items():
        evidence = by_id[req_id].evidence
        assert evidence, req_id
        assert (evidence[0].document_id, evidence[0].page_number) == (doc_id, page)


def test_empty_retrieval_yields_missing_with_cautious_wording(tender, materials):
    requirements, matches = run_mock(tender, materials)
    by_id = {m.requirement_id: m for m in matches}
    for req_id in ("R006", "R017"):
        match = by_id[req_id]
        assert match.status is MatchStatus.missing
        assert match.evidence == []
        assert match.requires_human_review is False
        assert "不代表企业实际不具备" in match.reasoning


def test_retrieval_returns_nothing_for_unknown_requirement(materials):
    from src.retrieve import build_material_pages, retrieve

    req = Requirement(
        requirement_id="R099",
        document_id="doc",
        category="qualification",
        mandatory=True,
        page_number=1,
        source_text="完全不存在的火星执照要求",
        source_sentence="完全不存在的火星执照要求。",
    )
    assert tokenize_requirement(req.source_text) == []
    assert retrieve(req, build_material_pages(materials)) == []


def test_all_outputs_carry_mock_provider_marker(tender, materials):
    _, matches = run_mock(tender, materials)
    assert all(m.provider == "mock" for m in matches)
    assert all(m.provider_detail == "deterministic_heuristic_mock" for m in matches)


def test_submission_requirements_route_to_pending_review(tender, materials):
    _, matches = run_mock(tender, materials)
    by_id = {m.requirement_id: m for m in matches}
    for req_id in ("R015", "R016"):
        assert by_id[req_id].status is MatchStatus.pending_review
        assert by_id[req_id].requires_human_review is True
        assert by_id[req_id].evidence == []


def test_rules_drive_expired_mismatch_and_partial_facet_statuses(tender, materials):
    _, matches = run_mock(tender, materials)
    by_id = {m.requirement_id: m for m in matches}
    assert by_id["R003"].status is MatchStatus.expired
    assert any(
        r.rule_type.value == "certificate_validity" and r.result.value == "fail"
        for r in by_id["R003"].rule_results
    )
    assert by_id["R007"].status is MatchStatus.mismatch
    assert any(
        r.rule_type.value == "company_name_consistency" and r.result.value == "fail"
        for r in by_id["R007"].rule_results
    )
    assert by_id["R010"].status is MatchStatus.mismatch
    assert any(
        r.rule_type.value == "amount_threshold" and r.result.value == "fail"
        for r in by_id["R010"].rule_results
    )
    # Known negation blind spot: mock says matched, golden expects partial.
    assert by_id["R008"].status is MatchStatus.matched
    assert by_id["R013"].status is MatchStatus.matched


def test_every_non_missing_conclusion_cites_grounded_evidence(tender, materials):
    _, matches = run_mock(tender, materials)
    index = build_material_index(materials)
    for match in matches:
        if match.status not in (MatchStatus.missing, MatchStatus.pending_review):
            assert match.evidence
            for ref in match.evidence:
                page_text = index[(ref.document_id, ref.page_number)]
                assert ref.source_text in page_text
        if match.status in (
            MatchStatus.mismatch,
            MatchStatus.expired,
            MatchStatus.partially_matched,
            MatchStatus.pending_review,
        ):
            assert match.requires_human_review is True


def test_truth_table_for_derive_status_partial_facets():
    from src.match import derive_status

    status, reason, review = derive_status([], ["进度计划", "人员配置"], "仅包含进度计划")
    assert status is MatchStatus.partially_matched
    assert review is True
    assert "未出现：人员配置" in reason

    status, _, review = derive_status([], ["进度计划", "人员配置"], "包含进度计划和人员配置")
    assert status is MatchStatus.matched
    assert review is False


def test_ungrounded_or_forged_evidence_is_dropped_and_routed_to_review(materials):
    index = build_material_index(materials)
    forged = MatchResult(
        requirement_id="R001",
        status=MatchStatus.matched,
        reasoning="引用了模型编造的原文",
        evidence=[
            EvidenceRef(
                document_id="material_001",
                page_number=1,
                source_text="营业执照编号：FORGED-999",
            )
        ],
        rule_results=[],
        requires_human_review=False,
        provider="mock",
    )
    fixed = enforce_evidence_grounding(forged, index)
    assert fixed.status is MatchStatus.pending_review
    assert fixed.evidence == []
    assert fixed.requires_human_review is True
    assert "转人工复核" in fixed.reasoning

    wrong_page = MatchResult(
        requirement_id="R001",
        status=MatchStatus.matched,
        reasoning="页码错误",
        evidence=[
            EvidenceRef(
                document_id="material_001",
                page_number=9,
                source_text="名称：华信智联科技有限公司",
            )
        ],
        rule_results=[],
        requires_human_review=False,
        provider="mock",
    )
    fixed_wrong_page = enforce_evidence_grounding(wrong_page, index)
    assert fixed_wrong_page.status is MatchStatus.pending_review
    assert fixed_wrong_page.evidence == []
