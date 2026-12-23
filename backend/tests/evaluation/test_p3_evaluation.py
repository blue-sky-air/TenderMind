from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.core.policy import ExternalProcessingDenied
from app.services.retrieval.remote_providers import SiliconFlowReranker

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO_ROOT / "evaluation" / "retrieval" / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import evaluate_p3_hybrid  # noqa: E402

from tests.evaluation.test_retrieval_evaluation import (  # noqa: E402
    _judgment,
    _write_jsonl,
    make_fixture_dataset,
)


class FakeEmbeddingProvider:
    dimension = 4

    def describe(self) -> dict[str, Any]:
        return {
            "provider": "fake",
            "task": "embedding",
            "model_id": "fake-embedding",
            "model_revision": "test",
            "device": "cpu",
            "dtype": "float32",
            "max_length": 128,
            "batch_size": 4,
            "local_files_only": True,
            "external_provider_used": False,
        }

    def _vector(self, text: str) -> list[float]:
        lowered = text.lower()
        return [
            1.0 if "营业执照" in lowered or "iso" in lowered else 0.0,
            1.0 if "质量" in lowered else 0.0,
            0.0,
            0.0,
        ]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._vector(query)


class FakeReranker:
    def describe(self) -> dict[str, Any]:
        return {
            "provider": "fake",
            "task": "reranker",
            "model_id": "fake-reranker",
            "model_revision": "test",
            "device": "cpu",
            "dtype": "float32",
            "max_length": 128,
            "batch_size": 4,
            "local_files_only": True,
            "external_provider_used": False,
        }

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        return [1.0 for _ in passages]


