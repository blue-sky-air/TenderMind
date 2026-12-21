from __future__ import annotations

from datetime import date

import pytest

from app.core.policy import ExternalProcessingDenied
from app.ports import AnalysisInput
from app.providers.llm.provider import OpenAICompatibleProvider
from app.schemas.enums import DocumentRole, MaterialType
from app.services.analysis.engine import AnalysisEngine
from tests.analysis.helpers import (
    TransportScript,
    make_document,
    make_parsed_document,
    make_project,
    make_settings,
)


def _tender_and_material():
    tender = make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[[("t1", "1. 投标人须提供有效的营业执照副本扫描件。")]],
    )
    material = make_parsed_document(
        "mat_1",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[[("m1", "名称 示例科技有限公司\n统一社会信用代码 DEMO-001")]],
    )
    return tender, material


def _request(tender, material):
    return AnalysisInput(
        project=make_project(),
        tender=tender,
        enterprise_materials=[material],
        base_date=date(2025, 8, 28),
    )


def test_engine_unauthorized_tender_makes_zero_network_calls() -> None:
    tender, material = _tender_and_material()
    transport = TransportScript(
        {
            "select_requirement_candidates_v1": lambda payload: {"block_ids": ["t1"]},
            "extract_requirements_v1": lambda payload: {"requirements": []},
            "extract_material_facts_v2": lambda payload: {"document_id": "mat_1"},
            "match_evidence_v1": lambda payload: {
                "status": "missing",
                "reasoning": "no",
                "evidence": [],
            },
        }
    )
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    engine = AnalysisEngine(
        provider,
        document_policies={
            "tender_1": make_document("tender_1", allowed=False),
            "mat_1": make_document(
                "mat_1",
                role=DocumentRole.enterprise_material,
                material_type=MaterialType.business_license,
                allowed=True,
            ),
        },
    )
    with pytest.raises(ExternalProcessingDenied):
        engine.analyze(_request(tender, material))
    assert transport.call_count == 0


def test_engine_unauthorized_material_stops_before_tender_extraction_calls() -> None:
    tender, material = _tender_and_material()
    transport = TransportScript({})
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    engine = AnalysisEngine(
        provider,
        document_policies={
            "tender_1": make_document("tender_1", allowed=True),
            "mat_1": make_document(
                "mat_1",
                role=DocumentRole.enterprise_material,
                material_type=MaterialType.business_license,
                allowed=False,
            ),
        },
    )
    with pytest.raises(ExternalProcessingDenied):
        engine.analyze(_request(tender, material))
    assert transport.call_count == 0


def test_engine_missing_policy_fails_closed_with_zero_network_calls() -> None:
    tender, material = _tender_and_material()
    transport = TransportScript({})
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    engine = AnalysisEngine(
        provider,
        document_policies={"tender_1": make_document("tender_1", allowed=True)},
    )
    with pytest.raises(ExternalProcessingDenied):
        engine.analyze(_request(tender, material))
    assert transport.call_count == 0


def test_matching_stage_rechecks_policy_for_material_candidates() -> None:
    """Even if a policy map were mutated after preflight, provider gate blocks."""

    tender, material = _tender_and_material()
    tender_doc = make_document("tender_1", allowed=True)
    material_doc = make_document(
        "mat_1",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        allowed=False,
    )
    engine = AnalysisEngine(
        OpenAICompatibleProvider(make_settings(), transport=TransportScript({})),
        document_policies={"tender_1": tender_doc, "mat_1": material_doc},
    )
    with pytest.raises(ExternalProcessingDenied):
        engine._policy_for("mat_1")
