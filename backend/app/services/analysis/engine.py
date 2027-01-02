"""P1-02 analysis engine: real-compatible LLM extraction, retrieval, matching.

The engine implements `AnalysisPort.analyze`. Every document referenced by the
request must have an explicit saved data policy passed to the constructor;
missing or unauthorized policy fails closed before any HTTP request, so an
unauthorized document results in zero LLM network calls.

The deterministic parts (field validation, citation grounding, scoring
normalization, negation guard, certificate/name/date/amount rules, risk/task
generation) never call a model.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from app.core.policy import ExternalProcessingDenied, ensure_external_processing_allowed
from app.ports import AnalysisInput, AnalysisResult
from app.providers.llm.provider import LLMCallResult, LLMRequestError
from app.schemas.document import DataPolicy, Document
from app.schemas.enums import (
    AnalysisStep,
    MatchStatus,
    RequirementCategory,
    RiskSeverity,
    TaskPriority,
)
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult
from app.schemas.parsing import ParsedBlock, ParsedDocument
from app.schemas.pipeline import PipelineSnapshot
from app.schemas.requirement import Requirement
from app.schemas.retrieval_diagnostics import CitationDiagnostic, CitationRejection
from app.schemas.risk import Risk
from app.schemas.task import Task
from app.schemas.validation import (
    EvidenceValidationError,
    normalize_whitespace,
    verify_evidence_ref,
)
from app.services.analysis.llm_schemas import (
    CandidateSelection,
    MatchDecision,
    MaterialExtractionResponse,
    RequirementDraft,
    RequirementExtractionResponse,
)
from app.services.analysis.matching import (
    SUBMISSION_REASONING,
    FilteredEvidence,
    attach_grounded_bbox,
    filter_candidate_evidence,
    has_explicit_counterparty_restriction,
    missing_reasoning,
    normalize_match_status,
)
from app.services.analysis.prompts import load_prompt
from app.services.analysis.retrieval import (
    PRODUCTION_RETRIEVAL_CONFIG,
    EvidenceIndex,
    MaterialRecord,
    facts_to_search_text,
)
from app.services.analysis.retrieval_diagnostics import (
    PRODUCTION_RETRIEVAL_MIN_SCORE,
    RequirementRetrievalDiagnostic,
    RetrievalConfigIdentity,
    build_candidate_diagnostics,
    build_retrieval_config_identity,
)
from app.services.analysis.rules import evaluate_rules

T = TypeVar("T", bound=BaseModel)

MAX_PROMPT_BLOCK_CHARS = 12000


class JSONLLMProvider(Protocol):
    @property
    def provider_name(self) -> str: ...

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_payload: dict[str, Any],
        prompt_version: str,
        response_model: type[T],
        source_documents: Sequence[Document | DataPolicy],
    ) -> LLMCallResult[T]: ...


class PauseRequested(Exception):
    """Raised via the progress callback when the user requested a pause.

    Deliberately not an AnalysisEngineError: the worker treats it as a
    cooperative stop at the next stage/batch boundary, not a failure.
    """


class AnalysisEngineError(RuntimeError):
    """Safe analysis failure with stable code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.safe_message = message
        super().__init__(message)


@dataclass
class AnalysisDiagnostics:
    requirement_candidate_blocks: int = 0
    requirement_selected_blocks: int = 0
    requirement_drafts_received: int = 0
    requirement_drafts_rejected: list[str] = field(default_factory=list)
    requirement_split_count: int = 0
    duplicate_requirements_skipped: int = 0
    material_blocks_processed: int = 0
    material_chunks: int = 0
    material_facts_dropped: int = 0
    material_evidence_dropped: int = 0
    match_citations_dropped: int = 0
    matching_call_failures: int = 0
    chunk_split_count: int = 0
    chunk_skipped: list[str] = field(default_factory=list)
    retrieval_diagnostics: list[RequirementRetrievalDiagnostic] = field(default_factory=list)


@dataclass(frozen=True)
class _BlockEntry:
    page_number: int
    block: ParsedBlock
    block_warnings: list[str]

    def prompt_dict(self) -> dict[str, Any]:
        return {
            "block_id": self.block.block_id,
            "page_number": self.page_number,
            "block_type": self.block.block_type,
            "text": self.block.text,
            "warnings": self.block_warnings,
        }


def _chunk_digest(chunk: Sequence[_BlockEntry]) -> str:
    """Compact, traceable summary of a skipped chunk (pages + block ids)."""

    pages = sorted({entry.page_number for entry in chunk})
    return (
        f"pages={','.join(str(page) for page in pages[:5])}"
        f":blocks={','.join(entry.block.block_id for entry in chunk[:5])}"
    )


def _stable_id(prefix: str, *parts: str) -> str:
    payload = "tendermind:" + ":".join(parts)
    return f"{prefix}_{uuid.uuid5(uuid.NAMESPACE_URL, payload).hex}"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _entry_warning_codes(entry: _BlockEntry) -> list[str]:
    codes = [warning.code for warning in entry.block.warnings]
    if entry.block.table is not None:
        codes.extend(warning.code for warning in entry.block.table.warnings)
    return sorted(set(codes))


def _citation_diagnostic_payload(filtered: FilteredEvidence) -> dict[str, Any]:
    diagnostic = CitationDiagnostic(
        proposed_count=filtered.proposed_count,
        accepted_count=len(filtered.evidence),
        dropped_count=filtered.dropped_count,
        duplicate_ignored_count=filtered.duplicate_ignored_count,
        reason_counts=dict(filtered.reason_counts),
        rejected=[
            CitationRejection(
                document_id=event.document_id,
                page_number=event.page_number,
                block_ids=list(event.block_ids),
                reason_code=event.reason_code,  # type: ignore[arg-type]
                candidate_rank=event.candidate_rank,
            )
            for event in filtered.rejection_events
        ],
    )
    return diagnostic.model_dump(mode="json")


def _iter_block_entries(document: ParsedDocument) -> list[_BlockEntry]:
    entries: list[_BlockEntry] = []
    for page in document.pages:
        page_warning_codes = [
            warning.code for warning in page.warnings if warning.severity != "info"
        ]
        for block in page.blocks:
            if not block.text.strip():
                continue
            warning_codes = [warning.code for warning in block.warnings]
            if block.table is not None:
                warning_codes.extend(warning.code for warning in block.table.warnings)
            warning_codes.extend(page_warning_codes)
            entries.append(
                _BlockEntry(
                    page_number=page.page_number,
                    block=block,
                    block_warnings=sorted(set(warning_codes)),
                )
            )
    return entries


