from __future__ import annotations

from datetime import date

from app.ports import AnalysisInput
from app.providers.llm.provider import OpenAICompatibleProvider
from app.schemas.enums import DocumentRole, RequirementCategory
from app.schemas.parsing import WarningItem
from app.schemas.validation import verify_evidence_ref
from app.services.analysis.engine import AnalysisEngine
from tests.analysis.helpers import (
    TransportScript,
    make_document,
    make_parsed_document,
    make_project,
    make_settings,
)


def _requirement_tender():
    return make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[
            [
                ("b1", "第一章 投标人资格要求"),
                (
                    "b2",
                    "1. 投标人须提供有效的营业执照副本扫描件，并提供法定代表人授权委托书。",
                ),
                (
                    "b3",
                    "2. 评分项：提供ISO 9001质量管理体系认证证书的得2分。",
                ),
                ("b4", "投标人须提交近三个月社保缴纳证明。"),
            ],
            [("b5", "投标文件须在截止时间前加密上传。")],
        ],
        block_types={"b1": "heading"},
        table_blocks={"b3"},
        block_warnings={
            "b3": [
                WarningItem(
                    code="table_extraction_uncertain",
                    message="表格单元格边界不确定",
                    page_number=1,
                    block_ids=["b3"],
                )
            ]
        },
    )


def test_two_stage_extraction_validates_citations_splits_compounds_and_scoring() -> None:
    tender = _requirement_tender()
    selection_calls: list[dict] = []
    extraction_calls: list[dict] = []

    def select(payload: dict) -> dict:
        selection_calls.append(payload)
        return {"block_ids": ["b2", "b3", "b4", "ghost_block"]}

    def extract(payload: dict) -> dict:
        extraction_calls.append(payload)
        return {
            "requirements": [
                {
                    "name": "营业执照副本与授权委托书",
                    "description": "提供营业执照副本扫描件并提供法定代表人授权委托书",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["b2"],
                    "source_text": (
                        "1. 投标人须提供有效的营业执照副本扫描件，并提供法定代表人授权委托书。"
                    ),
                    "condition": None,
                    "extraction_warnings": [],
                },
                {
                    "name": "ISO9001证书评分",
                    "description": "提供ISO 9001认证证书得2分",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["b3"],
                    "source_text": "2. 评分项：提供ISO 9001质量管理体系认证证书的得2分。",
                    "condition": None,
                    "extraction_warnings": [],
                },
                {
                    "name": "社保缴纳证明",
                    "description": "提交近三个月社保缴纳证明",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["b4"],
                    "source_text": "投标人须提交近三个月社保缴纳证明。",
                    "condition": {"type": "period"},
                    "extraction_warnings": [],
                },
                {
                    "name": "重复社保",
                    "description": "重复项",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["b4"],
                    "source_text": "投标人须提交近三个月社保缴纳证明。",
                    "condition": None,
                    "extraction_warnings": [],
                },
                {
                    "name": "伪造页码",
                    "description": "不存在页码",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 9,
                    "block_ids": ["b2"],
                    "source_text": "投标人须提供有效的营业执照副本扫描件",
                    "condition": None,
                    "extraction_warnings": [],
                },
                {
                    "name": "伪造原文",
                    "description": "模型改写原文",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["b2"],
                    "source_text": "投标人应提交营业执照复印件",
                    "condition": None,
                    "extraction_warnings": [],
                },
                {
                    "name": "错误文档",
                    "description": "引用其他文档",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "other_doc",
                    "page_number": 1,
                    "block_ids": ["b2"],
                    "source_text": "投标人须提供有效的营业执照副本扫描件",
                    "condition": None,
                    "extraction_warnings": [],
                },
                {
                    "name": "跨页拼接要求",
                    "description": "试图把两页原文拼接为一个引用",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["b4"],
                    "source_text": (
                        "投标人须提交近三个月社保缴纳证明。投标文件须在截止时间前加密上传。"
                    ),
                    "condition": None,
                    "extraction_warnings": [],
                },
                {
                    "name": "引用未提供的块",
                    "description": "引用了未被选入本批候选的块",
                    "category": "submission",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 2,
                    "block_ids": ["b5"],
                    "source_text": "投标文件须在截止时间前加密上传。",
                    "condition": None,
                    "extraction_warnings": [],
                },
            ]
        }

    transport = TransportScript(
        {
            "select_requirement_candidates_v1": select,
            "extract_requirements_v1": extract,
            "extract_material_facts_v2": lambda payload: {"document_id": payload["document_id"]},
            "match_evidence_v1": lambda payload: {
                "status": "missing",
                "reasoning": "not used",
                "evidence": [],
            },
        }
    )
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    engine = AnalysisEngine(
        provider,
        document_policies={"tender_1": make_document("tender_1", allowed=True)},
    )
    request = AnalysisInput(
        project=make_project(),
        tender=tender,
        enterprise_materials=[],
        base_date=date(2025, 8, 28),
    )
    result, diagnostics = engine.analyze_with_diagnostics(request)

    assert len(selection_calls) == 1
    assert len(extraction_calls) == 1
    assert len(transport.requests) == 2
    assert [block["block_id"] for block in selection_calls[0]["candidate_blocks"]] == [
        "b1",
        "b2",
        "b3",
        "b4",
        "b5",
    ]
    assert selection_calls[0]["candidate_blocks"][0]["page_number"] == 1
    assert [block["block_id"] for block in extraction_calls[0]["selected_blocks"]] == [
        "b2",
        "b3",
        "b4",
    ]
    assert diagnostics.requirement_drafts_received == 9
    assert diagnostics.requirement_split_count == 1
    assert diagnostics.duplicate_requirements_skipped == 1
    assert len(diagnostics.requirement_drafts_rejected) == 5
    assert result.requirements, "expected valid requirements"

    # Composite source split into two contiguous grounded pieces.
    split_reqs = [
        req
        for req in result.requirements
        if "compound_requirement_split" in req.extraction_warnings
    ]
    assert len(split_reqs) == 2
    assert [req.source.source_text for req in split_reqs] == [
        "1. 投标人须提供有效的营业执照副本扫描件",
        "提供法定代表人授权委托书",
    ]
    assert all(req.source.block_ids == ["b2"] for req in split_reqs)
    assert all(
        req.name.endswith("（拆分1）") or req.name.endswith("（拆分2）") for req in split_reqs
    )

    # Scoring item with "证书" wording is not forced to mandatory qualification.
    scoring = next(req for req in result.requirements if "ISO9001" in req.name)
    assert scoring.category == RequirementCategory.scoring
    assert scoring.mandatory is False
    assert "scoring_item_normalized" in scoring.extraction_warnings
    assert "table_block_requires_manual_review" in scoring.extraction_warnings
    assert "block_warning:table_extraction_uncertain" in scoring.extraction_warnings
    assert scoring.source.quality_flags

    # Unnumbered paragraph was extracted (not relying on numbered-line regex).
    social = next(req for req in result.requirements if "社保" in req.name)
    assert social.category == RequirementCategory.qualification
    assert social.source.source_text == "投标人须提交近三个月社保缴纳证明。"

    # Every remaining requirement must trace back to persisted blocks.
    for requirement in result.requirements:
        verify_evidence_ref(requirement.source, [tender])
    assert all("伪造" not in req.name and "错误文档" not in req.name for req in result.requirements)
    assert all("跨页拼接要求" not in req.name for req in result.requirements)
    assert all("引用未提供的块" not in req.name for req in result.requirements)
    assert all("重复社保" not in req.name for req in result.requirements)
    # Matches were produced deterministically as missing because no materials exist.
    assert len(result.matches) == len(result.requirements)
    assert all(match.status.value == "missing" for match in result.matches)
    assert all(match.evidence == [] for match in result.matches)
    assert len(result.provider_runs) == 2 + len(result.matches)
    assert all(run.prompt_version for run in result.provider_runs)


