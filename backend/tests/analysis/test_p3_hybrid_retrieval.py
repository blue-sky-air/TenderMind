from __future__ import annotations

import json
import os
from collections.abc import Sequence
from typing import Any

import httpx
import pytest

from app.schemas.enums import DocumentRole, MaterialType, RequirementCategory
from app.schemas.evidence import EvidenceRef
from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import MaterialRecord
from app.services.retrieval.embedding import LocalQwenEmbeddingProvider
from app.services.retrieval.hybrid import (
    HybridEvidenceRetriever,
    HybridRetrievalConfig,
)
from app.services.retrieval.remote_providers import (
    SiliconFlowEmbeddingProvider,
    SiliconFlowReranker,
)
from app.services.retrieval.reranker import LocalCrossEncoderReranker
from app.services.retrieval.vector_index import (
    InMemoryVectorIndex,
    PgVectorIndex,
    VectorRecord,
)
from tests.analysis.helpers import make_parsed_document


class FakeEmbeddingProvider:
    """Deterministic tiny embedder keyed by concept keywords."""

    dimension = 4
    concepts = ("license", "iso", "finance", "gpu")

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
        keyword_map = {
            "license": ("营业执照", "登记", "法人", "依法设立", "副本"),
            "iso": ("iso", "质量管理体系", "信息安全管理体系"),
            "finance": ("财务", "审计报告", "资产负债"),
            "gpu": ("gpu", "显存", "算力", "主频"),
        }
        lowered = text.lower()
        values = []
        for concept in self.concepts:
            values.append(1.0 if any(word in lowered for word in keyword_map[concept]) else 0.0)
        if not any(values):
            values[0] = 0.01
        return values

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(str(text)) for text in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._vector(query)


class FailingQueryEmbedder(FakeEmbeddingProvider):
    def embed_query(self, query: str) -> list[float]:
        raise RuntimeError("simulated embedding outage")


class HalfSimilarityEmbedder(FakeEmbeddingProvider):
    def embed_query(self, query: str) -> list[float]:
        return [0.5, 0.8660254, 0.0, 0.0]


class FakeReranker:
    def __init__(self, *, reverse: bool = False, fail: bool = False) -> None:
        self.reverse = reverse
        self.fail = fail
        self.calls = 0

    def describe(self) -> dict[str, Any]:
        return {
            "provider": "fake",
            "task": "reranker",
            "model_id": "fake-reranker",
            "model_revision": "test",
            "device": "cpu",
            "dtype": "float32",
            "max_length": 256,
            "batch_size": 4,
            "local_files_only": True,
            "external_provider_used": False,
        }

    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("simulated reranker outage")
        scores = [float(len(passage) % 7) + 0.1 for passage in passages]
        if self.reverse:
            scores = [10.0 - score for score in scores]
        return scores


def _req(
    name: str,
    description: str,
    source_text: str,
    *,
    category: RequirementCategory = RequirementCategory.qualification,
) -> Requirement:
    return Requirement(
        id="req_p3",
        project_id="proj_1",
        category=category,
        name=name,
        description=description,
        mandatory=True,
        source=EvidenceRef(
            document_id="tender_1",
            page_number=1,
            block_ids=["tender_block"],
            source_text=source_text,
        ),
    )


def _record(
    doc_id: str,
    material_type: MaterialType,
    blocks: list[tuple[str, str]],
    *,
    project_id: str = "proj_1",
    block_types: dict[str, str] | None = None,
    pages: list[list[tuple[str, str]]] | None = None,
) -> MaterialRecord:
    parsed_pages = pages or [blocks]
    return MaterialRecord(
        project_id=project_id,
        document=make_parsed_document(
            doc_id,
            role=DocumentRole.enterprise_material,
            material_type=material_type,
            pages=parsed_pages,
            block_types=block_types,
        ),
    )