def _chunk_entries(
    entries: list[_BlockEntry], max_chars: int = MAX_PROMPT_BLOCK_CHARS
) -> list[list[_BlockEntry]]:
    chunks: list[list[_BlockEntry]] = []
    current: list[_BlockEntry] = []
    current_chars = 0
    for entry in entries:
        serialized_len = len(json.dumps(entry.prompt_dict(), ensure_ascii=False))
        if current and current_chars + serialized_len > max_chars:
            chunks.append(current)
            current = []
            current_chars = 0
        current.append(entry)
        current_chars += serialized_len
    if current:
        chunks.append(current)
    return chunks


_SCORING_TEXT_RE = re.compile(r"得\s*\d+(?:\.\d+)?\s*分|扣\s*\d+(?:\.\d+)?\s*分|加分|评分|分值")
# Deontic cues: a genuine bidder obligation in the source text. Presence of any
# cue keeps a piece even when it starts with an informational field label.
_DEONTIC_CUE_RE = re.compile(
    r"应|须|必须|不得|禁止|提供|提交|具备|具有|满足|符合|承诺|缴纳|交纳|上传|附上|出具|加盖|盖章|签字|填写|填报"
)
# Front-table / front-matter field labels that merely state project background
# (who the current purchaser is, its contact, funding source, ...). A short
# "label：value" piece with no deontic cue is a context fact, not a requirement
# to be matched against enterprise materials. Longer labels first for the
# alternation.
_INFORMATIONAL_FIELD_LABELS = (
    "采购代理机构",
    "招标代理机构",
    "采购人信息",
    "项目联系人",
    "联系电话",
    "联系方式",
    "资金来源",
    "项目编号",
    "采购方式",
    "通讯地址",
    "通信地址",
    "采购人",
    "招标人",
    "代理机构",
    "联系人",
    "电话",
    "传真",
    "地址",
    "邮编",
)
_INFORMATIONAL_FIELD_RE = re.compile(
    r"^(?:[\d\s|、.．\-]*)"
    r"(?:" + "|".join(_INFORMATIONAL_FIELD_LABELS) + r")(?:[\s|：:，,、]|$)"
)
# Pure format placeholders such as "（格式自拟）" / "（格式见附件）", optionally
# preceded by a short template heading with no deontic cue, e.g.
# "承诺函（格式自拟）". These are bid-file format items, not checkable
# qualifications against enterprise materials.
_FORMAT_PLACEHOLDER_RE = re.compile(
    r"^[（(\[]?(?:格式自拟|自拟格式|格式见附件|格式见附表|格式|见附件|详见附件)[）)\]]?。?$"
)
_FORMAT_PLACEHOLDER_HEADING_RE = re.compile(
    r"^[^。；\s]{1,30}[（(](?:格式自拟|自拟格式|格式见附件|格式见附表)[）)]。?$"
)


def is_informational_field_piece(piece: str) -> bool:
    """True for short front-table ``label：value`` pieces with no bidder duty.

    Deliberately conservative: any deontic cue in the piece, or a long piece,
    keeps it as a requirement candidate.
    """

    normalized = normalize_whitespace(piece)
    if not normalized or len(normalized) > 80:
        return False
    if _DEONTIC_CUE_RE.search(normalized):
        return False
    return bool(_INFORMATIONAL_FIELD_RE.match(normalized))


# Strong duty verbs for template-heading detection. A bare heading such as
# "履行合同所必须的设备和专业技术能力承诺函" contains "必须/承诺" only as part of
# a noun phrase, so duty detection here requires an actual duty verb phrase.
_STRONG_DUTY_RE = re.compile(
    r"须提供|须提交|须具备|须满足|须符合|应提供|应提交|应具备|应满足|应符合|"
    r"必须提供|必须提交|提供|提交|具备|缴纳|交纳|上传|加盖|盖章|出具|附上|附后|填写|填报"
)
_TEMPLATE_NOUN_RE = re.compile(r"承诺函|声明函|承诺书")


def _has_strong_duty(text: str) -> bool:
    probe = _TEMPLATE_NOUN_RE.sub("", text)
    return bool(_STRONG_DUTY_RE.search(probe))


def is_format_placeholder_piece(piece: str) -> bool:
    """True when a piece is only a bid-format placeholder (no bidder duty)."""

    normalized = normalize_whitespace(piece)
    if not normalized or len(normalized) > 40:
        return False
    if _has_strong_duty(normalized):
        return False
    return bool(
        _FORMAT_PLACEHOLDER_RE.match(normalized) or _FORMAT_PLACEHOLDER_HEADING_RE.match(normalized)
    )


# --- P1-lite condition metadata -------------------------------------------------
# Deterministically derived (never trusted from the extraction LLM) and stored
# in the existing free-form ``condition`` dict, so no schema/DB migration is
# needed. Unknown means "no deterministic signal"; consumers must fall back to
# textual analysis rather than treating unknown as unrestricted.
_ENTITY_ROLES = {"current_purchaser", "performance_buyer", "unknown"}
_SOURCE_SECTIONS = {"front_table", "format_template", "unknown"}
_PERFORMANCE_CUE_RE = re.compile(
    r"业绩|类似项目|项目案例|合同协议|中标通知|项目经验|验收证明|验收报告"
)
_FRONT_TABLE_HEADING_RE = re.compile(r"前附表|前简表")
_CHAPTER_HEADING_RE = re.compile(r"^第[一二三四五六七八九十\d]+[章节篇]")


def _derive_entity_role(piece: str) -> str:
    """Entity role of the counterparty a requirement piece talks about.

    ``current_purchaser``: the piece explicitly restricts the counterparty
    (e.g. "与采购人签订的合同"); the matched evidence buyer must be the
    current purchaser. ``performance_buyer``: the piece seeks past
    performance, whose buyer is a historical counterparty and is unrestricted
    unless explicitly restricted. Otherwise ``unknown``.
    """

    if has_explicit_counterparty_restriction(piece):
        return "current_purchaser"
    if _PERFORMANCE_CUE_RE.search(piece):
        return "performance_buyer"
    return "unknown"


