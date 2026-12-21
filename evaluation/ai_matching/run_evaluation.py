#!/usr/bin/env python3
"""P1-02 evaluation harness for real LLM runs on the shared seed sample.

Default mode is `--check`: no network calls, verifies prompts, seed files and
golden references, and reports whether a real model is configured.

Real calls only happen with both:
  1. an explicitly configured model profile (LLM_* or `--models-file`), and
  2. `--run --allow-external` (explicit data-export permission for this eval).

Real outputs are written to `evaluation/ai_matching/outputs/real/<model>/run_XX/`
(ignored by git), never mixed with Mock or fixture output.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.core.policy import ExternalProcessingDenied  # noqa: E402
from app.ports import AnalysisInput  # noqa: E402
from app.providers.llm.provider import (  # noqa: E402
    LLMProviderError,
    OpenAICompatibleProvider,
)
from app.schemas.document import DataOrigin, Document  # noqa: E402
from app.schemas.enums import (  # noqa: E402
    DocumentRole,
    MaterialType,
    ParseStatus,
    RequirementCategory,
)
from app.schemas.evidence import EvidenceRef  # noqa: E402
from app.schemas.parsing import (  # noqa: E402
    ParsedBlock,
    ParsedDocument,
    ParsedPage,
    ParseMetadata,
)
from app.schemas.project import Project  # noqa: E402
from app.schemas.requirement import Requirement  # noqa: E402
from app.schemas.validation import (  # noqa: E402
    EvidenceValidationError,
    normalize_whitespace,
    verify_evidence_ref,
)
from app.services.analysis.engine import AnalysisEngine  # noqa: E402
from app.services.analysis.prompts import PROMPT_FILES, load_prompt  # noqa: E402
from pydantic import SecretStr  # noqa: E402

SEED_DIR = REPO_ROOT / "data" / "seed"
EVAL_DIR = REPO_ROOT / "evaluation" / "ai_matching"
BASE_DATE = date(2025, 8, 28)

_MATERIAL_TYPE_MAP = {
    "business_license": MaterialType.business_license,
    "iso_9001_certificate": MaterialType.certification,
    "iso_27001_certificate": MaterialType.certification,
    "project_performance_proof": MaterialType.project_experience,
    "personnel_qualification": MaterialType.personnel_certificate,
    "financial_audit_report_summary": MaterialType.financial_document,
    "technical_parameter_response": MaterialType.technical_document,
}


@dataclass(frozen=True)
class SeedBundle:
    project: Project
    tender_parsed: ParsedDocument
    material_parsed: dict[str, ParsedDocument]
    documents: dict[str, Document]
    ground_truth: dict[str, Any]
    matching_cases: dict[str, Any]
    materials_meta: dict[str, Any]
    material_ids: list[str]


def _material_type(document_type: str) -> MaterialType:
    if document_type in _MATERIAL_TYPE_MAP:
        return _MATERIAL_TYPE_MAP[document_type]
    if "financial" in document_type or "audit" in document_type:
        return MaterialType.financial_document
    if "project" in document_type or "performance" in document_type:
        return MaterialType.project_experience
    if "personnel" in document_type:
        return MaterialType.personnel_certificate
    if "technical" in document_type:
        return MaterialType.technical_document
    if "certificate" in document_type:
        return MaterialType.certification
    return MaterialType.other


def parse_pdf_for_eval(
    path: Path,
    *,
    document_id: str,
    role: DocumentRole,
    material_type: MaterialType | None,
) -> ParsedDocument:
    """Evaluation-only lightweight PDF text adapter (not the P1-01 parser)."""

    import pdfplumber

    pages: list[ParsedPage] = []
    with pdfplumber.open(path) as pdf:
        for page_index, page in enumerate(pdf.pages, start=1):
            raw_text = page.extract_text() or ""
            lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
            blocks = [
                ParsedBlock(
                    block_id=f"{document_id}_p{page_index:03d}_b{block_index:03d}",
                    page_number=page_index,
                    block_type="text",
                    text=line,
                    bbox=None,
                    lines=[],
                )
                for block_index, line in enumerate(lines, start=1)
            ]
            pages.append(
                ParsedPage(
                    page_number=page_index,
                    printed_page_number=page_index,
                    text="\n".join(line for line in lines),
                    needs_ocr=not bool(lines),
                    blocks=blocks,
                )
            )
    if not pages:
        raise ValueError(f"PDF has no pages: {path}")
    return ParsedDocument(
        document_id=document_id,
        file_name=path.name,
        document_role=role,
        material_type=material_type,
        page_count=len(pages),
        pages=pages,
        parser=ParseMetadata(
            provider="evaluation_pdfplumber_adapter",
            version="eval-1",
            mode="local",
            external_processing_used=False,
        ),
    )


def _document_from_manifest(
    *,
    project_id: str,
    document_id: str,
    entry: dict[str, Any],
    role: DocumentRole,
    material_type: MaterialType | None,
    page_count: int | None,
    allow_external: bool,
) -> Document:
    origin = DataOrigin.synthetic if entry.get("synthetic") else DataOrigin.public_real
    return Document(
        id=document_id,
        project_id=project_id,
        file_name=entry["file_name"],
        document_role=role,
        material_type=material_type,
        sha256=entry["sha256"],
        size_bytes=int(entry["size_bytes"]),
        storage_path=f"data/seed/{entry['local_path']}",
        page_count=page_count or entry.get("page_count"),
        parse_status=ParseStatus.parsed,
        data_origin=origin,
        external_processing_allowed=allow_external,
        external_processing_note=(
            "evaluation CLI --allow-external 显式授权本次评测外发" if allow_external else None
        ),
    )


def load_seed_bundle(*, allow_external: bool) -> SeedBundle:
    tender_manifest = json.loads(
        (SEED_DIR / "tenders" / "manifest.json").read_text(encoding="utf-8")
    )
    materials_meta = json.loads(
        (SEED_DIR / "materials" / "synthetic" / "manifest.json").read_text(encoding="utf-8")
    )
    by_id = {
        item["document_id"]: item
        for item in [*tender_manifest["files"], *materials_meta["files"]]
    }
    ground_truth = json.loads(
        (SEED_DIR / "annotations" / "tender_001" / "requirements.json").read_text(encoding="utf-8")
    )
    matching_cases = json.loads(
        (SEED_DIR / "annotations" / "tender_001" / "matching_cases.json").read_text(encoding="utf-8")
    )
    project = Project(id="eval_proj_tender_001", name="P1-02 种子样本评测项目")

    tender_entry = by_id["tender_001"]
    tender_path = SEED_DIR / tender_entry["local_path"]
    if not tender_path.is_file():
        raise FileNotFoundError(f"missing seed tender PDF: {tender_path}")
    tender_parsed = parse_pdf_for_eval(
        tender_path,
        document_id="tender_001",
        role=DocumentRole.tender,
        material_type=None,
    )
    documents: dict[str, Document] = {
        "tender_001": _document_from_manifest(
            project_id=project.id,
            document_id="tender_001",
            entry=tender_entry,
            role=DocumentRole.tender,
            material_type=None,
            page_count=tender_parsed.page_count,
            allow_external=allow_external,
        )
    }
    material_parsed: dict[str, ParsedDocument] = {}
    material_ids: list[str] = []
    for material in materials_meta["files"]:
        material_id = material["material_id"]
        entry = by_id[material_id]
        path = SEED_DIR / entry["local_path"]
        if not path.is_file():
            raise FileNotFoundError(f"missing seed synthetic PDF: {path}")
        material_type = _material_type(material["document_type"])
        parsed = parse_pdf_for_eval(
            path,
            document_id=material_id,
            role=DocumentRole.enterprise_material,
            material_type=material_type,
        )
        material_parsed[material_id] = parsed
        material_ids.append(material_id)
        documents[material_id] = _document_from_manifest(
            project_id=project.id,
            document_id=material_id,
            entry=entry,
            role=DocumentRole.enterprise_material,
            material_type=material_type,
            page_count=parsed.page_count,
            allow_external=allow_external,
        )
    return SeedBundle(
        project=project,
        tender_parsed=tender_parsed,
        material_parsed=material_parsed,
        documents=documents,
        ground_truth=ground_truth,
        matching_cases=matching_cases,
        materials_meta=materials_meta,
        material_ids=material_ids,
    )


def _ground_truth_location(bundle: SeedBundle, gt: dict[str, Any]) -> dict[str, Any]:
    page_number = int(gt["page_number"])
    page = next((p for p in bundle.tender_parsed.pages if p.page_number == page_number), None)
    if page is None:
        return {"grounded": False, "reason": "page_missing", "block_ids": []}
    normalized_target = normalize_whitespace(gt["source_text"])
    blocks = page.blocks
    for start in range(len(blocks)):
        combined = ""
        ids: list[str] = []
        for block in blocks[start:]:
            combined += block.text
            ids.append(block.block_id)
            normalized_combined = normalize_whitespace(combined)
            if normalized_target in normalized_combined:
                return {
                    "grounded": True,
                    "reason": None,
                    "block_ids": ids,
                    "page_number": page_number,
                    "source_text": gt["source_text"],
                }
            if len(normalized_combined) > len(normalized_target) + 200:
                break
    return {"grounded": False, "reason": "source_text_not_found_on_page", "block_ids": []}


def check_readiness(profiles: list[dict[str, Any]]) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    prompts = {}
    for key in PROMPT_FILES:
        prompt = load_prompt(key)
        prompts[key] = {
            "file": PROMPT_FILES[key],
            "version": prompt.version,
            "chars": len(prompt.text),
        }
    checks["prompts"] = prompts
    checks["prompt_versions_unique"] = len({item["version"] for item in prompts.values()}) == len(
        prompts
    )

    bundle = load_seed_bundle(allow_external=False)
    gt_requirements = bundle.ground_truth["requirements"]
    checks["ground_truth_requirement_count"] = len(gt_requirements)
    locations = {
        item["requirement_id"]: _ground_truth_location(bundle, item) for item in gt_requirements
    }
    checks["ground_truth_grounded"] = sum(1 for value in locations.values() if value["grounded"])
    checks["ground_truth_ungrounded"] = [
        {"requirement_id": key, "reason": value["reason"]}
        for key, value in locations.items()
        if not value["grounded"]
    ]
    checks["ground_truth_category_counts"] = dict(
        Counter(item["category"] for item in gt_requirements)
    )
    cases = bundle.matching_cases["cases"]
    checks["matching_case_count"] = len(cases)
    checks["matching_case_status_counts"] = dict(Counter(item["expected_status"] for item in cases))
    requirement_ids = {item["requirement_id"] for item in gt_requirements}
    valid_material_ids = set(bundle.material_ids)
    case_errors: list[str] = []
    for case in cases:
        if case["requirement_id"] not in requirement_ids:
            case_errors.append(f"{case['case_id']}: unknown requirement")
        for material_id in case["material_ids"]:
            if material_id not in valid_material_ids:
                case_errors.append(f"{case['case_id']}: unknown material {material_id}")
        if case["expected_status"] == "missing" and case["material_ids"]:
            case_errors.append(f"{case['case_id']}: missing case must not scope materials")
    checks["matching_case_errors"] = case_errors
    checks["synthetic_material_count"] = len(bundle.material_ids)
    checks["synthetic_all_marked"] = all(
        bool(item.get("synthetic")) for item in bundle.materials_meta["files"]
    )
    checks["seed_reference_date"] = bundle.matching_cases.get("reference_date")
    checks["profiles"] = profiles
    checks["real_model_configured"] = any(profile.get("available") for profile in profiles)
    checks["real_model_status"] = (
        "configured" if checks["real_model_configured"] else "not_configured"
    )
    checks["network_calls_made"] = 0
    checks["ready_for_real_eval"] = bool(
        checks["prompt_versions_unique"]
        and checks["ground_truth_grounded"] == len(gt_requirements)
        and not case_errors
        and checks["real_model_configured"]
    )
    return checks


def load_profiles(models_file: Path | None) -> list[dict[str, Any]]:
    base_settings = Settings()
    raw_profiles: list[dict[str, Any]]
    if models_file is not None:
        raw_profiles = json.loads(models_file.read_text(encoding="utf-8"))
        if not isinstance(raw_profiles, list):
            raise ValueError("models file must contain a JSON array")
    else:
        raw_profiles = [
            {
                "name": "default",
                "base_url_env": "LLM_BASE_URL",
                "api_key_env": "LLM_API_KEY",
                "model_env": "LLM_MODEL",
                "_use_settings_defaults": True,
            }
        ]
    profiles: list[dict[str, Any]] = []
    for item in raw_profiles:
        name = str(item.get("name") or "").strip()
        if not name:
            raise ValueError("profile name is required")
        base_url_env = str(item.get("base_url_env") or "LLM_BASE_URL")
        api_key_env = str(item.get("api_key_env") or "LLM_API_KEY")
        model_env = str(item.get("model_env") or "LLM_MODEL")
        if item.get("_use_settings_defaults"):
            base_url = base_settings.llm_base_url
            api_key = (
                base_settings.llm_api_key.get_secret_value()
                if base_settings.llm_api_key is not None
                else None
            )
            model = base_settings.llm_model
            missing = [
                env
                for env, value in [
                    ("LLM_BASE_URL", base_url),
                    ("LLM_API_KEY", api_key),
                    ("LLM_MODEL", model),
                ]
                if not value
            ]
        else:
            base_url = item.get("base_url") or os.environ.get(base_url_env)
            api_key = os.environ.get(api_key_env)
            model = item.get("model") or os.environ.get(model_env)
            missing = [
                env
                for env, value in [
                    (base_url_env, base_url),
                    (api_key_env, api_key),
                    (model_env, model),
                ]
                if not value
            ]
        profiles.append(
            {
                "name": name,
                "base_url_env": base_url_env,
                "api_key_env": api_key_env,
                "model_env": model_env,
                "api_key": api_key,
                "base_url": base_url,
                "model": model,
                "available": not missing,
                "missing_env": missing,
            }
        )
    return profiles


def public_profile(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": profile["name"],
        "base_url_env": profile["base_url_env"],
        "api_key_env": profile["api_key_env"],
        "model_env": profile["model_env"],
        "model": profile.get("model"),
        "available": profile["available"],
        "missing_env": profile.get("missing_env", []),
    }


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", value).strip("._-")
    return slug or "model"


def _requirement_extraction_metrics(
    bundle: SeedBundle, requirements: list[Requirement]
) -> dict[str, Any]:
    gt_requirements = bundle.ground_truth["requirements"]
    used: set[int] = set()
    matched_pairs: list[tuple[dict[str, Any], Requirement]] = []
    for gt in gt_requirements:
        gt_source = normalize_whitespace(gt["source_text"])
        best_index: int | None = None
        best_extra = 10**9
        for index, requirement in enumerate(requirements):
            if index in used:
                continue
            if requirement.source.page_number != int(gt["page_number"]):
                continue
            ext_source = normalize_whitespace(requirement.source.source_text)
            if not ext_source:
                continue
            if gt_source in ext_source or ext_source in gt_source:
                extra_len = abs(len(ext_source) - len(gt_source))
                if extra_len < best_extra:
                    best_extra = extra_len
                    best_index = index
        if best_index is not None:
            used.add(best_index)
            matched_pairs.append((gt, requirements[best_index]))

    field_total = 0
    field_passed = 0
    field_breakdown = {"category": 0, "mandatory": 0, "page_number": 0, "source_text": 0}
    for gt, requirement in matched_pairs:
        field_total += 4
        if requirement.category.value == gt["category"]:
            field_passed += 1
            field_breakdown["category"] += 1
        if requirement.mandatory == bool(gt["mandatory"]):
            field_passed += 1
            field_breakdown["mandatory"] += 1
        if requirement.source.page_number == int(gt["page_number"]):
            field_passed += 1
            field_breakdown["page_number"] += 1
        gt_source = normalize_whitespace(gt["source_text"])
        ext_source = normalize_whitespace(requirement.source.source_text)
        if gt_source in ext_source or ext_source in gt_source:
            field_passed += 1
            field_breakdown["source_text"] += 1

    grounded = 0
    invalid = 0
    for requirement in requirements:
        try:
            verify_evidence_ref(requirement.source, [bundle.tender_parsed])
            grounded += 1
        except EvidenceValidationError:
            invalid += 1
    extras = [
        {
            "id": requirement.id,
            "name": requirement.name,
            "page_number": requirement.source.page_number,
            "source_text": requirement.source.source_text,
            "review_status": "pending_manual_review",
        }
        for index, requirement in enumerate(requirements)
        if index not in used
    ]
    gt_total = len(gt_requirements)
    return {
        "gt_total": gt_total,
        "gt_matched": len(matched_pairs),
        "recall": round(len(matched_pairs) / gt_total, 4) if gt_total else None,
        "field_checks_total": field_total,
        "field_checks_passed": field_passed,
        "field_accuracy": round(field_passed / field_total, 4) if field_total else None,
        "field_breakdown": field_breakdown,
        "extracted_count": len(requirements),
        "citation_grounded_count": grounded,
        "citation_invalid_count": invalid,
        "citation_grounding_rate": (
            round(grounded / len(requirements), 4) if requirements else None
        ),
        "extra_requirements_count": len(extras),
        "extra_requirements_note": (
            "Ground Truth 为 25 条抽样；额外提取项不直接计为 hallucination，列为待人工复核样本。"
        ),
        "extra_requirements": extras,
    }


def _case_matching_metrics(
    bundle: SeedBundle,
    cases: list[dict[str, Any]],
    matches_by_case: dict[str, Any],
) -> dict[str, Any]:
    correct = 0
    expected_counter: Counter[str] = Counter()
    actual_counter: Counter[str] = Counter()
    case_rows: list[dict[str, Any]] = []
    rule_checks = 0
    rule_consistent = 0
    no_evidence_conclusions = 0
    evidence_total = 0
    evidence_grounded = 0
    for case in cases:
        match = matches_by_case[case["case_id"]]
        expected = case["expected_status"]
        actual = match.status.value
        expected_counter[expected] += 1
        actual_counter[actual] += 1
        is_correct = expected == actual
        correct += int(is_correct)
        failed = [rule for rule in match.rule_results if rule.result.value == "fail"]
        if match.status.value not in {"missing", "pending_review"}:
            if not match.evidence:
                no_evidence_conclusions += 1
        if failed:
            rule_checks += 1
            consistent = (
                match.status.value != "matched"
                and match.requires_human_review
                and all(rule.result.value != "pass" for rule in failed)
            )
            if match.status.value == "expired":
                consistent = consistent and any(
                    rule.rule_type == "certificate_validity" for rule in failed
                )
            rule_consistent += int(consistent)
        else:
            rule_checks += 1
            consistent = match.status.value != "expired"
            if match.status.value == "matched":
                consistent = (
                    consistent
                    and all(rule.result.value == "pass" for rule in match.rule_results)
                    and not match.requires_human_review
                )
            rule_consistent += int(consistent)
        for ref in match.evidence:
            evidence_total += 1
            try:
                verify_evidence_ref(ref, bundle.material_parsed.values())
                evidence_grounded += 1
            except EvidenceValidationError:
                pass
        case_rows.append(
            {
                "case_id": case["case_id"],
                "requirement_id": case["requirement_id"],
                "title": case["title"],
                "expected_status": expected,
                "actual_status": actual,
                "correct": is_correct,
                "requires_human_review": match.requires_human_review,
                "provider": match.provider,
                "model": match.model,
                "reasoning": match.reasoning,
                "rule_results": [rule.model_dump(mode="json") for rule in match.rule_results],
                "evidence": [ref.model_dump(mode="json") for ref in match.evidence],
            }
        )
    total = len(cases)
    return {
        "case_total": total,
        "status_correct": correct,
        "status_accuracy": round(correct / total, 4) if total else None,
        "expected_status_counts": dict(expected_counter),
        "actual_status_counts": dict(actual_counter),
        "rule_consistency_rate": (round(rule_consistent / rule_checks, 4) if rule_checks else None),
        "no_evidence_conclusions": no_evidence_conclusions,
        "evidence_reference_count": evidence_total,
        "evidence_grounded_count": evidence_grounded,
        "cases": case_rows,
    }


def _provider_metrics(
    provider: OpenAICompatibleProvider, provider_runs: list[Any]
) -> dict[str, Any]:
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    total_latency = 0
    llm_calls = 0
    llm_runs = 0
    failed_runs = 0
    for run in provider_runs:
        if run.provider == "openai_compatible":
            llm_runs += 1
            llm_calls += run.call_count
            if run.latency_ms is not None:
                total_latency += run.latency_ms
            if not run.success:
                failed_runs += 1
            if run.token_usage is not None:
                prompt_tokens += run.token_usage.prompt_tokens
                completion_tokens += run.token_usage.completion_tokens
                total_tokens += run.token_usage.total_tokens
    return {
        "provider_stats": {
            "attempts": provider.stats.attempts,
            "transport_calls": provider.stats.transport_calls,
            "json_failures": provider.stats.json_failures,
            "schema_failures": provider.stats.schema_failures,
            "http_failures": provider.stats.http_failures,
            "transport_failures": provider.stats.transport_failures,
            "schema_pass_rate": provider.stats.schema_pass_rate,
        },
        "schema_pass_rate": provider.stats.schema_pass_rate,
        "llm_provider_runs": llm_runs,
        "llm_http_calls": llm_calls,
        "failed_provider_runs": failed_runs,
        "latency_ms_total": total_latency,
        "latency_ms_avg_per_run": round(total_latency / llm_runs, 2) if llm_runs else None,
        "token_usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
        },
        "cost_usd": "unknown",
        "cost_note": "未配置价格表；仅记录真实 token usage，不编造成本。",
    }


def _scoped_case_requirement(
    case: dict[str, Any], gt_by_id: dict[str, dict[str, Any]]
) -> Requirement:
    gt = gt_by_id[case["requirement_id"]]
    scope = case["target_scope"]
    return Requirement(
        id=f"eval_{case['case_id']}_{case['requirement_id']}",
        project_id="eval_proj_tender_001",
        category=RequirementCategory(gt["category"]),
        name=scope,
        description=scope,
        mandatory=bool(gt["mandatory"]),
        condition=None,
        source=EvidenceRef(
            document_id="tender_001",
            page_number=int(gt["page_number"]),
            block_ids=["evaluation_case_scope"],
            source_text=scope,
        ),
        extraction_warnings=["evaluation_case_scoped_requirement"],
    )


def run_one_profile(
    profile: dict[str, Any],
    *,
    base_settings: Settings,
    bundle: SeedBundle,
    output_root: Path,
    runs: int,
) -> dict[str, Any]:
    summary_runs: list[dict[str, Any]] = []
    model_slug = _slug(str(profile["model"]))
    model_dir = output_root / "real" / model_slug
    for run_index in range(1, runs + 1):
        run_dir = model_dir / f"run_{run_index:02d}"
        run_dir.mkdir(parents=True, exist_ok=True)
        settings = base_settings.model_copy(
            update={
                "llm_base_url": profile["base_url"],
                "llm_api_key": SecretStr(profile["api_key"]),
                "llm_model": profile["model"],
            }
        )
        provider = OpenAICompatibleProvider(settings)
        engine = AnalysisEngine(provider, document_policies=bundle.documents)
        request_all = AnalysisInput(
            project=bundle.project,
            tender=bundle.tender_parsed,
            enterprise_materials=list(bundle.material_parsed.values()),
            base_date=BASE_DATE,
        )
        run_error: str | None = None
        requirements: list[Requirement] = []
        requirement_runs: list[Any] = []
        requirement_diagnostics: Any = None
        material_extractions: dict[str, Any] = {}
        material_runs: list[Any] = []
        material_diagnostics: Any = None
        matches_by_case: dict[str, Any] = {}
        matching_runs: list[Any] = []
        matching_diagnostics: list[Any] = []
        try:
            requirements, requirement_runs, requirement_diagnostics = engine.extract_requirements(
                request_all
            )
            material_extractions, material_runs, material_diagnostics = engine.extract_materials(
                request_all
            )
            gt_by_id = {
                item["requirement_id"]: item for item in bundle.ground_truth["requirements"]
            }
            for case in bundle.matching_cases["cases"]:
                if case["material_ids"]:
                    scoped_ids = list(case["material_ids"])
                else:
                    scoped_ids = list(bundle.material_ids)
                scoped_materials = [bundle.material_parsed[item] for item in scoped_ids]
                scoped_facts = {
                    item: material_extractions[item]
                    for item in scoped_ids
                    if item in material_extractions
                }
                scoped_request = AnalysisInput(
                    project=bundle.project,
                    tender=bundle.tender_parsed,
                    enterprise_materials=scoped_materials,
                    base_date=BASE_DATE,
                )
                scoped_requirement = _scoped_case_requirement(case, gt_by_id)
                matches, runs_for_case, diag = engine.match_requirements(
                    scoped_request,
                    [scoped_requirement],
                    scoped_facts,
                )
                matches_by_case[case["case_id"]] = matches[0]
                matching_runs.extend(runs_for_case)
                matching_diagnostics.append(
                    {
                        "case_id": case["case_id"],
                        "citations_dropped": diag.match_citations_dropped,
                        "matching_call_failures": diag.matching_call_failures,
                    }
                )
        except (LLMProviderError, ExternalProcessingDenied, FileNotFoundError) as exc:
            run_error = f"{type(exc).__name__}: {getattr(exc, 'safe_message', str(exc))}"

        all_runs = [*requirement_runs, *material_runs, *matching_runs]
        if run_error is None:
            extraction_metrics = _requirement_extraction_metrics(bundle, requirements)
            matching_metrics = _case_matching_metrics(
                bundle, bundle.matching_cases["cases"], matches_by_case
            )
            provider_metrics = _provider_metrics(provider, all_runs)
            metrics: dict[str, Any] = {
                "run_index": run_index,
                "model_profile": public_profile(profile),
                "requirement_extraction": extraction_metrics,
                "matching": matching_metrics,
                **provider_metrics,
                "error": None,
            }
            (run_dir / "requirements.json").write_text(
                json.dumps(
                    [item.model_dump(mode="json") for item in requirements],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            (run_dir / "matches.json").write_text(
                json.dumps(
                    {
                        case_id: match.model_dump(mode="json")
                        for case_id, match in matches_by_case.items()
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            (run_dir / "provider_runs.json").write_text(
                json.dumps(
                    [run.model_dump(mode="json") for run in all_runs],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            (run_dir / "diagnostics.json").write_text(
                json.dumps(
                    {
                        "requirement": (
                            requirement_diagnostics.__dict__
                            if requirement_diagnostics is not None
                            else None
                        ),
                        "material": (
                            material_diagnostics.__dict__
                            if material_diagnostics is not None
                            else None
                        ),
                        "matching": matching_diagnostics,
                    },
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )
        else:
            metrics = {
                "run_index": run_index,
                "model_profile": public_profile(profile),
                "error": run_error,
                "provider_stats": {
                    "attempts": provider.stats.attempts,
                    "transport_calls": provider.stats.transport_calls,
                    "json_failures": provider.stats.json_failures,
                    "schema_failures": provider.stats.schema_failures,
                },
            }
        (run_dir / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        summary_runs.append(metrics)
    (model_dir / "summary.json").write_text(
        json.dumps(
            {"model": profile["model"], "runs": summary_runs},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"profile": public_profile(profile), "runs": summary_runs}


def _scalar_values(runs: list[dict[str, Any]], path: tuple[str, ...]) -> list[float]:
    values: list[float] = []
    for run in runs:
        current: Any = run
        for key in path:
            if not isinstance(current, dict) or key not in current:
                current = None
                break
            current = current[key]
        if isinstance(current, (int, float)) and not isinstance(current, bool):
            values.append(float(current))
    return values


def aggregate_runs(runs: list[dict[str, Any]]) -> dict[str, Any]:
    paths = [
        ("requirement_extraction", "recall"),
        ("requirement_extraction", "field_accuracy"),
        ("requirement_extraction", "citation_grounding_rate"),
        ("requirement_extraction", "extra_requirements_count"),
        ("matching", "status_accuracy"),
        ("matching", "rule_consistency_rate"),
        ("matching", "no_evidence_conclusions"),
        ("schema_pass_rate",),
        ("llm_http_calls",),
        ("latency_ms_total",),
        ("token_usage", "total_tokens"),
    ]
    aggregate: dict[str, Any] = {"run_count": len(runs), "metrics": {}}
    for path in paths:
        values = _scalar_values(runs, path)
        key = ".".join(path)
        if not values:
            aggregate["metrics"][key] = None
            continue
        aggregate["metrics"][key] = {
            "mean": round(statistics.fmean(values), 4),
            "min": round(min(values), 4),
            "max": round(max(values), 4),
            "stdev": round(statistics.pstdev(values), 4) if len(values) > 1 else 0.0,
            "values": values,
        }
    return aggregate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="offline readiness check")
    parser.add_argument("--run", action="store_true", help="run configured real models")
    parser.add_argument(
        "--allow-external",
        action="store_true",
        help="explicitly authorize external processing for seed eval documents",
    )
    parser.add_argument("--models-file", type=Path, default=None)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, default=EVAL_DIR / "outputs")
    parser.add_argument("--write-check", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be >= 1")
    if not args.check and not args.run:
        args.check = True

    profiles = load_profiles(args.models_file)
    public_profiles = [public_profile(item) for item in profiles]
    if args.check:
        report = check_readiness(public_profiles)
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        print(payload)
        if args.write_check is not None:
            args.write_check.parent.mkdir(parents=True, exist_ok=True)
            args.write_check.write_text(payload + "\n", encoding="utf-8")
        if not args.run:
            return 0

    if not args.allow_external:
        print(
            json.dumps(
                {
                    "error": "external_processing_not_allowed",
                    "message": "真实评测外发需显式传入 --allow-external；未发起任何网络调用。",
                    "network_calls_made": 0,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    available = [item for item in profiles if item["available"]]
    if not available:
        print(
            json.dumps(
                {
                    "error": "no_real_model_configured",
                    "message": (
                        "未配置任何可用真实模型；请设置 LLM_BASE_URL/LLM_API_KEY/LLM_MODEL "
                        "或通过 --models-file 指定候选模型的 env 变量名。未发起任何网络调用，"
                        "不得用 Mock 结果替代真实模型评测。"
                    ),
                    "profiles": public_profiles,
                    "network_calls_made": 0,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2

    bundle = load_seed_bundle(allow_external=True)
    base_settings = Settings()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for profile in profiles:
        if not profile["available"]:
            results.append(
                {
                    "profile": public_profile(profile),
                    "skipped": True,
                    "reason": f"missing env: {', '.join(profile['missing_env'])}",
                    "runs": [],
                }
            )
            continue
        result = run_one_profile(
            profile,
            base_settings=base_settings,
            bundle=bundle,
            output_root=args.output_dir,
            runs=args.runs,
        )
        result["aggregate"] = aggregate_runs(result["runs"])
        results.append(result)
    summary_path = args.output_dir / "summary.json"
    summary_payload = {"base_date": BASE_DATE.isoformat(), "models": results}
    summary_path.write_text(
        json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary_payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
