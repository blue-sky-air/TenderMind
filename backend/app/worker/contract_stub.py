"""Contract Stub parser and analysis provider.

These implementations only exist for isolated API/worker tests and explicit
`DEMO_MODE=true` local demos. Every output is marked `provider=contract_stub`;
they never call a network service and must not be presented as AI results or
used for P1-02 model evaluation.
"""

from __future__ import annotations

import hashlib
import json
from uuid import uuid4

from app.ports import AnalysisInput, AnalysisResult, ParseDocumentInput
from app.schemas.enums import (
    DocumentRole,
    MaterialType,
    RequirementCategory,
    RiskSeverity,
    TaskPriority,
)
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult
from app.schemas.parsing import ParsedBlock, ParsedDocument, ParsedPage, ParseMetadata
from app.schemas.provider import ProviderRunMeta
from app.schemas.requirement import Requirement
from app.schemas.risk import Risk
from app.schemas.task import Task
from app.worker.errors import ProviderNotConfiguredError

STUB_PROVIDER = "contract_stub"
STUB_MODEL = "contract_stub_fixture"
STUB_PROMPT_VERSION = "phase1_contract_stub_v1"
STUB_PARSER_VERSION = "phase1-contract-stub-1"


class StubDocumentParser:
    """Deterministic local-only parser used only behind the Stub boundary."""

    def parse(self, request: ParseDocumentInput) -> ParsedDocument:
        document = request.document
        if document.document_role == DocumentRole.tender:
            texts = [
                "（Contract Stub 合成招标材料）投标人须具备有效的营业执照。",
                "（Contract Stub 合成招标材料）投标人须提供近三年类似项目业绩。",
            ]
        else:
            material = document.material_type or MaterialType.other
            texts = [
                "（Contract Stub 合成企业材料："
                f"{material.value}）营业执照，统一社会信用代码 STUB00000000000000X，"
                "有效期至 2030-12-31。"
            ]
        blocks = [
            ParsedBlock(
                block_id=f"block_0001_{index:04d}",
                page_number=1,
                block_type="text",
                text=text,
                bbox=None,
                lines=[],
                table=None,
                warnings=[],
            )
            for index, text in enumerate(texts, start=1)
        ]
        page = ParsedPage(
            page_number=1,
            printed_page_number=1,
            text="\n".join(text for text in texts),
            needs_ocr=False,
            blocks=blocks,
            warnings=[],
        )
        return ParsedDocument(
            document_id=document.id,
            file_name=document.file_name,
            document_role=document.document_role,
            material_type=document.material_type,
            page_count=1,
            pages=[page],
            parser=ParseMetadata(
                provider=STUB_PROVIDER,
                version=STUB_PARSER_VERSION,
                mode="local",
                external_processing_used=False,
                duration_ms=0,
                raw_output_path=None,
            ),
            warnings=[],
        )


