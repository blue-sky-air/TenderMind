"""Routing and MinerU adapter conversion tests."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.providers.mineru import MinerUProvider, convert_mineru_payload
from app.services.parsing import (
    DocumentParsingService,
    MinerUNotConfiguredError,
    MinerURequestError,
    MinerUResponseError,
    build_document_parsing_service,
)
from tests.parsing.support import (
    TransportSpy,
    make_middle_zip,
    make_mineru_config,
    make_mineru_handler,
    make_request,
)


def _fixture_provider(
    tmp_path: Path,
    fixture_payloads: dict[str, dict],
    *,
    spy: TransportSpy | None = None,
    **config_overrides: object,
) -> tuple[MinerUProvider, TransportSpy]:
    resolved_spy = spy or TransportSpy(make_mineru_handler(fixture_payloads))
    provider = MinerUProvider(
        make_mineru_config(**config_overrides),
        transport=resolved_spy,
        raw_output_dir=tmp_path,
        sleep=lambda _seconds: None,
    )
    return provider, resolved_spy


def test_authorized_text_pdf_still_prefers_local_pdfplumber(
    tmp_path: Path,
    clean_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    provider, spy = _fixture_provider(tmp_path, mineru_fixture_payloads)
    service = DocumentParsingService(mineru_provider=provider)
    request = make_request(
        clean_pdf,
        document_id="doc_text_authorized",
        allowed=True,
        data_origin="synthetic",
    )

    parsed = service.parse(request)

    assert parsed.parser.provider == "pdfplumber"
    assert parsed.parser.mode == "local"
    assert parsed.parser.external_processing_used is False
    assert spy.call_count == 0


def test_authorized_scanned_pdf_routes_to_mineru(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    provider, spy = _fixture_provider(tmp_path, mineru_fixture_payloads)
    service = DocumentParsingService(mineru_provider=provider)
    request = make_request(
        anomaly_pdf,
        document_id="doc_mineru_fixture",
        allowed=True,
        data_origin="synthetic",
    )

    parsed = service.parse(request)

    assert parsed.parser.provider == "mineru"
    assert parsed.parser.mode == "remote"
    assert parsed.parser.external_processing_used is True
    assert parsed.page_count == 3
    assert spy.call_count == 5
    assert parsed.pages[0].warnings == []
    assert parsed.pages[1].blocks[0].warnings == []


def test_authorized_forced_remote_document_routes_directly_to_mineru(
    tmp_path: Path,
    clean_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    provider, spy = _fixture_provider(tmp_path, mineru_fixture_payloads)
    service = DocumentParsingService(
        mineru_provider=provider,
        force_remote_document_ids={"doc_complex"},
    )
    request = make_request(
        clean_pdf,
        document_id="doc_complex",
        allowed=True,
        data_origin="synthetic",
    )

    parsed = service.parse(request)

    assert parsed.parser.provider == "mineru"
    assert spy.call_count == 5


def test_remote_failure_does_not_fall_back_to_local_success(
    tmp_path: Path,
    anomaly_pdf: Path,
) -> None:
    spy = TransportSpy(
        lambda request: httpx.Response(503, text="service unavailable", request=request)
    )
    provider = MinerUProvider(
        make_mineru_config(max_retries=0),
        transport=spy,
        raw_output_dir=tmp_path,
        sleep=lambda _seconds: None,
    )
    service = DocumentParsingService(mineru_provider=provider)
    request = make_request(anomaly_pdf, document_id="doc_remote_fail", allowed=True)

    with pytest.raises(MinerURequestError) as exc_info:
        service.parse(request)
    assert exc_info.value.code == "mineru_http_error"
    assert spy.call_count == 1


def test_remote_missing_page_does_not_fall_back_to_local_success(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    handler = make_mineru_handler(
        mineru_fixture_payloads,
        middle_payload=mineru_fixture_payloads["middle_missing_page"],
    )
    spy = TransportSpy(handler)
    provider = _fixture_provider(tmp_path, mineru_fixture_payloads, spy=spy)[0]
    service = DocumentParsingService(mineru_provider=provider)
    request = make_request(anomaly_pdf, document_id="doc_remote_gap", allowed=True)

    with pytest.raises(MinerUResponseError) as exc_info:
        service.parse(request)
    assert exc_info.value.code == "mineru_page_gap"


def test_scanned_pdf_without_provider_fails_explicitly(
    anomaly_pdf: Path,
) -> None:
    service = DocumentParsingService()
    request = make_request(anomaly_pdf, document_id="doc_no_provider", allowed=True)
    with pytest.raises(MinerUNotConfiguredError) as exc_info:
        service.parse(request)
    assert exc_info.value.code == "mineru_not_configured"

    default_service = build_document_parsing_service(
        Settings(_env_file=None),
        force_remote_document_ids=["doc_no_config"],
    )
    with pytest.raises(MinerUNotConfiguredError):
        default_service.parse(make_request(anomaly_pdf, document_id="doc_no_config", allowed=True))


def test_adapter_stable_block_ids_and_bbox_warning(
    clean_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    request = make_request(clean_pdf, document_id="doc_adapter", allowed=True)
    payload = mineru_fixture_payloads["middle_json"]
    first = convert_mineru_payload(payload, request=request, expected_page_count=3)
    second = convert_mineru_payload(payload, request=request, expected_page_count=3)
    assert [b.block_id for p in first.pages for b in p.blocks] == [
        b.block_id for p in second.pages for b in p.blocks
    ]

    bad_bbox_payload = {
        "pages": [
            {
                "page_idx": 0,
                "blocks": [
                    {
                        "type": "text",
                        "bbox": [500, 500, 100, 100],
                        "content": "bbox 无效的块",
                    }
                ],
            }
        ]
    }
    converted = convert_mineru_payload(bad_bbox_payload, request=request)
    block = converted.pages[0].blocks[0]
    assert block.bbox is None
    assert any(w.code == "bbox_unusable" for w in block.warnings)
    assert any(
        w.code == "bbox_unusable" and w.block_ids == [block.block_id]
        for w in converted.pages[0].warnings
    )


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        ({}, "mineru_missing_pages"),
        ({"pages": []}, "mineru_missing_pages"),
        (
            {"pages": [{"page_idx": 0, "blocks": []}, {"page_idx": 0, "blocks": []}]},
            "mineru_duplicate_page",
        ),
        (
            {"pages": [{"page_idx": -1, "blocks": []}]},
            "mineru_invalid_page_index",
        ),
        (
            {"pages": [{"page_idx": 0}]},
            "mineru_incomplete_page",
        ),
    ],
)
def test_adapter_fails_closed_on_incomplete_or_bad_page_json(
    clean_pdf: Path,
    payload: dict,
    expected_code: str,
) -> None:
    request = make_request(clean_pdf, document_id="doc_bad_payload", allowed=True)
    with pytest.raises(MinerUResponseError) as exc_info:
        convert_mineru_payload(payload, request=request)
    assert exc_info.value.code == expected_code


def test_adapter_empty_remote_page_gets_warning_and_needs_ocr(clean_pdf: Path) -> None:
    request = make_request(clean_pdf, document_id="doc_empty", allowed=True)
    converted = convert_mineru_payload(
        {"pages": [{"page_idx": 0, "blocks": []}]},
        request=request,
    )
    page = converted.pages[0]
    assert page.needs_ocr is True
    assert any(w.code == "remote_page_empty" for w in page.warnings)
    assert any(w.code == "pages_need_ocr" for w in converted.warnings)


def test_provider_zip_without_middle_json_fails_closed(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    good_handler = make_mineru_handler(mineru_fixture_payloads)
    zip_without_middle = make_middle_zip({"pages": []}, member_name="other.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.host == "cdn.mineru.invalid":
            return httpx.Response(200, content=zip_without_middle, request=request)
        return good_handler(request)

    spy = TransportSpy(handler)
    provider = MinerUProvider(
        make_mineru_config(),
        transport=spy,
        raw_output_dir=tmp_path,
        sleep=lambda _seconds: None,
    )
    request = make_request(anomaly_pdf, document_id="doc_no_middle", allowed=True)
    with pytest.raises(MinerUResponseError) as exc_info:
        provider.parse(request)
    assert exc_info.value.code == "mineru_middle_json_missing"
