from __future__ import annotations

from datetime import date

from app.ports import AnalysisInput
from app.providers.llm.provider import OpenAICompatibleProvider
from app.schemas.enums import (
    DocumentRole,
    MatchStatus,
    MaterialType,
)
from app.schemas.validation import verify_match_evidence
from app.services.analysis.engine import AnalysisEngine
from tests.analysis.helpers import (
    TransportScript,
    chat_response,
    make_document,
    make_parsed_document,
    make_project,
    make_settings,
)


def _pipeline_fixtures():
    tender = make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[
            [
                ("t1", "1. 投标人须提供有效的营业执照副本扫描件。"),
                ("t2", "2. 自2022年1月1日以来类似业绩案例，以合同签订日为准。"),
                ("t3", "3. 投标人须提供项目实施方案，包含进度计划和人员配置。"),
                ("t4", "4. 投标文件只能有一个方案投标。"),
                ("t5", "5. 投标人须提供ISO45001职业健康安全管理体系认证证书。"),
            ],
            [("t6", "6. 投标人须提供ISO27001信息安全管理体系认证证书。")],
        ],
    )
    materials = [
        make_parsed_document(
            "syn_001",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.business_license,
            pages=[
                [
                    (
                        "m1",
                        "营业执照（副本） 名称 星澜智算科技（演示）有限公司 "
                        "统一社会信用代码 SYNTHETIC-DEMO-910001",
                    )
                ]
            ],
        ),
        make_parsed_document(
            "syn_003",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.certification,
            pages=[
                [
                    (
                        "m2",
                        "信息安全管理体系认证证书 ISO/IEC 27001:2022 "
                        "获证组织 星澜智算科技（演示）有限公司 有效期至 2025年06月30日",
                    )
                ]
            ],
        ),
        make_parsed_document(
            "syn_005",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.project_experience,
            pages=[
                [
                    (
                        "m3",
                        "项目业绩证明 供应商 星澜智算科技（演示）有限公司 "
                        "统一社会信用代码 SYNTHETIC-DEMO-910001 "
                        "合同签订日期 2021年11月20日 验收日期 2022年06月10日",
                    )
                ]
            ],
        ),
        make_parsed_document(
            "plan_1",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.technical_document,
            pages=[
                [
                    (
                        "m4",
                        "项目实施方案节选 本方案节选未包含人员配置章节，仅提供进度计划。",
                    )
                ]
            ],
        ),
    ]
    return tender, materials


def _policies():
    return {
        "tender_1": make_document("tender_1", allowed=True),
        "syn_001": make_document(
            "syn_001",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.business_license,
            allowed=True,
        ),
        "syn_003": make_document(
            "syn_003",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.certification,
            allowed=True,
        ),
        "syn_005": make_document(
            "syn_005",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.project_experience,
            allowed=True,
        ),
        "plan_1": make_document(
            "plan_1",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.technical_document,
            allowed=True,
        ),
    }


