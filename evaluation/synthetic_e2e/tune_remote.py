#!/usr/bin/env python3
"""Tune the REMOTE quality tier on the synthetic DEV split only.

Two phases:
  1. Embedding-side parameters (vector weight / standalone guard) with the
     current pure-rerank behaviour approximated on the fused top-20 pool.
  2. Rerank-side choices (pool 12 vs 20, pure vs RRF-blended sorting,
     instruction wording) evaluated offline from one scored candidate pool.

The holdout split is never used here.  Chosen values are frozen into the
remote preset and validated afterwards with ``run_benchmark.py --split
holdout``.  Requires SiliconFlow keys in .env; synthetic documents only.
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

OLD_INSTRUCTION = (
    "Given a tender requirement, retrieve passages from enterprise materials "
    "that contain relevant evidence for assessing compliance, whether supporting "
    "or contradicting, especially facts about entities, certificates and validity, "
    "project experience, dates, amounts, personnel and technical parameters."
)
ALT_INSTRUCTION = (
    "Given a tender requirement, retrieve enterprise material passages that "
    "contain decisive evidence for assessing compliance. Passages that "
    "contradict the requirement are equally relevant: expired or wrong-scope "
    "certificates, contract dates before a threshold, amounts below a "
    "threshold, mismatched entity names or credit codes, and technical "
    "parameters below required values must rank highly when present."
)


def _metrics_for(
    ranked_by_query: dict[str, list[dict[str, Any]]],
    queries: list[dict[str, Any]],
    judgments_by_query: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    per_query = []
    for query in queries:
        per_query.append(
            evaluate_query(
                query,
                ranked_by_query[query["query_id"]][:6],
                judgments_by_query.get(query["query_id"], []),
                k_values=[6],
            )
        )
    aggregate = aggregate_query_metrics(per_query, [6])
    return {
        "evidence_recall_at_6": aggregate["by_k"]["6"]["evidence_recall"],
        "decisive_recall_at_6": aggregate["by_k"]["6"]["decisive_recall"],
        "requirement_success_at_6": aggregate["by_k"]["6"]["requirement_success"],
        "joint_complete_at_6": aggregate["by_k"]["6"]["joint_support_complete"],
        "ndcg_at_6": aggregate["by_k"]["6"]["ndcg"],
        "mrr": aggregate["mrr"],
        "no_evidence_avg_candidates": aggregate["no_evidence"][
            "average_candidate_count"
        ],
    }


def _blend_ranked(
    candidates: list[Any], scores: list[float], alpha: float
) -> list[Any]:
    """RRF-blend fused order with rerank order; alpha weights the rerank rank."""
    rerank_order = sorted(range(len(candidates)), key=lambda i: (-scores[i], i))
    rerank_rank = {idx: rank + 1 for rank, idx in enumerate(rerank_order)}
    blended = []
    for idx, candidate in enumerate(candidates):
        fused_rank = idx + 1
        combined = alpha / (60 + rerank_rank[idx]) + (1 - alpha) / (60 + fused_rank)
        blended.append((combined, idx, candidate))
    blended.sort(key=lambda item: (-item[0], item[1]))
    return [candidate for _score, _idx, candidate in blended]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", default="dev")
    args = ap.parse_args()

    from app.core.config import Settings
    from app.schemas.pipeline import preset_pipeline_config
    from app.services.retrieval.factory import (
        UnifiedEvidenceRetriever,
        build_embedder,
        build_reranker,
    )

    settings = Settings()
    if not (
        settings.remote_embedding_configured and settings.remote_reranker_configured
    ):
        print("SiliconFlow embedding/reranker not configured in .env")
        return 2

    documents, queries, judgments, _expected, parsed_docs, splits = bench._load_dataset(
        bench.DATASET_DIR
    )
    dev_queries = bench._filter_split(list(queries), splits, args.split)
    dev_project_ids = {q["project_id"] for q in dev_queries}
    dev_documents = [d for d in documents if d["project_id"] in dev_project_ids]
    golden = bench._golden_requirements(dev_queries)
    records = bench._material_records(
        dev_queries[0]["project_id"], parsed_docs, dev_documents
    )
    judgments_by_query: dict[str, list[dict[str, Any]]] = {}
    for row in judgments:
        judgments_by_query.setdefault(row["query_id"], []).append(row)
    query_by_req = {q["requirement_id"]: q for q in dev_queries}

    remote_preset = preset_pipeline_config("remote_quality_v1")
    raw_embedder = build_embedder(remote_preset, settings)

    class _CachingEmbedder:
        def __init__(self, inner):
            self._inner = inner
            self._query_cache: dict[str, list[float]] = {}

        @property
        def dimension(self):
            return self._inner.dimension

        def describe(self):
            return self._inner.describe()

        def embed_documents(self, texts):
            return self._inner.embed_documents(texts)

        def embed_query(self, query):
            if query not in self._query_cache:
                self._query_cache[query] = self._inner.embed_query(query)
            return self._query_cache[query]

    embedder = _CachingEmbedder(raw_embedder)
    # Embed every dev block exactly once; variants only re-weight channels.
    from app.services.retrieval.hybrid import collect_material_blocks

    blocks = collect_material_blocks(records)
    precompute_started = time.perf_counter()
    vectors = raw_embedder.embed_documents([block.text for block in blocks])
    precomputed = {
        (block.document_id, block.block_id): vector
        for block, vector in zip(blocks, vectors, strict=True)
    }
    print(
        f"precomputed {len(precomputed)} embeddings in "
        f"{round(time.perf_counter() - precompute_started, 1)}s"
    )
    old_config = remote_preset.model_copy(deep=True)
    old_config.reranker = old_config.reranker.model_copy(
        update={"instruction": OLD_INSTRUCTION}
    )
    reranker = build_reranker(old_config, settings)
    alt_config = remote_preset.model_copy(deep=True)
    alt_config.reranker = alt_config.reranker.model_copy(
        update={"instruction": ALT_INSTRUCTION}
    )
    alt_reranker = build_reranker(alt_config, settings)

    def variant_config(**params: Any):
        config = remote_preset.model_copy(deep=True)
        config.retrieval_params = config.retrieval_params.model_copy(update=params)
        return config

    embedding_variants = [
        ("vec1.0_guard0.6", variant_config()),
        ("vec0.3", variant_config(vector_weight=0.3)),
        ("vec0.6", variant_config(vector_weight=0.6)),
        ("vec1.0_guard0.7", variant_config(vector_standalone_min_score=0.7)),
    ]

    results: list[dict[str, Any]] = []
    pools_by_variant: dict[str, dict[str, list[Any]]] = {}

    for name, config in embedding_variants:
        retriever = UnifiedEvidenceRetriever(
            records,
            config=config,
            embedder=embedder,
            reranker=None,
            precomputed_embeddings=precomputed,
        )
        ranked_by_query: dict[str, list[dict[str, Any]]] = {}
        pools: dict[str, list[Any]] = {}
        started = time.perf_counter()
        for requirement in golden:
            query = query_by_req[requirement.id]
            candidates, _trace = retriever.search_with_trace(
                project_id=requirement.project_id,
                requirement=requirement,
                top_k=20,
                min_score=0.05,
            )
            pools[query["query_id"]] = candidates
            ranked_by_query[query["query_id"]] = bench._candidate_dicts(candidates)
        pools_by_variant[name] = pools
        metrics = _metrics_for(ranked_by_query, dev_queries, judgments_by_query)
        row = {
            "variant": f"{name}|no_rerank",
            **metrics,
            "seconds": round(time.perf_counter() - started, 3),
        }
        results.append(row)
        print(
            f"{row['variant']:28s} R={row['evidence_recall_at_6']} dec={row['decisive_recall_at_6']} mrr={row['mrr']} noev={row['no_evidence_avg_candidates']}"
        )

    # Phase 2 on the vec1.0 pool: rerank scoring once per instruction.
    best_pool = pools_by_variant["vec1.0_guard0.6"]

    def score_pool(
        reranker_obj: Any, pool_map: dict[str, list[Any]] | None = None
    ) -> dict[str, list[float]]:
        source_pool = pool_map or best_pool
        scores_by_query: dict[str, list[float]] = {}
        for requirement in golden:
            query = query_by_req[requirement.id]
            pool = source_pool[query["query_id"]]
            if pool:
                passages = [c.source_text[:1200] for c in pool]
                text = (
                    f"{requirement.name} {requirement.description} "
                    f"{requirement.source.source_text}"
                )
                scores_by_query[query["query_id"]] = reranker_obj.score_pairs(
                    text, passages
                )
            else:
                scores_by_query[query["query_id"]] = []
        return scores_by_query

    def apply_scores(
        scores_by_query: dict[str, list[float]],
        pool_k: int,
        mode: str,
        alpha: float = 1.0,
        pool_map: dict[str, list[Any]] | None = None,
    ):
        source_pool = pool_map or best_pool
        ranked: dict[str, list[dict[str, Any]]] = {}
        for requirement in golden:
            query = query_by_req[requirement.id]
            pool = source_pool[query["query_id"]][:pool_k]
            scores = scores_by_query[query["query_id"]][:pool_k]
            if mode == "pure":
                order = sorted(range(len(pool)), key=lambda i: (-scores[i], i))
                chosen = [pool[i] for i in order]
            else:
                chosen = _blend_ranked(pool, scores, alpha)
            ranked[query["query_id"]] = bench._candidate_dicts(chosen)
        return ranked

    phase2: list[tuple[str, dict[str, list[float]], int, str, float]] = []
    current_scores = score_pool(reranker)
    phase2.append(("vec1.0|pure12", current_scores, 12, "pure", 1.0))
    phase2.append(("vec1.0|pure20", current_scores, 20, "pure", 1.0))
    phase2.append(("vec1.0|blend0.5_pool20", current_scores, 20, "blend", 0.5))
    phase2.append(("vec1.0|blend0.7_pool20", current_scores, 20, "blend", 0.7))
    phase2.append(("vec1.0|blend0.3_pool20", current_scores, 20, "blend", 0.3))
    alt_scores = score_pool(alt_reranker)
    phase2.append(("vec1.0|alt_instr_pure20", alt_scores, 20, "pure", 1.0))
    phase2.append(("vec1.0|alt_instr_blend0.5", alt_scores, 20, "blend", 0.5))
    phase2.append(("vec1.0|alt_instr_blend0.3", alt_scores, 20, "blend", 0.3))
    phase2.append(("vec1.0|alt_instr_blend0.7", alt_scores, 20, "blend", 0.7))
    vec06_alt_scores = score_pool(alt_reranker, pools_by_variant["vec0.6"])
    phase2.append(("vec0.6|alt_instr_pure20", vec06_alt_scores, 20, "pure", 1.0))
    phase2.append(("vec0.6|alt_instr_blend0.5", vec06_alt_scores, 20, "blend", 0.5))

    for name, scores_by_query, pool_k, mode, alpha in phase2:
        pool_map = pools_by_variant["vec0.6"] if name.startswith("vec0.6") else None
        ranked = apply_scores(scores_by_query, pool_k, mode, alpha, pool_map=pool_map)
        metrics = _metrics_for(ranked, dev_queries, judgments_by_query)
        row = {"variant": name, **metrics}
        results.append(row)
        print(
            f"{name:28s} R={row['evidence_recall_at_6']} dec={row['decisive_recall_at_6']} mrr={row['mrr']} noev={row['no_evidence_avg_candidates']}"
        )

    results_sorted = sorted(
        results,
        key=lambda r: (
            -(r["decisive_recall_at_6"] or 0),
            -(r["evidence_recall_at_6"] or 0),
            r["no_evidence_avg_candidates"] or 0,
            -(r["mrr"] or 0),
        ),
    )
    out_dir = bench.REPO_ROOT / "data" / "tmp" / "synthetic_e2e" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    out_path = out_dir / f"tune_remote_{args.split}_{stamp}.json"
    out_path.write_text(
        json.dumps(
            {"split": args.split, "results": results}, ensure_ascii=False, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"best: {results_sorted[0]['variant']}")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
