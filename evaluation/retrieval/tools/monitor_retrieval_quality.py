#!/usr/bin/env python3
"""Offline, read-only P2 retrieval quality statistics and Markdown reporter.

Implements the metric definitions, denominator rules, label-state handling,
small-sample suppression and project-count gates from
``docs/retrieval/QUALITY_MONITORING.md`` (design) and
``docs/retrieval/QUALITY_MONITORING.md`` (implementation notes).

Usage (from repository root):
    /path/to/tendermind/python \
      evaluation/retrieval/tools/monitor_retrieval_quality.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
      --trace evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl \
      --report evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a.json \
      --window-id pilot_v0_scheme_a_all

The tool only reads local JSON/JSONL files and cached parsed blocks. It never
calls a remote provider, never opens a database, never changes retrieval
configuration/ranking and never writes query text or source quotes into its
JSON/Markdown output.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATASETS_DIR,
    REPO_ROOT,
    DatasetError,
    default_blocks_dir,
    load_json,
    load_jsonl,
    sha256_file,
    utc_now,
    write_json,
)
from evaluate_retriever_helpers import percentile
from retrieval_metrics import (
    aggregate_query_metrics,
    bootstrap_project_ci,
    build_evidence_groups,
    candidate_hits_span,
    citation_grounding_rate,
    evaluate_query,
    group_hit_rank,
)

REPORTS_DIR = Path(__file__).resolve().parents[1] / "reports"
REPORTER_VERSION = "1.0.0"

# Configurable policy defaults. They are written into every report so no
# threshold is hidden inside calculation code.
DEFAULT_MIN_REVIEWED_DENOMINATOR = 30
DEFAULT_MIN_PROJECTS_FOR_PROJECT_RATIOS = 3
DEFAULT_MIN_REVIEWED_QUERIES_PER_PROJECT = 30
DEFAULT_LABEL_COVERAGE_THRESHOLD = 0.6
DEFAULT_BOOTSTRAP_SAMPLES = 1000
DEFAULT_SEED = 42

KNOWN_LABEL_SOURCES = ("human_adjudicated", "synthetic_generator")
KNOWN_JUDGMENT_STATUSES = ("adjudicated", "draft", "uncertain")
KNOWN_POOL_STATUSES = (
    "has_positive_evidence",
    "no_relevant_evidence_in_pool",
    "pending_review",
)
FORMAL_CONFIRMED_STATUSES = (
    "confirmed_positive_evidence",
    "confirmed_no_evidence",
)

CONFIG_FIELDS = (
    "retriever_name",
    "config_version",
    "retrieval_config_hash",
    "retrieval_policy_hash",
    "implementation_sha256",
    "top_k",
    "min_score",
    "facts_summary",
)

FILTER_DIAGNOSTIC_KEYS = (
    "total_blocks",
    "excluded_project",
    "excluded_material_type",
    "excluded_strong_term_document",
    "eligible_blocks",
    "excluded_below_min_score",
    "excluded_no_matched_terms",
    "excluded_strong_term_block",
    "truncated_by_top_k",
    "returned",
    "strong_term_fallback_candidates",
    "material_type_fallback_candidates",
    "structured_boosted_candidates",
    "diversity_suppressed",
    "diversity_backfilled",
    "context_expanded_candidates",
    "deduplicated_candidates",
)

UNSUPPORTED_METRICS = (
    {
        "metric_id": "CIT-2",
        "label": "模型引用回查失败（proposed/rejected/reason codes）",
        "status": "unsupported_missing_fields",
        "reason": (
            "离线 trace 只有占位字段 evidence_group_id/filter_trace，不含结构化引用拒绝事件"
            "（proposed/accepted/rejected/duplicate_ignored 与原因码），也没有 MatchRow 引用；"
            "不能从 reasoning 中文文本解析出正式口径。"
        ),
    },
    {
        "metric_id": "ISO-1-accepted-citations",
        "label": "已接受引用中的跨项目数",
        "status": "unsupported_missing_fields",
        "reason": "离线 trace 不包含 MatchRow.evidence 或模型引用记录；只支持候选级跨项目检查。",
    },
    {
        "metric_id": "REVIEW-STATE",
        "label": "学生初筛/业务复核状态流转与归因",
        "status": "unsupported_missing_fields",
        "reason": (
            "本版本只读取数据集 queries/judgments 中的 adjudicated/draft/uncertain 与 pool_status，"
            "不接受复核记录 JSONL；student_triaged、pending_business_review 等状态与业务归因码不可统计。"
        ),
    },
    {
        "metric_id": "PARSE-QUALITY-SLICE",
        "label": "按解析质量类别切片",
        "status": "unsupported_not_implemented",
        "reason": (
            "解析块缓存只用于候选定位回查 CIT-1；未按 ParsedDocument warning 派生解析质量类别切片。"
        ),
    },
    {
        "metric_id": "WIDE-TOP-K-REPLAY",
        "label": "top_k=50 离线宽候选重建与近阈值比较",
        "status": "unsupported_out_of_scope",
        "reason": "本工具只读现有 trace，不重跑检索、不改变 top_k 或任何排序/过滤配置。",
    },
)


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_number(value: Any) -> float | int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def _round(value: float | None, digits: int = 6) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _median(values: list[float | int]) -> float | None:
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return _round(ordered[middle], 6)
    return _round((ordered[middle - 1] + ordered[middle]) / 2, 6)


def _relative_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _input_file_record(role: str, path: Path) -> dict[str, Any]:
    exists = path.is_file()
    return {
        "role": role,
        "path": _relative_path(path),
        "exists": exists,
        "size_bytes": path.stat().st_size if exists else None,
        "sha256": sha256_file(path) if exists else None,
    }


def _format_label_sources(label_sources: Any) -> str:
    if isinstance(label_sources, str):
        return label_sources
    values = sorted(str(value) for value in (label_sources or []) if str(value))
    return ", ".join(values) if values else "none"


def _collect_label_sources(rows: list[dict[str, Any]]) -> set[str]:
    sources: set[str] = set()
    for row in rows:
        for source in row.get("label_sources", []):
            if source:
                sources.add(str(source))
    return sources


def _k_values(top_k: int) -> list[int]:
    """Keep the same K grid as evaluate_retriever._k_values."""

    candidates = sorted({1, 3, 5, 6, 10, top_k})
    return [value for value in candidates if 1 <= value <= top_k]


def _candidate_rank_field(candidate: dict[str, Any], index: int) -> int:
    rank = candidate.get("rank")
    if isinstance(rank, int) and not isinstance(rank, bool) and rank >= 1:
        return rank
    return index


def _sanitize_candidate(candidate: dict[str, Any], index: int) -> dict[str, Any]:
    """Only keep internal locators, scores and diagnostic fields (no text)."""

    matched_terms = candidate.get("matched_terms")
    channel_hits = candidate.get("channel_hits")
    score_components = candidate.get("score_components")
    return {
        "rank": _candidate_rank_field(candidate, index),
        "document_id": candidate.get("document_id"),
        "page_number": candidate.get("page_number"),
        "block_ids": list(candidate.get("block_ids", []))
        if isinstance(candidate.get("block_ids"), list)
        else None,
        "anchor_block_id": candidate.get("anchor_block_id"),
        "material_type": candidate.get("material_type"),
        "score": _safe_number(candidate.get("score")),
        "score_components": (
            {
                str(key): _safe_number(value)
                for key, value in score_components.items()
                if _safe_number(value) is not None
            }
            if isinstance(score_components, dict)
            else None
        ),
        "channel_hits": list(channel_hits)
        if isinstance(channel_hits, list)
        else None,
        "context_expanded": candidate.get("context_expanded")
        if "context_expanded" in candidate
        else None,
        "matched_terms_count": len(matched_terms)
        if isinstance(matched_terms, list)
        else (None if matched_terms is None else 0),
    }


def _diagnostics_summary(diag: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for key in FILTER_DIAGNOSTIC_KEYS:
        if key in diag and _safe_number(diag.get(key)) is not None or key in ("returned", "truncated_by_top_k", "eligible_blocks"):
            summary[key] = diag.get(key)
    if "query_token_count" in diag:
        summary["query_token_count"] = diag.get("query_token_count")
    if isinstance(diag.get("strong_terms"), list):
        summary["strong_terms_count"] = len(diag["strong_terms"])
    elif "strong_terms" in diag:
        summary["strong_terms_count"] = None
    if "top_k" in diag:
        summary["top_k"] = diag.get("top_k")
    if "min_score" in diag:
        summary["min_score"] = diag.get("min_score")
    return summary


# ---------------------------------------------------------------------------
# Input loading
# ---------------------------------------------------------------------------


def load_dataset(dataset_dir: Path) -> dict[str, Any]:
    manifest_path = dataset_dir / "manifest.json"
    queries_path = dataset_dir / "queries.jsonl"
    documents_path = dataset_dir / "documents.jsonl"
    judgments_path = dataset_dir / "judgments.jsonl"
    for path in (manifest_path, queries_path, documents_path, judgments_path):
        if not path.is_file():
            raise DatasetError(f"missing dataset file: {path}")
    manifest = load_json(manifest_path)
    queries = load_jsonl(queries_path)
    documents = load_jsonl(documents_path)
    judgments = load_jsonl(judgments_path)
    if not isinstance(manifest, dict):
        raise DatasetError("manifest.json must be a JSON object")
    query_ids: set[str] = set()
    for index, query in enumerate(queries, start=1):
        qid = query.get("query_id")
        if not _is_nonempty_str(qid):
            raise DatasetError(f"queries.jsonl row {index}: missing query_id")
        if qid in query_ids:
            raise DatasetError(f"queries.jsonl: duplicate query_id {qid}")
        query_ids.add(qid)
    document_ids: set[str] = set()
    for index, document in enumerate(documents, start=1):
        did = document.get("document_id")
        if not _is_nonempty_str(did):
            raise DatasetError(f"documents.jsonl row {index}: missing document_id")
        if did in document_ids:
            raise DatasetError(f"documents.jsonl: duplicate document_id {did}")
        document_ids.add(did)
    return {
        "manifest": manifest,
        "queries": queries,
        "documents": documents,
        "judgments": judgments,
        "query_by_id": {row["query_id"]: row for row in queries},
        "document_by_id": {row["document_id"]: row for row in documents},
        "document_projects": {
            row["document_id"]: row.get("project_id") for row in documents
        },
        "project_material_pools": _project_material_pools(documents),
        "files": [
            _input_file_record("manifest", manifest_path),
            _input_file_record("queries", queries_path),
            _input_file_record("documents", documents_path),
            _input_file_record("judgments", judgments_path),
        ],
    }


def _project_material_pools(documents: list[dict[str, Any]]) -> dict[str, set[str]]:
    pools: dict[str, set[str]] = defaultdict(set)
    for document in documents:
        if document.get("document_role") != "enterprise_material":
            continue
        project_id = document.get("project_id")
        document_id = document.get("document_id")
        if _is_nonempty_str(project_id) and _is_nonempty_str(document_id):
            pools[str(project_id)].add(str(document_id))
    return dict(pools)


def load_trace_rows(path: Path, *, variant_name: str | None = None) -> list[dict[str, Any]]:
    if not path.is_file():
        raise DatasetError(f"trace file not found: {path}")
    rows = load_jsonl(path)
    if variant_name is not None:
        rows = [row for row in rows if row.get("variant_name") == variant_name]
        if not rows:
            raise DatasetError(
                f"trace has no rows with variant_name={variant_name!r}: {path}"
            )
    seen: set[str] = set()
    duplicates: set[str] = set()
    for index, row in enumerate(rows, start=1):
        qid = row.get("query_id")
        if not _is_nonempty_str(qid):
            raise DatasetError(f"{path}: trace row {index} missing query_id")
        if qid in seen:
            duplicates.add(qid)
        seen.add(qid)
    if duplicates:
        hint = ""
        if any("variant_name" in row for row in rows):
            hint = "（trace 似乎包含多个 variant；请用 --variant-name 选择单一配置组）"
        raise DatasetError(
            f"{path}: duplicate trace query_id rows: {sorted(duplicates)}{hint}"
        )
    return rows


def extract_report_config(report: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(report, dict):
        return {}
    config = report.get("retrieval_config")
    if not isinstance(config, dict):
        config = {}
    top_k = report.get("top_k")
    if top_k is None:
        top_k = config.get("top_k")
    return {
        "retriever_name": report.get("retriever_name") or config.get("retriever_name"),
        "config_version": config.get("config_version"),
        "retrieval_config_hash": report.get("retrieval_config_hash")
        or config.get("config_hash"),
        "retrieval_policy_hash": config.get("retrieval_policy_hash"),
        "implementation_sha256": config.get("implementation_sha256"),
        "top_k": top_k,
        "min_score": config.get("min_score"),
        "facts_summary": config.get("facts_summary"),
        "algorithm": config.get("algorithm"),
        "dataset_id": report.get("dataset_id"),
    }


def extract_trace_config(row: dict[str, Any]) -> dict[str, Any]:
    """Extract both hash identities without conflating their names.

    ``retrieval_config_hash`` is the combined baseline_adapter config hash from
    the trace top level. ``retrieval_policy_hash`` comes from
    ``diagnostics.config_hash`` (the policy-only RetrievalConfig hash).
    """

    diag = row.get("diagnostics")
    if not isinstance(diag, dict):
        diag = {}
    if "retrieval_policy_hash" in row:
        policy_hash = row.get("retrieval_policy_hash")
    else:
        policy_hash = diag.get("config_hash")
    facts_summary = row.get("facts_summary")
    if facts_summary is None:
        facts_summary = diag.get("facts_summary")
    implementation_sha256 = row.get("implementation_sha256")
    if implementation_sha256 is None:
        implementation_sha256 = diag.get("implementation_sha256")
    return {
        "retriever_name": row.get("retriever_name"),
        "config_version": diag.get("config_version"),
        "retrieval_config_hash": row.get("retrieval_config_hash"),
        "retrieval_policy_hash": policy_hash,
        "implementation_sha256": implementation_sha256,
        "top_k": diag.get("top_k"),
        "min_score": diag.get("min_score"),
        "facts_summary": facts_summary,
    }


def _config_key_from_values(values: dict[str, Any]) -> str:
    return json.dumps(values, ensure_ascii=False, sort_keys=True)


def group_trace_rows(
    trace_rows: list[dict[str, Any]],
    *,
    report_config: dict[str, Any] | None,
    cli_top_k: int | None,
) -> list[dict[str, Any]]:
    grouped: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for row in trace_rows:
        raw_config = extract_trace_config(row)
        key = _config_key_from_values(
            {field: raw_config.get(field) for field in CONFIG_FIELDS}
        )
        if key not in grouped:
            grouped[key] = {"raw_config": raw_config, "rows": []}
        grouped[key]["rows"].append(row)

    groups: list[dict[str, Any]] = []
    for key, entry in grouped.items():
        raw_config = entry["raw_config"]
        rows = entry["rows"]
        field_sources: dict[str, str] = {}
        resolved: dict[str, Any] = {}
        missing_fields: list[str] = []
        trace_hash = raw_config.get("retrieval_config_hash")
        report_hash = (report_config or {}).get("retrieval_config_hash")
        report_matches = (
            bool(trace_hash and report_hash and trace_hash == report_hash)
            if report_config
            else None
        )
        for field in CONFIG_FIELDS:
            trace_value = raw_config.get(field)
            if trace_value not in (None, ""):
                resolved[field] = trace_value
                field_sources[field] = "trace"
                continue
            report_value = (report_config or {}).get(field)
            if report_matches and report_value not in (None, ""):
                resolved[field] = report_value
                field_sources[field] = "report_config"
                continue
            resolved[field] = None
            field_sources[field] = "missing"
            missing_fields.append(field)
        if resolved.get("top_k") is None:
            if cli_top_k is not None:
                resolved["top_k"] = cli_top_k
                field_sources["top_k"] = "cli_argument"
                if "top_k" in missing_fields:
                    missing_fields.remove("top_k")
            else:
                raise DatasetError(
                    "top_k is missing from trace diagnostics/report config for "
                    f"config group key={key}; pass --top-k explicitly or supply matching --report"
                )
        if not isinstance(resolved["top_k"], int) or resolved["top_k"] < 1:
            raise DatasetError(
                f"invalid top_k={resolved['top_k']!r} for trace config group key={key}"
            )
        config = {
            "retriever_name": resolved.get("retriever_name"),
            "config_version": resolved.get("config_version"),
            "retrieval_config_hash": resolved.get("retrieval_config_hash"),
            "retrieval_policy_hash": resolved.get("retrieval_policy_hash"),
            "implementation_sha256": resolved.get("implementation_sha256"),
            "top_k": resolved.get("top_k"),
            "min_score": resolved.get("min_score"),
            "facts_summary": resolved.get("facts_summary"),
            "field_sources": field_sources,
            "missing_fields": sorted(set(missing_fields)),
            "report_config_matches_trace": report_matches,
        }
        groups.append(
            {
                "config": config,
                "config_key": key,
                "rows": rows,
                "matching_report_config": (report_config or {})
                if report_matches
                else None,
            }
        )
    return groups


def load_parsed_locator_index(blocks_dir: Path) -> dict[str, Any]:
    """Read cached ParsedDocument JSON files without parsing PDFs."""

    index: dict[str, dict[str, Any]] = {}
    objects: dict[str, Any] = {}
    loaded_files: list[str] = []
    errors: list[dict[str, Any]] = []
    if not blocks_dir.is_dir():
        return {
            "blocks_dir": _relative_path(blocks_dir),
            "exists": False,
            "documents_loaded": [],
            "load_errors": [],
            "pagination_index": index,
            "parsed_objects": objects,
            "loaded_files": loaded_files,
        }
    for path in sorted(blocks_dir.glob("*.json")):
        if path.name.startswith("_"):
            continue
        try:
            payload = load_json(path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"file": path.name, "error": str(exc)})
            continue
        if not isinstance(payload, dict):
            errors.append({"file": path.name, "error": "not a JSON object"})
            continue
        document_id = payload.get("document_id") or path.stem
        pages = payload.get("pages")
        if not isinstance(pages, list):
            errors.append({"file": path.name, "error": "missing pages list"})
            continue
        page_map: dict[int, set[str]] = {}
        page_namespaces = []
        for page in pages:
            if not isinstance(page, dict):
                continue
            page_number = page.get("page_number")
            blocks = page.get("blocks")
            if not isinstance(page_number, int) or isinstance(page_number, bool):
                continue
            block_ids = {
                block.get("block_id")
                for block in (blocks or [])
                if isinstance(block, dict) and _is_nonempty_str(block.get("block_id"))
            }
            page_map[page_number] = block_ids
            page_namespaces.append(
                SimpleNamespace(
                    page_number=page_number,
                    blocks=[
                        SimpleNamespace(block_id=block_id)
                        for block_id in sorted(block_ids)
                    ],
                )
            )
        index[str(document_id)] = {"pages": page_map}
        objects[str(document_id)] = SimpleNamespace(pages=page_namespaces)
        loaded_files.append(path.name)
    return {
        "blocks_dir": _relative_path(blocks_dir),
        "exists": True,
        "documents_loaded": sorted(index),
        "load_errors": errors,
        "pagination_index": index,
        "parsed_objects": objects,
        "loaded_files": loaded_files,
    }


# ---------------------------------------------------------------------------
# Label classification
# ---------------------------------------------------------------------------


def _judgment_issue(row: dict[str, Any]) -> str | None:
    required = (
        "query_id",
        "evidence_group_id",
        "document_id",
        "relevance_grade",
        "judgment_status",
        "label_source",
    )
    missing = []
    for field in required:
        value = row.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
    if missing:
        return "missing_fields:" + ",".join(sorted(missing))
    status = row.get("judgment_status")
    if status != "adjudicated":
        if status in KNOWN_JUDGMENT_STATUSES:
            return f"judgment_status:{status}"
        return "unknown_judgment_status"
    grade = row.get("relevance_grade")
    if (
        not isinstance(grade, int)
        or isinstance(grade, bool)
        or grade < 0
        or grade > 3
    ):
        return "invalid_relevance_grade"
    source = row.get("label_source")
    if source not in KNOWN_LABEL_SOURCES:
        return "unknown_label_source"
    if grade >= 2:
        spans = row.get("spans")
        if not isinstance(spans, list) or not spans:
            return "positive_without_spans"
        for span in spans:
            if not isinstance(span, dict):
                return "invalid_span_fields"
            page_number = span.get("page_number")
            block_ids = span.get("block_ids")
            if not isinstance(page_number, int) or isinstance(page_number, bool):
                return "invalid_span_fields"
            if (
                not isinstance(block_ids, list)
                or not block_ids
                or not all(_is_nonempty_str(item) for item in block_ids)
            ):
                return "invalid_span_fields"
            if not isinstance(span.get("quote"), str) or not span.get("quote"):
                return "invalid_span_fields"
            if not isinstance(span.get("span_type"), str) or not span.get(
                "span_type"
            ):
                return "invalid_span_fields"
    return None


def _no_evidence_metadata_issues(
    query: dict[str, Any], project_material_pools: dict[str, set[str]]
) -> list[str]:
    issues: list[str] = []
    project_id = query.get("project_id")
    if not _is_nonempty_str(project_id):
        issues.append("project_id_missing")
    pool = (
        project_material_pools.get(str(project_id))
        if _is_nonempty_str(project_id)
        else None
    )
    declared = query.get("pool_document_ids")
    if not isinstance(declared, list) or not declared:
        issues.append("pool_document_ids_missing")
    elif pool is not None and set(str(item) for item in declared) != pool or pool is None and _is_nonempty_str(project_id):
        issues.append("pool_document_ids_not_project_material_pool")
    if not _is_nonempty_str(query.get("pool_frozen_at")):
        issues.append("pool_frozen_at_missing")
    if not _is_nonempty_str(query.get("adjudicator_id")):
        issues.append("adjudicator_id_missing")
    return issues


def _pool_label_source(query: dict[str, Any], manifest: dict[str, Any]) -> str:
    identities = []
    for key in ("adjudicator_id", "reviewer_id"):
        value = query.get(key)
        if _is_nonempty_str(value):
            identities.append(value)
    annotators = query.get("annotator_ids")
    if isinstance(annotators, list):
        identities.extend(
            item for item in annotators if _is_nonempty_str(item)
        )
    if "synthetic_generator" in identities:
        return "synthetic_generator"
    if identities:
        return "human_adjudicated_pool"
    provenance = manifest.get("label_provenance")
    return str(provenance) if _is_nonempty_str(provenance) else "unspecified"


def analyze_labels(
    *,
    queries: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    judgments: list[dict[str, Any]],
    trace_query_ids: set[str],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    project_material_pools = _project_material_pools(documents)
    query_ids = {query["query_id"] for query in queries}

    judgment_status_counts: Counter[str] = Counter()
    judgment_label_source_counts: Counter[str] = Counter()
    unknown_judgment_statuses: set[str] = set()
    unknown_label_sources: set[str] = set()
    missing_judgment_fields: Counter[str] = Counter()
    excluded_judgment_reasons: Counter[str] = Counter()
    unknown_pool_statuses: set[str] = set()
    query_missing_fields: Counter[str] = Counter()

    rows_by_group: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    raw_rows_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    invalid_reasons_by_query: dict[str, Counter[str]] = defaultdict(Counter)
    invalid_count_by_query: Counter[str] = Counter()
    orphan_judgments = 0

    for row in judgments:
        query_id = row.get("query_id")
        status = row.get("judgment_status")
        source = row.get("label_source")
        judgment_status_counts[
            str(status) if status not in (None, "") else "<missing>"
        ] += 1
        judgment_label_source_counts[
            str(source) if source not in (None, "") else "<missing>"
        ] += 1
        if status not in KNOWN_JUDGMENT_STATUSES and status not in (None, ""):
            unknown_judgment_statuses.add(str(status))
        if source not in KNOWN_LABEL_SOURCES and source not in (None, ""):
            unknown_label_sources.add(str(source))
        issue = _judgment_issue(row)
        if issue is not None and issue.startswith("missing_fields:"):
            for field in issue.split(":", 1)[1].split(","):
                missing_judgment_fields[field] += 1
        if not _is_nonempty_str(query_id) or str(query_id) not in query_ids:
            orphan_judgments += 1
            excluded_judgment_reasons["query_id_missing_or_not_in_dataset"] += 1
            continue
        raw_rows_by_query[str(query_id)].append(row)
        if issue is not None:
            excluded_judgment_reasons[issue] += 1
            invalid_reasons_by_query[str(query_id)][issue] += 1
            invalid_count_by_query[str(query_id)] += 1
            group_id = row.get("evidence_group_id")
            if _is_nonempty_str(group_id):
                rows_by_group[(str(query_id), str(group_id))].append(
                    {"row": row, "issue": issue}
                )
            continue
        group_id = row.get("evidence_group_id")
        rows_by_group[(str(query_id), str(group_id))].append(
            {"row": row, "issue": None}
        )

    valid_rows: list[dict[str, Any]] = []
    for (query_id, group_id), items in rows_by_group.items():
        if any(item["issue"] is not None for item in items):
            for item in items:
                if item["issue"] is None:
                    excluded_judgment_reasons["group_contains_invalid_item"] += 1
                    invalid_reasons_by_query[query_id][
                        "group_contains_invalid_item"
                    ] += 1
                    invalid_count_by_query[query_id] += 1
            continue
        valid_rows.extend(item["row"] for item in items)

    qualified_rows_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in valid_rows:
        qid = str(row["query_id"])
        if qid in query_ids:
            qualified_rows_by_query[qid].append(row)

    groups_by_query = {
        qid: build_evidence_groups(rows).get(qid, [])
        for qid, rows in qualified_rows_by_query.items()
    }

    per_query: dict[str, dict[str, Any]] = {}
    query_status_counts: Counter[str] = Counter()
    query_status_ids: dict[str, list[str]] = defaultdict(list)
    raw_pool_status_counts: Counter[str] = Counter()

    for query in queries:
        qid = query["query_id"]
        for field in ("project_id", "category", "mandatory", "expected_material_types", "pool_status"):
            value = query.get(field)
            if value is None or (isinstance(value, str) and not value.strip()):
                query_missing_fields[field] += 1
        raw_pool = query.get("pool_status")
        raw_pool_status_counts[
            str(raw_pool) if raw_pool not in (None, "") else "<missing>"
        ] += 1
        if raw_pool not in KNOWN_POOL_STATUSES and raw_pool not in (None, ""):
            unknown_pool_statuses.add(str(raw_pool))

        raw_rows = raw_rows_by_query.get(qid, [])
        raw_statuses = {
            row.get("judgment_status")
            for row in raw_rows
            if row.get("judgment_status") is not None
        }
        groups = groups_by_query.get(qid, [])
        positive_groups = [group for group in groups if group["grade"] >= 2]
        detail: dict[str, Any] = {}
        label_sources: list[str] = []

        category = query.get("category")
        if category == "submission":
            status = "excluded_submission"
        elif qid not in trace_query_ids:
            status = "missing_trace"
        elif raw_pool == "no_relevant_evidence_in_pool":
            if positive_groups:
                status = "label_conflict"
                detail["reason"] = "no_evidence_pool_status_but_qualified_positive_group"
            else:
                issues = _no_evidence_metadata_issues(query, project_material_pools)
                if issues:
                    status = "no_evidence_incomplete_metadata"
                    detail["issues"] = issues
                else:
                    status = "confirmed_no_evidence"
                    label_sources = [_pool_label_source(query, manifest)]
        elif positive_groups:
            status = "confirmed_positive_evidence"
            for group in positive_groups:
                for item in group["items"]:
                    source = item.get("label_source")
                    if source and source not in label_sources:
                        label_sources.append(str(source))
        elif "uncertain" in raw_statuses:
            status = "labels_uncertain"
        elif "draft" in raw_statuses:
            status = "draft_labels_pending_review"
        elif invalid_count_by_query.get(qid, 0) > 0:
            status = "incomplete_or_invalid_labels"
            detail["reasons"] = sorted(invalid_reasons_by_query.get(qid, {}).keys())
        elif raw_pool == "has_positive_evidence":
            status = "positive_claimed_no_qualified_group"
        elif raw_pool == "pending_review":
            status = "pending_review"
        elif raw_pool in (None, ""):
            status = "unreviewed_missing_pool_status"
        elif raw_pool not in KNOWN_POOL_STATUSES:
            status = "unknown_pool_status"
            detail["pool_status"] = raw_pool
        else:
            status = "unreviewed_other"

        query_status_counts[status] += 1
        query_status_ids[status].append(qid)
        per_query[qid] = {
            "status": status,
            "detail": detail,
            "label_sources": sorted(set(label_sources)),
            "groups": groups,
            "positive_groups": positive_groups,
            "decisive_groups": [
                group for group in positive_groups if group["grade"] == 3
            ],
            "joint_groups": [
                group for group in positive_groups if group.get("joint_support")
            ],
            "raw_pool_status": raw_pool,
            "raw_judgment_statuses": sorted(
                str(item) for item in raw_statuses if item is not None
            ),
        }

    label_source_summary: dict[str, int] = dict(
        judgment_label_source_counts
    )
    pool_label_sources: Counter[str] = Counter()
    for info in per_query.values():
        if info["status"] == "confirmed_no_evidence":
            for source in info["label_sources"]:
                pool_label_sources[source] += 1
    label_source_values = sorted(
        {
            source
            for source in judgment_label_source_counts
            if source not in ("<missing>", "unknown")
        }
        | {
            source
            for info in per_query.values()
            for source in info["label_sources"]
        }
    )

    return {
        "per_query": per_query,
        "query_status_counts": dict(sorted(query_status_counts.items())),
        "query_status_ids": {
            key: sorted(value) for key, value in sorted(query_status_ids.items())
        },
        "raw_pool_status_counts": dict(sorted(raw_pool_status_counts.items())),
        "unknown_pool_status_values": sorted(unknown_pool_statuses),
        "judgment_status_counts": dict(sorted(judgment_status_counts.items())),
        "judgment_label_source_counts": dict(
            sorted(judgment_label_source_counts.items())
        ),
        "unknown_judgment_status_values": sorted(unknown_judgment_statuses),
        "unknown_label_source_values": sorted(unknown_label_sources),
        "missing_fields": {
            "queries": dict(sorted(query_missing_fields.items())),
            "judgments": dict(sorted(missing_judgment_fields.items())),
        },
        "excluded_judgment_reasons": dict(
            sorted(excluded_judgment_reasons.items())
        ),
        "orphan_judgments": orphan_judgments,
        "qualified_judgments": len(valid_rows),
        "qualified_rows_by_query": dict(qualified_rows_by_query),
        "groups_by_query": groups_by_query,
        "label_source_values": label_source_values,
        "label_source_summary": label_source_summary,
        "pool_query_label_source_counts": dict(sorted(pool_label_sources.items())),
    }


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------


def make_context(
    *,
    config: dict[str, Any],
    dataset_meta: dict[str, Any],
    window_meta: dict[str, Any],
    label_sources: Any,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if isinstance(label_sources, str):
        label_source_text = label_sources
        label_source_list = [label_sources]
    else:
        values = sorted(str(item) for item in (label_sources or []) if str(item))
        label_source_list = values
        label_source_text = ", ".join(values) if values else "none"
    context = {
        "dataset_id": dataset_meta.get("dataset_id"),
        "dataset_version": dataset_meta.get("dataset_version"),
        "window_id": window_meta.get("window_id"),
        "retrieval_config_hash": config.get("retrieval_config_hash"),
        "retrieval_policy_hash": config.get("retrieval_policy_hash"),
        "top_k": config.get("top_k"),
        "min_score": config.get("min_score"),
        "label_source": label_source_text,
        "label_sources": label_source_list,
    }
    if extra:
        context.update(extra)
    return context


def make_coverage(
    numerator: int,
    denominator: int,
    *,
    note: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    value = _round(numerator / denominator) if denominator > 0 else None
    result: dict[str, Any] = {
        "numerator": numerator,
        "denominator": denominator,
        "value": value,
        "status": "descriptive_coverage" if denominator > 0 else "not_applicable",
        "definition": "复核/解析/字段覆盖描述，不作为质量比例结论",
    }
    if note:
        result["note"] = note
    if context is not None:
        result["context"] = context
    return result


def make_stat(
    *,
    metric_id: str,
    label: str,
    numerator: int,
    denominator: int,
    statistic_type: str,
    denominator_definition: str,
    context: dict[str, Any],
    policy: dict[str, Any],
    force_suppress_reason: str | None = None,
    coverage: dict[str, Any] | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    min_denominator = policy["min_reviewed_denominator"]
    data_source = policy.get("data_source")
    result: dict[str, Any] = {
        "metric_id": metric_id,
        "label": label,
        "statistic_type": statistic_type,
        "numerator": numerator,
        "denominator": denominator,
        "denominator_definition": denominator_definition,
        "value": None,
        "ratio": None,
        "status": "not_applicable",
        "suppression_reason": None,
        "conclusion": "",
        "display": "N/A",
        "context": context,
        "policy_threshold": min_denominator,
        "notes": list(notes or []),
    }
    if denominator is None or denominator <= 0:
        result["status"] = "not_applicable"
        result["suppression_reason"] = "zero_denominator"
        result["conclusion"] = "空分母 N/A，不作比例/均值结论，不写成 0% 或 100%。"
        result["display"] = f"N/A ({numerator}/{denominator if denominator is not None else 0})"
    elif force_suppress_reason:
        result["status"] = "suppressed"
        result["suppression_reason"] = force_suppress_reason
        result["conclusion"] = "按分片/项目门槛仅报计数与案例，不作比例结论。"
        result["display"] = f"仅计数 {numerator}/{denominator}"
    elif denominator < min_denominator:
        result["status"] = "insufficient_sample"
        result["suppression_reason"] = f"denominator_below_{min_denominator}"
        metric_word = "比例" if statistic_type == "proportion" else "均值"
        result["conclusion"] = (
            f"样本不足（分母 {denominator}<{min_denominator}），仅报计数/排名桶/案例，"
            f"不作{metric_word}或显著性结论。"
        )
        result["display"] = f"仅计数 {numerator}/{denominator}"
    else:
        value = _round(numerator / denominator)
        result["value"] = value
        if statistic_type == "proportion":
            result["ratio"] = value
            percent = f"{value * 100:.2f}%"
            result["display"] = f"{numerator}/{denominator} = {value} ({percent})"
            result["conclusion"] = (
                "观察比例，仅描述本样本，不自动声称统计显著或可泛化。"
            )
        else:
            result["display"] = f"{numerator}/{denominator} = mean {value}"
            result["conclusion"] = "描述性均值，不作统计推断。"
        result["status"] = "observed"
        if data_source == "pilot":
            result["conclusion"] = (
                "pilot/合成数据仅用于脚本回归与字段演练，本数值不是线上发生率或真实质量结论；"
                + result["conclusion"]
            )
    if coverage is not None:
        if isinstance(coverage, dict) and "context" not in coverage:
            coverage = {**coverage, "context": context}
        result["coverage"] = coverage
    return result


def _metric_ratio_display(metric: dict[str, Any]) -> str:
    if metric["status"] == "observed":
        return f"{metric['numerator']}/{metric['denominator']} = {metric['value']}"
    if metric["status"] == "not_applicable":
        return "N/A（空分母）"
    return f"仅计数 {metric['numerator']}/{metric['denominator']}"


# ---------------------------------------------------------------------------
# Row preparation
# ---------------------------------------------------------------------------


def prepare_rows(
    *,
    rows: list[dict[str, Any]],
    query_by_id: dict[str, dict[str, Any]],
    documents: list[dict[str, Any]],
    label_analysis: dict[str, Any],
    parsed_index_data: dict[str, Any],
    config: dict[str, Any],
    top_k: int,
    k_values: list[int],
) -> dict[str, Any]:
    parsed_objects = parsed_index_data["parsed_objects"]
    documents_by_id = {row["document_id"]: row for row in documents}
    prepared: list[dict[str, Any]] = []
    orphan_trace_rows: list[str] = []
    trace_field_missing: Counter[str] = Counter()
    candidate_field_issues: Counter[str] = Counter()
    diagnostics_returned_mismatches: list[str] = []
    seen_query_ids: set[str] = set()

    for row in rows:
        qid = row.get("query_id")
        if qid not in query_by_id:
            orphan_trace_rows.append(str(qid))
            continue
        seen_query_ids.add(qid)
        raw_query = query_by_id[qid]
        query = dict(raw_query)
        query["query_id"] = qid
        query["project_id"] = raw_query.get("project_id")
        candidates_raw = row.get("ranked_candidates")
        candidates_available = isinstance(candidates_raw, list)
        candidates = candidates_raw if candidates_available else []
        if not candidates_available:
            candidate_field_issues["ranked_candidates_missing_or_invalid"] += 1
        diag_raw = row.get("diagnostics")
        if not isinstance(diag_raw, dict):
            trace_field_missing["diagnostics"] += 1
            diag = {}
        else:
            diag = diag_raw
        for field in ("retrieval_config_hash", "retriever_name", "latency_ms"):
            if field not in row or row.get(field) is None:
                trace_field_missing[field] += 1
        for field in ("config_hash", "config_version", "top_k", "min_score"):
            if field not in diag or diag.get(field) is None:
                trace_field_missing[f"diagnostics.{field}"] += 1
        if candidates_available and "returned" in diag:
            diag_returned = _safe_number(diag.get("returned"))
            if diag_returned is not None and int(diag_returned) != len(candidates):
                diagnostics_returned_mismatches.append(qid)
        label_info = label_analysis["per_query"].get(
            qid,
            {
                "status": "missing_label_info",
                "detail": {},
                "label_sources": [],
                "groups": [],
                "positive_groups": [],
                "decisive_groups": [],
                "joint_groups": [],
            },
        )
        status = label_info["status"]
        qualified_rows = (
            label_analysis["qualified_rows_by_query"].get(qid, [])
            if status in FORMAL_CONFIRMED_STATUSES
            else []
        )
        if candidates_available:
            try:
                eval_metrics = evaluate_query(
                    query,
                    candidates,
                    qualified_rows,
                    k_values=k_values,
                )
            except (KeyError, TypeError, ValueError, AttributeError):
                eval_metrics = evaluate_query(query, [], [], k_values=k_values)
                candidate_field_issues["evaluate_query_failed"] += 1
        else:
            eval_metrics = evaluate_query(query, [], qualified_rows, k_values=k_values)

        candidate_locator_issues: Counter[str] = Counter()
        for candidate in candidates:
            if not isinstance(candidate, dict):
                candidate_field_issues["candidate_not_object"] += 1
                continue
            if not _is_nonempty_str(candidate.get("document_id")):
                candidate_field_issues["candidate.document_id_missing"] += 1
                candidate_locator_issues["document_id"] += 1
            if not isinstance(candidate.get("page_number"), int) or isinstance(
                candidate.get("page_number"), bool
            ):
                candidate_field_issues["candidate.page_number_missing"] += 1
                candidate_locator_issues["page_number"] += 1
            block_ids = candidate.get("block_ids")
            if (
                not isinstance(block_ids, list)
                or not block_ids
                or not all(_is_nonempty_str(item) for item in block_ids)
            ):
                candidate_field_issues["candidate.block_ids_missing"] += 1
                candidate_locator_issues["block_ids"] += 1

        citation_macro_value = None
        if candidates_available and candidates:
            try:
                rate, _grounded, _returned = citation_grounding_rate(
                    candidates, parsed_objects
                )
                citation_macro_value = rate
            except (KeyError, TypeError, AttributeError):
                citation_macro_value = None

        positive_groups = label_info.get("positive_groups", [])
        decisive_groups = label_info.get("decisive_groups", [])
        joint_groups = label_info.get("joint_groups", [])
        if status not in FORMAL_CONFIRMED_STATUSES:
            positive_groups = []
            decisive_groups = []
            joint_groups = []
        prepared.append(
            {
                "query_id": qid,
                "query": query,
                "project_id": raw_query.get("project_id"),
                "category": raw_query.get("category"),
                "mandatory": bool(raw_query.get("mandatory")),
                "expected_material_types": list(
                    raw_query.get("expected_material_types")
                    if isinstance(raw_query.get("expected_material_types"), list)
                    else []
                ),
                "query_status": status,
                "label_detail": label_info.get("detail", {}),
                "label_sources": list(label_info.get("label_sources", [])),
                "raw_pool_status": raw_query.get("pool_status"),
                "trace_row": row,
                "diagnostics": diag,
                "candidates": candidates if candidates_available else None,
                "candidates_available": candidates_available,
                "returned_count": len(candidates) if candidates_available else None,
                "positive_groups": positive_groups,
                "decisive_groups": decisive_groups,
                "joint_groups": joint_groups,
                "eval_metrics": eval_metrics,
                "candidate_locator_issues": dict(candidate_locator_issues),
                "citation_macro_rate": citation_macro_value,
            }
        )

    return {
        "rows": prepared,
        "orphan_trace_rows": sorted(set(orphan_trace_rows)),
        "trace_field_missing": dict(sorted(trace_field_missing.items())),
        "candidate_field_issues": dict(sorted(candidate_field_issues.items())),
        "diagnostics_returned_mismatch_query_ids": sorted(
            set(diagnostics_returned_mismatches)
        ),
        "document_count": len(documents_by_id),
    }


# ---------------------------------------------------------------------------
# Core metric computation
# ---------------------------------------------------------------------------


def _rank_bucket(rank: int | None, k: int) -> str:
    if rank is None or rank > k:
        return ">k_or_missed"
    if rank == 1:
        return "1"
    if rank <= 3:
        return "2-3"
    return f"4-{k}"


def _empty_buckets(keys: list[str]) -> dict[str, dict[str, Any]]:
    return {key: {"count": 0, "query_ids": []} for key in keys}


def _bucket_add(buckets: dict[str, dict[str, Any]], key: str, query_id: str) -> None:
    buckets[key]["count"] += 1
    buckets[key]["query_ids"].append(query_id)


def _bucket_key_for_count(value: int) -> str:
    if value <= 0:
        return "0"
    if value == 1:
        return "1"
    if value <= 5:
        return "2-5"
    return ">=6"


def compute_core(
    *,
    rows: list[dict[str, Any]],
    config: dict[str, Any],
    dataset_meta: dict[str, Any],
    window_meta: dict[str, Any],
    policy: dict[str, Any],
    parsed_index_data: dict[str, Any],
    top_k: int,
    k_values: list[int],
    context_extra: dict[str, Any] | None = None,
    force_proportion_suppression_reason: str | None = None,
    include_cases: bool = True,
) -> dict[str, Any]:
    ctx_factory: Callable[..., dict[str, Any]] = lambda label_sources, **kwargs: make_context(
        config=config,
        dataset_meta=dataset_meta,
        window_meta=window_meta,
        label_sources=label_sources,
        extra={**(context_extra or {}), **kwargs},
    )

    all_non_submission = [
        row for row in rows if row.get("category") != "submission"
    ]
    candidate_rows = [
        row for row in all_non_submission if row.get("candidates_available")
    ]
    candidate_missing_rows = [
        row for row in all_non_submission if not row.get("candidates_available")
    ]
    excluded_submission_rows = [
        row for row in rows if row.get("category") == "submission"
    ]

    query_status_counts = Counter(
        row.get("query_status") for row in all_non_submission
    )
    query_status_ids: dict[str, list[str]] = defaultdict(list)
    for row in all_non_submission:
        query_status_ids[str(row.get("query_status"))].append(row["query_id"])

    # ---- NE-1 / NE-2 -----------------------------------------------------
    noev_rows = [
        row
        for row in candidate_rows
        if row["query_status"] == "confirmed_no_evidence"
    ]
    noev_label_sources = _collect_label_sources(noev_rows)
    noev_ctx = ctx_factory(noev_label_sources)
    ne_den = len(noev_rows)
    returned_noev = [row for row in noev_rows if row["returned_count"] > 0]
    zero_noev = [row for row in noev_rows if row["returned_count"] == 0]
    ne1_metric = make_stat(
        metric_id="NE-1",
        label="无证据候选返回比例（query 级）",
        numerator=len(returned_noev),
        denominator=ne_den,
        statistic_type="proportion",
        denominator_definition="已确认无证据检索请求 Q_noev（已排除 submission/未复核/缺 trace/冲突标签）",
        context=noev_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    ne1_metric.update(
        {
            "returned_query_count": len(returned_noev),
            "zero_candidate_query_count": len(zero_noev),
            "returned_query_ids": sorted(row["query_id"] for row in returned_noev),
            "zero_candidate_query_ids": sorted(row["query_id"] for row in zero_noev),
            "a_class_no_evidence_returned": len(returned_noev),
            "b_class_no_evidence_zero_candidates": len(zero_noev),
        }
    )

    ne2_buckets = _empty_buckets(["0", "1", "2-5", ">=6"])
    for row in noev_rows:
        bucket = _bucket_key_for_count(row["returned_count"])
        _bucket_add(ne2_buckets, bucket, row["query_id"])
    sum_noev_candidates = sum(row["returned_count"] for row in noev_rows)
    average_metric = make_stat(
        metric_id="NE-2-average",
        label="无证据 query 平均候选数",
        numerator=sum_noev_candidates,
        denominator=ne_den,
        statistic_type="mean",
        denominator_definition="已确认无证据检索请求 Q_noev",
        context=noev_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    judged_candidate_count = 0
    judged_false_count = 0
    noev_candidate_total = 0
    for row in noev_rows:
        no_ev = row["eval_metrics"].get("no_evidence")
        if not isinstance(no_ev, dict):
            continue
        judged_candidate_count += _safe_int(no_ev.get("judged_candidate_count"))
        judged_false_count += _safe_int(no_ev.get("judged_false_count"))
        noev_candidate_total += _safe_int(no_ev.get("candidate_count"))
    unrelated_rate = make_stat(
        metric_id="NE-2-unrelated-rate",
        label="无证据 query 无关候选率（候选级）",
        numerator=judged_false_count,
        denominator=judged_candidate_count,
        statistic_type="proportion",
        denominator_definition="无证据 query 中已裁决的候选数 judged_candidates（非 Q_noev，非所有候选）",
        context=noev_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    judged_coverage = make_coverage(
        judged_candidate_count,
        noev_candidate_total,
        note="无证据 query 候选级标签覆盖率（已裁决候选/返回候选）",
        context=noev_ctx,
    )
    ne2_metric = {
        "metric_id": "NE-2",
        "label": "无证据候选数与无关候选率",
        "query_count": ne_den,
        "average_candidate_count": average_metric,
        "candidate_distribution": ne2_buckets,
        "judged_candidate_count": judged_candidate_count,
        "judged_false_count": judged_false_count,
        "candidate_count_total": noev_candidate_total,
        "unrelated_candidate_rate": unrelated_rate,
        "judged_coverage": judged_coverage,
    }
    ne = {
        "Q_noev": ne_den,
        "NE-1": ne1_metric,
        "NE-2": ne2_metric,
    }

    # ---- PE-1 / PE-2 / PE-3 ---------------------------------------------
    pos_rows = [
        row
        for row in candidate_rows
        if row["query_status"] == "confirmed_positive_evidence"
    ]
    pos_label_sources = _collect_label_sources(pos_rows)
    pos_ctx = ctx_factory(pos_label_sources)
    group_records: list[dict[str, Any]] = []
    for row in pos_rows:
        for group in row["positive_groups"]:
            rank = group_hit_rank(row["candidates"], group)
            group_records.append(
                {
                    "query_id": row["query_id"],
                    "project_id": row.get("project_id"),
                    "group": group,
                    "rank": rank,
                }
            )
    decisive_records = [
        record for record in group_records if record["group"]["grade"] == 3
    ]
    Q_pos = len(pos_rows)
    Q_dec_rows = [
        row
        for row in pos_rows
        if any(group["grade"] == 3 for group in row["positive_groups"])
    ]
    Q_dec = len(Q_dec_rows)
    G_dec = len(decisive_records)
    pos_group_count = len(group_records)

    decisive_group_hits = [
        record
        for record in decisive_records
        if record["rank"] is not None and record["rank"] <= top_k
    ]
    decisive_min_rank: dict[str, int | None] = {}
    for row in Q_dec_rows:
        ranks = [
            record["rank"]
            for record in decisive_records
            if record["query_id"] == row["query_id"] and record["rank"] is not None
        ]
        decisive_min_rank[row["query_id"]] = min(ranks) if ranks else None
    decisive_query_hits = [
        row["query_id"]
        for row in Q_dec_rows
        if decisive_min_rank.get(row["query_id"]) is not None
        and decisive_min_rank[row["query_id"]] <= top_k
    ]
    pe1_group_metric = make_stat(
        metric_id="PE-1-group",
        label="决定性证据组 Top-K 命中率（组级 Decisive Recall@k）",
        numerator=len(decisive_group_hits),
        denominator=G_dec,
        statistic_type="proportion",
        denominator_definition="已复核决定性证据组 G_dec（grade=3）",
        context=pos_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    pe1_query_metric = make_stat(
        metric_id="PE-1-query",
        label="决定性证据 query Top-K 命中率（query 级）",
        numerator=len(decisive_query_hits),
        denominator=Q_dec,
        statistic_type="proportion",
        denominator_definition="含决定性组的已复核 query Q_dec",
        context=pos_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    pe1 = {
        "G_dec": G_dec,
        "Q_dec": Q_dec,
        "group_level": {
            **pe1_group_metric,
            "hit_group_count": len(decisive_group_hits),
            "total_group_count": G_dec,
        },
        "query_level": {
            **pe1_query_metric,
            "hit_query_count": len(decisive_query_hits),
            "hit_query_ids": sorted(decisive_query_hits),
        },
    }

    bucket_keys = ["1", "2-3", f"4-{top_k}", ">k_or_missed"]
    pe2_query_buckets = _empty_buckets(bucket_keys)
    for row in Q_dec_rows:
        bucket = _rank_bucket(decisive_min_rank.get(row["query_id"]), top_k)
        _bucket_add(pe2_query_buckets, bucket, row["query_id"])
    pe2_group_buckets = _empty_buckets(bucket_keys)
    for record in decisive_records:
        bucket = _rank_bucket(record["rank"], top_k)
        _bucket_add(pe2_group_buckets, bucket, record["query_id"])
    top1_metric = make_stat(
        metric_id="PE-2-top1",
        label="决定性证据 Top-1 命中率",
        numerator=pe2_query_buckets["1"]["count"],
        denominator=Q_dec,
        statistic_type="proportion",
        denominator_definition="含决定性组的已复核 query Q_dec（min rank(g)=1）",
        context=pos_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    low_rank_ids = sorted(
        row["query_id"]
        for row in Q_dec_rows
        if decisive_min_rank.get(row["query_id"]) is not None
        and 2 <= decisive_min_rank[row["query_id"]] <= top_k
    )
    near_threshold_ids = sorted(
        row["query_id"]
        for row in Q_dec_rows
        if decisive_min_rank.get(row["query_id"]) == top_k
    )
    hit_ranks = [
        decisive_min_rank[query_id]
        for query_id in decisive_min_rank
        if decisive_min_rank[query_id] is not None
        and decisive_min_rank[query_id] <= top_k
    ]
    median_value = (
        _median(hit_ranks) if Q_dec >= policy["min_reviewed_denominator"] else None
    )
    pe2 = {
        "Q_dec": Q_dec,
        "query_buckets": pe2_query_buckets,
        "group_buckets": pe2_group_buckets,
        "top1_hit_rate": top1_metric,
        "low_rank_query_count": len(low_rank_ids),
        "low_rank_query_ids": low_rank_ids,
        "near_threshold_rank_eq_k_query_ids": near_threshold_ids,
        "near_threshold_rank_eq_k_count": len(near_threshold_ids),
        "median_rank": {
            "denominator": Q_dec,
            "hit_query_count": len(hit_ranks),
            "value": median_value,
            "status": "observed" if median_value is not None else "insufficient_sample",
            "suppression_reason": (
                None
                if median_value is not None
                else f"denominator_below_{policy['min_reviewed_denominator']}"
            ),
            "context": pos_ctx,
        },
    }

    missed_positive_rows = []
    excerpt_rank = []
    for row in pos_rows:
        ranks = [
            group_hit_rank(row["candidates"], group)
            for group in row["positive_groups"]
        ]
        if not any(rank is not None and rank <= top_k for rank in ranks):
            missed_positive_rows.append(row)
        excerpt_rank.append(ranks)
    missed_ids = sorted(row["query_id"] for row in missed_positive_rows)
    wrong_block_ids: list[str] = []
    doc_hit_no_block_ids: list[str] = []
    per_query_explanation: dict[str, Any] = {}
    for row in pos_rows:
        by_k = row["eval_metrics"].get("by_k", {}).get(str(top_k), {})
        if _safe_int(by_k.get("wrong_block_only_gold_document_count")) > 0:
            wrong_block_ids.append(row["query_id"])
        if by_k.get("document_hit_without_evidence_block") is True:
            doc_hit_no_block_ids.append(row["query_id"])
        per_query_explanation[row["query_id"]] = {
            "wrong_block_only_gold_document_ids": by_k.get(
                "wrong_block_only_gold_document_ids", []
            ),
            "hit_gold_document_ids": by_k.get("hit_gold_document_ids", []),
            "document_hit_without_evidence_block": by_k.get(
                "document_hit_without_evidence_block"
            ),
        }
    doc_explanation: dict[str, Any] = {"k": top_k}
    if pos_rows:
        aggregate_pos = aggregate_query_metrics(
            [row["eval_metrics"] for row in pos_rows], k_values
        )
        by_k_summary = aggregate_pos["by_k"].get(str(top_k), {})
        doc_explanation.update(
            {
                "document_recall": by_k_summary.get("document_recall"),
                "document_success": by_k_summary.get("document_success"),
                "evidence_recall": by_k_summary.get("evidence_recall"),
                "requirement_success": by_k_summary.get("requirement_success"),
                "note": "文档级 Recall/Success 仅作解释，不作为证据块命中成功口径。",
            }
        )
    pe3_missed_metric = make_stat(
        metric_id="PE-3-missed",
        label="有证据未进入 Top-K 比例（Q_pos 未命中率）",
        numerator=len(missed_positive_rows),
        denominator=Q_pos,
        statistic_type="proportion",
        denominator_definition="已确认有正证据 query Q_pos（与无证据分母严格分开）",
        context=pos_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    pe3_wrong_block_metric = make_stat(
        metric_id="PE-3-wrong-block",
        label="仅错块金标文档 query 比例",
        numerator=len(wrong_block_ids),
        denominator=Q_pos,
        statistic_type="proportion",
        denominator_definition="已确认有正证据 query Q_pos",
        context=pos_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    pe3_doc_only_metric = make_stat(
        metric_id="PE-3-doc-hit-no-block",
        label="文档命中但证据块未命中 query 比例",
        numerator=len(doc_hit_no_block_ids),
        denominator=Q_pos,
        statistic_type="proportion",
        denominator_definition="已确认有正证据 query Q_pos",
        context=pos_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    pe3 = {
        "Q_pos": Q_pos,
        "missed": {
            **pe3_missed_metric,
            "missed_query_count": len(missed_positive_rows),
            "missed_query_ids": missed_ids,
        },
        "wrong_block_only_gold_doc": {
            **pe3_wrong_block_metric,
            "query_count": len(wrong_block_ids),
            "query_ids": sorted(wrong_block_ids),
        },
        "document_hit_without_evidence_block": {
            **pe3_doc_only_metric,
            "query_count": len(doc_hit_no_block_ids),
            "query_ids": sorted(doc_hit_no_block_ids),
        },
        "document_level_explanation": doc_explanation,
        "per_query_explanation": per_query_explanation,
    }
    pe = {
        "Q_pos": Q_pos,
        "Q_dec": Q_dec,
        "G_dec": G_dec,
        "positive_group_count": pos_group_count,
        "PE-1": pe1,
        "PE-2": pe2,
        "PE-3": pe3,
    }

    # ---- DUP-1 / CIT-1 / ISO-1 ------------------------------------------
    C_ret = sum(row["returned_count"] for row in candidate_rows)
    trace_only_sources = "not_required_trace_only"
    trace_ctx = ctx_factory(trace_only_sources)

    dup_query_rows: list[dict[str, Any]] = []
    total_valid_r = 0
    total_dup = 0
    overlap_numerator = 0
    overlap_pairs = 0
    candidates_with_block_ids = 0
    for row in candidate_rows:
        doc_ids: list[str] = []
        missing_doc_candidates = 0
        for index, candidate in enumerate(row["candidates"], start=1):
            if not isinstance(candidate, dict):
                missing_doc_candidates += 1
                continue
            did = candidate.get("document_id")
            if _is_nonempty_str(did):
                doc_ids.append(did)
            else:
                missing_doc_candidates += 1
        R_valid = len(doc_ids)
        U = len(set(doc_ids))
        dup_count = R_valid - U
        total_valid_r += R_valid
        total_dup += dup_count
        if R_valid > 0:
            dup_query_rows.append(
                {
                    "query_id": row["query_id"],
                    "returned_count": row["returned_count"],
                    "valid_document_count": R_valid,
                    "unique_document_count": U,
                    "duplicate_candidate_count": dup_count,
                    "missing_document_id_candidates": missing_doc_candidates,
                }
            )
        # Overlap window: same query/document/page and intersecting block_ids.
        page_groups: dict[tuple[str, int], list[tuple[int, set[str]]]] = defaultdict(list)
        for index, candidate in enumerate(row["candidates"]):
            if not isinstance(candidate, dict):
                continue
            did = candidate.get("document_id")
            page = candidate.get("page_number")
            blocks = candidate.get("block_ids")
            if (
                _is_nonempty_str(did)
                and isinstance(page, int)
                and not isinstance(page, bool)
                and isinstance(blocks, list)
                and blocks
            ):
                blocks_set = {str(item) for item in blocks if _is_nonempty_str(item)}
                if blocks_set:
                    candidates_with_block_ids += 1
                    page_groups[(did, page)].append((index, blocks_set))
        overlap_indexes: set[int] = set()
        for entries in page_groups.values():
            for left in range(len(entries)):
                for right in range(left + 1, len(entries)):
                    if entries[left][1] & entries[right][1]:
                        overlap_pairs += 1
                        overlap_indexes.add(entries[left][0])
                        overlap_indexes.add(entries[right][0])
        overlap_numerator += len(overlap_indexes)

    effective_query_count = len(dup_query_rows)
    dup_weighted = make_stat(
        metric_id="DUP-1",
        label="同一文档重复候选占比（候选加权）",
        numerator=total_dup,
        denominator=total_valid_r,
        statistic_type="proportion",
        denominator_definition="返回候选总数 ΣR（仅含有效 document_id；本样本有效候选分母与 C_ret 的差异见 coverage）",
        context=trace_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
        coverage=make_coverage(total_valid_r, C_ret, note="document_id 字段覆盖"),
    )
    per_query_ratios = [
        row["duplicate_candidate_count"] / row["valid_document_count"]
        for row in dup_query_rows
        if row["valid_document_count"] > 0
    ]
    macro_allowed = (
        effective_query_count >= policy["min_reviewed_denominator"]
        and not force_proportion_suppression_reason
    )
    macro_average = {
        "metric_id": "DUP-1-macro",
        "label": "同一文档重复候选占比（逐 query 宏平均）",
        "statistic_type": "mean_of_query_ratios",
        "query_count": effective_query_count,
        "value": _round(sum(per_query_ratios) / len(per_query_ratios))
        if macro_allowed and per_query_ratios
        else None,
        "status": "observed"
        if macro_allowed and per_query_ratios
        else ("suppressed" if force_proportion_suppression_reason else "insufficient_sample"),
        "suppression_reason": (
            force_proportion_suppression_reason
            if force_proportion_suppression_reason
            else (
                None
                if macro_allowed
                else f"denominator_below_{policy['min_reviewed_denominator']}"
            )
        ),
        "context": trace_ctx,
        "note": "仅统计返回候选数>0的 query；样本不足时只给逐 query 计数与案例。",
    }
    max_query = (
        max(dup_query_rows, key=lambda item: item["duplicate_candidate_count"], default=None)
    )
    max_ratio_allowed = macro_allowed and max_query is not None
    max_query_ratio = {
        "metric_id": "DUP-1-max",
        "statistic_type": "max_query_ratio",
        "query_id": max_query["query_id"] if max_query else None,
        "value": _round(
            max_query["duplicate_candidate_count"] / max_query["valid_document_count"]
        )
        if max_ratio_allowed and max_query and max_query["valid_document_count"] > 0
        else None,
        "status": "observed" if max_ratio_allowed else "suppressed",
        "context": trace_ctx,
    }
    dup_buckets = _empty_buckets(["0", "1", "2-5", ">=6"])
    for row in dup_query_rows:
        _bucket_add(
            dup_buckets,
            _bucket_key_for_count(row["duplicate_candidate_count"]),
            row["query_id"],
        )
    overlap_metric = make_stat(
        metric_id="DUP-1-overlap-window",
        label="同页重叠 block 窗口候选占比",
        numerator=overlap_numerator,
        denominator=C_ret,
        statistic_type="proportion",
        denominator_definition="返回候选总数 C_ret（同一 query/document/page 内 block_ids 与其他候选有交集的候选数）",
        context=trace_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
        coverage=make_coverage(
            candidates_with_block_ids, C_ret, note="候选含可用 block_ids 覆盖率"
        ),
    )
    dup = {
        "C_ret": C_ret,
        "candidate_weighted": dup_weighted,
        "macro_average": macro_average,
        "max_query_ratio": max_query_ratio,
        "query_duplicate_buckets": dup_buckets,
        "per_query_counts": dup_query_rows,
        "duplicate_denominator_candidates": total_valid_r,
        "duplicate_candidate_count": total_dup,
        "overlap_window": {
            **overlap_metric,
            "overlap_candidate_count": overlap_numerator,
            "overlap_pair_count": overlap_pairs,
            "candidates_with_block_ids": candidates_with_block_ids,
        },
    }

    # CIT-1 candidate locator recheck.
    parsed_index: dict[str, dict[str, Any]] = parsed_index_data["pagination_index"]
    parsed_objects = parsed_index_data["parsed_objects"]
    grounded_count = 0
    failed_count = 0
    unverifiable_count = 0
    missing_locator_fields_count = 0
    failed_candidates: list[dict[str, Any]] = []
    unverifiable_documents: set[str] = set()
    macro_citation_rates: list[float] = []
    evaluator_grounded_pooled = 0
    evaluator_returned_pooled = 0
    for row in candidate_rows:
        if row.get("citation_macro_rate") is not None:
            macro_citation_rates.append(float(row["citation_macro_rate"]))
        if row["candidates"]:
            try:
                _, grounded_q, returned_q = citation_grounding_rate(
                    row["candidates"], parsed_objects
                )
                evaluator_grounded_pooled += grounded_q
                evaluator_returned_pooled += returned_q
            except (KeyError, TypeError, AttributeError):
                pass
        for index, candidate in enumerate(row["candidates"], start=1):
            if not isinstance(candidate, dict):
                missing_locator_fields_count += 1
                failed_candidates.append(
                    {
                        "query_id": row["query_id"],
                        "rank": index,
                        "reason": "candidate_not_object",
                    }
                )
                continue
            rank = _candidate_rank_field(candidate, index)
            doc_id = candidate.get("document_id")
            page_number = candidate.get("page_number")
            block_ids = candidate.get("block_ids")
            missing_fields = []
            if not _is_nonempty_str(doc_id):
                missing_fields.append("document_id")
            if not isinstance(page_number, int) or isinstance(page_number, bool):
                missing_fields.append("page_number")
            if (
                not isinstance(block_ids, list)
                or not block_ids
                or not all(_is_nonempty_str(item) for item in block_ids)
            ):
                missing_fields.append("block_ids")
            if missing_fields:
                missing_locator_fields_count += 1
                failed_candidates.append(
                    {
                        "query_id": row["query_id"],
                        "rank": rank,
                        "document_id": doc_id,
                        "page_number": page_number,
                        "block_ids": block_ids,
                        "reason": "missing_locator_fields",
                        "missing_fields": missing_fields,
                    }
                )
                continue
            parsed_doc = parsed_index.get(str(doc_id))
            if parsed_doc is None:
                unverifiable_count += 1
                unverifiable_documents.add(str(doc_id))
                continue
            page_map = parsed_doc.get("pages", {})
            if page_number not in page_map:
                failed_count += 1
                failed_candidates.append(
                    {
                        "query_id": row["query_id"],
                        "rank": rank,
                        "document_id": doc_id,
                        "page_number": page_number,
                        "block_ids": list(block_ids),
                        "reason": "page_not_found_in_parsed_document",
                    }
                )
                continue
            if not set(block_ids) <= page_map[page_number]:
                failed_count += 1
                failed_candidates.append(
                    {
                        "query_id": row["query_id"],
                        "rank": rank,
                        "document_id": doc_id,
                        "page_number": page_number,
                        "block_ids": list(block_ids),
                        "reason": "block_ids_not_found_on_page",
                    }
                )
                continue
            grounded_count += 1
    cit_rate = make_stat(
        metric_id="CIT-1",
        label="候选定位回查失败率",
        numerator=failed_count,
        denominator=C_ret,
        statistic_type="proportion",
        denominator_definition="返回候选总数 C_ret（失败候选数/C_ret；分母为 0 时 N/A）",
        context=trace_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
        coverage=make_coverage(
            grounded_count + failed_count,
            C_ret,
            note="可判定定位（grounded+failed）/C_ret；unverifiable/missing_locator 单列",
        ),
    )
    helper_grounding_rate = None
    if macro_citation_rates:
        helper_grounding_rate = _round(
            sum(macro_citation_rates) / len(macro_citation_rates)
        )
    referenced_docs = {
        str(candidate.get("document_id"))
        for row in candidate_rows
        for candidate in row["candidates"]
        if isinstance(candidate, dict) and _is_nonempty_str(candidate.get("document_id"))
    }
    missing_parsed_docs = sorted(
        doc_id for doc_id in referenced_docs if doc_id not in parsed_index
    )
    cit = {
        "C_ret": C_ret,
        "CIT-1": {
            **cit_rate,
            "failed_candidate_count": failed_count,
            "grounded_candidate_count": grounded_count,
            "unverifiable_missing_parsed_document_count": unverifiable_count,
            "missing_locator_fields_count": missing_locator_fields_count,
            "unverifiable_document_ids": sorted(unverifiable_documents),
            "failed_candidates": failed_candidates,
            "evaluator_citation_grounding_rate_macro": helper_grounding_rate,
            "evaluator_citation_grounding_pooled": (
                _round(evaluator_grounded_pooled / evaluator_returned_pooled)
                if evaluator_returned_pooled > 0
                else None
            ),
            "evaluator_pooled_grounded": evaluator_grounded_pooled,
            "evaluator_pooled_returned": evaluator_returned_pooled,
        },
        "parsed_document_coverage": make_coverage(
            len(referenced_docs) - len(missing_parsed_docs),
            len(referenced_docs),
            note="被候选引用的文档中存在本地解析块缓存的比例",
            context=trace_ctx,
        ),
        "missing_parsed_document_ids": missing_parsed_docs,
    }

    # ISO-1 cross-project candidates.
    document_projects = {
        row["document_id"]: row.get("project_id")
        for row in parsed_index_data.get("documents", [])
        if _is_nonempty_str(row.get("document_id"))
    }
    iso_cross_count = 0
    iso_unmapped_count = 0
    iso_missing_query_project_count = 0
    iso_cross_events: list[dict[str, Any]] = []
    iso_classified_candidates = 0
    for row in candidate_rows:
        query_project = row.get("project_id")
        for index, candidate in enumerate(row["candidates"], start=1):
            if not isinstance(candidate, dict):
                continue
            doc_id = candidate.get("document_id")
            if not _is_nonempty_str(doc_id):
                continue
            if not _is_nonempty_str(query_project):
                iso_missing_query_project_count += 1
                continue
            doc_project = document_projects.get(str(doc_id))
            if not _is_nonempty_str(doc_project):
                iso_unmapped_count += 1
                continue
            iso_classified_candidates += 1
            if doc_project != query_project:
                iso_cross_count += 1
                iso_cross_events.append(
                    {
                        "query_id": row["query_id"],
                        "rank": _candidate_rank_field(candidate, index),
                        "query_project_id": query_project,
                        "candidate_document_id": doc_id,
                        "candidate_project_id": doc_project,
                        "page_number": candidate.get("page_number"),
                        "block_ids": candidate.get("block_ids"),
                        "material_type": candidate.get("material_type"),
                        "score": _safe_number(candidate.get("score")),
                    }
                )
    iso_count_metric = {
        "metric_id": "ISO-1",
        "label": "跨项目候选绝对数（0 容忍硬门禁）",
        "statistic_type": "absolute_event_count",
        "numerator": iso_cross_count,
        "denominator": C_ret,
        "value": iso_cross_count,
        "ratio": None,
        "status": "event_zero" if iso_cross_count == 0 else "ISOLATION_EVENT",
        "isolation_event_status": (
            "ok_zero_violations"
            if iso_cross_count == 0
            else "ISOLATION_EVENT_ISOLATE_AND_INVESTIGATE"
        ),
        "display": f"跨项目候选数={iso_cross_count}（绝对事件计数，不因样本大小降级）",
        "context": trace_ctx,
        "denominator_definition": "C_ret 仅用于辅助比例，绝对数不依赖分母",
        "events": iso_cross_events,
        "unmapped_document_candidate_count": iso_unmapped_count,
        "missing_query_project_candidate_count": iso_missing_query_project_count,
        "classified_candidate_count": iso_classified_candidates,
        "coverage": make_coverage(
            iso_classified_candidates,
            C_ret,
            note="可判定项目归属的候选/C_ret",
            context=trace_ctx,
        ),
        "note": "任何 >0 都是隔离事件，按 P0 事件处理；accepted citation 跨项目在离线 trace 中不可得。",
    }
    iso_rate_metric = make_stat(
        metric_id="ISO-1-rate",
        label="跨项目候选率（辅助）",
        numerator=iso_cross_count,
        denominator=C_ret,
        statistic_type="proportion",
        denominator_definition="返回候选总数 C_ret（辅助比例；绝对计数优先）",
        context=trace_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    iso = {
        "C_ret": C_ret,
        "ISO-1": iso_count_metric,
        "ISO-1-rate": iso_rate_metric,
        "accepted_citation_cross_project_count": None,
        "accepted_citation_status": "unsupported_missing_fields",
    }

    # ---- JOINT-1 ---------------------------------------------------------
    joint_records: list[dict[str, Any]] = []
    for row in pos_rows:
        for group in row["joint_groups"]:
            candidates_top = row["candidates"][:top_k]
            spans = group.get("spans", [])
            span_hit_in_topk: list[bool] = []
            missing_spans: list[dict[str, Any]] = []
            for span in spans:
                hit = any(candidate_hits_span(candidate, span) for candidate in candidates_top)
                span_hit_in_topk.append(hit)
                if not hit:
                    missing_spans.append(
                        {
                            "document_id": span.get("document_id"),
                            "page_number": span.get("page_number"),
                            "block_ids": span.get("block_ids"),
                        }
                    )
            completion_rank = group_hit_rank(row["candidates"], group)
            complete = completion_rank is not None and completion_rank <= top_k
            hit_span_count = sum(1 for item in span_hit_in_topk if item)
            if complete:
                state = "complete"
            elif hit_span_count > 0:
                state = "partial"
            else:
                state = "missing"
            joint_records.append(
                {
                    "query_id": row["query_id"],
                    "project_id": row.get("project_id"),
                    "evidence_group_id": group["evidence_group_id"],
                    "relation_type": group.get("relation_type", "none"),
                    "joint_support": True,
                    "grade": group["grade"],
                    "required_span_count": len(spans),
                    "hit_span_count": hit_span_count,
                    "completion_rank": completion_rank,
                    "complete_at_k": complete,
                    "state": state,
                    "missing_spans": missing_spans,
                    "label_sources": sorted(
                        {
                            str(item.get("label_source"))
                            for item in group.get("items", [])
                            if item.get("label_source")
                        }
                    ),
                }
            )
    G_joint = len(joint_records)
    joint_complete_count = sum(1 for record in joint_records if record["complete_at_k"])
    joint_partial_count = sum(1 for record in joint_records if record["state"] == "partial")
    joint_missing_count = sum(1 for record in joint_records if record["state"] == "missing")
    joint_label_sources: set[str] = set()
    for record in joint_records:
        joint_label_sources.update(record["label_sources"])
    joint_ctx = ctx_factory(joint_label_sources if joint_label_sources else pos_label_sources)
    joint_complete_metric = make_stat(
        metric_id="JOINT-1",
        label="跨文档联合证据完整率（组级 Joint Complete@k）",
        numerator=joint_complete_count,
        denominator=G_joint,
        statistic_type="proportion",
        denominator_definition="已复核联合正证据组 G_joint（joint_support=true, grade>=2）",
        context=joint_ctx,
        policy=policy,
        force_suppress_reason=force_proportion_suppression_reason,
    )
    relation_breakdown: dict[str, dict[str, Any]] = {}
    for record in joint_records:
        relation = str(record["relation_type"] or "none")
        bucket = relation_breakdown.setdefault(
            relation,
            {"total": 0, "complete": 0, "partial": 0, "missing": 0, "group_ids": []},
        )
        bucket["total"] += 1
        bucket[record["state"]] += 1
        bucket["group_ids"].append(record["evidence_group_id"])
    joint_query_ids = sorted({record["query_id"] for record in joint_records})
    joint_query_complete = []
    for query_id in joint_query_ids:
        records = [record for record in joint_records if record["query_id"] == query_id]
        if records and all(record["complete_at_k"] for record in records):
            joint_query_complete.append(query_id)
    joint = {
        "G_joint": G_joint,
        "JOINT-1": {
            **joint_complete_metric,
            "complete_group_count": joint_complete_count,
            "partial_group_count": joint_partial_count,
            "missing_group_count": joint_missing_count,
            "partial_group_ids": [
                record["evidence_group_id"]
                for record in joint_records
                if record["state"] == "partial"
            ],
            "missing_group_ids": [
                record["evidence_group_id"]
                for record in joint_records
                if record["state"] == "missing"
            ],
            "groups": joint_records,
        },
        "relation_type_breakdown": relation_breakdown,
        "query_level": {
            "queries_with_joint_groups": joint_query_ids,
            "all_joint_groups_complete_query_count": len(joint_query_complete),
            "all_joint_groups_complete_query_ids": joint_query_complete,
        },
    }

    # ---- Supporting diagnostics -----------------------------------------
    bucket_keys_candidate = ["0", "1", "2-5", ">=6"]
    candidate_distribution = _empty_buckets(bucket_keys_candidate)
    for row in candidate_rows:
        _bucket_add(
            candidate_distribution,
            _bucket_key_for_count(row["returned_count"]),
            row["query_id"],
        )
    zero_candidate_ids = sorted(
        row["query_id"] for row in candidate_rows if row["returned_count"] == 0
    )
    returned_eq_topk_ids = sorted(
        row["query_id"]
        for row in candidate_rows
        if row["returned_count"] == top_k
    )
    filter_totals: dict[str, int | None] = {}
    filter_fields: dict[str, dict[str, Any]] = {}
    for key in FILTER_DIAGNOSTIC_KEYS:
        present = 0
        missing = 0
        total = 0
        for row in candidate_rows:
            diag = row.get("diagnostics") or {}
            if key in diag and _safe_number(diag.get(key)) is not None:
                present += 1
                total += int(diag[key])
            else:
                missing += 1
        filter_totals[key] = total if present > 0 else None
        filter_fields[key] = {
            "total": total if present > 0 else None,
            "present_query_count": present,
            "missing_query_count": missing,
            "partial": missing > 0 and present > 0,
        }
    truncated_ids = sorted(
        row["query_id"]
        for row in candidate_rows
        if _safe_int((row.get("diagnostics") or {}).get("truncated_by_top_k")) > 0
    )
    latencies = []
    latency_missing = 0
    for row in all_non_submission:
        latency = _safe_number(row.get("trace_row", {}).get("latency_ms"))
        if latency is None:
            latency_missing += 1
        else:
            latencies.append(float(latency))
    strong_terms_present = 0
    strong_terms_empty = 0
    strong_terms_missing = 0
    token_counts: list[int] = []
    allowed_types_counter: Counter[str] = Counter()
    policy_value_counters: dict[str, Counter[str]] = {
        key: Counter()
        for key in (
            "config_version",
            "strong_term_policy",
            "material_type_policy",
            "diversity_policy",
            "expand_adjacent_blocks",
            "top_k",
            "min_score",
        )
    }
    for row in candidate_rows:
        diag = row.get("diagnostics") or {}
        if "strong_terms" in diag:
            strong_terms_present += 1
            if isinstance(diag.get("strong_terms"), list) and not diag["strong_terms"]:
                strong_terms_empty += 1
        else:
            strong_terms_missing += 1
        token_count = _safe_number(diag.get("query_token_count"))
        if token_count is not None:
            token_counts.append(int(token_count))
        if "allowed_material_types" in diag:
            allowed = diag.get("allowed_material_types")
            if isinstance(allowed, list):
                allowed_types_counter[
                    ",".join(sorted(str(item) for item in allowed))
                    if allowed
                    else "<empty>"
                ] += 1
            else:
                allowed_types_counter["<missing>"] += 1
        for key in policy_value_counters:
            if key in diag:
                policy_value_counters[key][str(diag.get(key))] += 1
            else:
                policy_value_counters[key]["<missing>"] += 1
    diagnostics = {
        "retrieval_query_count": len(all_non_submission),
        "candidate_rows_count": len(candidate_rows),
        "candidate_data_missing_query_ids": sorted(
            row["query_id"] for row in candidate_missing_rows
        ),
        "excluded_submission_query_ids": sorted(
            row["query_id"] for row in excluded_submission_rows
        ),
        "C_ret": C_ret,
        "candidate_count_distribution": candidate_distribution,
        "zero_candidate_query_count": len(zero_candidate_ids),
        "zero_candidate_query_ids": zero_candidate_ids,
        "returned_eq_top_k_query_count": len(returned_eq_topk_ids),
        "returned_eq_top_k_query_ids": returned_eq_topk_ids,
        "truncated_by_top_k_query_count": len(truncated_ids),
        "truncated_by_top_k_query_ids": truncated_ids,
        "filter_totals": filter_totals,
        "filter_fields": filter_fields,
        "latency_ms": {
            "present_query_count": len(latencies),
            "missing_query_count": latency_missing,
            "p50": percentile(latencies, 0.50),
            "p95": percentile(latencies, 0.95),
        },
        "request_features": {
            "query_token_count": {
                "present_query_count": len(token_counts),
                "total": sum(token_counts) if token_counts else None,
                "min": min(token_counts) if token_counts else None,
                "max": max(token_counts) if token_counts else None,
            },
            "strong_terms": {
                "present_query_count": strong_terms_present,
                "empty_count": strong_terms_empty,
                "missing_count": strong_terms_missing,
            },
            "allowed_material_types_histogram": dict(
                sorted(allowed_types_counter.items())
            ),
            "policy_values": {
                key: dict(sorted(counter.items()))
                for key, counter in policy_value_counters.items()
            },
        },
        "diagnostics_returned_mismatch_query_ids": sorted(
            {
                row["query_id"]
                for row in candidate_rows
                if _safe_number((row.get("diagnostics") or {}).get("returned"))
                is not None
                and _safe_int((row.get("diagnostics") or {}).get("returned"))
                != row["returned_count"]
            }
        ),
    }

    # ---- Query outcome matrix -------------------------------------------
    matrix = {
        "confirmed_no_evidence": {
            "returned_ge1_count": 0,
            "zero_candidate_count": 0,
            "query_ids_returned_ge1": [],
            "query_ids_zero": [],
        },
        "confirmed_positive_evidence": {
            "returned_ge1_count": 0,
            "zero_candidate_count": 0,
            "query_ids_returned_ge1": [],
            "query_ids_zero": [],
        },
        "unreviewed_or_other": {
            "returned_ge1_count": 0,
            "zero_candidate_count": 0,
            "query_ids_returned_ge1": [],
            "query_ids_zero": [],
            "status_counts": {},
        },
        "candidates_data_missing_count": len(candidate_missing_rows),
        "candidate_missing_query_ids": sorted(
            row["query_id"] for row in candidate_missing_rows
        ),
    }
    other_status_counts: Counter[str] = Counter()
    for row in candidate_rows:
        status = row["query_status"]
        if status == "confirmed_no_evidence":
            key = "confirmed_no_evidence"
        elif status == "confirmed_positive_evidence":
            key = "confirmed_positive_evidence"
        else:
            key = "unreviewed_or_other"
            other_status_counts[status] += 1
        if row["returned_count"] > 0:
            matrix[key]["returned_ge1_count"] += 1
            matrix[key]["query_ids_returned_ge1"].append(row["query_id"])
        else:
            matrix[key]["zero_candidate_count"] += 1
            matrix[key]["query_ids_zero"].append(row["query_id"])
    matrix["unreviewed_or_other"]["status_counts"] = dict(
        sorted(other_status_counts.items())
    )
    for key in ("confirmed_no_evidence", "confirmed_positive_evidence", "unreviewed_or_other"):
        matrix[key]["query_ids_returned_ge1"].sort()
        matrix[key]["query_ids_zero"].sort()

    # ---- Cases -----------------------------------------------------------
    cases: list[dict[str, Any]] = []
    if include_cases:
        case_map: dict[str, dict[str, Any]] = {}

        def ensure_case(row: dict[str, Any]) -> dict[str, Any]:
            qid = row["query_id"]
            if qid not in case_map:
                case_map[qid] = {
                    "query_id": qid,
                    "project_id": row.get("project_id"),
                    "category": row.get("category"),
                    "mandatory": bool(row.get("mandatory")),
                    "query_status": row.get("query_status"),
                    "label_sources": row.get("label_sources", []),
                    "config_version": config.get("config_version"),
                    "retrieval_config_hash": config.get("retrieval_config_hash"),
                    "retrieval_policy_hash": config.get("retrieval_policy_hash"),
                    "top_k": top_k,
                    "min_score": config.get("min_score"),
                    "priority": "P2",
                    "triggers": [],
                    "signal_codes": [],
                    "details": {},
                    "candidates": [
                        _sanitize_candidate(candidate, index)
                        for index, candidate in enumerate(row.get("candidates") or [], start=1)
                        if isinstance(candidate, dict)
                    ][:50],
                    "diagnostics_summary": _diagnostics_summary(row.get("diagnostics") or {}),
                    "review_state": row.get("query_status"),
                    "attribution_primary": None,
                    "next_step": "按复核流程人工确认；本报告不自动修改检索配置。",
                }
            return case_map[qid]

        def add_trigger(
            row: dict[str, Any],
            trigger: str,
            *,
            priority: str,
            detail: Any = None,
            signal_codes: list[str] | None = None,
        ) -> None:
            case = ensure_case(row)
            if trigger not in case["triggers"]:
                case["triggers"].append(trigger)
            rank_order = {"P0": 0, "P1": 1, "P2": 2}
            if rank_order[priority] < rank_order[case["priority"]]:
                case["priority"] = priority
            for code in signal_codes or []:
                if code not in case["signal_codes"]:
                    case["signal_codes"].append(code)
            if detail is not None:
                case["details"][trigger] = detail

        def signal_codes_from_diag(row: dict[str, Any]) -> list[str]:
            diag = row.get("diagnostics") or {}
            codes: list[str] = []
            strong_terms = diag.get("strong_terms")
            if isinstance(strong_terms, list) and not strong_terms:
                codes.append("STRONG_TERM_LEXICAL_MISS")
            if _safe_int(diag.get("excluded_material_type")) > 0:
                codes.append("MATERIAL_TYPE_FILTER")
            if (
                _safe_int(diag.get("excluded_strong_term_document")) > 0
                or _safe_int(diag.get("excluded_strong_term_block")) > 0
                or _safe_int(diag.get("excluded_no_matched_terms")) > 0
            ):
                if "STRONG_TERM_LEXICAL_MISS" not in codes:
                    codes.append("STRONG_TERM_LEXICAL_MISS")
            if _safe_int(diag.get("truncated_by_top_k")) > 0:
                codes.append("POOL_TRUNCATION")
            return codes

        row_by_query = {row["query_id"]: row for row in candidate_rows}

        # P0: cross-project candidates.
        for event in iso_cross_events:
            row = row_by_query.get(event["query_id"])
            if row:
                add_trigger(
                    row,
                    "CROSS_PROJECT_CANDIDATE",
                    priority="P0",
                    detail=event,
                    signal_codes=["CROSS_PROJECT_LEAK"],
                )

        # P0: candidate locator failures (missing parsed doc is separate).
        for failed in failed_candidates:
            row = row_by_query.get(failed["query_id"])
            if row:
                add_trigger(
                    row,
                    "CANDIDATE_LOCATOR_FAILURE",
                    priority="P0",
                    detail=failed,
                    signal_codes=["PARSE_BLOCK_MISSING"],
                )

        # P1: no-evidence query returned candidates.
        for row in returned_noev:
            add_trigger(
                row,
                "NO_EVIDENCE_RETURNED",
                priority="P1",
                detail={"returned_count": row["returned_count"]},
                signal_codes=signal_codes_from_diag(row),
            )

        # P1: positive evidence missed or only wrong block.
        for row in missed_positive_rows:
            add_trigger(
                row,
                "POSITIVE_EVIDENCE_MISSED",
                priority="P1",
                detail={
                    "positive_groups": [
                        {
                            "evidence_group_id": group["evidence_group_id"],
                            "grade": group["grade"],
                            "joint_support": group.get("joint_support"),
                        }
                        for group in row["positive_groups"]
                    ]
                },
                signal_codes=signal_codes_from_diag(row),
            )
        for record in decisive_records:
            if record["rank"] is not None and 2 <= record["rank"] <= top_k:
                row = row_by_query.get(record["query_id"])
                if not row:
                    continue
                triggers = ["DECISIVE_LOW_RANK"]
                if record["rank"] == top_k:
                    triggers.append("DECISIVE_NEAR_THRESHOLD")
                add_trigger(
                    row,
                    triggers[0],
                    priority="P1",
                    detail={
                        "evidence_group_id": record["group"]["evidence_group_id"],
                        "rank": record["rank"],
                        "near_threshold": record["rank"] == top_k,
                    },
                    signal_codes=["RANKING_LOW"],
                )
                if len(triggers) > 1:
                    add_trigger(
                        row,
                        triggers[1],
                        priority="P1",
                        detail={"evidence_group_id": record["group"]["evidence_group_id"], "rank": record["rank"]},
                        signal_codes=["RANKING_LOW"],
                    )
        for row in pos_rows:
            by_k = row["eval_metrics"].get("by_k", {}).get(str(top_k), {})
            if _safe_int(by_k.get("wrong_block_only_gold_document_count")) > 0:
                add_trigger(
                    row,
                    "WRONG_BLOCK_ONLY_GOLD_DOCUMENT",
                    priority="P1",
                    detail={
                        "wrong_block_only_gold_document_ids": by_k.get(
                            "wrong_block_only_gold_document_ids", []
                        ),
                        "hit_gold_document_ids": by_k.get("hit_gold_document_ids", []),
                    },
                    signal_codes=signal_codes_from_diag(row),
                )
            if by_k.get("document_hit_without_evidence_block") is True:
                add_trigger(
                    row,
                    "DOCUMENT_HIT_WITHOUT_EVIDENCE_BLOCK",
                    priority="P1",
                    detail={"hit_gold_document_ids": by_k.get("hit_gold_document_ids", [])},
                    signal_codes=signal_codes_from_diag(row),
                )

        # P1: joint groups partial/missing.
        for record in joint_records:
            if record["state"] != "complete":
                row = row_by_query.get(record["query_id"])
                if not row:
                    continue
                add_trigger(
                    row,
                    "JOINT_GROUP_PARTIAL"
                    if record["state"] == "partial"
                    else "JOINT_GROUP_INCOMPLETE",
                    priority="P1",
                    detail={
                        "evidence_group_id": record["evidence_group_id"],
                        "required_span_count": record["required_span_count"],
                        "hit_span_count": record["hit_span_count"],
                        "missing_spans": record["missing_spans"],
                    },
                    signal_codes=signal_codes_from_diag(row),
                )

        # P2: truncation signal cases (still only triggers/hints).
        for row in candidate_rows:
            diag = row.get("diagnostics") or {}
            if _safe_int(diag.get("truncated_by_top_k")) > 0:
                add_trigger(
                    row,
                    "TRUNCATED_BY_TOP_K",
                    priority="P2",
                    detail={"truncated_by_top_k": diag.get("truncated_by_top_k")},
                    signal_codes=["POOL_TRUNCATION"],
                )

        for case in case_map.values():
            case["case_id"] = (
                f"{window_meta.get('window_id')}:"
                f"{(config.get('retrieval_config_hash') or 'no-config')[:12]}:"
                f"{case['query_id']}"
            )
            case["triggers"] = sorted(case["triggers"])
            case["signal_codes"] = sorted(case["signal_codes"])
            cases.append(case)
        cases.sort(
            key=lambda item: (
                {"P0": 0, "P1": 1, "P2": 2}.get(item["priority"], 9),
                item["query_id"],
            )
        )

    # ---- Label coverage --------------------------------------------------
    retrieval_query_count = len(all_non_submission)
    confirmed_query_count = len(noev_rows) + len(pos_rows)
    judged_candidates_pooled = 0
    for row in candidate_rows:
        by_k = row["eval_metrics"].get("by_k", {}).get(str(top_k), {})
        judged_candidates_pooled += _safe_int(by_k.get("judged_candidate_count"))
    label_coverage_ctx = ctx_factory(_collect_label_sources(all_non_submission))
    label_coverage = {
        "query_label_coverage": make_coverage(
            confirmed_query_count,
            retrieval_query_count,
            note="(Q_noev + Q_pos) / 检索请求；低于 60% 时只展示已确认分子分母+覆盖率+待审数",
            context=label_coverage_ctx,
        ),
        "candidate_judged_coverage": make_coverage(
            judged_candidates_pooled,
            C_ret,
            note="所有检索请求在 top_k 内已裁决候选数 / C_ret",
            context=label_coverage_ctx,
        ),
        "threshold": policy["label_coverage_threshold"],
        "coverage_sufficient": (
            (confirmed_query_count / retrieval_query_count)
            >= policy["label_coverage_threshold"]
            if retrieval_query_count > 0
            else False
        ),
        "note": "覆盖率是数据完整性描述，不等同质量比例；未复核/不确定样本不计入正式质量分母。",
    }

    # ---- Project gate & bootstrap ---------------------------------------
    project_ids = sorted(
        {
            str(row.get("project_id"))
            for row in all_non_submission
            if _is_nonempty_str(row.get("project_id"))
        }
    )
    missing_project_rows = [
        row
        for row in all_non_submission
        if not _is_nonempty_str(row.get("project_id"))
    ]
    reviewed_by_project: dict[str, int] = {}
    for project_id in project_ids:
        reviewed_by_project[project_id] = sum(
            1
            for row in all_non_submission
            if str(row.get("project_id")) == project_id
            and row["query_status"] in FORMAL_CONFIRMED_STATUSES
            and row.get("candidates_available")
        )
    n_projects = len(project_ids)
    min_projects = policy["min_projects_for_project_ratios"]
    min_per_project = policy["min_reviewed_queries_per_project"]
    if n_projects <= 1:
        project_gate = {
            "n_projects": n_projects,
            "min_projects_for_project_ratios": min_projects,
            "min_reviewed_queries_per_project": min_per_project,
            "per_project_reviewed_query_counts": reviewed_by_project,
            "status": "single_project_counts_only",
            "project_ratios_allowed": False,
            "project_ratio_scope": "counts_only",
            "force_suppress_reason": "single_project_counts_only",
            "note": "只有 1 个项目：只报项目内计数/案例，不作跨项目比较；bootstrap 少于 2 项目不可计算。",
        }
    elif n_projects == 2:
        project_gate = {
            "n_projects": n_projects,
            "min_projects_for_project_ratios": min_projects,
            "min_reviewed_queries_per_project": min_per_project,
            "per_project_reviewed_query_counts": reviewed_by_project,
            "status": "two_projects_descriptive_only",
            "project_ratios_allowed": True,
            "project_ratio_scope": "descriptive_only_not_stable",
            "force_suppress_reason": None,
            "note": (
                "2 个项目：可并列展示逐项目计数与描述性比例（仍需单指标分母>=30）；"
                "项目级 bootstrap 虽可计算，但不解释为稳定不确定性估计。"
            ),
        }
    elif n_projects >= min_projects and all(
        count >= min_per_project for count in reviewed_by_project.values()
    ):
        project_gate = {
            "n_projects": n_projects,
            "min_projects_for_project_ratios": min_projects,
            "min_reviewed_queries_per_project": min_per_project,
            "per_project_reviewed_query_counts": reviewed_by_project,
            "status": "three_or_more_exploratory",
            "project_ratios_allowed": True,
            "project_ratio_scope": "exploratory_only",
            "force_suppress_reason": None,
            "note": (
                ">=3 个项目且每项目已复核请求达到门槛：可展示探索性项目比例与 bootstrap 辅助结果，"
                "仍不算统计显著或可泛化，必须同时列逐项目数据。"
            ),
        }
    else:
        project_gate = {
            "n_projects": n_projects,
            "min_projects_for_project_ratios": min_projects,
            "min_reviewed_queries_per_project": min_per_project,
            "per_project_reviewed_query_counts": reviewed_by_project,
            "status": "three_or_more_insufficient_project_samples",
            "project_ratios_allowed": False,
            "project_ratio_scope": "counts_only",
            "force_suppress_reason": "project_gate_insufficient_reviewed_samples_per_project",
            "note": (
                "项目数>=3但并非每个项目都达到已复核请求门槛：只报项目内计数/案例；"
                "bootstrap 程序可运行但不作为探索性可信结果。"
            ),
        }

    bootstrap_query_metrics = [
        row["eval_metrics"]
        for row in all_non_submission
        if row.get("candidates_available")
    ]
    bootstrap = bootstrap_project_ci(
        bootstrap_query_metrics,
        k_values,
        n_boot=policy["bootstrap_samples"],
        seed=policy["seed"],
    )
    if n_projects < 2:
        bootstrap_assessment = {
            "status": "not_computable_fewer_than_two_projects",
            "reliability": "not_applicable",
            "exploratory_only": False,
            "note": "项目数<2：bootstrap 不可计算，不能给出项目级区间。",
        }
    elif n_projects == 2:
        bootstrap_assessment = {
            "status": "computable_but_not_reliable",
            "reliability": "not_reliable",
            "exploratory_only": False,
            "note": (
                "2 个项目：bootstrap 程序可计算（n_boot>0），但只有 2个项目，不能把可计算性描述为可靠性；"
                "区间不作稳定不确定性估计。"
            ),
        }
    elif project_gate["status"] == "three_or_more_exploratory":
        bootstrap_assessment = {
            "status": "exploratory_auxiliary",
            "reliability": "exploratory_only",
            "exploratory_only": True,
            "note": (
                ">=3 个项目且每项目已复核请求达到门槛：bootstrap 仅作探索性辅助，"
                "不宣称统计显著或可泛化，需结合逐项目数据。"
            ),
        }
    else:
        bootstrap_assessment = {
            "status": "computable_but_insufficient_project_samples",
            "reliability": "not_reliable_for_exploratory_inference",
            "exploratory_only": False,
            "note": (
                "项目数>=3但每项目样本不足：bootstrap 虽可运行，但不展示为探索性可靠结果。"
            ),
        }
    bootstrap["assessment"] = bootstrap_assessment
    bootstrap["per_project_reviewed_query_counts"] = reviewed_by_project

    return {
        "query_accounting": {
            "dataset_queries_total": None,  # filled by caller when dataset-wide
            "retrieval_queries_traced": retrieval_query_count,
            "excluded_submission_count": len(excluded_submission_rows),
            "excluded_submission_query_ids": sorted(
                row["query_id"] for row in excluded_submission_rows
            ),
            "candidate_data_missing_query_ids": sorted(
                row["query_id"] for row in candidate_missing_rows
            ),
            "query_status_counts": dict(sorted(query_status_counts.items())),
            "query_status_ids": {
                key: sorted(value)
                for key, value in sorted(query_status_ids.items())
            },
            "missing_project_id_query_ids": sorted(
                row["query_id"] for row in missing_project_rows
            ),
        },
        "metrics": {
            "ne": ne,
            "pe": pe,
            "dup": dup,
            "joint": joint,
            "cit": cit,
            "iso": iso,
        },
        "query_outcome_matrix": matrix,
        "supporting_diagnostics": diagnostics,
        "label_coverage": label_coverage,
        "project_gate": project_gate,
        "bootstrap": bootstrap,
        "cases": cases,
    }


# ---------------------------------------------------------------------------
# Project and lightweight slices
# ---------------------------------------------------------------------------


def _summarize_core_for_slice(core: dict[str, Any]) -> dict[str, Any]:
    metrics = core["metrics"]
    return {
        "query_accounting": core["query_accounting"],
        "metrics": {
            "NE-1": metrics["ne"]["NE-1"],
            "NE-2": metrics["ne"]["NE-2"],
            "PE-1": metrics["pe"]["PE-1"],
            "PE-2_top1": metrics["pe"]["PE-2"]["top1_hit_rate"],
            "PE-3": {
                "missed": metrics["pe"]["PE-3"]["missed"],
                "wrong_block_only_gold_doc": metrics["pe"]["PE-3"][
                    "wrong_block_only_gold_doc"
                ],
                "document_hit_without_evidence_block": metrics["pe"]["PE-3"][
                    "document_hit_without_evidence_block"
                ],
            },
            "DUP-1": metrics["dup"]["candidate_weighted"],
            "JOINT-1": metrics["joint"]["JOINT-1"],
            "CIT-1": metrics["cit"]["CIT-1"],
            "ISO-1": metrics["iso"]["ISO-1"],
        },
        "supporting_counts": {
            "C_ret": core["supporting_diagnostics"]["C_ret"],
            "zero_candidate_query_count": core["supporting_diagnostics"][
                "zero_candidate_query_count"
            ],
            "truncated_by_top_k_query_count": core["supporting_diagnostics"][
                "truncated_by_top_k_query_count"
            ],
        },
    }


def build_project_slices(
    *,
    rows: list[dict[str, Any]],
    project_gate: dict[str, Any],
    config: dict[str, Any],
    dataset_meta: dict[str, Any],
    window_meta: dict[str, Any],
    policy: dict[str, Any],
    parsed_index_data: dict[str, Any],
    top_k: int,
    k_values: list[int],
) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("category") == "submission":
            continue
        project_id = row.get("project_id")
        key = str(project_id) if _is_nonempty_str(project_id) else "<missing_project_id>"
        groups[key].append(row)
    slices: dict[str, Any] = {}
    for project_id in sorted(groups):
        core = compute_core(
            rows=groups[project_id],
            config=config,
            dataset_meta=dataset_meta,
            window_meta=window_meta,
            policy=policy,
            parsed_index_data=parsed_index_data,
            top_k=top_k,
            k_values=k_values,
            context_extra={
                "slice": {"dimension": "project", "value": project_id},
                "project_gate_scope": project_gate["project_ratio_scope"],
            },
            force_proportion_suppression_reason=project_gate.get(
                "force_suppress_reason"
            ),
            include_cases=False,
        )
        slices[project_id] = _summarize_core_for_slice(core)
    return slices


def build_lightweight_slices(
    *,
    rows: list[dict[str, Any]],
    label_analysis: dict[str, Any],
    top_k: int,
) -> dict[str, Any]:
    """Counts-only slices for category/mandatory/expected material type."""

    non_submission = [
        row for row in rows if row.get("category") != "submission"
    ]

    def summarize(subset: list[dict[str, Any]]) -> dict[str, Any]:
        status_counts = Counter(row["query_status"] for row in subset)
        candidate_rows = [row for row in subset if row.get("candidates_available")]
        c_ret = sum(row["returned_count"] for row in candidate_rows)
        noev_rows = [
            row for row in candidate_rows if row["query_status"] == "confirmed_no_evidence"
        ]
        pos_rows = [
            row for row in candidate_rows if row["query_status"] == "confirmed_positive_evidence"
        ]
        decisive_hit = 0
        decisive_total = 0
        missed_positive = 0
        for row in pos_rows:
            ranks = [
                group_hit_rank(row["candidates"], group)
                for group in row["positive_groups"]
            ]
            decisive_ranks = [
                group_hit_rank(row["candidates"], group)
                for group in row["decisive_groups"]
            ]
            decisive_total += len(decisive_ranks)
            decisive_hit += sum(
                1 for rank in decisive_ranks if rank is not None and rank <= top_k
            )
            if not any(rank is not None and rank <= top_k for rank in ranks):
                missed_positive += 1
        return {
            "query_count": len(subset),
            "Q_noev": len(noev_rows),
            "Q_pos": len(pos_rows),
            "NE-1_returned_query_count": sum(
                1 for row in noev_rows if row["returned_count"] > 0
            ),
            "PE-1_decisive_hit_group_count": decisive_hit,
            "PE-1_decisive_group_total": decisive_total,
            "PE-3_missed_positive_query_count": missed_positive,
            "C_ret": c_ret,
            "zero_candidate_query_count": sum(
                1 for row in candidate_rows if row["returned_count"] == 0
            ),
            "query_status_counts": dict(sorted(status_counts.items())),
            "ratio_policy": "轻量切片仅报计数，不在此处给比例结论",
        }

    dimensions: dict[str, dict[str, Any]] = defaultdict(dict)
    for row in non_submission:
        category = str(row.get("category") or "<missing>")
        dimensions["by_category"].setdefault(category, []).append(row)
        mandatory = "mandatory" if row.get("mandatory") else "non_mandatory"
        dimensions["by_mandatory"].setdefault(mandatory, []).append(row)
        expected = row.get("expected_material_types") or []
        if expected:
            for material_type in sorted(set(str(item) for item in expected)):
                dimensions["by_expected_material_type"].setdefault(
                    material_type, []
                ).append(row)
        else:
            dimensions["by_expected_material_type"].setdefault(
                "<missing>", []
            ).append(row)
    result: dict[str, Any] = {}
    for dimension, buckets in dimensions.items():
        result[dimension] = {
            key: summarize(value) for key, value in sorted(buckets.items())
        }
    return result


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------


def build_report(
    *,
    dataset_dir: Path,
    trace_path: Path,
    report_path: Path | None,
    blocks_dir: Path | None,
    variant_name: str | None,
    data_source_option: str,
    window_id: str | None,
    window_start: str | None,
    window_end: str | None,
    owner: str,
    cli_top_k: int | None,
    bootstrap_samples: int,
    seed: int,
    min_reviewed_denominator: int,
    min_projects_for_project_ratios: int,
    min_reviewed_queries_per_project: int,
    label_coverage_threshold: float,
) -> dict[str, Any]:
    dataset = load_dataset(dataset_dir)
    manifest = dataset["manifest"]
    dataset_id = manifest.get("dataset_id") or dataset_dir.name
    dataset_meta = {
        "dataset_id": dataset_id,
        "dataset_version": (
            f"{dataset_id}:schema={manifest.get('schema_version')}:revision={manifest.get('source_revision')}"
            if manifest.get("source_revision")
            else f"{dataset_id}:schema={manifest.get('schema_version')}"
        ),
        "schema_version": manifest.get("schema_version"),
        "status": manifest.get("status"),
        "report_label": manifest.get("report_label"),
        "label_provenance": manifest.get("label_provenance"),
        "source_revision": manifest.get("source_revision"),
        "created_at": manifest.get("created_at"),
        "annotation_guide_version": manifest.get("annotation_guide_version"),
        "evaluation_reference_date": manifest.get("evaluation_reference_date"),
    }
    report_json = None
    if report_path is not None:
        if not report_path.is_file():
            raise DatasetError(f"report JSON not found: {report_path}")
        report_json = load_json(report_path)
    report_config = extract_report_config(report_json)
    trace_rows = load_trace_rows(trace_path, variant_name=variant_name)
    groups = group_trace_rows(
        trace_rows, report_config=report_config, cli_top_k=cli_top_k
    )
    trace_query_ids = {row["query_id"] for row in trace_rows}

    if data_source_option == "auto":
        if manifest.get("status") == "pilot" or manifest.get(
            "label_provenance"
        ) == "synthetic_generator":
            data_source = "pilot"
        else:
            data_source = "offline_replay"
    else:
        data_source = data_source_option

    if window_id is None:
        window_id = f"{dataset_id}_all_offline"
    window_meta = {
        "window_id": window_id,
        "window_start": window_start,
        "window_end": window_end,
        "bounds_available": bool(window_start and window_end),
        "note": (
            "窗口边界来自命令行参数。"
            if window_start and window_end
            else "未提供窗口起止时间；离线 trace 无逐请求时间戳，仅使用窗口 ID 标识本次离线切片。"
        ),
    }

    effective_blocks_dir = blocks_dir or default_blocks_dir(dataset_id)
    parsed_index_data = load_parsed_locator_index(effective_blocks_dir)
    parsed_index_data["documents"] = dataset["documents"]
    parsed_index_data["documents_missing"] = sorted(
        doc["document_id"]
        for doc in dataset["documents"]
        if doc["document_id"] not in parsed_index_data["pagination_index"]
    )

    label_analysis = analyze_labels(
        queries=dataset["queries"],
        documents=dataset["documents"],
        judgments=dataset["judgments"],
        trace_query_ids=trace_query_ids,
        manifest=manifest,
    )
    query_by_id = dataset["query_by_id"]

    policy = {
        "min_reviewed_denominator": min_reviewed_denominator,
        "min_projects_for_project_ratios": min_projects_for_project_ratios,
        "min_reviewed_queries_per_project": min_reviewed_queries_per_project,
        "label_coverage_threshold": label_coverage_threshold,
        "bootstrap_samples": bootstrap_samples,
        "seed": seed,
        "data_source": data_source,
    }
    config_consistency_notes: list[str] = []
    if report_config:
        if report_config.get("dataset_id") and report_config.get("dataset_id") != dataset_id:
            config_consistency_notes.append(
                f"report dataset_id={report_config.get('dataset_id')!r} != manifest dataset_id={dataset_id!r}"
            )

    input_files = list(dataset["files"])
    input_files.append(_input_file_record("trace", trace_path))
    if report_path is not None:
        input_files.append(_input_file_record("report_config", report_path))

    config_groups: list[dict[str, Any]] = []
    for group_index, group in enumerate(groups):
        config = group["config"]
        rows = prepare_rows(
            rows=group["rows"],
            query_by_id=query_by_id,
            documents=dataset["documents"],
            label_analysis=label_analysis,
            parsed_index_data=parsed_index_data,
            config=config,
            top_k=config["top_k"],
            k_values=_k_values(config["top_k"]),
        )
        top_k = config["top_k"]
        k_values = _k_values(top_k)
        core = compute_core(
            rows=rows["rows"],
            config=config,
            dataset_meta=dataset_meta,
            window_meta=window_meta,
            policy=policy,
            parsed_index_data=parsed_index_data,
            top_k=top_k,
            k_values=k_values,
            include_cases=True,
        )
        project_slices = build_project_slices(
            rows=rows["rows"],
            project_gate=core["project_gate"],
            config=config,
            dataset_meta=dataset_meta,
            window_meta=window_meta,
            policy=policy,
            parsed_index_data=parsed_index_data,
            top_k=top_k,
            k_values=k_values,
        )
        lightweight_slices = build_lightweight_slices(
            rows=rows["rows"],
            label_analysis=label_analysis,
            top_k=top_k,
        )
        group_report = {
            "group_index": group_index,
            "config_key": group["config_key"],
            "config": config,
            "report_config_matches_trace": config.get(
                "report_config_matches_trace"
            ),
            "query_accounting": {
                **core["query_accounting"],
                "dataset_queries_total": len(dataset["queries"]),
                "trace_rows_total": len(group["rows"]),
                "orphan_trace_rows": rows["orphan_trace_rows"],
                "missing_trace_query_ids": sorted(
                    query_id
                    for query_id in query_by_id
                    if query_id not in trace_query_ids
                ),
                "judgment_counts": {
                    "qualified": label_analysis["qualified_judgments"],
                    "orphan": label_analysis["orphan_judgments"],
                },
            },
            "metrics": core["metrics"],
            "query_outcome_matrix": core["query_outcome_matrix"],
            "supporting_diagnostics": core["supporting_diagnostics"],
            "label_coverage": core["label_coverage"],
            "project_gate": core["project_gate"],
            "bootstrap": core["bootstrap"],
            "project_slices": project_slices,
            "lightweight_slices": lightweight_slices,
            "cases": core["cases"],
            "data_quality": {
                "trace_field_missing": rows["trace_field_missing"],
                "candidate_field_issues": rows["candidate_field_issues"],
                "diagnostics_returned_mismatch_query_ids": rows[
                    "diagnostics_returned_mismatch_query_ids"
                ],
                "orphan_trace_rows": rows["orphan_trace_rows"],
                "blocks_cache": {
                    "blocks_dir": parsed_index_data["blocks_dir"],
                    "exists": parsed_index_data["exists"],
                    "documents_loaded": parsed_index_data["documents_loaded"],
                    "documents_missing": parsed_index_data["documents_missing"],
                    "load_errors": parsed_index_data["load_errors"],
                },
            },
            "unsupported_metrics": list(UNSUPPORTED_METRICS),
        }
        config_groups.append(group_report)
        if config.get("missing_fields"):
            config_consistency_notes.append(
                f"config group {group_index}: missing config fields {config['missing_fields']}"
            )
        if config.get("report_config_matches_trace") is False:
            config_consistency_notes.append(
                f"config group {group_index}: trace retrieval_config_hash={config.get('retrieval_config_hash')} "
                f"does not match report retrieval_config_hash={report_config.get('retrieval_config_hash')}; "
                "report config was not used to fill missing fields"
            )

    quality_conclusion_allowed = (
        data_source != "pilot"
        and manifest.get("label_provenance") != "synthetic_generator"
        and "synthetic_generator" not in label_analysis["label_source_values"]
        and len(config_groups) == 1
    )
    quality_scope_note = (
        "pilot/合成自动金标：只作脚本/字段回归演练，不代表线上发生率、真实检索质量或历史基线。"
        if not quality_conclusion_allowed
        else (
            "离线只读报告：比例仅为观察值，不自动声称统计显著或可泛化；需结合复核覆盖与项目数门槛。"
        )
    )

    all_orphan_trace_qids = sorted(
        {
            row_id
            for group in config_groups
            for row_id in group["data_quality"]["orphan_trace_rows"]
        }
    )
    missing_trace_qids = sorted(
        query_id
        for query_id in query_by_id
        if query_id not in trace_query_ids
    )
    overview = {
        "dataset_queries_total": len(dataset["queries"]),
        "excluded_submission_count": label_analysis["query_status_counts"].get(
            "excluded_submission", 0
        ),
        "excluded_submission_query_ids": label_analysis["query_status_ids"].get(
            "excluded_submission", []
        ),
        "retrieval_queries_traced_total": sum(
            group["query_accounting"]["retrieval_queries_traced"]
            for group in config_groups
        ),
        "missing_trace_query_count": len(missing_trace_qids),
        "missing_trace_query_ids": missing_trace_qids,
        "orphan_trace_query_count": len(all_orphan_trace_qids),
        "orphan_trace_query_ids": all_orphan_trace_qids,
        "config_group_count": len(config_groups),
    }

    report: dict[str, Any] = {
        "report_schema_version": REPORTER_VERSION,
        "report_type": "p2_retrieval_quality_monitoring",
        "generated_at": utc_now(),
        "data_source": data_source,
        "data_source_option": data_source_option,
        "quality_conclusion_allowed": quality_conclusion_allowed,
        "quality_scope_note": quality_scope_note,
        "owner": owner,
        "dataset": dataset_meta,
        "window": window_meta,
        "observation_window": {
            "window_id": window_meta["window_id"],
            "window_start": window_meta["window_start"],
            "window_end": window_meta["window_end"],
            "note": window_meta["note"],
        },
        "overview": overview,
        "inputs": input_files,
        "policy": policy,
        "label_status": {
            "manifest_label_provenance": manifest.get("label_provenance"),
            "label_source_values": label_analysis["label_source_values"],
            "judgment_label_source_counts": label_analysis[
                "judgment_label_source_counts"
            ],
            "pool_query_label_source_counts": label_analysis[
                "pool_query_label_source_counts"
            ],
            "label_sources_summary": label_analysis["label_source_summary"],
            "judgment_status_counts": label_analysis["judgment_status_counts"],
            "qualified_judgments": label_analysis["qualified_judgments"],
            "orphan_judgments": label_analysis["orphan_judgments"],
            "excluded_judgment_reasons": label_analysis[
                "excluded_judgment_reasons"
            ],
            "query_status_counts": label_analysis["query_status_counts"],
            "query_status_query_ids": label_analysis["query_status_ids"],
            "raw_pool_status_counts": label_analysis["raw_pool_status_counts"],
            "unknown_pool_status_values": label_analysis[
                "unknown_pool_status_values"
            ],
            "unknown_judgment_status_values": label_analysis[
                "unknown_judgment_status_values"
            ],
            "unknown_label_source_values": label_analysis[
                "unknown_label_source_values"
            ],
            "missing_fields": label_analysis["missing_fields"],
            "status_rules": {
                "confirmed_no_evidence": "pool_status=no_relevant_evidence_in_pool 且材料池/冻结时间/复核人字段齐全且无 qualified positive group",
                "confirmed_positive_evidence": "至少一个 adjudicated、label_source 受控、spans 合法的 grade>=2 证据组",
                "excluded_from_formal_denominator": "submission、missing_trace、pending_review、draft、uncertain、invalid/missing fields、label_conflict、unknown pool status",
            },
        },
        "mixed_config_groups": len(config_groups) > 1,
        "aggregate_merged_across_configs": False,
        "config_groups": config_groups,
        "config": config_groups[0]["config"] if len(config_groups) == 1 else {
            "mixed": True,
            "config_group_count": len(config_groups),
            "note": "检测到多个配置组；未跨配置合并比例，请按 config_groups 分别查看。",
        },
        "unsupported_metrics": list(UNSUPPORTED_METRICS),
        "consistency_notes": sorted(set(config_consistency_notes)),
        "limitations": [
            *(
                [
                    "当前数据来自 pilot/合成自动金标：仅验证脚本、字段与回归案例，不能生成线上发生率或真实质量结论。"
                ]
                if data_source == "pilot"
                or manifest.get("label_provenance") == "synthetic_generator"
                else []
            ),
            "不调用远程 Provider、不读取/写入生产数据库、不落库生产 trace、不改变检索排序/阈值/过滤/默认配置。",
            "聚合输出只包含内部 ID、页/块定位、分数与计数；不输出 query 原文、候选 passage、quote 或敏感信息。",
            "CIT-2、已接受引用跨项目、复核状态流转与业务归因当前离线 trace/数据集字段不支持，单列在 unsupported_metrics。",
            "项目级 bootstrap 复用的是 retrieval_metrics.bootstrap_project_ci 的现有 headline 指标目标（MRR/recall/ndcg 等），不含 NE/DUP 等全部监控指标；2 项目仅为程序可计算，不是稳定推断。",
        ],
    }
    if len(config_groups) == 1:
        single = config_groups[0]
        for key in (
            "query_accounting",
            "metrics",
            "query_outcome_matrix",
            "supporting_diagnostics",
            "label_coverage",
            "project_gate",
            "bootstrap",
            "project_slices",
            "lightweight_slices",
            "cases",
            "data_quality",
        ):
            report[key] = single[key]
    else:
        report["config_group_summaries"] = [
            {
                "group_index": group["group_index"],
                "config": group["config"],
                "query_accounting": group["query_accounting"],
                "project_gate": group["project_gate"],
                "bootstrap": group["bootstrap"],
            }
            for group in config_groups
        ]
    return report


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def _context_line(context: dict[str, Any]) -> str:
    return (
        f"dataset=`{context.get('dataset_id')}`；window=`{context.get('window_id')}`；"
        f"config_hash=`{context.get('retrieval_config_hash')}`；"
        f"policy_hash=`{context.get('retrieval_policy_hash')}`；"
        f"label_source=`{context.get('label_source')}`"
    )


def _render_stat_lines(metric: dict[str, Any], *, indent: str = "") -> list[str]:
    lines: list[str] = []
    prefix = indent
    lines.append(
        f"{prefix}- **{metric['metric_id']} {metric.get('label', '')}**"
    )
    context = metric.get("context") or {}
    lines.append(f"{prefix}  - 上下文：{_context_line(context)}")
    lines.append(
        f"{prefix}  - 分子/分母：`{metric['numerator']}/{metric['denominator']}`"
        f"（{metric.get('denominator_definition', '')}）"
    )
    if metric.get("status") == "observed" and metric.get("value") is not None:
        if metric.get("statistic_type") == "proportion":
            percent = f"{metric['value'] * 100:.2f}%"
            lines.append(
                f"{prefix}  - 展示：`{metric['numerator']}/{metric['denominator']} = {metric['value']} ({percent})`"
                f"；{metric.get('conclusion', '')}"
            )
        else:
            lines.append(
                f"{prefix}  - 展示：`{metric.get('display')}`；{metric.get('conclusion', '')}"
            )
    elif metric.get("status") == "not_applicable":
        lines.append(
            f"{prefix}  - 展示：`N/A`（空分母 {metric['numerator']}/{metric['denominator']}，不作比例/均值结论）"
        )
    else:
        reason = metric.get("suppression_reason") or "样本不足"
        lines.append(
            f"{prefix}  - 展示：仅计数 `{metric['numerator']}/{metric['denominator']}`"
            f"（{reason}；不作比例/均值结论）"
        )
    coverage = metric.get("coverage")
    if isinstance(coverage, dict):
        lines.append(
            f"{prefix}  - 覆盖率：`{coverage.get('numerator')}/{coverage.get('denominator')}`"
            f"（{coverage.get('value')}；{coverage.get('note') or coverage.get('definition', '')}）"
        )
    for note in metric.get("notes", []):
        lines.append(f"{prefix}  - 备注：{note}")
    return lines


def _render_bucket_table(
    buckets: dict[str, dict[str, Any]], *, label_header: str = "桶"
) -> list[str]:
    lines = [
        f"| {label_header} | 计数 | query IDs |",
        "|---|---:|---|",
    ]
    for key, value in buckets.items():
        ids = ", ".join(value.get("query_ids", [])) or "-"
        lines.append(f"| {key} | {value.get('count', 0)} | {ids} |")
    return lines


def _render_group_markdown(group: dict[str, Any], *, heading_level: int = 2) -> list[str]:
    h = "#" * heading_level
    h2 = "#" * min(heading_level + 1, 6)
    h3 = "#" * min(heading_level + 2, 6)
    lines: list[str] = []
    config = group["config"]
    account = group["query_accounting"]
    metrics = group["metrics"]
    lines.append(f"{h} 配置组 {group['group_index']}：`{config.get('retrieval_config_hash')}`")
    lines.append("")
    lines.append(
        f"- 检索器/配置版本：`{config.get('retriever_name')}` / `{config.get('config_version')}`"
    )
    lines.append(
        f"- retrieval_config_hash：`{config.get('retrieval_config_hash')}`；"
        f"retrieval_policy_hash：`{config.get('retrieval_policy_hash')}`；"
        f"implementation_sha256：`{config.get('implementation_sha256')}`"
    )
    lines.append(
        f"- top_k：`{config.get('top_k')}`；min_score：`{config.get('min_score')}`；"
        f"facts_summary：`{config.get('facts_summary')}`"
    )
    lines.append(
        f"- 配置字段来源：`{json.dumps(config.get('field_sources', {}), ensure_ascii=False)}`；"
        f"缺失字段：`{config.get('missing_fields', [])}`；"
        f"与 --report 配置匹配：`{config.get('report_config_matches_trace')}`"
    )
    lines.append("")
    lines.append(f"{h2} 1. 数据量与复核覆盖")
    lines.append("")
    lines.append(
        f"- 检索请求（非 submission，含 trace）：{account['retrieval_queries_traced']}；"
        f"submission 排除：{account['excluded_submission_count']}（{', '.join(account['excluded_submission_query_ids']) or '-'}）"
    )
    lines.append(
        f"- 缺失候选字段的 query：{len(account['candidate_data_missing_query_ids'])}"
        f"（{', '.join(account['candidate_data_missing_query_ids']) or '-'}）"
    )
    status_counts = account["query_status_counts"]
    lines.append(
        "- query 标签状态计数："
        + "；".join(f"`{key}`={value}" for key, value in status_counts.items())
    )
    lines.append(
        f"- 正式分母：Q_noev={metrics['ne']['Q_noev']}；Q_pos={metrics['pe']['Q_pos']}；"
        f"Q_dec={metrics['pe']['Q_dec']}；G_dec={metrics['pe']['G_dec']}；"
        f"G_joint={metrics['joint']['G_joint']}；候选数 C_ret={metrics['dup']['C_ret']}"
    )
    coverage = group["label_coverage"]
    q_cov = coverage["query_label_coverage"]
    c_cov = coverage["candidate_judged_coverage"]
    lines.append(
        f"- 标签覆盖率：query `{q_cov['numerator']}/{q_cov['denominator']}`"
        f"（{q_cov['value']}，阈值 {coverage['threshold']}，足够={coverage['coverage_sufficient']}）；"
        f"候选 `{c_cov['numerator']}/{c_cov['denominator']}`（{c_cov['value']}）"
    )
    lines.append("")
    matrix = group["query_outcome_matrix"]
    lines.append("| 分类 | 返回≥1 候选 | 0 候选 | 说明 |")
    lines.append("|---|---:|---:|---|")
    lines.append(
        f"| 已确认无相关证据（Q_noev） | {matrix['confirmed_no_evidence']['returned_ge1_count']} | "
        f"{matrix['confirmed_no_evidence']['zero_candidate_count']} | A 类误召回 vs B 类空结果，分开计数 |"
    )
    lines.append(
        f"| 已确认有正证据（Q_pos） | {matrix['confirmed_positive_evidence']['returned_ge1_count']} | "
        f"{matrix['confirmed_positive_evidence']['zero_candidate_count']} | C 类进入 Top-K vs D 类漏召回 |"
    )
    lines.append(
        f"| 未复核/其他 | {matrix['unreviewed_or_other']['returned_ge1_count']} | "
        f"{matrix['unreviewed_or_other']['zero_candidate_count']} | 待审，仅计数/案例 |"
    )
    lines.append("")

    lines.append(f"{h2} 2. 核心指标")
    lines.append("")
    lines.append(f"{h3} 2.1 无证据 query：NE-1 / NE-2")
    lines.append("")
    ne = metrics["ne"]
    lines.extend(_render_stat_lines(ne["NE-1"]))
    lines.append(
        f"  - A 类（返回≥1 候选）：{ne['NE-1']['returned_query_count']}；"
        f"B 类（0 候选）：{ne['NE-1']['zero_candidate_query_count']}；"
        f"返回候选 query IDs：{', '.join(ne['NE-1']['returned_query_ids']) or '-'}"
    )
    lines.append("")
    ne2 = ne["NE-2"]
    lines.append("NE-2 无证据候选数与候选分布：")
    lines.append("")
    lines.extend(_render_stat_lines(ne2["average_candidate_count"]))
    lines.append("")
    lines.append("无证据 query 候选数分布（0/1/2–5/≥6）：")
    lines.append("")
    lines.extend(_render_bucket_table(ne2["candidate_distribution"], label_header="候选数桶"))
    lines.append("")
    lines.extend(_render_stat_lines(ne2["unrelated_candidate_rate"]))
    lines.append(
        f"  - judged coverage：`{ne2['judged_coverage']['numerator']}/{ne2['judged_coverage']['denominator']}`"
        f"（{ne2['judged_coverage']['value']}）；judged_false={ne2['judged_false_count']}，"
        f"judged_candidates={ne2['judged_candidate_count']}，无证据返回总数={ne2['candidate_count_total']}"
    )
    lines.append("")

    lines.append(f"{h3} 2.2 正证据：PE-1 / PE-2 / PE-3")
    lines.append("")
    pe = metrics["pe"]
    lines.extend(_render_stat_lines(pe["PE-1"]["group_level"]))
    lines.append(
        f"  - 组级命中：{pe['PE-1']['group_level']['hit_group_count']}/"
        f"{pe['PE-1']['group_level']['total_group_count']}"
    )
    lines.append("")
    lines.extend(_render_stat_lines(pe["PE-1"]["query_level"]))
    lines.append(
        f"  - query 级命中：{pe['PE-1']['query_level']['hit_query_count']}/"
        f"{pe['PE-1']['query_level']['denominator']}"
    )
    lines.append("")
    lines.append("PE-2 排名桶（query 级 min rank(g)）：")
    lines.append("")
    lines.extend(_render_bucket_table(pe["PE-2"]["query_buckets"], label_header="排名桶"))
    lines.append("")
    lines.append("PE-2 排名桶（组级决定性组）：")
    lines.append("")
    lines.extend(_render_bucket_table(pe["PE-2"]["group_buckets"], label_header="排名桶"))
    lines.append("")
    lines.extend(_render_stat_lines(pe["PE-2"]["top1_hit_rate"]))
    lines.append(
        f"  - 低排名 query 数（rank 2..k）：{pe['PE-2']['low_rank_query_count']}"
        f"（{', '.join(pe['PE-2']['low_rank_query_ids']) or '-'}）；"
        f"近阈值 rank=k query：{pe['PE-2']['near_threshold_rank_eq_k_count']}"
        f"（{', '.join(pe['PE-2']['near_threshold_rank_eq_k_query_ids']) or '-'}）"
    )
    median = pe["PE-2"]["median_rank"]
    lines.append(
        f"  - 中位排名：value=`{median['value']}`（分母 Q_dec={median['denominator']}，"
        f"命中 query={median['hit_query_count']}，状态={median['status']}）"
    )
    lines.append("")
    lines.extend(_render_stat_lines(pe["PE-3"]["missed"]))
    lines.append(
        f"  - 未命中 query：{', '.join(pe['PE-3']['missed']['missed_query_ids']) or '-'}"
    )
    lines.append("")
    lines.extend(_render_stat_lines(pe["PE-3"]["wrong_block_only_gold_doc"]))
    lines.append(
        f"  - 仅错块 query：{', '.join(pe['PE-3']['wrong_block_only_gold_doc']['query_ids']) or '-'}"
    )
    lines.append("")
    lines.extend(_render_stat_lines(pe["PE-3"]["document_hit_without_evidence_block"]))
    lines.append(
        f"  - 文档命中但证据块未命中 query："
        f"{', '.join(pe['PE-3']['document_hit_without_evidence_block']['query_ids']) or '-'}"
    )
    doc_exp = pe["PE-3"]["document_level_explanation"]
    lines.append(
        f"  - 文档级解释（{doc_exp.get('note')}）：document_recall={doc_exp.get('document_recall')}，"
        f"document_success={doc_exp.get('document_success')}，"
        f"evidence_recall={doc_exp.get('evidence_recall')}"
    )
    lines.append("")

    lines.append(f"{h3} 2.3 重复候选 DUP-1")
    lines.append("")
    dup = metrics["dup"]
    lines.extend(_render_stat_lines(dup["candidate_weighted"]))
    lines.append(
        f"  - 逐 query 宏平均：value=`{dup['macro_average']['value']}`"
        f"（query_count={dup['macro_average']['query_count']}，状态={dup['macro_average']['status']}）；"
        f"最大值 query_id=`{dup['max_query_ratio']['query_id']}`，value=`{dup['max_query_ratio']['value']}`"
    )
    lines.append(
        "  - 逐 query 重复候选数分布（0/1/2–5/≥6）："
        + "；".join(
            f"`{key}`={value['count']}"
            for key, value in dup["query_duplicate_buckets"].items()
        )
    )
    lines.extend(_render_stat_lines(dup["overlap_window"]))
    lines.append("")

    lines.append(f"{h3} 2.4 联合证据 JOINT-1")
    lines.append("")
    joint = metrics["joint"]
    if joint["G_joint"] == 0:
        lines.append("- G_joint=0：无已复核联合正证据组，JOINT-1 为 N/A。")
    else:
        lines.extend(_render_stat_lines(joint["JOINT-1"]))
        lines.append(
            f"  - 完整={joint['JOINT-1']['complete_group_count']}；"
            f"部分={joint['JOINT-1']['partial_group_count']}（{', '.join(joint['JOINT-1']['partial_group_ids']) or '-'}）；"
            f"缺失={joint['JOINT-1']['missing_group_count']}（{', '.join(joint['JOINT-1']['missing_group_ids']) or '-'}）；"
            f"query 级全组完整={joint['query_level']['all_joint_groups_complete_query_count']}"
        )
        for relation, breakdown in joint["relation_type_breakdown"].items():
            lines.append(
                f"  - relation_type=`{relation}`：total={breakdown['total']}，"
                f"complete={breakdown['complete']}，partial={breakdown['partial']}，missing={breakdown['missing']}"
            )
    lines.append("")

    lines.append(f"{h3} 2.5 引用回查 CIT-1 / CIT-2")
    lines.append("")
    cit = metrics["cit"]
    lines.extend(_render_stat_lines(cit["CIT-1"]))
    lines.append(
        f"  - 绝对失败数={cit['CIT-1']['failed_candidate_count']}；grounded={cit['CIT-1']['grounded_candidate_count']}；"
        f"unverifiable（缺解析块缓存）={cit['CIT-1']['unverifiable_missing_parsed_document_count']}；"
        f"缺定位字段={cit['CIT-1']['missing_locator_fields_count']}"
    )
    lines.append(
        f"  - 兼容现有 evaluator citation_grounding_rate（逐 query 宏平均）："
        f"`{cit['CIT-1']['evaluator_citation_grounding_rate_macro']}`；"
        f"pooled grounded/returned=`{cit['CIT-1']['evaluator_pooled_grounded']}/"
        f"{cit['CIT-1']['evaluator_pooled_returned']}`"
    )
    lines.append(
        f"  - 解析文档缓存覆盖率：{cit['parsed_document_coverage']['numerator']}/"
        f"{cit['parsed_document_coverage']['denominator']}；"
        f"缺失文档：{', '.join(cit['missing_parsed_document_ids']) or '-'}"
    )
    lines.append("- **CIT-2 模型引用回查失败**：不支持（当前离线 trace 无结构化引用拒绝事件字段，见未支持指标）。")
    lines.append("")

    lines.append(f"{h3} 2.6 跨项目候选 ISO-1")
    lines.append("")
    iso = metrics["iso"]
    iso_metric = iso["ISO-1"]
    lines.append(
        f"- **ISO-1 跨项目候选数（0 容忍）**：`{iso_metric['value']}`"
        f"（事件状态：`{iso_metric['isolation_event_status']}`）；"
        f"unmapped 候选={iso_metric['unmapped_document_candidate_count']}；"
        f"缺 query project={iso_metric['missing_query_project_candidate_count']}；"
        f"可判定项目归属覆盖={iso_metric['coverage']['numerator']}/{iso_metric['coverage']['denominator']}"
    )
    lines.append(f"  - 上下文：{_context_line(iso_metric['context'])}")
    lines.extend(_render_stat_lines(iso["ISO-1-rate"]))
    lines.append(
        "- 已接受引用中的跨项目数：不支持（离线 trace 无 MatchRow/引用记录）。"
    )
    lines.append("")

    lines.append(f"{h3} 2.7 支撑性诊断（计数）")
    lines.append("")
    diag = group["supporting_diagnostics"]
    lines.append(
        f"- 平均/零候选：C_ret={diag['C_ret']}；0 候选 query={diag['zero_candidate_query_count']}"
        f"（{', '.join(diag['zero_candidate_query_ids']) or '-'}）"
    )
    dist = diag["candidate_count_distribution"]
    lines.append(
        "- 候选数分布（0/1/2–5/≥6）："
        + "；".join(f"`{key}`={value['count']}" for key, value in dist.items())
    )
    lines.append(
        f"- returned=top_k query 数={diag['returned_eq_top_k_query_count']}；"
        f"truncated_by_top_k>0 query 数={diag['truncated_by_top_k_query_count']}"
        f"（{', '.join(diag['truncated_by_top_k_query_ids']) or '-'}）"
    )
    lines.append(
        f"- 延迟 ms：p50={diag['latency_ms']['p50']}，p95={diag['latency_ms']['p95']}，"
        f"缺失={diag['latency_ms']['missing_query_count']}；"
        f"request features="
        f"strong_terms 空={diag['request_features']['strong_terms']['empty_count']}，"
        f"缺失={diag['request_features']['strong_terms']['missing_count']}"
    )
    if diag["diagnostics_returned_mismatch_query_ids"]:
        lines.append(
            "- 诊断 returned 与候选列表长度不一致 query："
            + ", ".join(diag["diagnostics_returned_mismatch_query_ids"])
        )
    lines.append("")
    lines.append("过滤漏斗与策略触发量（缺失字段不静默补 0）：")
    lines.append("")
    lines.append("| 诊断字段 | 合计 | 有值 query 数 | 缺失 query 数 | 说明 |")
    lines.append("|---|---:|---:|---:|---|")
    for key, field in diag["filter_fields"].items():
        total = field["total"]
        note = "partial" if field.get("partial") else ("missing_all" if total is None else "")
        lines.append(
            f"| {key} | {total} | {field['present_query_count']} | "
            f"{field['missing_query_count']} | {note} |"
        )
    lines.append("")
    features = diag["request_features"]
    lines.append(
        f"- allowed_material_types 直方图：`{json.dumps(features['allowed_material_types_histogram'], ensure_ascii=False)}`"
    )
    lines.append(
        f"- policy/request 取值：`{json.dumps(features['policy_values'], ensure_ascii=False)}`"
    )
    lines.append("")

    lines.append(f"{h3} 2.8 未支持指标")
    lines.append("")
    lines.append("| 指标 | 状态 | 原因 |")
    lines.append("|---|---|---|")
    for item in group["unsupported_metrics"]:
        lines.append(
            f"| {item['metric_id']} {item['label']} | `{item['status']}` | {item['reason']} |"
        )
    lines.append("")

    lines.append(f"{h2} 3. 归因分布")
    lines.append("")
    trigger_counts: Counter[str] = Counter()
    signal_counts: Counter[str] = Counter()
    for case in group["cases"]:
        for trigger in case.get("triggers", []):
            trigger_counts[trigger] += 1
        for code in case.get("signal_codes", []):
            signal_counts[code] += 1
    lines.append(
        "- 正式业务归因需复核记录 `attribution_primary/secondary`；当前未提供复核记录，以下仅汇总自动触发/信号计数，不替代业务归因。"
    )
    if trigger_counts:
        lines.append(
            "- 触发项计数："
            + "；".join(f"`{key}`={value}" for key, value in sorted(trigger_counts.items()))
        )
    else:
        lines.append("- 触发项计数：无")
    if signal_counts:
        lines.append(
            "- 诊断信号提示计数："
            + "；".join(f"`{key}`={value}" for key, value in sorted(signal_counts.items()))
        )
    else:
        lines.append("- 诊断信号提示计数：无")
    lines.append("")

    lines.append(f"{h2} 4. 分片")
    lines.append("")
    lines.append(f"{h3} 4.1 项目切片")
    lines.append("")
    gate = group["project_gate"]
    lines.append(
        f"- 项目数：{gate['n_projects']}；项目门槛状态：`{gate['status']}`；"
        f"项目比例范围：`{gate['project_ratio_scope']}`；"
        f"每项目已复核 query 数：`{json.dumps(gate['per_project_reviewed_query_counts'], ensure_ascii=False)}`"
    )
    lines.append(f"- 规则：{gate['note']}")
    lines.append("")
    lines.append(
        "| 项目 | query | Q_noev | Q_pos | 候选 | 0 候选 | NE-1 返回 | PE-3 未命中 | DUP-1 计数/分母 | CIT-1 失败/分母 | ISO-1 跨项目 |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for project_id, project_slice in group["project_slices"].items():
        p_metrics = project_slice["metrics"]
        p_account = project_slice["query_accounting"]
        lines.append(
            f"| {project_id} | {p_account['retrieval_queries_traced']} | "
            f"{p_metrics['NE-1']['denominator']} | {p_metrics['PE-3']['missed']['denominator']} | "
            f"{p_metrics['DUP-1']['denominator']} | "
            f"{project_slice['supporting_counts']['zero_candidate_query_count']} | "
            f"{p_metrics['NE-1']['numerator']}/{p_metrics['NE-1']['denominator']} | "
            f"{p_metrics['PE-3']['missed']['numerator']}/{p_metrics['PE-3']['missed']['denominator']} | "
            f"{p_metrics['DUP-1']['numerator']}/{p_metrics['DUP-1']['denominator']} | "
            f"{p_metrics['CIT-1']['numerator']}/{p_metrics['CIT-1']['denominator']} | "
            f"{p_metrics['ISO-1']['value']} |"
        )
    lines.append("")
    for project_id, project_slice in group["project_slices"].items():
        lines.append(f"- 项目 `{project_id}` 逐项指标展示：")
        for key in ("NE-1", "PE-3", "DUP-1", "CIT-1", "ISO-1"):
            item = project_slice["metrics"][key]
            if key == "PE-3":
                item = item["missed"]
            if key == "ISO-1":
                lines.append(
                    f"  - ISO-1 跨项目候选数=`{item['value']}`（绝对数；{item['isolation_event_status']}）"
                )
                continue
            lines.append(
                f"  - {key} `{item['numerator'] if 'numerator' in item else '-'}`/"
                f"`{item['denominator']}` 状态=`{item['status']}` 展示=`{item.get('display')}`"
            )
    lines.append("")
    lines.append(f"{h3} 4.2 其他切片（轻量计数）")
    lines.append("")
    for dimension, buckets in group["lightweight_slices"].items():
        lines.append(f"- `{dimension}`：")
        for key, value in buckets.items():
            lines.append(
                f"  - `{key}`：queries={value['query_count']}，Q_noev={value['Q_noev']}，"
                f"Q_pos={value['Q_pos']}，C_ret={value['C_ret']}，"
                f"NE-1 返回={value['NE-1_returned_query_count']}，"
                f"PE-1 决定性组命中={value['PE-1_decisive_hit_group_count']}/{value['PE-1_decisive_group_total']}，"
                f"PE-3 未命中={value['PE-3_missed_positive_query_count']}"
            )
    lines.append("- 按解析质量类别切片：未支持（见未支持指标）。")
    lines.append("")
    bootstrap = group["bootstrap"]
    assessment = bootstrap["assessment"]
    lines.append(f"{h3} 4.3 项目级 Bootstrap 辅助结果")
    lines.append("")
    lines.append(
        f"- 状态=`{assessment['status']}`；可靠性=`{assessment['reliability']}`；"
        f"exploratory_only=`{assessment['exploratory_only']}`；"
        f"n_projects={bootstrap.get('n_projects')}；n_boot={bootstrap.get('n_boot')}"
    )
    lines.append(f"- 说明：{assessment['note']}")
    if bootstrap.get("intervals") and assessment["status"] in (
        "computable_but_not_reliable",
        "exploratory_auxiliary",
    ):
        for metric_name, interval in bootstrap["intervals"].items():
            lines.append(
                f"  - {metric_name}: [{interval['low']}, {interval['high']}]"
                f"（{assessment['note']}）"
            )
    else:
        lines.append("- 不展示可供推断的区间（不可计算/样本不足/非探索性门槛）。")
    lines.append("")

    lines.append(f"{h2} 5. 高影响案例清单（不含原文）")
    lines.append("")
    cases = group["cases"]
    if not cases:
        lines.append("- 本配置组无触发案例。")
    else:
        lines.append(
            "| case_id | 优先级 | 触发项 | 项目 | query_status | 返回数 | 候选定位/排名摘要 | 归因 | 下一步 |"
        )
        lines.append("|---|---|---|---|---|---:|---|---|---|")
        for case in cases[:50]:
            candidate_bits = []
            for candidate in case.get("candidates", [])[:4]:
                blocks = ",".join(candidate.get("block_ids") or []) or "-"
                candidate_bits.append(
                    f"#{candidate.get('rank')}:{candidate.get('document_id')}@p{candidate.get('page_number')}[{blocks}]"
                )
            lines.append(
                f"| {case['case_id']} | {case['priority']} | "
                f"{', '.join(case['triggers'])} | {case.get('project_id')} | "
                f"{case.get('query_status')} | "
                f"{case.get('diagnostics_summary', {}).get('returned', '-')} | "
                f"{' ; '.join(candidate_bits) or '-'} | "
                f"待业务复核（信号：{', '.join(case.get('signal_codes', [])) or '-'}） | "
                f"{case.get('next_step')} |"
            )
        if len(cases) > 50:
            lines.append(f"- 仅展示前 50 条，共 {len(cases)} 条；完整字段见 JSON。")
    lines.append("")

    lines.append(f"{h2} 6. 结论边界与后续动作")
    lines.append("")
    lines.append(
        f"- quality_conclusion_allowed=`{group.get('quality_conclusion_allowed', False)}`："
        "本报告不自动修改排序/阈值/过滤/默认配置，也不发起网络请求或访问数据库。"
    )
    lines.append(
        "- 样本不足指标（分母<阈值）只保留计数、排名桶和案例；达到阈值也只展示观察比例，不自动声称显著或可泛化。"
    )
    lines.append(
        "- 待补字段/待复核：CIT-2 结构化引用拒绝事件、已接受引用跨项目核对、复核状态与业务归因记录、解析质量切片。"
    )
    lines.append(
        "- 项目/材料类型/解析质量等小样本切片仅作计数与案例，不跨切片排名。"
    )
    lines.append("")

    lines.append(f"{h2} 7. 数据质量与输入")
    lines.append("")
    dq = group["data_quality"]
    lines.append(f"- trace 缺失字段计数：`{json.dumps(dq['trace_field_missing'], ensure_ascii=False)}`")
    lines.append(f"- 候选字段问题计数：`{json.dumps(dq['candidate_field_issues'], ensure_ascii=False)}`")
    lines.append(
        f"- trace 缺失 query（数据集内无 trace）：{', '.join(account['missing_trace_query_ids']) or '-'}；"
        f"orphan trace rows：{', '.join(account['orphan_trace_rows']) or '-'}"
    )
    blocks = dq["blocks_cache"]
    lines.append(
        f"- 解析块缓存：exists={blocks['exists']}，已加载={len(blocks['documents_loaded'])}，"
        f"缺失={', '.join(blocks['documents_missing']) or '-'}，加载错误={blocks['load_errors']}"
    )
    lines.append("")
    return lines


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# P2 检索质量窗口报告：{report['window']['window_id']}")
    lines.append("")
    source_display = {
        "pilot": "pilot（单项目合成/自动金标）",
        "offline_replay": "offline_replay（离线重放）",
        "production": "production（只读离线导出）",
    }.get(report["data_source"], report["data_source"])
    lines.append(f"- 数据来源：**{source_display}**（`{report['data_source']}`）")
    lines.append(
        f"- 数据集与版本：`{report['dataset']['dataset_id']}`；"
        f"version=`{report['dataset']['dataset_version']}`；"
        f"status=`{report['dataset']['status']}`；"
        f"label_provenance=`{report['dataset']['label_provenance']}`"
    )
    lines.append(
        f"- 窗口：`{report['window']['window_id']}`；"
        f"start=`{report['window']['window_start']}`；end=`{report['window']['window_end']}`；"
        f"{report['window']['note']}"
    )
    lines.append(
        f"- 代码版本/提交：`{report['dataset']['source_revision']}`；"
        f"报告生成时间：`{report['generated_at']}`；负责人：`{report['owner']}`"
    )
    lines.append(
        f"- 标签来源：`{', '.join(report['label_status']['label_source_values']) or 'none'}`；"
        f"manifest label_provenance=`{report['label_status']['manifest_label_provenance']}`"
    )
    if not report["quality_conclusion_allowed"]:
        lines.append(f"> **重要边界**：{report['quality_scope_note']}")
    lines.append(
        "> 统计展示规则：具体指标已复核分母 < "
        f"{report['policy']['min_reviewed_denominator']} 时只报计数/排名桶/案例，不作比例或显著性结论；"
        "达到门槛也只报告观察比例，不自动声称统计显著或可泛化。"
    )
    lines.append(
        "> 脱敏：输出只含内部 ID、页/块定位、分数与计数，不含 query 原文、候选原文、quote 或敏感信息；"
        "仅本地 P2 内部只读使用。"
    )
    lines.append("")
    lines.append("## 0. 配置与纳入/排除")
    lines.append("")
    if report.get("mixed_config_groups"):
        lines.append(
            f"- **检测到混合配置组（{len(report['config_groups'])} 组）**："
            "`aggregate_merged_across_configs=false`，未跨配置合并比例；以下按配置组分别展示。"
        )
    else:
        config = report["config"]
        lines.append(
            f"- config_version=`{config.get('config_version')}`；"
            f"retrieval_config_hash=`{config.get('retrieval_config_hash')}`；"
            f"retrieval_policy_hash=`{config.get('retrieval_policy_hash')}`；"
            f"implementation_sha256=`{config.get('implementation_sha256')}`"
        )
        lines.append(
            f"- retriever_name=`{config.get('retriever_name')}`；"
            f"top_k=`{config.get('top_k')}`；min_score=`{config.get('min_score')}`；"
            f"facts_summary=`{config.get('facts_summary')}`；"
            f"missing_fields=`{config.get('missing_fields')}`"
        )
    if report.get("consistency_notes"):
        lines.append("- 一致性提示：" + "；".join(report["consistency_notes"]))
    lines.append("")
    lines.append("## 1. 数据集与复核覆盖（全局）")
    lines.append("")
    label = report["label_status"]
    overview = report.get("overview", {})
    lines.append(
        f"- 数据集 query 总数：{overview.get('dataset_queries_total')}；"
        f"非 submission 且含 trace：{overview.get('retrieval_queries_traced_total')}；"
        f"submission 排除：{overview.get('excluded_submission_count')}；"
        f"缺失 trace：{overview.get('missing_trace_query_count')}"
        f"（{', '.join(overview.get('missing_trace_query_ids', [])) or '-'}）；"
        f"orphan trace rows：{overview.get('orphan_trace_query_count')}"
        f"（{', '.join(overview.get('orphan_trace_query_ids', [])) or '-'}）"
    )
    lines.append(
        f"- 配置分组数：{overview.get('config_group_count')}；"
        f"混合配置={report.get('mixed_config_groups')}；"
        f"aggregate_merged_across_configs={report.get('aggregate_merged_across_configs')}"
    )
    lines.append(
        f"- 标签来源：judgments=`{json.dumps(label['judgment_label_source_counts'], ensure_ascii=False)}`，"
        f"pool queries=`{json.dumps(label.get('pool_query_label_source_counts', {}), ensure_ascii=False)}`；"
        f"合格 judgments={label['qualified_judgments']}；orphan={label['orphan_judgments']}"
    )
    lines.append(
        f"- query 标签状态计数：`{json.dumps(label['query_status_counts'], ensure_ascii=False)}`"
    )
    lines.append(
        f"- judgment_status 计数：`{json.dumps(label['judgment_status_counts'], ensure_ascii=False)}`；"
        f"排除原因：`{json.dumps(label['excluded_judgment_reasons'], ensure_ascii=False)}`"
    )
    lines.append(
        f"- 缺失字段：queries=`{json.dumps(label['missing_fields']['queries'], ensure_ascii=False)}`，"
        f"judgments=`{json.dumps(label['missing_fields']['judgments'], ensure_ascii=False)}`"
    )
    lines.append(
        f"- 未知取值：pool_status=`{label['unknown_pool_status_values']}`，"
        f"judgment_status=`{label['unknown_judgment_status_values']}`，"
        f"label_source=`{label['unknown_label_source_values']}`"
    )
    lines.append("")
    lines.append("输入文件（只读）：")
    lines.append("")
    lines.append("| 角色 | 路径 | 存在 | sha256 |")
    lines.append("|---|---|---|---|")
    for record in report["inputs"]:
        lines.append(
            f"| {record['role']} | `{record['path']}` | {record['exists']} | "
            f"`{record['sha256']}` |"
        )
    lines.append("")
    lines.append("过滤/口径规则：")
    lines.append("")
    for key, value in report["label_status"]["status_rules"].items():
        lines.append(f"- `{key}`：{value}")
    lines.append(
        f"- 策略参数：min_reviewed_denominator={report['policy']['min_reviewed_denominator']}；"
        f"min_projects_for_project_ratios={report['policy']['min_projects_for_project_ratios']}；"
        f"min_reviewed_queries_per_project={report['policy']['min_reviewed_queries_per_project']}；"
        f"label_coverage_threshold={report['policy']['label_coverage_threshold']}"
    )
    lines.append("")
    if report.get("mixed_config_groups"):
        for group in report["config_groups"]:
            lines.extend(_render_group_markdown(group, heading_level=2))
    else:
        group = report["config_groups"][0]
        # Carry top-level flag into group render.
        group_for_render = {**group, "quality_conclusion_allowed": report["quality_conclusion_allowed"]}
        lines.extend(_render_group_markdown(group_for_render, heading_level=2))
    lines.append("## 已知限制与后续")
    lines.append("")
    for limitation in report.get("limitations", []):
        lines.append(f"- {limitation}")
    lines.append("")
    if not report["quality_conclusion_allowed"]:
        lines.append("> 再次声明：pilot/合成自动金标仅作脚本与回归案例演练，不能生成线上发生率或真实质量结论。")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DATASETS_DIR / "retrieval_pilot_v0",
    )
    parser.add_argument(
        "--trace",
        type=Path,
        required=True,
        help="per-query retrieval trace JSONL (offline trace, read-only)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="optional evaluator report JSON used to fill/check full config identity",
    )
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument(
        "--variant-name",
        default=None,
        help="optional variant_name filter when trace contains multiple variants",
    )
    parser.add_argument(
        "--data-source",
        choices=["auto", "pilot", "offline_replay", "production"],
        default="auto",
    )
    parser.add_argument("--window-id", default=None)
    parser.add_argument("--window-start", default=None)
    parser.add_argument("--window-end", default=None)
    parser.add_argument("--owner", default="-")
    parser.add_argument(
        "--top-k",
        type=int,
        default=None,
        help="fallback top_k only when trace/report config is missing it",
    )
    parser.add_argument("--bootstrap-samples", type=int, default=DEFAULT_BOOTSTRAP_SAMPLES)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--min-reviewed-denominator",
        type=int,
        default=DEFAULT_MIN_REVIEWED_DENOMINATOR,
    )
    parser.add_argument(
        "--min-projects-for-project-ratios",
        type=int,
        default=DEFAULT_MIN_PROJECTS_FOR_PROJECT_RATIOS,
    )
    parser.add_argument(
        "--min-reviewed-queries-per-project",
        type=int,
        default=DEFAULT_MIN_REVIEWED_QUERIES_PER_PROJECT,
    )
    parser.add_argument(
        "--label-coverage-threshold",
        type=float,
        default=DEFAULT_LABEL_COVERAGE_THRESHOLD,
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPORTS_DIR,
    )
    parser.add_argument(
        "--report-prefix",
        default=None,
        help="output prefix; default derives from --trace filename",
    )
    args = parser.parse_args(argv)
    if args.min_reviewed_denominator < 1:
        parser.error("--min-reviewed-denominator must be >= 1")
    if args.min_projects_for_project_ratios < 1:
        parser.error("--min-projects-for-project-ratios must be >= 1")
    if args.min_reviewed_queries_per_project < 1:
        parser.error("--min-reviewed-queries-per-project must be >= 1")
    if not (0 <= args.label_coverage_threshold <= 1):
        parser.error("--label-coverage-threshold must be between 0 and 1")
    if args.bootstrap_samples < 1:
        parser.error("--bootstrap-samples must be >= 1")
    if args.top_k is not None and args.top_k < 1:
        parser.error("--top-k must be >= 1")

    try:
        report = build_report(
            dataset_dir=args.dataset,
            trace_path=args.trace,
            report_path=args.report,
            blocks_dir=args.blocks_dir,
            variant_name=args.variant_name,
            data_source_option=args.data_source,
            window_id=args.window_id,
            window_start=args.window_start,
            window_end=args.window_end,
            owner=args.owner,
            cli_top_k=args.top_k,
            bootstrap_samples=args.bootstrap_samples,
            seed=args.seed,
            min_reviewed_denominator=args.min_reviewed_denominator,
            min_projects_for_project_ratios=args.min_projects_for_project_ratios,
            min_reviewed_queries_per_project=args.min_reviewed_queries_per_project,
            label_coverage_threshold=args.label_coverage_threshold,
        )
    except (DatasetError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    prefix = args.report_prefix
    if not prefix:
        trace_name = args.trace.name
        if trace_name.endswith("_trace.jsonl"):
            prefix = trace_name[: -len("_trace.jsonl")] + "_monitoring"
        else:
            prefix = f"{report['dataset']['dataset_id']}_monitoring"
    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / f"{prefix}.json"
    md_path = args.output_dir / f"{prefix}.md"
    write_json(json_path, report)
    md_path.write_text(render_markdown(report), encoding="utf-8")
    group = report["config_groups"][0]
    print(
        f"[OK] dataset={report['dataset']['dataset_id']} data_source={report['data_source']} "
        f"quality_conclusion_allowed={report['quality_conclusion_allowed']} "
        f"config_groups={len(report['config_groups'])} "
        f"queries={group['query_accounting']['retrieval_queries_traced']} "
        f"Q_noev={group['metrics']['ne']['Q_noev']} "
        f"Q_pos={group['metrics']['pe']['Q_pos']} "
        f"cases={len(group['cases'])}"
    )
    print(f"report: {json_path}")
    print(f"markdown: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