def _handlers(calls: dict[str, int]):
    def select(payload: dict) -> dict:
        calls["select"] = calls.get("select", 0) + 1
        return {"block_ids": ["t1", "t2", "t3", "t4", "t5", "t6"]}

    def extract(payload: dict) -> dict:
        calls["extract"] = calls.get("extract", 0) + 1
        return {
            "requirements": [
                {
                    "name": "营业执照副本",
                    "description": "提供有效的营业执照副本扫描件",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t1"],
                    "source_text": "1. 投标人须提供有效的营业执照副本扫描件。",
                },
                {
                    "name": "类似业绩",
                    "description": "自2022年1月1日以来类似业绩案例，以合同签订日为准",
                    "category": "scoring",
                    "mandatory": False,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t2"],
                    "source_text": "2. 自2022年1月1日以来类似业绩案例，以合同签订日为准。",
                },
                {
                    "name": "项目实施方案",
                    "description": "提供项目实施方案，包含进度计划和人员配置",
                    "category": "technical",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t3"],
                    "source_text": "3. 投标人须提供项目实施方案，包含进度计划和人员配置。",
                },
                {
                    "name": "单一方案投标",
                    "description": "投标文件只能有一个方案投标",
                    "category": "submission",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t4"],
                    "source_text": "4. 投标文件只能有一个方案投标。",
                },
                {
                    "name": "ISO45001认证",
                    "description": "提供ISO45001职业健康安全管理体系认证证书",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 1,
                    "block_ids": ["t5"],
                    "source_text": "5. 投标人须提供ISO45001职业健康安全管理体系认证证书。",
                },
                {
                    "name": "ISO27001认证",
                    "description": "提供ISO27001信息安全管理体系认证证书",
                    "category": "qualification",
                    "mandatory": True,
                    "document_id": "tender_1",
                    "page_number": 2,
                    "block_ids": ["t6"],
                    "source_text": "6. 投标人须提供ISO27001信息安全管理体系认证证书。",
                },
            ]
        }

    def material(payload: dict) -> dict:
        calls["material"] = calls.get("material", 0) + 1
        doc_id = payload["document_id"]
        if doc_id == "syn_001":
            return {
                "document_id": "syn_001",
                "company_name": "星澜智算科技（演示）有限公司",
                "credit_code": "SYNTHETIC-DEMO-910001",
                "identity_evidence": [
                    {
                        "document_id": "syn_001",
                        "page_number": 1,
                        "block_ids": ["m1"],
                        "source_text": "名称 星澜智算科技（演示）有限公司",
                    },
                    {
                        "document_id": "syn_999",
                        "page_number": 1,
                        "block_ids": ["ghost"],
                        "source_text": "不存在的引用",
                    },
                ],
            }
        if doc_id == "syn_003":
            return {
                "document_id": "syn_003",
                "company_name": "星澜智算科技（演示）有限公司",
                "identity_evidence": [
                    {
                        "document_id": "syn_003",
                        "page_number": 1,
                        "block_ids": ["m2"],
                        "source_text": "获证组织 星澜智算科技（演示）有限公司",
                    }
                ],
                "certificates": [
                    {
                        "certificate_type": "信息安全管理体系认证证书",
                        "standard": "ISO/IEC 27001:2022",
                        "certificate_no": "SYN-27001-007",
                        "holder_name": "星澜智算科技（演示）有限公司",
                        "valid_from": "2022-07-01",
                        "valid_until": "2025-06-30",
                        "evidence": [
                            {
                                "document_id": "syn_003",
                                "page_number": 1,
                                "block_ids": ["m2"],
                                "source_text": "有效期至 2025年06月30日",
                            }
                        ],
                    },
                    {
                        "certificate_type": "伪造证书",
                        "evidence": [
                            {
                                "document_id": "syn_003",
                                "page_number": 1,
                                "block_ids": ["m2"],
                                "source_text": "这段原文不存在于材料中",
                            }
                        ],
                    },
                ],
            }
        if doc_id == "syn_005":
            return {
                "document_id": "syn_005",
                "company_name": "星澜智算科技（演示）有限公司",
                "credit_code": "SYNTHETIC-DEMO-910001",
                "identity_evidence": [
                    {
                        "document_id": "syn_005",
                        "page_number": 1,
                        "block_ids": ["m3"],
                        "source_text": "供应商 星澜智算科技（演示）有限公司",
                    }
                ],
                "projects": [
                    {
                        "project_name": "旧业绩项目",
                        "contract_no": "SYN-PERF-2021-009",
                        "supplier_name": "星澜智算科技（演示）有限公司",
                        "supplier_credit_code": "SYNTHETIC-DEMO-910001",
                        "signed_date": "2021-11-20",
                        "acceptance_date": "2022-06-10",
                        "amount_cny": 4800000.0,
                        "evidence": [
                            {
                                "document_id": "syn_005",
                                "page_number": 1,
                                "block_ids": ["m3"],
                                "source_text": "合同签订日期 2021年11月20日",
                            }
                        ],
                    }
                ],
            }
        return {
            "document_id": doc_id,
            "notes": ["本方案节选未包含人员配置章节"],
        }

    def match(payload: dict) -> dict:
        calls["match"] = calls.get("match", 0) + 1
        name = payload["requirement"]["name"]
        if name == "营业执照副本":
            return {
                "status": "matched",
                "reasoning": "营业执照副本包含名称与统一社会信用代码",
                "evidence": [
                    {
                        "document_id": "syn_001",
                        "page_number": 1,
                        "block_ids": ["m1"],
                        "source_text": "营业执照（副本） 名称 星澜智算科技（演示）有限公司",
                    }
                ],
            }
        if name == "类似业绩":
            return {
                "status": "matched",
                "reasoning": "模型仅因出现合同签订日期关键词判定满足",
                "evidence": [
                    {
                        "document_id": "syn_005",
                        "page_number": 1,
                        "block_ids": ["m3"],
                        "source_text": "项目业绩证明 供应商 星澜智算科技（演示）有限公司 "
                        "统一社会信用代码 SYNTHETIC-DEMO-910001 "
                        "合同签订日期 2021年11月20日",
                    }
                ],
            }
        if name == "项目实施方案":
            return {
                "status": "matched",
                "reasoning": "出现进度计划和人员配置关键词",
                "evidence": [
                    {
                        "document_id": "plan_1",
                        "page_number": 1,
                        "block_ids": ["m4"],
                        "source_text": (
                            "项目实施方案节选 本方案节选未包含人员配置章节，仅提供进度计划。"
                        ),
                    }
                ],
            }
        if name == "ISO27001认证":
            return {
                "status": "matched",
                "reasoning": "模型看到 ISO27001 证书字样即判满足",
                "evidence": [
                    {
                        "document_id": "syn_003",
                        "page_number": 1,
                        "block_ids": ["m2"],
                        "source_text": "信息安全管理体系认证证书 ISO/IEC 27001:2022 "
                        "获证组织 星澜智算科技（演示）有限公司 有效期至 2025年06月30日",
                    }
                ],
            }
        raise AssertionError(f"unexpected match request for {name}")

    return {
        "select_requirement_candidates_v1": select,
        "extract_requirements_v1": extract,
        "extract_material_facts_v1": material,
        "match_evidence_v1": match,
    }


