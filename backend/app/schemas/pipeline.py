"""Project-level modular pipeline profile contracts.

A project stores a *selected* ``PipelineConfig`` (a preset plus optional
per-module overrides).  Resolving that selection against per-document
external-processing consent and provider availability produces an immutable
per-job ``PipelineSnapshot`` whose *effective* config is what the worker
actually executes.  Schema changes here are shared-contract changes: keep
``extra="forbid"`` and update the exported JSON schemas with them.
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ParserMode(StrEnum):
    local_only = "local_only"
    auto = "auto"
    forced_remote = "forced_remote"


class RetrieverKind(StrEnum):
    bm25_scheme_a = "bm25_scheme_a"
    hybrid = "hybrid"


class ModuleRoute(StrEnum):
    none = "none"
    local = "local"
    remote = "remote"


class ConsentConflictPolicy(StrEnum):
    block = "block"
    auto_downgrade = "auto_downgrade"


DEFAULT_QUERY_INSTRUCTION = "为以下招投标要求检索相关的企业材料证据"
QWEN_RERANK_INSTRUCTION = (
    "Given a tender requirement, retrieve passages from enterprise materials "
    "that contain relevant evidence for assessing compliance, whether supporting "
    "or contradicting, especially facts about entities, certificates and validity, "
    "project experience, dates, amounts, personnel and technical parameters."
)
# Remote-tier instruction frozen after dev tuning: explicitly naming
# contradicting decisive evidence raised dev decisive recall from 0.864 to
# 0.970 for the 4B reranker.  The local 0.6B tier keeps the shorter wording.
REMOTE_RERANKER_INSTRUCTION = (
    "Given a tender requirement, retrieve enterprise material passages that "
    "contain decisive evidence for assessing compliance. Passages that "
    "contradict the requirement are equally relevant: expired or wrong-scope "
    "certificates, contract dates before a threshold, amounts below a "
    "threshold, mismatched entity names or credit codes, and technical "
    "parameters below required values must rank highly when present."
)

LOCAL_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-0.6B"
LOCAL_EMBEDDING_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
REMOTE_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-4B"
REMOTE_EMBEDDING_DIMENSIONS = 2560
LOCAL_RERANKER_MODEL = "Qwen/Qwen3-Reranker-0.6B"
LOCAL_RERANKER_REVISION = "e61197ed45024b0ed8a2d74b80b4d909f1255473"
REMOTE_RERANKER_MODEL = "Qwen/Qwen3-Reranker-4B"

LLM_ROUTE_REMOTE = "remote_default"
LLM_ROUTE_LOCAL = "local_default"

PIPELINE_CONFIG_VERSION = 1


class EmbeddingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: ModuleRoute = ModuleRoute.none
    model_id: str | None = None
    dimensions: int | None = Field(default=None, ge=1)
    revision: str | None = None
    query_instruction: str = DEFAULT_QUERY_INSTRUCTION
    max_length: int = Field(default=512, ge=1)
    batch_size: int = Field(default=16, ge=1)

    @model_validator(mode="after")
    def _check_route(self) -> EmbeddingConfig:
        if self.route is ModuleRoute.none:
            if self.model_id is not None:
                raise ValueError("embedding model_id must be null when route is none")
        elif not (self.model_id and self.model_id.strip()):
            raise ValueError("embedding model_id is required when route is not none")
        return self


class RerankerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: ModuleRoute = ModuleRoute.none
    model_id: str | None = None
    revision: str | None = None
    instruction: str = QWEN_RERANK_INSTRUCTION
    max_length: int = Field(default=1024, ge=1)
    batch_size: int = Field(default=8, ge=1)

    @model_validator(mode="after")
    def _check_route(self) -> RerankerConfig:
        if self.route is ModuleRoute.none:
            if self.model_id is not None:
                raise ValueError("reranker model_id must be null when route is none")
        elif not (self.model_id and self.model_id.strip()):
            raise ValueError("reranker model_id is required when route is not none")
        return self


class LLMConfig(BaseModel):
    """LLM selection is a server-registered route id, never an endpoint/key."""

    model_config = ConfigDict(extra="forbid")

    route_id: str = Field(default=LLM_ROUTE_REMOTE, min_length=1)


class RetrievalParams(BaseModel):
    """Frozen hybrid-retrieval parameters shared by the enhanced/quality tiers."""

    model_config = ConfigDict(extra="forbid")

    top_k: int = Field(default=6, ge=1)
    candidate_pool_k: int = Field(default=20, ge=1)
    rrf_k: int = Field(default=60, ge=0)
    bm25_weight: float = Field(default=3.0, ge=0)
    vector_weight: float = Field(default=1.0, ge=0)
    structured_weight: float = Field(default=0.0, ge=0)
    min_bm25_score: float = Field(default=0.05, ge=0)
    vector_min_score: float = Field(default=0.0)
    vector_standalone_min_score: float = Field(default=0.6, ge=-1, le=1)
    context_window_blocks: int = Field(default=1, ge=0)
    max_candidates_per_document: int = Field(default=3, ge=1)
    max_candidates_per_document_block_type: int = Field(default=1, ge=1)
    rerank_pool_k: int = Field(default=12, ge=1)
    rerank_mode: Literal["pure", "rrf_blend"] = "pure"
    rerank_blend_alpha: float = Field(default=1.0, ge=0.0, le=1.0)
    max_passage_chars: int = Field(default=1200, ge=1)
    material_type_policy: str = "hard_filter"
    material_type_prior_weight: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def _check_pools(self) -> RetrievalParams:
        if self.candidate_pool_k < self.top_k:
            raise ValueError("candidate_pool_k must be >= top_k")
        if self.rerank_pool_k < self.top_k:
            raise ValueError("rerank_pool_k must be >= top_k")
        return self


class PipelineConfig(BaseModel):
    """User-selected pipeline configuration stored on a project."""

    model_config = ConfigDict(extra="forbid")

    config_version: int = Field(default=PIPELINE_CONFIG_VERSION, ge=1)
    preset_id: str | None = None
    parser_mode: ParserMode = ParserMode.local_only
    retriever: RetrieverKind = RetrieverKind.bm25_scheme_a
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    reranker: RerankerConfig = Field(default_factory=RerankerConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    consent_conflict_policy: ConsentConflictPolicy = ConsentConflictPolicy.block
    retrieval_params: RetrievalParams = Field(default_factory=RetrievalParams)

    @model_validator(mode="after")
    def _check_combination(self) -> PipelineConfig:
        if (
            self.embedding.route is not ModuleRoute.none
            and self.retriever is not RetrieverKind.hybrid
        ):
            raise ValueError("embedding requires retriever=hybrid")
        if self.embedding.route is ModuleRoute.remote and self.embedding.dimensions is None:
            raise ValueError("remote embedding requires fixed dimensions")
        return self

    def config_hash(self) -> str:
        canonical = json.dumps(
            self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def core_dump(self) -> dict[str, Any]:
        """Config identity excluding preset label and consent-resolution policy."""
        payload = self.model_dump(mode="json")
        payload.pop("preset_id", None)
        payload.pop("consent_conflict_policy", None)
        return payload


class PipelineDowngrade(BaseModel):
    model_config = ConfigDict(extra="forbid")

    module: str = Field(min_length=1)
    from_value: str = Field(min_length=1)
    to_value: str = Field(min_length=1)
    reason_code: str = Field(min_length=1)
    document_ids: list[str] = Field(default_factory=list)


class PipelineBlocker(BaseModel):
    model_config = ConfigDict(extra="forbid")

    module: str = Field(min_length=1)
    target: str | None = None
    document_id: str | None = None
    reason_code: str = Field(min_length=1)
    message: str = Field(min_length=1)


class ProviderDescriptor(BaseModel):
    """Non-sensitive description of one actually-selected module provider."""

    model_config = ConfigDict(extra="forbid")

    module: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    route: str = Field(min_length=1)
    model_id: str | None = None
    dimensions: int | None = Field(default=None, ge=1)
    revision: str | None = None


class PipelineSnapshot(BaseModel):
    """Immutable per-job record of selected vs effective pipeline configuration."""

    model_config = ConfigDict(extra="forbid")

    config_version: int = Field(default=PIPELINE_CONFIG_VERSION, ge=1)
    preset_id: str | None = None
    customized: bool = False
    selected: PipelineConfig
    effective: PipelineConfig
    selected_config_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    effective_config_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    downgrades: list[PipelineDowngrade] = Field(default_factory=list)
    outbound_targets: list[str] = Field(default_factory=list)
    providers: list[ProviderDescriptor] = Field(default_factory=list)

    @property
    def config_hash(self) -> str:
        return self.effective_config_hash


def preset_pipeline_config(preset_id: str) -> PipelineConfig:
    """Return a fresh copy of one of the three frozen benchmark presets."""
    if preset_id == "local_privacy_v1":
        return PipelineConfig(
            preset_id=preset_id,
            parser_mode=ParserMode.local_only,
            retriever=RetrieverKind.bm25_scheme_a,
            embedding=EmbeddingConfig(route=ModuleRoute.none),
            reranker=RerankerConfig(route=ModuleRoute.none),
            llm=LLMConfig(route_id=LLM_ROUTE_REMOTE),
        )
    if preset_id == "local_enhanced_v1":
        return PipelineConfig(
            preset_id=preset_id,
            parser_mode=ParserMode.local_only,
            retriever=RetrieverKind.hybrid,
            embedding=EmbeddingConfig(
                route=ModuleRoute.local,
                model_id=LOCAL_EMBEDDING_MODEL,
                revision=LOCAL_EMBEDDING_REVISION,
                max_length=512,
                batch_size=16,
            ),
            reranker=RerankerConfig(
                route=ModuleRoute.local,
                model_id=LOCAL_RERANKER_MODEL,
                revision=LOCAL_RERANKER_REVISION,
                max_length=1024,
                batch_size=8,
            ),
            llm=LLMConfig(route_id=LLM_ROUTE_REMOTE),
        )
    if preset_id == "remote_quality_v1":
        return PipelineConfig(
            preset_id=preset_id,
            parser_mode=ParserMode.auto,
            retriever=RetrieverKind.hybrid,
            embedding=EmbeddingConfig(
                route=ModuleRoute.remote,
                model_id=REMOTE_EMBEDDING_MODEL,
                dimensions=REMOTE_EMBEDDING_DIMENSIONS,
                max_length=512,
                batch_size=16,
            ),
            reranker=RerankerConfig(
                route=ModuleRoute.remote,
                model_id=REMOTE_RERANKER_MODEL,
                instruction=REMOTE_RERANKER_INSTRUCTION,
                max_length=1024,
                batch_size=64,
            ),
            llm=LLMConfig(route_id=LLM_ROUTE_REMOTE),
            retrieval_params=RetrievalParams(
                rerank_pool_k=20, rerank_mode="rrf_blend", rerank_blend_alpha=0.7
            ),
        )
    raise ValueError(f"unknown pipeline preset: {preset_id}")


PRESET_IDS: tuple[str, ...] = ("local_privacy_v1", "local_enhanced_v1", "remote_quality_v1")


def matching_preset_id(config: PipelineConfig) -> str | None:
    """Return the preset whose core configuration equals ``config``, if any."""
    core = config.core_dump()
    for preset_id in PRESET_IDS:
        if preset_pipeline_config(preset_id).core_dump() == core:
            return preset_id
    return None


def default_pipeline_config() -> PipelineConfig:
    return preset_pipeline_config("local_privacy_v1")
