"""Document and persisted parsed-block persistence helpers."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.tables import DocumentBlockRow, DocumentRow
from app.schemas.document import Document
from app.schemas.enums import ParseStatus
from app.schemas.parsing import ParsedDocument


def document_to_schema(row: DocumentRow) -> Document:
    return Document.model_validate(
        {
            "id": row.id,
            "project_id": row.project_id,
            "file_name": row.file_name,
            "file_type": row.file_type,
            "document_role": row.document_role,
            "material_type": row.material_type,
            "material_type_confidence": row.material_type_confidence,
            "classification_status": row.classification_status,
            "classification_signals": list(row.classification_signals or []),
            "data_origin": row.data_origin,
            "external_processing_allowed": row.external_processing_allowed,
            "external_processing_note": row.external_processing_note,
            "external_targets": {
                "mineru": bool(row.external_mineru_allowed),
                "llm": bool(row.external_llm_allowed),
                "embedding": bool(row.external_embedding_allowed),
                "reranker": bool(row.external_reranker_allowed),
            },
            "sha256": row.sha256,
            "size_bytes": row.size_bytes,
            "storage_path": row.storage_path,
            "page_count": row.page_count,
            "parse_status": row.parse_status,
            "created_at": row.created_at,
        }
    )


def list_document_schemas(session: Session, project_id: str) -> list[Document]:
    stmt = (
        select(DocumentRow)
        .where(DocumentRow.project_id == project_id)
        .order_by(DocumentRow.created_at, DocumentRow.id)
    )
    return [document_to_schema(row) for row in session.scalars(stmt)]


def list_document_rows(session: Session, project_id: str) -> list[DocumentRow]:
    stmt = (
        select(DocumentRow)
        .where(DocumentRow.project_id == project_id)
        .order_by(DocumentRow.created_at, DocumentRow.id)
    )
    return list(session.scalars(stmt))


def get_document_row(session: Session, project_id: str, document_id: str) -> DocumentRow | None:
    stmt = select(DocumentRow).where(
        DocumentRow.project_id == project_id, DocumentRow.id == document_id
    )
    return session.scalar(stmt)


def get_document_row_by_id(session: Session, document_id: str) -> DocumentRow | None:
    return session.get(DocumentRow, document_id)


def find_document_by_sha256(session: Session, project_id: str, sha256: str) -> DocumentRow | None:
    stmt = select(DocumentRow).where(
        DocumentRow.project_id == project_id, DocumentRow.sha256 == sha256
    )
    return session.scalar(stmt)


def create_document_row(session: Session, document: Document, now: datetime) -> DocumentRow:
    row = DocumentRow(
        id=document.id,
        project_id=document.project_id,
        file_name=document.file_name,
        file_type=document.file_type,
        document_role=document.document_role.value,
        material_type=document.material_type.value if document.material_type else None,
        material_type_confidence=document.material_type_confidence,
        classification_status=document.classification_status,
        classification_signals=list(document.classification_signals),
        data_origin=document.data_origin.value,
        external_processing_allowed=document.external_processing_allowed,
        external_processing_note=document.external_processing_note,
        external_mineru_allowed=document.external_targets.mineru,
        external_llm_allowed=document.external_targets.llm,
        external_embedding_allowed=document.external_targets.embedding,
        external_reranker_allowed=document.external_targets.reranker,
        sha256=document.sha256,
        size_bytes=document.size_bytes,
        storage_path=document.storage_path,
        page_count=document.page_count,
        parse_status=document.parse_status.value,
        parsed_document=None,
        created_at=document.created_at or now,
        updated_at=now,
    )
    session.add(row)
    return row


def set_document_parse_status(
    session: Session,
    row: DocumentRow,
    status: ParseStatus,
    now: datetime,
) -> None:
    row.parse_status = status.value
    row.updated_at = now


def replace_parsed_document(
    session: Session,
    row: DocumentRow,
    parsed: ParsedDocument,
    now: datetime,
) -> None:
    """Replace all persisted blocks for a document and snapshot its parse result."""

    session.execute(delete(DocumentBlockRow).where(DocumentBlockRow.document_id == row.id))
    order_index = 0
    for page in parsed.pages:
        for block in page.blocks:
            session.add(
                DocumentBlockRow(
                    document_id=row.id,
                    block_id=block.block_id,
                    project_id=row.project_id,
                    page_number=block.page_number,
                    order_index=order_index,
                    block_type=block.block_type,
                    text=block.text,
                    bbox=block.bbox.model_dump(mode="json") if block.bbox else None,
                    lines=[line.model_dump(mode="json") for line in block.lines],
                    table=block.table.model_dump(mode="json") if block.table else None,
                    warnings=[warning.model_dump(mode="json") for warning in block.warnings],
                )
            )
            order_index += 1
    row.page_count = parsed.page_count
    row.parse_status = ParseStatus.parsed.value
    row.parsed_document = parsed.model_dump(mode="json")
    row.updated_at = now
