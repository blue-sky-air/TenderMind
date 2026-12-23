#!/usr/bin/env python3
"""Compute inter-annotator agreement from two blind worksheets (CSV).

Usage:
    python evaluation/retrieval/tools/compute_agreement.py \
      --annotator-a worksheet_A.csv \
      --annotator-b worksheet_B.csv \
      --output agreement.json

Agreement units:
- Relevance grade: max grade per (query_id, document_id) cell; weighted Cohen's
  kappa with linear distance weights over common judged cells.
- Key evidence existence: per query, whether any grade 2/3 evidence exists;
  raw agreement over queries judged by both annotators.
- Positive locator: page_number set equality and block_id overlap among cells
  both annotators marked grade >= 2.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import write_json

THRESHOLDS = {
    "key_evidence_existence_agreement": 0.90,
    "weighted_cohen_kappa": 0.70,
    "positive_locator_agreement": 0.95,
}


def _parse_grade(raw: str | None) -> int | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        grade = int(text)
    except ValueError as exc:
        raise ValueError(f"invalid relevance_grade {raw!r}") from exc
    if grade not in {0, 1, 2, 3}:
        raise ValueError(f"relevance_grade out of range: {grade}")
    return grade


def _split_multi(raw: str | None) -> set[str]:
    if not raw:
        return set()
    value = raw.strip()
    if not value:
        return set()
    separator = ";" if ";" in value else ","
    return {part.strip() for part in value.split(separator) if part.strip()}


def read_worksheet(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path}: empty CSV or missing header")
        required = {"query_id", "document_id", "relevance_grade"}
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        cells: dict[tuple[str, str], dict[str, Any]] = {}
        for line_number, row in enumerate(reader, start=2):
            query_id = (row.get("query_id") or "").strip()
            document_id = (row.get("document_id") or "").strip()
            if not query_id or not document_id:
                continue
            try:
                grade = _parse_grade(row.get("relevance_grade"))
            except ValueError as exc:
                raise ValueError(f"{path}:{line_number}: {exc}") from exc
            if grade is None:
                continue
            key = (query_id, document_id)
            cell = cells.setdefault(key, {"grades": [], "pages": set(), "blocks": set()})
            cell["grades"].append(grade)
            if grade >= 2:
                page_text = (row.get("page_number") or "").strip()
                if page_text:
                    for part in page_text.replace(",", ";").split(";"):
                        if part.strip().isdigit():
                            cell["pages"].add(int(part.strip()))
                cell["blocks"] |= _split_multi(row.get("block_ids"))
    return {
        key: {
            "grade": max(cell["grades"]),
            "pages": cell["pages"],
            "blocks": cell["blocks"],
        }
        for key, cell in cells.items()
    }


def weighted_cohen_kappa(pairs: list[tuple[int, int]]) -> tuple[float | None, float | None]:
    if not pairs:
        return None, None
    n = len(pairs)
    observed = [[0] * 4 for _ in range(4)]
    for left, right in pairs:
        observed[left][right] += 1
    row_totals = [sum(observed[i]) for i in range(4)]
    col_totals = [sum(observed[i][j] for i in range(4)) for j in range(4)]
    disagreement = 0.0
    expected_disagreement = 0.0
    exact = 0
    for i in range(4):
        for j in range(4):
            distance = abs(i - j) / 3.0
            p_obs = observed[i][j] / n
            p_exp = (row_totals[i] / n) * (col_totals[j] / n)
            disagreement += distance * p_obs
            expected_disagreement += distance * p_exp
            if i == j:
                exact += observed[i][j]
    raw_agreement = exact / n
    if expected_disagreement == 0:
        return raw_agreement, None
    kappa = 1.0 - (disagreement / expected_disagreement)
    return round(raw_agreement, 6), round(kappa, 6)


def compute_agreement(
    cells_a: dict[tuple[str, str], dict[str, Any]],
    cells_b: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    all_keys = sorted(set(cells_a) | set(cells_b))
    common = sorted(set(cells_a) & set(cells_b))
    pairs = [(cells_a[key]["grade"], cells_b[key]["grade"]) for key in common]
    raw_agreement, kappa = weighted_cohen_kappa(pairs)

    def _queries(cells: dict[tuple[str, str], dict[str, Any]]) -> set[str]:
        return {key[0] for key in cells}

    def _query_positive(cells: dict[tuple[str, str], dict[str, Any]], query_id: str) -> bool:
        return any(
            cell["grade"] >= 2
            for (qid, _doc), cell in cells.items()
            if qid == query_id
        )

    queries_a = _queries(cells_a)
    queries_b = _queries(cells_b)
    common_queries = sorted(queries_a & queries_b)
    existence_disagreements = []
    existence_matches = 0
    for query_id in common_queries:
        positive_a = _query_positive(cells_a, query_id)
        positive_b = _query_positive(cells_b, query_id)
        if positive_a == positive_b:
            existence_matches += 1
        else:
            existence_disagreements.append(
                {
                    "query_id": query_id,
                    "annotator_a_has_grade_2_or_3": positive_a,
                    "annotator_b_has_grade_2_or_3": positive_b,
                }
            )
    existence_agreement = (
        round(existence_matches / len(common_queries), 6) if common_queries else None
    )

    common_positive = [
        key
        for key in common
        if cells_a[key]["grade"] >= 2 and cells_b[key]["grade"] >= 2
    ]
    page_exact = 0
    block_overlap = 0
    for key in common_positive:
        if cells_a[key]["pages"] == cells_b[key]["pages"] and cells_a[key]["pages"]:
            page_exact += 1
        if cells_a[key]["blocks"] & cells_b[key]["blocks"]:
            block_overlap += 1
    positive_count = len(common_positive)
    locator_page_agreement = round(page_exact / positive_count, 6) if positive_count else None
    locator_block_overlap = round(block_overlap / positive_count, 6) if positive_count else None
    locator_agreement = (
        round(
            sum(
                1
                for key in common_positive
                if cells_a[key]["pages"] == cells_b[key]["pages"]
                and cells_a[key]["pages"]
                and cells_a[key]["blocks"] & cells_b[key]["blocks"]
            )
            / positive_count,
            6,
        )
        if positive_count
        else None
    )

    grade_disagreements = []
    for key in common:
        grade_a = cells_a[key]["grade"]
        grade_b = cells_b[key]["grade"]
        if grade_a != grade_b:
            grade_disagreements.append(
                {
                    "query_id": key[0],
                    "document_id": key[1],
                    "annotator_a_grade": grade_a,
                    "annotator_b_grade": grade_b,
                }
            )

    summary = {
        "cells_total_union": len(all_keys),
        "cells_common_judged": len(common),
        "annotator_a_judged_coverage": (
            round(len(cells_a) / len(all_keys), 6) if all_keys else None
        ),
        "annotator_b_judged_coverage": (
            round(len(cells_b) / len(all_keys), 6) if all_keys else None
        ),
        "grade_raw_agreement": raw_agreement,
        "weighted_cohen_kappa": kappa,
        "queries_common_judged": len(common_queries),
        "key_evidence_existence_agreement": existence_agreement,
        "existence_disagreement_count": len(existence_disagreements),
        "common_positive_cells": positive_count,
        "positive_page_set_agreement": locator_page_agreement,
        "positive_block_overlap": locator_block_overlap,
        "positive_locator_agreement": locator_agreement,
    }
    passed = {
        "key_evidence_existence_agreement": (
            existence_agreement is not None
            and existence_agreement >= THRESHOLDS["key_evidence_existence_agreement"]
        ),
        "weighted_cohen_kappa": (
            kappa is not None and kappa >= THRESHOLDS["weighted_cohen_kappa"]
        ),
        "positive_locator_agreement": (
            locator_agreement is not None
            and locator_agreement >= THRESHOLDS["positive_locator_agreement"]
        ),
    }
    return {
        "summary": summary,
        "thresholds": THRESHOLDS,
        "passed": passed,
        "existence_disagreements": existence_disagreements,
        "grade_disagreements": grade_disagreements,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotator-a", type=Path, required=True)
    parser.add_argument("--annotator-b", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        cells_a = read_worksheet(args.annotator_a)
        cells_b = read_worksheet(args.annotator_b)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    report = compute_agreement(cells_a, cells_b)
    if args.output:
        write_json(args.output, report)
    summary = report["summary"]
    print(
        "existence_agreement={existence} kappa={kappa} locator_agreement={locator}".format(
            existence=summary["key_evidence_existence_agreement"],
            kappa=summary["weighted_cohen_kappa"],
            locator=summary["positive_locator_agreement"],
        )
    )
    print("thresholds_passed=" + str(report["passed"]))
    if args.output:
        print(f"report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