def _is_section_heading_block(block: Any) -> bool:
    text = normalize_whitespace(block.text)
    if not text or len(text) > 40:
        return False
    if block.block_type == "heading":
        return True
    if _CHAPTER_HEADING_RE.match(text):
        return True
    # Local pdfplumber parsing emits no heading blocks; a short duty-free
    # block naming the front table is still a reliable section marker.
    return bool(_FRONT_TABLE_HEADING_RE.search(text)) and not _has_strong_duty(text)


def _derive_source_section(document: ParsedDocument, block_ids: Sequence[str]) -> str:
    """Section the cited blocks sit in, from preceding heading blocks."""

    wanted = set(block_ids)
    current = "unknown"
    for page in document.pages:
        for block in page.blocks:
            if block.block_id in wanted:
                return current
            if _is_section_heading_block(block):
                current = (
                    "front_table"
                    if _FRONT_TABLE_HEADING_RE.search(normalize_whitespace(block.text))
                    else "unknown"
                )
    return current


def requirement_condition_metadata(condition: Any) -> tuple[str, str]:
    """Read (entity_role, source_section) from a condition dict, whitelisted."""

    if not isinstance(condition, dict):
        return "unknown", "unknown"
    role = condition.get("entity_role")
    section = condition.get("source_section")
    return (
        role if isinstance(role, str) and role in _ENTITY_ROLES else "unknown",
        section if isinstance(section, str) and section in _SOURCE_SECTIONS else "unknown",
    )


_COMPOUND_SPLIT_RE = re.compile(
    r"[。；;\n]+|[，,]\s*(?:并|且|同时)?(?=应?提供|具备|具有|提交|附上|承诺|满足)"
)


def split_source_text(source_text: str) -> list[str]:
    """Deterministically split clear compound punctuation into contiguous pieces."""

    pieces: list[str] = []
    last = 0
    for match in _COMPOUND_SPLIT_RE.finditer(source_text):
        piece = source_text[last : match.start()].strip()
        if piece:
            pieces.append(piece)
        last = match.end()
    tail = source_text[last:].strip()
    if tail:
        pieces.append(tail)
    # Keep single piece untouched (including punctuation); only split if every
    # piece is a non-trivial contiguous fragment of the original text.
    if len(pieces) <= 1:
        return [source_text]
    normalized_source = normalize_whitespace(source_text)
    cleaned = [piece for piece in pieces if len(normalize_whitespace(piece)) >= 2]
    if any(normalize_whitespace(piece) not in normalized_source for piece in cleaned):
        return [source_text]
    return cleaned


