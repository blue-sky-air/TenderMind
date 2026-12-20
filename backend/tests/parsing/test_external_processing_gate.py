"""External-processing gate tests proving zero transport calls unauthorized."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.core.policy import ExternalProcessingDenied
from app.providers.mineru import MinerUProvider
from app.services.parsing import DocumentParsingService
from tests.parsing.support import make_mineru_config, make_request


def _spy_provider(
    tmp_path: Path,
    *,
    calls: list[httpx.Request],
) -> MinerUProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            500,
            json={"code": 500, "msg": "transport must not be called for denied documents"},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    return MinerUProvider(
        make_mineru_config(),
        transport=transport,
        raw_output_dir=tmp_path,
        sleep=lambda _seconds: None,
    )


@pytest.mark.parametrize("data_origin", ["public_real", "synthetic", "user_upload"])
def test_unauthorized_provider_parse_makes_zero_transport_calls(
    tmp_path: Path,
    clean_pdf: Path,
    data_origin: str,
) -> None:
    calls: list[httpx.Request] = []
    provider = _spy_provider(tmp_path, calls=calls)
    request = make_request(
        clean_pdf,
        document_id=f"doc_denied_{data_origin}",
        allowed=False,
        data_origin=data_origin,
    )
    assert request.document.external_processing_allowed is False

    with pytest.raises(ExternalProcessingDenied) as exc_info:
        provider.parse(request)

    assert "mineru" in str(exc_info.value)
    assert calls == []
    assert not (tmp_path / f"doc_denied_{data_origin}").exists()


def test_unauthorized_scanned_document_via_service_makes_zero_transport_calls(
    tmp_path: Path,
    anomaly_pdf: Path,
) -> None:
    calls: list[httpx.Request] = []
    provider = _spy_provider(tmp_path, calls=calls)
    service = DocumentParsingService(mineru_provider=provider)
    request = make_request(
        anomaly_pdf,
        document_id="doc_scan_denied",
        allowed=False,
        data_origin="public_real",
    )

    with pytest.raises(ExternalProcessingDenied):
        service.parse(request)

    assert calls == []
    assert not (tmp_path / "doc_scan_denied").exists()


def test_unauthorized_forced_remote_document_makes_zero_transport_calls(
    tmp_path: Path,
    clean_pdf: Path,
) -> None:
    calls: list[httpx.Request] = []
    provider = _spy_provider(tmp_path, calls=calls)
    service = DocumentParsingService(
        mineru_provider=provider,
        force_remote_document_ids={"doc_forced_denied"},
    )
    request = make_request(
        clean_pdf,
        document_id="doc_forced_denied",
        allowed=False,
        data_origin="user_upload",
    )

    with pytest.raises(ExternalProcessingDenied):
        service.parse(request)

    assert calls == []


def test_unauthorized_text_document_parses_locally_with_zero_transport_calls(
    tmp_path: Path,
    clean_pdf: Path,
) -> None:
    calls: list[httpx.Request] = []
    provider = _spy_provider(tmp_path, calls=calls)
    service = DocumentParsingService(mineru_provider=provider)
    request = make_request(
        clean_pdf,
        document_id="doc_local_ok",
        allowed=False,
        data_origin="public_real",
    )

    parsed = service.parse(request)

    assert parsed.parser.provider == "pdfplumber"
    assert parsed.parser.mode == "local"
    assert parsed.parser.external_processing_used is False
    assert parsed.page_count == 3
    assert calls == []
