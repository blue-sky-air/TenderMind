"""Golden-set evaluator for the EXP-04 mini experiment.

Metrics describe this synthetic 17-requirement fixture only and must not be
extrapolated to real tender documents or product accuracy.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .match import build_material_index

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURES = BASE_DIR / "fixtures"
DEFAULT_OUTPUTS = BASE_DIR / "outputs"


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def evaluate_run(fixtures_dir: Path, outputs_dir: Path) -> dict[str, Any]:
    tender = read_json(fixtures_dir / "parsed_tender.json")
    materials = read_json(fixtures_dir / "company_materials.json")
    golden = read_json(fixtures_dir / "golden_cases.json")
    requirements_bundle = read_json(outputs_dir / "requirements.json")
    matches_bundle = read_json(outputs_dir / "matches.json")

    golden_cases: list[dict[str, Any]] = golden["cases"]
    golden_by_id = {case["requirement_id"]: case for case in golden_cases}
    actual_requirements = requirements_bundle["requirements"]
    actual_by_id = {req["requirement_id"]: req for req in actual_requirements}
    actual_matches = {match["requirement_id"]: match for match in matches_bundle["matches"]}

    tender_pages = {int(page["page_number"]): page["text"] for page in tender["pages"]}
    material_index = build_material_index(materials)

    # --- Requirement extraction checks -------------------------------------
    extraction_issues: list[dict[str, Any]] = []
    fields_checked = 0
    fields_correct = 0
    for case in golden_cases:
        req_id = case["requirement_id"]
        actual = actual_by_id.get(req_id)
        if actual is None:
            extraction_issues.append(
                {"requirement_id": req_id, "issue": "missing_requirement"}
            )
            fields_checked += 4
            continue
        for field in ("category", "mandatory", "page_number", "source_text"):
            fields_checked += 1
            if actual.get(field) != case[field]:
                extraction_issues.append(
                    {
                        "requirement_id": req_id,
                        "field": field,
                        "expected": case[field],
                        "actual": actual.get(field),
                    }
                )
            else:
                fields_correct += 1
        page_text = tender_pages.get(actual.get("page_number"))
        if page_text is None or actual.get("source_text") not in page_text:
            extraction_issues.append(
                {"requirement_id": req_id, "issue": "source_text_not_grounded_in_tender_page"}
            )
    extra_requirements = sorted(set(actual_by_id) - set(golden_by_id))
    for req_id in extra_requirements:
        extraction_issues.append({"requirement_id": req_id, "issue": "unexpected_extra_requirement"})

    # --- Citation checks ----------------------------------------------------
    golden_evidence_total = 0
    golden_evidence_matched = 0
    citation_details: list[dict[str, Any]] = []
    for case in golden_cases:
        req_id = case["requirement_id"]
        actual_match = actual_matches.get(req_id, {})
        actual_evidence = actual_match.get("evidence", [])
        for expected in case["expected_evidence"]:
            golden_evidence_total += 1
            matched = any(
                ev.get("document_id") == expected["document_id"]
                and ev.get("page_number") == expected["page_number"]
                and expected["expected_contains"] in ev.get("source_text", "")
                for ev in actual_evidence
            )
            if matched:
                golden_evidence_matched += 1
            citation_details.append(
                {
                    "requirement_id": req_id,
                    "expected": expected,
                    "matched": matched,
                    "actual_evidence": [
                        {
                            "document_id": ev.get("document_id"),
                            "page_number": ev.get("page_number"),
                        }
                        for ev in actual_evidence
                    ],
                }
            )

    actual_evidence_refs = 0
    grounded_evidence_refs = 0
    invalid_evidence_refs: list[dict[str, Any]] = []
    no_evidence_details: list[dict[str, Any]] = []
    for req_id, match in actual_matches.items():
        evidence = match.get("evidence", [])
        for ev in evidence:
            actual_evidence_refs += 1
            page_text = material_index.get(
                (ev.get("document_id"), ev.get("page_number"))
            )
            if page_text is not None and ev.get("source_text", "") in page_text and ev.get("source_text"):
                grounded_evidence_refs += 1
            else:
                invalid_evidence_refs.append({"requirement_id": req_id, **ev})
        status = match.get("status")
        if status not in ("missing", "pending_review"):
            valid = any(
                material_index.get((ev.get("document_id"), ev.get("page_number")), "").find(
                    ev.get("source_text", "")
                )
                >= 0
                and bool(ev.get("source_text"))
                for ev in evidence
            )
            if not valid:
                no_evidence_details.append({"requirement_id": req_id, "status": status})

    # --- Matching status checks --------------------------------------------
    status_correct = 0
    failure_cases: list[dict[str, Any]] = []
    review_correct = 0
    for case in golden_cases:
        req_id = case["requirement_id"]
        actual = actual_matches.get(req_id)
        if actual is None:
            failure_cases.append({"requirement_id": req_id, "issue": "missing_match"})
            continue
        if actual.get("status") == case["expected_status"]:
            status_correct += 1
        else:
            failure_cases.append(
                {
                    "requirement_id": req_id,
                    "source_text": case["source_text"],
                    "expected_status": case["expected_status"],
                    "actual_status": actual.get("status"),
                    "actual_reasoning": actual.get("reasoning"),
                    "actual_evidence": [
                        {
                            "document_id": ev.get("document_id"),
                            "page_number": ev.get("page_number"),
                        }
                        for ev in actual.get("evidence", [])
                    ],
                }
            )
        if actual.get("requires_human_review") == case["expected_requires_human_review"]:
            review_correct += 1

    # --- Rule checks --------------------------------------------------------
    expected_rules: dict[tuple[str, str], str] = {}
    for case in golden_cases:
        for rule in case["expected_rules"]:
            expected_rules[(case["requirement_id"], rule["rule_type"])] = rule["result"]
    actual_rules: dict[tuple[str, str], dict[str, Any]] = {}
    for req_id, match in actual_matches.items():
        for rule in match.get("rule_results", []):
            actual_rules[(req_id, rule["rule_type"])] = rule

    rule_correct = 0
    rule_total = len(expected_rules)
    rule_mismatches: list[dict[str, Any]] = []
    for key, expected_result in expected_rules.items():
        actual_rule = actual_rules.get(key)
        if actual_rule is None:
            rule_mismatches.append(
                {
                    "requirement_id": key[0],
                    "rule_type": key[1],
                    "expected": expected_result,
                    "actual": None,
                }
            )
            continue
        if actual_rule.get("result") == expected_result:
            rule_correct += 1
        else:
            rule_mismatches.append(
                {
                    "requirement_id": key[0],
                    "rule_type": key[1],
                    "expected": expected_result,
                    "actual": actual_rule.get("result"),
                    "reason": actual_rule.get("reason"),
                }
            )
    unexpected_rules = [
        {
            "requirement_id": key[0],
            "rule_type": key[1],
            "actual": value.get("result"),
            "reason": value.get("reason"),
        }
        for key, value in actual_rules.items()
        if key not in expected_rules
    ]

    return {
        "golden_version": golden.get("golden_version"),
        "provider_info": {
            "provider": requirements_bundle.get("provider"),
            "provider_detail": requirements_bundle.get("provider_detail"),
            "prompt_version": requirements_bundle.get("prompt_version"),
            "data_authenticity": "合成 fixture；Mock Provider，未调用真实模型",
        },
        "scope_note": "本评测只描述该合成小样本（17 条要求），不外推为产品准确率；Mock 结果不是真实模型实测。",
        "metrics": {
            "extraction": {
                "extracted_count": len(actual_requirements),
                "expected_count": golden["expected_requirement_count"],
                "fields_correct": fields_correct,
                "fields_total": fields_checked,
                "issues": extraction_issues,
            },
            "citation": {
                "golden_evidence_matched": golden_evidence_matched,
                "golden_evidence_total": golden_evidence_total,
                "actual_evidence_refs": actual_evidence_refs,
                "grounded_evidence_refs": grounded_evidence_refs,
                "invalid_evidence_refs": invalid_evidence_refs,
                "details": citation_details,
            },
            "matching": {
                "status_correct": status_correct,
                "total": len(golden_cases),
                "review_flag_correct": review_correct,
                "no_evidence_conclusions": len(no_evidence_details),
                "no_evidence_details": no_evidence_details,
            },
            "rules": {
                "correct": rule_correct,
                "total": rule_total,
                "mismatches": rule_mismatches,
                "unexpected_rules": unexpected_rules,
            },
        },
        "failure_cases": failure_cases,
        "extraction_issues": extraction_issues,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate EXP-04 outputs against golden set")
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--outputs-dir", type=Path, default=DEFAULT_OUTPUTS)
    args = parser.parse_args(argv)
    evaluation = evaluate_run(args.fixtures_dir, args.outputs_dir)
    write_json(args.outputs_dir / "evaluation.json", evaluation)
    metrics = evaluation["metrics"]
    print(
        f"extracted={metrics['extraction']['extracted_count']} "
        f"extraction_fields={metrics['extraction']['fields_correct']}/{metrics['extraction']['fields_total']} "
        f"status={metrics['matching']['status_correct']}/{metrics['matching']['total']} "
        f"citation={metrics['citation']['golden_evidence_matched']}/{metrics['citation']['golden_evidence_total']} "
        f"rules={metrics['rules']['correct']}/{metrics['rules']['total']} "
        f"no_evidence_conclusions={metrics['matching']['no_evidence_conclusions']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