def _sha256_json(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class StubAnalysisProvider:
    """Synthetic deterministic analysis output used only in DEMO_MODE/tests."""

    def analyze(self, request: AnalysisInput) -> AnalysisResult:
        if not request.demo_mode:
            raise ProviderNotConfiguredError(
                "分析 Provider 未配置：Contract Stub 仅在 DEMO_MODE=true 时允许使用"
            )

        tender_blocks = [
            (page.page_number, block) for page in request.tender.pages for block in page.blocks
        ][:2]
        if not tender_blocks:
            raise ValueError("contract stub requires at least one tender block")

        run_id = f"prun_stub_{uuid4().hex}"
        input_hash = _sha256_json(
            {
                "project_id": request.project.id,
                "tender": request.tender.document_id,
                "materials": [doc.document_id for doc in request.enterprise_materials],
                "base_date": request.base_date.isoformat(),
                "stub": STUB_PROMPT_VERSION,
            }
        )
        run_meta = ProviderRunMeta(
            id=run_id,
            provider=STUB_PROVIDER,
            model=STUB_MODEL,
            prompt_version=STUB_PROMPT_VERSION,
            input_hash=input_hash,
            output_hash=None,
            call_count=0,
            token_usage=None,
            latency_ms=0,
            success=True,
        )

        evidence: EvidenceRef | None = None
        for material in request.enterprise_materials:
            material_blocks = [
                (page.page_number, block) for page in material.pages for block in page.blocks
            ]
            if material_blocks:
                page_number, block = material_blocks[0]
                evidence = EvidenceRef(
                    document_id=material.document_id,
                    page_number=page_number,
                    block_ids=[block.block_id],
                    source_text=block.text,
                    bbox=block.bbox,
                    quality_flags=["contract_stub", "synthetic"],
                )
                break

        requirements: list[Requirement] = []
        matches: list[MatchResult] = []
        risks: list[Risk] = []
        tasks: list[Task] = []

        for index, (page_number, block) in enumerate(tender_blocks, start=1):
            requirement_id = f"req_stub_{index}_{uuid4().hex[:8]}"
            category = (
                RequirementCategory.qualification if index == 1 else RequirementCategory.business
            )
            name = "Contract Stub 合成资质要求" if index == 1 else "Contract Stub 合成业绩要求"
            requirement = Requirement(
                id=requirement_id,
                project_id=request.project.id,
                category=category,
                name=name,
                description=block.text,
                mandatory=True,
                condition={"contract_stub": True},
                source=EvidenceRef(
                    document_id=request.tender.document_id,
                    page_number=page_number,
                    block_ids=[block.block_id],
                    source_text=block.text,
                    bbox=block.bbox,
                    quality_flags=["contract_stub", "synthetic"],
                ),
                extraction_warnings=["contract_stub_fixture"],
            )
            requirements.append(requirement)

            use_match_evidence = index == 1 and evidence is not None
            match_id = f"match_stub_{index}_{uuid4().hex[:8]}"
            if use_match_evidence:
                match = MatchResult(
                    id=match_id,
                    requirement_id=requirement_id,
                    status="matched",
                    reasoning=(
                        "Contract Stub 合成演示匹配：当前演示材料包含对应示例证据，"
                        "不代表真实 AI 判断。"
                    ),
                    evidence=[evidence],
                    rule_results=[],
                    requires_human_review=False,
                    provider=STUB_PROVIDER,
                    model=STUB_MODEL,
                    prompt_version=STUB_PROMPT_VERSION,
                    provider_run_id=run_id,
                )
            else:
                match = MatchResult(
                    id=match_id,
                    requirement_id=requirement_id,
                    status="missing",
                    reasoning=(
                        "Contract Stub 合成演示：当前上传材料中未找到对应示例证据；"
                        "missing 不代表企业实际不合格。"
                    ),
                    evidence=[],
                    rule_results=[],
                    requires_human_review=False,
                    provider=STUB_PROVIDER,
                    model=STUB_MODEL,
                    prompt_version=STUB_PROMPT_VERSION,
                    provider_run_id=run_id,
                )
                risk_id = f"risk_stub_{index}_{uuid4().hex[:8]}"
                risks.append(
                    Risk(
                        id=risk_id,
                        project_id=request.project.id,
                        requirement_id=requirement_id,
                        match_id=match_id,
                        risk_type="missing_material",
                        severity=RiskSeverity.high,
                        description=(
                            "Contract Stub 合成演示：当前上传材料中未找到对应证据，"
                            "仅表示材料缺失，不代表企业实际不合格。"
                        ),
                        evidence=[],
                        suggestion="请补充对应企业材料或进行人工复核。",
                        requires_human_review=True,
                    )
                )
                tasks.append(
                    Task(
                        id=f"task_stub_{index}_{uuid4().hex[:8]}",
                        project_id=request.project.id,
                        requirement_id=requirement_id,
                        risk_id=risk_id,
                        title="Contract Stub 合成待办：补充或核对材料",
                        description="核实企业是否持有对应材料并补充上传，交由人工复核。",
                        priority=TaskPriority.high,
                    )
                )
            matches.append(match)

        return AnalysisResult(
            requirements=requirements,
            matches=matches,
            risks=risks,
            tasks=tasks,
            provider_runs=[run_meta],
        )