def test_duplicate_stable_requirement_ids_from_different_block_spans_are_skipped() -> None:
    tender = _requirement_tender()
    source_text = "投标人须提供有效的营业执照副本扫描件"

    def select(payload: dict) -> dict:
        return {"block_ids": ["b2", "b3"]}

    def extract(payload: dict) -> dict:
        base = {
            "name": "营业执照副本",
            "description": "提供营业执照副本及授权委托书",
            "category": "qualification",
            "mandatory": True,
            "document_id": "tender_1",
            "page_number": 1,
            "source_text": source_text,
            "condition": None,
            "extraction_warnings": [],
        }
        return {
            "requirements": [
                {**base, "block_ids": ["b2"]},
                {**base, "block_ids": ["b2", "b3"]},
            ]
        }

    transport = TransportScript(
        {
            "select_requirement_candidates_v1": select,
            "extract_requirements_v1": extract,
        }
    )
    engine = AnalysisEngine(
        OpenAICompatibleProvider(make_settings(), transport=transport),
        document_policies={"tender_1": make_document("tender_1", allowed=True)},
    )
    request = AnalysisInput(
        project=make_project(),
        tender=tender,
        enterprise_materials=[],
        base_date=date(2025, 8, 28),
    )
    requirements, _runs, diagnostics = engine.extract_requirements(request)
    assert len(requirements) == 1
    assert diagnostics.duplicate_requirements_skipped == 1


def test_invalid_selection_only_falls_back_to_chunk_blocks() -> None:
    tender = _requirement_tender()
    extraction_blocks: list[list[str]] = []

    def select(payload: dict) -> dict:
        return {"block_ids": ["does_not_exist"]}

    def extract(payload: dict) -> dict:
        extraction_blocks.append([item["block_id"] for item in payload["selected_blocks"]])
        return {"requirements": []}

    transport = TransportScript(
        {
            "select_requirement_candidates_v1": select,
            "extract_requirements_v1": extract,
            "extract_material_facts_v2": lambda payload: {"document_id": payload["document_id"]},
            "match_evidence_v1": lambda payload: {
                "status": "missing",
                "reasoning": "not used",
                "evidence": [],
            },
        }
    )
    engine = AnalysisEngine(
        OpenAICompatibleProvider(make_settings(), transport=transport),
        document_policies={"tender_1": make_document("tender_1", allowed=True)},
    )
    result, diagnostics = engine.analyze_with_diagnostics(
        AnalysisInput(
            project=make_project(),
            tender=tender,
            enterprise_materials=[],
            base_date=date(2025, 8, 28),
        )
    )
    assert extraction_blocks == [["b1", "b2", "b3", "b4", "b5"]]
    assert diagnostics.requirement_drafts_rejected
    assert result.requirements == []
