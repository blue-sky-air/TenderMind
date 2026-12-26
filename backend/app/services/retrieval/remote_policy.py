"""Independent external-processing gate for remote retrieval providers.

LLM/MinerU permission does not imply embedding/reranker permission. This helper
checks every document involved in a remote retrieval experiment before any
network call; an explicit CLI/operator confirmation can override dataset flags
for a controlled test, and the decision is recorded in the evaluation report.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.core.policy import ExternalProcessingDenied, ExternalProcessingTarget


@dataclass(frozen=True)
class ExternalProcessingDecision:
    targets: tuple[str, ...]
    involved_document_ids: tuple[str, ...]
    allowed_document_ids: tuple[str, ...]
    overridden_document_ids: tuple[str, ...]
    confirmed_by_cli: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "targets": list(self.targets),
            "involved_document_ids": list(self.involved_document_ids),
            "allowed_document_ids": list(self.allowed_document_ids),
            "overridden_document_ids": list(self.overridden_document_ids),
            "confirmed_by_cli": self.confirmed_by_cli,
        }


def _doc_id(doc: Any) -> str:
    if isinstance(doc, Mapping):
        return str(doc["document_id"])
    return str(doc.id)


def _doc_allowed(doc: Any) -> bool:
    if isinstance(doc, Mapping):
        if "external_provider_allowed" in doc:
            return bool(doc.get("external_provider_allowed", False))
        targets = doc.get("external_targets") or {}
        if isinstance(targets, Mapping):
            return any(bool(targets.get(target)) for target in ("embedding", "reranker"))
        return bool(doc.get("external_processing_allowed", False))
    targets = getattr(doc, "external_targets", None)
    if targets is not None:
        return targets.any_allowed()
    return bool(doc.external_processing_allowed)


def ensure_remote_processing_gate(
    documents: Sequence[Any] | Iterable[Any],
    involved_document_ids: Iterable[str],
    *,
    targets: Sequence[ExternalProcessingTarget],
    confirmed_by_cli: bool = False,
) -> ExternalProcessingDecision:
    docs_by_id = {_doc_id(doc): doc for doc in documents}
    involved = tuple(sorted({str(doc_id) for doc_id in involved_document_ids}))
    missing = [doc_id for doc_id in involved if doc_id not in docs_by_id]
    if missing:
        raise ValueError(f"unknown document_id(s) in external gate: {missing}")
    allowed: list[str] = []
    unallowed: list[str] = []
    for doc_id in involved:
        if _doc_allowed(docs_by_id[doc_id]):
            allowed.append(doc_id)
        else:
            unallowed.append(doc_id)
    if unallowed and not confirmed_by_cli:
        # Fail closed before any remote provider/network call.
        raise ExternalProcessingDenied(unallowed[0], ",".join(targets))
    return ExternalProcessingDecision(
        targets=tuple(targets),
        involved_document_ids=involved,
        allowed_document_ids=tuple(allowed),
        overridden_document_ids=tuple(unallowed) if confirmed_by_cli else (),
        confirmed_by_cli=bool(confirmed_by_cli),
    )
