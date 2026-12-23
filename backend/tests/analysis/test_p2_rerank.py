from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import httpx

from app.schemas.enums import DocumentRole, MaterialType, RequirementCategory
from app.schemas.evidence import EvidenceRef
from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import MaterialRecord
from app.services.retrieval.p2_rerank import P2RerankerRetriever
from app.services.retrieval.remote_providers import SiliconFlowReranker
from tests.analysis.helpers import make_parsed_document


class ReverseReranker:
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
        return [float(index + 1) for index in range(len(passages))]


class FailingReranker(ReverseReranker):
    def score_pairs(self, query: str, passages: Sequence[str]) -> list[float]:
        raise RuntimeError("simulated outage")


def _records() -> list[MaterialRecord]:
    def rec(doc_id: str, text: str) -> MaterialRecord:
        return MaterialRecord(
            project_id="proj_1",
            document=make_parsed_document(
                doc_id,
                role=DocumentRole.enterprise_material,
                material_type=MaterialType.business_license,
                pages=[[("b1", text)]],
            ),
        )

    return [
        rec("doc_a", "营业执照 副本 名称 甲公司"),
        rec("doc_b", "营业执照 副本 名称 乙公司"),
        rec("doc_c", "营业执照 副本 名称 丙公司"),
    ]


def _requirement() -> Requirement:
    return Requirement(
        id="req_1",
        project_id="proj_1",
        category=RequirementCategory.qualification,
        name="营业执照",
        description="提供营业执照副本",
        mandatory=True,
        source=EvidenceRef(
            document_id="tender_1",
            page_number=1,
            block_ids=["b1"],
            source_text="提供营业执照副本",
        ),
    )


def test_p2_reranker_only_reorders_p2_candidates_and_records_trace() -> None:
    records = _records()
    baseline = P2RerankerRetriever(records, reranker=None, top_k=2, candidate_pool_k=3)
    base_hits, base_trace = baseline.search_with_trace(
        project_id="proj_1", requirement=_requirement()
    )
    assert len(base_hits) == 2
    assert base_trace.rerank_applied is False

    pool = P2RerankerRetriever(records, reranker=None, top_k=3, candidate_pool_k=3)
    pool_hits, _ = pool.search_with_trace(project_id="proj_1", requirement=_requirement())
    reranked = P2RerankerRetriever(
        records,
        reranker=ReverseReranker(),
        top_k=2,
        candidate_pool_k=3,
    )
    hits, trace = reranked.search_with_trace(project_id="proj_1", requirement=_requirement())
    assert trace.rerank_applied is True
    assert trace.rerank_error is None
    assert len(hits) == 2
    # Reverse of the P2 pool; reranking can promote pool candidate #3 into top-2.
    assert [hit.document_id for hit in hits] == [
        pool_hits[2].document_id,
        pool_hits[1].document_id,
    ]
    assert all("rerank" in hit.score_components for hit in hits)
    assert all(hit.source_text for hit in hits)
    trace_dict = trace.to_dict()
    assert trace_dict["rerank_applied"] is True
    assert trace_dict["bm25_trace"]["config_version"] == "scheme_a_v1"
    assert trace_dict["returned"] == 2


def test_p2_reranker_failure_keeps_p2_order_and_isolates_projects() -> None:
    requester = _requirement()
    records = _records()
    rescue = P2RerankerRetriever(records, reranker=None, top_k=3, candidate_pool_k=3)
    expected, _ = rescue.search_with_trace(project_id="proj_1", requirement=requester)
    failing = P2RerankerRetriever(
        records,
        reranker=FailingReranker(),
        top_k=3,
        candidate_pool_k=3,
    )
    hits, trace = failing.search_with_trace(project_id="proj_1", requirement=requester)
    assert [hit.document_id for hit in hits] == [hit.document_id for hit in expected]
    assert trace.rerank_applied is False
    assert trace.rerank_error and "simulated outage" in trace.rerank_error

    foreign = P2RerankerRetriever(
        records,
        reranker=None,
        top_k=3,
        candidate_pool_k=3,
    )
    foreign_hits, foreign_trace = foreign.search_with_trace(
        project_id="proj_other", requirement=requester
    )
    assert foreign_hits == []
    assert foreign_trace.excluded_project == 3


