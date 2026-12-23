"""Project-scoped evidence retrieval with a versioned, configurable policy.

The default ``RetrievalConfig.baseline()`` preserves the original P0 behavior:
material type and strong-term hard gates are applied before BM25Plus, and each
returned candidate is a single block. ``RetrievalConfig.scheme_a_v1()`` is the
P2 lightweight hybrid retrieval policy:

- strong topic terms use a coverage fallback instead of an absolute document gate;
- predicted material types are a ranking prior with a guarded out-of-type fallback;
- a deterministic structured (numeric/field-label) channel contributes a small
  linear boost on normalized BM25 scores;
- adjacent same-page blocks can be attached as candidate context;
- candidates are diversified by (document, block_type) before optional backfill.

Retrieval never queries a vector database or the LLM. Candidates are filtered
by ``project_id`` first; project isolation is always a hard boundary.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from rank_bm25 import BM25Plus

from app.schemas.enums import MaterialType
from app.schemas.parsing import ParsedBlock, ParsedDocument
from app.schemas.requirement import Requirement

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+")
_COMPACT_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")
_STRUCTURED_TERM_RE = re.compile(r"[a-z0-9]+(?:[./-][a-z0-9]+)*", re.IGNORECASE)

_STRONG_POLICIES = {"hard", "soft", "soft_coverage"}
_MATERIAL_TYPE_POLICIES = {"hard", "soft_prior", "soft_fallback"}
_DIVERSITY_POLICIES = {"none", "document", "document_block_type"}

# Domain phrases that distinguish a requirement's topic from boilerplate
# overlap ("认证证书/管理体系"). If the requirement contains any of these,
# a candidate must contain at least one of them to be recalled in baseline mode.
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
class RetrievalConfig:
    """Versioned retrieval policy used by production and offline evaluation."""

    version: str = "baseline_v1"
    strong_term_policy: str = "hard"
    strong_term_fallback_coverage: float = 0.5
    strong_term_boost: float = 0.0
    material_type_policy: str = "hard"
    material_type_boost: float = 0.0
    structured_boost: float = 0.0
    table_field_boost: float = 0.0
    expand_adjacent_blocks: int = 0
    diversity_policy: str = "none"
    diversity_max_per_group: int = 1
    diversity_backfill: bool = True

    def __post_init__(self) -> None:
        if self.strong_term_policy not in _STRONG_POLICIES:
            raise ValueError(f"unsupported strong_term_policy: {self.strong_term_policy}")
        if self.material_type_policy not in _MATERIAL_TYPE_POLICIES:
            raise ValueError(
                f"unsupported material_type_policy: {self.material_type_policy}"
            )
        if self.diversity_policy not in _DIVERSITY_POLICIES:
            raise ValueError(f"unsupported diversity_policy: {self.diversity_policy}")
        if not 0.0 <= self.strong_term_fallback_coverage <= 1.0:
            raise ValueError("strong_term_fallback_coverage must be between 0 and 1")
        if self.expand_adjacent_blocks < 0:
            raise ValueError("expand_adjacent_blocks must be >= 0")
        if self.diversity_max_per_group < 1:
            raise ValueError("diversity_max_per_group must be >= 1")

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "strong_term_policy": self.strong_term_policy,
            "strong_term_fallback_coverage": self.strong_term_fallback_coverage,
            "strong_term_boost": self.strong_term_boost,
            "material_type_policy": self.material_type_policy,
            "material_type_boost": self.material_type_boost,
            "structured_boost": self.structured_boost,
            "table_field_boost": self.table_field_boost,
            "expand_adjacent_blocks": self.expand_adjacent_blocks,
            "diversity_policy": self.diversity_policy,
            "diversity_max_per_group": self.diversity_max_per_group,
            "diversity_backfill": self.diversity_backfill,
        }

    @property
    def config_hash(self) -> str:
        canonical = json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @classmethod
    def baseline(cls) -> RetrievalConfig:
        return cls()

    @classmethod
    def scheme_a_v1(cls) -> RetrievalConfig:
        return cls(
            version="scheme_a_v1",
            strong_term_policy="soft_coverage",
            strong_term_fallback_coverage=0.5,
            strong_term_boost=0.05,
            material_type_policy="soft_fallback",
            material_type_boost=0.35,
            structured_boost=0.15,
            table_field_boost=0.15,
            expand_adjacent_blocks=1,
            diversity_policy="document_block_type",
            diversity_max_per_group=1,
            diversity_backfill=True,
        )


PRODUCTION_RETRIEVAL_CONFIG = RetrievalConfig.scheme_a_v1()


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
    channel_hits: tuple[str, ...] = ("bm25",)
    score_components: dict[str, float] = field(default_factory=dict)
    anchor_block_id: str | None = None
    anchor_block_type: str | None = None
    context_expanded: bool = False

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "page_number": self.page_number,
            "block_ids": list(self.block_ids),
            "source_text": self.source_text,
            "material_type": self.material_type.value,
        }


@dataclass(frozen=True)
class RetrievalTrace:
    """Non-sensitive diagnostics for one retrieval call (P0/P2 evaluation support)."""

    total_blocks: int
    excluded_project: int
    excluded_material_type: int
    excluded_strong_term_document: int
    eligible_blocks: int
    excluded_below_min_score: int
    excluded_no_matched_terms: int
    excluded_strong_term_block: int
    truncated_by_top_k: int
    returned: int
    query_token_count: int
    strong_terms: list[str]
    allowed_material_types: list[str]
    top_k: int
    min_score: float
    config_hash: str = ""
    config_version: str = ""
    strong_term_policy: str = "hard"
    material_type_policy: str = "hard"
    diversity_policy: str = "none"
    expand_adjacent_blocks: int = 0
    strong_term_fallback_candidates: int = 0
    material_type_fallback_candidates: int = 0
    structured_boosted_candidates: int = 0
    diversity_suppressed: int = 0
    diversity_backfilled: int = 0
    context_expanded_candidates: int = 0
    deduplicated_candidates: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_blocks": self.total_blocks,
            "excluded_project": self.excluded_project,
            "excluded_material_type": self.excluded_material_type,
            "excluded_strong_term_document": self.excluded_strong_term_document,
            "eligible_blocks": self.eligible_blocks,
            "excluded_below_min_score": self.excluded_below_min_score,
            "excluded_no_matched_terms": self.excluded_no_matched_terms,
            "excluded_strong_term_block": self.excluded_strong_term_block,
            "truncated_by_top_k": self.truncated_by_top_k,
            "returned": self.returned,
            "query_token_count": self.query_token_count,
            "strong_terms": list(self.strong_terms),
            "allowed_material_types": list(self.allowed_material_types),
            "top_k": self.top_k,
            "min_score": self.min_score,
            "config_hash": self.config_hash,
            "config_version": self.config_version,
            "strong_term_policy": self.strong_term_policy,
            "material_type_policy": self.material_type_policy,
            "diversity_policy": self.diversity_policy,
            "expand_adjacent_blocks": self.expand_adjacent_blocks,
            "strong_term_fallback_candidates": self.strong_term_fallback_candidates,
            "material_type_fallback_candidates": self.material_type_fallback_candidates,
            "structured_boosted_candidates": self.structured_boosted_candidates,
            "diversity_suppressed": self.diversity_suppressed,
            "diversity_backfilled": self.diversity_backfilled,
            "context_expanded_candidates": self.context_expanded_candidates,
            "deduplicated_candidates": self.deduplicated_candidates,
        }


@dataclass(frozen=True)
class _Target:
    record: MaterialRecord
    page_number: int
    block: ParsedBlock
    in_predicted_material_type: bool
    strong_term_fallback: bool = False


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


def _strong_topic_phrases(query: str) -> list[str]:
    """Return the domain topic phrases (excluding pure alphanumeric IDs) in query."""

    compact = compact_text(query)
    phrases: list[str] = []
    for phrase in _STRONG_PHRASES:
        phrase_compact = compact_text(phrase)
        if phrase_compact and phrase_compact in compact and phrase_compact not in phrases:
            phrases.append(phrase_compact)
    return phrases


def _structured_query_terms(query: str) -> list[str]:
    """Extract deterministic numeric/code anchors for the structured channel."""

    terms: list[str] = []
    for match in _STRUCTURED_TERM_RE.finditer(query.lower()):
        token = match.group(0)
        if (
            len(token) >= 2
            and any(character.isdigit() for character in token)
            and token not in terms
        ):
            terms.append(token)
    return terms


def _structured_scores(
    block: ParsedBlock,
    *,
    numeric_terms: list[str],
    topic_phrases: list[str],
) -> tuple[float, float]:
    block_compact = compact_text(block.text)
    if not block_compact:
        return 0.0, 0.0
    numeric_ratio = (
        sum(1 for term in numeric_terms if term in block_compact) / len(numeric_terms)
        if numeric_terms
        else 0.0
    )
    phrase_ratio = (
        sum(1 for term in topic_phrases if term in block_compact) / len(topic_phrases)
        if topic_phrases
        else 0.0
    )
    structured_score = 0.5 * numeric_ratio + 0.5 * phrase_ratio
    table_field_score = phrase_ratio if block.block_type == "table" else 0.0
    return structured_score, table_field_score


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
    def __init__(
        self,
        records: list[MaterialRecord],
        *,
        config: RetrievalConfig | None = None,
    ) -> None:
        self._records = list(records)
        self.config = config or RetrievalConfig.baseline()
        self._blocks: list[tuple[MaterialRecord, int, ParsedBlock]] = []
        self._searchable: dict[str, str] = {}
        self._page_blocks: dict[tuple[str, int], list[ParsedBlock]] = {}
        for record in self._records:
            self._searchable[record.document.document_id] = compact_text(
                _material_searchable_text(record)
            )
            for page in record.document.pages:
                self._page_blocks[(record.document.document_id, page.page_number)] = list(
                    page.blocks
                )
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
        candidates, _ = self._search(
            project_id=project_id,
            requirement=requirement,
            top_k=top_k,
            allowed_types=allowed_types,
            min_score=min_score,
        )
        return candidates

    def search_with_trace(
        self,
        *,
        project_id: str,
        requirement: Requirement,
        top_k: int = 6,
        allowed_types: set[MaterialType] | None = None,
        min_score: float = 0.05,
    ) -> tuple[list[RetrievedCandidate], RetrievalTrace]:
        return self._search(
            project_id=project_id,
            requirement=requirement,
            top_k=top_k,
            allowed_types=allowed_types,
            min_score=min_score,
        )

    def _search(
        self,
        *,
        project_id: str,
        requirement: Requirement,
        top_k: int,
        allowed_types: set[MaterialType] | None,
        min_score: float,
    ) -> tuple[list[RetrievedCandidate], RetrievalTrace]:
        config = self.config
        explicit_type_filter = allowed_types is not None
        types = (
            set(allowed_types)
            if allowed_types is not None
            else allowed_material_types(requirement)
        )
        query = " ".join(
            [
                requirement.name,
                requirement.description,
                requirement.source.source_text,
            ]
        )
        query_tokens = list(dict.fromkeys(tokenize(query)))
        query_token_set = set(query_tokens)
        strong_terms = _strong_terms(query)
        topic_phrases = _strong_topic_phrases(query)
        structured_terms = _structured_query_terms(query)

        counts = {
            "total_blocks": len(self._blocks),
            "excluded_project": 0,
            "excluded_material_type": 0,
            "excluded_strong_term_document": 0,
            "excluded_below_min_score": 0,
            "excluded_no_matched_terms": 0,
            "excluded_strong_term_block": 0,
            "truncated_by_top_k": 0,
            "strong_term_fallback_candidates": 0,
            "material_type_fallback_candidates": 0,
            "structured_boosted_candidates": 0,
            "diversity_suppressed": 0,
            "diversity_backfilled": 0,
            "context_expanded_candidates": 0,
            "deduplicated_candidates": 0,
        }

        def _trace(eligible_count: int, returned: int) -> RetrievalTrace:
            return RetrievalTrace(
                total_blocks=counts["total_blocks"],
                excluded_project=counts["excluded_project"],
                excluded_material_type=counts["excluded_material_type"],
                excluded_strong_term_document=counts["excluded_strong_term_document"],
                eligible_blocks=eligible_count,
                excluded_below_min_score=counts["excluded_below_min_score"],
                excluded_no_matched_terms=counts["excluded_no_matched_terms"],
                excluded_strong_term_block=counts["excluded_strong_term_block"],
                truncated_by_top_k=counts["truncated_by_top_k"],
                returned=returned,
                query_token_count=len(query_tokens),
                strong_terms=list(strong_terms),
                allowed_material_types=sorted(item.value for item in types),
                top_k=top_k,
                min_score=min_score,
                config_hash=config.config_hash,
                config_version=config.version,
                strong_term_policy=config.strong_term_policy,
                material_type_policy=config.material_type_policy,
                diversity_policy=config.diversity_policy,
                expand_adjacent_blocks=config.expand_adjacent_blocks,
                strong_term_fallback_candidates=counts[
                    "strong_term_fallback_candidates"
                ],
                material_type_fallback_candidates=counts[
                    "material_type_fallback_candidates"
                ],
                structured_boosted_candidates=counts[
                    "structured_boosted_candidates"
                ],
                diversity_suppressed=counts["diversity_suppressed"],
                diversity_backfilled=counts["diversity_backfilled"],
                context_expanded_candidates=counts["context_expanded_candidates"],
                deduplicated_candidates=counts["deduplicated_candidates"],
            )

        if not query_tokens:
            return [], _trace(0, 0)

        primary: list[tuple[MaterialRecord, int, ParsedBlock]] = []
        material_type_fallback: list[tuple[MaterialRecord, int, ParsedBlock]] = []
        for record, page_number, block in self._blocks:
            if record.project_id != project_id:
                counts["excluded_project"] += 1
                continue
            if record.document.material_type in types:
                primary.append((record, page_number, block))
                continue
            if explicit_type_filter or config.material_type_policy == "hard":
                counts["excluded_material_type"] += 1
                continue
            if config.material_type_policy == "soft_prior":
                material_type_fallback.append((record, page_number, block))
                continue

            # soft_fallback: admit an out-of-type block only when it still has a
            # topic anchor (or, for queries without topic phrases, enough query
            # token coverage). The actual admission is decided after primary
            # candidates are filtered so a sufficient in-type pool is not diluted.
            searchable = self._searchable[record.document.document_id]
            topic_anchor = any(term in searchable for term in topic_phrases)
            if not topic_anchor and not topic_phrases:
                block_tokens = set(tokenize(block.text))
                coverage = (
                    len(block_tokens & query_token_set) / len(query_token_set)
                    if query_token_set
                    else 0.0
                )
                topic_anchor = coverage >= config.strong_term_fallback_coverage
            if topic_anchor:
                material_type_fallback.append((record, page_number, block))
            else:
                counts["excluded_material_type"] += 1

        def _passes_strong_gate(
            record: MaterialRecord, block: ParsedBlock
        ) -> tuple[bool, bool]:
            """Return (passed, used_coverage_fallback)."""

            if not strong_terms:
                return True, False
            searchable = self._searchable[record.document.document_id]
            if any(term in searchable for term in strong_terms):
                return True, False
            if config.strong_term_policy == "hard":
                return False, False
            if config.strong_term_policy == "soft":
                return True, True
            block_compact = compact_text(block.text)
            block_match = any(term in block_compact for term in strong_terms)
            if block_match:
                return True, False
            block_tokens = set(tokenize(block.text))
            coverage = (
                len(block_tokens & query_token_set) / len(query_token_set)
                if query_token_set
                else 0.0
            )
            if coverage >= config.strong_term_fallback_coverage:
                return True, True
            return False, False

        eligible_targets: list[_Target] = []
        for record, page_number, block in primary:
            passed, used_fallback = _passes_strong_gate(record, block)
            if not passed:
                counts["excluded_strong_term_document"] += 1
                continue
            eligible_targets.append(
                _Target(
                    record=record,
                    page_number=page_number,
                    block=block,
                    in_predicted_material_type=True,
                    strong_term_fallback=used_fallback,
                )
            )

        if config.material_type_policy == "soft_fallback" and material_type_fallback:
            # Only use out-of-type material when primary blocks are insufficient
            # to fill top_k. This preserves hard-filter precision when in-type
            # material is plentiful while allowing recovery from typo/mislabeled
            # material types when the predicted class is missing.
            if len(eligible_targets) < top_k:
                for record, page_number, block in material_type_fallback:
                    passed, used_fallback = _passes_strong_gate(record, block)
                    if not passed:
                        counts["excluded_strong_term_document"] += 1
                        continue
                    eligible_targets.append(
                        _Target(
                            record=record,
                            page_number=page_number,
                            block=block,
                            in_predicted_material_type=False,
                            strong_term_fallback=used_fallback,
                        )
                    )
            else:
                counts["excluded_material_type"] += len(material_type_fallback)
        elif config.material_type_policy == "soft_prior":
            for record, page_number, block in material_type_fallback:
                passed, used_fallback = _passes_strong_gate(record, block)
                if not passed:
                    counts["excluded_strong_term_document"] += 1
                    continue
                eligible_targets.append(
                    _Target(
                        record=record,
                        page_number=page_number,
                        block=block,
                        in_predicted_material_type=False,
                        strong_term_fallback=used_fallback,
                    )
                )

        if not eligible_targets:
            return [], _trace(0, 0)

        corpus = [
            tokenize(target.block.text) or ["__empty__"]
            for target in eligible_targets
        ]
        bm25 = BM25Plus(corpus)
        raw_scores = bm25.get_scores(query_tokens)

        use_fusion = bool(
            (strong_terms and config.strong_term_boost > 0)
            or (
                config.material_type_policy != "hard"
                and config.material_type_boost > 0
            )
            or config.structured_boost > 0
            or config.table_field_boost > 0
        )
        raw_floats = [float(score) for score in raw_scores]
        min_raw = min(raw_floats)
        max_raw = max(raw_floats)
        raw_span = max_raw - min_raw

        scored: list[dict[str, Any]] = []
        for target, raw_float in zip(eligible_targets, raw_floats, strict=True):
            if raw_float <= min_score:
                counts["excluded_below_min_score"] += 1
                continue
            block_tokens = set(tokenize(target.block.text))
            matched_terms = sorted(query_token_set & block_tokens)
            if not matched_terms:
                counts["excluded_no_matched_terms"] += 1
                continue
            # Legacy block-level strong-term gate (document-level already passed
            # in baseline mode; soft modes rely on the coverage fallback above).
            if strong_terms and config.strong_term_policy == "hard":
                block_compact = compact_text(target.block.text)
                doc_compact = self._searchable[target.record.document.document_id]
                if not any(
                    term in block_compact or term in doc_compact for term in strong_terms
                ):
                    counts["excluded_strong_term_block"] += 1
                    continue

            score_components: dict[str, float] = {}
            channel_hits: list[str] = ["bm25"]
            if use_fusion:
                normalized = (
                    1.0 if raw_span <= 1e-12 else (raw_float - min_raw) / raw_span
                )
                final_score = normalized
                score_components["bm25"] = round(raw_float, 6)
                score_components["normalized_bm25"] = round(normalized, 6)

                if strong_terms and config.strong_term_boost > 0:
                    doc_compact = self._searchable[target.record.document.document_id]
                    block_compact = compact_text(target.block.text)
                    doc_hits = sum(1 for term in strong_terms if term in doc_compact)
                    block_hits = sum(1 for term in strong_terms if term in block_compact)
                    strong_ratio = 0.5 * (doc_hits / len(strong_terms)) + 0.5 * (
                        block_hits / len(strong_terms)
                    )
                    if strong_ratio > 0:
                        final_score += config.strong_term_boost * strong_ratio
                        score_components["strong_term"] = round(strong_ratio, 6)
                        channel_hits.append("strong_term_prior")

                if (
                    config.material_type_policy != "hard"
                    and config.material_type_boost > 0
                    and target.in_predicted_material_type
                ):
                    final_score += config.material_type_boost
                    score_components["material_type"] = 1.0
                    channel_hits.append("material_type_prior")

                if config.structured_boost > 0 or config.table_field_boost > 0:
                    structured_score, table_field_score = _structured_scores(
                        target.block,
                        numeric_terms=structured_terms,
                        topic_phrases=topic_phrases,
                    )
                    if structured_score > 0:
                        final_score += config.structured_boost * structured_score
                        score_components["structured"] = round(structured_score, 6)
                        if "structured" not in channel_hits:
                            channel_hits.append("structured")
                    if table_field_score > 0:
                        final_score += config.table_field_boost * table_field_score
                        score_components["table_field"] = round(table_field_score, 6)
                    if structured_score > 0 or table_field_score > 0:
                        counts["structured_boosted_candidates"] += 1

                final_score = round(final_score, 6)
                score_components["total"] = final_score
            else:
                final_score = round(raw_float, 6)
                score_components = {"bm25": final_score, "total": final_score}

            if target.strong_term_fallback:
                counts["strong_term_fallback_candidates"] += 1
            if not target.in_predicted_material_type:
                counts["material_type_fallback_candidates"] += 1

            scored.append(
                {
                    "record": target.record,
                    "page_number": target.page_number,
                    "block": target.block,
                    "score": final_score,
                    "matched_terms": matched_terms,
                    "channel_hits": tuple(channel_hits),
                    "score_components": score_components,
                }
            )

        scored.sort(
            key=lambda item: (
                -item["score"],
                item["record"].document.document_id,
                item["page_number"],
                item["block"].block_id,
            )
        )

        if config.diversity_policy == "none":
            selected = scored[:top_k]
            counts["truncated_by_top_k"] = max(0, len(scored) - len(selected))
        else:
            selected = []
            overflow = []
            group_counts: Counter[Any] = Counter()
            for item in scored:
                if len(selected) >= top_k:
                    break
                if config.diversity_policy == "document":
                    key: Any = (item["record"].document.document_id,)
                else:
                    key = (
                        item["record"].document.document_id,
                        item["block"].block_type,
                    )
                group_counts[key] += 1
                if group_counts[key] > config.diversity_max_per_group:
                    overflow.append(item)
                    counts["diversity_suppressed"] += 1
                    continue
                selected.append(item)
            if config.diversity_backfill and len(selected) < top_k:
                for item in overflow:
                    if len(selected) >= top_k:
                        break
                    selected.append(item)
                    counts["diversity_backfilled"] += 1
            net_suppressed = max(
                0, counts["diversity_suppressed"] - counts["diversity_backfilled"]
            )
            counts["truncated_by_top_k"] = max(
                0, len(scored) - len(selected) - net_suppressed
            )

        candidates: list[RetrievedCandidate] = []
        seen_windows: set[tuple[str, int, tuple[str, ...]]] = set()
        for item in selected:
            record: MaterialRecord = item["record"]
            page_number: int = item["page_number"]
            anchor_block: ParsedBlock = item["block"]
            window_blocks = [anchor_block]
            if config.expand_adjacent_blocks > 0:
                page_blocks = self._page_blocks.get(
                    (record.document.document_id, page_number), []
                )
                anchor_index = next(
                    (
                        index
                        for index, block in enumerate(page_blocks)
                        if block.block_id == anchor_block.block_id
                    ),
                    None,
                )
                if anchor_index is not None:
                    low = max(0, anchor_index - config.expand_adjacent_blocks)
                    high = min(
                        len(page_blocks),
                        anchor_index + config.expand_adjacent_blocks + 1,
                    )
                    window_blocks = list(page_blocks[low:high])
                    while len(window_blocks) > 1 and not window_blocks[0].text.strip():
                        window_blocks = window_blocks[1:]
                    while len(window_blocks) > 1 and not window_blocks[-1].text.strip():
                        window_blocks = window_blocks[:-1]

            block_ids = [block.block_id for block in window_blocks]
            window_key = (
                record.document.document_id,
                page_number,
                tuple(block_ids),
            )
            if window_key in seen_windows:
                counts["deduplicated_candidates"] += 1
                continue
            seen_windows.add(window_key)
            context_expanded = len(window_blocks) > 1
            if context_expanded:
                counts["context_expanded_candidates"] += 1
            candidates.append(
                RetrievedCandidate(
                    document_id=record.document.document_id,
                    page_number=page_number,
                    block_ids=block_ids,
                    source_text="\n".join(block.text for block in window_blocks),
                    score=item["score"],
                    material_type=record.document.material_type
                    or MaterialType.other,  # type: ignore[arg-type]
                    matched_terms=item["matched_terms"],
                    channel_hits=item["channel_hits"],
                    score_components=item["score_components"],
                    anchor_block_id=anchor_block.block_id,
                    anchor_block_type=anchor_block.block_type,
                    context_expanded=context_expanded,
                )
            )

        return candidates, _trace(len(eligible_targets), len(candidates))


def facts_to_search_text(facts: Any) -> str:
    """Serialize validated extraction facts into searchable text."""

    if facts is None:
        return ""
    if hasattr(facts, "model_dump"):
        return json.dumps(facts.model_dump(mode="json"), ensure_ascii=False)
    return json.dumps(facts, ensure_ascii=False, default=str)
