"""Evidence citation validation and negation-aware match normalization."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from app.schemas.enums import MatchStatus, RuleResultStatus
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult, RuleResult
from app.schemas.parsing import ParsedDocument
from app.schemas.retrieval_diagnostics import CITATION_REJECTION_REASON_CODES
from app.schemas.validation import (
    EvidenceValidationError,
    normalize_whitespace,
    verify_evidence_ref,
)
from app.services.analysis.retrieval import RetrievedCandidate, tokenize

_NEGATION_RE = re.compile(
    r"(未附|未包含|未提供|未提交|未取得|未具备|未拥有|未通过|未满足|没有|缺少|缺失|不含|"
    r"无法提供|不能提供|不具备|不满足|无|缺)"
)
_CLAUSE_BREAK_RE = re.compile(r"[。；;，,\n]")
_STOP_TOKENS = {
    "投标",
    "标人",
    "文件",
    "要求",
    "提供",
    "应当",
    "项目",
    "材料",
    "证明",
    "有效",
    "相关",
    "以及",
    "或者",
    "并且",
    "具有",
    "具备",
    "满足",
    "符合",
    "资料",
    "内容",
}


@dataclass(frozen=True)
class RejectedCitation:
    """Structured locator for a rejected model citation (no source text)."""

    document_id: str
    page_number: int
    block_ids: list[str]
    reason_code: str
    candidate_rank: int | None = None


@dataclass(frozen=True)
class FilteredEvidence:
    evidence: list[EvidenceRef]
    dropped_count: int
    rejection_reasons: list[str]
    proposed_count: int = 0
    duplicate_ignored_count: int = 0
    rejection_events: list[RejectedCitation] = field(default_factory=list)
    reason_counts: dict[str, int] = field(default_factory=dict)


def _block_quality_flags(
    document: ParsedDocument, page_number: int, block_ids: list[str]
) -> list[str]:
    page = next(page for page in document.pages if page.page_number == page_number)
    blocks = [block for block in page.blocks if block.block_id in set(block_ids)]
    flags: set[str] = set()
    if any(block.block_type == "table" or block.table is not None for block in blocks):
        flags.add("table_block")
    for block in blocks:
        for warning in block.warnings:
            flags.add(warning.code)
        if block.table is not None:
            for warning in block.table.warnings:
                flags.add(warning.code)
    for warning in page.warnings:
        if warning.severity != "info":
            flags.add(warning.code)
    return sorted(flags)


def attach_grounded_bbox(
    ref: EvidenceRef, parsed_docs: Mapping[str, ParsedDocument]
) -> EvidenceRef:
    document = parsed_docs[ref.document_id]
    page = next(page for page in document.pages if page.page_number == ref.page_number)
    blocks = [block for block in page.blocks if block.block_id in set(ref.block_ids)]
    bbox = blocks[0].bbox if len(blocks) == 1 else None
    flags = sorted(
        set(ref.quality_flags) | set(_block_quality_flags(document, ref.page_number, ref.block_ids))
    )
    return ref.model_copy(update={"bbox": bbox, "quality_flags": flags})


def filter_candidate_evidence(
    evidence: Iterable[EvidenceRef],
    *,
    candidates: list[RetrievedCandidate],
    parsed_docs: Mapping[str, ParsedDocument],
    allowed_document_ids: set[str] | None = None,
) -> FilteredEvidence:
    """Keep only citations grounded in the retrieved top-k candidate blocks."""

    valid: list[EvidenceRef] = []
    dropped = 0
    duplicate_ignored = 0
    reasons: list[str] = []
    rejection_events: list[RejectedCitation] = []
    reason_counts = {code: 0 for code in CITATION_REJECTION_REASON_CODES}
    evidence_list = list(evidence)
    seen: set[tuple[str, int, tuple[str, ...], str]] = set()

    def _reject(ref: EvidenceRef, code: str, candidate_rank: int | None = None) -> None:
        nonlocal dropped
        dropped += 1
        reason_counts[code] += 1
        rejection_events.append(
            RejectedCitation(
                document_id=ref.document_id,
                page_number=ref.page_number,
                block_ids=list(ref.block_ids),
                reason_code=code,
                candidate_rank=candidate_rank,
            )
        )

    for ref in evidence_list:
        try:
            verify_evidence_ref(ref, parsed_docs)
        except (EvidenceValidationError, KeyError):
            _reject(ref, "parse_verify_failed")
            reasons.append(f"{ref.document_id} p{ref.page_number}: 引用无法在解析块中回查")
            continue
        if allowed_document_ids is not None and ref.document_id not in allowed_document_ids:
            _reject(ref, "out_of_project")
            reasons.append(f"{ref.document_id}: 不在本项目候选材料范围")
            continue
        candidate = None
        candidate_rank: int | None = None
        for rank, item in enumerate(candidates, start=1):
            if (
                item.document_id == ref.document_id
                and item.page_number == ref.page_number
                and set(ref.block_ids).issubset(item.block_ids)
            ):
                candidate = item
                candidate_rank = rank
                break
        if candidate is None:
            _reject(ref, "not_in_candidates")
            reasons.append(f"{ref.document_id} p{ref.page_number}: 引用块不在召回候选中")
            continue
        if normalize_whitespace(ref.source_text) not in normalize_whitespace(candidate.source_text):
            _reject(ref, "source_text_mismatch", candidate_rank=candidate_rank)
            reasons.append(f"{ref.document_id} p{ref.page_number}: source_text 超出候选块原文")
            continue
        key = (
            ref.document_id,
            ref.page_number,
            tuple(ref.block_ids),
            normalize_whitespace(ref.source_text),
        )
        if key in seen:
            duplicate_ignored += 1
            continue
        seen.add(key)
        valid.append(attach_grounded_bbox(ref, parsed_docs))
    return FilteredEvidence(
        evidence=valid,
        dropped_count=dropped,
        rejection_reasons=reasons,
        proposed_count=len(evidence_list),
        duplicate_ignored_count=duplicate_ignored,
        rejection_events=rejection_events,
        reason_counts=reason_counts,
    )


def _requirement_tokens(requirement_text: str) -> set[str]:
    return set(tokenize(requirement_text)) - _STOP_TOKENS


def detect_negated_elements(requirement_text: str, evidence_text: str) -> list[str]:
    """Find negation phrases in evidence that negate elements asked by requirement.

    This is a deterministic guard, not a semantic parser. It looks for common
    Chinese negation/missing cues ("未附", "未包含", "无", "缺少", ...) and checks
    whether the negated clause shares requirement content tokens. The measured
    phrase itself is reported so the reasoning can cite it.
    """

    req_tokens = _requirement_tokens(requirement_text)
    if not req_tokens:
        return []
    compact_req = normalize_whitespace(requirement_text).lower()
    findings: list[str] = []
    for match in _NEGATION_RE.finditer(evidence_text):
        cue = match.group(1)
        after_raw = evidence_text[match.end() : match.end() + 24]
        after = _CLAUSE_BREAK_RE.split(after_raw)[0].strip()
        before_segment = evidence_text[max(0, match.start() - 16) : match.start()]
        before = _CLAUSE_BREAK_RE.split(before_segment)[-1].strip()
        snippets = [(after, True), (before, False)]
        for snippet, cue_before in snippets:
            if len(snippet) < 2:
                continue
            snippet_tokens = _requirement_tokens(snippet)
            overlap = req_tokens & snippet_tokens
            if not overlap:
                continue
            phrase = f"{cue}{snippet}" if cue_before else f"{snippet}{cue}"
            compact_phrase = normalize_whitespace(phrase).lower()
            # Do not flag a phrase that is itself part of the requirement
            # (e.g. requirement "无重大违法记录声明" vs evidence "无重大违法记录").
            if compact_phrase in compact_req or (
                cue_before
                and compact_req.find(
                    normalize_whitespace(cue + snippet[: min(len(snippet), 8)]).lower()
                )
                >= 0
            ):
                continue
            if cue == "无" and cue_before:
                # Bare "无" needs a more specific overlap to avoid single-char noise.
                if len(overlap) < 2:
                    continue
            findings.append(phrase[:32])
            break
    # Stable order and deduplicate by punctuation-normalized phrase.
    unique: list[str] = []
    seen: set[str] = set()
    for item in findings:
        key = normalize_whitespace(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


# Explicit requirement wording that restricts the counterparty entity, e.g.
# "与采购人签订的合同" or "采购人须为……". Only then may a name difference in
# that entity support a mismatch verdict.
_EXPLICIT_COUNTERPARTY_RESTRICTION_RE = re.compile(
    r"与(?:本项目)?(?:采购人|招标人)(?:签订|签约|签署|订立)"
    r"|(?:须|必须|应|限于|限定为)[^。；，,]{0,12}(?:采购人|招标人)"
    r"|(?:采购人|招标人)(?:须为|必须为|应为|限于)"
    r"|(?:同一|相同)(?:个)?(?:采购人|招标人)"
    r"|(?:业绩|合同|项目)[^。；]{0,24}(?:须为|必须是|限定为|限于)[^。；，,]{0,12}(?:采购人|招标人)"
    r"|(?:采购人|招标人)为[^。；，,]{1,24}的(?:业绩|合同|项目)"
    r"|与[^。；，,]{1,20}(?:签订|签约)的(?:合同|业绩|项目)"
    r"|(?:须|必须|应)[^。；，,]{0,12}联系人"
    r"|联系人(?:须为|必须为|应为)"
)
# Counterparty-role entities whose mere name difference is expected to vary by
# role (current purchaser vs. past-performance buyer, purchaser contact vs.
# project contact) and therefore cannot alone prove non-responsiveness.
_COUNTERPARTY_ROLE_RE = re.compile(r"采购人|招标人|联系人|买方|甲方|采购方")


def has_explicit_counterparty_restriction(text: str) -> bool:
    """True when requirement text explicitly restricts the counterparty entity."""

    return bool(_EXPLICIT_COUNTERPARTY_RESTRICTION_RE.search(text))


def failed_rules(rule_results: list[RuleResult]) -> list[RuleResult]:
    return [rule for rule in rule_results if rule.result == RuleResultStatus.fail]


def status_from_failed_rules(rule_results: list[RuleResult]) -> MatchStatus:
    failed = failed_rules(rule_results)
    rule_types = {rule.rule_type for rule in failed}
    if "company_name_consistency" in rule_types:
        return MatchStatus.pending_review
    if "certificate_validity" in rule_types:
        return MatchStatus.expired
    if failed:
        return MatchStatus.mismatch
    return MatchStatus.pending_review


def normalize_match_status(
    *,
    proposed_status: MatchStatus,
    reasoning: str,
    requirement_text: str,
    evidence: list[EvidenceRef],
    rule_results: list[RuleResult],
    rejected_citation_count: int = 0,
    requirement_warnings: list[str] | None = None,
) -> tuple[MatchStatus, str, bool]:
    """Apply contract invariants and deterministic rule/negation outcomes."""

    status = proposed_status
    final_reasoning = reasoning
    failed = failed_rules(rule_results)

    if rejected_citation_count:
        final_reasoning = (
            f"{final_reasoning}（已丢弃 {rejected_citation_count} 条无法回查或超出候选块的引用）"
        )

    # Evidence presence invariants before rule override.
    if status == MatchStatus.missing and evidence:
        status = MatchStatus.pending_review
        final_reasoning = (
            f"{final_reasoning}（模型同时给出 missing 与证据，证据与状态矛盾，转人工复核）"
        )
    if status not in (MatchStatus.missing, MatchStatus.pending_review) and not evidence:
        status = MatchStatus.pending_review
        final_reasoning = f"{final_reasoning}（没有可回查的有效证据，不能形成自动结论，转人工复核）"

    if failed:
        rule_status = status_from_failed_rules(rule_results)
        reason_summary = "；".join(rule.reason for rule in failed)
        if status != rule_status:
            final_reasoning = (
                f"确定性规则判定 {rule_status.value}：{reason_summary}。模型说明：{final_reasoning}"
            )
        status = rule_status
    elif status == MatchStatus.expired:
        # expired requires a failing deterministic rule in the shared contract.
        status = MatchStatus.pending_review
        final_reasoning = (
            f"{final_reasoning}（没有失败的证书有效期规则支撑 expired，降级为待人工复核）"
        )

    if (
        status == MatchStatus.mismatch
        and not failed
        and _COUNTERPARTY_ROLE_RE.search(final_reasoning)
        and not has_explicit_counterparty_restriction(requirement_text)
    ):
        # Same field label, different entity role: the current purchaser (or
        # its contact) in the tender front table is not the buyer/contact of a
        # past-performance contract. Unless the requirement explicitly
        # restricts that entity, a name difference alone is expected variance,
        # not non-responsiveness. Deterministic rule failures (handled above)
        # still prevail.
        status = MatchStatus.pending_review
        final_reasoning = (
            f"{final_reasoning}（该不一致仅涉及采购人/联系人等对方实体名称，"
            "要求原文未明示限定其须与本项目采购人一致；实体角色不同不构成不响应，"
            "转人工复核）"
        )

    if status == MatchStatus.matched:
        negated = detect_negated_elements(
            requirement_text, "\n".join(e.source_text for e in evidence)
        )
        if negated:
            status = MatchStatus.partially_matched
            final_reasoning = (
                f"证据含否定/缺失语境（{'、'.join(negated)}），不能仅凭关键词出现判为满足；"
                f"转部分匹配并需人工复核。{final_reasoning}"
            )

    if (
        status == MatchStatus.matched
        and evidence
        and rule_results
        and any(rule.result != RuleResultStatus.pass_ for rule in rule_results)
    ):
        status = MatchStatus.pending_review
        final_reasoning = f"{final_reasoning}（存在未通过的确定性规则，不能展示为 matched）"

    table_warnings = [
        warning
        for warning in (requirement_warnings or [])
        if warning == "table_block_requires_manual_review" or warning.startswith("table_warning:")
    ]
    warning_requires_review = False
    if table_warnings:
        warning_requires_review = True
        if status == MatchStatus.matched:
            status = MatchStatus.pending_review
            final_reasoning = (
                f"来源解析块带有表格/版面 warning（{'、'.join(table_warnings)}），"
                f"自动结论转人工复核。{final_reasoning}"
            )

    requires_review = warning_requires_review or status in {
        MatchStatus.partially_matched,
        MatchStatus.mismatch,
        MatchStatus.expired,
        MatchStatus.pending_review,
    }
    if failed:
        requires_review = True
    return status, final_reasoning, requires_review


def missing_reasoning() -> str:
    return (
        "当前上传材料集中未检索到与该要求匹配的证据；missing 仅表示当前材料集中未找到证据，"
        "不代表企业实际不具备资格，需人工确认或补充材料。"
    )


SUBMISSION_REASONING = (
    "提交类要求由投标文件编制与开标流程核对，未使用企业材料进行自动语义匹配，转人工复核。"
)


def ensure_match_schema(match: MatchResult) -> MatchResult:
    """No-op hook making it explicit that callers construct validated matches."""

    MatchResult.model_validate(match.model_dump())
    return match
