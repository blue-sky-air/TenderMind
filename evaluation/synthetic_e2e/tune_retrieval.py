#!/usr/bin/env python3
"""Tune hybrid retrieval parameters on the synthetic DEV split only.

Loads the local Qwen3 embedding/reranker pair once through the subprocess
ML worker, then evaluates a small ordered set of parameter variants with
golden requirements.  The holdout split is never used here; chosen values
are frozen into the presets and only then validated on holdout by
``run_benchmark.py --split holdout``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "backend"))
sys.path.insert(0, str(HERE.parent / "retrieval" / "tools"))

import run_benchmark as bench
from retrieval_metrics import aggregate_query_metrics, evaluate_query


def _variant_config(base: Any, **param_overrides: Any):
    config = base.model_copy(deep=True)
    if param_overrides:
        config.retrieval_params = config.retrieval_params.model_copy(
            update=param_overrides
        )
    return config


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--ml-python", default="/home/blue/anaconda3/envs/doc-hermes/bin/python"
    )
    ap.add_argument("--split", default="dev")
    args = ap.parse_args()

    from app.schemas.pipeline import ModuleRoute, preset_pipeline_config
    from app.services.retrieval.factory import UnifiedEvidenceRetriever

    documents, queries, _judgments, _expected, parsed_docs, splits = (
        bench._load_dataset(bench.DATASET_DIR)
    )
    judgments = bench.load_jsonl(bench.DATASET_DIR / "judgments.jsonl")
    dev_queries = bench._filter_split(list(queries), splits, args.split)
    golden = bench._golden_requirements(dev_queries)
    records = bench._material_records(
        dev_queries[0]["project_id"], parsed_docs, documents
    )
    judgments_by_query: dict[str, list[dict[str, Any]]] = {}
    for row in judgments:
        judgments_by_query.setdefault(row["query_id"], []).append(row)
    query_by_req = {q["requirement_id"]: q for q in dev_queries}

    enhanced = preset_pipeline_config("local_enhanced_v1")
    privacy = preset_pipeline_config("local_privacy_v1")
    client, embedder, reranker, load_error = bench._local_ml_providers(
        enhanced, args.ml_python
    )
    if embedder is None or reranker is None:
        print(f"local ML unavailable: {load_error}")
        return 2

    no_rerank = enhanced.model_copy(deep=True)
    no_rerank.reranker = no_rerank.reranker.model_copy(
        update={"route": ModuleRoute.none, "model_id": None}
    )
    variants: list[tuple[str, Any, Any, Any]] = [
        ("bm25", privacy, None, None),
        ("hybrid_no_rerank", no_rerank, embedder, None),
        ("current", enhanced, embedder, reranker),
        ("pool20", _variant_config(enhanced, rerank_pool_k=20), embedder, reranker),
        ("vec1.0", _variant_config(enhanced, vector_weight=1.0), embedder, reranker),
        (
            "vec1.0_guard0.5",
            _variant_config(
                enhanced, vector_weight=1.0, vector_standalone_min_score=0.5
            ),
            embedder,
            reranker,
        ),
        (
            "soft_prior",
            _variant_config(
                enhanced,
                material_type_policy="soft_prior",
                material_type_prior_weight=0.25,
            ),
            embedder,
            reranker,
        ),
        (
            "pool20_vec1.0",
            _variant_config(enhanced, rerank_pool_k=20, vector_weight=1.0),
            embedder,
            reranker,
        ),
    ]

    results: list[dict[str, Any]] = []
    try:
        for name, config, emb, rr in variants:
            retriever = UnifiedEvidenceRetriever(
                records, config=config, embedder=emb, reranker=rr
            )
            per_query = []
            started = time.perf_counter()
            for requirement in golden:
                candidates, _trace = retriever.search_with_trace(
                    project_id=requirement.project_id,
                    requirement=requirement,
                    top_k=6,
                    min_score=0.05,
                )
                query = query_by_req[requirement.id]
                per_query.append(
                    evaluate_query(
                        query,
                        bench._candidate_dicts(candidates),
                        judgments_by_query.get(query["query_id"], []),
                        k_values=[6],
                    )
                )
            aggregate = aggregate_query_metrics(per_query, [6])
            row = {
                "variant": name,
                "evidence_recall_at_6": aggregate["by_k"]["6"]["evidence_recall"],
                "decisive_recall_at_6": aggregate["by_k"]["6"]["decisive_recall"],
                "requirement_success_at_6": aggregate["by_k"]["6"][
                    "requirement_success"
                ],
                "joint_complete_at_6": aggregate["by_k"]["6"]["joint_support_complete"],
                "ndcg_at_6": aggregate["by_k"]["6"]["ndcg"],
                "mrr": aggregate["mrr"],
                "no_evidence_avg_candidates": aggregate["no_evidence"][
                    "average_candidate_count"
                ],
                "wall_seconds": round(time.perf_counter() - started, 3),
                "retrieval_params": config.retrieval_params.model_dump(mode="json"),
                "reranker_route": config.reranker.route.value,
            }
            results.append(row)
            print(
                f"{name:18s} R={row['evidence_recall_at_6']} decisive={row['decisive_recall_at_6']} "
                f"MRR={row['mrr']} noev={row['no_evidence_avg_candidates']} wall={row['wall_seconds']}s"
            )
    finally:
        client.close()

    results.sort(
        key=lambda r: (
            -(r["decisive_recall_at_6"] or 0),
            -(r["evidence_recall_at_6"] or 0),
            -(r["mrr"] or 0),
        )
    )
    out_dir = bench.REPO_ROOT / "data" / "tmp" / "synthetic_e2e" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    out_path = out_dir / f"tune_{args.split}_{stamp}.json"
    out_path.write_text(
        json.dumps(
            {"split": args.split, "results": results}, ensure_ascii=False, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"best: {results[0]['variant']}")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