def test_hybrid_vector_channel_rescues_lexical_gap_and_isolates_projects() -> None:
    records = [
        _record(
            "local_license",
            MaterialType.business_license,
            [("b1", "企业登记信息 副本 星澜公司")],
        ),
        _record(
            "foreign_license",
            MaterialType.business_license,
            [("b1", "企业登记信息 副本 星澜公司")],
            project_id="proj_other",
        ),
    ]
    requirement = _req("主体资格", "依法设立证明文件", "依法设立证明文件")
    embedder = FakeEmbeddingProvider()
    retriever = HybridEvidenceRetriever(
        records,
        embedder=embedder,
        config=HybridRetrievalConfig(
            bm25_weight=1.0,
            vector_weight=2.0,
            structured_weight=0.0,
            material_type_policy="hard_filter",
            context_window_blocks=0,
            max_candidates_per_document=None,
            vector_standalone_min_score=0.0,
        ),
    )
    baseline_hits = retriever._baseline_index.search(
        project_id="proj_1", requirement=requirement, top_k=6
    )
    assert baseline_hits == []
    hits, trace = retriever.search_with_trace(project_id="proj_1", requirement=requirement, top_k=6)
    assert [hit.document_id for hit in hits] == ["local_license"]
    assert hits[0].channel_hits == ["vector"]
    assert "vector" in trace.channels_enabled
    assert {hit.document_id for hit in hits} == {"local_license"}


def test_hybrid_fuses_bm25_vector_structured_and_reports_components() -> None:
    records = [
        _record(
            "license_doc",
            MaterialType.business_license,
            [("b1", "营业执照 副本 2024 年度 登记信息")],
        ),
        _record(
            "other_doc",
            MaterialType.business_license,
            [("b1", "企业登记信息 副本")],
        ),
    ]
    requirement = _req(
        "营业执照",
        "提供营业执照副本及2024年度登记信息",
        "提供2024年度营业执照副本",
    )
    retriever = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        config=HybridRetrievalConfig(
            bm25_weight=1.0,
            vector_weight=1.0,
            structured_weight=1.0,
            material_type_policy="hard_filter",
            context_window_blocks=0,
            max_candidates_per_document=None,
            vector_standalone_min_score=0.0,
        ),
    )
    hits, trace = retriever.search_with_trace(project_id="proj_1", requirement=requirement, top_k=4)
    assert hits[0].document_id == "license_doc"
    assert set(hits[0].channel_hits) == {"bm25", "vector", "structured"}
    components = hits[0].score_components
    assert "rrf_bm25" in components
    assert "rrf_vector" in components
    assert "rrf_structured" in components
    assert components["total"] == pytest.approx(hits[0].score)
    assert "2024" in hits[0].matched_terms or "营业执照" in hits[0].matched_terms
    assert trace.fused_candidates >= 2


def test_context_expansion_is_same_page_and_diversity_caps_groups() -> None:
    records = [
        _record(
            "doc_a",
            MaterialType.business_license,
            [],
            pages=[
                [
                    ("p1_b1", "页首说明"),
                    ("p1_b2", "营业执照 副本 核心事实"),
                    ("p1_b3", "页尾附注"),
                ],
                [("p2_b1", "第二页营业执照补充")],
            ],
        ),
        _record(
            "doc_b",
            MaterialType.business_license,
            [
                ("b1", "营业执照 表格一"),
                ("b2", "营业执照 表格二"),
                ("b3", "营业执照 表格三"),
            ],
            block_types={"b1": "table", "b2": "table", "b3": "table"},
        ),
    ]
    requirement = _req("营业执照", "提供营业执照副本", "提供营业执照副本")
    retriever = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        config=HybridRetrievalConfig(
            bm25_weight=1.0,
            vector_weight=0.0,
            structured_weight=0.0,
            material_type_policy="hard_filter",
            context_window_blocks=1,
            max_candidates_per_document=2,
            max_candidates_per_document_block_type=1,
            backfill_after_diversity=False,
            top_k=3,
            candidate_pool_k=5,
            rerank_pool_k=5,
        ),
    )
    hits = retriever.search(project_id="proj_1", requirement=requirement, top_k=3)
    doc_a_hits = [hit for hit in hits if hit.document_id == "doc_a"]
    assert doc_a_hits
    anchor = next(hit for hit in doc_a_hits if hit.anchor_block_id == "p1_b2")
    assert anchor.block_ids == ["p1_b1", "p1_b2", "p1_b3"]
    assert "p2_b1" not in anchor.block_ids
    assert anchor.source_text == "页首说明\n营业执照 副本 核心事实\n页尾附注"
    doc_b_hits = [hit for hit in hits if hit.document_id == "doc_b"]
    assert len(doc_b_hits) == 1  # (doc, block_type)=table cap without backfill


