#!/usr/bin/env python3
"""Measure local embedding, vector-index and optional reranker resources/latency.

All model inference happens in local worker subprocesses; no requirement or
material text is sent to a remote service. The report contains only aggregate
resource/latency statistics and model metadata. Vector-index scale rows beyond
the pilot corpus size are synthetic tiling (clearly labeled) used only to
measure index build/query cost, never quality.
"""

from __future__ import annotations

import argparse
import gc
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATASETS_DIR,
    DatasetError,
    default_blocks_dir,
    load_parsed_document,
    utc_now,
    write_json,
)
from app.services.analysis.retrieval import MaterialRecord
from app.services.retrieval.hybrid import collect_material_blocks
from app.services.retrieval.vector_index import (
    InMemoryVectorIndex,
    PgVectorIndex,
    VectorRecord,
)
from evaluate_retriever import REPORTS_DIR, _load_dataset
from evaluate_retriever_helpers import percentile
from p3_ml_client import P3MLClient
from validate_dataset import validate_dataset

MODEL_LICENSES = {
    "Qwen/Qwen3-Embedding-0.6B": "Apache-2.0",
    "BAAI/bge-reranker-base": "MIT",
}


def _query_text(query: dict[str, Any]) -> str:
    return " ".join(
        [
            str(query.get("requirement_name", "")),
            str(query.get("requirement_text", "")),
            str(query.get("source_text", "")),
        ]
    )


def _proc_rss_bytes() -> int:
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    parts = line.split(":", 1)[1].strip().split()
                    if parts and parts[0].isdigit():
                        return int(parts[0]) * 1024
    except OSError:
        pass
    return 0


def _system_info() -> dict[str, Any]:
    memory_total_bytes = None
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    parts = line.split(":", 1)[1].strip().split()
                    if parts and parts[0].isdigit():
                        memory_total_bytes = int(parts[0]) * 1024
                    break
    except OSError:
        pass
    return {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "memory_total_bytes": memory_total_bytes,
    }


def _load_blocks(
    dataset_dir: Path, blocks_dir: Path | None
) -> tuple[list[dict[str, Any]], list[Any], list[Any]]:
    validation = validate_dataset(dataset_dir, blocks_dir=blocks_dir)
    if not validation.ok:
        raise DatasetError(
            "dataset validation failed; run validate_dataset.py first:\n"
            + "\n".join(validation.errors)
        )
    data = _load_dataset(dataset_dir, blocks_dir)
    dataset_id = data["manifest"]["dataset_id"]
    effective_blocks_dir = blocks_dir or default_blocks_dir(dataset_id)
    parsed_docs: dict[str, Any] = {}
    for doc in data["documents"]:
        try:
            parsed_docs[doc["document_id"]] = load_parsed_document(
                doc, effective_blocks_dir
            )
        except (FileNotFoundError, DatasetError):
            continue
    records: list[MaterialRecord] = []
    for doc in data["documents"]:
        if doc["document_role"] != "enterprise_material":
            continue
        parsed = parsed_docs.get(doc["document_id"])
        if parsed is not None:
            records.append(
                MaterialRecord(
                    project_id=doc["project_id"], document=parsed, facts_summary=""
                )
            )
    blocks = collect_material_blocks(records)
    return data, records, blocks


