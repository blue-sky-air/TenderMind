"""Evidence verification against persisted parsed blocks."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult
from app.schemas.parsing import ParsedDocument

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_whitespace(text: str) -> str:
    """Normalize by removing all whitespace for contiguous substring checks."""

    return _WHITESPACE_RE.sub("", text)


class EvidenceValidationError(ValueError):
    """Raised when an EvidenceRef does not match persisted parsed blocks."""


def _index_parsed_documents(
    parsed_documents: Iterable[ParsedDocument] | Mapping[str, ParsedDocument],
) -> dict[str, ParsedDocument]:
    if isinstance(parsed_documents, Mapping):
        return dict(parsed_documents)
    return {document.document_id: document for document in parsed_documents}


def verify_evidence_ref(
    evidence: EvidenceRef,
    parsed_documents: Iterable[ParsedDocument] | Mapping[str, ParsedDocument],
) -> None:
    """Verify document/page/block existence and contiguous source text."""

    documents = _index_parsed_documents(parsed_documents)
    document = documents.get(evidence.document_id)
    if document is None:
        raise EvidenceValidationError(
            f"evidence document_id {evidence.document_id!r} is not in parsed documents"
        )
    if evidence.page_number > document.page_count:
        raise EvidenceValidationError(
            f"evidence page_number {evidence.page_number} is out of range for "
            f"document {document.document_id} (page_count={document.page_count})"
        )
    page = next(
        (page for page in document.pages if page.page_number == evidence.page_number),
        None,
    )
    if page is None:
        raise EvidenceValidationError(
            f"page {evidence.page_number} not found in document {document.document_id}"
        )
    block_index = {block.block_id: index for index, block in enumerate(page.blocks)}
    missing_blocks = [block_id for block_id in evidence.block_ids if block_id not in block_index]
    if missing_blocks:
        raise EvidenceValidationError(
            f"evidence block_ids {missing_blocks!r} not found on page {page.page_number} "
            f"of document {document.document_id}"
        )

    indices = sorted(block_index[block_id] for block_id in evidence.block_ids)
    if indices != list(range(indices[0], indices[-1] + 1)):
        raise EvidenceValidationError(
            "evidence block_ids must reference contiguous blocks on the same page"
        )
    referenced_text = "".join(block.text for block in page.blocks[indices[0] : indices[-1] + 1])
    normalized_source = normalize_whitespace(evidence.source_text)
    if not normalized_source:
        raise EvidenceValidationError(
            "evidence source_text is empty after whitespace normalization"
        )
    if normalized_source not in normalize_whitespace(referenced_text):
        raise EvidenceValidationError(
            f"evidence source_text is not a contiguous substring of referenced blocks on page "
            f"{page.page_number} of document {document.document_id}"
        )


def verify_evidence_refs(
    evidence_refs: Iterable[EvidenceRef],
    parsed_documents: Iterable[ParsedDocument] | Mapping[str, ParsedDocument],
) -> None:
    for evidence in evidence_refs:
        verify_evidence_ref(evidence, parsed_documents)


def verify_match_evidence(
    match: MatchResult,
    parsed_documents: Iterable[ParsedDocument] | Mapping[str, ParsedDocument],
) -> None:
    if match.status.value == "missing" and match.evidence:
        raise EvidenceValidationError("missing match must not cite material evidence")
    if match.status.value not in ("missing", "pending_review") and not match.evidence:
        raise EvidenceValidationError(
            f"status={match.status.value} requires at least one verified evidence reference"
        )
    verify_evidence_refs(match.evidence, parsed_documents)