def _prepare_fixture(tmp_path: Path) -> tuple[Path, Path]:
    dataset_dir = make_fixture_dataset(tmp_path)
    blocks_dir = tmp_path / "blocks"
    judgment = _judgment()
    _write_jsonl(dataset_dir / "judgments.jsonl", [judgment])
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["counts"]["evidence_groups"] = 1
    manifest["counts"]["judgments"] = 1
    (dataset_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    return dataset_dir, blocks_dir


def test_p3_evaluation_runs_shadow_variants_with_injected_providers(
    tmp_path: Path,
) -> None:
    dataset_dir, blocks_dir = _prepare_fixture(tmp_path)
    report, traces = evaluate_p3_hybrid.run_p3_evaluation(
        dataset_dir,
        blocks_dir=blocks_dir,
        top_k=6,
        variants=[
            "bm25_baseline",
            "bm25_scheme_a",
            "p3_hybrid_rrf",
            "p3_hybrid_rrf_rerank",
        ],
        embedder=FakeEmbeddingProvider(),
        reranker=FakeReranker(),
    )
    assert report["quality_conclusion_allowed"] is False
    assert report["counts"]["queries"] == 1
    assert report["counts"]["projects"] == 1
    assert report["license_policy"]["external_provider_used"] is False
    assert report["embedding_model"]["model_id"] == "fake-embedding"
    assert report["reranker_model"]["model_id"] == "fake-reranker"
    assert set(report["variants"]) == {
        "bm25_baseline",
        "bm25_scheme_a",
        "p3_hybrid_rrf",
        "p3_hybrid_rrf_rerank",
    }
    p3_variant = report["variants"]["p3_hybrid_rrf"]
    assert p3_variant["aggregate"]["by_k"]["6"]["evidence_recall"] == 1.0
    assert p3_variant["aggregate"]["citation_grounding_rate"] == 1.0
    assert p3_variant["cross_project_candidate_count"] == 0
    assert p3_variant["latency_breakdown"]["query_embedding_ms"]["p50"] is not None
    assert p3_variant["index_stats"]["blocks_indexed"] == 2
    assert p3_variant["retrieval_config"]["embedding"]["model_id"] == "fake-embedding"
    assert (
        report["variants"]["p3_hybrid_rrf"]["retrieval_config_hash"]
        != report["variants"]["p3_hybrid_rrf_rerank"]["retrieval_config_hash"]
    )
    assert (
        report["variants"]["p3_hybrid_rrf"]["retrieval_config_hash"]
        != report["variants"]["bm25_scheme_a"]["retrieval_config_hash"]
    )
    for row in traces:
        assert "variant_name" in row
        for candidate in row["ranked_candidates"]:
            assert "source_text" not in candidate
    markdown = evaluate_p3_hybrid.render_markdown(report)
    assert "不能证明真实语料上的质量增益" in markdown
    assert "p3_hybrid_rrf_rerank" in markdown
    assert "P3 原型未接入默认分析路径" in markdown


def test_p2_rerank_variant_and_remote_gate_with_confirmation(tmp_path: Path) -> None:
    dataset_dir, blocks_dir = _prepare_fixture(tmp_path)

    class RemoteLikeEmbeddingProvider(FakeEmbeddingProvider):
        def describe(self) -> dict[str, Any]:
            description = super().describe()
            description.update(
                {
                    "provider": "siliconflow_remote",
                    "external_provider_used": True,
                    "local_files_only": False,
                }
            )
            return description

    # Current fixture documents have external_provider_allowed=false; fail closed.
    with pytest.raises(ExternalProcessingDenied):
        evaluate_p3_hybrid.run_p3_evaluation(
            dataset_dir,
            blocks_dir=blocks_dir,
            variants=["p3_hybrid_rrf"],
            embedder=RemoteLikeEmbeddingProvider(),
        )

    report, traces = evaluate_p3_hybrid.run_p3_evaluation(
        dataset_dir,
        blocks_dir=blocks_dir,
        variants=["bm25_scheme_a", "p2_rerank", "p3_hybrid_rrf"],
        embedder=RemoteLikeEmbeddingProvider(),
        reranker=FakeReranker(),
        external_processing_confirmed=True,
    )
    assert report["license_policy"]["external_provider_used"] is True
    external = report["license_policy"]["external_processing"]
    assert external["confirmed_by_cli"] is True
    assert set(external["overridden_document_ids"]) == {"tender_t", "mat_a", "mat_b"}
    p2_variant = report["variants"]["p2_rerank"]
    assert p2_variant["aggregate"]["by_k"]["6"]["evidence_recall"] == 1.0
    assert p2_variant["diagnostics"]["cross_project_candidate_count"] == 0
    assert p2_variant["retrieval_config"]["reranker"]["model_id"] == "fake-reranker"
    assert p2_variant["provider_usage"]["embedding"] is None
    assert any(row["variant_name"] == "p2_rerank" for row in traces)
    p2_trace = next(row for row in traces if row["variant_name"] == "p2_rerank")
    assert p2_trace["diagnostics"]["rerank_applied"] is True
    markdown = evaluate_p3_hybrid.render_markdown(report)
    assert "远程 Provider" in markdown
    assert "confirmed_by_cli=True" in markdown


def test_remote_reranker_provider_end_to_end_usage_and_cost(tmp_path: Path) -> None:
    dataset_dir, blocks_dir = _prepare_fixture(tmp_path)
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        requests.append(payload)
        return httpx.Response(
            200,
            json={
                "id": "rerank-resp",
                "results": [
                    {"index": index, "relevance_score": 1.0 - index * 0.1}
                    for index in range(len(payload["documents"]))
                ],
                "meta": {
                    "tokens": {"input_tokens": 10, "output_tokens": 0},
                    "billed_units": {"input_tokens": 10},
                },
            },
            headers={"x-siliconcloud-trace-id": "trace-e2e"},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    remote_provider = SiliconFlowReranker(
        api_key="secret-siliconflow-key",
        client=client,
        model_id="Qwen/Qwen3-Reranker-4B",
    )
    report, traces = evaluate_p3_hybrid.run_p3_evaluation(
        dataset_dir,
        blocks_dir=blocks_dir,
        variants=["bm25_scheme_a", "p2_rerank"],
        reranker=remote_provider,
        external_processing_confirmed=True,
        reranker_price_per_1m_tokens=2.0,
    )
    variant = report["variants"]["p2_rerank"]
    assert variant["aggregate"]["by_k"]["6"]["evidence_recall"] == 1.0
    assert variant["diagnostics"]["rerank_error_queries"] == 0
    usage = variant["provider_usage"]
    assert usage["reranker"]["requests"] == len(requests) == 1
    assert usage["reranker"]["retries"] == 0
    assert usage["reranker"]["failures"] == 0
    assert usage["reranker"]["input_tokens"] == 10
    assert usage["estimated_cost_reranker"] == pytest.approx(0.00002)
    assert report["license_policy"]["reranker_provider"] == "siliconflow_remote"
    assert report["reranker_model"]["model_id"] == "Qwen/Qwen3-Reranker-4B"
    serialized = json.dumps(report, ensure_ascii=False) + json.dumps(traces, ensure_ascii=False)
    assert "secret-siliconflow-key" not in serialized
    assert all("source_text" not in c for row in traces for c in row["ranked_candidates"])
    provider_trace = next(row for row in traces if row["variant_name"] == "p2_rerank")
    assert provider_trace["diagnostics"]["rerank_applied"] is True
    client.close()


def test_remote_reranker_failure_falls_back_in_eval_report_without_leaks(
    tmp_path: Path,
) -> None:
    dataset_dir, blocks_dir = _prepare_fixture(tmp_path)
    secret_key = "secret-eval-failing-key"
    query_snippet = "提供营业执照副本扫描件"
    passage_snippet = "营业执照 副本"
    calls: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        calls.append(payload)
        return httpx.Response(
            503,
            json={
                "error": secret_key,
                "query": payload["query"],
                "passages": payload["documents"],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = SiliconFlowReranker(
        api_key=secret_key,
        base_url="https://mock.siliconflow.invalid/v1",
        client=client,
        max_retries=0,
        retry_backoff_seconds=0.0,
    )
    report, traces = evaluate_p3_hybrid.run_p3_evaluation(
        dataset_dir,
        blocks_dir=blocks_dir,
        variants=["bm25_scheme_a", "p2_rerank"],
        reranker=provider,
        external_processing_confirmed=True,
    )
    assert len(calls) == 1
    variant = report["variants"]["p2_rerank"]
    assert variant["aggregate"]["by_k"]["6"]["evidence_recall"] == 1.0
    assert variant["diagnostics"]["rerank_error_queries"] == 1
    usage = variant["provider_usage"]["reranker"]
    assert usage["requests"] == 1
    assert usage["successful_requests"] == 0
    assert usage["failures"] == 1
    assert usage["retries"] == 0
    assert usage["input_tokens"] == 0
    p2_trace = next(row for row in traces if row["variant_name"] == "p2_rerank")
    diagnostics = p2_trace["diagnostics"]
    assert diagnostics["rerank_applied"] is False
    rerank_error = diagnostics["rerank_error"]
    assert rerank_error is not None
    assert "after 1 attempt(s)" in rerank_error
    assert "http_503" in rerank_error
    assert secret_key not in rerank_error
    assert query_snippet not in rerank_error
    assert passage_snippet not in rerank_error
    serialized = json.dumps(report, ensure_ascii=False) + json.dumps(
        traces, ensure_ascii=False
    )
    assert secret_key not in serialized
    assert all("source_text" not in c for row in traces for c in row["ranked_candidates"])
    client.close()


def test_remote_reranker_provider_requires_confirmation_before_network(
    tmp_path: Path,
) -> None:
    dataset_dir, blocks_dir = _prepare_fixture(tmp_path)
    called = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        called["count"] += 1
        return httpx.Response(200, json={"results": []})

    remote_provider = SiliconFlowReranker(
        api_key="secret",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(ExternalProcessingDenied):
        evaluate_p3_hybrid.run_p3_evaluation(
            dataset_dir,
            blocks_dir=blocks_dir,
            variants=["bm25_scheme_a", "p2_rerank"],
            reranker=remote_provider,
            external_processing_confirmed=False,
        )
    assert called["count"] == 0


def test_p3_unknown_variant_is_rejected(tmp_path: Path) -> None:
    dataset_dir, blocks_dir = _prepare_fixture(tmp_path)
    try:
        evaluate_p3_hybrid.run_p3_evaluation(
            dataset_dir,
            blocks_dir=blocks_dir,
            variants=["does_not_exist"],
            embedder=FakeEmbeddingProvider(),
        )
    except Exception as exc:  # DatasetError from _common
        assert "unknown P3 variant" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected unknown variant failure")