def _embedding_worker_benchmark(
    *,
    ml_python: str | None,
    texts: list[str],
    query_texts: list[str],
    model_id: str,
    device: str,
    dtype: str,
    max_length: int,
    batch_sizes: list[int],
    scale_repeats: int,
    work_dir: Path,
    allow_download: bool,
) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
    work_dir.mkdir(parents=True, exist_ok=True)
    matrix_path = work_dir / "pilot_block_embeddings.npy"
    with P3MLClient(ml_python) as client:
        load_response = client.load_embedding(
            model_id=model_id,
            device=device,
            dtype=dtype,
            max_length=max_length,
            batch_size=max(batch_sizes) if batch_sizes else 16,
            local_files_only=not allow_download,
        )
        description = load_response["description"]
        # Warm up kernels before timing.
        client.embed(["预热"], is_query=False)
        token_stats = client.tokenize_stats(texts)
        query_response = client.embed(query_texts, is_query=True)
        query_vectors = np.asarray(query_response["embeddings"], dtype=np.float32)
        batch_results: list[dict[str, Any]] = []
        matrix: np.ndarray | None = None
        for batch_size in batch_sizes:
            target_texts = texts
            sample_note = None
            if batch_size == 1 and len(texts) > 32:
                target_texts = texts[:32]
                sample_note = "first 32 blocks (batch=1 sequential overhead sample)"
            out_path = work_dir / f"embed_bs{batch_size}.npy"
            started = time.perf_counter()
            response = client.embed(
                target_texts,
                is_query=False,
                batch_size=batch_size,
                save_path=out_path,
            )
            wall_ms = (time.perf_counter() - started) * 1000
            last_call = response["stats"]["last_call"]
            tokens = int(last_call.get("total_tokens", 0))
            latency_ms = float(response["latency_ms"])
            batch_results.append(
                {
                    "batch_size": batch_size,
                    "texts": len(target_texts),
                    "tokens": tokens,
                    "latency_ms": round(latency_ms, 3),
                    "client_wall_ms": round(wall_ms, 3),
                    "per_text_ms": round(latency_ms / max(1, len(target_texts)), 3),
                    "texts_per_second": round(
                        len(target_texts) / (latency_ms / 1000), 2
                    )
                    if latency_ms > 0
                    else None,
                    "tokens_per_second": round(tokens / (latency_ms / 1000), 1)
                    if latency_ms > 0 and tokens
                    else None,
                    "sample_note": sample_note,
                }
            )
            loaded = np.load(out_path)
            if loaded.shape[0] == len(texts) and (matrix is None or batch_size == 16):
                matrix = loaded
        if matrix is None:
            raise RuntimeError("could not capture full pilot embedding matrix")
        np.save(matrix_path, matrix)

        scaled_texts = texts * max(1, scale_repeats)
        scaled_path = work_dir / "scaled_block_embeddings.npy"
        scale_response = client.embed(
            scaled_texts,
            is_query=False,
            batch_size=16,
            save_path=scaled_path,
        )
        scale_last = scale_response["stats"]["last_call"]
        scale_tokens = int(scale_last.get("total_tokens", 0))
        scale_latency_ms = float(scale_response["latency_ms"])
        scale_benchmark = {
            "texts": len(scaled_texts),
            "note": f"pilot block texts repeated {scale_repeats}x for throughput only",
            "batch_size": 16,
            "tokens": scale_tokens,
            "latency_ms": round(scale_latency_ms, 3),
            "texts_per_second": round(len(scaled_texts) / (scale_latency_ms / 1000), 2)
            if scale_latency_ms > 0
            else None,
            "tokens_per_second": round(scale_tokens / (scale_latency_ms / 1000), 1)
            if scale_latency_ms > 0 and scale_tokens
            else None,
        }
        query_latency = client.benchmark_embed(query_texts, is_query=True, repeats=4)
        final_stats = client.stats()["embedding"]["stats"]
        return (
            {
                "description": description,
                "load_wall_ms": load_response.get("load_wall_ms"),
                "dimension": response["dimension"],
                "token_stats": token_stats,
                "batch_benchmarks": batch_results,
                "scale_benchmark": scale_benchmark,
                "query_latency": query_latency,
                "stats": final_stats,
            },
            matrix,
            query_vectors,
        )


def _cpu_embedding_benchmark(
    *,
    ml_python: str | None,
    texts: list[str],
    query_texts: list[str],
    model_id: str,
    max_length: int,
    allow_download: bool,
    work_dir: Path,
) -> dict[str, Any]:
    sample_texts = texts[: min(64, len(texts))]
    with P3MLClient(ml_python) as client:
        load_response = client.load_embedding(
            model_id=model_id,
            device="cpu",
            dtype="float32",
            max_length=max_length,
            batch_size=8,
            local_files_only=not allow_download,
        )
        client.embed(["预热"], is_query=False)
        out_path = work_dir / "cpu_block_embeddings.npy"
        started = time.perf_counter()
        response = client.embed(
            sample_texts, is_query=False, batch_size=8, save_path=out_path
        )
        wall_ms = (time.perf_counter() - started) * 1000
        last_call = response["stats"]["last_call"]
        tokens = int(last_call.get("total_tokens", 0))
        query_sample = client.benchmark_embed(query_texts[:3], is_query=True, repeats=1)
        stats = client.stats()["embedding"]["stats"]
        return {
            "description": load_response["description"],
            "load_wall_ms": load_response.get("load_wall_ms"),
            "sample_texts": len(sample_texts),
            "tokens": tokens,
            "latency_ms": round(float(response["latency_ms"]), 3),
            "client_wall_ms": round(wall_ms, 3),
            "per_text_ms": round(
                float(response["latency_ms"]) / max(1, len(sample_texts)), 3
            ),
            "texts_per_second": round(
                len(sample_texts) / (float(response["latency_ms"]) / 1000), 2
            )
            if float(response["latency_ms"]) > 0
            else None,
            "query_latency": query_sample,
            "stats": stats,
        }


def _prepare_scale_records(
    blocks: list[Any],
    matrix: np.ndarray,
    scale: int,
) -> list[VectorRecord]:
    records: list[VectorRecord] = []
    source_count = len(blocks)
    for index in range(scale):
        source_index = index % source_count
        block = blocks[source_index]
        records.append(
            VectorRecord(
                project_id=block.project_id,
                document_id=f"{block.document_id}#synthetic-tile-{index}",
                page_number=block.page_number,
                block_id=block.block_id,
                material_type=block.material_type.value,
                embedding=matrix[source_index],
            )
        )
    return records


def _measure_search_latency(
    search_index: Any,
    query_vectors: np.ndarray,
    *,
    project_id: str,
    top_k: int,
    repeats: int,
) -> dict[str, Any]:
    latencies: list[float] = []
    for _ in range(max(1, repeats)):
        for query in query_vectors:
            started = time.perf_counter()
            search_index.search(
                project_id=project_id,
                query_embedding=query,
                top_k=top_k,
            )
            latencies.append((time.perf_counter() - started) * 1000)
    return {
        "samples": len(latencies),
        "p50_ms": percentile(latencies, 0.50),
        "p95_ms": percentile(latencies, 0.95),
        "mean_ms": round(sum(latencies) / len(latencies), 4) if latencies else None,
        "max_ms": round(max(latencies), 4) if latencies else None,
    }


