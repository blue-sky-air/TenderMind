"""Mock evidence matching: lexical recall + deterministic rules + status rules.

MockProvider matching is a rule-based stand-in, not a language model. It
deliberately keeps a simple facet check that only looks for substring presence
and therefore does NOT understand negation ("未附中标通知书", "未包含人员配置章节").
Those failures are recorded in EVALUATION.md rather than hidden.
"""

from __future__ import annotations

from typing import Any

from .retrieve import (
    MIN_SCORE,
    MaterialPage,
    build_material_pages,
    retrieve,
)
from .rules import evaluate_rules_for_requirement
from .schemas import (
    Category,
    EvidenceRef,
    MatchResult,
    MatchStatus,
    Requirement,
    RuleResult,
    RuleType,
    RuleVerdict,
)

PROVIDER_NAME = "mock"
PROVIDER_DETAIL = "deterministic_heuristic_mock"

# Facet groups checked naively by substring presence in the selected page.
FACET_GROUPS: tuple[tuple[str, ...], ...] = (
    ("合同协议书", "中标通知书"),
    ("进度计划", "人员配置"),
)

SUBMISSION_REASON = "提交类要求需人工核对投标文件与开标流程，未使用企业材料进行匹配。"
MISSING_REASON = (
    "当前材料集中未检索到与该要求匹配的证据；missing 仅表示当前材料未找到，不代表企业实际不具备。"
)


def build_material_index(company_materials: dict[str, Any]) -> dict[tuple[str, int], str]:
    index: dict[tuple[str, int], str] = {}
    for document in company_materials["documents"]:
        for page in document["pages"]:
            index[(document["document_id"], int(page["page_number"]))] = page["text"]
    return index


def detect_facets(requirement_text: str) -> list[str]:
    for group in FACET_GROUPS:
        if all(term in requirement_text for term in group):
            return list(group)
    return []


def derive_status(
    rule_results: list[RuleResult], facets: list[str], evidence_text: str
) -> tuple[MatchStatus, str, bool]:
    failed_rules = [rule for rule in rule_results if rule.result is RuleVerdict.fail]
    cert_failed = any(
        rule.rule_type is RuleType.certificate_validity for rule in failed_rules
    )
    other_failed = any(
        rule.rule_type is not RuleType.certificate_validity for rule in failed_rules
    )

    if cert_failed:
        reasons = "；".join(rule.reason for rule in failed_rules)
        return MatchStatus.expired, f"规则检查发现证书过期：{reasons}", True
    if other_failed:
        reasons = "；".join(rule.reason for rule in failed_rules)
        return MatchStatus.mismatch, f"规则检查发现证据与要求冲突：{reasons}", True

    if facets:
        present = [term for term in facets if term in evidence_text]
        absent = [term for term in facets if term not in evidence_text]
        if absent:
            return (
                MatchStatus.partially_matched,
                f"证据页面仅出现要点：{'、'.join(present) or '无'}；未出现：{'、'.join(absent)}。",
                True,
            )
        # Naive substring check: does not detect negation in the page text.
        return (
            MatchStatus.matched,
            f"证据页面出现全部要点（{'、'.join(present)}），判定为满足要求。",
            False,
        )

    return (
        MatchStatus.matched,
        "在材料页面中找到与要求匹配的原文证据，未触发规则冲突。",
        False,
    )


def match_requirements(
    requirements: list[Requirement],
    company_materials: dict[str, Any],
    base_date: str,
    provider: str = PROVIDER_NAME,
    provider_detail: str | None = PROVIDER_DETAIL,
) -> list[MatchResult]:
    pages: list[MaterialPage] = build_material_pages(company_materials)
    registered_name = company_materials["company_name"]
    results: list[MatchResult] = []

    for requirement in requirements:
        if requirement.category is Category.submission:
            results.append(
                MatchResult(
                    requirement_id=requirement.requirement_id,
                    status=MatchStatus.pending_review,
                    reasoning=SUBMISSION_REASON,
                    evidence=[],
                    rule_results=[],
                    requires_human_review=True,
                    provider=provider,
                    provider_detail=provider_detail,
                    retrieval={"tokens": [], "candidates": [], "selected": None},
                )
            )
            continue

        hits = retrieve(requirement, pages)
        retrieval_debug = {
            "min_score": MIN_SCORE,
            "candidates": [
                {
                    "document_id": hit.page.document_id,
                    "page_number": hit.page.page_number,
                    "score": hit.score,
                    "matched_terms": list(hit.matched_terms),
                    "total_terms": hit.total_terms,
                }
                for hit in hits[:3]
            ],
            "selected": None,
        }
        if not hits:
            results.append(
                MatchResult(
                    requirement_id=requirement.requirement_id,
                    status=MatchStatus.missing,
                    reasoning=MISSING_REASON,
                    evidence=[],
                    rule_results=[],
                    requires_human_review=False,
                    provider=provider,
                    provider_detail=provider_detail,
                    retrieval=retrieval_debug,
                )
            )
            continue

        top = hits[0]
        retrieval_debug["selected"] = {
            "document_id": top.page.document_id,
            "page_number": top.page.page_number,
            "score": top.score,
            "matched_terms": list(top.matched_terms),
        }
        evidence = [
            EvidenceRef(
                document_id=top.page.document_id,
                page_number=top.page.page_number,
                source_text=top.page.text,
            )
        ]
        rule_results = evaluate_rules_for_requirement(
            requirement=requirement,
            evidence_text=top.page.text,
            registered_company_name=registered_name,
            base_date=base_date,
        )
        facets = detect_facets(requirement.source_text)
        status, reasoning, requires_review = derive_status(
            rule_results, facets, top.page.text
        )
        results.append(
            MatchResult(
                requirement_id=requirement.requirement_id,
                status=status,
                reasoning=reasoning,
                evidence=evidence,
                rule_results=rule_results,
                requires_human_review=requires_review,
                provider=provider,
                provider_detail=provider_detail,
                retrieval=retrieval_debug,
            )
        )
    return results


def enforce_evidence_grounding(
    match: MatchResult, material_index: dict[tuple[str, int], str]
) -> MatchResult:
    """Filter evidence not verbatim-grounded; route ungrounded conclusions to review.

    Schema validation alone cannot know the source documents, so this separate
    check verifies document_id/page_number exist and source_text is a verbatim
    substring of the cited page. If a non-missing conclusion loses all valid
    evidence, it becomes pending_review with requires_human_review=true.
    """
    valid_evidence: list[EvidenceRef] = []
    dropped = 0
    for ref in match.evidence:
        page_text = material_index.get((ref.document_id, ref.page_number))
        if page_text is not None and ref.source_text in page_text:
            valid_evidence.append(ref)
        else:
            dropped += 1

    status = match.status
    reasoning = match.reasoning
    requires_review = match.requires_human_review
    if dropped or (status is not MatchStatus.missing and not valid_evidence and status is not MatchStatus.pending_review):
        if status not in (MatchStatus.missing, MatchStatus.pending_review):
            if not valid_evidence:
                status = MatchStatus.pending_review
                requires_review = True
                reasoning = (
                    f"{reasoning}（证据校验未通过：{dropped} 条引用无法在对应页面逐字定位，转人工复核）"
                )

    return match.model_copy(
        update={
            "evidence": valid_evidence,
            "status": status,
            "reasoning": reasoning,
            "requires_human_review": requires_review,
        }
    )
