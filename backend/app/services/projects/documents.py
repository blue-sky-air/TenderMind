"""Document upload validation and local file persistence."""

from __future__ import annotations

import hashlib
import logging
import os
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pdfplumber
from fastapi import UploadFile
from pdfminer.pdfdocument import PDFEncryptionError
from pdfminer.pdfpage import PDFPage
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError, UnprocessableError
from app.core.time import utcnow
from app.models.tables import DocumentRow
from app.repositories import analysis as analysis_repo
from app.repositories import documents as document_repo
from app.schemas.api import DocumentUploadMetadata
from app.schemas.document import Document
from app.schemas.enums import DocumentRole, MaterialType, ParseStatus
from app.services.projects.classify import classify_material_text
from app.services.projects.projects import require_project
from app.services.projects.storage import resolve_document_path, storage_display_path

logger = logging.getLogger("tendermind.documents")

PDF_MAGIC = b"%PDF-"
READ_CHUNK_BYTES = 1024 * 1024


def _safe_file_name(raw_name: str | None) -> str:
    if not raw_name:
        return ""
    normalized = raw_name.replace("\\", "/")
    return normalized.rsplit("/", 1)[-1].strip()


def _check_pdf_name(file_name: str) -> None:
    if not file_name or Path(file_name).suffix.lower() != ".pdf":
        raise UnprocessableError("invalid_file_type", "仅支持上传扩展名为 .pdf 的 PDF 文件")


def _is_encryption_error(exc: BaseException) -> bool:
    """Detect PDF password/encryption errors wrapped by pdfplumber/pdfminer."""
    seen: set[int] = set()
    pending: list[BaseException] = [exc]
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, PDFEncryptionError):
            return True
        if current.__cause__ is not None:
            pending.append(current.__cause__)
        if current.__context__ is not None:
            pending.append(current.__context__)
        pending.extend(arg for arg in current.args if isinstance(arg, BaseException))
    return False


def _preflight_pdf(path: Path, *, max_pages: int) -> int:
    """Open the staged PDF and enforce structural/resource checks before storage."""
    try:
        with pdfplumber.open(str(path)) as pdf:
            if getattr(pdf.doc, "encryption", None) is not None:
                raise UnprocessableError("pdf_encrypted", "暂不支持上传加密的 PDF 文件")
            page_count = 0
            for _page in PDFPage.create_pages(pdf.doc):
                page_count += 1
                if page_count > max_pages:
                    raise UnprocessableError(
                        "pdf_too_many_pages",
                        f"PDF 页数超过上限 {max_pages} 页",
                        details={"max_pages": max_pages},
                    )
    except UnprocessableError:
        raise
    except Exception as exc:
        if _is_encryption_error(exc):
            raise UnprocessableError(
                "pdf_encrypted",
                "暂不支持上传加密的 PDF 文件",
            ) from exc
        raise UnprocessableError("invalid_pdf", "文件内容不是可读取的 PDF") from exc
    if page_count == 0:
        raise UnprocessableError("pdf_zero_pages", "PDF 文件不包含任何页面")
    return page_count


def _extract_text_for_classification(path: Path, *, head_pages: int = 10) -> tuple[str, str]:
    """Best-effort local text-layer extraction for upload-time classification.

    Scanned PDFs yield little/no text; callers treat that as unrecognized
    (``other`` + warning) rather than failing the upload.
    """
    head_parts: list[str] = []
    rest_parts: list[str] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for index, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                if index < head_pages:
                    head_parts.append(text)
                else:
                    rest_parts.append(text)
                if index >= 60:
                    break
    except Exception:  # noqa: BLE001 - classification must never fail an upload
        logger.warning("material classification text extraction failed", exc_info=True)
        return "", ""
    return "\n".join(head_parts), "\n".join(rest_parts)


def list_documents(session: Session, project_id: str) -> list[Document]:
    require_project(session, project_id)
    return document_repo.list_document_schemas(session, project_id)


