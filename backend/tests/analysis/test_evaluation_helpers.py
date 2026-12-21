from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from app.schemas.enums import (
    DocumentRole,
    MatchStatus,
    MaterialType,
    RequirementCategory,
    RuleResultStatus,
)
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult, RuleResult
from app.schemas.project import Project
from app.schemas.requirement import Requirement
from app.services.analysis.engine import AnalysisDiagnostics
from tests.analysis.helpers import make_parsed_document


def _load_eval_module(repo_root: Path):
    path = repo_root / "evaluation" / "ai_matching" / "run_evaluation.py"
    spec = importlib.util.spec_from_file_location("p1_02_run_evaluation", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _bundle(repo_root: Path, tender, materials=None):
    module = _load_eval_module(repo_root)
    bundle = module.SeedBundle(
        project=Project(id="eval_proj", name="eval"),
        tender_parsed=tender,
        material_parsed=materials or {},
        documents={},
        ground_truth={},
        matching_cases={},
        materials_meta={},
        material_ids=list((materials or {}).keys()),
    )
    return module, bundle


def test_scoped_case_requirement_uses_only_target_scope(repo_root: Path) -> None:
    module = _load_eval_module(repo_root)
    case = {
        "case_id": "case_003",
        "requirement_id": "tender_001_r18",
        "target_scope": "ISO45001 职业健康安全管理体系认证证书",
        "expected_status": "missing",
        "material_ids": [],
    }
    gt = {
        "requirement_id": "tender_001_r18",
        "description": "包一企业实力评分：具备ISO9001...同项含ISO27001/ISO45001/ISO14001",
        "category": "scoring",
        "mandatory": False,
        "page_number": 64,
    }
    requirement = module._scoped_case_requirement(case, {"tender_001_r18": gt})
    assert requirement.name == case["target_scope"]
    assert requirement.description == case["target_scope"]
    assert requirement.source.source_text == case["target_scope"]
    assert "ISO9001" not in requirement.description
    assert requirement.category == RequirementCategory.scoring
    assert requirement.mandatory is False
    assert requirement.extraction_warnings == ["evaluation_case_scoped_requirement"]


def test_requirement_extraction_metrics_do_not_count_extras_as_hallucination(
    repo_root: Path,
) -> None:
    tender = make_parsed_document(
        "tender_001",
        role=DocumentRole.tender,
        pages=[
            [
                ("b1", "1. 投标人须提供营业执照副本扫描件。"),
                ("b2", "投标人须提供项目实施方案。"),
            ]
        ],
    )
    module, bundle = _bundle(repo_root, tender)
    bundle = module.SeedBundle(
        **{
            **bundle.__dict__,
            "ground_truth": {
                "requirements": [
                    {
                        "requirement_id": "r01",
                        "category": "qualification",
                        "mandatory": True,
                        "page_number": 1,
                        "source_text": "1. 投标人须提供营业执照副本扫描件。",
                    },
                    {
                        "requirement_id": "r02",
                        "category": "qualification",
                        "mandatory": True,
                        "page_number": 1,
                        "source_text": "投标人须提供社保缴纳证明。",
                    },
                ]
            },
        }
    )
    extracted = [
        Requirement(
            id="req_1",
            project_id="eval_proj",
            category=RequirementCategory.qualification,
            name="营业执照",
            description="提供营业执照副本",
            mandatory=True,
            source=EvidenceRef(
                document_id="tender_001",
                page_number=1,
                block_ids=["b1"],
                source_text="1. 投标人须提供营业执照副本扫描件。",
            ),
        ),
        Requirement(
            id="req_2",
            project_id="eval_proj",
            category=RequirementCategory.technical,
            name="实施方案",
            description="提供项目实施方案",
            mandatory=True,
            source=EvidenceRef(
                document_id="tender_001",
                page_number=1,
                block_ids=["b2"],
                source_text="投标人须提供项目实施方案。",
            ),
        ),
    ]
    metrics = module._requirement_extraction_metrics(bundle, extracted)
    assert metrics["gt_total"] == 2
    assert metrics["gt_matched"] == 1
    assert metrics["recall"] == 0.5
    assert metrics["field_accuracy"] == 1.0
    assert metrics["citation_invalid_count"] == 0
    assert metrics["extra_requirements_count"] == 1
    assert metrics["extra_requirements"][0]["review_status"] == "pending_manual_review"
    assert "不直接计为 hallucination" in metrics["extra_requirements_note"]


def test_matching_metrics_check_rules_evidence_and_no_evidence(repo_root: Path) -> None:
    material = make_parsed_document(
        "syn_001",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[[("m1", "营业执照（副本） 名称 示例公司")]],
    )
    module, bundle = _bundle(
        repo_root, make_parsed_document("t", pages=[[("t1", "x")]]), {"syn_001": material}
    )
    evidence = EvidenceRef(
        document_id="syn_001",
        page_number=1,
        block_ids=["m1"],
        source_text="营业执照（副本） 名称 示例公司",
    )
    match = MatchResult(
        id="m1",
        requirement_id="r01",
        status=MatchStatus.matched,
        reasoning="匹配",
        evidence=[evidence],
        rule_results=[
            RuleResult(
                rule_type="company_name_consistency",
                result=RuleResultStatus.pass_,
                reason="一致",
                inputs={},
            )
        ],
        requires_human_review=False,
        provider="openai_compatible",
        model="test-model",
        prompt_version="match_evidence_v1",
        provider_run_id="run_1",
    )
    cases = [
        {
            "case_id": "case_001",
            "requirement_id": "r01",
            "title": "正向",
            "expected_status": "matched",
        }
    ]
    metrics = module._case_matching_metrics(bundle, cases, {"case_001": match})
    assert metrics["status_correct"] == 1
    assert metrics["status_accuracy"] == 1.0
    assert metrics["rule_consistency_rate"] == 1.0
    assert metrics["no_evidence_conclusions"] == 0
    assert metrics["evidence_grounded_count"] == 1


def test_aggregate_runs_reports_mean_and_variance(repo_root: Path) -> None:
    module = _load_eval_module(repo_root)
    runs = [
        {
            "requirement_extraction": {"recall": 0.8, "field_accuracy": 1.0},
            "matching": {
                "status_accuracy": 0.9,
                "rule_consistency_rate": 1.0,
                "no_evidence_conclusions": 0,
            },
            "schema_pass_rate": 1.0,
            "llm_http_calls": 19,
            "latency_ms_total": 1000,
            "token_usage": {"total_tokens": 100},
        },
        {
            "requirement_extraction": {"recall": 0.6, "field_accuracy": 0.9},
            "matching": {
                "status_accuracy": 0.8,
                "rule_consistency_rate": 1.0,
                "no_evidence_conclusions": 0,
            },
            "schema_pass_rate": 1.0,
            "llm_http_calls": 20,
            "latency_ms_total": 1200,
            "token_usage": {"total_tokens": 120},
        },
    ]
    aggregate = module.aggregate_runs(runs)
    assert aggregate["run_count"] == 2
    recall = aggregate["metrics"]["requirement_extraction.recall"]
    assert recall["mean"] == 0.7
    assert recall["stdev"] == 0.1
    assert recall["values"] == [0.8, 0.6]
    assert aggregate["metrics"]["token_usage.total_tokens"]["mean"] == 110.0
    assert aggregate["metrics"]["schema_pass_rate"]["mean"] == 1.0
    assert aggregate["metrics"]["llm_http_calls"]["mean"] == 19.5
    assert "s.c.h.e.m.a._.p.a.s.s._.r.a.t.e" not in aggregate["metrics"]


def test_manifest_document_policy_defaults_false_until_explicit_flag(
    repo_root: Path,
) -> None:
    module = _load_eval_module(repo_root)
    entry = {
        "file_name": "synthetic_01_business_license.pdf",
        "sha256": "a" * 64,
        "size_bytes": 100,
        "local_path": "synthetic/synthetic_01_business_license.pdf",
        "synthetic": True,
        "page_count": 1,
    }
    denied = module._document_from_manifest(
        project_id="p1",
        document_id="syn_001",
        entry=entry,
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        page_count=1,
        allow_external=False,
    )
    assert denied.external_processing_allowed is False
    assert denied.external_processing_note is None
    allowed = module._document_from_manifest(
        project_id="p1",
        document_id="syn_001",
        entry=entry,
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        page_count=1,
        allow_external=True,
    )
    assert allowed.external_processing_allowed is True
    assert allowed.external_processing_note


def test_analysis_diagnostics_defaults_are_isolated() -> None:
    first = AnalysisDiagnostics()
    second = AnalysisDiagnostics()
    first.requirement_drafts_rejected.append("x")
    assert second.requirement_drafts_rejected == []