def test_reranker_failure_falls_back_and_success_reorders() -> None:
    records = [
        _record(
            "doc_a",
            MaterialType.business_license,
            [("b1", "营业执照 副本 短文本")],
        ),
        _record(
            "doc_b",
            MaterialType.business_license,
            [("b1", "营业执照 副本 更长一些的补充文本")],
        ),
    ]
    requirement = _req("营业执照", "提供营业执照副本", "提供营业执照副本")
    config = HybridRetrievalConfig(
        bm25_weight=1.0,
        vector_weight=0.0,
        structured_weight=0.0,
        material_type_policy="hard_filter",
        context_window_blocks=0,
        max_candidates_per_document=None,
        top_k=2,
        rerank_pool_k=2,
    )
    base = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        config=config,
    )
    base_hits, _ = base.search_with_trace(project_id="proj_1", requirement=requirement, top_k=2)
    failing = FakeReranker(fail=True)
    with_failure = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        config=config,
        reranker=failing,
    )
    failure_hits, failure_trace = with_failure.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=2
    )
    assert [hit.document_id for hit in failure_hits] == [hit.document_id for hit in base_hits]
    assert failure_trace.rerank_applied is False
    assert failure_trace.rerank_error and "simulated reranker outage" in failure_trace.rerank_error
    assert failing.calls == 1

    reordered = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        config=config,
        reranker=FakeReranker(reverse=True),
    )
    reordered_hits, trace = reordered.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=2
    )
    assert trace.rerank_applied is True
    assert trace.rerank_error is None
    assert "rerank" in reordered_hits[0].score_components
    assert reordered_hits[0].score == pytest.approx(reordered_hits[0].score_components["rerank"])


def test_embedding_outage_and_vector_standalone_guard_fall_back_safely() -> None:
    records = [
        _record(
            "license_doc",
            MaterialType.business_license,
            [("b1", "企业登记信息 副本")],
        )
    ]
    requirement = _req("主体资格", "依法设立证明文件", "依法设立证明文件")
    outage = HybridEvidenceRetriever(
        records,
        embedder=FailingQueryEmbedder(),
        config=HybridRetrievalConfig(bm25_weight=1.0, vector_weight=1.0, structured_weight=0.0),
    )
    hits, trace = outage.search_with_trace(project_id="proj_1", requirement=requirement, top_k=3)
    assert hits == []
    assert trace.vector_error and "simulated embedding outage" in trace.vector_error

    # Vector-only hit below standalone guard is dropped when lexical misses.
    gated = HybridEvidenceRetriever(
        records,
        embedder=HalfSimilarityEmbedder(),
        config=HybridRetrievalConfig(
            bm25_weight=1.0,
            vector_weight=1.0,
            structured_weight=0.0,
            material_type_policy="hard_filter",
            vector_standalone_min_score=0.99,
        ),
    )
    gated_hits, gated_trace = gated.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=3
    )
    assert gated_hits == []
    assert gated_trace.vector_standalone_gated >= 1

    ungated = HybridEvidenceRetriever(
        records,
        embedder=HalfSimilarityEmbedder(),
        config=HybridRetrievalConfig(
            bm25_weight=1.0,
            vector_weight=1.0,
            structured_weight=0.0,
            material_type_policy="hard_filter",
            vector_standalone_min_score=-1.0,
        ),
    )
    ungated_hits, _ = ungated.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=3
    )
    assert [hit.document_id for hit in ungated_hits] == ["license_doc"]


