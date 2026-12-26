"""Document upload and listing endpoints."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError

from app.api.deps import AppSettings, DbSession
from app.core.errors import UnprocessableError, validation_error_details
from app.schemas.api import DocumentMaterialTypeUpdate, DocumentUploadMetadata
from app.schemas.document import Document, ExternalTargets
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
    material_type_auto: bool = False,
    external_targets: ExternalTargets | None = None,
) -> DocumentUploadMetadata:
    # ``auto`` is a transport-only sentinel: server-side auto-classification.
    auto = material_type_auto or material_type == "auto"
    if material_type == "auto":
        material_type = None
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
        if payload.get("material_type") == "auto":
            payload = {**payload, "material_type": None, "material_type_auto": True}
        try:
            return DocumentUploadMetadata.model_validate(payload)
        except ValidationError as exc:
            raise UnprocessableError(
                "validation_error",
                "上传元数据校验失败",
                details=validation_error_details(exc),
            ) from exc

    try:
        targets_kwargs: dict[str, object] = {}
        if external_targets is not None:
            targets_kwargs["external_targets"] = external_targets
        return DocumentUploadMetadata(
            data_origin=data_origin,
            external_processing_allowed=external_processing_allowed,
            external_processing_note=external_processing_note or None,
            document_role=document_role,
            material_type=material_type or None,
            material_type_auto=auto,
            **targets_kwargs,  # type: ignore[arg-type]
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
    material_type_auto: Annotated[bool, Form()] = False,
    external_mineru_allowed: Annotated[bool | None, Form()] = None,
    external_llm_allowed: Annotated[bool | None, Form()] = None,
    external_embedding_allowed: Annotated[bool | None, Form()] = None,
    external_reranker_allowed: Annotated[bool | None, Form()] = None,
) -> Document:
    external_targets: ExternalTargets | None = None
    if any(
        value is not None
        for value in (
            external_mineru_allowed,
            external_llm_allowed,
            external_embedding_allowed,
            external_reranker_allowed,
        )
    ):
        external_targets = ExternalTargets(
            mineru=bool(external_mineru_allowed),
            llm=bool(external_llm_allowed),
            embedding=bool(external_embedding_allowed),
            reranker=bool(external_reranker_allowed),
        )
    parsed_metadata = _build_upload_metadata(
        metadata_json=metadata,
        data_origin=data_origin,
        document_role=document_role,
        external_processing_allowed=external_processing_allowed,
        external_processing_note=external_processing_note,
        material_type=material_type,
        material_type_auto=material_type_auto,
        external_targets=external_targets,
    )
    return document_service.upload_document(
        session,
        settings=settings,
        project_id=project_id,
        upload=file,
        metadata=parsed_metadata,
    )


@router.patch("/projects/{project_id}/documents/{document_id}", response_model=Document)
def update_document_material_type(
    project_id: str,
    document_id: str,
    payload: DocumentMaterialTypeUpdate,
    session: DbSession,
) -> Document:
    return document_service.update_material_type(
        session,
        project_id=project_id,
        document_id=document_id,
        material_type=payload.material_type,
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
