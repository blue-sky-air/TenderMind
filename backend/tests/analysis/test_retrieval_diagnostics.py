"""Targeted unit tests for production retrieval diagnostics (Task H)."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date

from app.ports import AnalysisInput
from app.providers.llm.provider import OpenAICompatibleProvider
from app.schemas.enums import DocumentRole, MaterialType
from app.schemas.evidence import EvidenceRef
from app.services.analysis.engine import AnalysisEngine
from app.services.analysis.matching import filter_candidate_evidence
from app.services.analysis.retrieval import (
    PRODUCTION_RETRIEVAL_CONFIG,
    RetrievalConfig,
    RetrievedCandidate,
)
from app.services.analysis.retrieval_diagnostics import build_retrieval_config_identity
from tests.analysis.helpers import (
    TransportScript,
    make_document,
    make_parsed_document,
    make_project,
    make_settings,
)


def _diagnostic_fixtures():
    tender = make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[
            [
                (
                    "t1",
                    "1. 投标人须提供有效的营业执照副本扫描件 QUERY-RAW-MARKER-9f3。",
                ),
                ("t2", "2. 投标文件只能有一个方案投标。"),
                ("t3", "3. 投标人须提供ISO45001职业健康安全管理体系认证证书。"),
            ]
        ],
    )
    license_doc = make_parsed_document(
        "syn_001",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[
            [
                (
                    "m1",
                    "营业执照（副本） 名称 星澜智算科技（演示）有限公司 "
                    "统一社会信用代码 SYNTHETIC-DEMO-910001 PASSAGE-RAW-MARKER-7c1",
                )
            ]
        ],
    )
    unrelated_doc = make_parsed_document(
        "syn_002",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.financial_document,
        pages=[[("f1", "财务审计报告 营业收入数据")]],
    )
    return tender, [license_doc, unrelated_doc]


def _policies() -> dict:
    return {
        "tender_1": make_document("tender_1", allowed=True),
        "syn_001": make_document(
            "syn_001",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.business_license,
            allowed=True,
        ),
        "syn_002": make_document(
            "syn_002",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.financial_document,
            allowed=True,
        ),
    }


def _handlers(calls: dict[str, int]):
    def select(payload: dict) -> dict:
        calls["select"] = calls.get("select", 0) + 1
        return {"block_ids": ["t1", "t2", "t3"]}

    def extract(payload: dict) -> dict:
        calls["extract"] = calls.get("extract", 0) + 1
        return {
            "requirements": [
                {
                    "name": "营业执照副本",
                    "description": "提供有效的营业执照副本扫描件",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t1"],
                    "source_text": (
                        "1. 投标人须提供有效的营业执照副本扫描件 QUERY-RAW-MARKER-9f3。"
                    ),
                },
                {
                    "name": "单一方案投标",
                    "description": "投标文件只能有一个方案投标",
                    "category": "submission",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t2"],
                    "source_text": "2. 投标文件只能有一个方案投标。",
                },
                {
                    "name": "ISO45001认证",
                    "description": "提供ISO45001职业健康安全管理体系认证证书",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t3"],
                    "source_text": "3. 投标人须提供ISO45001职业健康安全管理体系认证证书。",
                },
            ]
        }

    def material(payload: dict) -> dict:
        calls["material"] = calls.get("material", 0) + 1
        doc_id = payload["document_id"]
        if doc_id == "syn_001":
            return {
                "document_id": "syn_001",
                "company_name": "星澜智算科技（演示）有限公司",
                "credit_code": "SYNTHETIC-DEMO-910001",
                "identity_evidence": [
                    {
                        "document_id": "syn_001",
                        "page_number": 1,
                        "block_ids": ["m1"],
                        "source_text": "名称 星澜智算科技（演示）有限公司",
                    }
                ],
            }
        return {"document_id": doc_id, "notes": ["无相关事实"]}

    def match(payload: dict) -> dict:
        calls["match"] = calls.get("match", 0) + 1
        assert payload["requirement"]["name"] == "营业执照副本"
        return {
            "status": "matched",
            "reasoning": "营业执照副本包含名称与统一社会信用代码",
            "evidence": [
                {
                    "document_id": "syn_001",
                    "page_number": 1,
                    "block_ids": ["m1"],
                    "source_text": "营业执照（副本） 名称 星澜智算科技（演示）有限公司",
                },
                {
                    "document_id": "syn_001",
                    "page_number": 1,
                    "block_ids": ["m1"],
                    "source_text": "营业执照（副本） 名称 星澜智算科技（演示）有限公司",
                },
                {
                    "document_id": "syn_001",
                    "page_number": 1,
                    "block_ids": ["ghost"],
                    "source_text": "不存在的块",
                },
                {
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t1"],
                    "source_text": "1. 投标人须提供有效的营业执照副本扫描件 QUERY-RAW-MARKER-9f3。",
                },
                {
                    "document_id": "syn_002",
                    "page_number": 1,
                    "block_ids": ["f1"],
                    "source_text": "财务审计报告 营业收入数据",
                },
            ],
        }

    return {
        "select_requirement_candidates_v1": select,
        "extract_requirements_v1": extract,
        "extract_material_facts_v2": material,
        "match_evidence_v1": match,
    }


def test_engine_records_per_requirement_trace_config_and_citation_without_raw_text() -> None:
    tender, materials = _diagnostic_fixtures()
    calls: dict[str, int] = {}
    provider = OpenAICompatibleProvider(
        make_settings(), transport=TransportScript(_handlers(calls))
    )
    engine = AnalysisEngine(provider, document_policies=_policies())
    request = AnalysisInput(
        project=make_project("proj_1"),
        tender=tender,
        enterprise_materials=materials,
        base_date=date(2025, 8, 28),
    )
    result, diagnostics = engine.analyze_with_diagnostics(request)

    assert len(diagnostics.retrieval_diagnostics) == len(result.requirements) == 3
    by_name = {item.name: item for item in result.requirements}
    match_by_req = {match.requirement_id: match for match in result.matches}
    records_by_req = {
        record.requirement_id: record for record in diagnostics.retrieval_diagnostics
    }
    assert set(records_by_req) == {req.id for req in result.requirements}

    license_record = records_by_req[by_name["营业执照副本"].id]
    assert license_record.route == "retrieved"
    assert license_record.match_id == match_by_req[license_record.requirement_id].id
    assert license_record.requirement_category == "qualification"
    assert license_record.requirement_mandatory is True
    assert license_record.trace is not None
    assert license_record.trace["returned"] == len(license_record.candidates)
    assert license_record.trace["total_blocks"] == 2
    assert license_record.trace["config_hash"] == PRODUCTION_RETRIEVAL_CONFIG.config_hash
    assert license_record.latency_ms >= 0
    assert license_record.candidates
    assert license_record.candidates[0]["rank"] == 1
    assert license_record.candidates[0]["document_id"] == "syn_001"
    assert license_record.candidates[0]["page_number"] == 1
    assert license_record.candidates[0]["block_ids"]
    assert "score_components" in license_record.candidates[0]
    assert "context_expanded" in license_record.candidates[0]
    assert "anchor_block_type" in license_record.candidates[0]
    assert "source_text" not in license_record.candidates[0]

    identity = license_record.config
    assert identity.config_version == "scheme_a_v1"
    assert identity.retrieval_policy_hash == PRODUCTION_RETRIEVAL_CONFIG.config_hash
    assert identity.retrieval_policy_hash != identity.retrieval_config_hash
    assert len(identity.retrieval_config_hash) == 64
    assert identity.implementation_sha256 is not None
    assert len(identity.implementation_sha256) == 64
    assert identity.release_version is None
    assert identity.missing_fields["release_version"] == "release_version_not_configured"
    assert identity.top_k == 6
    assert identity.min_score == 0.05
    assert identity.facts_summary_enabled is True
    assert identity.facts_version == "extract_material_facts_v2"

    citation = license_record.citation
    assert citation is not None
    assert citation["proposed_count"] == 5
    assert citation["accepted_count"] == 1
    assert citation["dropped_count"] == 3
    assert citation["duplicate_ignored_count"] == 1
    assert citation["reason_counts"] == {
        "parse_verify_failed": 1,
        "out_of_project": 1,
        "not_in_candidates": 1,
        "source_text_mismatch": 0,
    }
    assert len(citation["rejected"]) == 3
    assert all("source_text" not in item for item in citation["rejected"])
    assert {
        item["reason_code"] for item in citation["rejected"]
    } == {"parse_verify_failed", "out_of_project", "not_in_candidates"}

    submission_record = records_by_req[by_name["单一方案投标"].id]
    assert submission_record.route == "submission_route"
    assert submission_record.trace is None
    assert submission_record.candidates == []
    assert submission_record.citation is None
    assert submission_record.match_id == match_by_req[submission_record.requirement_id].id

    no_candidate_record = records_by_req[by_name["ISO45001认证"].id]
    assert no_candidate_record.route == "retrieved"
    assert no_candidate_record.trace is not None
    assert no_candidate_record.trace["returned"] == 0
    assert no_candidate_record.candidates == []
    assert no_candidate_record.citation is None

    serialized = json.dumps(
        [
            {
                **asdict(record.config),
                "requirement_id": record.requirement_id,
                "match_id": record.match_id,
                "route": record.route,
                "trace": record.trace,
                "candidates": record.candidates,
                "citation": record.citation,
            }
            for record in diagnostics.retrieval_diagnostics
        ],
        ensure_ascii=False,
    )
    assert "QUERY-RAW-MARKER-9f3" not in serialized
    assert "PASSAGE-RAW-MARKER-7c1" not in serialized
    assert "营业执照（副本） 名称 星澜智算科技（演示）有限公司" not in serialized
    assert "sk-test-secret-value" not in serialized
    assert '"source_text":' not in serialized


def test_filter_candidate_evidence_structured_rejection_reasons_and_duplicate_counts() -> None:
    parsed = make_parsed_document(
        "mat_expanded",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[[("b1", "营业执照副本"), ("b2", "登记机关 市场监督管理局")]],
    )
    other_parsed = make_parsed_document(
        "mat_other",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[[("o1", "其他材料")]],
    )
    # A candidate whose locator matches b1 but whose source_text is intentionally
    # shorter than the verified parsed block to exercise source_text_mismatch.
    candidate = RetrievedCandidate(
        document_id="mat_expanded",
        page_number=1,
        block_ids=["b1"],
        source_text="简短候选文本",
        score=1.0,
        material_type=MaterialType.business_license,
        matched_terms=[],
    )

    def ref(doc_id: str, block_id: str, text: str) -> EvidenceRef:
        return EvidenceRef(
            document_id=doc_id,
            page_number=1,
            block_ids=[block_id],
            source_text=text,
        )

    events = [
        ref("mat_expanded", "ghost", "不存在"),
        ref("mat_other", "o1", "其他材料"),
        ref("mat_expanded", "b2", "登记机关 市场监督管理局"),
        ref("mat_expanded", "b1", "营业执照副本"),
    ]
    filtered = filter_candidate_evidence(
        events,
        candidates=[candidate],
        parsed_docs={"mat_expanded": parsed, "mat_other": other_parsed},
        allowed_document_ids={"mat_expanded"},
    )
    assert filtered.proposed_count == 4
    assert filtered.duplicate_ignored_count == 0
    assert len(filtered.evidence) == 0
    assert filtered.dropped_count == 4
    assert filtered.reason_counts == {
        "parse_verify_failed": 1,
        "out_of_project": 1,
        "not_in_candidates": 1,
        "source_text_mismatch": 1,
    }
    assert sum(filtered.reason_counts.values()) == filtered.dropped_count
    assert [event.reason_code for event in filtered.rejection_events] == [
        "parse_verify_failed",
        "out_of_project",
        "not_in_candidates",
        "source_text_mismatch",
    ]

    # Use a valid candidate/source pair to verify accepted + duplicate totals.
    good_candidate = RetrievedCandidate(
        document_id="mat_expanded",
        page_number=1,
        block_ids=["b1", "b2"],
        source_text="营业执照副本\n登记机关 市场监督管理局",
        score=1.0,
        material_type=MaterialType.business_license,
        matched_terms=[],
    )
    good = ref("mat_expanded", "b1", "营业执照副本")
    from_other_doc = ref("mat_other", "o1", "其他材料")
    filtered_good = filter_candidate_evidence(
        [good, good, from_other_doc],
        candidates=[good_candidate],
        parsed_docs={"mat_expanded": parsed, "mat_other": other_parsed},
        allowed_document_ids={"mat_expanded", "mat_other"},
    )
    assert filtered_good.proposed_count == 3
    assert len(filtered_good.evidence) == 1
    assert filtered_good.duplicate_ignored_count == 1
    assert filtered_good.dropped_count == 1
    assert filtered_good.reason_counts["not_in_candidates"] == 1


def test_filter_candidate_evidence_not_in_candidates_and_source_text_mismatch() -> None:
    parsed = make_parsed_document(
        "mat_1",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[[("b1", "营业执照副本"), ("b2", "登记机关 市场监督管理局")]],
    )
    candidate = RetrievedCandidate(
        document_id="mat_1",
        page_number=1,
        block_ids=["b1"],
        source_text="营业执照副本",
        score=1.0,
        material_type=MaterialType.business_license,
        matched_terms=[],
    )
    not_in_candidate = EvidenceRef(
        document_id="mat_1",
        page_number=1,
        block_ids=["b2"],
        source_text="登记机关 市场监督管理局",
    )
    filtered_not = filter_candidate_evidence(
        [not_in_candidate],
        candidates=[candidate],
        parsed_docs={"mat_1": parsed},
        allowed_document_ids={"mat_1"},
    )
    assert filtered_not.dropped_count == 1
    assert filtered_not.reason_counts["not_in_candidates"] == 1
    assert filtered_not.rejection_events[0].reason_code == "not_in_candidates"
    assert filtered_not.rejection_events[0].document_id == "mat_1"
    assert filtered_not.rejection_events[0].page_number == 1
    assert filtered_not.rejection_events[0].block_ids == ["b2"]

    mismatch_candidate = RetrievedCandidate(
        document_id="mat_1",
        page_number=1,
        block_ids=["b1"],
        source_text="其他候选文本",
        score=1.0,
        material_type=MaterialType.business_license,
        matched_terms=[],
    )
    mismatch_ref = EvidenceRef(
        document_id="mat_1",
        page_number=1,
        block_ids=["b1"],
        source_text="营业执照副本",
    )
    filtered_mismatch = filter_candidate_evidence(
        [mismatch_ref],
        candidates=[mismatch_candidate],
        parsed_docs={"mat_1": parsed},
        allowed_document_ids={"mat_1"},
    )
    assert filtered_mismatch.dropped_count == 1
    assert filtered_mismatch.reason_counts["source_text_mismatch"] == 1
    event = filtered_mismatch.rejection_events[0]
    assert event.reason_code == "source_text_mismatch"
    assert event.candidate_rank == 1
    assert not hasattr(event, "source_text")


def test_retrieval_config_identity_separates_policy_config_and_cohorts(tmp_path) -> None:
    base = build_retrieval_config_identity(
        PRODUCTION_RETRIEVAL_CONFIG,
        top_k=6,
        min_score=0.05,
        facts_summary_enabled=True,
        facts_version="extract_material_facts_v2",
    )
    same = build_retrieval_config_identity(
        PRODUCTION_RETRIEVAL_CONFIG,
        top_k=6,
        min_score=0.05,
        facts_summary_enabled=True,
        facts_version="extract_material_facts_v2",
    )
    assert base.retrieval_config_hash == same.retrieval_config_hash
    assert base.retrieval_policy_hash == same.retrieval_policy_hash

    changed_top_k = build_retrieval_config_identity(
        PRODUCTION_RETRIEVAL_CONFIG,
        top_k=4,
        min_score=0.05,
        facts_summary_enabled=True,
        facts_version="extract_material_facts_v2",
    )
    assert changed_top_k.retrieval_policy_hash == base.retrieval_policy_hash
    assert changed_top_k.retrieval_config_hash != base.retrieval_config_hash

    changed_min_score = build_retrieval_config_identity(
        PRODUCTION_RETRIEVAL_CONFIG,
        top_k=6,
        min_score=0.1,
        facts_summary_enabled=True,
        facts_version="extract_material_facts_v2",
    )
    assert changed_min_score.retrieval_policy_hash == base.retrieval_policy_hash
    assert changed_min_score.retrieval_config_hash != base.retrieval_config_hash

    changed_facts = build_retrieval_config_identity(
        PRODUCTION_RETRIEVAL_CONFIG,
        top_k=6,
        min_score=0.05,
        facts_summary_enabled=False,
        facts_version="extract_material_facts_v2",
    )
    assert changed_facts.retrieval_policy_hash == base.retrieval_policy_hash
    assert changed_facts.retrieval_config_hash != base.retrieval_config_hash
    assert changed_facts.facts_summary_enabled is False
    assert changed_facts.facts_version is None

    changed_forbidden = RetrievalConfig.scheme_a_v1()
    changed_policy_config = RetrievalConfig(
        **{**changed_forbidden.to_dict(), "strong_term_policy": "soft"}
    )
    changed_policy = build_retrieval_config_identity(
        changed_policy_config,
        top_k=6,
        min_score=0.05,
        facts_summary_enabled=True,
        facts_version="extract_material_facts_v2",
    )
    assert changed_policy.retrieval_policy_hash != base.retrieval_policy_hash
    assert changed_policy.retrieval_config_hash != base.retrieval_config_hash

    fake_impl = tmp_path / "retrieval.py"
    fake_impl.write_text("# different implementation\n", encoding="utf-8")
    changed_impl = build_retrieval_config_identity(
        PRODUCTION_RETRIEVAL_CONFIG,
        top_k=6,
        min_score=0.05,
        facts_summary_enabled=True,
        facts_version="extract_material_facts_v2",
        implementation_path=fake_impl,
    )
    assert changed_impl.implementation_sha256 != base.implementation_sha256
    assert changed_impl.retrieval_policy_hash == base.retrieval_policy_hash
    assert changed_impl.retrieval_config_hash != base.retrieval_config_hash
