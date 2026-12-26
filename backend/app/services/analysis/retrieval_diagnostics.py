"""Helpers for building non-sensitive production retrieval diagnostics.

The production analysis path records one snapshot per requirement after a
successful analysis completes. The snapshot combines the existing
``RetrievalTrace`` diagnostic fields with candidate locators, configuration
identity and structured citation recheck counts. It never includes query text,
candidate/passage text, OCR text or evidence excerpts.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.schemas.retrieval_diagnostics import CandidateDiagnostic
from app.services.analysis.retrieval import RetrievalConfig, RetrievedCandidate

PRODUCTION_RETRIEVAL_MIN_SCORE = 0.05
RETRIEVAL_IMPLEMENTATION_PATH = Path(__file__).resolve().with_name("retrieval.py")


@dataclass(frozen=True)
class RetrievalConfigIdentity:
    """Explicitly separated policy vs combined retrieval configuration identity."""

    config_version: str
    retrieval_policy_hash: str
    retrieval_config_hash: str
    implementation_sha256: str | None
    release_version: str | None
    top_k: int
    min_score: float
    facts_summary_enabled: bool
    facts_version: str | None
    missing_fields: dict[str, str] = field(default_factory=dict)


@dataclass
class RequirementRetrievalDiagnostic:
    """In-memory diagnostic snapshot for one requirement in one analysis job."""

    requirement_id: str
    match_id: str | None
    requirement_category: str
    requirement_mandatory: bool
    route: str
    config: RetrievalConfigIdentity
    latency_ms: int = 0
    trace: dict[str, Any] | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    citation: dict[str, Any] | None = None


def _sha256_file(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _canonical_sha256(payload: Any) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_retrieval_config_identity(
    config: RetrievalConfig,
    *,
    top_k: int,
    min_score: float,
    facts_summary_enabled: bool,
    facts_version: str | None,
    implementation_path: Path | None = None,
    release_version: str | None = None,
    extra_payload: dict[str, Any] | None = None,
) -> RetrievalConfigIdentity:
    """Build distinct policy/config hashes and record unavailable fields.

    ``retrieval_policy_hash`` covers only the versioned retrieval policy
    (``RetrievalConfig.config_hash``). ``retrieval_config_hash`` covers the
    complete production identity: policy, top_k/min_score, implementation
    source hash, facts_summary switch/version and release version when present.
    Missing values are never fabricated; their stable reasons are stored in
    ``missing_fields``.
    """

    missing_fields: dict[str, str] = {}
    impl_path = implementation_path or RETRIEVAL_IMPLEMENTATION_PATH
    implementation_sha256 = _sha256_file(impl_path)
    if implementation_sha256 is None:
        missing_fields["implementation_sha256"] = "implementation_file_unavailable"

    if release_version is None:
        # The repository has no release/version setting for the analysis
        # process; only the implementation file hash is reliably available.
        missing_fields["release_version"] = "release_version_not_configured"

    effective_facts_version = facts_version if facts_summary_enabled else None
    if facts_summary_enabled and not effective_facts_version:
        missing_fields["facts_version"] = "facts_version_unavailable"

    policy_hash = config.config_hash
    combined_payload = {
        "schema": "production_retrieval_config_v1",
        "config_version": config.version,
        "retrieval_policy_hash": policy_hash,
        "retrieval_policy": config.to_dict(),
        "implementation_sha256": implementation_sha256,
        "release_version": release_version,
        "top_k": int(top_k),
        "min_score": float(min_score),
        "facts_summary_enabled": bool(facts_summary_enabled),
        "facts_version": effective_facts_version,
        "missing_fields": dict(missing_fields),
        "extra": dict(extra_payload or {}),
    }
    return RetrievalConfigIdentity(
        config_version=config.version,
        retrieval_policy_hash=policy_hash,
        retrieval_config_hash=_canonical_sha256(combined_payload),
        implementation_sha256=implementation_sha256,
        release_version=release_version,
        top_k=int(top_k),
        min_score=float(min_score),
        facts_summary_enabled=bool(facts_summary_enabled),
        facts_version=effective_facts_version,
        missing_fields=missing_fields,
    )


def candidate_diagnostic(candidate: RetrievedCandidate, rank: int) -> dict[str, Any]:
    """Serialize one candidate locator/score summary without source_text."""

    model = CandidateDiagnostic(
        rank=rank,
        document_id=candidate.document_id,
        page_number=candidate.page_number,
        block_ids=list(candidate.block_ids),
        anchor_block_id=candidate.anchor_block_id,
        anchor_block_type=candidate.anchor_block_type,
        material_type=candidate.material_type.value,
        score=float(candidate.score),
        score_components={
            str(key): float(value) for key, value in candidate.score_components.items()
        },
        matched_terms=list(candidate.matched_terms),
        channel_hits=list(candidate.channel_hits),
        context_expanded=bool(candidate.context_expanded),
    )
    return model.model_dump(mode="json")


def build_candidate_diagnostics(
    candidates: list[RetrievedCandidate],
) -> list[dict[str, Any]]:
    return [
        candidate_diagnostic(candidate, rank)
        for rank, candidate in enumerate(candidates, start=1)
    ]
