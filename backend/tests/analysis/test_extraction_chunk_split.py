"""Chunk-level failure isolation for the extraction loops (T1 long-output fix)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from app.ports import AnalysisInput
from app.providers.llm.provider import LLMCallResult, LLMRequestError
from app.schemas.enums import DocumentRole, MaterialType
from app.schemas.provider import ProviderRunMeta
from app.services.analysis.engine import AnalysisEngine
from app.services.analysis.llm_schemas import (
    CandidateSelection,
    MaterialExtractionResponse,
    RequirementDraft,
    RequirementExtractionResponse,
)
from tests.analysis.helpers import make_document, make_parsed_document, make_project

_H = "0" * 64


def _run(prompt_version: str, *, success: bool) -> ProviderRunMeta:
    return ProviderRunMeta(
        id=str(uuid.uuid4()),
        provider="scripted",
        model="test-model",
        prompt_version=prompt_version,
        input_hash=_H,
        success=success,
        error_code=None if success else "llm_timeout",
        error_message=None if success else "LLM request timed out",
    )


def _failure(prompt_version: str) -> LLMRequestError:
    return LLMRequestError("LLM request timed out", run=_run(prompt_version, success=False))


class ScriptedProvider:
    """Minimal JSON LLM provider stub with scripted per-call results."""

    provider_name = "scripted"

    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_payload: dict[str, Any],
        prompt_version: str,
        response_model: Any,
        source_documents: Any,
    ) -> LLMCallResult:
        self.calls.append((prompt_version, user_payload))
        value = self._handler(prompt_version, user_payload)
        if isinstance(value, LLMRequestError):
            raise value
        return LLMCallResult(value=value, run=_run(prompt_version, success=True))


_TEXTS = {
    "b1": "投标人须提供有效的营业执照副本扫描件。",
    "b2": "投标人须提交近三个月社保缴纳证明。",
    "b3": "投标人须缴纳投标保证金。",
    "b4": "投标人须提供ISO9001质量管理体系认证证书。",
    "b5": "投标人须提供法定代表人授权委托书。",
}


def _tender(block_ids: list[str]):
    return make_parsed_document(
        "tender_1",
        role=DocumentRole.tender,
        pages=[[(block_id, _TEXTS[block_id]) for block_id in block_ids]],
    )


def _draft(block_id: str) -> RequirementDraft:
    return RequirementDraft(
        name=f"要求{block_id}",
        description=_TEXTS[block_id],
        category="qualification",
        mandatory=True,
        document_id="tender_1",
        page_number=1,
        block_ids=[block_id],
        source_text=_TEXTS[block_id],
    )


def _request(block_ids: list[str], *, material=None) -> tuple[AnalysisInput, dict]:
    tender = _tender(block_ids)
    policies = {"tender_1": make_document("tender_1", allowed=True)}
    if material is not None:
        policies["mat_1"] = make_document(
            "mat_1",
            role=DocumentRole.enterprise_material,
            material_type=MaterialType.project_experience,
            allowed=True,
        )
    return (
        AnalysisInput(
            project=make_project(),
            tender=tender,
            enterprise_materials=[material] if material is not None else [],
            base_date=date(2025, 8, 28),
        ),
        policies,
    )


def _select_all(prompt_version: str, payload: dict) -> Any:
    return CandidateSelection(block_ids=[b["block_id"] for b in payload["candidate_blocks"]])


def test_requirement_extraction_splits_failing_chunks_and_keeps_sub_chunk_drafts() -> None:
    block_ids = ["b1", "b2", "b3", "b4"]
    calls: list[list[str]] = []

    def handler(prompt_version: str, payload: dict) -> Any:
        if prompt_version.startswith("select_requirement"):
            return _select_all(prompt_version, payload)
        if prompt_version.startswith("extract_requirements"):
            blocks = payload["selected_blocks"]
            ids = [b["block_id"] for b in blocks]
            calls.append(ids)
            if len(blocks) > 2:
                return _failure(prompt_version)
            return RequirementExtractionResponse(
                requirements=[_draft(block_id) for block_id in ids]
            )
        raise AssertionError(f"unexpected prompt {prompt_version}")

    request, policies = _request(block_ids)
    provider = ScriptedProvider(handler)
    engine = AnalysisEngine(provider, document_policies=policies)
    requirements, runs, diagnostics = engine.extract_requirements(request)

    assert {req.source.block_ids[0] for req in requirements} == set(block_ids)
    assert len(requirements) == 4
    assert diagnostics.chunk_split_count >= 1
    assert diagnostics.chunk_skipped == []
    assert [ids for ids in calls if len(ids) <= 2] == [["b1", "b2"], ["b3", "b4"]]
    assert any(run.success is False for run in runs), "failed attempt run meta is retained"
    assert all(run.prompt_version for run in runs)


def test_requirement_extraction_skips_only_the_poisoned_single_block() -> None:
    block_ids = ["b1", "b2", "b3", "b4", "b5"]

    def handler(prompt_version: str, payload: dict) -> Any:
        if prompt_version.startswith("select_requirement"):
            return _select_all(prompt_version, payload)
        if prompt_version.startswith("extract_requirements"):
            ids = [b["block_id"] for b in payload["selected_blocks"]]
            if "b3" in ids:
                return _failure(prompt_version)
            return RequirementExtractionResponse(
                requirements=[_draft(block_id) for block_id in ids]
            )
        raise AssertionError(f"unexpected prompt {prompt_version}")

    request, policies = _request(block_ids)
    engine = AnalysisEngine(ScriptedProvider(handler), document_policies=policies)
    requirements, _runs, diagnostics = engine.extract_requirements(request)

    produced = {req.source.block_ids[0] for req in requirements}
    assert produced == set(block_ids) - {"b3"}
    assert diagnostics.chunk_split_count >= 1
    assert len(diagnostics.chunk_skipped) == 1
    assert "extract_requirements" in diagnostics.chunk_skipped[0]
    assert "b3" in diagnostics.chunk_skipped[0]
    assert "pages=1" in diagnostics.chunk_skipped[0]


def test_material_extraction_splits_failing_chunks_and_merges_sub_chunk_facts() -> None:
    material = make_parsed_document(
        "mat_1",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.project_experience,
        pages=[[(block_id, _TEXTS[block_id]) for block_id in ["b1", "b2", "b3", "b4"]]],
    )

    def handler(prompt_version: str, payload: dict) -> Any:
        if prompt_version.startswith("extract_material_facts"):
            ids = [b["block_id"] for b in payload["blocks"]]
            if len(ids) > 2:
                return _failure(prompt_version)
            return MaterialExtractionResponse(
                document_id="mat_1", notes=[f"note-{block_id}" for block_id in ids]
            )
        raise AssertionError(f"unexpected prompt {prompt_version}")

    request, policies = _request([], material=material)
    engine = AnalysisEngine(ScriptedProvider(handler), document_policies=policies)
    extractions, _runs, diagnostics = engine.extract_materials(request)

    assert set(extractions["mat_1"].notes) == {
        "note-b1", "note-b2", "note-b3", "note-b4",
    }
    assert diagnostics.chunk_split_count >= 1
    assert diagnostics.material_chunks == 3  # 1 failing big chunk + 2 successful sub-chunks
    assert diagnostics.chunk_skipped == []


def test_non_provider_errors_are_not_swallowed_by_split_fallback() -> None:
    def handler(prompt_version: str, payload: dict) -> Any:
        if prompt_version.startswith("select_requirement"):
            return _select_all(prompt_version, payload)
        if prompt_version.startswith("extract_requirements"):
            raise ValueError("engine bug, not an LLM failure")
        raise AssertionError(f"unexpected prompt {prompt_version}")

    request, policies = _request(["b1", "b2"])
    engine = AnalysisEngine(ScriptedProvider(handler), document_policies=policies)
    try:
        engine.extract_requirements(request)
    except ValueError as exc:
        assert "engine bug" in str(exc)
    else:
        raise AssertionError("non-LLMRequestError must propagate")