def _in_memory_index_benchmark(
    blocks: list[Any],
    matrix: np.ndarray,
    query_vectors: np.ndarray,
    *,
    scales: list[int],
    project_id: str,
    top_k: int,
    repeats: int,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for scale in scales:
        records = _prepare_scale_records(blocks, matrix, scale)
        gc.collect()
        rss_before = _proc_rss_bytes()
        started = time.perf_counter()
        index = InMemoryVectorIndex()
        stats = index.build(records)
        wall_build_seconds = time.perf_counter() - started
        rss_after = _proc_rss_bytes()
        latency = _measure_search_latency(
            index,
            query_vectors,
            project_id=project_id,
            top_k=top_k,
            repeats=repeats,
        )
        results.append(
            {
                "backend": "in_memory_numpy",
                "rows": scale,
                "synthetic_tiling": scale > len(blocks),
                "dimension": int(stats.get("dimension", 0)),
                "build_seconds": round(
                    max(wall_build_seconds, stats["build_seconds"]), 6
                ),
                "build_seconds_index_only": stats["build_seconds"],
                "index_size_bytes": stats["index_size_bytes"],
                "process_rss_delta_bytes": max(0, rss_after - rss_before),
                "query_latency": latency,
            }
        )
        del index, records
        gc.collect()
    return results


def _flatten_plan_nodes(value: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if isinstance(value, dict):
        if "Node Type" in value:
            nodes.append(value)
        for child in value.values():
            nodes.extend(_flatten_plan_nodes(child))
    elif isinstance(value, list):
        for child in value:
            nodes.extend(_flatten_plan_nodes(child))
    return nodes


def _pgvector_index_benchmark(
    *,
    dsn: str,
    blocks: list[Any],
    matrix: np.ndarray,
    query_vectors: np.ndarray,
    scales: list[int],
    project_id: str,
    top_k: int,
    repeats: int,
    table_prefix: str,
    run_hnsw: bool,
) -> dict[str, Any]:
    import psycopg

    connection = psycopg.connect(dsn, autocommit=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cursor.execute("SELECT version()")
            server_version = cursor.fetchone()[0]
            cursor.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            )
            vector_version = cursor.fetchone()[0]
    finally:
        connection.close()
    scale_results: list[dict[str, Any]] = []
    for scale in scales:
        safe_scale = str(scale)
        table_name = f"{table_prefix}_{safe_scale}"[:60]
        records = _prepare_scale_records(blocks, matrix, scale)
        index = PgVectorIndex(dsn, table_name=table_name, dimension=matrix.shape[1])
        try:
            build_stats = index.build(records, recreate=True, create_hnsw=False)
            exact_latency = _measure_search_latency(
                index,
                query_vectors,
                project_id=project_id,
                top_k=top_k,
                repeats=repeats,
            )
            exact_plan = index.explain(
                project_id=project_id,
                query_embedding=query_vectors[0],
                top_k=top_k,
            )
            exact_nodes = _flatten_plan_nodes(exact_plan)
            entry: dict[str, Any] = {
                "backend": "pgvector_exact",
                "rows": scale,
                "synthetic_tiling": scale > len(blocks),
                "dimension": int(matrix.shape[1]),
                "insert_seconds": build_stats["insert_seconds"],
                "build_seconds": build_stats["insert_seconds"],
                "table_total_size_bytes": build_stats["table_total_size_bytes"],
                "hnsw_index_size_bytes": 0,
                "query_latency": exact_latency,
                "plan_node_types": sorted(
                    {str(node.get("Node Type")) for node in exact_nodes}
                ),
                "index_used_by_planner": any(
                    "Index" in str(node.get("Node Type")) for node in exact_nodes
                ),
            }
            scale_results.append(entry)
            if run_hnsw:
                hnsw_stats = index.create_hnsw_index()
                hnsw_latency = _measure_search_latency(
                    index,
                    query_vectors,
                    project_id=project_id,
                    top_k=top_k,
                    repeats=repeats,
                )
                hnsw_plan = index.explain(
                    project_id=project_id,
                    query_embedding=query_vectors[0],
                    top_k=top_k,
                )
                hnsw_nodes = _flatten_plan_nodes(hnsw_plan)
                scale_results.append(
                    {
                        "backend": "pgvector_hnsw",
                        "rows": scale,
                        "synthetic_tiling": scale > len(blocks),
                        "dimension": int(matrix.shape[1]),
                        "insert_seconds": build_stats["insert_seconds"],
                        "index_seconds": hnsw_stats["index_seconds"],
                        "build_seconds": round(
                            build_stats["insert_seconds"] + hnsw_stats["index_seconds"],
                            6,
                        ),
                        "table_total_size_bytes": hnsw_stats["table_total_size_bytes"],
                        "hnsw_index_size_bytes": hnsw_stats["hnsw_index_size_bytes"],
                        "query_latency": hnsw_latency,
                        "plan_node_types": sorted(
                            {str(node.get("Node Type")) for node in hnsw_nodes}
                        ),
                        "index_used_by_planner": any(
                            "Index" in str(node.get("Node Type")) for node in hnsw_nodes
                        ),
                    }
                )
        finally:
            try:
                index.drop()
            finally:
                index.close()
            del records
            gc.collect()
    return {
        "available": True,
        "server_version": server_version,
        "extension_version": vector_version,
        "results": scale_results,
    }


def _prepare_rerank_pairs(
    queries: list[dict[str, Any]], blocks: list[Any], pool_size: int = 20
) -> tuple[list[tuple[str, str]], list[list[tuple[str, str]]]]:
    pair_pool: list[tuple[str, str]] = []
    per_query: list[list[tuple[str, str]]] = []
    for query_index, query in enumerate(queries):
        query_text = _query_text(query)
        query_pairs: list[tuple[str, str]] = []
        for offset in range(pool_size):
            block = blocks[(query_index * pool_size + offset) % len(blocks)]
            pair = (query_text, block.text)
            query_pairs.append(pair)
            pair_pool.append(pair)
        per_query.append(query_pairs)
    return pair_pool, per_query


def _reranker_worker_benchmark(
    *,
    ml_python: str | None,
    queries: list[dict[str, Any]],
    blocks: list[Any],
    model_id: str,
    device: str,
    dtype: str,
    max_length: int,
    batch_sizes: list[int],
    allow_download: bool,
) -> dict[str, Any]:
    pair_pool, per_query_pairs = _prepare_rerank_pairs(queries, blocks, pool_size=20)
    sample_pairs = pair_pool[:64] if len(pair_pool) >= 64 else pair_pool
    with P3MLClient(ml_python) as client:
        load_response = client.load_reranker(
            model_id=model_id,
            device=device,
            dtype=dtype,
            max_length=max_length,
            batch_size=max(batch_sizes) if batch_sizes else 16,
            local_files_only=not allow_download,
        )
        client.rerank(sample_pairs[:2], batch_size=2)  # warm up
        batch_results: list[dict[str, Any]] = []
        for batch_size in batch_sizes:
            response = client.rerank(sample_pairs, batch_size=batch_size)
            latency_ms = float(response["latency_ms"])
            batch_results.append(
                {
                    "batch_size": batch_size,
                    "pairs": len(sample_pairs),
                    "latency_ms": round(latency_ms, 3),
                    "per_pair_ms": round(latency_ms / max(1, len(sample_pairs)), 3),
                    "pairs_per_second": round(
                        len(sample_pairs) / (latency_ms / 1000), 2
                    )
                    if latency_ms > 0
                    else None,
                }
            )
        single_latency = client.rerank_latency(sample_pairs[:16], repeats=1)
        pool_latencies: list[float] = []
        for pairs in per_query_pairs:
            if not pairs:
                continue
            response = client.rerank(pairs)
            pool_latencies.append(float(response["latency_ms"]))
        stats = client.stats()["reranker"]["stats"]
        return {
            "description": load_response["description"],
            "load_wall_ms": load_response.get("load_wall_ms"),
            "batch_benchmarks": batch_results,
            "single_candidate_latency": single_latency,
            "query_pool_20_latency": {
                "samples": len(pool_latencies),
                "p50_ms": percentile(pool_latencies, 0.50),
                "p95_ms": percentile(pool_latencies, 0.95),
                "mean_ms": round(sum(pool_latencies) / len(pool_latencies), 3)
                if pool_latencies
                else None,
            },
            "stats": stats,
        }


def _cpu_reranker_benchmark(
    *,
    ml_python: str | None,
    queries: list[dict[str, Any]],
    blocks: list[Any],
    model_id: str,
    max_length: int,
    allow_download: bool,
) -> dict[str, Any]:
    pair_pool, _ = _prepare_rerank_pairs(queries, blocks, pool_size=20)
    sample_pairs = pair_pool[:8]
    with P3MLClient(ml_python) as client:
        load_response = client.load_reranker(
            model_id=model_id,
            device="cpu",
            dtype="float32",
            max_length=max_length,
            batch_size=4,
            local_files_only=not allow_download,
        )
        client.rerank(sample_pairs[:1], batch_size=1)  # warm up
        response = client.rerank(sample_pairs, batch_size=4)
        latency_ms = float(response["latency_ms"])
        single_latency = client.rerank_latency(sample_pairs[:4], repeats=1)
        stats = client.stats()["reranker"]["stats"]
        return {
            "description": load_response["description"],
            "load_wall_ms": load_response.get("load_wall_ms"),
            "pairs": len(sample_pairs),
            "batch_size": 4,
            "latency_ms": round(latency_ms, 3),
            "per_pair_ms": round(latency_ms / max(1, len(sample_pairs)), 3),
            "pairs_per_second": round(len(sample_pairs) / (latency_ms / 1000), 2)
            if latency_ms > 0
            else None,
            "single_candidate_latency": single_latency,
            "stats": stats,
        }


def run_benchmark(
    dataset_dir: Path,
    *,
    blocks_dir: Path | None = None,
    ml_python: str | None = None,
    embedding_model: str = "Qwen/Qwen3-Embedding-0.6B",
    embedding_device: str = "cuda",
    embedding_dtype: str = "auto",
    embedding_max_length: int = 512,
    embedding_batch_sizes: list[int] | None = None,
    embedding_scale_repeats: int = 10,
    reranker_model: str = "BAAI/bge-reranker-base",
    reranker_device: str = "cuda",
    reranker_dtype: str = "auto",
    reranker_max_length: int = 512,
    reranker_batch_sizes: list[int] | None = None,
    index_scales: list[int] | None = None,
    query_repeats: int = 5,
    top_k: int = 6,
    pg_dsn: str | None = None,
    pg_table_prefix: str = "p3_bench_embeddings",
    run_hnsw: bool = True,
    skip_cpu: bool = False,
    work_dir: Path | None = None,
    allow_download: bool = False,
) -> dict[str, Any]:
    data, _records, blocks = _load_blocks(dataset_dir, blocks_dir)
    texts = [block.text for block in blocks]
    query_texts = [_query_text(query) for query in data["queries"]]
    project_id = data["documents"][0]["project_id"] if data["documents"] else ""
    batch_sizes = embedding_batch_sizes or [8, 16, 32]
    rerank_batches = reranker_batch_sizes or [1, 8, 16, 32]
    scales = index_scales or [len(blocks), len(blocks) * 10, len(blocks) * 100]
    effective_work_dir = work_dir or (
        REPORTS_DIR.parent.parent.parent / "data" / "tmp" / "retrieval_p3" / "benchmark"
    )
    # Include a batch=1 sequential sample unless caller already requested it.
    embedding_batch_sizes_effective = list(dict.fromkeys([1, *batch_sizes]))
    started = time.perf_counter()
    embedding_gpu, matrix, query_vectors = _embedding_worker_benchmark(
        ml_python=ml_python,
        texts=texts,
        query_texts=query_texts,
        model_id=embedding_model,
        device=embedding_device,
        dtype=embedding_dtype,
        max_length=embedding_max_length,
        batch_sizes=embedding_batch_sizes_effective,
        scale_repeats=embedding_scale_repeats,
        work_dir=effective_work_dir,
        allow_download=allow_download,
    )
    cpu_embedding = None
    if not skip_cpu:
        cpu_embedding = _cpu_embedding_benchmark(
            ml_python=ml_python,
            texts=texts,
            query_texts=query_texts,
            model_id=embedding_model,
            max_length=embedding_max_length,
            allow_download=allow_download,
            work_dir=effective_work_dir,
        )
    vector_index: dict[str, Any] = {
        "in_memory": _in_memory_index_benchmark(
            blocks,
            matrix,
            query_vectors,
            scales=scales,
            project_id=project_id,
            top_k=top_k,
            repeats=query_repeats,
        )
    }
    if pg_dsn:
        try:
            vector_index["pgvector"] = _pgvector_index_benchmark(
                dsn=pg_dsn,
                blocks=blocks,
                matrix=matrix,
                query_vectors=query_vectors,
                scales=scales,
                project_id=project_id,
                top_k=top_k,
                repeats=query_repeats,
                table_prefix=pg_table_prefix,
                run_hnsw=run_hnsw,
            )
        except Exception as exc:  # noqa: BLE001 - report benchmark failure clearly
            vector_index["pgvector"] = {
                "available": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
    else:
        vector_index["pgvector"] = {
            "available": False,
            "skipped": True,
            "note": "pass --pg-dsn postgresql://... to benchmark pgvector",
        }
    reranker_gpu = _reranker_worker_benchmark(
        ml_python=ml_python,
        queries=data["queries"],
        blocks=blocks,
        model_id=reranker_model,
        device=reranker_device,
        dtype=reranker_dtype,
        max_length=reranker_max_length,
        batch_sizes=rerank_batches,
        allow_download=allow_download,
    )
    reranker_cpu = None
    if not skip_cpu:
        reranker_cpu = _cpu_reranker_benchmark(
            ml_python=ml_python,
            queries=data["queries"],
            blocks=blocks,
            model_id=reranker_model,
            max_length=reranker_max_length,
            allow_download=allow_download,
        )
    total_seconds = time.perf_counter() - started
    return {
        "generated_at": utc_now(),
        "dataset_id": data["manifest"]["dataset_id"],
        "dataset_status": data["manifest"].get("status"),
        "corpus": {
            "blocks": len(blocks),
            "characters": sum(len(text) for text in texts),
            "queries": len(query_texts),
            "projects": len({doc["project_id"] for doc in data["documents"]}),
            "scope_note": (
                "Pilot block texts used for real latency/resource measurement; "
                "larger index scales tile embeddings synthetically and are NOT quality data."
            ),
        },
        "environment": {
            **_system_info(),
            "embedding_gpu_library": embedding_gpu["description"].get("library"),
            "reranker_gpu_library": reranker_gpu["description"].get("library"),
            "ml_python": ml_python or os.environ.get("P3_ML_PYTHON") or sys.executable,
        },
        "data_policy": {
            "provider": "local_process_only",
            "local_files_only": not allow_download,
            "external_provider_used": False,
            "note": (
                "模型推理仅在本机 worker 子进程完成；benchmark 不发送原文到远程服务，"
                "报告不包含原文片段，只包含聚合资源/延迟。"
            ),
        },
        "models": {
            "embedding": {
                "model_id": embedding_model,
                "model_revision": embedding_gpu["description"].get("model_revision"),
                "license": MODEL_LICENSES.get(
                    embedding_model, "unknown_verify_before_production"
                ),
                "license_source": "Hugging Face model metadata observed 2026-12-23",
            },
            "reranker": {
                "model_id": reranker_model,
                "model_revision": reranker_gpu["description"].get("model_revision"),
                "license": MODEL_LICENSES.get(
                    reranker_model, "unknown_verify_before_production"
                ),
                "license_source": "Hugging Face model metadata observed 2026-12-23",
            },
        },
        "embedding": {
            "gpu": embedding_gpu,
            "cpu": cpu_embedding,
        },
        "vector_index": vector_index,
        "reranker": {
            "gpu": reranker_gpu,
            "cpu": reranker_cpu,
        },
        "total_benchmark_seconds": round(total_seconds, 3),
        "limitations": [
            "本机开发环境测量（单 GPU/单进程），不是生产容量或 SLA 结论。",
            "pilot 仅 287 个 block 文本；index scale 行由 embedding 复制构造，"
            "仅用于索引构建/查询成本测量。",
            "embedding/reranker 延迟为本地 worker 进程内测量；"
            "端到端检索另含进程通信与业务逻辑开销。",
            "模型许可来自 Hugging Face 元数据快照，生产部署前仍需法务/数据策略复核。",
        ],
    }


def _format_bytes(value: int | None) -> str:
    if value is None:
        return "-"
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def render_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# P3 组件资源与延迟基准：{report['dataset_id']}")
    lines.append("")
    lines.append(f"- 生成时间：{report['generated_at']}")
    lines.append(
        f"- 语料：{report['corpus']['blocks']} 个 block（{report['corpus']['characters']} 字符），"
        f"{report['corpus']['queries']} 条 query，{report['corpus']['projects']} 个项目"
    )
    env = report["environment"]
    lines.append(
        f"- 环境：{env.get('platform')}，Python {env.get('python')}，"
        f"CPU {env.get('cpu_count')} 核，内存 {_format_bytes(env.get('memory_total_bytes'))}"
    )
    lib = env.get("embedding_gpu_library") or {}
    lines.append(
        f"- GPU/库：{lib.get('gpu_name')}；torch {lib.get('torch')}；"
        f"transformers {lib.get('transformers')}；CUDA {lib.get('cuda_version')}"
    )
    lines.append(f"- 总耗时：{report['total_benchmark_seconds']} s")
    lines.append("")
    lines.append(
        "> 本报告只测量本地组件资源与延迟；index scale 的更大行数为合成复制向量，"
        "不是质量评测数据。"
    )
    lines.append("")

    lines.append("## 1. 本地 embedding")
    lines.append("")
    emb_gpu = report["embedding"]["gpu"]
    desc = emb_gpu["description"]
    lines.append(
        f"- 模型：`{desc.get('model_id')}` @ `{desc.get('model_revision')}`，"
        f"device={desc.get('device')}，dtype={desc.get('dtype')}，max_length={desc.get('max_length')}"
    )
    lines.append(
        f"- 模型加载：{emb_gpu.get('load_wall_ms')} ms（worker wall）；"
        f"GPU 显存峰值 {_format_bytes((emb_gpu.get('stats') or {}).get('gpu_peak_memory_allocated_bytes'))}；"
        f"进程 RSS 峰值 {_format_bytes((emb_gpu.get('stats') or {}).get('peak_rss_bytes'))}"
    )
    token_stats = emb_gpu.get("token_stats") or {}
    lines.append(
        f"- pilot 文本 token：p50={token_stats.get('token_count_p50')}，"
        f"p95={token_stats.get('token_count_p95')}，max={token_stats.get('token_count_max')}，"
        f"total={token_stats.get('token_count_total')}"
    )
    lines.append("")
    lines.append(
        "| batch_size | texts | tokens | latency ms | per text ms | texts/s | tokens/s |"
    )
    lines.append("|---:|---:|---:|---:|---:|---:|---:|")
    for row in emb_gpu["batch_benchmarks"]:
        lines.append(
            f"| {row['batch_size']} | {row['texts']} | {row['tokens']} | {row['latency_ms']} | "
            f"{row['per_text_ms']} | {row['texts_per_second']} | {row['tokens_per_second']} |"
        )
    scale = emb_gpu["scale_benchmark"]
    lines.append(
        f"\n规模吞吐（{scale['texts']} texts，{scale['note']}）："
        f"{scale['latency_ms']} ms，{scale['texts_per_second']} texts/s，"
        f"{scale['tokens_per_second']} tokens/s"
    )
    query_latency = emb_gpu.get("query_latency") or {}
    lines.append(
        f"\n单 query embedding 延迟（worker 内串行样本 N={query_latency.get('samples')}）："
        f"P50={query_latency.get('latency_ms_p50')} ms，"
        f"P95={query_latency.get('latency_ms_p95')} ms"
    )
    if report["embedding"].get("cpu"):
        cpu = report["embedding"]["cpu"]
        lines.append("")
        lines.append(
            f"- CPU embedding 对照（device={cpu['description'].get('device')}，"
            f"sample={cpu['sample_texts']} 块）：加载 {cpu.get('load_wall_ms')} ms，"
            f"{cpu['latency_ms']} ms，{cpu['per_text_ms']} ms/text，"
            f"{cpu['texts_per_second']} texts/s；"
            f"RSS 峰值 {_format_bytes((cpu.get('stats') or {}).get('peak_rss_bytes'))}"
        )
    lines.append("")

    lines.append("## 2. 向量索引：内存 NumPy vs PostgreSQL pgvector")
    lines.append("")
    pg = report["vector_index"].get("pgvector") or {}
    if pg.get("available"):
        lines.append(
            f"- pgvector：PostgreSQL `{pg.get('server_version')}`，"
            f"vector 扩展 `{pg.get('extension_version')}`"
        )
    elif pg.get("skipped"):
        lines.append("- pgvector：未运行（未提供 --pg-dsn）。")
    else:
        lines.append(f"- pgvector：不可用/失败：`{pg.get('error')}`")
    lines.append("")
    lines.append(
        "| backend | rows | synthetic tiling | dimension | build ms | table/index size | "
        "query P50 ms | query P95 ms | planner index used |"
    )
    lines.append("|---|---:|---|---:|---:|---|---:|---:|---|")
    for row in report["vector_index"]["in_memory"]:
        latency = row["query_latency"]
        lines.append(
            f"| in_memory_numpy | {row['rows']} | {row['synthetic_tiling']} | {row['dimension']} | "
            f"{round(row['build_seconds'] * 1000, 3)} | {_format_bytes(row['index_size_bytes'])} | "
            f"{latency['p50_ms']} | {latency['p95_ms']} | n/a |"
        )
    for row in pg.get("results", []):
        latency = row["query_latency"]
        size_bits = _format_bytes(row.get("table_total_size_bytes"))
        if row.get("hnsw_index_size_bytes"):
            size_bits += f" (incl HNSW {_format_bytes(row['hnsw_index_size_bytes'])})"
        lines.append(
            f"| {row['backend']} | {row['rows']} | {row['synthetic_tiling']} | "
            f"{row['dimension']} | "
            f"{round(row['build_seconds'] * 1000, 3)} | {size_bits} | "
            f"{latency['p50_ms']} | {latency['p95_ms']} | {row.get('index_used_by_planner')} |"
        )
    lines.append("")
    lines.append(
        "注：pgvector 查询延迟包含本机 TCP/SQL 往返；build 时间包含批量插入（HNSW 另含索引构建）。"
        "来自 `EXPLAIN (FORMAT JSON)` 的 planner 节点见 JSON 报告。"
    )
    lines.append("")

    lines.append("## 3. 可选 cross-encoder reranker")
    lines.append("")
    rr_gpu = report["reranker"]["gpu"]
    desc = rr_gpu["description"]
    lines.append(
        f"- 模型：`{desc.get('model_id')}` @ `{desc.get('model_revision')}`，"
        f"device={desc.get('device')}，dtype={desc.get('dtype')}，max_length={desc.get('max_length')}"
    )
    rr_stats = rr_gpu.get("stats") or {}
    rr_peak_rss = rr_stats.get("peak_rss_bytes", rr_stats.get("vmhwm_bytes"))
    lines.append(
        f"- 模型加载：{rr_gpu.get('load_wall_ms')} ms；"
        f"GPU 显存峰值 {_format_bytes(rr_stats.get('gpu_peak_memory_allocated_bytes'))}；"
        f"进程 RSS 峰值 {_format_bytes(rr_peak_rss)}"
    )
    lines.append("")
    lines.append("| batch_size | pairs | latency ms | per pair ms | pairs/s |")
    lines.append("|---:|---:|---:|---:|---:|")
    for row in rr_gpu["batch_benchmarks"]:
        lines.append(
            f"| {row['batch_size']} | {row['pairs']} | {row['latency_ms']} | "
            f"{row['per_pair_ms']} | {row['pairs_per_second']} |"
        )
    single = rr_gpu["single_candidate_latency"]
    pool = rr_gpu["query_pool_20_latency"]
    lines.append(
        f"\n- GPU 单候选延迟（N={single.get('samples')}）：P50={single.get('latency_ms_p50')} ms，"
        f"P95={single.get('latency_ms_p95')} ms"
    )
    lines.append(
        f"- GPU 单 query 重排 20 候选（N={pool.get('samples')}）：P50={pool.get('p50_ms')} ms，"
        f"P95={pool.get('p95_ms')} ms"
    )
    if report["reranker"].get("cpu"):
        cpu = report["reranker"]["cpu"]
        cpu_single = cpu.get("single_candidate_latency") or {}
        cpu_stats = cpu.get("stats") or {}
        cpu_peak_rss = cpu_stats.get("peak_rss_bytes", cpu_stats.get("vmhwm_bytes"))
        lines.append(
            f"- CPU reranker 对照（sample={cpu['pairs']} pairs，batch=4）："
            f"加载 {cpu.get('load_wall_ms')} ms，{cpu['latency_ms']} ms，"
            f"{cpu['per_pair_ms']} ms/pair，{cpu['pairs_per_second']} pairs/s；"
            f"单候选 P50={cpu_single.get('latency_ms_p50')} ms；"
            f"RSS 峰值 {_format_bytes(cpu_peak_rss)}"
        )
    lines.append("")

    lines.append("## 4. 模型版本、许可与成本口径")
    lines.append("")
    lines.append("| 组件 | 模型 | revision | license | 本地部署成本 |")
    lines.append("|---|---|---|---|---|")
    lines.append(
        f"| embedding | `{report['models']['embedding']['model_id']}` | "
        f"`{report['models']['embedding']['model_revision']}` | "
        f"{report['models']['embedding']['license']} | "
        "仅本机 GPU/CPU 资源，无 API 调用费 |"
    )
    lines.append(
        f"| reranker | `{report['models']['reranker']['model_id']}` | "
        f"`{report['models']['reranker']['model_revision']}` | "
        f"{report['models']['reranker']['license']} | "
        "仅本机 GPU/CPU 资源，无 API 调用费（可选启用） |"
    )
    lines.append("")
    lines.append(
        "模型许可来自 Hugging Face 元数据快照（2026-12-23），生产使用仍需法务/数据策略确认；"
        "本基准所有推理均为本地进程，未使用远程 Provider。"
    )
    lines.append("")
    lines.append("## 5. 限制")
    lines.append("")
    for item in report["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def _parse_int_list(value: str) -> list[int]:
    return [int(item.strip()) for item in value.split(",") if item.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=DATASETS_DIR / "retrieval_pilot_v0"
    )
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument("--ml-python", default=None)
    parser.add_argument("--embedding-model", default="Qwen/Qwen3-Embedding-0.6B")
    parser.add_argument("--embedding-device", default="cuda")
    parser.add_argument("--embedding-dtype", default="auto")
    parser.add_argument("--embedding-max-length", type=int, default=512)
    parser.add_argument("--embedding-batch-sizes", default="8,16,32")
    parser.add_argument("--embedding-scale-repeats", type=int, default=10)
    parser.add_argument("--reranker-model", default="BAAI/bge-reranker-base")
    parser.add_argument("--reranker-device", default="cuda")
    parser.add_argument("--reranker-dtype", default="auto")
    parser.add_argument("--reranker-max-length", type=int, default=512)
    parser.add_argument("--reranker-batch-sizes", default="1,8,16,32")
    parser.add_argument("--index-scales", default=None)
    parser.add_argument("--query-repeats", type=int, default=5)
    parser.add_argument("--top-k", type=int, default=6)
    parser.add_argument("--pg-dsn", default=None)
    parser.add_argument("--pg-table-prefix", default="p3_bench_embeddings")
    parser.add_argument("--no-hnsw", action="store_true")
    parser.add_argument("--skip-cpu", action="store_true")
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=REPORTS_DIR.parent.parent.parent
        / "data"
        / "tmp"
        / "retrieval_p3"
        / "benchmark",
    )
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--report-prefix", default="p3_components_benchmark")
    args = parser.parse_args(argv)
    try:
        report = run_benchmark(
            args.dataset,
            blocks_dir=args.blocks_dir,
            ml_python=args.ml_python,
            embedding_model=args.embedding_model,
            embedding_device=args.embedding_device,
            embedding_dtype=args.embedding_dtype,
            embedding_max_length=args.embedding_max_length,
            embedding_batch_sizes=_parse_int_list(args.embedding_batch_sizes),
            embedding_scale_repeats=args.embedding_scale_repeats,
            reranker_model=args.reranker_model,
            reranker_device=args.reranker_device,
            reranker_dtype=args.reranker_dtype,
            reranker_max_length=args.reranker_max_length,
            reranker_batch_sizes=_parse_int_list(args.reranker_batch_sizes),
            index_scales=_parse_int_list(args.index_scales)
            if args.index_scales
            else None,
            query_repeats=args.query_repeats,
            top_k=args.top_k,
            pg_dsn=args.pg_dsn,
            pg_table_prefix=args.pg_table_prefix,
            run_hnsw=not args.no_hnsw,
            skip_cpu=args.skip_cpu,
            work_dir=args.work_dir,
            allow_download=args.allow_download,
        )
    except (DatasetError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / f"{args.report_prefix}.json"
    md_path = args.output_dir / f"{args.report_prefix}.md"
    write_json(json_path, report)
    md_path.write_text(render_markdown(report), encoding="utf-8")
    print(f"[OK] benchmark total_seconds={report['total_benchmark_seconds']}")
    print(f"report: {json_path}")
    print(f"markdown: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
