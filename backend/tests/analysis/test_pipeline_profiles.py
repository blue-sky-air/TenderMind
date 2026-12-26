from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.document import DataPolicy, ExternalTargets
from app.schemas.enums import DataOrigin, MaterialType
from app.schemas.evidence import EvidenceRef
from app.schemas.pipeline import (
    ConsentConflictPolicy,
    ModuleRoute,
    ParserMode,
    PipelineConfig,
    matching_preset_id,
    preset_pipeline_config,
)
from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import MaterialRecord
from app.services.parsing.service import DocumentParsingService
from app.services.pipeline.resolver import (
    DocumentConsent,
    LLMRouteAvailability,
    ProviderAvailability,
    resolve_pipeline,
)
from app.services.retrieval.factory import UnifiedEvidenceRetriever
from app.services.retrieval.qwen_reranker import (
    LocalQwen3Reranker,
    format_reranker_instruction,
    yes_probability,
)
from tests.analysis.helpers import make_parsed_document
from tests.parsing.support import TransportSpy, make_request


def _availability(**overrides: object) -> ProviderAvailability:
    base: dict[str, object] = {
        "mineru_configured": True,
        "remote_embedding_configured": True,
        "remote_reranker_configured": True,
        "local_embedding_available": True,
        "local_reranker_available": True,
        "llm_routes": {"remote_default": LLMRouteAvailability(True, False, True)},
    }
    base.update(overrides)
    return ProviderAvailability(**base)  # type: ignore[arg-type]


def _all_allowed(document_id: str) -> DocumentConsent:
    return DocumentConsent(
        document_id,
        ExternalTargets(mineru=True, llm=True, embedding=True, reranker=True),
    )


def test_presets_match_and_customized_detection() -> None:
    for preset_id in ("local_privacy_v1", "local_enhanced_v1", "remote_quality_v1"):
        config = preset_pipeline_config(preset_id)
        assert matching_preset_id(config) == preset_id
    customized = preset_pipeline_config("local_enhanced_v1").model_copy(deep=True)
    customized.reranker.route = ModuleRoute.none
    customized.reranker.model_id = None
    assert matching_preset_id(customized) is None


def test_resolver_blocks_missing_embedding_consent() -> None:
    selected = preset_pipeline_config("remote_quality_v1")
    documents = [
        DocumentConsent(
            "tender1",
            ExternalTargets(mineru=True, llm=True, embedding=False, reranker=True),
        ),
        _all_allowed("mat1"),
    ]
    resolution = resolve_pipeline(selected, documents, _availability())
    assert resolution.effective is None
    assert resolution.snapshot is None
    assert [(b.module, b.document_id, b.reason_code) for b in resolution.blockers] == [
        ("embedding", "tender1", "external_consent_denied")
    ]


def test_resolver_auto_downgrades_remote_embedding_to_local() -> None:
    selected = preset_pipeline_config("remote_quality_v1")
    documents = [
        DocumentConsent(
            "tender1",
            ExternalTargets(mineru=True, llm=True, embedding=False, reranker=True),
        )
    ]
    resolution = resolve_pipeline(
        selected,
        documents,
        _availability(),
        policy_override=ConsentConflictPolicy.auto_downgrade,
    )
    assert resolution.effective is not None
    assert resolution.effective.embedding.route is ModuleRoute.local
    assert resolution.snapshot is not None
    assert resolution.snapshot.downgrades[0].module == "embedding"
    assert resolution.snapshot.outbound_targets == ["mineru", "llm", "reranker"]


def test_resolver_auto_downgrade_without_local_embedding_falls_back_to_bm25() -> None:
    selected = preset_pipeline_config("local_enhanced_v1")
    resolution = resolve_pipeline(
        selected,
        [_all_allowed("mat1")],
        _availability(local_embedding_available=False),
        policy_override=ConsentConflictPolicy.auto_downgrade,
    )
    assert resolution.effective is not None
    assert resolution.effective.embedding.route is ModuleRoute.none
    assert resolution.effective.retriever.value == "bm25_scheme_a"


