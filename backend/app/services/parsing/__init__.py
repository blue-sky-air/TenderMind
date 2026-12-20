"""Phase 1 document parsing services (P1-01)."""

from __future__ import annotations

from typing import Any

__all__ = [
    "DocumentParsingService",
    "MinerUError",
    "MinerUNotConfiguredError",
    "MinerURequestError",
    "MinerUResponseError",
    "ParsingError",
    "PdfFileNotFoundError",
    "PdfParseError",
    "PdfplumberParser",
    "bbox_from_mineru",
    "bbox_from_normalized_1000",
    "bbox_from_points",
    "build_document_parsing_service",
    "union_bboxes",
]


def __getattr__(name: str) -> Any:
    if name in {
        "bbox_from_mineru",
        "bbox_from_normalized_1000",
        "bbox_from_points",
        "union_bboxes",
    }:
        from app.services.parsing import bbox

        return getattr(bbox, name)
    if name in {
        "MinerUError",
        "MinerUNotConfiguredError",
        "MinerURequestError",
        "MinerUResponseError",
        "ParsingError",
        "PdfFileNotFoundError",
        "PdfParseError",
    }:
        from app.services.parsing import errors

        return getattr(errors, name)
    if name == "PdfplumberParser":
        from app.services.parsing.local_pdfplumber import PdfplumberParser

        return PdfplumberParser
    if name in {"DocumentParsingService", "build_document_parsing_service"}:
        from app.services.parsing import service

        return getattr(service, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
