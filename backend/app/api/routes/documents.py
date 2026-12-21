"""Document upload and listing endpoints."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError

from app.api.deps import AppSettings, DbSession
from app.core.errors import UnprocessableError, validation_error_details
from app.schemas.api import DocumentUploadMetadata
from app.schemas.document import Document
from app.schemas.enums import DataOrigin, DocumentRole
from app.services.projects import documents as document_service

router = APIRouter(tags=["documents"])


def _build_upload_metadata(
    *,
    metadata_json: str | None,
    data_origin: DataOrigin | None,
    document_role: DocumentRole | None,
    external_processing_allowed: bool,
    external_processing_note: str | None,
    material_type: str | None,
) -> DocumentUploadMetadata:
    if metadata_json:
        try:
            payload = json.loads(metadata_json)
        except json.JSONDecodeError as exc:
            raise UnprocessableError(
                "validation_error",
                "上传元数据不是有效 JSON",
                details={"errors": [{"loc": ["metadata"], "msg": "invalid JSON", "type": "json"}]},
            ) from exc
        if not isinstance(payload, dict):
            raise UnprocessableError(
                "validation_error",
                "上传元数据必须为 JSON 对象",
                details={
                    "errors": [{"loc": ["metadata"], "msg": "object required", "type": "dict"}]
                },
            )
        try:
            return DocumentUploadMetadata.model_validate(payload)
        except ValidationError as exc:
            raise UnprocessableError(
                "validation_error",
                "上传元数据校验失败",
                details=validation_error_details(exc),
            ) from exc

    try:
        return DocumentUploadMetadata(
            data_origin=data_origin,
            external_processing_allowed=external_processing_allowed,
            external_processing_note=external_processing_note or None,
            document_role=document_role,
            material_type=material_type or None,
        )
    except ValidationError as exc:
        raise UnprocessableError(
            "validation_error",
            "上传元数据校验失败",
            details=validation_error_details(exc),
        ) from exc


@router.post("/projects/{project_id}/documents", response_model=Document, status_code=201)
def upload_document(
    project_id: str,
    session: DbSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File()],
    metadata: Annotated[str | None, Form()] = None,
    data_origin: Annotated[DataOrigin | None, Form()] = None,
    document_role: Annotated[DocumentRole | None, Form()] = None,
    external_processing_allowed: Annotated[bool, Form()] = False,
    external_processing_note: Annotated[str | None, Form()] = None,
    material_type: Annotated[str | None, Form()] = None,
) -> Document:
    parsed_metadata = _build_upload_metadata(
        metadata_json=metadata,
        data_origin=data_origin,
        document_role=document_role,
        external_processing_allowed=external_processing_allowed,
        external_processing_note=external_processing_note,
        material_type=material_type,
    )
    return document_service.upload_document(
        session,
        settings=settings,
        project_id=project_id,
        upload=file,
        metadata=parsed_metadata,
    )


@router.get("/projects/{project_id}/documents", response_model=list[Document])
def list_documents(project_id: str, session: DbSession) -> list[Document]:
    return document_service.list_documents(session, project_id)


@router.get("/documents/{document_id}/file")
def get_document_file(
    document_id: str,
    session: DbSession,
    settings: AppSettings,
    download: bool = False,
) -> FileResponse:
    row = document_service.require_document_by_id(session, document_id)
    path = document_service.resolve_existing_document_file(row, settings)
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=row.file_name,
        content_disposition_type="attachment" if download else "inline",
    )


@router.delete("/projects/{project_id}/documents/{document_id}", status_code=204)
def delete_document(
    project_id: str,
    document_id: str,
    session: DbSession,
    settings: AppSettings,
    cascade: bool = False,
) -> Response:
    document_service.delete_document(
        session,
        settings=settings,
        project_id=project_id,
        document_id=document_id,
        cascade=cascade,
    )
    return Response(status_code=204)
