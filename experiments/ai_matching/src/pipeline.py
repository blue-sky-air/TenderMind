"""End-to-end mini pipeline: fixture -> requirements -> matches -> risks.

Usage (from experiments/ai_matching):
    python3 -m src.pipeline
    python3 -m src.pipeline --provider mock --evaluate
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .match import (
    build_material_index,
    enforce_evidence_grounding,
    match_requirements,
)
from .providers import ProviderError, build_provider
from .schemas import (
    MatchBundle,
    MatchResult,
    MatchStatus,
    RequirementBundle,
    RuleVerdict,
)
from .extract import build_requirements

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURES = BASE_DIR / "fixtures"
DEFAULT_OUTPUTS = BASE_DIR / "outputs"

RISK_SEVERITY = {
    "expired": "high",
    "mismatch": "high",
    "partially_matched": "medium",
    "pending_review": "medium",
    "missing": "info",
}


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def run_pipeline(
    fixtures_dir: Path,
    out_dir: Path,
    provider_name: str | None = None,
    base_date: str | None = None,
) -> dict[str, Any]:
    tender = read_json(fixtures_dir / "parsed_tender.json")
    materials = read_json(fixtures_dir / "company_materials.json")
    golden_path = fixtures_dir / "golden_cases.json"
    if base_date is None and golden_path.exists():
        base_date = read_json(golden_path).get("base_date", "2026-12-20")
    if base_date is None:
        base_date = "2026-12-20"

    try:
        provider = build_provider(provider_name)
    except ProviderError as exc:
        write_json(
            out_dir / "extraction_errors.json",
            {"provider_requested": provider_name, "error": str(exc)},
        )
        raise

    try:
        extraction = provider.extract_requirements(tender)
    except ProviderError as exc:
        write_json(
            out_dir / "extraction_errors.json",
            {
                "provider": provider.name,
                "provider_detail": getattr(provider, "detail", None),
                "error": str(exc),
            },
        )
        raise

    requirements = build_requirements(tender, extraction.outputs)
    requirement_bundle = RequirementBundle(
        document_id=tender["document_id"],
        provider=extraction.provider,
        provider_detail=extraction.provider_detail,
        prompt_version=extraction.prompt_version,
        requirements=requirements,
    )

    raw_matches = match_requirements(
        requirements=requirements,
        company_materials=materials,
        base_date=base_date,
        provider=extraction.provider,
        provider_detail=extraction.provider_detail,
    )
    material_index = build_material_index(materials)
    grounded_matches = [
        MatchResult.model_validate(
            enforce_evidence_grounding(match, material_index).model_dump(mode="json")
        )
        for match in raw_matches
    ]
    match_bundle = MatchBundle(
        document_id=tender["document_id"],
        provider=extraction.provider,
        provider_detail=extraction.provider_detail,
        base_date=base_date,
        matches=grounded_matches,
    )

    rule_results = [
        rule.model_dump(mode="json") for match in grounded_matches for rule in match.rule_results
    ]
    risk_items = [
        {
            "requirement_id": match.requirement_id,
            "status": match.status.value,
            "severity": RISK_SEVERITY[match.status.value],
            "requires_human_review": match.requires_human_review,
            "summary": match.reasoning,
            "evidence_refs": [
                {
                    "document_id": ref.document_id,
                    "page_number": ref.page_number,
                }
                for ref in match.evidence
            ],
        }
        for match in grounded_matches
        if match.status is not MatchStatus.matched
    ]
    risks_payload = {
        "provider": "deterministic_rule",
        "base_date": base_date,
        "rule_engine_note": "日期、企业名称、金额阈值均由确定性规则计算，不依赖 LLM。",
        "rule_results": rule_results,
        "failed_rule_count": sum(
            1 for item in rule_results if item["result"] == RuleVerdict.fail.value
        ),
        "risk_items": risk_items,
    }

    run_metadata = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_date": base_date,
        "provider": extraction.provider,
        "provider_detail": extraction.provider_detail,
        "prompt_version": extraction.prompt_version,
        "meta": extraction.meta,
        "data_note": "全部输入为合成 fixture；Mock 结果不代表真实模型实测。",
    }

    write_json(out_dir / "requirements.json", requirement_bundle.model_dump(mode="json"))
    write_json(out_dir / "matches.json", match_bundle.model_dump(mode="json"))
    write_json(out_dir / "risks.json", risks_payload)
    write_json(out_dir / "run_metadata.json", run_metadata)

    return {
        "requirements": requirement_bundle.model_dump(mode="json"),
        "matches": match_bundle.model_dump(mode="json"),
        "risks": risks_payload,
        "run_metadata": run_metadata,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="EXP-04 requirement extraction and evidence matching")
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--provider", default=None, help="mock (default) or openai_compatible")
    parser.add_argument("--base-date", default=None, help="fixed rule comparison base date YYYY-MM-DD")
    parser.add_argument("--evaluate", action="store_true", help="run golden-set evaluation after generation")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    provider_hint = args.provider or "mock"
    if args.out_dir is not None:
        out_dir = args.out_dir
    elif provider_hint.strip().lower() in ("mock", "offline"):
        out_dir = DEFAULT_OUTPUTS
    else:
        # Keep real-model outputs separate from mock outputs.
        out_dir = DEFAULT_OUTPUTS / "real"
    try:
        result = run_pipeline(
            fixtures_dir=args.fixtures_dir,
            out_dir=out_dir,
            provider_name=args.provider,
            base_date=args.base_date,
        )
    except ProviderError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    meta = result["run_metadata"]
    print(
        f"provider={meta['provider']} detail={meta['provider_detail']} "
        f"requirements={len(result['requirements']['requirements'])} "
        f"matches={len(result['matches']['matches'])} "
        f"risks={len(result['risks']['risk_items'])} "
        f"out_dir={out_dir}"
    )
    if args.evaluate:
        from .evaluate import evaluate_run

        evaluation = evaluate_run(fixtures_dir=args.fixtures_dir, outputs_dir=out_dir)
        write_json(out_dir / "evaluation.json", evaluation)
        metrics = evaluation["metrics"]
        print(
            "evaluation: "
            f"extraction_fields={metrics['extraction']['fields_correct']}/{metrics['extraction']['fields_total']} "
            f"status={metrics['matching']['status_correct']}/{metrics['matching']['total']} "
            f"citation={metrics['citation']['golden_evidence_matched']}/{metrics['citation']['golden_evidence_total']} "
            f"rules={metrics['rules']['correct']}/{metrics['rules']['total']} "
            f"no_evidence_conclusions={metrics['matching']['no_evidence_conclusions']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
