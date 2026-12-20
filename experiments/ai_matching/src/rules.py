"""Deterministic rule checks (dates, company names, amount thresholds).

Rules never call a model. Each rule returns a RuleResult carrying the raw
inputs it used, a pass/fail verdict and a human-readable reason, so rule
judgements can be audited independently from retrieval or LLM reasoning.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from .schemas import Requirement, RuleResult, RuleType, RuleVerdict

EXPIRY_RE = re.compile(r"有效期至[：:]\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
NAME_LINE_LABELS = (
    "企业名称",
    "投标人名称",
    "承诺单位",
    "获证单位",
    "注册单位",
    "承包人",
    "名称",
)
NAME_FIELD_RE = re.compile(
    r"^\s*(" + "|".join(NAME_LINE_LABELS) + r")[：:]\s*(.+?)\s*$", re.MULTILINE
)
THRESHOLD_AMOUNT_RE = re.compile(
    r"不低于(?:人民币)?\s*(\d+(?:\.\d+)?)\s*万元"
)
CONTRACT_AMOUNT_RE = re.compile(
    r"合同金额[：:\s]*(?:人民币)?\s*(\d+(?:\.\d+)?)\s*万元"
)


def parse_cn_date(match: re.Match[str]) -> date:
    year, month, day = (int(match.group(i)) for i in (1, 2, 3))
    return date(year, month, day)


def normalize_name(name: str) -> str:
    # Only whitespace / full-width space normalization; no fuzzy matching.
    return re.sub(r"[\s\u3000]+", "", name)


def normalize_label(label: str) -> str:
    if label == "名称":
        return "name"
    return label


def evaluate_certificate_validity(
    requirement: Requirement, evidence_text: str, base_date: str
) -> RuleResult | None:
    """Compare certificate expiry date with the fixed base date."""
    expiry_match = EXPIRY_RE.search(evidence_text)
    if expiry_match is None:
        return None
    expiry = parse_cn_date(expiry_match)
    base = date.fromisoformat(base_date)
    expired = expiry < base
    if expired:
        reason = f"证书有效期至 {expiry.isoformat()}，早于基准日期 {base_date}，证书已过期"
        verdict = RuleVerdict.fail
    else:
        reason = f"证书有效期至 {expiry.isoformat()}，不早于基准日期 {base_date}，证书在有效期内"
        verdict = RuleVerdict.pass_
    return RuleResult(
        requirement_id=requirement.requirement_id,
        rule_type=RuleType.certificate_validity,
        inputs={"base_date": base_date, "expiry_date": expiry.isoformat()},
        result=verdict,
        reason=reason,
    )


def extract_labeled_names(text: str) -> list[dict[str, str]]:
    names: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in NAME_FIELD_RE.finditer(text):
        label, raw_value = match.group(1), match.group(2).strip()
        # Synthetic materials may append parenthetical annotations to names
        # only in titles; field values are plain names here. Keep raw value.
        value = raw_value
        key = (label, value)
        if key in seen:
            continue
        seen.add(key)
        names.append({"label": label, "value": value})
    return names


def evaluate_company_name_consistency(
    requirement: Requirement, evidence_text: str, registered_name: str
) -> RuleResult | None:
    observed = extract_labeled_names(evidence_text)
    if not observed:
        return None
    normalized_expected = normalize_name(registered_name)
    mismatches = [
        item
        for item in observed
        if normalize_name(item["value"]) != normalized_expected
    ]
    inputs: dict[str, Any] = {
        "registered_name": registered_name,
        "observed_names": observed,
    }
    if mismatches:
        detail = "；".join(f"{item['label']}：{item['value']}" for item in mismatches)
        reason = f"证据中的企业名称（{detail}）与营业执照登记名称（{registered_name}）不一致"
        verdict = RuleVerdict.fail
    else:
        reason = f"证据中的企业名称与营业执照登记名称（{registered_name}）一致"
        verdict = RuleVerdict.pass_
    return RuleResult(
        requirement_id=requirement.requirement_id,
        rule_type=RuleType.company_name_consistency,
        inputs=inputs,
        result=verdict,
        reason=reason,
    )


def evaluate_amount_threshold(
    requirement: Requirement, evidence_text: str
) -> RuleResult | None:
    threshold_match = THRESHOLD_AMOUNT_RE.search(requirement.source_text)
    if threshold_match is None:
        return None
    amounts = [float(m.group(1)) for m in CONTRACT_AMOUNT_RE.finditer(evidence_text)]
    if not amounts:
        return None
    threshold = float(threshold_match.group(1))
    total = round(sum(amounts), 4)
    passed = total >= threshold
    if passed:
        reason = f"证据中合同金额合计 {total:g} 万元，不低于要求阈值 {threshold:g} 万元"
        verdict = RuleVerdict.pass_
    else:
        reason = f"证据中合同金额合计 {total:g} 万元，低于要求阈值 {threshold:g} 万元"
        verdict = RuleVerdict.fail
    return RuleResult(
        requirement_id=requirement.requirement_id,
        rule_type=RuleType.amount_threshold,
        inputs={
            "threshold_wan": threshold,
            "observed_amounts_wan": amounts,
            "observed_total_wan": total,
        },
        result=verdict,
        reason=reason,
    )


def evaluate_rules_for_requirement(
    requirement: Requirement,
    evidence_text: str,
    registered_company_name: str,
    base_date: str,
) -> list[RuleResult]:
    results: list[RuleResult] = []
    req_text = requirement.source_text

    # Trigger certificate validity when the requirement asks about validity and
    # the evidence contains an expiry date.
    if ("有效" in req_text) and "有效期至" in evidence_text:
        cert = evaluate_certificate_validity(requirement, evidence_text, base_date)
        if cert is not None:
            results.append(cert)

    company = evaluate_company_name_consistency(
        requirement, evidence_text, registered_company_name
    )
    if company is not None:
        results.append(company)

    amount = evaluate_amount_threshold(requirement, evidence_text)
    if amount is not None:
        results.append(amount)

    return results
