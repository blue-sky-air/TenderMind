from __future__ import annotations

from datetime import date

from app.schemas.enums import MatchStatus, RequirementCategory, RuleResultStatus
from app.schemas.evidence import EvidenceRef
from app.schemas.requirement import Requirement
from app.services.analysis.llm_schemas import (
    CertificateFact,
    MaterialExtractionResponse,
    ProjectFact,
)
from app.services.analysis.matching import status_from_failed_rules
from app.services.analysis.rules import evaluate_rules


def _ref(doc_id: str, text: str = "x") -> EvidenceRef:
    return EvidenceRef(
        document_id=doc_id,
        page_number=1,
        block_ids=[f"{doc_id}_b1"],
        source_text=text,
    )


def _req(text: str, name: str = "测试要求", category=RequirementCategory.qualification):
    return Requirement(
        id="req_1",
        project_id="proj_1",
        category=category,
        name=name,
        description=text,
        mandatory=True,
        source=EvidenceRef(
            document_id="tender_1",
            page_number=1,
            block_ids=["t1"],
            source_text=text,
        ),
    )


def _license(name: str, code: str) -> MaterialExtractionResponse:
    return MaterialExtractionResponse(
        document_id="syn_001",
        company_name=name,
        credit_code=code,
        identity_evidence=[_ref("syn_001")],
    )


def test_expired_certificate_rule_fails_and_maps_to_expired() -> None:
    extraction = MaterialExtractionResponse(
        document_id="syn_003",
        certificates=[
            CertificateFact(
                certificate_type="信息安全管理体系认证证书",
                standard="ISO/IEC 27001:2022",
                certificate_no="SYN-27001-007",
                valid_from=date(2022, 7, 1),
                valid_until=date(2025, 6, 30),
                evidence=[_ref("syn_003", "有效期至 2025年06月30日")],
            )
        ],
    )
    requirement = _req(
        "投标人具备ISO27001信息安全管理体系认证证书",
        name="ISO27001认证",
    )
    results = evaluate_rules(
        requirement,
        ["syn_003"],
        {"syn_003": extraction},
        {"syn_003": "certification"},
        date(2025, 8, 28),
    )
    cert_rules = [rule for rule in results if rule.rule_type == "certificate_validity"]
    assert len(cert_rules) == 1
    assert cert_rules[0].result == RuleResultStatus.fail
    assert cert_rules[0].inputs["base_date"] == "2025-08-28"
    assert cert_rules[0].inputs["certificates"][0]["valid_until"] == "2025-06-30"
    assert "已过期" in cert_rules[0].reason
    assert status_from_failed_rules(results) == MatchStatus.expired


def test_valid_certificate_passes_on_reference_date_boundary() -> None:
    extraction = MaterialExtractionResponse(
        document_id="syn_002",
        certificates=[
            CertificateFact(
                certificate_type="质量管理体系认证证书",
                standard="ISO 9001:2015",
                certificate_no="SYN-9001-001",
                valid_from=date(2024, 6, 1),
                valid_until=date(2025, 8, 28),
                evidence=[_ref("syn_002", "有效期至 2025年08月28日")],
            )
        ],
    )
    requirement = _req("提供ISO9001质量管理体系认证证书", name="ISO9001认证")
    results = evaluate_rules(
        requirement,
        ["syn_002"],
        {"syn_002": extraction},
        {"syn_002": "certification"},
        date(2025, 8, 28),
    )
    cert = next(rule for rule in results if rule.rule_type == "certificate_validity")
    assert cert.result == RuleResultStatus.pass_


def test_certificate_rule_skips_when_standard_does_not_match_requirement() -> None:
    extraction = MaterialExtractionResponse(
        document_id="syn_003",
        certificates=[
            CertificateFact(
                certificate_type="信息安全管理体系认证证书",
                standard="ISO/IEC 27001:2022",
                certificate_no="SYN-27001-007",
                valid_until=date(2025, 6, 30),
                evidence=[_ref("syn_003")],
            )
        ],
    )
    requirement = _req("提供ISO9001质量管理体系认证证书", name="ISO9001认证")
    results = evaluate_rules(
        requirement,
        ["syn_003"],
        {"syn_003": extraction},
        {"syn_003": "certification"},
        date(2025, 8, 28),
    )
    assert [rule for rule in results if rule.rule_type == "certificate_validity"] == []


def test_company_name_and_credit_code_conflict_routes_to_pending_review() -> None:
    extractions = {
        "syn_001": _license("星澜智算科技（演示）有限公司", "SYNTHETIC-DEMO-910001"),
        "syn_006": MaterialExtractionResponse(
            document_id="syn_006",
            company_name="星澜智算（演示）科技有限公司",
            credit_code="SYNTHETIC-DEMO-910099",
            identity_evidence=[_ref("syn_006")],
        ),
    }
    requirement = _req(
        "同一投标主体的名称与统一社会信用代码一致性",
        name="主体一致性",
    )
    results = evaluate_rules(
        requirement,
        ["syn_001", "syn_006"],
        extractions,
        {"syn_001": "business_license", "syn_006": "project_experience"},
        date(2025, 8, 28),
    )
    company = next(rule for rule in results if rule.rule_type == "company_name_consistency")
    assert company.result == RuleResultStatus.fail
    assert len(company.inputs["mismatches"]) == 2
    assert status_from_failed_rules(results) == MatchStatus.pending_review