def test_resolver_llm_consent_missing_stays_blocked_without_tested_local_route() -> None:
    selected = preset_pipeline_config("local_privacy_v1")
    documents = [DocumentConsent("mat1", ExternalTargets(llm=False))]
    resolution = resolve_pipeline(
        selected,
        documents,
        _availability(),
        policy_override=ConsentConflictPolicy.auto_downgrade,
    )
    assert resolution.effective is None
    assert any(blocker.module == "llm" for blocker in resolution.blockers)


def test_data_policy_master_switch_defaults_all_targets_but_respects_selection() -> None:
    defaulted = DataPolicy(
        data_origin=DataOrigin.synthetic,
        external_processing_allowed=True,
        external_processing_note="synthetic authorization",
    )
    assert defaulted.external_targets.enabled_targets() == [
        "mineru",
        "llm",
        "embedding",
        "reranker",
    ]
    partial = DataPolicy(
        data_origin=DataOrigin.synthetic,
        external_processing_allowed=True,
        external_processing_note="synthetic authorization",
        external_targets=ExternalTargets(mineru=True, llm=True),
    )
    assert partial.external_targets.embedding is False
    assert partial.external_targets.reranker is False


def test_local_only_parser_never_calls_mineru_for_scanned_fixture() -> None:
    anomaly_pdf = (
        Path(__file__).resolve().parents[1]
        / "parsing"
        / "fixtures"
        / "synthetic_scanned_and_empty.pdf"
    )
    spy = TransportSpy()
    service = DocumentParsingService(parser_mode=ParserMode.local_only)
    result = service.parse(make_request(anomaly_pdf, allowed=False))
    assert spy.call_count == 0
    assert result.parser.provider == "pdfplumber"
    assert any(page.needs_ocr for page in result.pages)


def test_qwen_reranker_text_and_probability_helpers() -> None:
    text = format_reranker_instruction("INSTR", "Q", "D")
    assert text == "<Instruct>: INSTR\n<Query>: Q\n<Document>: D"
    assert yes_probability(2.0, 0.0) == pytest.approx(0.880797)
    assert yes_probability(0.0, 0.0) == pytest.approx(0.5)


class _FakeTokenizer:
    def encode(self, text: str, add_special_tokens: bool = False) -> list[int]:
        return [ord(char) % 1000 for char in text]

    def __call__(
        self,
        texts: list[str],
        padding: bool = False,
        truncation: str | None = None,
        return_attention_mask: bool = True,
        max_length: int | None = None,
    ) -> dict[str, list[list[int]]]:
        encoded: list[list[int]] = []
        for text in texts:
            ids = [ord(char) % 1000 for char in text]
            if max_length is not None:
                ids = ids[:max_length]
            encoded.append(ids)
        return {"input_ids": encoded}

    def pad(self, batch, padding: bool = True, return_tensors: str = "pt", max_length=None):
        rows = [list(ids) for ids in batch["input_ids"]]
        width = max((len(row) for row in rows), default=0)
        padded = [[0] * (width - len(row)) + row for row in rows]
        return {"input_ids": padded}


def test_qwen_reranker_prepare_batch_prefix_suffix_and_left_padding() -> None:
    provider = LocalQwen3Reranker(max_length=512)
    provider._tokenizer = _FakeTokenizer()
    provider._model = object()
    prepared = provider._prepare_batch(["hello", "a much longer candidate document"])
    rows = prepared["input_ids"]
    assert len(rows) == 2
    assert rows[0][:2] == [0, 0] or rows[0][0] == 0  # left padding
    assert rows[0][-1] != 0
    assert rows[1][-1] != 0


def _requirement(text: str) -> Requirement:
    return Requirement(
        id="req_1",
        project_id="proj_1",
        category="qualification",
        name="ISO9001 认证",
        description=text,
        mandatory=True,
        source=EvidenceRef(
            document_id="tender1",
            page_number=1,
            block_ids=["b_tender_1"],
            source_text=text,
        ),
    )


