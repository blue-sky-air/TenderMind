from __future__ import annotations

from datetime import date

from app.ports import AnalysisInput
from app.providers.llm.provider import OpenAICompatibleProvider
from app.schemas.enums import DocumentRole, MaterialType, RequirementCategory
from app.schemas.parsing import WarningItem
from app.schemas.validation import verify_evidence_ref
from app.services.analysis.engine import AnalysisEngine, requirement_condition_metadata
from app.services.analysis.prompts import load_prompt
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
            "extract_requirements_v2": extract,
            "extract_material_facts_v2": lambda payload: {"document_id": payload["document_id"]},
            "match_evidence_v3": lambda payload: {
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
            "extract_requirements_v2": extract,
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
            "extract_requirements_v2": extract,
            "extract_material_facts_v2": lambda payload: {"document_id": payload["document_id"]},
            "match_evidence_v3": lambda payload: {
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


def test_informational_front_fields_dropped_and_format_placeholder_routed_to_submission() -> None:
    # Mirrors the manual-review findings: front-table purchaser/contact values
    # must not become requirements, while a bidder duty that merely starts
    # with an informational label must be kept.
    tender = make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[
            [
                ("f1", "1|采购人|采购人：河南广播电视台"),
                ("f2", "联系人：张老师。地址：郑州市金水区。"),
                ("f3", "投标人须缴纳投标保证金。"),
                ("f5", "联系人：投标人须填写项目联系人并提供联系电话。"),
                ("f6", "履行合同所必须的设备和专业技术能力承诺函。（格式自拟）"),
            ]
        ],
        table_blocks={"f1", "f2"},
    )

    def select(payload: dict) -> dict:
        return {"block_ids": ["f1", "f2", "f3", "f5", "f6"]}

    def draft(name: str, description: str, block_id: str, source_text: str, **overrides):
        base = {
            "name": name,
            "description": description,
            "category": "qualification",
            "mandatory": True,
            "document_id": "tender_1",
            "page_number": 1,
            "block_ids": [block_id],
            "source_text": source_text,
            "condition": None,
            "extraction_warnings": [],
        }
        return {**base, **overrides}

    def extract(payload: dict) -> dict:
        return {
            "requirements": [
                draft(
                    "采购人信息", "采购人：河南广播电视台", "f1", "1|采购人|采购人：河南广播电视台"
                ),
                draft(
                    "采购人信息",
                    "联系人：张老师。地址：郑州市金水区。",
                    "f2",
                    "联系人：张老师。地址：郑州市金水区。",
                ),
                draft("投标保证金", "投标人须缴纳投标保证金", "f3", "投标人须缴纳投标保证金。"),
                draft(
                    "项目联系人填写",
                    "投标人须填写项目联系人并提供联系电话",
                    "f5",
                    "联系人：投标人须填写项目联系人并提供联系电话。",
                ),
                draft(
                    "履行合同所必须的设备和专业技术能力承诺函",
                    "履行合同所必须的设备和专业技术能力承诺函。（格式自拟）",
                    "f6",
                    "履行合同所必须的设备和专业技术能力承诺函。（格式自拟）",
                ),
            ]
        }

    transport = TransportScript(
        {
            "select_requirement_candidates_v1": select,
            "extract_requirements_v2": extract,
        }
    )
    engine = AnalysisEngine(
        OpenAICompatibleProvider(make_settings(), transport=transport),
        document_policies={"tender_1": make_document("tender_1", allowed=True)},
    )
    requirements, _runs, diagnostics = engine.extract_requirements(
        AnalysisInput(
            project=make_project(),
            tender=tender,
            enterprise_materials=[],
            base_date=date(2025, 8, 28),
        )
    )

    informational = [
        item for item in diagnostics.requirement_drafts_rejected if "informational_" in item
    ]
    # f1 single piece + both split pieces of f2 are context facts, not duties.
    assert len(informational) == 3

    by_name = {item.name: item for item in requirements}
    assert set(by_name) == {
        "投标保证金",
        "项目联系人填写",
        "履行合同所必须的设备和专业技术能力承诺函（拆分1）",
        "履行合同所必须的设备和专业技术能力承诺函（拆分2）",
    }
    # Duty starting with an informational label is kept (deontic cue wins).
    assert by_name["项目联系人填写"].category == RequirementCategory.qualification
    assert by_name["投标保证金"].mandatory is True

    # Heading + format placeholder template pieces route to submission, so the
    # matcher never reports them as high-risk missing qualifications.
    for split_name in (
        "履行合同所必须的设备和专业技术能力承诺函（拆分1）",
        "履行合同所必须的设备和专业技术能力承诺函（拆分2）",
    ):
        item = by_name[split_name]
        assert item.category == RequirementCategory.submission
        assert item.mandatory is False
        assert "format_placeholder_routed_to_submission" in item.extraction_warnings


def _p1_draft(
    name: str, block_id: str, source_text: str, condition=None, page_number: int = 1
) -> dict:
    return {
        "name": name,
        "description": source_text,
        "category": "qualification",
        "mandatory": True,
        "document_id": "tender_1",
        "page_number": page_number,
        "block_ids": [block_id],
        "source_text": source_text,
        "condition": condition,
        "extraction_warnings": [],
    }


def test_p1_lite_condition_metadata_is_deterministically_derived() -> None:
    tender = make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[
            [
                ("h1", "第一章 投标人须知前附表"),
                ("p1", "投标人须提供类似项目业绩合同。"),
                ("p2", "投标人须提供与采购人签订的类似项目业绩合同。"),
            ],
            [
                ("h2", "第二章 资格要求"),
                ("p3", "投标人须提交近三个月社保缴纳证明。"),
                ("p4", "履行合同所必须的设备和专业技术能力承诺函。（格式自拟）"),
            ],
        ],
        block_types={"h1": "heading", "h2": "heading"},
    )

    def extract(payload: dict) -> dict:
        return {
            "requirements": [
                # LLM self-reported entity_role must be overwritten; unrelated
                # condition keys must be preserved.
                _p1_draft(
                    "类似项目业绩",
                    "p1",
                    "投标人须提供类似项目业绩合同。",
                    condition={"type": "period", "entity_role": "current_purchaser"},
                ),
                _p1_draft(
                    "与采购人签订的业绩合同",
                    "p2",
                    "投标人须提供与采购人签订的类似项目业绩合同。",
                ),
                _p1_draft(
                    "社保缴纳证明", "p3", "投标人须提交近三个月社保缴纳证明。", page_number=2
                ),
                _p1_draft(
                    "履行合同所必须的设备和专业技术能力承诺函",
                    "p4",
                    "履行合同所必须的设备和专业技术能力承诺函。（格式自拟）",
                    page_number=2,
                ),
            ]
        }

    transport = TransportScript(
        {
            "select_requirement_candidates_v1": lambda payload: {
                "block_ids": ["p1", "p2", "p3", "p4"]
            },
            "extract_requirements_v2": extract,
        }
    )
    engine = AnalysisEngine(
        OpenAICompatibleProvider(make_settings(), transport=transport),
        document_policies={"tender_1": make_document("tender_1", allowed=True)},
    )
    requirements, _runs, _diagnostics = engine.extract_requirements(
        AnalysisInput(
            project=make_project(),
            tender=tender,
            enterprise_materials=[],
            base_date=date(2025, 8, 28),
        )
    )
    by_name = {item.name: item for item in requirements}

    performance = by_name["类似项目业绩"]
    assert performance.condition is not None
    assert performance.condition["entity_role"] == "performance_buyer"
    assert performance.condition["source_section"] == "front_table"
    assert performance.condition["type"] == "period"

    restricted = by_name["与采购人签订的业绩合同"]
    assert restricted.condition is not None
    assert restricted.condition["entity_role"] == "current_purchaser"
    assert restricted.condition["source_section"] == "front_table"

    social = by_name["社保缴纳证明"]
    assert social.condition is not None
    assert social.condition["entity_role"] == "unknown"
    assert social.condition["source_section"] == "unknown"

    for split_name in (
        "履行合同所必须的设备和专业技术能力承诺函（拆分1）",
        "履行合同所必须的设备和专业技术能力承诺函（拆分2）",
    ):
        item = by_name[split_name]
        assert item.condition is not None
        assert item.condition["source_section"] == "format_template"
        assert item.condition["entity_role"] == "unknown"

    # Whitelisted reader used for the match payload.
    assert requirement_condition_metadata(None) == ("unknown", "unknown")
    assert requirement_condition_metadata({"entity_role": "bogus", "source_section": 123}) == (
        "unknown",
        "unknown",
    )
    assert requirement_condition_metadata(
        {"entity_role": "performance_buyer", "source_section": "front_table"}
    ) == ("performance_buyer", "front_table")

    # Match prompt v3 documents the structured fields and unknown fallback.
    prompt = load_prompt("match_evidence")
    assert prompt.version == "match_evidence_v3"
    assert "performance_buyer" in prompt.text
    assert "entity_role=unknown" in prompt.text