class AnalysisEngine:
    def __init__(
        self,
        provider: JSONLLMProvider,
        *,
        document_policies: Mapping[str, Document | DataPolicy],
        retrieval_top_k: int = 6,
        max_prompt_block_chars: int = MAX_PROMPT_BLOCK_CHARS,
        progress_callback: Callable[[str], None] | None = None,
        retriever_factory: Callable[[list[MaterialRecord]], Any] | None = None,
        pipeline_snapshot: PipelineSnapshot | None = None,
    ) -> None:
        self.provider = provider
        self._document_policies = dict(document_policies)
        self._retriever_factory = retriever_factory
        self._pipeline_snapshot = pipeline_snapshot
        if pipeline_snapshot is not None:
            retrieval_top_k = pipeline_snapshot.effective.retrieval_params.top_k
        self._retrieval_top_k = retrieval_top_k
        self._max_prompt_chars = max_prompt_block_chars
        # Optional sub-stage progress hook (worker persists job status +
        # heartbeat). Callback failures must never fail the analysis.
        self._progress_callback = progress_callback

    def _progress(self, step: str) -> None:
        if self._progress_callback is None:
            return
        try:
            self._progress_callback(step)
        except PauseRequested:
            raise
        except Exception:  # noqa: BLE001 - progress is best-effort only
            pass

    def _run_chunks_with_split(
        self,
        chunks: Sequence[list[_BlockEntry]],
        process: Callable[[list[_BlockEntry]], None],
        *,
        stage: str,
        provider_runs: list[Any],
        diagnostics: AnalysisDiagnostics,
    ) -> None:
        """Call ``process`` per chunk; split failing chunks, skip failing single blocks.

        Only provider failures (``LLMRequestError``) are isolated: application
        errors still propagate so real bugs are not swallowed. Failed attempts
        keep their run metadata for observability.
        """

        def run_chunk(chunk: list[_BlockEntry]) -> None:
            try:
                process(chunk)
            except LLMRequestError as exc:
                if getattr(exc, "run", None) is not None:
                    provider_runs.append(exc.run)
                if len(chunk) <= 1:
                    diagnostics.chunk_skipped.append(
                        f"chunk_skipped:{stage}:{_chunk_digest(chunk)}"
                    )
                    return
                diagnostics.chunk_split_count += 1
                mid = len(chunk) // 2
                run_chunk(chunk[:mid])
                run_chunk(chunk[mid:])

        for chunk in chunks:
            run_chunk(chunk)

    def _policy_for(self, document_id: str) -> Document | DataPolicy:
        policy = self._document_policies.get(document_id)
        if policy is None:
            # Fail closed: a parsed document without its saved policy is not
            # allowed to leave the machine.
            raise ExternalProcessingDenied(document_id, "llm")
        ensure_external_processing_allowed(policy, target="llm")
        return policy

    def _preflight(self, request: AnalysisInput) -> list[Document | DataPolicy]:
        policies: list[Document | DataPolicy] = []
        for document in [request.tender, *request.enterprise_materials]:
            policies.append(self._policy_for(document.document_id))
        return policies

    def _build_analysis_index(
        self,
        request: AnalysisInput,
        extractions: Mapping[str, MaterialExtractionResponse],
    ) -> tuple[Any, RetrievalConfigIdentity]:
        records = [
            MaterialRecord(
                project_id=request.project.id,
                document=document,
                facts_summary=facts_to_search_text(extractions.get(document.document_id)),
            )
            for document in request.enterprise_materials
        ]
        if self._retriever_factory is not None:
            index = self._retriever_factory(records)
        else:
            index = EvidenceIndex(records, config=PRODUCTION_RETRIEVAL_CONFIG)
        base_config = getattr(index, "base_retrieval_config", PRODUCTION_RETRIEVAL_CONFIG)
        extra_payload: dict[str, Any] = {}
        if self._pipeline_snapshot is not None:
            extra_payload["pipeline_snapshot_hash"] = self._pipeline_snapshot.effective_config_hash
            extra_payload["pipeline_preset_id"] = self._pipeline_snapshot.preset_id
            extra_payload["pipeline_customized"] = self._pipeline_snapshot.customized
        config_identity = build_retrieval_config_identity(
            base_config,
            top_k=self._retrieval_top_k,
            min_score=PRODUCTION_RETRIEVAL_MIN_SCORE,
            # Production matching always feeds extracted material facts into
            # the retrieval base channel; the switch is recorded per job.
            facts_summary_enabled=True,
            facts_version=load_prompt("extract_materials").version,
            extra_payload=extra_payload,
        )
        return index, config_identity

    def analyze(self, request: AnalysisInput) -> AnalysisResult:
        result, _ = self.analyze_with_diagnostics(request)
        return result

    def extract_requirements(
        self, request: AnalysisInput
    ) -> tuple[list[Requirement], list[Any], AnalysisDiagnostics]:
        diagnostics = AnalysisDiagnostics()
        tender_policy = self._preflight(request)[0]
        provider_runs: list[Any] = []
        requirements = self._extract_requirements(
            request, tender_policy, provider_runs, diagnostics
        )
        return requirements, provider_runs, diagnostics

    def extract_materials(
        self, request: AnalysisInput
    ) -> tuple[dict[str, MaterialExtractionResponse], list[Any], AnalysisDiagnostics]:
        diagnostics = AnalysisDiagnostics()
        self._preflight(request)
        provider_runs: list[Any] = []
        extractions = self._extract_materials(request, provider_runs, diagnostics)
        return extractions, provider_runs, diagnostics

    def match_requirements(
        self,
        request: AnalysisInput,
        requirements: list[Requirement],
        extractions: Mapping[str, MaterialExtractionResponse],
    ) -> tuple[list[MatchResult], list[Any], AnalysisDiagnostics]:
        """Match supplied (e.g. golden-scoped) requirements against project materials.

        Used by the evaluation harness with pre-extracted material facts so
        repeated matching cases share the same extraction outputs.
        """

        diagnostics = AnalysisDiagnostics()
        self._preflight(request)
        provider_runs: list[Any] = []
        material_types = {
            document.document_id: (
                document.material_type.value if document.material_type is not None else ""
            )
            for document in request.enterprise_materials
        }
        index, config_identity = self._build_analysis_index(request, extractions)
        parsed_docs: dict[str, ParsedDocument] = {
            request.tender.document_id: request.tender,
            **{doc.document_id: doc for doc in request.enterprise_materials},
        }
        matches = self._match_requirements(
            request,
            requirements,
            index,
            config_identity,
            parsed_docs,
            dict(extractions),
            material_types,
            provider_runs,
            diagnostics,
        )
        return matches, provider_runs, diagnostics

    def analyze_with_diagnostics(
        self, request: AnalysisInput
    ) -> tuple[AnalysisResult, AnalysisDiagnostics]:
        diagnostics = AnalysisDiagnostics()
        tender_policy = self._preflight(request)[0]
        # Note: `_preflight` authorizes every document before any provider call.
        provider_runs: list[Any] = []

        requirements = self._extract_requirements(
            request, tender_policy, provider_runs, diagnostics
        )
        self._progress(AnalysisStep.extracting_materials.value)
        extractions = self._extract_materials(request, provider_runs, diagnostics)
        self._progress(AnalysisStep.retrieving_evidence.value)

        material_types = {
            document.document_id: (
                document.material_type.value if document.material_type is not None else ""
            )
            for document in request.enterprise_materials
        }
        index, config_identity = self._build_analysis_index(request, extractions)
        parsed_docs: dict[str, ParsedDocument] = {
            request.tender.document_id: request.tender,
            **{doc.document_id: doc for doc in request.enterprise_materials},
        }
        matches = self._match_requirements(
            request,
            requirements,
            index,
            config_identity,
            parsed_docs,
            extractions,
            material_types,
            provider_runs,
            diagnostics,
        )
        risks, tasks = self._generate_risks_and_tasks(request, requirements, matches)
        result = AnalysisResult(
            requirements=requirements,
            matches=matches,
            risks=risks,
            tasks=tasks,
            provider_runs=provider_runs,
        )
        return result, diagnostics

    # ------------------------------------------------------------------
    # Requirement extraction (two stages: candidates -> atomic extraction)
    # ------------------------------------------------------------------
    def _extract_requirements(
        self,
        request: AnalysisInput,
        tender_policy: Document | DataPolicy,
        provider_runs: list[Any],
        diagnostics: AnalysisDiagnostics,
    ) -> list[Requirement]:
        entries = _iter_block_entries(request.tender)
        diagnostics.requirement_candidate_blocks = len(entries)
        if not entries:
            return []

        selection_prompt = load_prompt("select_requirements")
        extraction_prompt = load_prompt("extract_requirements")
        selected_entries: list[_BlockEntry] = []

        def process_selection(chunk: list[_BlockEntry]) -> None:
            self._progress(AnalysisStep.extracting_requirements.value)
            call = self.provider.complete_json(
                system_prompt=selection_prompt.text,
                user_payload={
                    "document_id": request.tender.document_id,
                    "candidate_blocks": [entry.prompt_dict() for entry in chunk],
                },
                prompt_version=selection_prompt.version,
                response_model=CandidateSelection,
                source_documents=[tender_policy],
            )
            provider_runs.append(call.run)
            chunk_ids = {entry.block.block_id for entry in chunk}
            unknown = [block_id for block_id in call.value.block_ids if block_id not in chunk_ids]
            valid_ids = [block_id for block_id in call.value.block_ids if block_id in chunk_ids]
            if unknown and not valid_ids:
                # A selection containing only invented IDs is not trusted;
                # fall back to the chunk so requirements are not silently lost.
                diagnostics.requirement_drafts_rejected.append(
                    f"selection_unknown_block_ids:{','.join(unknown[:5])}"
                )
                selected_entries.extend(chunk)
            elif not call.value.block_ids:
                return
            else:
                wanted = set(valid_ids)
                selected_entries.extend(entry for entry in chunk if entry.block.block_id in wanted)

        self._run_chunks_with_split(
            _chunk_entries(entries, self._max_prompt_chars),
            process_selection,
            stage="select_requirements",
            provider_runs=provider_runs,
            diagnostics=diagnostics,
        )

        # Deduplicate selected blocks while preserving document order.
        selected_entries = list(
            {entry.block.block_id: entry for entry in selected_entries}.values()
        )
        diagnostics.requirement_selected_blocks = len(selected_entries)
        if not selected_entries:
            return []

        requirements: list[Requirement] = []
        seen_ids: set[str] = set()

        def process_extraction(chunk: list[_BlockEntry]) -> None:
            self._progress(AnalysisStep.extracting_requirements.value)
            call = self.provider.complete_json(
                system_prompt=extraction_prompt.text,
                user_payload={
                    "document_id": request.tender.document_id,
                    "document_pages": [
                        {"page_number": page.page_number, "page_count": request.tender.page_count}
                        for page in request.tender.pages
                    ],
                    "selected_blocks": [entry.prompt_dict() for entry in chunk],
                },
                prompt_version=extraction_prompt.version,
                response_model=RequirementExtractionResponse,
                source_documents=[tender_policy],
            )
            provider_runs.append(call.run)
            diagnostics.requirement_drafts_received += len(call.value.requirements)
            allowed_block_ids = {entry.block.block_id for entry in chunk}
            for draft in call.value.requirements:
                built = self._validate_requirement_draft(
                    draft, request, diagnostics, allowed_block_ids
                )
                for requirement in built:
                    # Stable IDs are based on (page, normalized source_text), so
                    # the same model sentence cited with a different block span
                    # produces the same ID. Drop duplicates here to keep the
                    # AnalysisResult contract (unique requirement/match IDs) valid.
                    if requirement.id in seen_ids:
                        diagnostics.duplicate_requirements_skipped += 1
                        continue
                    seen_ids.add(requirement.id)
                    requirements.append(requirement)

        self._run_chunks_with_split(
            _chunk_entries(selected_entries, self._max_prompt_chars),
            process_extraction,
            stage="extract_requirements",
            provider_runs=provider_runs,
            diagnostics=diagnostics,
        )
        return requirements

    def _requirement_warning_codes(
        self, document: ParsedDocument, page_number: int, block_ids: list[str]
    ) -> list[str]:
        page = next(page for page in document.pages if page.page_number == page_number)
        block_id_set = set(block_ids)
        warnings: set[str] = {
            f"page_warning:{warning.code}"
            for warning in page.warnings
            if warning.severity != "info"
        }
        for block in page.blocks:
            if block.block_id not in block_id_set:
                continue
            if block.block_type == "table" or block.table is not None:
                warnings.add("table_block_requires_manual_review")
            warnings.update(f"block_warning:{warning.code}" for warning in block.warnings)
            if block.table is not None:
                warnings.update(f"table_warning:{warning.code}" for warning in block.table.warnings)
        return sorted(warnings)

    def _validate_requirement_draft(
        self,
        draft: RequirementDraft,
        request: AnalysisInput,
        diagnostics: AnalysisDiagnostics,
        allowed_block_ids: set[str],
    ) -> list[Requirement]:
        if draft.document_id != request.tender.document_id:
            diagnostics.requirement_drafts_rejected.append(
                f"{draft.name}: document_id {draft.document_id!r} is not tender document"
            )
            return []
        if any(block_id not in allowed_block_ids for block_id in draft.block_ids):
            diagnostics.requirement_drafts_rejected.append(
                f"{draft.name}: cites block_id not present in provided candidate_blocks"
            )
            return []
        # LLM output may repeat a candidate block id; dedupe in order so the
        # EvidenceRef uniqueness validator cannot abort the whole run.
        block_ids = list(dict.fromkeys(draft.block_ids))
        source = EvidenceRef(
            document_id=draft.document_id,
            page_number=draft.page_number,
            block_ids=block_ids,
            source_text=draft.source_text,
        )
        try:
            verify_evidence_ref(source, [request.tender])
        except EvidenceValidationError as exc:
            diagnostics.requirement_drafts_rejected.append(f"{draft.name}: {exc}")
            return []

        category = draft.category
        mandatory = draft.mandatory
        warnings = list(draft.extraction_warnings)
        warnings.extend(
            self._requirement_warning_codes(request.tender, draft.page_number, block_ids)
        )
        if category == RequirementCategory.scoring:
            if mandatory:
                warnings.append("scoring_mandatory_normalized_to_false")
                mandatory = False
        elif _SCORING_TEXT_RE.search(draft.source_text) or _SCORING_TEXT_RE.search(
            draft.description
        ):
            if mandatory or category != RequirementCategory.scoring:
                warnings.append("scoring_item_normalized")
            category = RequirementCategory.scoring
            mandatory = False

        pieces = split_source_text(draft.source_text)
        if len(pieces) > 1:
            diagnostics.requirement_split_count += len(pieces) - 1
            warnings.append("compound_requirement_split")
        placeholder_flags = [is_format_placeholder_piece(piece) for piece in pieces]
        has_placeholder = any(placeholder_flags)
        requirements: list[Requirement] = []
        for index, piece in enumerate(pieces, start=1):
            # Front-table identity/contact/project-admin field values are
            # project context facts, not bidder obligations (e.g. the current
            # purchaser or its contact in the tender front table). Dropping
            # them here prevents false "mismatch" verdicts when the same field
            # label carries a different entity role in past-performance proof.
            if is_informational_field_piece(piece):
                diagnostics.requirement_drafts_rejected.append(
                    f"{draft.name}: informational_front_table_field piece={piece!r}"
                )
                continue
            piece_category = category
            piece_mandatory = mandatory
            piece_warnings = warnings
            is_format_piece = placeholder_flags[index - 1] or (
                has_placeholder
                and not _has_strong_duty(piece)
                and len(normalize_whitespace(piece)) <= 60
            )
            if is_format_piece:
                # Bid-format template fragments (heading and/or placeholder)
                # belong to submission handling, not qualification checks
                # against enterprise materials.
                piece_category = RequirementCategory.submission
                piece_mandatory = False
                piece_warnings = [
                    *warnings,
                    "format_placeholder_routed_to_submission",
                ]
            piece_source = EvidenceRef(
                document_id=source.document_id,
                page_number=source.page_number,
                block_ids=list(source.block_ids),
                source_text=piece,
            )
            try:
                verify_evidence_ref(piece_source, [request.tender])
            except EvidenceValidationError as exc:
                diagnostics.requirement_drafts_rejected.append(f"{draft.name}: {exc}")
                continue
            piece_source = attach_grounded_bbox(
                piece_source, {request.tender.document_id: request.tender}
            )
            if len(pieces) > 1:
                name = f"{draft.name}（拆分{index}）"
                description = piece
            else:
                name = draft.name
                description = draft.description
            requirement_id = _stable_id(
                "req",
                request.project.id,
                request.tender.document_id,
                str(piece_source.page_number),
                normalize_whitespace(piece),
            )
            # P1-lite: deterministic role/section metadata in the existing
            # condition dict. LLM-provided entity_role/source_section values
            # are overwritten; unrelated condition keys are preserved. Each
            # piece gets its own dict (no shared mutable condition).
            piece_condition = {
                **(draft.condition or {}),
                "entity_role": _derive_entity_role(piece),
                "source_section": (
                    "format_template"
                    if is_format_piece
                    else _derive_source_section(request.tender, piece_source.block_ids)
                ),
            }
            requirements.append(
                Requirement(
                    id=requirement_id,
                    project_id=request.project.id,
                    category=piece_category,
                    name=name,
                    description=description,
                    mandatory=piece_mandatory,
                    condition=piece_condition,
                    source=piece_source,
                    extraction_warnings=sorted(set(piece_warnings)),
                )
            )
        return requirements

    # ------------------------------------------------------------------
    # Enterprise material fact extraction
    # ------------------------------------------------------------------
    def _extract_materials(
        self,
        request: AnalysisInput,
        provider_runs: list[Any],
        diagnostics: AnalysisDiagnostics,
    ) -> dict[str, MaterialExtractionResponse]:
        prompt = load_prompt("extract_materials")
        extractions: dict[str, MaterialExtractionResponse] = {}
        for material in request.enterprise_materials:
            entries = _iter_block_entries(material)
            diagnostics.material_blocks_processed += len(entries)
            if not entries:
                continue
            policy = self._policy_for(material.document_id)
            merged = MaterialExtractionResponse(document_id=material.document_id)

            def process_material_chunk(chunk: list[_BlockEntry]) -> None:
                nonlocal merged
                self._progress(AnalysisStep.extracting_materials.value)
                diagnostics.material_chunks += 1
                call = self.provider.complete_json(
                    system_prompt=prompt.text,
                    user_payload={
                        "document_id": material.document_id,
                        "file_name": material.file_name,
                        "material_type": (
                            material.material_type.value if material.material_type else None
                        ),
                        "blocks": [entry.prompt_dict() for entry in chunk],
                    },
                    prompt_version=prompt.version,
                    response_model=MaterialExtractionResponse,
                    source_documents=[policy],
                )
                provider_runs.append(call.run)
                chunk_value = self._validate_material_extraction(
                    call.value, material, request, diagnostics
                )
                if chunk_value is not None:
                    merged = self._merge_material_extractions(merged, chunk_value)

            self._run_chunks_with_split(
                _chunk_entries(entries, self._max_prompt_chars),
                process_material_chunk,
                stage="extract_materials",
                provider_runs=provider_runs,
                diagnostics=diagnostics,
            )
            extractions[material.document_id] = merged
        return extractions

    def _validate_refs_for_material(
        self,
        refs: list[EvidenceRef],
        material: ParsedDocument,
        diagnostics: AnalysisDiagnostics,
    ) -> list[EvidenceRef]:
        valid: list[EvidenceRef] = []
        seen: set[tuple[int, tuple[str, ...], str]] = set()
        for ref in refs:
            if ref.document_id != material.document_id:
                diagnostics.material_evidence_dropped += 1
                continue
            try:
                verify_evidence_ref(ref, [material])
            except EvidenceValidationError:
                diagnostics.material_evidence_dropped += 1
                continue
            key = (ref.page_number, tuple(ref.block_ids), normalize_whitespace(ref.source_text))
            if key in seen:
                continue
            seen.add(key)
            valid.append(attach_grounded_bbox(ref, {material.document_id: material}))
        return valid

    def _validate_material_extraction(
        self,
        value: MaterialExtractionResponse,
        material: ParsedDocument,
        request: AnalysisInput,
        diagnostics: AnalysisDiagnostics,
    ) -> MaterialExtractionResponse | None:
        if value.document_id != material.document_id:
            diagnostics.material_facts_dropped += 1
            return None

        def validate_list(items: list[Any]) -> list[Any]:
            kept: list[Any] = []
            for item in items:
                refs = self._validate_refs_for_material(item.evidence, material, diagnostics)
                if not refs:
                    diagnostics.material_facts_dropped += 1
                    continue
                kept.append(item.model_copy(update={"evidence": refs}))
            return kept

        identity_refs = self._validate_refs_for_material(
            value.identity_evidence, material, diagnostics
        )
        has_identity = bool(value.company_name or value.credit_code or value.legal_representative)
        if has_identity and not identity_refs:
            diagnostics.material_facts_dropped += 1
            company_name = None
            credit_code = None
            legal_representative = None
        else:
            company_name = value.company_name
            credit_code = value.credit_code
            legal_representative = value.legal_representative
        return MaterialExtractionResponse(
            document_id=material.document_id,
            company_name=company_name,
            credit_code=credit_code,
            legal_representative=legal_representative,
            identity_evidence=identity_refs,
            certificates=validate_list(value.certificates),
            projects=validate_list(value.projects),
            personnel=validate_list(value.personnel),
            financial_reports=validate_list(value.financial_reports),
            technical_parameters=validate_list(value.technical_parameters),
            notes=list(value.notes),
        )

    @staticmethod
    def _merge_material_extractions(
        left: MaterialExtractionResponse, right: MaterialExtractionResponse
    ) -> MaterialExtractionResponse:
        return MaterialExtractionResponse(
            document_id=left.document_id,
            company_name=left.company_name or right.company_name,
            credit_code=left.credit_code or right.credit_code,
            legal_representative=left.legal_representative or right.legal_representative,
            identity_evidence=[*left.identity_evidence, *right.identity_evidence],
            certificates=[*left.certificates, *right.certificates],
            projects=[*left.projects, *right.projects],
            personnel=[*left.personnel, *right.personnel],
            financial_reports=[*left.financial_reports, *right.financial_reports],
            technical_parameters=[
                *left.technical_parameters,
                *right.technical_parameters,
            ],
            notes=[*left.notes, *right.notes],
        )

    # ------------------------------------------------------------------
    # Matching and deterministic rules
    # ------------------------------------------------------------------
    def _match_requirements(
        self,
        request: AnalysisInput,
        requirements: list[Requirement],
        index: EvidenceIndex,
        config_identity: RetrievalConfigIdentity,
        parsed_docs: dict[str, ParsedDocument],
        extractions: dict[str, MaterialExtractionResponse],
        material_types: dict[str, str],
        provider_runs: list[Any],
        diagnostics: AnalysisDiagnostics,
    ) -> list[MatchResult]:
        match_prompt = load_prompt("match_evidence")
        matches: list[MatchResult] = []
        policy_cache = {
            document.document_id: self._document_policies[document.document_id]
            for document in request.enterprise_materials
        }
        tender_policy = self._document_policies[request.tender.document_id]
        # Retrieval runs per-requirement inside the loop below, immediately
        # before each match call; reporting "matching" from here is the
        # closest available sub-step signal.
        self._progress(AnalysisStep.matching.value)

        for requirement in requirements:
            self._progress(AnalysisStep.matching.value)
            match_id = _stable_id("match", request.project.id, requirement.id)
            if requirement.category == RequirementCategory.submission:
                diagnostics.retrieval_diagnostics.append(
                    RequirementRetrievalDiagnostic(
                        requirement_id=requirement.id,
                        match_id=match_id,
                        requirement_category=requirement.category.value,
                        requirement_mandatory=requirement.mandatory,
                        route="submission_route",
                        config=config_identity,
                        latency_ms=0,
                        trace=None,
                        candidates=[],
                    )
                )
                run = self._zero_call_run(
                    provider_name="deterministic_router",
                    model_name="manual_submission_route",
                    prompt_version="router_v1",
                    input_payload={"requirement_id": requirement.id, "route": "submission"},
                    output_payload={"status": MatchStatus.pending_review.value},
                )
                provider_runs.append(run)
                matches.append(
                    MatchResult(
                        id=match_id,
                        requirement_id=requirement.id,
                        status=MatchStatus.pending_review,
                        reasoning=SUBMISSION_REASONING,
                        evidence=[],
                        rule_results=[],
                        requires_human_review=True,
                        provider=run.provider,
                        model=run.model,
                        prompt_version=run.prompt_version,
                        provider_run_id=run.id,
                    )
                )
                continue

            retrieval_started = time.perf_counter()
            candidates, retrieval_trace = index.search_with_trace(
                project_id=request.project.id,
                requirement=requirement,
                top_k=self._retrieval_top_k,
                min_score=PRODUCTION_RETRIEVAL_MIN_SCORE,
            )
            retrieval_latency_ms = max(
                0, int(round((time.perf_counter() - retrieval_started) * 1000))
            )
            retrieval_record = RequirementRetrievalDiagnostic(
                requirement_id=requirement.id,
                match_id=match_id,
                requirement_category=requirement.category.value,
                requirement_mandatory=requirement.mandatory,
                route="retrieved",
                config=config_identity,
                latency_ms=retrieval_latency_ms,
                trace=retrieval_trace.to_dict(),
                candidates=build_candidate_diagnostics(candidates),
            )
            diagnostics.retrieval_diagnostics.append(retrieval_record)
            if not candidates:
                run = self._zero_call_run(
                    provider_name="deterministic_retrieval",
                    model_name="bm25_no_candidates",
                    prompt_version=match_prompt.version,
                    input_payload={
                        "requirement": requirement.model_dump(mode="json"),
                        "candidates": [],
                    },
                    output_payload={"status": MatchStatus.missing.value},
                )
                provider_runs.append(run)
                matches.append(
                    MatchResult(
                        id=match_id,
                        requirement_id=requirement.id,
                        status=MatchStatus.missing,
                        reasoning=missing_reasoning(),
                        evidence=[],
                        rule_results=[],
                        requires_human_review=False,
                        provider=run.provider,
                        model=run.model,
                        prompt_version=run.prompt_version,
                        provider_run_id=run.id,
                    )
                )
                continue

            unique_doc_ids = list(dict.fromkeys(candidate.document_id for candidate in candidates))
            source_documents: list[Document | DataPolicy] = [tender_policy]
            source_documents.extend(policy_cache[doc_id] for doc_id in unique_doc_ids)
            entity_role, source_section = requirement_condition_metadata(requirement.condition)
            payload = {
                "requirement": {
                    "requirement_id": requirement.id,
                    "name": requirement.name,
                    "description": requirement.description,
                    "category": requirement.category.value,
                    "mandatory": requirement.mandatory,
                    "source_text": requirement.source.source_text,
                    "page_number": requirement.source.page_number,
                    "extraction_warnings": list(requirement.extraction_warnings),
                    "condition": requirement.condition,
                    "entity_role": entity_role,
                    "source_section": source_section,
                },
                "candidates": [candidate.to_prompt_dict() for candidate in candidates],
            }
            try:
                call = self.provider.complete_json(
                    system_prompt=match_prompt.text,
                    user_payload=payload,
                    prompt_version=match_prompt.version,
                    response_model=MatchDecision,
                    source_documents=source_documents,
                )
            except LLMRequestError as exc:
                diagnostics.matching_call_failures += 1
                run = exc.run
                provider_runs.append(run)
                matches.append(
                    MatchResult(
                        id=match_id,
                        requirement_id=requirement.id,
                        status=MatchStatus.pending_review,
                        reasoning=(
                            f"LLM 匹配调用失败（{run.error_code}：{run.error_message}），"
                            "未生成自动结论，转人工复核。"
                        ),
                        evidence=[],
                        rule_results=[],
                        requires_human_review=True,
                        provider=run.provider,
                        model=run.model,
                        prompt_version=run.prompt_version,
                        provider_run_id=run.id,
                    )
                )
                continue

            provider_runs.append(call.run)
            filtered = filter_candidate_evidence(
                call.value.evidence,
                candidates=candidates,
                parsed_docs=parsed_docs,
                allowed_document_ids={
                    document.document_id for document in request.enterprise_materials
                },
            )
            diagnostics.match_citations_dropped += filtered.dropped_count
            retrieval_record.citation = _citation_diagnostic_payload(filtered)
            evidence_doc_ids = list(dict.fromkeys(ref.document_id for ref in filtered.evidence))
            rule_results = evaluate_rules(
                requirement,
                evidence_doc_ids,
                extractions,
                material_types,
                request.base_date,
            )
            status, reasoning, requires_review = normalize_match_status(
                proposed_status=call.value.status,
                reasoning=call.value.reasoning,
                requirement_text=" ".join(
                    [
                        requirement.name,
                        requirement.description,
                        requirement.source.source_text,
                    ]
                ),
                evidence=filtered.evidence,
                rule_results=rule_results,
                rejected_citation_count=filtered.dropped_count,
                requirement_warnings=list(requirement.extraction_warnings),
            )
            matches.append(
                MatchResult(
                    id=match_id,
                    requirement_id=requirement.id,
                    status=status,
                    reasoning=reasoning,
                    evidence=filtered.evidence,
                    rule_results=rule_results,
                    requires_human_review=requires_review,
                    provider=call.run.provider,
                    model=call.run.model,
                    prompt_version=match_prompt.version,
                    provider_run_id=call.run.id,
                )
            )
        return matches

    @staticmethod
    def _zero_call_run(
        *,
        provider_name: str,
        model_name: str,
        prompt_version: str,
        input_payload: dict[str, Any],
        output_payload: dict[str, Any],
    ) -> Any:
        from app.schemas.provider import ProviderRunMeta

        return ProviderRunMeta(
            id=str(uuid.uuid4()),
            provider=provider_name,
            model=model_name,
            prompt_version=prompt_version,
            input_hash=_sha256_text(_canonical(input_payload)),
            output_hash=_sha256_text(_canonical(output_payload)),
            call_count=0,
            token_usage=None,
            latency_ms=0,
            success=True,
        )

    # ------------------------------------------------------------------
    # Risk and task generation with missing-semantics wording
    # ------------------------------------------------------------------
    def generate_risks_and_tasks(
        self,
        request: AnalysisInput,
        requirements: list[Requirement],
        matches: list[MatchResult],
    ) -> tuple[list[Risk], list[Task]]:
        """Public staged wrapper (worker checkpoint flow) around the private impl."""
        return self._generate_risks_and_tasks(request, requirements, matches)

    def _generate_risks_and_tasks(
        self,
        request: AnalysisInput,
        requirements: list[Requirement],
        matches: list[MatchResult],
    ) -> tuple[list[Risk], list[Task]]:
        req_by_id = {item.id: item for item in requirements}
        risks: list[Risk] = []
        tasks: list[Task] = []
        for match in matches:
            if match.status == MatchStatus.matched:
                continue
            requirement = req_by_id[match.requirement_id]
            risk_type, severity, description, suggestion = self._risk_content(requirement, match)
            risk_id = _stable_id("risk", request.project.id, requirement.id, risk_type)
            risks.append(
                Risk(
                    id=risk_id,
                    project_id=request.project.id,
                    requirement_id=requirement.id,
                    match_id=match.id,
                    risk_type=risk_type,
                    severity=severity,
                    description=description,
                    evidence=list(match.evidence),
                    suggestion=suggestion,
                    requires_human_review=True,
                )
            )
            priority = (
                TaskPriority.high
                if severity in (RiskSeverity.critical, RiskSeverity.high)
                else TaskPriority.medium
            )
            task_id = _stable_id("task", request.project.id, risk_id)
            tasks.append(
                Task(
                    id=task_id,
                    project_id=request.project.id,
                    requirement_id=requirement.id,
                    risk_id=risk_id,
                    title=f"处理风险：{requirement.name}",
                    description=f"{suggestion}（当前匹配状态：{match.status.value}）",
                    priority=priority,
                )
            )
        return risks, tasks

    @staticmethod
    def _risk_content(
        requirement: Requirement, match: MatchResult
    ) -> tuple[str, RiskSeverity, str, str]:
        if match.status == MatchStatus.missing:
            severity = (
                RiskSeverity.high
                if requirement.mandatory
                and requirement.category == RequirementCategory.qualification
                else RiskSeverity.medium
            )
            return (
                "missing_evidence",
                severity,
                (
                    f"当前上传材料集中未找到与「{requirement.name}」匹配的证据；"
                    "missing 仅表示材料集中未找到，不代表企业实际不具备，需人工确认或补充材料。"
                ),
                f"人工确认是否已有「{requirement.name}」材料但未上传，或补充相应证明材料。",
            )
        if match.status == MatchStatus.expired:
            return (
                "certificate_expired",
                RiskSeverity.critical,
                f"「{requirement.name}」所引证照/证书已过期：{match.reasoning}",
                "人工核验是否可提供换证、复审或仍在有效期内的替代证明材料。",
            )
        if match.status == MatchStatus.mismatch:
            return (
                "requirement_mismatch",
                RiskSeverity.high,
                f"「{requirement.name}」所引证据与要求存在不一致：{match.reasoning}",
                "人工复核偏差项并准备更正说明、补充材料或评估失分/不响应风险。",
            )
        if match.status == MatchStatus.partially_matched:
            return (
                "partial_match",
                RiskSeverity.medium,
                f"「{requirement.name}」材料仅部分满足要求：{match.reasoning}",
                "人工复核缺失要素并补充完整材料，复核前不得视为完全满足。",
            )
        return (
            "pending_review",
            RiskSeverity.medium,
            f"「{requirement.name}」存在信息不足、冲突或待核验事项：{match.reasoning}",
            "人工复核相关证据与主体信息，必要时补充证明材料后再确认结论。",
        )
