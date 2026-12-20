"""Remote MinerU provider with explicit external-processing gate and raw output."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from app.core.config import REPO_ROOT, Settings
from app.core.policy import ensure_external_processing_allowed
from app.ports import ParseDocumentInput
from app.providers.mineru.adapter import convert_mineru_payload
from app.providers.mineru.client import MinerUHttpClient
from app.providers.mineru.config import MinerUConfig
from app.schemas.parsing import ParsedDocument
from app.services.parsing.errors import (
    MinerUNotConfiguredError,
    MinerUResponseError,
    PdfFileNotFoundError,
)

DEFAULT_MINERU_RAW_DIR = REPO_ROOT / "data" / "tmp" / "mineru"
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_dir_name(document_id: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", document_id).strip("._")
    return cleaned or "document"


def _write_bytes_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def _write_json_atomic(path: Path, payload: dict) -> None:
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    _write_bytes_atomic(path, serialized.encode("utf-8"))


class MinerUProvider:
    """Remote MinerU adapter.

    The provider checks ``ensure_external_processing_allowed`` before creating
    or using any HTTP transport, so unauthorized documents produce zero network
    calls even when the API is fully configured.
    """

    def __init__(
        self,
        config: MinerUConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        raw_output_dir: Path | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._transport = transport
        self._raw_output_dir = Path(raw_output_dir) if raw_output_dir is not None else None
        self._sleep = sleep

    @property
    def config(self) -> MinerUConfig:
        return self._config

    @classmethod
    def from_settings(cls, settings: Settings, **kwargs: object) -> MinerUProvider:
        return cls(MinerUConfig.from_settings(settings), **kwargs)  # type: ignore[arg-type]

    def parse(
        self,
        request: ParseDocumentInput,
        *,
        expected_page_count: int | None = None,
    ) -> ParsedDocument:
        # Gate first: no config lookup, client construction or network request is allowed
        # for documents without explicit external-processing permission.
        ensure_external_processing_allowed(request.document, target="mineru")
        if not self._config.configured:
            raise MinerUNotConfiguredError(
                "MinerU provider is not configured: set MINERU_API_URL and MINERU_API_KEY",
                code="mineru_not_configured",
            )
        local_path = Path(request.local_path)
        if not local_path.is_file():
            raise PdfFileNotFoundError(
                f"input PDF does not exist: {local_path.name}",
                code="pdf_not_found",
            )

        started = time.perf_counter()
        with MinerUHttpClient(
            self._config,
            transport=self._transport,
            sleep=self._sleep,
        ) as client:
            submission = client.submit_batch(request)
            upload_url = submission.upload_urls[0]
            client.upload_file(upload_url, local_path)
            status = client.poll_until_done(
                submission.batch_id,
                data_id=request.document.id,
                file_name=request.document.file_name,
            )
            if not status.full_zip_url:
                raise MinerUResponseError(
                    "MinerU task finished without a result URL",
                    code="mineru_missing_result_url",
                )
            zip_bytes = client.download_result(status.full_zip_url)
            raw_payload = client.extract_middle_json(zip_bytes)

        raw_dir = (
            self._raw_output_dir if self._raw_output_dir is not None else DEFAULT_MINERU_RAW_DIR
        ) / _safe_dir_name(request.document.id)
        zip_path = raw_dir / "result.zip"
        middle_path = raw_dir / "middle.json"
        meta_path = raw_dir / "task.json"
        _write_bytes_atomic(zip_path, zip_bytes)
        _write_json_atomic(middle_path, raw_payload)
        _write_json_atomic(
            meta_path,
            {
                "batch_id": submission.batch_id,
                "state": status.state,
                "file_name": status.file_name or request.document.file_name,
                "data_id": status.data_id or request.document.id,
            },
        )

        duration_ms = max(0, int(round((time.perf_counter() - started) * 1000)))
        return convert_mineru_payload(
            raw_payload,
            request=request,
            raw_output_path=str(middle_path),
            duration_ms=duration_ms,
            expected_page_count=expected_page_count,
        )
