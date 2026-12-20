"""Deterministic rule checks for certificate dates, names, dates and amounts.

Rules never call a model. Each rule consumes validated extraction facts and
evidence document IDs, and emits an auditable `RuleResult` with its inputs and
reason. Rules that do not apply return no result instead of a misleading
`undetermined` entry.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from app.schemas.enums import RuleResultStatus
from app.schemas.matching import RuleResult
from app.schemas.requirement import Requirement
from app.services.analysis.llm_schemas import MaterialExtractionResponse

_WHITESPACE_RE = re.compile(r"[\s\u3000]+")
_CERT_CODE_RE = re.compile(r"iso\s*/?\s*(?:iec\s*)?(\d{4,5})", re.IGNORECASE)
_CERT_REQUIREMENT_RE = re.compile(
    r"证书|认证|体系|iso\s*/?\s*(?:iec\s*)?\d{4,5}|许可证|资质|有效期",
    re.IGNORECASE,
)
_DATE_THRESHOLD_RE = re.compile(r"自\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日(?:起|以来)?")
_ISO_DATE_THRESHOLD_RE = re.compile(r"(?:自|自\s*)?(\d{4})-(\d{2})-(\d{2})(?:\s*(?:起|以来))?")
_AMOUNT_THRESHOLD_RE = re.compile(
    r"(?:不低于|不少于|至少|≥|>=)\s*(?:人民币)?\s*(\d+(?:\.\d+)?)\s*万元"
)


def normalize_name(value: str) -> str:
    return _WHITESPACE_RE.sub("", value).strip()


def requirement_text(requirement: Requirement) -> str:
    return " ".join(
        [
            requirement.name,
            requirement.description,
            requirement.source.source_text,
        ]
    )


def _required_cert_codes(text: str) -> set[str]:
    return {match.group(1) for match in _CERT_CODE_RE.finditer(text)}


def _cert_matches_codes(cert_text: str, codes: set[str]) -> bool:
    if not codes:
        return True
    compact = re.sub(r"[\s/]+", "", cert_text.lower())
    return any(code in compact for code in codes)


def evaluate_certificate_validity(
    requirement: Requirement,
    evidence_doc_ids: list[str],
    extractions: Mapping[str, MaterialExtractionResponse],
    base_date: date,
) -> RuleResult | None:
    text = requirement_text(requirement)
    if not _CERT_REQUIREMENT_RE.search(text):
        return None
    codes = _required_cert_codes(text)
    relevant: list[dict[str, Any]] = []
    for document_id in dict.fromkeys(evidence_doc_ids):
        extraction = extractions.get(document_id)
        if extraction is None:
            continue
        for cert in extraction.certificates:
            cert_text = " ".join(
                part or ""
                for part in [
                    cert.certificate_type,
                    cert.standard,
                    cert.certificate_no,
                    cert.scope,
                ]
            )
            if not _cert_matches_codes(cert_text, codes):
                continue
            if cert.valid_until is None:
                continue
            relevant.append(
                {
                    "document_id": document_id,
                    "certificate_type": cert.certificate_type,
                    "standard": cert.standard,
                    "certificate_no": cert.certificate_no,
                    "valid_from": cert.valid_from.isoformat() if cert.valid_from else None,
                    "valid_until": cert.valid_until.isoformat(),
                    "expired": cert.valid_until < base_date,
                }
            )
    if not relevant:
        return None

    expired = [item for item in relevant if item["expired"]]
    valid = [item for item in relevant if not item["expired"]]
    if expired and not valid:
        details = "；".join(
            f"{item['certificate_type']}（编号 {item['certificate_no'] or '未知'}）"
            f"有效期至 {item['valid_until']}"
            for item in expired
        )
        reason = f"证书有效期早于基准日期 {base_date.isoformat()}，已过期：{details}"
        result = RuleResultStatus.fail
    elif valid:
        details = "；".join(
            f"{item['certificate_type']}（编号 {item['certificate_no'] or '未知'}）"
            f"有效期至 {item['valid_until']}"
            for item in valid
        )
        reason = f"证书有效期不早于基准日期 {base_date.isoformat()}，在有效期内：{details}"
        result = RuleResultStatus.pass_
    else:  # pragma: no cover - defensive; relevant items always split into expired/valid
        return None
    return RuleResult(
        rule_type="certificate_validity",
        result=result,
        reason=reason,
        inputs={
            "base_date": base_date.isoformat(),
            "required_standard_codes": sorted(codes),
            "certificates": relevant,
        },
        provider="deterministic_rule",
    )


def evaluate_company_name_consistency(
    requirement: Requirement,
    evidence_doc_ids: list[str],
    extractions: Mapping[str, MaterialExtractionResponse],
    material_types: Mapping[str, str],
) -> RuleResult | None:
    registered_name: str | None = None
    registered_code: str | None = None
    license_candidates = [
        extractions[document_id]
        for document_id in sorted(extractions)
        if material_types.get(document_id) == "business_license"
    ]
    for extraction in license_candidates:
        if extraction.company_name:
            registered_name = extraction.company_name
            registered_code = extraction.credit_code
            break
    if registered_name is None:
        return None

    observed: list[dict[str, Any]] = []
    for document_id in dict.fromkeys(evidence_doc_ids):
        extraction = extractions.get(document_id)
        if extraction is None:
            continue
        if extraction.company_name:
            observed.append(
                {
                    "document_id": document_id,
                    "label": "company_name",
                    "value": extraction.company_name,
                }
            )
        if extraction.credit_code:
            observed.append(
                {
                    "document_id": document_id,
                    "label": "credit_code",
                    "value": extraction.credit_code,
                }
            )
        for project in extraction.projects:
            if project.supplier_name:
                observed.append(
                    {
                        "document_id": document_id,
                        "label": "supplier_name",
                        "value": project.supplier_name,
                    }
                )
            if project.supplier_credit_code:
                observed.append(
                    {
                        "document_id": document_id,
                        "label": "supplier_credit_code",
                        "value": project.supplier_credit_code,
                    }
                )
        for cert in extraction.certificates:
            if cert.holder_name:
                observed.append(
                    {
                        "document_id": document_id,
                        "label": "certificate_holder",
                        "value": cert.holder_name,
                    }
                )
    if not observed:
        return None

    expected_name = normalize_name(registered_name)
    expected_code = normalize_name(registered_code) if registered_code else None
    mismatches: list[dict[str, Any]] = []
    for item in observed:
        label = item["label"]
        value = item["value"]
        if label in {"company_name", "supplier_name", "certificate_holder"}:
            if normalize_name(value) != expected_name:
                mismatches.append(item)
        elif label in {"credit_code", "supplier_credit_code"} and expected_code:
            if normalize_name(value) != expected_code:
                mismatches.append(item)

    if mismatches:
        detail = "；".join(
            f"{item['document_id']}:{item['label']}={item['value']}" for item in mismatches
        )
        reason = (
            f"证据主体信息与营业执照登记不一致：登记名称 {registered_name}"
            + (f"、信用代码 {registered_code}" if registered_code else "")
            + f"；冲突项：{detail}"
        )
        result = RuleResultStatus.fail
    else:
        reason = f"证据主体名称与营业执照登记名称 {registered_name} 一致" + (
            f"，信用代码 {registered_code} 一致" if registered_code else ""
        )
        result = RuleResultStatus.pass_
    return RuleResult(
        rule_type="company_name_consistency",
        result=result,
        reason=reason,
        inputs={
            "registered_name": registered_name,
            "registered_credit_code": registered_code,
            "observed": observed,
            "mismatches": mismatches,
        },
        provider="deterministic_rule",
    )


def _extract_date_threshold(text: str) -> date | None:
    match = _DATE_THRESHOLD_RE.search(text)
    if match is not None:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    # ISO dates are only used as performance thresholds when the text talks
    # about contracts/performance, avoiding unrelated dates.
    if any(cue in text for cue in ("合同", "业绩", "项目")):
        iso_match = _ISO_DATE_THRESHOLD_RE.search(text)
        if iso_match is not None:
            return date(
                int(iso_match.group(1)),
                int(iso_match.group(2)),
                int(iso_match.group(3)),
            )
    return None


def evaluate_project_date_threshold(
    requirement: Requirement,
    evidence_doc_ids: list[str],
    extractions: Mapping[str, MaterialExtractionResponse],
) -> RuleResult | None:
    text = requirement_text(requirement)
    if not any(cue in text for cue in ("业绩", "合同", "项目")):
        return None
    threshold = _extract_date_threshold(text)
    if threshold is None:
        return None
    observed: list[dict[str, Any]] = []
    for document_id in dict.fromkeys(evidence_doc_ids):
        extraction = extractions.get(document_id)
        if extraction is None:
            continue
        for project in extraction.projects:
            if project.signed_date is None:
                continue
            observed.append(
                {
                    "document_id": document_id,
                    "project_name": project.project_name,
                    "contract_signed_date": project.signed_date.isoformat(),
                    "qualifies": project.signed_date >= threshold,
                }
            )
    if not observed:
        return None
    qualifying = [item for item in observed if item["qualifies"]]
    if qualifying:
        result = RuleResultStatus.pass_
        reason = f"存在合同签订日期不早于门槛 {threshold.isoformat()} 的业绩：" + "；".join(
            f"{item['project_name'] or '未命名项目'}={item['contract_signed_date']}"
            for item in qualifying
        )
    else:
        result = RuleResultStatus.fail
        reason = f"合同签订日期均早于门槛 {threshold.isoformat()}：" + "；".join(
            f"{item['project_name'] or '未命名项目'}={item['contract_signed_date']}"
            for item in observed
        )
    return RuleResult(
        rule_type="project_date_threshold",
        result=result,
        reason=reason,
        inputs={"threshold_date": threshold.isoformat(), "projects": observed},
        provider="deterministic_rule",
    )


def evaluate_amount_threshold(
    requirement: Requirement,
    evidence_doc_ids: list[str],
    extractions: Mapping[str, MaterialExtractionResponse],
) -> RuleResult | None:
    text = requirement_text(requirement)
    match = _AMOUNT_THRESHOLD_RE.search(text)
    if match is None:
        return None
    threshold_wan = float(match.group(1))
    amounts_wan: list[dict[str, Any]] = []
    for document_id in dict.fromkeys(evidence_doc_ids):
        extraction = extractions.get(document_id)
        if extraction is None:
            continue
        for project in extraction.projects:
            if project.amount_cny is None:
                continue
            amounts_wan.append(
                {
                    "document_id": document_id,
                    "project_name": project.project_name,
                    "amount_wan": round(project.amount_cny / 10000.0, 4),
                }
            )
    if not amounts_wan:
        return None
    total = round(sum(item["amount_wan"] for item in amounts_wan), 4)
    if total >= threshold_wan:
        result = RuleResultStatus.pass_
        reason = f"证据中合同金额合计 {total:g} 万元，不低于要求阈值 {threshold_wan:g} 万元"
    else:
        result = RuleResultStatus.fail
        reason = f"证据中合同金额合计 {total:g} 万元，低于要求阈值 {threshold_wan:g} 万元"
    return RuleResult(
        rule_type="amount_threshold",
        result=result,
        reason=reason,
        inputs={
            "threshold_wan": threshold_wan,
            "observed_total_wan": total,
            "projects": amounts_wan,
        },
        provider="deterministic_rule",
    )


def evaluate_rules(
    requirement: Requirement,
    evidence_doc_ids: list[str],
    extractions: Mapping[str, MaterialExtractionResponse],
    material_types: Mapping[str, str],
    base_date: date,
) -> list[RuleResult]:
    results: list[RuleResult] = []
    certificate = evaluate_certificate_validity(
        requirement, evidence_doc_ids, extractions, base_date
    )
    if certificate is not None:
        results.append(certificate)
    company = evaluate_company_name_consistency(
        requirement, evidence_doc_ids, extractions, material_types
    )
    if company is not None:
        results.append(company)
    project_date = evaluate_project_date_threshold(requirement, evidence_doc_ids, extractions)
    if project_date is not None:
        results.append(project_date)
    amount = evaluate_amount_threshold(requirement, evidence_doc_ids, extractions)
    if amount is not None:
        results.append(amount)
    return results
