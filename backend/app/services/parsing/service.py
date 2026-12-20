"""Routing between local pdfplumber parsing and remote MinerU parsing."""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import httpx

from app.core.config import Settings, get_settings
from app.core.policy import ensure_external_processing_allowed
from app.ports import ParseDocumentInput
from app.providers.mineru import MinerUProvider
from app.providers.mineru.config import MinerUConfig
from app.schemas.parsing import ParsedDocument
from app.services.parsing.errors import MinerUNotConfiguredError
from app.services.parsing.local_pdfplumber import PdfplumberParser


class DocumentParsingService:
    """DocumentParserPort implementation with a data-policy-aware route.

    Route rules:
    - Ordinary text PDFs are parsed locally with pdfplumber first.
    - Pages with no text layer and images (scanned pages) require MinerU.
    - Documents listed in ``force_remote_document_ids`` (coordinator-configured
      complex layouts) go straight to MinerU.
    - Any MinerU route checks the external-processing gate before invoking the
      provider; unauthorized/scanned documents fail explicitly and never fall
      back to a fabricated success. Remote failures are not masked by local
      partial results.
    """

    def __init__(
        self,
        *,
        local_parser: PdfplumberParser | None = None,
        mineru_provider: MinerUProvider | None = None,
        force_remote_document_ids: Iterable[str] = (),
    ) -> None:
        self._local_parser = local_parser or PdfplumberParser()
        self._mineru_provider = mineru_provider
        self._force_remote = frozenset(
            str(document_id).strip()
            for document_id in force_remote_document_ids
            if str(document_id).strip()
        )

    def parse(self, request: ParseDocumentInput) -> ParsedDocument:
        if request.document.id in self._force_remote:
            return self._parse_remote(
                request,
                expected_page_count=request.document.page_count,
            )

        local_document = self._local_parser.parse(request)
        needs_remote = any(
            warning.code == "page_no_text_layer"
            for page in local_document.pages
            for warning in page.warnings
        )
        if not needs_remote:
            return local_document
        return self._parse_remote(
            request,
            expected_page_count=local_document.page_count,
        )

    def _parse_remote(
        self,
        request: ParseDocumentInput,
        *,
        expected_page_count: int | None,
    ) -> ParsedDocument:
        # Defense in depth: check before provider lookup/creation as well.
        ensure_external_processing_allowed(request.document, target="mineru")
        if self._mineru_provider is None:
            raise MinerUNotConfiguredError(
                "MinerU provider is not configured: set MINERU_API_URL and MINERU_API_KEY",
                code="mineru_not_configured",
            )
        return self._mineru_provider.parse(
            request,
            expected_page_count=expected_page_count,
        )


def build_document_parsing_service(
    settings: Settings | None = None,
    *,
    mineru_provider: MinerUProvider | None = None,
    raw_output_dir: Path | None = None,
    force_remote_document_ids: Iterable[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> DocumentParsingService:
    """Build the default parser service from Settings/env.

    ``MINERU_FORCE_REMOTE_DOCUMENT_IDS`` (comma separated, optional) lets the
    coordinator force specific complex documents through MinerU without
    modifying P1-00's shared ``.env.example``.
    """

    resolved_settings = settings or get_settings()
    provider = mineru_provider
    if provider is None and resolved_settings.mineru_configured:
        provider = MinerUProvider(
            MinerUConfig.from_settings(resolved_settings),
            transport=transport,
            raw_output_dir=raw_output_dir,
            sleep=sleep,
        )
    if force_remote_document_ids is None:
        raw_ids = os.environ.get("MINERU_FORCE_REMOTE_DOCUMENT_IDS", "")
        force_ids = [part.strip() for part in raw_ids.split(",") if part.strip()]
    else:
        force_ids = list(force_remote_document_ids)
    return DocumentParsingService(
        mineru_provider=provider,
        force_remote_document_ids=force_ids,
    )