def test_full_engine_pipeline_statuses_rules_risks_tasks_and_provider_runs() -> None:
    tender, materials = _pipeline_fixtures()
    calls: dict[str, int] = {}
    transport = TransportScript(_handlers(calls))
    provider = OpenAICompatibleProvider(make_settings(), transport=transport)
    engine = AnalysisEngine(provider, document_policies=_policies())
    request = AnalysisInput(
        project=make_project("proj_1"),
        tender=tender,
        enterprise_materials=materials,
        base_date=date(2025, 8, 28),
    )
    result, diagnostics = engine.analyze_with_diagnostics(request)

    # Six requirements, six matches; submission and no-candidate missing made no call.
    assert len(result.requirements) == 6
    assert len(result.matches) == 6
    assert calls["select"] == 1
    assert calls["extract"] == 1
    assert calls["material"] == 4
    assert calls["match"] == 4  # license, performance, plan, ISO27001
    assert len(transport.requests) == 10

    by_name = {item.name: item for item in result.requirements}
    by_req_id = {match.requirement_id: match for match in result.matches}

    license_match = by_req_id[by_name["营业执照副本"].id]
    assert license_match.status == MatchStatus.matched
    assert license_match.requires_human_review is False
    assert license_match.evidence and license_match.rule_results
    assert all(rule.result.value == "pass" for rule in license_match.rule_results)

    performance_match = by_req_id[by_name["类似业绩"].id]
    assert performance_match.status == MatchStatus.mismatch
    assert performance_match.requires_human_review is True
    assert any(
        rule.rule_type == "project_date_threshold" for rule in performance_match.rule_results
    )
    assert any(rule.result.value == "fail" for rule in performance_match.rule_results)

    plan_match = by_req_id[by_name["项目实施方案"].id]
    assert plan_match.status == MatchStatus.partially_matched
    assert plan_match.requires_human_review is True
    assert "否定/缺失语境" in plan_match.reasoning

    submission_match = by_req_id[by_name["单一方案投标"].id]
    assert submission_match.status == MatchStatus.pending_review
    assert submission_match.requires_human_review is True
    assert submission_match.provider == "deterministic_router"
    submission_run = next(
        run for run in result.provider_runs if run.id == submission_match.provider_run_id
    )
    assert submission_run.call_count == 0

    missing_match = by_req_id[by_name["ISO45001认证"].id]
    assert missing_match.status == MatchStatus.missing
    assert missing_match.evidence == []
    assert missing_match.provider == "deterministic_retrieval"
    assert "不代表企业实际不具备" in missing_match.reasoning
    missing_run = next(
        run for run in result.provider_runs if run.id == missing_match.provider_run_id
    )
    assert missing_run.call_count == 0

    expired_match = by_req_id[by_name["ISO27001认证"].id]
    assert expired_match.status == MatchStatus.expired
    assert expired_match.requires_human_review is True
    cert_rule = next(
        rule for rule in expired_match.rule_results if rule.rule_type == "certificate_validity"
    )
    assert cert_rule.result.value == "fail"
    assert cert_rule.inputs["base_date"] == "2025-08-28"

    # Every non-missing evidence ref is traceable to persisted blocks.
    for match in result.matches:
        verify_match_evidence(match, [tender, *materials])
        assert any(run.id == match.provider_run_id for run in result.provider_runs)
    assert all(
        match.evidence == [] for match in result.matches if match.status == MatchStatus.missing
    )

    # Material validation dropped invalid evidence without crashing.
    assert diagnostics.material_evidence_dropped >= 2
    assert diagnostics.material_facts_dropped >= 1
    assert diagnostics.match_citations_dropped == 0

    # Unique provider run ids and safe metadata fields.
    run_ids = [run.id for run in result.provider_runs]
    assert len(run_ids) == len(set(run_ids))
    assert len(result.provider_runs) == 12
    assert all(run.input_hash and len(run.input_hash) == 64 for run in result.provider_runs)
    assert all(run.success for run in result.provider_runs)
    assert all(run.model for run in result.provider_runs)

    # Risks/tasks exist for every non-matched conclusion, including missing wording.
    assert len(result.risks) == 5
    assert len(result.tasks) == 5
    risk_by_req = {risk.requirement_id: risk for risk in result.risks}
    assert by_name["营业执照副本"].id not in risk_by_req
    missing_risk = risk_by_req[by_name["ISO45001认证"].id]
    assert "不代表企业实际不具备" in missing_risk.description
    assert missing_risk.severity.value == "high"
    expired_risk = risk_by_req[by_name["ISO27001认证"].id]
    assert expired_risk.risk_type == "certificate_expired"
    assert expired_risk.severity.value == "critical"
    for task in result.tasks:
        assert task.risk_id in {risk.id for risk in result.risks}
        assert task.requirement_id is not None


