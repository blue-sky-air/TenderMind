#!/usr/bin/env python3
"""Run a reproducible retriever evaluation on a P0 retrieval dataset.

Usage (from repository root):
    /path/to/tendermind/python evaluation/retrieval/tools/evaluate_retriever.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0

Outputs (default prefix ``<dataset_id>_baseline``):
- reports/<prefix>.json
- reports/<prefix>.md
- reports/<prefix>_trace.jsonl

With zero adjudicated judgments the command still runs the frozen retriever and
writes candidate traces / filter diagnostics, but marks quality metrics as
unavailable until blind annotation and adjudication are completed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATASETS_DIR,
    DatasetError,
    default_blocks_dir,
    load_json,
    load_jsonl,
    load_parsed_document,
    utc_now,
    write_json,
    write_jsonl,
)
from baseline_adapter import (
    DEFAULT_MIN_SCORE,
    DEFAULT_TOP_K,
    RETRIEVER_NAME,
    RETRIEVER_NAMES,
    create_retriever,
)
from evaluate_retriever_helpers import (
    build_slices,
    collect_error_cases,
    diagnostics_summary,
    query_aux_flags,
)
from retrieval_metrics import (
    aggregate_query_metrics,
    bootstrap_project_ci,
    build_evidence_groups,
    citation_grounding_rate,
    evaluate_query,
)
from validate_dataset import validate_dataset

REPORTS_DIR = Path(__file__).resolve().parents[1] / "reports"


def _k_values(top_k: int) -> list[int]:
    candidates = sorted({1, 3, 5, 6, 10, top_k})
    return [value for value in candidates if 1 <= value <= top_k]


def _load_dataset(dataset_dir: Path, blocks_dir: Path | None) -> dict[str, Any]:
    return {
        "manifest": load_json(dataset_dir / "manifest.json"),
        "queries": load_jsonl(dataset_dir / "queries.jsonl"),
        "documents": load_jsonl(dataset_dir / "documents.jsonl"),
        "judgments": load_jsonl(dataset_dir / "judgments.jsonl"),
        "splits": load_json(dataset_dir / "splits.json"),
        "exclusions": load_jsonl(dataset_dir / "exclusions.jsonl"),
        "disagreements": load_jsonl(dataset_dir / "disagreements.jsonl"),
    }


def _filter_split(
    queries: list[dict[str, Any]], splits: dict[str, Any], split: str
) -> list[dict[str, Any]]:
    if split == "all":
        return list(queries)
    project_map = splits.get("assignments", {}).get("project", {})
    return [
        query
        for query in queries
        if project_map.get(query["project_id"]) == split
    ]


def _load_parsed_documents(
    documents: list[dict[str, Any]], blocks_dir: Path | None
) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for doc in documents:
        try:
            parsed[doc["document_id"]] = load_parsed_document(doc, blocks_dir)
        except (FileNotFoundError, DatasetError):
            # Documents outside the evaluated split may legitimately be absent
            # from a local-only workspace; validator already enforced the full
            # dataset unless --allow-missing-blocks was used.
            continue
    return parsed


def run_evaluation(
    dataset_dir: Path,
    *,
    blocks_dir: Path | None = None,
    split: str = "all",
    top_k: int = DEFAULT_TOP_K,
    min_score: float = DEFAULT_MIN_SCORE,
    retriever_name: str = RETRIEVER_NAME,
    bootstrap_samples: int = 1000,
    seed: int = 42,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    validation = validate_dataset(dataset_dir, blocks_dir=blocks_dir)
    if not validation.ok:
        raise DatasetError(
            "dataset validation failed; run validate_dataset.py first:\n"
            + "\n".join(validation.errors)
        )

    data = _load_dataset(dataset_dir, blocks_dir)
    manifest = data["manifest"]
    dataset_id = manifest["dataset_id"]
    effective_blocks_dir = blocks_dir or default_blocks_dir(dataset_id)
    parsed_docs = _load_parsed_documents(data["documents"], effective_blocks_dir)
    queries = _filter_split(data["queries"], data["splits"], split)
    if not queries:
        raise DatasetError(f"no queries found for split {split!r}")
    selected_query_ids = {query["query_id"] for query in queries}

    judgments = data["judgments"]
    adjudicated = [
        row
        for row in judgments
        if row.get("judgment_status") == "adjudicated"
        and row["query_id"] in selected_query_ids
    ]
    judgments_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in adjudicated:
        judgments_by_query[row["query_id"]].append(row)
    all_judgments_by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in judgments:
        all_judgments_by_query[row["query_id"]].append(row)

    retriever = create_retriever(
        retriever_name,
        data["documents"],
        parsed_docs,
        top_k=top_k,
        min_score=min_score,
    )
    document_projects = {
        doc["document_id"]: doc["project_id"] for doc in data["documents"]
    }
    cross_project_candidate_count = 0
    k_values = _k_values(top_k)
    trace_rows: list[dict[str, Any]] = []
    query_metrics: list[dict[str, Any]] = []
    per_query_diagnostics: list[dict[str, Any]] = []
    latencies: list[float] = []

    for query in queries:
        trace = retriever.retrieve(query)
        trace_rows.append(trace)
        candidates = trace["ranked_candidates"]
        cross_project_candidate_count += sum(
            1
            for candidate in candidates
            if document_projects.get(candidate["document_id"]) != query["project_id"]
        )
        latencies.append(float(trace["latency_ms"]))
        grounding_rate, grounded, returned = citation_grounding_rate(
            candidates, parsed_docs
        )
        metrics = evaluate_query(
            query,
            candidates,
            judgments_by_query.get(query["query_id"], []),
            k_values=k_values,
        )
        metrics["citation_grounding_rate"] = (
            round(grounding_rate, 6) if grounding_rate is not None else None
        )
        metrics["citation_grounded_candidates"] = grounded
        metrics["citation_returned_candidates"] = returned
        metrics["latency_ms"] = trace["latency_ms"]
        metrics["auxiliary_flags"] = query_aux_flags(
            query, all_judgments_by_query.get(query["query_id"], [])
        )
        query_metrics.append(metrics)
        diag = trace["diagnostics"]
        per_query_diagnostics.append(
            {
                "query_id": query["query_id"],
                "returned": len(candidates),
                "top_documents": list(
                    dict.fromkeys(
                        candidate["document_id"] for candidate in candidates[:3]
                    )
                ),
                "diagnostics": diag,
                "latency_ms": trace["latency_ms"],
            }
        )

    aggregate = aggregate_query_metrics(query_metrics, k_values) if adjudicated else (
        _empty_aggregate(query_metrics, k_values)
    )
    slices = build_slices(query_metrics, queries, k_values) if adjudicated else {}
    bootstrap = (
        bootstrap_project_ci(
            query_metrics,
            k_values,
            n_boot=bootstrap_samples,
            seed=seed,
        )
        if adjudicated
        else {
            "n_projects": len({query["project_id"] for query in queries}),
            "n_boot": 0,
            "note": "no adjudicated judgments; bootstrap skipped",
            "intervals": {},
        }
    )
    error_cases = collect_error_cases(
        queries,
        query_metrics,
        trace_rows,
        adjudicated,
        top_k=top_k,
    )
    diagnostics = diagnostics_summary(per_query_diagnostics, latencies)

    report = {
        "generated_at": utc_now(),
        "dataset_id": dataset_id,
        "dataset_status": manifest.get("status"),
        "report_label": manifest.get("report_label"),
        "label_provenance": manifest.get("label_provenance", "human_blind"),
        "evaluation_reference_date": manifest.get("evaluation_reference_date"),
        "source_revision": manifest.get("source_revision"),
        "annotation_guide_version": manifest.get("annotation_guide_version"),
        "split": split,
        "retriever_name": retriever.config["retriever_name"],
        "retrieval_config": retriever.config,
        "retrieval_config_hash": retriever.config["config_hash"],
        "top_k": top_k,
        "k_values": k_values,
        "acceptance_checks": {
            "cross_project_candidate_count": cross_project_candidate_count,
            "citation_grounding_target": 1.0,
        },
        "counts": {
            "queries": len(queries),
            "documents": len(data["documents"]),
            "judgments_total": len(judgments),
            "judgments_adjudicated": len(adjudicated),
            "judgments_draft": sum(
                1 for row in judgments if row.get("judgment_status") == "draft"
            ),
            "judgments_uncertain": sum(
                1 for row in judgments if row.get("judgment_status") == "uncertain"
            ),
            "annotation_status": dict(
                Counter(query.get("annotation_status") for query in queries)
            ),
            "pool_status": dict(
                Counter(
                    query.get("pool_status") or "unset" for query in queries
                )
            ),
            "evidence_groups_adjudicated": sum(
                len(build_evidence_groups(judgments_by_query[q["query_id"]]).get(q["query_id"], []))
                for q in queries
            ),
            "label_sources": dict(
                Counter(row.get("label_source", "unspecified") for row in judgments)
            ),
        },
        "metrics_available": bool(adjudicated),
        "metrics_note": (
            None
            if adjudicated
            else "judgments 中尚无 adjudicated 金标；本报告只输出候选 trace 与过滤诊断"
        ),
        "aggregate": aggregate,
        "slices": slices,
        "bootstrap": bootstrap,
        "diagnostics": diagnostics,
        "error_cases": error_cases,
        "per_query": query_metrics,
        "exclusions_count": len(data["exclusions"]),
        "disagreements_count": len(data["disagreements"]),
        "limitations": [
            *(
                [
                    (
                        "标注来源为 synthetic_generator（生成器自动金标），不是人工双盲标注；"
                        "不包含标注者间一致性/kappa，只能用于受控回归与相对比较，不能当作"
                        "真实材料上的生产级检索基准或总体准确率证明。"
                    )
                ]
                if manifest.get("label_provenance") == "synthetic_generator"
                else []
            ),
            "P0 离线基线只评估检索候选，不包含 LLM 匹配状态或端到端结论。",
            "当前基线使用空 facts_summary，不包含 LLM 提取材料事实对检索的增强。",
            "单项目合成材料试标集不代表真实材料分布；报告不得用于生产上线结论。",
            "完整解析文本只保存在本地 data/tmp 缓存，不提交 Git。",
        ],
    }
    return report, trace_rows


def _empty_aggregate(
    query_metrics: list[dict[str, Any]], k_values: list[int]
) -> dict[str, Any]:
    aggregate = aggregate_query_metrics(query_metrics, k_values)
    aggregate["note"] = "no adjudicated judgments; quality metrics unavailable"
    return aggregate


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# P0 检索基线报告：{report['dataset_id']}")
    lines.append("")
    lines.append(f"- 生成时间：{report['generated_at']}")
    lines.append(f"- 数据版本：`{report['dataset_id']}`（status=`{report['dataset_status']}`）")
    lines.append(f"- 来源 revision：`{report['source_revision']}`")
    lines.append(f"- 检索器：`{report['retriever_name']}`")
    lines.append(f"- 配置 hash：`{report['retrieval_config_hash']}`")
    lines.append(f"- top_k：{report['top_k']}；报告的 K：{report['k_values']}")
    acceptance = report.get("acceptance_checks", {})
    if acceptance:
        lines.append(
            "- 跨项目候选数："
            f"{acceptance.get('cross_project_candidate_count', 0)}"
        )
    lines.append("")
    if report.get("report_label"):
        lines.append(f"> **报告级别**：{report['report_label']}")
        lines.append("")
    if report.get("label_provenance") == "synthetic_generator":
        lines.append(
            "> **重要说明**：本报告使用 **合成生成器自动金标（synthetic_generator）**，"
            "不是人工双盲盲标，也没有标注者间一致性/kappa；仅用于受控回归测试和"
            "检索方案之间的相对比较，不能作为真实材料上的生产级准确率证明。"
        )
        lines.append("")

    counts = report["counts"]
    lines.append("## 1. 数据集与金标状态")
    lines.append("")
    lines.append("| 项 | 数值 |")
    lines.append("|---|---:|")
    lines.append(f"| 参与评测 query | {counts['queries']} |")
    lines.append(f"| 数据集文档 | {counts['documents']} |")
    lines.append(f"| 标注来源 | {report.get('label_provenance', 'human_blind')} |")
    lines.append(f"| 评审基准日 | {report.get('evaluation_reference_date') or '-'} |")
    lines.append(f"| judgment 总行数 | {counts['judgments_total']} |")
    lines.append(f"| 可用金标 judgments | {counts['judgments_adjudicated']} |")
    lines.append(f"| draft judgments | {counts['judgments_draft']} |")
    lines.append(f"| uncertain judgments | {counts['judgments_uncertain']} |")
    lines.append(f"| adjudicated evidence groups | {counts['evidence_groups_adjudicated']} |")
    lines.append(f"| 排除项 | {report['exclusions_count']} |")
    lines.append(f"| 未解决分歧 | {report['disagreements_count']} |")
    lines.append("")
    lines.append("query 标注状态：" + json.dumps(counts["annotation_status"], ensure_ascii=False))
    lines.append("")
    lines.append("材料池状态：" + json.dumps(counts["pool_status"], ensure_ascii=False))
    lines.append("")
    if not report["metrics_available"]:
        lines.append(
            "> **当前状态**：judgments 中尚无 `adjudicated` 金标，"
            "本报告只验证基线可重复运行、候选 trace 和过滤诊断，"
            "**不计算 Recall / MRR / nDCG**。完成双人盲标与仲裁后重跑本命令。"
        )
        lines.append("")

    config = report["retrieval_config"]
    lines.append("## 2. 冻结检索配置")
    lines.append("")
    lines.append("| 配置项 | 值 |")
    lines.append("|---|---|")
    for key in (
        "retriever_name",
        "config_version",
        "algorithm",
        "top_k",
        "min_score",
        "allowed_types_policy",
        "strong_term_gate",
        "strong_term_policy",
        "strong_term_fallback_coverage",
        "strong_term_boost",
        "facts_summary",
        "material_type_filter",
        "material_type_policy",
        "material_type_boost",
        "structured_boost",
        "table_field_boost",
        "max_span_expansion_blocks",
        "expand_adjacent_blocks",
        "diversity_policy",
        "diversity_max_per_group",
        "diversity_backfill",
        "retrieval_policy_hash",
        "implementation_sha256",
        "config_hash",
    ):
        if key in config:
            lines.append(f"| {key} | `{config.get(key)}` |")
    lines.append("")

    lines.append("## 3. 质量指标")
    lines.append("")
    if not report["metrics_available"]:
        lines.append("暂无可计算金标；待人工标注后自动填充。")
        lines.append("")
    else:
        aggregate = report["aggregate"]
        lines.append(
            f"- MRR（有正证据 query，N={aggregate['positive_query_count']}）："
            f"{aggregate['mrr']}"
        )
        lines.append(
            f"- 平均返回候选数：{aggregate['average_returned_candidates']}；"
            f"引用定位成功率：{aggregate['citation_grounding_rate']}"
        )
        lines.append("")
        lines.append("| K | Evidence Recall | decisive Recall | Success | Joint Complete | nDCG | judged coverage | FPR |")
        lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|")
        for k in report["k_values"]:
            row = aggregate["by_k"][str(k)]
            lines.append(
                f"| {k} | {row['evidence_recall']} | {row['decisive_recall']} | "
                f"{row['requirement_success']} | {row['joint_support_complete']} | "
                f"{row['ndcg']} | {row['judged_coverage']} | "
                f"{row['false_positive_rate']} |"
            )
        lines.append("")
        no_ev = aggregate["no_evidence"]
        lines.append(
            f"- 无证据 query（N={no_ev['query_count']}）：平均候选数 "
            f"{no_ev['average_candidate_count']}，误召回率 {no_ev['false_retrieval_rate']}"
        )
        lines.append("")

        lines.append("### 3.1 正确文档命中 vs 正确证据块命中")
        lines.append("")
        lines.append(
            "文档级命中看 top-K 是否召回正确文档；证据块命中看是否正确落到标注的 page/block span。"
            "两者分开报告，避免把“文档召回”误当成“证据召回”。"
        )
        lines.append("")
        lines.append(
            "| K | 文档 Recall | 文档 Success | 证据块 Recall | 证据块 Success | 仅错块金标文档的 query 数 | 平均仅错块金标文档数 | 文档命中但证据块未命中 query 数 |"
        )
        lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|")
        for k in report["k_values"]:
            row = aggregate["by_k"][str(k)]
            lines.append(
                f"| {k} | {row['document_recall']} | {row['document_success']} | "
                f"{row['evidence_recall']} | {row['requirement_success']} | "
                f"{row['wrong_block_only_gold_document_queries']} | "
                f"{row['average_wrong_block_only_gold_documents']} | "
                f"{row['document_hit_without_evidence_block_queries']} |"
            )
        lines.append("")
        key = str(report["top_k"])
        detail_rows = [
            row
            for row in report["per_query"]
            if row.get("has_positive_evidence")
            and (
                row["by_k"][key]["wrong_block_only_gold_document_count"] > 0
                or row["by_k"][key]["document_hit_without_evidence_block"]
            )
        ]
        if detail_rows:
            lines.append(f"K={key} 下存在“正确文档命中但证据块未命中”的 query：")
            lines.append("")
            lines.append("| query_id | 金标文档 | top-K 命中金标文档 | 仅返回错误块的金标文档 | 证据块 Recall@K |")
            lines.append("|---|---|---|---|---:|")
            for row in detail_rows:
                by_k = row["by_k"][key]
                gold_docs = ", ".join(row.get("gold_document_ids", [])) or "-"
                # Recover hit gold docs from per-query metadata stored below when available.
                hit_docs = by_k.get("hit_gold_document_ids", [])
                wrong_docs = by_k.get("wrong_block_only_gold_document_ids", [])
                lines.append(
                    f"| {row['query_id']} | {gold_docs} | "
                    f"{', '.join(hit_docs) or '-'} | {', '.join(wrong_docs) or '-'} | "
                    f"{by_k['evidence_recall']} |"
                )
            lines.append("")
        lines.append("### 3.2 分片指标")
        lines.append("")
        for dimension, groups in report["slices"].items():
            lines.append(f"#### {dimension}")
            lines.append("")
            lines.append("| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |")
            lines.append("|---|---:|---:|---:|---:|---:|")
            key = str(report["top_k"])
            for name, metrics in groups.items():
                by_k = metrics["by_k"][key]
                lines.append(
                    f"| {name} | {metrics['query_count']} | "
                    f"{metrics['positive_query_count']} | {metrics['mrr']} | "
                    f"{by_k['evidence_recall']} | {by_k['ndcg']} |"
                )
            lines.append("")
        bootstrap = report["bootstrap"]
        lines.append("### 3.3 项目级 bootstrap 置信区间")
        lines.append("")
        if bootstrap.get("n_boot", 0) == 0:
            lines.append(f"- {bootstrap.get('note')}（项目数={bootstrap.get('n_projects')}）")
        else:
            lines.append(
                f"- n_projects={bootstrap['n_projects']}, n_boot={bootstrap['n_boot']}"
            )
            for metric, interval in bootstrap.get("intervals", {}).items():
                lines.append(f"- {metric}: [{interval['low']}, {interval['high']}]")
        lines.append("")

    diagnostics = report["diagnostics"]
    lines.append("## 4. 候选与过滤诊断")
    lines.append("")
    lines.append("| 指标 | 值 |")
    lines.append("|---|---:|")
    lines.append(f"| 平均返回候选数 | {diagnostics['average_returned']} |")
    lines.append(f"| 0 候选 query 数 | {diagnostics['zero_candidate_queries']} |")
    lines.append(f"| 延迟 P50 (ms) | {diagnostics['latency_ms_p50']} |")
    lines.append(f"| 延迟 P95 (ms) | {diagnostics['latency_ms_p95']} |")
    lines.append("")
    lines.append("过滤原因汇总（所有 query 求和）：")
    lines.append("")
    lines.append("| 诊断项 | 合计 |")
    lines.append("|---|---:|")
    for key, value in diagnostics["filter_totals"].items():
        lines.append(f"| {key} | {value} |")
    lines.append("")
    lines.append("逐 query 候选概览：")
    lines.append("")
    lines.append("| query_id | 返回 | top docs | strong-term doc 过滤 | 材料类型过滤 | below min_score | 延迟 ms |")
    lines.append("|---|---:|---|---:|---:|---:|---:|")
    for row in diagnostics["per_query"]:
        diag = row["diagnostics"]
        lines.append(
            f"| {row['query_id']} | {row['returned']} | "
            f"{', '.join(row['top_documents']) or '-'} | "
            f"{diag['excluded_strong_term_document']} | "
            f"{diag['excluded_material_type']} | "
            f"{diag['excluded_below_min_score']} | {row['latency_ms']} |"
        )
    lines.append("")

    lines.append("## 5. 错误案例与下一步")
    lines.append("")
    if report["error_cases"]:
        for case in report["error_cases"][:20]:
            lines.append(f"- `{case['type']}` {case['query_id']}: {case['detail']}")
    else:
        lines.append("- 当前没有可列出的错误案例。")
    lines.append("")
    if not report["metrics_available"]:
        lines.append("下一步：")
        lines.append("")
        lines.append("1. 用 `make_blind_worksheet.py` 生成双人盲标工作表；")
        lines.append("2. 两位标注员独立填写 relevance grade / polarity / spans / 无证据状态；")
        lines.append("3. 运行 `compute_agreement.py` 检查一致性并记录分歧；")
        lines.append("4. 仲裁后把 adjudicated judgments 写入 `judgments.jsonl`，重新运行本评测。")
        lines.append("")

    lines.append("## 6. 已知限制")
    lines.append("")
    for limitation in report["limitations"]:
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DATASETS_DIR / "retrieval_pilot_v0",
    )
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument(
        "--split",
        default="all",
        choices=["all", "train", "dev", "val", "holdout", "pilot"],
    )
    parser.add_argument(
        "--retriever", default=RETRIEVER_NAME, choices=list(RETRIEVER_NAMES)
    )
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--min-score", type=float, default=DEFAULT_MIN_SCORE)
    parser.add_argument("--bootstrap-samples", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument(
        "--report-prefix",
        default=None,
        help="output filename prefix (default: <dataset_id>_baseline)",
    )
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error("--top-k must be >= 1")

    try:
        report, traces = run_evaluation(
            args.dataset,
            blocks_dir=args.blocks_dir,
            split=args.split,
            top_k=args.top_k,
            min_score=args.min_score,
            retriever_name=args.retriever,
            bootstrap_samples=args.bootstrap_samples,
            seed=args.seed,
        )
    except (DatasetError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    prefix = args.report_prefix or f"{report['dataset_id']}_baseline"
    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / f"{prefix}.json"
    md_path = args.output_dir / f"{prefix}.md"
    trace_path = args.output_dir / f"{prefix}_trace.jsonl"
    write_json(json_path, report)
    md_path.write_text(render_markdown(report), encoding="utf-8")
    write_jsonl(trace_path, traces)
    print(
        f"[OK] {report['dataset_id']} queries={report['counts']['queries']} "
        f"adjudicated_judgments={report['counts']['judgments_adjudicated']} "
        f"metrics_available={report['metrics_available']}"
    )
    print(f"report: {json_path}")
    print(f"markdown: {md_path}")
    print(f"trace: {trace_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
