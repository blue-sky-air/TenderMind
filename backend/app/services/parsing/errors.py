"""Errors raised by the Phase 1 document parsing pipeline."""

from __future__ import annotations

from typing import Any


class ParsingError(RuntimeError):
    """Base error with a stable, safe code suitable for API/worker mapping."""

    default_code = "parsing_failed"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code or self.default_code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class PdfParseError(ParsingError):
    default_code = "pdf_parse_failed"


class PdfFileNotFoundError(PdfParseError):
    default_code = "pdf_file_not_found"


class MinerUError(ParsingError):
    default_code = "mineru_failed"


class MinerUNotConfiguredError(MinerUError):
    default_code = "mineru_not_configured"


class MinerURequestError(MinerUError):
    default_code = "mineru_request_failed"


class MinerUResponseError(MinerUError):
    default_code = "mineru_response_invalid"
