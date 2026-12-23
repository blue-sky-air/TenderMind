"""External processing gate shared by MinerU and LLM providers.

Default is deny. A public real document is not automatically allowed to leave
the machine; only an explicit `external_processing_allowed=true` with an
authorization note permits network calls.
"""

from __future__ import annotations

from typing import Literal

from app.schemas.document import DataPolicy, Document

ExternalProcessingTarget = Literal["mineru", "llm", "embedding", "reranker"]


class ExternalProcessingDenied(PermissionError):
    """Raised before any network call when external processing is not allowed."""

    def __init__(self, document_id: str, target: str) -> None:
        self.document_id = document_id
        self.target = target
        super().__init__(
            f"External processing via {target} denied for document {document_id}: "
            "external_processing_allowed is false"
        )


def ensure_external_processing_allowed(
    subject: Document | DataPolicy,
    *,
    target: ExternalProcessingTarget,
) -> None:
    """Fail closed unless the subject explicitly allows external processing."""

    document_id = (
        getattr(subject, "id", None) or getattr(subject, "document_id", None) or "<unknown>"
    )
    if not subject.external_processing_allowed:
        raise ExternalProcessingDenied(str(document_id), target)