def test_company_name_whitespace_normalization_passes_but_no_fuzzy_matching() -> None:
    extractions = {
        "syn_001": _license("星澜智算科技（演示）有限公司", "DEMO-001"),
        "syn_004": MaterialExtractionResponse(
            document_id="syn_004",
            company_name="星澜智算科技（演示）有限公司 ",
            credit_code="DEMO-001",
            identity_evidence=[_ref("syn_004")],
        ),
    }
    requirement = _req("主体名称一致", name="主体一致性")
    company = next(
        rule
        for rule in evaluate_rules(
            requirement,
            ["syn_004"],
            extractions,
            {"syn_001": "business_license", "syn_004": "project_experience"},
            date(2025, 8, 28),
        )
        if rule.rule_type == "company_name_consistency"
    )
    assert company.result == RuleResultStatus.pass_


def test_project_signed_date_threshold_fails_even_if_acceptance_is_later() -> None:
    extraction = MaterialExtractionResponse(
        document_id="syn_005",
        projects=[
            ProjectFact(
                project_name="旧业绩",
                signed_date=date(2021, 11, 20),
                acceptance_date=date(2022, 6, 10),
                amount_cny=4_800_000.0,
                evidence=[_ref("syn_005", "合同签订日期 2021年11月20日")],
            )
        ],
    )
    requirement = _req(
        "自2022年1月1日以来类似业绩案例（以合同签订日为准）",
        name="类似业绩",
        category=RequirementCategory.scoring,
    )
    results = evaluate_rules(
        requirement,
        ["syn_005"],
        {"syn_005": extraction},
        {"syn_005": "project_experience"},
        date(2025, 8, 28),
    )
    date_rule = next(rule for rule in results if rule.rule_type == "project_date_threshold")
    assert date_rule.result == RuleResultStatus.fail
    assert date_rule.inputs["threshold_date"] == "2022-01-01"
    assert status_from_failed_rules(results) == MatchStatus.mismatch


def test_project_date_threshold_passes_for_later_contract() -> None:
    extraction = MaterialExtractionResponse(
        document_id="syn_004",
        projects=[
            ProjectFact(
                project_name="新业绩",
                signed_date=date(2024, 8, 15),
                amount_cny=9_600_000.0,
                evidence=[_ref("syn_004", "合同签订日期 2024年08月15日")],
            )
        ],
    )
    requirement = _req(
        "自2022年1月1日以来类似业绩案例（以合同签订日为准）",
        name="类似业绩",
        category=RequirementCategory.scoring,
    )
    date_rule = next(
        rule
        for rule in evaluate_rules(
            requirement,
            ["syn_004"],
            {"syn_004": extraction},
            {"syn_004": "project_experience"},
            date(2025, 8, 28),
        )
        if rule.rule_type == "project_date_threshold"
    )
    assert date_rule.result == RuleResultStatus.pass_


def test_amount_threshold_sums_contract_amounts_and_fails_below_threshold() -> None:
    extraction = MaterialExtractionResponse(
        document_id="syn_004",
        projects=[
            ProjectFact(
                project_name="A",
                amount_cny=1_280_000.0,
                evidence=[_ref("syn_004", "合同金额 128万元")],
            ),
            ProjectFact(
                project_name="B",
                amount_cny=860_000.0,
                evidence=[_ref("syn_004", "合同金额 86万元")],
            ),
        ],
    )
    requirement = _req(
        "累计合同金额不低于300万元",
        name="合同金额",
        category=RequirementCategory.scoring,
    )
    results = evaluate_rules(
        requirement,
        ["syn_004"],
        {"syn_004": extraction},
        {"syn_004": "project_experience"},
        date(2025, 8, 28),
    )
    amount = next(rule for rule in results if rule.rule_type == "amount_threshold")
    assert amount.result == RuleResultStatus.fail
    assert amount.inputs["observed_total_wan"] == 214.0
    assert amount.inputs["threshold_wan"] == 300.0
    assert status_from_failed_rules(results) == MatchStatus.mismatch

    passing = extraction.model_copy(
        update={
            "projects": [
                ProjectFact(
                    project_name="A",
                    amount_cny=3_000_000.0,
                    evidence=[_ref("syn_004", "合同金额 300万元")],
                )
            ]
        }
    )
    pass_rule = next(
        rule
        for rule in evaluate_rules(
            requirement,
            ["syn_004"],
            {"syn_004": passing},
            {"syn_004": "project_experience"},
            date(2025, 8, 28),
        )
        if rule.rule_type == "amount_threshold"
    )
    assert pass_rule.result == RuleResultStatus.pass_
