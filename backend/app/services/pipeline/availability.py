"""Build provider-availability descriptors from deployment settings.

Availability checks never load models or make network calls: local model
availability means a snapshot already exists in the local Hugging Face
cache resolver, remote availability means the corresponding opt-in switch
and credentials are configured.
"""

from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.schemas.pipeline import (
    LLM_ROUTE_LOCAL,
    LLM_ROUTE_REMOTE,
)
from app.services.pipeline.resolver import LLMRouteAvailability, ProviderAvailability
from app.services.retrieval.embedding import _resolve_local_snapshot


def _local_snapshot_available(model_id: str, revision: str | None) -> bool:
    path, _resolved = _resolve_local_snapshot(model_id, revision)
    return bool(path and Path(path).exists())


def build_provider_availability(
    settings: Settings,
    *,
    local_embedding_model: str = "Qwen/Qwen3-Embedding-0.6B",
    local_embedding_revision: str | None = None,
    local_reranker_model: str = "Qwen/Qwen3-Reranker-0.6B",
    local_reranker_revision: str | None = None,
) -> ProviderAvailability:
    return ProviderAvailability(
        mineru_configured=settings.mineru_configured,
        remote_embedding_configured=settings.remote_embedding_configured,
        remote_reranker_configured=settings.remote_reranker_configured,
        local_embedding_available=_local_snapshot_available(
            local_embedding_model, local_embedding_revision
        ),
        local_reranker_available=_local_snapshot_available(
            local_reranker_model, local_reranker_revision
        ),
        llm_routes={
            LLM_ROUTE_REMOTE: LLMRouteAvailability(
                available=settings.llm_configured,
                is_local_endpoint=False,
                tested=True,
            ),
            LLM_ROUTE_LOCAL: LLMRouteAvailability(
                available=settings.llm_local_configured,
                is_local_endpoint=True,
                tested=settings.llm_local_tested,
            ),
        },
    )
