from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import SecretStr

from app.schemas.document import Document
from app.schemas.enums import DataOrigin, DocumentRole, MaterialType
from app.schemas.parsing import (
    ParsedBlock,
    ParsedDocument,
    ParsedLine,
    ParsedPage,
    ParsedTable,
    ParseMetadata,
    WarningItem,
)
from app.schemas.project import Project

Handler = Callable[[dict[str, Any]], dict[str, Any] | httpx.Response]


def make_settings(
    *,
    configured: bool = True,
    max_retries: int = 2,
    timeout: float = 1.5,
    enable_thinking: bool | None = None,
) -> Any:
    from app.core.config import Settings

    return Settings(
        _env_file=None,
        llm_base_url="https://llm.test.invalid/v1" if configured else None,
        llm_api_key=SecretStr("sk-test-secret-value") if configured else None,
        llm_model="test-model" if configured else None,
        llm_timeout_seconds=timeout,
        llm_max_retries=max_retries,
        llm_enable_thinking=enable_thinking,
    )


def make_project(project_id: str = "proj_1") -> Project:
    return Project(id=project_id, name="测试项目")


def make_document(
    document_id: str,
    *,
    project_id: str = "proj_1",
    role: DocumentRole = DocumentRole.tender,
    material_type: MaterialType | None = None,
    allowed: bool = True,
    note: str | None = None,
    origin: DataOrigin = DataOrigin.synthetic,
) -> Document:
    if note is None and allowed:
        note = "unit test explicit authorization"
    return Document(
        id=document_id,
        project_id=project_id,
        file_name=f"{document_id}.pdf",
        document_role=role,
        material_type=material_type,
        sha256="0" * 64,
        size_bytes=100,
        storage_path=f"data/uploads/{project_id}/{document_id}.pdf",
        data_origin=origin,
        external_processing_allowed=allowed,
        external_processing_note=note,
    )


def make_parsed_document(
    document_id: str,
    *,
    role: DocumentRole = DocumentRole.tender,
    material_type: MaterialType | None = None,
    pages: list[list[tuple[str, str]]],
    block_types: dict[str, str] | None = None,
    block_warnings: dict[str, list[WarningItem]] | None = None,
    table_blocks: set[str] | None = None,
    page_warnings: dict[int, list[WarningItem]] | None = None,
) -> ParsedDocument:
    parsed_pages: list[ParsedPage] = []
    for page_index, page_blocks in enumerate(pages, start=1):
        blocks: list[ParsedBlock] = []
        for block_id, text in page_blocks:
            block_type = (block_types or {}).get(block_id, "text")
            table = (
                ParsedTable(rows=[[cell] for cell in text.splitlines()], bbox=None)
                if block_id in (table_blocks or set())
                else None
            )
            blocks.append(
                ParsedBlock(
                    block_id=block_id,
                    page_number=page_index,
                    block_type=block_type,  # type: ignore[arg-type]
                    text=text,
                    bbox=None,
                    lines=[ParsedLine(text=text)],
                    table=table,
                    warnings=(block_warnings or {}).get(block_id, []),
                )
            )
        parsed_pages.append(
            ParsedPage(
                page_number=page_index,
                printed_page_number=page_index,
                text="\n".join(block.text for block in blocks),
                blocks=blocks,
                warnings=(page_warnings or {}).get(page_index, []),
            )
        )
    return ParsedDocument(
        document_id=document_id,
        file_name=f"{document_id}.pdf",
        document_role=role,
        material_type=material_type,
        page_count=len(parsed_pages),
        pages=parsed_pages,
        parser=ParseMetadata(
            provider="analysis_test_fixture",
            version="1.0",
            mode="local",
            external_processing_used=False,
        ),
    )


def chat_response(
    payload: dict[str, Any] | str,
    *,
    prompt_tokens: int = 10,
    completion_tokens: int = 5,
) -> httpx.Response:
    content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        },
    )


class TransportScript(httpx.BaseTransport):
    """Route responses by prompt_version comment and record every request."""

    def __init__(self, handlers: dict[str, Handler]) -> None:
        self.handlers = handlers
        self.requests: list[dict[str, Any]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        system_prompt = body["messages"][0]["content"]
        user_payload = json.loads(body["messages"][1]["content"])
        record = {
            "url": str(request.url),
            "headers": dict(request.headers),
            "body": body,
            "user_payload": user_payload,
            "system_prompt": system_prompt,
        }
        self.requests.append(record)
        for marker, handler in self.handlers.items():
            if marker in system_prompt:
                response = handler(user_payload)
                if isinstance(response, httpx.Response):
                    return response
                return chat_response(response)
        raise AssertionError(f"no scripted handler for prompt request: {system_prompt[:80]!r}")

    @property
    def call_count(self) -> int:
        return len(self.requests)