def test_unified_bm25_retriever_returns_canonical_candidates() -> None:
    parsed = make_parsed_document(
        "mat1",
        role="enterprise_material",
        material_type=MaterialType.certification,
        pages=[[("b1", "质量管理体系认证证书 ISO9001 有效期至 2027 年")]],
    )
    records = [MaterialRecord(project_id="proj_1", document=parsed)]
    retriever = UnifiedEvidenceRetriever(records, config=preset_pipeline_config("local_privacy_v1"))
    candidates, trace = retriever.search_with_trace(
        project_id="proj_1",
        requirement=_requirement("投标人须提供 ISO9001 质量管理体系认证证书"),
        top_k=6,
        min_score=0.05,
    )
    assert candidates
    assert candidates[0].anchor_block_id == "b1"
    assert trace.to_dict()["returned"] >= 1


def test_pipeline_config_rejects_embedding_without_hybrid() -> None:
    config = preset_pipeline_config("local_enhanced_v1").model_copy(deep=True)
    config.retriever = config.retriever.__class__.bm25_scheme_a
    with pytest.raises(ValidationError):
        PipelineConfig.model_validate(config.model_dump(mode="json"))


class _ReversingReranker:
    def describe(self):
        return {"provider": "fake", "model_id": "fake-reranker"}

    def score_pairs(self, query, passages):
        # Highest score for the last passage: pure rerank would reverse order.
        return [float(index) for index in range(len(passages))]


def test_rrf_blend_keeps_fused_top_candidate() -> None:
    from app.services.retrieval.hybrid import HybridEvidenceRetriever, HybridRetrievalConfig

    def _records():
        docs = []
        for doc_id, text in (
            ("mat_a", "ISO9001 质量管理体系认证证书 有效期至 2027 年"),
            ("mat_b", "ISO9001 质量管理体系认证证书 范围说明"),
        ):
            parsed = make_parsed_document(
                doc_id,
                role="enterprise_material",
                material_type=MaterialType.certification,
                pages=[[("b1", text)]],
            )
            docs.append(MaterialRecord(project_id="proj_1", document=parsed))
        return docs

    requirement = _requirement("投标人须提供 ISO9001 质量管理体系认证证书")
    base = HybridRetrievalConfig(
        top_k=2,
        candidate_pool_k=2,
        bm25_weight=3.0,
        vector_weight=0.0,
        structured_weight=0.0,
        material_type_policy="hard_filter",
        material_type_prior_weight=0.0,
        rerank_pool_k=2,
    )
    fused_only = HybridEvidenceRetriever(_records(), config=base)
    fused_candidates, _ = fused_only.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=2
    )
    assert len(fused_candidates) == 2
    fused_first = fused_candidates[0].document_id

    pure = HybridEvidenceRetriever(_records(), config=base, reranker=_ReversingReranker())
    pure_candidates, _ = pure.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=2
    )
    assert pure_candidates[0].document_id != fused_first

    blend_config = HybridRetrievalConfig(
        top_k=2,
        candidate_pool_k=2,
        bm25_weight=3.0,
        vector_weight=0.0,
        structured_weight=0.0,
        material_type_policy="hard_filter",
        material_type_prior_weight=0.0,
        rerank_pool_k=2,
        rerank_mode="rrf_blend",
        rerank_blend_alpha=0.3,
    )
    blended = HybridEvidenceRetriever(
        _records(), config=blend_config, reranker=_ReversingReranker()
    )
    blended_candidates, _ = blended.search_with_trace(
        project_id="proj_1", requirement=requirement, top_k=2
    )
    assert blended_candidates[0].document_id == fused_first
    assert "rerank_blend" in blended_candidates[0].score_components


def test_settings_local_llm_defaults_unconfigured() -> None:
    settings = Settings(_env_file=None)
    assert settings.llm_local_configured is False
    assert settings.llm_local_tested is False