def test_in_memory_vector_index_filters_project_and_cascades_deletes() -> None:
    records = [
        VectorRecord(
            project_id="proj_1",
            document_id="doc_a",
            page_number=1,
            block_id="b1",
            material_type="business_license",
            embedding=[1.0, 0.0, 0.0],
        ),
        VectorRecord(
            project_id="proj_1",
            document_id="doc_b",
            page_number=1,
            block_id="b1",
            material_type="certification",
            embedding=[0.0, 1.0, 0.0],
        ),
        VectorRecord(
            project_id="proj_2",
            document_id="doc_c",
            page_number=1,
            block_id="b1",
            material_type="business_license",
            embedding=[1.0, 0.0, 0.0],
        ),
    ]
    index = InMemoryVectorIndex()
    stats = index.build(records)
    assert stats["rows"] == 3
    hits = index.search(project_id="proj_1", query_embedding=[1.0, 0.0, 0.0], top_k=5)
    assert [hit.document_id for hit in hits] == ["doc_a", "doc_b"]
    assert all(hit.document_id != "doc_c" for hit in hits)
    filtered = index.search(
        project_id="proj_1",
        query_embedding=[1.0, 0.0, 0.0],
        top_k=5,
        allowed_material_types={"certification"},
    )
    assert [hit.document_id for hit in filtered] == ["doc_b"]
    assert index.delete_document("doc_a") == 1
    assert index.count() == 2
    assert index.delete_project("proj_1") == 1
    assert index.count() == 1
    assert index.delete_document("missing") == 0


def test_local_providers_import_without_requiring_ml_dependencies() -> None:
    embedding = LocalQwenEmbeddingProvider(model_id="test/embedding")
    description = embedding.describe()
    assert description["local_files_only"] is True
    assert description["external_provider_used"] is False
    reranker = LocalCrossEncoderReranker(model_id="test/reranker")
    reranker_description = reranker.describe()
    assert reranker_description["local_files_only"] is True
    assert reranker_description["external_provider_used"] is False


