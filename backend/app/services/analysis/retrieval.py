"""Project-scoped, material-type-filtered BM25 evidence retrieval.

Retrieval never queries a vector database or the LLM. Candidates are filtered
by `project_id` and material type first, then ranked with `rank_bm25` over
Chinese character bigrams plus domain tokens. Only the retrieved top-k blocks
are sent to the matching prompt.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from rank_bm25 import BM25Plus

from app.schemas.enums import MaterialType
from app.schemas.parsing import ParsedBlock, ParsedDocument
from app.schemas.requirement import Requirement

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+")
_COMPACT_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")

# Domain phrases that distinguish a requirement's topic from boilerplate
# overlap ("认证证书/管理体系"). If the requirement contains any of these,
# a candidate must contain at least one of them to be recalled.
_STRONG_PHRASES: tuple[str, ...] = (
    "营业执照",
    "统一社会信用代码",
    "信用代码",
    "财务审计报告",
    "审计报告",
    "财务报表",
    "资产负债表",
    "银行资信证明",
    "纳税证明",
    "免税",
    "社保",
    "社会保险",
    "信用查询",
    "信用中国",
    "中国政府采购网",
    "信用截图",
    "质量管理体系",
    "信息安全管理体系",
    "职业健康安全管理体系",
    "环境管理体系",
    "iso9001",
    "iso27001",
    "iso45001",
    "iso14001",
    "业绩",
    "合同签订",
    "中标通知书",
    "合同协议书",
    "验收",
    "显存带宽",
    "卡间互联带宽",
    "互联带宽",
    "显存容量",
    "tf32",
    "tflops",
    "处理器主频",
    "主频",
    "gpu",
    "项目经理",
    "建造师",
    "职称",
    "人员配置",
    "进度计划",
    "实施方案",
    "培训",
    "质保",
    "履约保函",
    "投标保证金",
    "检测报告",
    "投标有效期",
    "电子投标文件",
    "加密",
)

_STRONG_ALNUM_RE = re.compile(r"[a-z][a-z0-9]{2,}|[0-9]{4,}")

_MATERIAL_TYPE_RULES: tuple[tuple[re.Pattern[str], tuple[MaterialType, ...]], ...] = (
    (
        re.compile(r"营业执照|法人|注册资本|经营范围|主体名称|名称与统一社会信用代码"),
        (MaterialType.business_license,),
    ),
    (
        re.compile(r"财务|审计报告|会计报表|资产负债表|资产负债|营业收入|净利润|银行资信"),
        (MaterialType.financial_document,),
    ),
    (
        re.compile(r"纳税|社保|社会保险|税收|缴纳社会"),
        (MaterialType.tax_social_security,),
    ),
    (
        re.compile(r"信用查询|信用中国|信用截图|失信|政府采购严重违法"),
        (MaterialType.credit_record,),
    ),
    (
        re.compile(r"业绩|合同签订|合同协议|中标通知|类似项目|项目案例|验收"),
        (MaterialType.project_experience,),
    ),
    (
        re.compile(r"人员|项目经理|建造师|职称|资格证书|架构师|配置"),
        (MaterialType.personnel_certificate,),
    ),
    (
        re.compile(r"认证证书|体系认证|iso\s*\d+|资质证书|许可证|检测报告"),
        (MaterialType.certification, MaterialType.qualification_certificate),
    ),
    (
        re.compile(
            r"显存|带宽|算力|tf32|tflops|gpu|处理器|主频|核心数|技术参数|"
            r"实施方案|技术方案|进度计划|人员配置|组织设计|培训方案"
        ),
        (MaterialType.technical_document,),
    ),
)


@dataclass(frozen=True)
class MaterialRecord:
    project_id: str
    document: ParsedDocument
    facts_summary: str = ""


@dataclass(frozen=True)
class RetrievedCandidate:
    document_id: str
    page_number: int
    block_ids: list[str]
    source_text: str
    score: float
    material_type: MaterialType
    matched_terms: list[str]

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "page_number": self.page_number,
            "block_ids": list(self.block_ids),
            "source_text": self.source_text,
            "material_type": self.material_type.value,
        }


def _add_text_tokens(text: str, tokens: list[str]) -> None:
    lowered = text.lower()
    for match in _TOKEN_RE.finditer(lowered):
        part = match.group(0)
        if part[0].isascii():
            tokens.append(part)
        elif len(part) == 1:
            tokens.append(part)
        else:
            tokens.extend(part[index : index + 2] for index in range(len(part) - 1))

    # Domain equivalences so "ISO/IEC 27001" matches "ISO27001" and vice versa.
    if re.search(r"iso\s*/?\s*(?:iec\s*)?9001|质量管理体系", lowered):
        tokens.extend(["iso9001", "质量管理体系"])
    if re.search(r"iso\s*/?\s*(?:iec\s*)?27001|信息安全管理体系", lowered):
        tokens.extend(["iso27001", "信息安全管理体系"])
    if re.search(r"iso\s*/?\s*(?:iec\s*)?45001|职业健康安全管理体系", lowered):
        tokens.extend(["iso45001", "职业健康安全管理体系"])
    if re.search(r"iso\s*/?\s*(?:iec\s*)?14001|环境管理体系", lowered):
        tokens.extend(["iso14001", "环境管理体系"])


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    _add_text_tokens(text, tokens)
    return tokens


def compact_text(text: str) -> str:
    compact = _COMPACT_RE.sub("", text.lower())
    return compact.replace("isoiec", "iso")


def allowed_material_types(requirement: Requirement) -> set[MaterialType]:
    query = " ".join(
        [
            requirement.name,
            requirement.description,
            requirement.source.source_text,
        ]
    )
    # Cross-document subject consistency checks can involve any material type
    # that names the bidder/supplier.
    if re.search(
        r"名称与统一社会信用代码|主体名称|主体.*一致|跨文档|信用代码.*一致|名称.*一致",
        query,
    ):
        return set(MaterialType)
    allowed: set[MaterialType] = set()
    for pattern, types in _MATERIAL_TYPE_RULES:
        if pattern.search(query):
            allowed.update(types)
    if not allowed:
        return set(MaterialType)
    return allowed


def _strong_terms(query: str) -> list[str]:
    compact = compact_text(query)
    terms: list[str] = []
    for phrase in _STRONG_PHRASES:
        phrase_compact = compact_text(phrase)
        if phrase_compact and phrase_compact in compact:
            terms.append(phrase_compact)
    for match in _STRONG_ALNUM_RE.finditer(query.lower()):
        token = compact_text(match.group(0))
        if token and token not in terms:
            terms.append(token)
    return terms


def _material_searchable_text(record: MaterialRecord) -> str:
    parts = [
        record.document.file_name,
        record.document.material_type.value if record.document.material_type else "",
        record.facts_summary,
    ]
    for page in record.document.pages:
        parts.append(page.text)
        for block in page.blocks:
            parts.append(block.text)
    return "\n".join(parts)


class EvidenceIndex:
    def __init__(self, records: list[MaterialRecord]) -> None:
        self._records = list(records)
        self._blocks: list[tuple[MaterialRecord, int, ParsedBlock]] = []
        self._searchable: dict[str, str] = {}
        for record in self._records:
            self._searchable[record.document.document_id] = compact_text(
                _material_searchable_text(record)
            )
            for page in record.document.pages:
                for block in page.blocks:
                    if block.text.strip():
                        self._blocks.append((record, page.page_number, block))

    def search(
        self,
        *,
        project_id: str,
        requirement: Requirement,
        top_k: int = 6,
        allowed_types: set[MaterialType] | None = None,
        min_score: float = 0.05,
    ) -> list[RetrievedCandidate]:
        types = allowed_material_types(requirement) if allowed_types is None else allowed_types
        query = " ".join(
            [
                requirement.name,
                requirement.description,
                requirement.source.source_text,
            ]
        )
        query_tokens = list(dict.fromkeys(tokenize(query)))
        strong_terms = _strong_terms(query)
        if not query_tokens:
            return []

        eligible: list[tuple[MaterialRecord, int, ParsedBlock]] = []
        for record, page_number, block in self._blocks:
            if record.project_id != project_id:
                continue
            if record.document.material_type not in types:
                continue
            searchable = self._searchable[record.document.document_id]
            if strong_terms and not any(term in searchable for term in strong_terms):
                continue
            eligible.append((record, page_number, block))

        if not eligible:
            return []

        corpus = [tokenize(block.text) or ["__empty__"] for _, _, block in eligible]
        bm25 = BM25Plus(corpus)
        scores = bm25.get_scores(query_tokens)
        query_token_set = set(query_tokens)

        candidates: list[RetrievedCandidate] = []
        for (record, page_number, block), score in zip(eligible, scores, strict=True):
            score_float = float(score)
            if score_float <= min_score:
                continue
            block_tokens = set(tokenize(block.text))
            matched_terms = sorted(query_token_set & block_tokens)
            if not matched_terms:
                continue
            # Strong-term gate ensures topic presence even if boilerplate bigrams
            # give a low positive BM25 score.
            if strong_terms:
                block_compact = compact_text(block.text)
                doc_compact = self._searchable[record.document.document_id]
                if not any(term in block_compact or term in doc_compact for term in strong_terms):
                    continue
            candidates.append(
                RetrievedCandidate(
                    document_id=record.document.document_id,
                    page_number=page_number,
                    block_ids=[block.block_id],
                    source_text=block.text,
                    score=round(score_float, 6),
                    material_type=record.document.material_type or MaterialType.other,  # type: ignore[arg-type]
                    matched_terms=matched_terms,
                )
            )

        candidates.sort(
            key=lambda item: (
                -item.score,
                item.document_id,
                item.page_number,
                item.block_ids[0],
            )
        )
        return candidates[:top_k]


def facts_to_search_text(facts: Any) -> str:
    """Serialize validated extraction facts into searchable text."""

    if facts is None:
        return ""
    if hasattr(facts, "model_dump"):
        return json.dumps(facts.model_dump(mode="json"), ensure_ascii=False)
    return json.dumps(facts, ensure_ascii=False, default=str)