def test_p2_remote_reranker_truncates_passages_but_keeps_full_candidate_text() -> None:
    records = _records()
    requester = _requirement()
    baseline = P2RerankerRetriever(records, reranker=None, top_k=3, candidate_pool_k=3)
    baseline_hits, _ = baseline.search_with_trace(
        project_id="proj_1", requirement=requester
    )
    assert len(baseline_hits) == 3

    payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        payloads.append(payload)
        count = len(payload["documents"])
        results = [
            {"index": index, "relevance_score": float(count - index)}
            for index in range(count)
        ]
        results.reverse()
        return httpx.Response(
            200,
            json={
                "results": results,
                "meta": {
                    "tokens": {"input_tokens": 9, "output_tokens": 0},
                    "billed_units": {"input_tokens": 9},
                },
            },
        )

    provider = SiliconFlowReranker(
        api_key="secret-p2-key",
        base_url="https://mock.siliconflow.invalid/v1",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_documents_per_request=64,
    )
    reranked = P2RerankerRetriever(
        records,
        reranker=provider,
        top_k=3,
        candidate_pool_k=3,
        max_passage_chars=6,
    )
    hits, trace = reranked.search_with_trace(
        project_id="proj_1", requirement=requester
    )
    expected_query = " ".join(
        [
            requester.name,
            requester.description,
            requester.source.source_text,
        ]
    )
    assert len(payloads) == 1
    assert payloads[0]["query"] == expected_query
    assert len(payloads[0]["query"]) > 6
    assert payloads[0]["documents"] == [hit.source_text[:6] for hit in baseline_hits]
    assert all(len(document) == 6 for document in payloads[0]["documents"])
    assert trace.rerank_applied is True
    assert trace.rerank_error is None
    assert [hit.document_id for hit in hits] == [
        hit.document_id for hit in baseline_hits
    ]
    assert [hit.source_text for hit in hits] == [
        hit.source_text for hit in baseline_hits
    ]
    assert all(len(hit.source_text) > 6 for hit in hits)
    assert [hit.score_components["rerank"] for hit in hits] == [3.0, 2.0, 1.0]
    stats = provider.stats()
    assert stats["requests"] == 1
    assert stats["successful_requests"] == 1
    assert stats["input_tokens"] == 9
    assert stats["total_tokens"] == 9
    assert stats["billed_units"] == 9
    assert "secret-p2-key" not in repr(provider.describe())


def test_p2_remote_reranker_failure_falls_back_to_p2_and_isolates_projects() -> None:
    records = _records()
    requester = _requirement()
    baseline = P2RerankerRetriever(records, reranker=None, top_k=3, candidate_pool_k=3)
    expected, _ = baseline.search_with_trace(
        project_id="proj_1", requirement=requester
    )
    calls: list[dict[str, Any]] = []
    secret_key = "secret-p2-failing-key"

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        calls.append(payload)
        documents = payload["documents"]
        if len(documents) == 2:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"index": 1, "relevance_score": 0.5},
                        {"index": 0, "relevance_score": 0.9},
                    ],
                    "meta": {
                        "tokens": {"input_tokens": 11, "output_tokens": 0},
                        "billed_units": {"input_tokens": 11},
                    },
                },
            )
        return httpx.Response(
            503,
            json={
                "error": secret_key,
                "query": payload["query"],
                "passage": documents[0],
            },
        )

    provider = SiliconFlowReranker(
        api_key=secret_key,
        base_url="https://mock.siliconflow.invalid/v1",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_documents_per_request=2,
        max_retries=1,
        retry_backoff_seconds=0.0,
    )
    failing = P2RerankerRetriever(
        records,
        reranker=provider,
        top_k=3,
        candidate_pool_k=3,
    )
    hits, trace = failing.search_with_trace(
        project_id="proj_1", requirement=requester
    )
    assert len(calls) == 3
    assert [hit.document_id for hit in hits] == [
        hit.document_id for hit in expected
    ]
    assert [hit.source_text for hit in hits] == [
        hit.source_text for hit in expected
    ]
    assert trace.rerank_applied is False
    assert trace.p2_candidates == 3
    assert trace.returned == 3
    assert trace.rerank_error is not None
    assert "after 2 attempt(s)" in trace.rerank_error
    assert "http_503" in trace.rerank_error
    assert secret_key not in trace.rerank_error
    assert "营业执照" not in trace.rerank_error
    assert "甲公司" not in trace.rerank_error
    serialized_trace = json.dumps(trace.to_dict(), ensure_ascii=False)
    assert secret_key not in serialized_trace
    assert "甲公司" not in serialized_trace
    stats = provider.stats()
    assert stats["requests"] == 3
    assert stats["successful_requests"] == 1
    assert stats["failures"] == 2
    assert stats["retries"] == 1
    assert stats["timeouts"] == 0
    assert stats["rate_limit_errors"] == 0
    assert stats["input_tokens"] == 11
    assert stats["total_tokens"] == 11
    assert stats["billed_units"] == 11

    foreign_hits, foreign_trace = failing.search_with_trace(
        project_id="proj_other", requirement=requester
    )
    assert foreign_hits == []
    assert foreign_trace.excluded_project == 3
    assert foreign_trace.p2_candidates == 0
    assert foreign_trace.rerank_applied is False
    assert provider.stats()["requests"] == 3
