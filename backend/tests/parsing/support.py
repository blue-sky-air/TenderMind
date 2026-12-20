"""Support helpers for P1-01 parsing tests."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from app.ports import ParseDocumentInput
from app.providers.mineru.config import MinerUConfig
from app.schemas.document import DataPolicy, Document
from app.schemas.project import Project


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def make_request(
    pdf_path: Path,
    *,
    document_id: str = "doc_test",
    project_id: str = "proj_test",
    allowed: bool = False,
    data_origin: str = "synthetic",
    note: str | None = None,
    page_count: int | None = None,
    role: str = "tender",
    material_type: str | None = None,
    file_name: str | None = None,
) -> ParseDocumentInput:
    data = pdf_path.read_bytes() if pdf_path.is_file() else b""
    if allowed and note is None:
        note = "测试显式授权外发（synthetic fixture）。"
    project = Project(id=project_id, name="P1-01 Parsing Test Project")
    document = Document(
        id=document_id,
        project_id=project_id,
        file_name=file_name or pdf_path.name,
        document_role=role,
        material_type=material_type,
        data_origin=data_origin,
        external_processing_allowed=allowed,
        external_processing_note=note,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        storage_path=str(pdf_path),
        page_count=page_count,
    )
    policy = DataPolicy(
        data_origin=document.data_origin,
        external_processing_allowed=document.external_processing_allowed,
        external_processing_note=document.external_processing_note,
    )
    return ParseDocumentInput(
        project=project,
        document=document,
        local_path=pdf_path,
        data_policy=policy,
    )


def make_mineru_config(**overrides: Any) -> MinerUConfig:
    values: dict[str, Any] = {
        "api_url": "https://mineru.test/api/v4",
        "api_key": "test-secret-mineru-key",
        "timeout_seconds": 5.0,
        "max_retries": 1,
        "poll_interval_seconds": 0,
        "poll_max_attempts": 5,
        "retry_backoff_seconds": 0,
    }
    values.update(overrides)
    return MinerUConfig(**values)


def make_middle_zip(payload: dict[str, Any], *, member_name: str = "middle_json.json") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member_name, json.dumps(payload, ensure_ascii=False))
        archive.writestr("full.md", "# synthetic fixture\n")
    return buffer.getvalue()


class TransportSpy(httpx.BaseTransport):
    """Test transport that records every real httpx transport invocation."""

    def __init__(
        self,
        handler: Callable[[httpx.Request], httpx.Response] | None = None,
    ) -> None:
        self.requests: list[httpx.Request] = []
        self._handler = handler

    @property
    def call_count(self) -> int:
        return len(self.requests)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self._handler is None:
            raise AssertionError(f"unexpected HTTP transport call: {request.method} {request.url}")
        return self._handler(request)


def make_mineru_handler(
    fixture_payloads: dict[str, dict[str, Any]],
    *,
    middle_payload: dict[str, Any] | None = None,
    status_sequence: list[dict[str, Any]] | None = None,
) -> Callable[[httpx.Request], httpx.Response]:
    """Build a fixture-backed MinerU handler covering the documented batch flow."""

    submit = fixture_payloads["batch_submit_response"]
    pending = fixture_payloads["batch_status_pending"]
    done = fixture_payloads["batch_status_done"]
    states = list(status_sequence) if status_sequence is not None else [pending, done]
    zip_bytes = make_middle_zip(middle_payload or fixture_payloads["middle_json"])
    poll_index = {"value": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path.endswith("/file-urls/batch"):
            return httpx.Response(200, json=submit, request=request)
        if request.method == "PUT" and request.url.host == "upload.mineru.invalid":
            return httpx.Response(200, text="ok", request=request)
        if request.method == "GET" and "/extract-results/batch/" in path:
            index = min(poll_index["value"], len(states) - 1)
            poll_index["value"] += 1
            return httpx.Response(200, json=states[index], request=request)
        if request.method == "GET" and request.url.host == "cdn.mineru.invalid":
            return httpx.Response(
                200,
                content=zip_bytes,
                headers={"Content-Type": "application/zip"},
                request=request,
            )
        return httpx.Response(
            404, json={"code": 404, "msg": "unexpected fixture path"}, request=request
        )

    return handler