def upload_document(
    session: Session,
    *,
    settings: Settings,
    project_id: str,
    upload: UploadFile,
    metadata: DocumentUploadMetadata,
    now: datetime | None = None,
) -> Document:
    require_project(session, project_id)
    timestamp = now or utcnow()
    file_name = _safe_file_name(upload.filename)
    _check_pdf_name(file_name)

    project_dir = settings.resolved_upload_dir / project_id
    project_dir.mkdir(parents=True, exist_ok=True)
    temp_path = project_dir / f".upload-{uuid4().hex}.part"
    final_path: Path | None = None
    try:
        digest = hashlib.sha256()
        total_bytes = 0
        first_bytes = b""
        try:
            with temp_path.open("wb") as target:
                while True:
                    chunk = upload.file.read(READ_CHUNK_BYTES)
                    if not chunk:
                        break
                    if not first_bytes:
                        first_bytes = chunk[: len(PDF_MAGIC)]
                    total_bytes += len(chunk)
                    if total_bytes > settings.max_upload_bytes:
                        raise AppError(
                            status_code=413,
                            code="file_too_large",
                            message=(f"上传文件超过大小上限 {settings.max_upload_bytes} 字节"),
                        )
                    digest.update(chunk)
                    target.write(chunk)
        except AppError:
            raise
        except OSError as exc:
            raise UnprocessableError("file_unreadable", "无法读取上传文件") from exc

        if total_bytes == 0:
            raise UnprocessableError("empty_file", "上传文件为空")
        if not first_bytes.startswith(PDF_MAGIC):
            raise UnprocessableError("invalid_pdf", "文件内容不是可读取的 PDF")

        sha256 = digest.hexdigest()
        existing = document_repo.find_document_by_sha256(session, project_id, sha256)
        if existing is not None:
            raise ConflictError(
                "duplicate_document",
                "该项目已存在相同内容的文件",
                details={"document_id": existing.id, "sha256": sha256},
            )

        page_count = _preflight_pdf(temp_path, max_pages=settings.max_pdf_pages)

        effective_material_type = metadata.material_type
        classification_confidence: float | None = None
        classification_status: str | None = None
        classification_signals: list[str] = []
        if (
            metadata.material_type_auto
            and metadata.document_role == DocumentRole.enterprise_material
        ):
            head_text, rest_text = _extract_text_for_classification(temp_path)
            classification = classify_material_text(
                head_text, rest_text=rest_text, file_name=file_name
            )
            effective_material_type = classification.material_type
            classification_confidence = classification.confidence
            classification_status = classification.status
            classification_signals = list(classification.signals)

        document_id = f"doc_{uuid4().hex}"
        final_path = project_dir / f"{document_id}.pdf"
        os.replace(temp_path, final_path)
        temp_path = None
        storage_path = storage_display_path(final_path)

        document = Document(
            id=document_id,
            project_id=project_id,
            file_name=file_name,
            file_type="pdf",
            document_role=metadata.document_role,
            material_type=effective_material_type,
            material_type_confidence=classification_confidence,
            classification_status=classification_status,  # type: ignore[arg-type]
            classification_signals=classification_signals,
            data_origin=metadata.data_origin,
            external_processing_allowed=metadata.external_processing_allowed,
            external_processing_note=metadata.external_processing_note,
            external_targets=metadata.external_targets,
            sha256=sha256,
            size_bytes=total_bytes,
            storage_path=storage_path,
            page_count=page_count,
            parse_status=ParseStatus.uploaded,
            created_at=timestamp,
        )
        row = document_repo.create_document_row(session, document, timestamp)
        session.commit()
        return document_repo.document_to_schema(row)
    except IntegrityError as exc:
        session.rollback()
        if final_path is not None:
            final_path.unlink(missing_ok=True)
        raise ConflictError(
            "duplicate_document",
            "该项目已存在相同内容的文件",
        ) from exc
    except Exception:
        session.rollback()
        if final_path is not None:
            final_path.unlink(missing_ok=True)
        raise
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def update_material_type(
    session: Session,
    *,
    project_id: str,
    document_id: str,
    material_type: MaterialType,
    now: datetime | None = None,
) -> Document:
    """Manually correct a document's material type (e.g. after auto-detection).

    Blocked while an analysis is active or after analysis history exists,
    because historical results were produced with the previous type.
    """
    require_project(session, project_id)
    row = require_document(session, project_id, document_id)
    if row.document_role != DocumentRole.enterprise_material.value:
        raise UnprocessableError(
            "invalid_document_role", "仅企业材料可以修改材料类型"
        )
    active_job = analysis_repo.get_active_job_row(session, project_id)
    if active_job is not None:
        raise ConflictError(
            "analysis_already_active",
            "项目已有进行中的分析任务，暂不能修改材料类型",
            details={"analysis_job_id": active_job.id, "status": active_job.status},
        )
    if analysis_repo.has_analysis_history(session, project_id):
        raise ConflictError(
            "document_in_use",
            "该项目已产生分析结果，修改材料类型将使历史结果不一致；请删除文档后重新上传",
            details={"document_id": row.id},
        )
    row.material_type = material_type.value
    row.material_type_confidence = None
    row.classification_status = None
    row.classification_signals = []
    row.updated_at = now or utcnow()
    session.commit()
    session.refresh(row)
    return document_repo.document_to_schema(row)


def require_document(session: Session, project_id: str, document_id: str) -> DocumentRow:
    row = document_repo.get_document_row(session, project_id, document_id)
    if row is None:
        raise AppError(
            status_code=404,
            code="document_not_found",
            message="未找到指定文档",
        )
    return row


def require_document_by_id(session: Session, document_id: str) -> DocumentRow:
    row = document_repo.get_document_row_by_id(session, document_id)
    if row is None:
        raise NotFoundError("document_not_found", "未找到指定文档")
    return row


def resolve_existing_document_file(row: DocumentRow, settings: Settings) -> Path:
    path = resolve_document_path(settings, row.storage_path)
    if not path.is_file():
        raise NotFoundError("document_file_missing", "文档原始文件缺失，请重新上传或联系管理员")
    return path


def delete_document(
    session: Session,
    *,
    settings: Settings,
    project_id: str,
    document_id: str,
    cascade: bool = False,
) -> None:
    require_project(session, project_id)
    row = require_document(session, project_id, document_id)

    active_job = analysis_repo.get_active_job_row(session, project_id)
    if active_job is not None:
        raise ConflictError(
            "analysis_already_active",
            "项目已有进行中的分析任务，暂不能删除文档",
            details={"analysis_job_id": active_job.id, "status": active_job.status},
        )

    has_history = analysis_repo.has_analysis_history(session, project_id)
    if has_history and not cascade:
        raise ConflictError(
            "document_in_use",
            "该文档已被分析结果引用或项目已有分析任务；删除将同时清空分析结果，请确认后重试",
            details={"document_id": row.id},
        )
    if has_history and cascade:
        analysis_repo.clear_project_analysis_and_jobs(session, project_id)

    storage_path = row.storage_path
    session.delete(row)
    session.commit()

    try:
        path = resolve_document_path(settings, storage_path).resolve()
        upload_root = settings.resolved_upload_dir.resolve()
        if path.is_relative_to(upload_root):
            path.unlink(missing_ok=True)
    except OSError:
        logger.warning("failed to remove deleted document file from disk")
