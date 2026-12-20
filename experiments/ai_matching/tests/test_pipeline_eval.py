from __future__ import annotations

import json
from pathlib import Path

from src.evaluate import evaluate_run
from src.pipeline import run_pipeline


def test_pipeline_writes_required_outputs_and_metadata(fixtures_dir, tmp_path):
    out_dir = tmp_path / "outputs"
    result = run_pipeline(fixtures_dir, out_dir, provider_name="mock")
    for name in ("requirements.json", "matches.json", "risks.json", "run_metadata.json"):
        assert (out_dir / name).exists()
    requirements = json.loads((out_dir / "requirements.json").read_text(encoding="utf-8"))
    matches = json.loads((out_dir / "matches.json").read_text(encoding="utf-8"))
    risks = json.loads((out_dir / "risks.json").read_text(encoding="utf-8"))

    assert requirements["provider"] == "mock"
    assert matches["provider"] == "mock"
    assert matches["base_date"] == "2026-12-20"
    assert requirements["prompt_version"] == "extract_requirements_v1"
    assert len(requirements["requirements"]) == 17
    assert len(matches["matches"]) == 17
    assert result["run_metadata"]["meta"]["real_model_called"] is False
    assert "合成" in result["run_metadata"]["data_note"]

    # Rule inputs, results and reasons are stored separately in risks.json.
    assert risks["provider"] == "deterministic_rule"
    assert risks["rule_results"]
    assert all("inputs" in item and "reason" in item and "result" in item for item in risks["rule_results"])
    failed = [item for item in risks["rule_results"] if item["result"] == "fail"]
    assert {(item["requirement_id"], item["rule_type"]) for item in failed} == {
        ("R003", "certificate_validity"),
        ("R007", "company_name_consistency"),
        ("R010", "amount_threshold"),
    }
    assert risks["failed_rule_count"] == 3
    risk_ids = {item["requirement_id"] for item in risks["risk_items"]}
    assert {"R003", "R006", "R007", "R010", "R015", "R016", "R017"} <= risk_ids


def test_golden_evaluation_reports_small_sample_metrics_and_failures(fixtures_dir, tmp_path):
    out_dir = tmp_path / "outputs"
    run_pipeline(fixtures_dir, out_dir, provider_name="mock")
    evaluation = evaluate_run(fixtures_dir, out_dir)
    metrics = evaluation["metrics"]

    assert metrics["extraction"]["extracted_count"] == 17
    assert metrics["extraction"]["fields_correct"] == metrics["extraction"]["fields_total"] == 68
    assert metrics["extraction"]["issues"] == []

    assert metrics["citation"]["golden_evidence_matched"] == 13
    assert metrics["citation"]["golden_evidence_total"] == 13
    assert metrics["citation"]["actual_evidence_refs"] == 13
    assert metrics["citation"]["grounded_evidence_refs"] == 13
    assert metrics["citation"]["invalid_evidence_refs"] == []

    assert metrics["matching"]["status_correct"] == 15
    assert metrics["matching"]["total"] == 17
    assert metrics["matching"]["no_evidence_conclusions"] == 0
    failed_ids = {case["requirement_id"] for case in evaluation["failure_cases"]}
    assert failed_ids == {"R008", "R013"}

    assert metrics["rules"]["correct"] == metrics["rules"]["total"] == 15
    assert metrics["rules"]["mismatches"] == []
    assert "不外推" in evaluation["scope_note"]
    assert evaluation["provider_info"]["provider"] == "mock"


def test_cli_exit_code_zero_and_creates_files(fixtures_dir, tmp_path):
    from src.pipeline import main

    out_dir = tmp_path / "cli_out"
    code = main(
        [
            "--fixtures-dir",
            str(fixtures_dir),
            "--out-dir",
            str(out_dir),
            "--provider",
            "mock",
            "--evaluate",
        ]
    )
    assert code == 0
    assert (out_dir / "evaluation.json").exists()


def test_cli_writes_extraction_errors_for_missing_real_model_config(fixtures_dir, tmp_path, monkeypatch):
    from src.pipeline import main

    monkeypatch.delenv("AI_MATCHING_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    out_dir = tmp_path / "real_out"
    code = main(
        [
            "--fixtures-dir",
            str(fixtures_dir),
            "--out-dir",
            str(out_dir),
            "--provider",
            "openai_compatible",
        ]
    )
    assert code == 2
    error = json.loads((out_dir / "extraction_errors.json").read_text(encoding="utf-8"))
    assert "AI_MATCHING_API_KEY" in error["error"]
