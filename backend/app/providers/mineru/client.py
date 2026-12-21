"""HTTP client for the MinerU v4 cloud-style asynchronous extraction API.

The flow follows MinerU's public HTTP API structure:
1. ``POST /file-urls/batch`` reserves a batch and returns pre-signed upload URL(s).
2. ``PUT <upload_url>`` uploads the local PDF bytes.
3. ``GET /extract-results/batch/{batch_id}`` is polled until done/failed.
4. ``GET <full_zip_url>`` downloads the result ZIP and its ``middle_json.json``.

All requests are bounded by timeouts and a finite retry count. The client never
logs or includes the Authorization token in error messages.
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ports import ParseDocumentInput
from app.providers.mineru.config import MinerUConfig
from app.services.parsing.errors import (
    MinerURequestError,
    MinerUResponseError,
)

_IN_PROGRESS_STATES = {"pending", "running", "converting", "queued", "waiting-file"}
_MIDDLE_JSON_NAMES = ("middle_json.json", "middle.json")
_LAYOUT_JSON_NAME = "layout.json"


def _basename(name: str) -> str:
    return name.replace("\\", "/").rsplit("/", 1)[-1]


def _collect_table_html(value: Any, parts: list[str]) -> None:
    if isinstance(value, dict):
        html = value.get("html")
        if isinstance(html, str) and html.strip():
            parts.append(html)
        for key, item in value.items():
            if key != "html":
                _collect_table_html(item, parts)
    elif isinstance(value, list):
        for item in value:
            _collect_table_html(item, parts)


def _normalize_real_archive(
    layout_payload: dict[str, Any],
    content_list: list[Any] | None,
) -> dict[str, Any]:
    """Convert current MinerU v4 ``layout.json`` output to the page schema.

    The hosted API currently returns a ZIP with prefixed ``layout.json`` and
    ``*_content_list.json`` files (MinerU 3.x) instead of the legacy
    ``middle_json.json``. Convert it into the same ``pages`` structure consumed
    by the shared adapter without inventing page numbers or bboxes.
    """

    pdf_info = layout_payload.get("pdf_info")
    if not isinstance(pdf_info, list) or not pdf_info:
        raise MinerUResponseError(
            "MinerU layout.json is missing a non-empty pdf_info list",
            code="mineru_missing_pages",
        )

    table_html_by_page: dict[int, list[str]] = {}
    if isinstance(content_list, list):
        for item in content_list:
            if not isinstance(item, dict) or item.get("type") != "table":
                continue
            page_idx = item.get("page_idx")
            html = item.get("table_body")
            if (
                isinstance(page_idx, int)
                and not isinstance(page_idx, bool)
                and isinstance(html, str)
            ):
                if html.strip():
                    table_html_by_page.setdefault(page_idx, []).append(html)

    pages: list[dict[str, Any]] = []
    for index, raw_page in enumerate(pdf_info):
        if not isinstance(raw_page, dict):
            raise MinerUResponseError(
                f"MinerU layout page entry {index} is not an object",
                code="mineru_invalid_page",
            )
        page_idx = raw_page.get("page_idx")
        if isinstance(page_idx, bool) or not isinstance(page_idx, int) or page_idx < 0:
            raise MinerUResponseError(
                f"MinerU layout page entry {index} has an invalid page_idx",
                code="mineru_invalid_page_index",
            )
        page_size = raw_page.get("page_size")
        width: Any = None
        height: Any = None
        if isinstance(page_size, list) and len(page_size) == 2:
            width, height = page_size
        # Current hosted output keeps the complete preprocessed blocks (including
        # full table HTML) in ``preproc_blocks``; ``para_blocks`` can contain
        # deleted table lines for full-page tables. Prefer the complete source
        # and fall back to para_blocks only when preproc_blocks is absent.
        raw_blocks = raw_page.get("preproc_blocks")
        if not isinstance(raw_blocks, list):
            raw_blocks = raw_page.get("para_blocks")
        if not isinstance(raw_blocks, list):
            raise MinerUResponseError(
                f"MinerU layout page_idx {page_idx} is missing a blocks list",
                code="mineru_incomplete_page",
                details={"page_idx": page_idx},
            )
        fallback_tables = list(table_html_by_page.get(page_idx, []))
        blocks: list[dict[str, Any]] = []
        for raw_block in raw_blocks:
            if not isinstance(raw_block, dict):
                raise MinerUResponseError(
                    f"MinerU layout page_idx {page_idx} contains a non-object block",
                    code="mineru_invalid_block",
                )
            raw_type = str(raw_block.get("type") or "text")
            block: dict[str, Any] = {
                "type": raw_type,
                "bbox": raw_block.get("bbox"),
                "bbox_unit": "point",
            }
            if raw_type.strip().lower() in {"table", "table_body"}:
                html_parts: list[str] = []
                _collect_table_html(raw_block, html_parts)
                html = "\n".join(html_parts).strip()
                if not html and fallback_tables:
                    html = fallback_tables.pop(0)
                if html:
                    block["content"] = html
            else:
                lines = raw_block.get("lines")
                if isinstance(lines, list) and lines:
                    block["lines"] = lines
                elif isinstance(raw_block.get("blocks"), list):
                    nested_lines: list[Any] = []
                    for nested in raw_block["blocks"]:
                        if isinstance(nested, dict) and isinstance(nested.get("lines"), list):
                            nested_lines.extend(nested["lines"])
                    if nested_lines:
                        block["lines"] = nested_lines
                elif "content" in raw_block:
                    block["content"] = raw_block["content"]
            blocks.append(block)
        pages.append(
            {
                "page_idx": page_idx,
                "width": width,
                "height": height,
                "bbox_unit": "point",
                "blocks": blocks,
            }
        )

    backend = layout_payload.get("_backend")
    version = layout_payload.get("_version_name")
    version_parts = [
        str(part).strip() for part in (backend, version) if isinstance(part, str) and part.strip()
    ]
    version_text = "mineru-" + "-".join(version_parts) if version_parts else "mineru"
    return {
        "pages": pages,
        "metadata": {"producer": {"version": version_text}},
    }


@dataclass(frozen=True)
class MinerUBatchSubmission:
    batch_id: str
    upload_urls: tuple[str, ...]


@dataclass(frozen=True)
class MinerUTaskStatus:
    batch_id: str
    state: str
    full_zip_url: str | None = None
    error_message: str | None = None
    file_name: str | None = None
    data_id: str | None = None


class MinerUHttpClient:
    """Synchronous httpx client with finite retries and injection for tests."""

    def __init__(
        self,
        config: MinerUConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        client: httpx.Client | None = None,
    ) -> None:
        self._config = config
        self._sleep = sleep
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            timeout = httpx.Timeout(config.timeout_seconds)
            self._client = httpx.Client(
                timeout=timeout,
                transport=transport,
                follow_redirects=True,
            )

    @property
    def config(self) -> MinerUConfig:
        return self._config

    def __enter__(self) -> MinerUHttpClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    # -- Public API operations -------------------------------------------------

    def submit_batch(self, request: ParseDocumentInput) -> MinerUBatchSubmission:
        payload = {
            "enable_formula": self._config.enable_formula,
            "enable_table": self._config.enable_table,
            "language": self._config.language,
            "files": [
                {
                    "name": request.document.file_name,
                    "is_ocr": True,
                    "data_id": request.document.id,
                }
            ],
        }
        response = self._request(
            "POST",
            self._api_url("/file-urls/batch"),
            headers=self._auth_headers(),
            json=payload,
        )
        data = self._envelope_data(response, context="submit")
        batch_id = data.get("batch_id")
        file_urls = data.get("file_urls")
        if not isinstance(batch_id, str) or not batch_id.strip():
            raise MinerUResponseError(
                "MinerU submit response is missing data.batch_id",
                code="mineru_invalid_submit_response",
            )
        if (
            not isinstance(file_urls, list)
            or not file_urls
            or not all(isinstance(url, str) and url.strip() for url in file_urls)
        ):
            raise MinerUResponseError(
                "MinerU submit response is missing data.file_urls",
                code="mineru_invalid_submit_response",
            )
        return MinerUBatchSubmission(batch_id=batch_id.strip(), upload_urls=tuple(file_urls))

    def upload_file(self, upload_url: str, local_path: Path) -> None:
        content = local_path.read_bytes()
        # The pre-signed object-storage URL is signed without a Content-Type
        # header; sending one causes SignatureDoesNotMatch (HTTP 403).
        self._request(
            "PUT",
            upload_url,
            content=content,
        )

    def get_batch_status(
        self,
        batch_id: str,
        *,
        data_id: str | None = None,
        file_name: str | None = None,
    ) -> MinerUTaskStatus:
        response = self._request(
            "GET",
            self._api_url(f"/extract-results/batch/{batch_id}"),
            headers=self._auth_headers(),
        )
        data = self._envelope_data(response, context="status")
        extract_result = data.get("extract_result")
        if not isinstance(extract_result, list) or not extract_result:
            raise MinerUResponseError(
                "MinerU status response has no extract_result entries",
                code="mineru_invalid_status_response",
            )
        candidates = [item for item in extract_result if isinstance(item, dict)]
        if not candidates:
            raise MinerUResponseError(
                "MinerU status response contains no valid extract_result entry",
                code="mineru_invalid_status_response",
            )
        selected = self._select_result(candidates, data_id=data_id, file_name=file_name)
        state = selected.get("state")
        if not isinstance(state, str) or not state.strip():
            raise MinerUResponseError(
                "MinerU status response entry is missing state",
                code="mineru_invalid_status_response",
            )
        zip_url = selected.get("full_zip_url")
        if zip_url is not None and (not isinstance(zip_url, str) or not zip_url.strip()):
            zip_url = None
        err_msg = selected.get("err_msg")
        safe_err = self._safe_text(err_msg) if err_msg else None
        result_state = state.strip().lower()
        if result_state not in _IN_PROGRESS_STATES and result_state not in {"done", "failed"}:
            raise MinerUResponseError(
                f"MinerU status response returned unknown state: {self._safe_text(result_state)}",
                code="mineru_unknown_state",
            )
        return MinerUTaskStatus(
            batch_id=batch_id,
            state=result_state,
            full_zip_url=zip_url.strip() if isinstance(zip_url, str) else None,
            error_message=safe_err,
            file_name=selected.get("file_name")
            if isinstance(selected.get("file_name"), str)
            else None,
            data_id=selected.get("data_id") if isinstance(selected.get("data_id"), str) else None,
        )

    def poll_until_done(
        self,
        batch_id: str,
        *,
        data_id: str | None = None,
        file_name: str | None = None,
    ) -> MinerUTaskStatus:
        for attempt in range(self._config.poll_max_attempts):
            status = self.get_batch_status(batch_id, data_id=data_id, file_name=file_name)
            if status.state == "done":
                if not status.full_zip_url:
                    raise MinerUResponseError(
                        "MinerU task is done but full_zip_url is missing",
                        code="mineru_missing_result_url",
                    )
                return status
            if status.state == "failed":
                detail = status.error_message or "remote task reported failure"
                raise MinerUResponseError(
                    f"MinerU extraction task failed: {detail}",
                    code="mineru_task_failed",
                )
            if attempt + 1 < self._config.poll_max_attempts:
                self._sleep(self._config.poll_interval_seconds)
        raise MinerURequestError(
            f"MinerU task did not finish after {self._config.poll_max_attempts} status poll(s)",
            code="mineru_poll_timeout",
        )

    def download_result(self, result_url: str) -> bytes:
        response = self._request("GET", result_url)
        if not response.content:
            raise MinerUResponseError(
                "MinerU result download returned an empty body",
                code="mineru_empty_result",
            )
        return response.content

    def extract_middle_json(self, zip_bytes: bytes) -> dict[str, Any]:
        try:
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
                names = archive.namelist()

                def _decode_json(member: str) -> Any:
                    raw = archive.read(member)
                    try:
                        return json.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise MinerUResponseError(
                            f"MinerU result file {_basename(member)} is not valid UTF-8 JSON",
                            code="mineru_invalid_json",
                        ) from exc

                selected: str | None = None
                for preferred in _MIDDLE_JSON_NAMES:
                    matches = sorted(name for name in names if _basename(name) == preferred)
                    if matches:
                        selected = matches[0]
                        break
                if selected is not None:
                    parsed = _decode_json(selected)
                    if not isinstance(parsed, dict):
                        raise MinerUResponseError(
                            "MinerU middle JSON top-level value must be an object",
                            code="mineru_invalid_json",
                        )
                    return parsed

                layout_matches = sorted(
                    name
                    for name in names
                    if _basename(name) == _LAYOUT_JSON_NAME
                    or _basename(name).endswith("_layout.json")
                )
                if layout_matches:
                    layout_payload = _decode_json(layout_matches[0])
                    if not isinstance(layout_payload, dict):
                        raise MinerUResponseError(
                            "MinerU layout JSON top-level value must be an object",
                            code="mineru_invalid_json",
                        )
                    content_list: Any = None
                    for name in sorted(names):
                        base = _basename(name)
                        if base.endswith("_content_list.json"):
                            content_list = _decode_json(name)
                            break
                    if content_list is None:
                        for name in sorted(names):
                            if _basename(name) == "content_list.json":
                                content_list = _decode_json(name)
                                break
                    return _normalize_real_archive(
                        layout_payload,
                        content_list if isinstance(content_list, list) else None,
                    )

                raise MinerUResponseError(
                    "MinerU result ZIP does not contain middle_json.json/middle.json "
                    "or layout.json",
                    code="mineru_middle_json_missing",
                )
        except MinerUResponseError:
            raise
        except (zipfile.BadZipFile, OSError, KeyError) as exc:
            raise MinerUResponseError(
                f"MinerU result ZIP is unreadable ({type(exc).__name__})",
                code="mineru_invalid_zip",
            ) from exc

    # -- Internal helpers ------------------------------------------------------

    def _api_url(self, path: str) -> str:
        return f"{self._config.api_url}{path}"

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._config.api_key}",
            "Accept": "application/json",
        }

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise MinerURequestError(
                f"MinerU request URL must use http/https (got {parsed.scheme or 'missing'})",
                code="mineru_invalid_url",
            )
        attempts = self._config.max_retries + 1
        last_error: MinerURequestError | None = None
        for attempt in range(attempts):
            try:
                response = self._client.request(
                    method,
                    url,
                    headers=headers,
                    json=json,
                    content=content,
                    timeout=self._config.timeout_seconds,
                )
            except httpx.TimeoutException:
                last_error = MinerURequestError(
                    f"MinerU {method} request timed out",
                    code="mineru_timeout",
                )
            except httpx.TransportError:
                last_error = MinerURequestError(
                    f"MinerU {method} network request failed",
                    code="mineru_network_error",
                )
            except httpx.RequestError as exc:
                raise MinerURequestError(
                    f"MinerU {method} request could not be built ({type(exc).__name__})",
                    code="mineru_request_invalid",
                ) from exc
            else:
                if 200 <= response.status_code < 300:
                    return response
                status_code = response.status_code
                retryable = status_code == 429 or status_code >= 500
                error = MinerURequestError(
                    f"MinerU {method} request returned HTTP {status_code}",
                    code="mineru_http_error",
                    details={"status_code": status_code},
                )
                if not retryable:
                    raise error
                last_error = error
            if attempt + 1 < attempts:
                self._sleep(self._config.retry_backoff_seconds * (2**attempt))
        assert last_error is not None
        raise last_error

    def _decode_json(self, response: httpx.Response, *, context: str) -> Any:
        try:
            return response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise MinerUResponseError(
                f"MinerU {context} response is not valid JSON",
                code="mineru_invalid_json",
            ) from exc

    def _envelope_data(self, response: httpx.Response, *, context: str) -> dict[str, Any]:
        payload = self._decode_json(response, context=context)
        if not isinstance(payload, dict):
            raise MinerUResponseError(
                f"MinerU {context} response must be a JSON object",
                code="mineru_invalid_response",
            )
        code = payload.get("code")
        if code != 0:
            message = self._safe_text(payload.get("msg"), default="unknown API error")
            raise MinerUResponseError(
                f"MinerU {context} API error (code={self._safe_text(code, default='none')}): "
                f"{message}",
                code="mineru_api_error",
                details={"api_code": code},
            )
        data = payload.get("data")
        if not isinstance(data, dict):
            raise MinerUResponseError(
                f"MinerU {context} response is missing data object",
                code="mineru_invalid_response",
            )
        return data

    @staticmethod
    def _select_result(
        candidates: list[dict[str, Any]],
        *,
        data_id: str | None,
        file_name: str | None,
    ) -> dict[str, Any]:
        if data_id is not None:
            for item in candidates:
                if item.get("data_id") == data_id:
                    return item
        if file_name is not None:
            for item in candidates:
                if item.get("file_name") == file_name:
                    return item
        return candidates[0]

    def _safe_text(self, value: Any, *, default: str = "unspecified") -> str:
        if value is None:
            return default
        text = str(value).strip()
        if self._config.api_key:
            text = text.replace(self._config.api_key, "[redacted]")
        text = " ".join(text.split())
        if not text:
            return default
        return text[:240]