def test_matching_provider_failure_routes_requirement_to_pending_review() -> None:
    tender, materials = _pipeline_fixtures()
    handlers = _handlers({})

    def failing_match(payload: dict):
        if payload["requirement"]["name"] == "营业执照副本":
            return chat_response('{"not": "matching schema"}')
        return handlers["match_evidence_v1"](payload)

    transport = TransportScript(
        {
            **handlers,
            "match_evidence_v1": failing_match,
        }
    )
    provider = OpenAICompatibleProvider(make_settings(max_retries=1), transport=transport)
    engine = AnalysisEngine(provider, document_policies=_policies())
    result = engine.analyze(
        AnalysisInput(
            project=make_project("proj_1"),
            tender=tender,
            enterprise_materials=materials,
            base_date=date(2025, 8, 28),
        )
    )
    by_name = {item.name: item for item in result.requirements}
    license_match = next(
        match for match in result.matches if match.requirement_id == by_name["营业执照副本"].id
    )
    assert license_match.status == MatchStatus.pending_review
    assert license_match.requires_human_review is True
    assert license_match.evidence == []
    run = next(run for run in result.provider_runs if run.id == license_match.provider_run_id)
    assert run.success is False
    assert run.call_count == 2
    assert run.error_code == "llm_schema_invalid"
    assert "sk-test-secret-value" not in run.model_dump_json()
    # Other requirements still completed; failed run did not break references.
    assert len(result.matches) == 6
