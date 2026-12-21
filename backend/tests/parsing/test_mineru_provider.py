"""P1-01 MinerU fixture-backed provider tests (no real network)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.providers.mineru import (
    MINERU_ATTRIBUTION,
    MinerUConfig,
    MinerUHttpClient,
    MinerUProvider,
)
from app.services.parsing import (
    MinerUNotConfiguredError,
    MinerURequestError,
    MinerUResponseError,
)
from tests.parsing.support import (
    TransportSpy,
    make_middle_zip,
    make_mineru_config,
    make_mineru_handler,
    make_request,
)


def _provider(
    tmp_path: Path,
    spy: TransportSpy,
    **config_overrides: object,
) -> MinerUProvider:
    return MinerUProvider(
        make_mineru_config(**config_overrides),
        transport=spy,
        raw_output_dir=tmp_path,
        sleep=lambda _seconds: None,
    )


def test_mineru_fixture_flow_converts_pages_bboxes_tables_and_saves_raw(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    spy = TransportSpy(make_mineru_handler(mineru_fixture_payloads))
    provider = _provider(tmp_path, spy)
    request = make_request(
        anomaly_pdf,
        document_id="doc_mineru_fixture",
        allowed=True,
        data_origin="synthetic",
    )
    parsed = provider.parse(request, expected_page_count=3)

    assert parsed.page_count == 3
    assert [page.page_number for page in parsed.pages] == [1, 2, 3]
    assert parsed.parser.provider == "mineru"
    assert parsed.parser.version == "4.4.6-fixture"
    assert parsed.parser.mode == "remote"
    assert parsed.parser.external_processing_used is True
    assert parsed.parser.duration_ms is not None
    assert parsed.parser.raw_output_path is not None
    raw_path = Path(parsed.parser.raw_output_path)
    assert raw_path == tmp_path / "doc_mineru_fixture" / "middle.json"
    assert raw_path.is_file()
    assert (tmp_path / "doc_mineru_fixture" / "result.zip").is_file()
    assert (tmp_path / "doc_mineru_fixture" / "task.json").is_file()

    page1, page2, page3 = parsed.pages
    assert page1.blocks[0].block_type == "heading"
    assert page1.blocks[0].block_id == "block_0001_0000"
    assert page1.blocks[0].bbox is not None
    assert page1.blocks[0].bbox.x0 == 100
    assert page1.blocks[1].lines
    assert page1.blocks[1].lines[0].bbox is not None

    table_blocks = [block for block in page2.blocks if block.block_type == "table"]
    assert len(table_blocks) == 1
    table_block = table_blocks[0]
    assert table_block.table is not None
    assert table_block.table.rows == [
        ["评审因素", "分值"],
        ["营业执照", "资格性"],
        ["同类业绩", "10分"],
    ]
    assert table_block.table.bbox == table_block.bbox

    # Page 3 fixture has raw point bbox with page size 600x800 -> normalized 0..1000.
    assert page3.blocks[0].bbox is not None
    assert page3.blocks[0].bbox.model_dump(exclude={"origin", "unit"}) == {
        "x0": 100.0,
        "y0": 100.0,
        "x1": 500.0,
        "y1": 150.0,
    }

    # Requests: submit, upload PUT, poll pending, poll done, download result.
    assert spy.call_count == 5
    submit_request, upload_request, poll1, poll2, download_request = spy.requests
    assert submit_request.method == "POST"
    assert submit_request.headers["authorization"] == "Bearer test-secret-mineru-key"
    assert upload_request.method == "PUT"
    assert upload_request.url.host == "upload.mineru.invalid"
    assert "authorization" not in upload_request.headers
    assert "content-type" not in upload_request.headers
    assert upload_request.content == anomaly_pdf.read_bytes()
    assert poll1.method == poll2.method == "GET"
    assert poll1.headers["authorization"] == "Bearer test-secret-mineru-key"
    assert download_request.url.host == "cdn.mineru.invalid"
    assert "authorization" not in download_request.headers


def test_mineru_missing_page_fails_closed(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    handler = make_mineru_handler(
        mineru_fixture_payloads,
        middle_payload=mineru_fixture_payloads["middle_missing_page"],
    )
    spy = TransportSpy(handler)
    provider = _provider(tmp_path, spy)
    request = make_request(anomaly_pdf, document_id="doc_gap", allowed=True)
    with pytest.raises(MinerUResponseError) as exc_info:
        provider.parse(request, expected_page_count=3)
    assert exc_info.value.code == "mineru_page_gap"
    assert "missing=[1]" in str(exc_info.value)
    # Raw output was preserved for debugging even though contract conversion failed.
    assert (tmp_path / "doc_gap" / "middle.json").is_file()


def test_mineru_expected_page_count_mismatch_fails_closed(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    spy = TransportSpy(make_mineru_handler(mineru_fixture_payloads))
    provider = _provider(tmp_path, spy)
    request = make_request(anomaly_pdf, document_id="doc_count", allowed=True)
    with pytest.raises(MinerUResponseError) as exc_info:
        provider.parse(request, expected_page_count=4)
    assert exc_info.value.code == "mineru_page_count_mismatch"


def test_mineru_api_error_response_fixture(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    error_payload = mineru_fixture_payloads["batch_submit_error"]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=error_payload, request=request)

    spy = TransportSpy(handler)
    provider = _provider(tmp_path, spy)
    request = make_request(anomaly_pdf, document_id="doc_api_error", allowed=True)
    with pytest.raises(MinerUResponseError) as exc_info:
        provider.parse(request)
    assert exc_info.value.code == "mineru_api_error"
    assert "synthetic invalid request" in str(exc_info.value)
    assert "test-secret-mineru-key" not in str(exc_info.value)
    assert spy.call_count == 1


def test_mineru_http_500_retries_are_finite_and_key_is_not_leaked(
    tmp_path: Path,
    anomaly_pdf: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal error", request=request)

    spy = TransportSpy(handler)
    provider = _provider(tmp_path, spy, max_retries=2)
    request = make_request(anomaly_pdf, document_id="doc_http_error", allowed=True)
    with pytest.raises(MinerURequestError) as exc_info:
        provider.parse(request)
    assert exc_info.value.code == "mineru_http_error"
    assert exc_info.value.details["status_code"] == 500
    assert spy.call_count == 3
    assert "test-secret-mineru-key" not in str(exc_info.value)


def test_mineru_timeout_retries_are_finite(
    tmp_path: Path,
    anomaly_pdf: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("fixture timeout", request=request)

    spy = TransportSpy(handler)
    provider = _provider(tmp_path, spy, max_retries=1)
    request = make_request(anomaly_pdf, document_id="doc_timeout", allowed=True)
    with pytest.raises(MinerURequestError) as exc_info:
        provider.parse(request)
    assert exc_info.value.code == "mineru_timeout"
    assert spy.call_count == 2


def test_mineru_poll_timeout(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    pending = mineru_fixture_payloads["batch_status_pending"]
    spy = TransportSpy(make_mineru_handler(mineru_fixture_payloads, status_sequence=[pending]))
    provider = _provider(tmp_path, spy, poll_max_attempts=2, poll_interval_seconds=0.01)
    request = make_request(anomaly_pdf, document_id="doc_poll_timeout", allowed=True)
    with pytest.raises(MinerURequestError) as exc_info:
        provider.parse(request)
    assert exc_info.value.code == "mineru_poll_timeout"
    # submit + upload + two status polls
    assert spy.call_count == 4


def test_mineru_failed_task_status_is_reported_safely(
    tmp_path: Path,
    anomaly_pdf: Path,
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    failed_status = {
        "code": 0,
        "msg": "ok",
        "data": {
            "batch_id": "batch_fixture_001",
            "extract_result": [
                {
                    "file_name": anomaly_pdf.name,
                    "state": "failed",
                    "err_msg": "fixture failure test-secret-mineru-key",
                    "data_id": "doc_failed_task",
                }
            ],
        },
    }
    spy = TransportSpy(
        make_mineru_handler(mineru_fixture_payloads, status_sequence=[failed_status])
    )
    provider = _provider(tmp_path, spy)
    request = make_request(anomaly_pdf, document_id="doc_failed_task", allowed=True)
    with pytest.raises(MinerUResponseError) as exc_info:
        provider.parse(request)
    assert exc_info.value.code == "mineru_task_failed"
    assert "[redacted]" in str(exc_info.value)
    assert "test-secret-mineru-key" not in str(exc_info.value)


def test_mineru_result_zip_without_middle_json_fails_closed(
    tmp_path: Path,
    anomaly_pdf: Path,
) -> None:
    config = make_mineru_config()
    empty_zip = b"not a zip"
    with MinerUHttpClient(config) as client:
        with pytest.raises(MinerUResponseError) as exc_info:
            client.extract_middle_json(empty_zip)
        assert exc_info.value.code == "mineru_invalid_zip"

    python_zip = make_middle_zip({"pages": []}, member_name="unrelated.json")
    with MinerUHttpClient(config) as client:
        with pytest.raises(MinerUResponseError) as exc_info:
            client.extract_middle_json(python_zip)
        assert exc_info.value.code == "mineru_middle_json_missing"


def test_mineru_status_check_returns_normalized_state(
    mineru_fixture_payloads: dict[str, dict],
) -> None:
    done_payload = mineru_fixture_payloads["batch_status_done"]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=done_payload, request=request)

    transport = httpx.MockTransport(handler)
    with MinerUHttpClient(make_mineru_config(), transport=transport) as client:
        status = client.get_batch_status(
            "batch_fixture_001",
            data_id="doc_mineru_fixture",
            file_name="synthetic_scanned_and_empty.pdf",
        )
    assert status.state == "done"
    assert status.full_zip_url == "https://cdn.mineru.invalid/result_fixture_001.zip"
    assert status.data_id == "doc_mineru_fixture"


def test_mineru_missing_configuration_and_attribution() -> None:
    settings = Settings(_env_file=None)
    assert settings.mineru_configured is False
    with pytest.raises(MinerUNotConfiguredError) as exc_info:
        MinerUConfig.from_settings(settings)
    assert exc_info.value.code == "mineru_not_configured"
    assert "MinerU" in MINERU_ATTRIBUTION
    assert "opendatalab" in MINERU_ATTRIBUTION
    assert "test-secret-mineru-key" not in repr(make_mineru_config())
