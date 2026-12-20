"""Contract tests for evidence, matching, rules, jobs, risks, tasks and provider runs."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas import (
    AnalysisJob,
    AnalysisJobStatus,
    AnalysisStep,
    AnalysisTransitionError,
    EvidenceRef,
    EvidenceValidationError,
    MatchResult,
    ParsedBlock,
    ParsedDocument,
    ParsedPage,
    ProjectAnalysisBundle,
    ProviderRun,
    Risk,
    RuleResult,
    Task,
    normalize_whitespace,
    validate_analysis_transition,
    verify_evidence_ref,
)


def _load_example(contracts_root: Path) -> dict:
    return json.loads(
        (contracts_root / "examples" / "complete_analysis.json").read_text(encoding="utf-8")
    )


def _parsed_documents(contracts_root: Path) -> dict[str, ParsedDocument]:
    example = _load_example(contracts_root)
    return {
        item["document_id"]: ParsedDocument.model_validate(item)
        for item in example["parsed_documents"]
    }


def test_evidence_whitespace_normalization_and_nullable_bbox(contracts_root: Path) -> None:
    documents = _parsed_documents(contracts_root)
    evidence = EvidenceRef(
        document_id="doc_demo_tender",
        page_number=1,
        block_ids=["block_0001_0002"],
        source_text="投标人须具备有效的 ISO27001\n信息安全管理体系认证证书。",
        bbox=None,
    )
    verify_evidence_ref(evidence, documents)
    assert normalize_whitespace("A B\nC\tD") == "ABCD"


def test_invalid_page_numbers_rejected(contracts_root: Path) -> None:
    with pytest.raises(ValidationError):
        EvidenceRef(
            document_id="doc_demo_tender",
            page_number=0,
            block_ids=["block_0001_0001"],
            source_text="任意文本",
        )
    with pytest.raises(ValidationError):
        ParsedPage(page_number=0)

    documents = _parsed_documents(contracts_root)
    page_two_evidence = EvidenceRef(
        document_id="doc_demo_tender",
        page_number=2,
        block_ids=["block_0001_0001"],
        source_text="任意文本",
    )
    with pytest.raises(EvidenceValidationError, match="out of range"):
        verify_evidence_ref(page_two_evidence, documents)

    page = ParsedPage(page_number=1, text="第一页")
    with pytest.raises(ValidationError, match="does not match number of pages"):
        ParsedDocument(
            document_id="doc_gap",
            file_name="gap.pdf",
            document_role="tender",
            page_count=2,
            pages=[page],
            parser={"provider": "test", "version": "1", "mode": "local"},
        )
    with pytest.raises(ValidationError, match="contiguous"):
        ParsedDocument(
            document_id="doc_order",
            file_name="order.pdf",
            document_role="tender",
            page_count=2,
            pages=[ParsedPage(page_number=1), ParsedPage(page_number=3)],
            parser={"provider": "test", "version": "1", "mode": "local"},
        )
    with pytest.raises(ValidationError, match="block .* does not match page"):
        ParsedPage(
            page_number=2,
            blocks=[ParsedBlock(block_id="b1", page_number=1, text="错页 block")],
        )


def test_forged_evidence_rejected(contracts_root: Path) -> None:
    documents = _parsed_documents(contracts_root)
    forged_text = EvidenceRef(
        document_id="doc_demo_iso27001",
        page_number=1,
        block_ids=["block_0001_0002"],
        source_text="有效期至2099年12月31日",
    )
    with pytest.raises(EvidenceValidationError, match="not a contiguous substring"):
        verify_evidence_ref(forged_text, documents)

    forged_block = EvidenceRef(
        document_id="doc_demo_iso27001",
        page_number=1,
        block_ids=["block_0001_9999"],
        source_text="有效期至2025年6月30日",
    )
    with pytest.raises(EvidenceValidationError, match="not found"):
        verify_evidence_ref(forged_block, documents)

    non_contiguous = EvidenceRef(
        document_id="doc_demo_tender",
        page_number=1,
        block_ids=["block_0001_0001", "block_0001_0003"],
        source_text="投标人须提供有效的营业执照副本扫描件。",
    )
    with pytest.raises(EvidenceValidationError, match="contiguous blocks"):
        verify_evidence_ref(non_contiguous, documents)

    example = _load_example(contracts_root)
    forged_requirement = copy.deepcopy(example)
    forged_requirement["requirements"][0]["source"]["source_text"] = "伪造的招标原文"
    with pytest.raises(ValidationError, match="requirement req_001"):
        ProjectAnalysisBundle.model_validate(forged_requirement)

    forged_match = copy.deepcopy(example)
    forged_match["matches"][0]["evidence"][0]["source_text"] = "有效期至2099年12月31日"
    with pytest.raises(ValidationError, match="match match_001"):
        ProjectAnalysisBundle.model_validate(forged_match)


def test_invalid_match_status_contracts(contracts_root: Path) -> None:
    example = _load_example(contracts_root)
    matched = example["matches"][1]
    expired = example["matches"][0]
    missing = example["matches"][2]

    invalid_enum = copy.deepcopy(matched)
    invalid_enum["status"] = "approved"
    with pytest.raises(ValidationError):
        MatchResult.model_validate(invalid_enum)

    no_evidence = copy.deepcopy(matched)
    no_evidence["evidence"] = []
    with pytest.raises(ValidationError, match="requires at least one evidence"):
        MatchResult.model_validate(no_evidence)

    matched_with_failed_rule = copy.deepcopy(matched)
    matched_with_failed_rule["rule_results"][0]["result"] = "fail"
    with pytest.raises(ValidationError, match="failing rule_results"):
        MatchResult.model_validate(matched_with_failed_rule)

    matched_with_undetermined_rule = copy.deepcopy(matched)
    matched_with_undetermined_rule["rule_results"][0]["result"] = "undetermined"
    with pytest.raises(ValidationError, match="requires all rule_results to pass"):
        MatchResult.model_validate(matched_with_undetermined_rule)

    missing_with_evidence = copy.deepcopy(missing)
    missing_with_evidence["evidence"] = copy.deepcopy(matched["evidence"])
    with pytest.raises(ValidationError, match="missing match must not cite"):
        MatchResult.model_validate(missing_with_evidence)

    expired_without_review = copy.deepcopy(expired)
    expired_without_review["requires_human_review"] = False
    with pytest.raises(ValidationError, match="requires_human_review=true"):
        MatchResult.model_validate(expired_without_review)

    expired_without_rule = copy.deepcopy(expired)
    expired_without_rule["rule_results"] = []
    with pytest.raises(ValidationError, match="expired status requires"):
        MatchResult.model_validate(expired_without_rule)

    mismatch_without_review = copy.deepcopy(example["matches"][3])
    mismatch_without_review["requires_human_review"] = False
    with pytest.raises(ValidationError, match="requires_human_review=true"):
        MatchResult.model_validate(mismatch_without_review)

    pending_review = {
        **copy.deepcopy(missing),
        "status": "pending_review",
        "requires_human_review": False,
    }
    with pytest.raises(ValidationError, match="requires_human_review=true"):
        MatchResult.model_validate(pending_review)

    partially_matched = {
        **copy.deepcopy(matched),
        "status": "partially_matched",
        "requires_human_review": False,
    }
    with pytest.raises(ValidationError, match="requires_human_review=true"):
        MatchResult.model_validate(partially_matched)

    invalid_rule_result = copy.deepcopy(matched)
    invalid_rule_result["rule_results"][0]["result"] = "maybe"
    with pytest.raises(ValidationError):
        RuleResult.model_validate(invalid_rule_result["rule_results"][0])

    blank_provider = copy.deepcopy(matched)
    blank_provider["provider"] = " "
    with pytest.raises(ValidationError):
        MatchResult.model_validate(blank_provider)


def test_analysis_job_state_machine_and_validation(contracts_root: Path) -> None:
    example = _load_example(contracts_root)
    completed = example["analysis_job"]

    chain = [
        AnalysisJobStatus.queued,
        AnalysisJobStatus.parsing,
        AnalysisJobStatus.extracting_requirements,
        AnalysisJobStatus.extracting_materials,
        AnalysisJobStatus.retrieving_evidence,
        AnalysisJobStatus.matching,
        AnalysisJobStatus.checking_rules,
        AnalysisJobStatus.completed,
    ]
    for current, target in zip(chain, chain[1:], strict=False):
        validate_analysis_transition(current, target)
    for active in chain[1:-1]:
        validate_analysis_transition(active, AnalysisJobStatus.failed)
        validate_analysis_transition(active, AnalysisJobStatus.queued)

    invalid_transitions = [
        (AnalysisJobStatus.queued, AnalysisJobStatus.completed),
        (AnalysisJobStatus.queued, AnalysisJobStatus.matching),
        (AnalysisJobStatus.parsing, AnalysisJobStatus.matching),
        (AnalysisJobStatus.completed, AnalysisJobStatus.parsing),
        (AnalysisJobStatus.failed, AnalysisJobStatus.queued),
    ]
    for current, target in invalid_transitions:
        with pytest.raises(AnalysisTransitionError):
            validate_analysis_transition(current, target)

    invalid_enum = copy.deepcopy(completed)
    invalid_enum["status"] = "running"
    with pytest.raises(ValidationError):
        AnalysisJob.model_validate(invalid_enum)

    active_mismatch = copy.deepcopy(completed)
    active_mismatch.update(
        {
            "status": "parsing",
            "current_step": None,
            "completed_at": None,
        }
    )
    with pytest.raises(ValidationError, match="current_step must equal active status"):
        AnalysisJob.model_validate(active_mismatch)

    queued_with_step = copy.deepcopy(completed)
    queued_with_step.update(
        {
            "status": "queued",
            "current_step": "parsing",
            "completed_at": None,
        }
    )
    with pytest.raises(ValidationError, match="queued job must have current_step=null"):
        AnalysisJob.model_validate(queued_with_step)

    failed_without_error = copy.deepcopy(completed)
    failed_without_error.update({"status": "failed", "current_step": None})
    with pytest.raises(ValidationError, match="failed job requires error_code"):
        AnalysisJob.model_validate(failed_without_error)

    completed_without_time = copy.deepcopy(completed)
    completed_without_time["completed_at"] = None
    with pytest.raises(ValidationError, match="terminal job requires completed_at"):
        AnalysisJob.model_validate(completed_without_time)

    active_with_completed_at = copy.deepcopy(completed)
    active_with_completed_at.update({"status": "checking_rules", "current_step": "checking_rules"})
    with pytest.raises(ValidationError, match="completed_at is only allowed"):
        AnalysisJob.model_validate(active_with_completed_at)

    valid_failed = copy.deepcopy(completed)
    valid_failed.update(
        {
            "status": "failed",
            "current_step": AnalysisStep.matching.value,
            "error_code": "provider_timeout",
            "error_message": "LLM Provider 请求超时，已停止自动重试。",
        }
    )
    job = AnalysisJob.model_validate(valid_failed)
    assert job.status == AnalysisJobStatus.failed


def test_risk_task_and_provider_validation(contracts_root: Path) -> None:
    example = _load_example(contracts_root)
    risk = copy.deepcopy(example["risks"][0])
    risk["severity"] = "urgent"
    with pytest.raises(ValidationError):
        Risk.model_validate(risk)

    task_without_reference = {
        "id": "task_bad",
        "project_id": "proj_demo_001",
        "requirement_id": None,
        "risk_id": None,
        "title": "无引用任务",
        "description": "任务必须关联要求或风险。",
        "priority": "high",
        "status": "todo",
    }
    with pytest.raises(ValidationError, match="must reference requirement_id or risk_id"):
        Task.model_validate(task_without_reference)

    invalid_task_status = copy.deepcopy(example["tasks"][0])
    invalid_task_status["status"] = "blocked"
    with pytest.raises(ValidationError):
        Task.model_validate(invalid_task_status)

    provider_run = copy.deepcopy(example["provider_runs"][0])
    provider_run["success"] = False
    provider_run["error_code"] = None
    provider_run["error_message"] = None
    with pytest.raises(ValidationError, match="failed provider run requires error_code"):
        ProviderRun.model_validate(provider_run)

    provider_run_with_bad_hash = copy.deepcopy(example["provider_runs"][0])
    provider_run_with_bad_hash["input_hash"] = "not-a-sha256"
    with pytest.raises(ValidationError):
        ProviderRun.model_validate(provider_run_with_bad_hash)


def test_bundle_cross_reference_checks(contracts_root: Path) -> None:
    example = _load_example(contracts_root)

    duplicate_requirement = copy.deepcopy(example)
    duplicate_requirement["requirements"][1]["id"] = "req_001"
    with pytest.raises(ValidationError, match="duplicate requirement id"):
        ProjectAnalysisBundle.model_validate(duplicate_requirement)

    unknown_risk_match = copy.deepcopy(example)
    unknown_risk_match["risks"][0]["match_id"] = "match_999"
    with pytest.raises(ValidationError, match="unknown match"):
        ProjectAnalysisBundle.model_validate(unknown_risk_match)

    unknown_task_risk = copy.deepcopy(example)
    unknown_task_risk["tasks"][0]["risk_id"] = "risk_999"
    with pytest.raises(ValidationError, match="unknown risk"):
        ProjectAnalysisBundle.model_validate(unknown_task_risk)

    unknown_provider_run = copy.deepcopy(example)
    unknown_provider_run["matches"][0]["provider_run_id"] = "prun_missing"
    with pytest.raises(ValidationError, match="unknown provider_run"):
        ProjectAnalysisBundle.model_validate(unknown_provider_run)