def test_p1_lite_metadata_reaches_match_payload() -> None:
    tender = make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[[("p1", "投标人须提供类似项目业绩合同。")]],
    )
    material_text = "类似项目业绩合同 采购人 演示媒体集团（虚构） 2024年签订"
    material = make_parsed_document(
        "mat_1",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.project_experience,
        pages=[[("m1", material_text)]],
    )
    captured: list[dict] = []

    def match(payload: dict) -> dict:
        captured.append(payload)
        return {
            "status": "matched",
            "reasoning": "提供了类似项目业绩合同",
            "evidence": [
                {
                    "document_id": "mat_1",
                    "page_number": 1,
                    "block_ids": ["m1"],
                    "source_text": material_text,
                }
            ],
        }

    transport = TransportScript(
        {
            "select_requirement_candidates_v1": lambda payload: {"block_ids": ["p1"]},
            "extract_requirements_v2": lambda payload: {
                "requirements": [_p1_draft("类似项目业绩", "p1", "投标人须提供类似项目业绩合同。")]
            },
            "extract_material_facts_v2": lambda payload: {"document_id": payload["document_id"]},
            "match_evidence_v3": match,
        }
    )
    engine = AnalysisEngine(
        OpenAICompatibleProvider(make_settings(), transport=transport),
        document_policies={
            "tender_1": make_document("tender_1", allowed=True),
            "mat_1": make_document(
                "mat_1",
                role=DocumentRole.enterprise_material,
                material_type=MaterialType.project_experience,
                allowed=True,
            ),
        },
    )
    result, _diagnostics = engine.analyze_with_diagnostics(
        AnalysisInput(
            project=make_project(),
            tender=tender,
            enterprise_materials=[material],
            base_date=date(2025, 8, 28),
        )
    )

    assert len(captured) == 1
    requirement_payload = captured[0]["requirement"]
    assert requirement_payload["entity_role"] == "performance_buyer"
    assert requirement_payload["source_section"] == "unknown"
    assert requirement_payload["condition"]["entity_role"] == "performance_buyer"
    assert result.requirements[0].condition is not None
    assert result.requirements[0].condition["entity_role"] == "performance_buyer"


def test_duplicate_block_ids_in_requirement_draft_are_deduped() -> None:
    tender = _requirement_tender()
    transport = TransportScript(
        {
            "select_requirement_candidates_v1": lambda payload: {"block_ids": ["b2", "b4"]},
            "extract_requirements_v2": lambda payload: {
                "requirements": [
                    {
                        "name": "营业执照副本",
                        "description": "提供营业执照副本扫描件",
                        "category": "qualification",
                        "mandatory": True,
                        "document_id": "tender_1",
                        "page_number": 1,
                        "block_ids": ["b2", "b2"],
                        "source_text": "1. 投标人须提供有效的营业执照副本扫描件，并提供法定代表人授权委托书。",
                        "condition": None,
                        "extraction_warnings": [],
                    }
                ]
            },
            "extract_material_facts_v2": lambda payload: {"document_id": payload["document_id"]},
            "match_evidence_v3": lambda payload: {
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

    assert result.requirements, "duplicate block_ids must not abort the run"
    assert all(len(set(req.source.block_ids)) == len(req.source.block_ids) for req in result.requirements)
    assert all(req.source.block_ids == ["b2"] for req in result.requirements)
    assert not diagnostics.requirement_drafts_rejected