def test_hybrid_remote_embedding_partial_batch_failure_falls_back_and_isolates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_key = "secret-hybrid-embedding-key"
    records = [
        _record(
            "local_doc",
            MaterialType.business_license,
            [
                ("b1", "营业执照 副本 本地甲"),
                ("b2", "营业执照 副本 本地乙"),
                ("b3", "营业执照 副本 本地丙"),
            ],
        ),
        _record(
            "foreign_doc",
            MaterialType.business_license,
            [("b1", "营业执照 副本 外部甲")],
            project_id="proj_other",
        ),
    ]
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        payload = json.loads(request.content)
        if calls["count"] == 1:
            count = len(payload["input"])
            return httpx.Response(
                200,
                headers={"x-siliconcloud-trace-id": "trace-build-batch-1"},
                json={
                    "data": [
                        {"index": index, "embedding": [1.0, 0.0, 0.0, 0.0]}
                        for index in range(count)
                    ],
                    "usage": {"prompt_tokens": 5, "total_tokens": 5},
                },
            )
        return httpx.Response(
            503,
            json={
                "error": secret_key,
                "query": "query-sensitive-marker",
                "passage": "本地丙",
            },
        )

    provider = SiliconFlowEmbeddingProvider(
        api_key=secret_key,
        base_url="https://mock.siliconflow.invalid/v1",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        batch_size=2,
        max_retries=1,
        retry_backoff_seconds=0.0,
    )
    retriever = HybridEvidenceRetriever(
        records,
        embedder=provider,
        config=HybridRetrievalConfig(
            bm25_weight=1.0,
            vector_weight=1.0,
            structured_weight=0.0,
            material_type_policy="hard_filter",
            context_window_blocks=0,
            max_candidates_per_document=None,
            vector_standalone_min_score=-1.0,
            top_k=3,
            candidate_pool_k=5,
            rerank_pool_k=5,
        ),
    )
    index_stats = retriever.index_stats
    assert index_stats["vector_ready"] is False
    assert index_stats["vector_error"] is not None
    assert "after 2 attempt(s)" in index_stats["vector_error"]
    assert "http_503" in index_stats["vector_error"]
    for secret_value in (secret_key, "本地丙", "query-sensitive-marker"):
        assert secret_value not in index_stats["vector_error"]

    requirement = _req("营业执照", "提供营业执照副本", "提供营业执照副本")
    hits, trace = retriever.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=3
    )
    assert hits
    assert {hit.document_id for hit in hits} == {"local_doc"}
    assert all("foreign_doc" != hit.document_id for hit in hits)
    assert "vector" not in trace.channels_enabled
    assert trace.vector_candidates == 0
    assert trace.vector_error is not None
    assert "http_503" in trace.vector_error
    assert secret_key not in trace.vector_error
    assert json.dumps(trace.to_dict(), ensure_ascii=False).find("本地丙") == -1
    assert secret_key not in caplog.text

    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 2
    assert stats["retries"] == 1
    assert stats["timeouts"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["input_tokens"] == 5
    assert stats["total_tokens"] == 5
    assert stats["billed_units"] == 5


def test_hybrid_remote_reranker_truncates_passages_but_keeps_full_text() -> None:
    records = [
        _record(
            "doc_a",
            MaterialType.business_license,
            [("b1", "营业执照 副本 一段很长的材料文本甲")],
        ),
        _record(
            "doc_b",
            MaterialType.business_license,
            [("b1", "营业执照 副本 另一段很长的材料文本乙")],
        ),
    ]
    requirement = _req(
        "营业执照",
        "提供营业执照副本 查询端不得截断标记-" + ("查" * 30),
        "提供营业执照副本 查询端不得截断标记-" + ("查" * 20),
    )
    config = HybridRetrievalConfig(
        bm25_weight=1.0,
        vector_weight=0.0,
        structured_weight=0.0,
        material_type_policy="hard_filter",
        context_window_blocks=0,
        max_candidates_per_document=None,
        top_k=3,
        candidate_pool_k=5,
        rerank_pool_k=5,
        max_passage_chars=8,
    )
    baseline = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        config=config,
    )
    baseline_hits, _ = baseline.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=3
    )
    assert len(baseline_hits) == 2

    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        payloads.append(payload)
        count = len(payload["documents"])
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "index": count - 1 - index,
                        "relevance_score": float(index + 1),
                    }
                    for index in range(count)
                ],
                "meta": {
                    "tokens": {"input_tokens": 6, "output_tokens": 0},
                    "billed_units": {"input_tokens": 6},
                },
            },
        )

    provider = SiliconFlowReranker(
        api_key="secret-hybrid-reranker-key",
        base_url="https://mock.siliconflow.invalid/v1",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_documents_per_request=64,
    )
    reranked = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        reranker=provider,
        config=config,
    )
    hits, trace = reranked.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=3
    )
    expected_query = " ".join(
        [requirement.name, requirement.description, requirement.source.source_text]
    )
    assert len(payloads) == 1
    assert payloads[0]["query"] == expected_query
    assert "查询端不得截断标记" in payloads[0]["query"]
    assert len(payloads[0]["query"]) > 8
    assert payloads[0]["documents"] == [
        hit.source_text[:8] for hit in baseline_hits
    ]
    assert all(len(document) == 8 for document in payloads[0]["documents"])
    assert trace.rerank_applied is True
    assert trace.rerank_error is None
    assert [hit.document_id for hit in hits] == [
        hit.document_id for hit in baseline_hits
    ]
    assert [hit.source_text for hit in hits] == [
        hit.source_text for hit in baseline_hits
    ]
    assert all(len(hit.source_text) > 8 for hit in hits)
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["successful_requests"] == 1
    assert stats["input_tokens"] == 6
    assert stats["total_tokens"] == 6
    assert stats["billed_units"] == 6


def test_hybrid_remote_reranker_malformed_score_falls_back_and_redacts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_key = "secret-hybrid-reranker-failure"
    passage_marker = "很长的材料原文标记"
    query_marker = "查询原文标记"
    records = [
        _record(
            "doc_a",
            MaterialType.business_license,
            [("b1", f"营业执照 副本 {passage_marker} A")],
        ),
        _record(
            "doc_b",
            MaterialType.business_license,
            [("b1", f"营业执照 副本 {passage_marker} B")],
        ),
    ]
    requirement = _req(
        "营业执照",
        f"提供营业执照副本 {query_marker}",
        f"提供营业执照副本 {query_marker}",
    )
    config = HybridRetrievalConfig(
        bm25_weight=1.0,
        vector_weight=0.0,
        structured_weight=0.0,
        material_type_policy="hard_filter",
        context_window_blocks=0,
        max_candidates_per_document=None,
        top_k=3,
        candidate_pool_k=5,
        rerank_pool_k=5,
    )
    baseline = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        config=config,
    )
    baseline_hits, _ = baseline.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=3
    )

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["query"] == " ".join(
            [requirement.name, requirement.description, requirement.source.source_text]
        )
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "index": 0,
                        "relevance_score": (
                            f"{secret_key} {query_marker} {passage_marker}"
                        ),
                    }
                ]
            },
        )

    provider = SiliconFlowReranker(
        api_key=secret_key,
        base_url="https://mock.siliconflow.invalid/v1",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_retries=0,
    )
    failing = HybridEvidenceRetriever(
        records,
        embedder=FakeEmbeddingProvider(),
        reranker=provider,
        config=config,
    )
    hits, trace = failing.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=3
    )
    assert trace.rerank_applied is False
    assert trace.rerank_error is not None
    assert "non-numeric relevance_score" in trace.rerank_error
    for sensitive in (secret_key, query_marker, passage_marker):
        assert sensitive not in trace.rerank_error
        assert sensitive not in caplog.text
    assert [hit.document_id for hit in hits] == [
        hit.document_id for hit in baseline_hits
    ]
    assert [hit.source_text for hit in hits] == [
        hit.source_text for hit in baseline_hits
    ]
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 0
    assert stats["retries"] == 0
    assert stats["input_tokens"] == 0
    assert stats["total_tokens"] == 0


@pytest.mark.skipif(
    not os.environ.get("P3_TEST_PG_DSN"),
    reason="P3_TEST_PG_DSN not set; optional pgvector integration test",
)
def test_pgvector_index_build_search_filters_and_cleanup() -> None:
    dsn = os.environ["P3_TEST_PG_DSN"]
    records = [
        VectorRecord(
            project_id="proj_1",
            document_id="doc_a",
            page_number=1,
            block_id="b1",
            material_type="business_license",
            embedding=[1.0, 0.0, 0.0],
        ),
        VectorRecord(
            project_id="proj_1",
            document_id="doc_b",
            page_number=1,
            block_id="b1",
            material_type="certification",
            embedding=[0.0, 1.0, 0.0],
        ),
        VectorRecord(
            project_id="proj_2",
            document_id="doc_c",
            page_number=1,
            block_id="b1",
            material_type="business_license",
            embedding=[1.0, 0.0, 0.0],
        ),
    ]
    index = PgVectorIndex(dsn, table_name="p3_test_embeddings", dimension=3)
    try:
        stats = index.build(records, recreate=True, create_hnsw=False)
        assert stats["rows"] == 3
        hits = index.search(
            project_id="proj_1",
            query_embedding=[1.0, 0.0, 0.0],
            top_k=5,
        )
        assert [hit.document_id for hit in hits] == ["doc_a", "doc_b"]
        assert index.count() == 3
        assert index.delete_document("doc_a") == 1
        assert index.delete_project("proj_2") == 1
        assert index.count() == 1
    finally:
        index.drop()
        index.close()
