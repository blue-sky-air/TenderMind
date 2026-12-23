"""Shared helpers for the P0 retrieval evaluation tools.

Only the Python standard library is required at import time. Backend/Pydantic
models and pdfplumber are imported lazily inside parsing helpers.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = REPO_ROOT / "backend"
TOOLS_DIR = Path(__file__).resolve().parent
SCHEMA_DIR = REPO_ROOT / "evaluation" / "retrieval" / "schema"
DATASETS_DIR = REPO_ROOT / "evaluation" / "retrieval" / "datasets"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


class DatasetError(ValueError):
    """Raised when a retrieval dataset or tool input is structurally unusable."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DatasetError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
        if not isinstance(item, dict):
            raise DatasetError(f"{path}:{line_number}: JSONL row must be an object")
        rows.append(item)
    return rows


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n")


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def norm_ws(text: str) -> str:
    import re

    return re.sub(r"[\s\u3000]+", "", text)


def resolve_local_path(local_path: str) -> Path:
    path = Path(local_path)
    return path if path.is_absolute() else REPO_ROOT / path


def default_blocks_dir(dataset_id: str) -> Path:
    return REPO_ROOT / "data" / "tmp" / "retrieval" / dataset_id / "blocks"


def compute_parser_profile() -> dict[str, str]:
    """Return the frozen parser profile used by dataset manifests.

    The config hash covers provider, library version, mode and the local parser
    implementation source, so later parser behavior changes cannot silently
    rewrite an existing dataset's block IDs/quotes.
    """

    import pdfplumber

    parser_path = BACKEND_ROOT / "app" / "services" / "parsing" / "local_pdfplumber.py"
    payload = {
        "provider": "pdfplumber",
        "version": getattr(pdfplumber, "__version__", "unknown") or "unknown",
        "mode": "local",
        "block_id_strategy": "block_pNNNN_bNNNN",
        "parser_implementation_sha256": sha256_file(parser_path),
    }
    return {
        "provider": payload["provider"],
        "version": payload["version"],
        "config_hash": canonical_sha256(payload),
    }


def parse_pdf_document(document_record: dict[str, Any]) -> Any:
    """Parse one dataset document locally with pdfplumber and verify its hash."""

    from app.ports import ParseDocumentInput
    from app.schemas.document import DataPolicy, Document
    from app.schemas.enums import DataOrigin, DocumentRole, MaterialType
    from app.schemas.project import Project
    from app.services.parsing.local_pdfplumber import PdfplumberParser

    local_path = resolve_local_path(document_record["local_path"])
    if not local_path.is_file():
        raise FileNotFoundError(f"PDF not found: {local_path}")
    actual_hash = sha256_file(local_path)
    expected_hash = document_record["sha256"]
    if actual_hash != expected_hash:
        raise DatasetError(
            f"document {document_record['document_id']}: PDF sha256 mismatch "
            f"(record={expected_hash}, file={actual_hash})"
        )

    role = DocumentRole(document_record["document_role"])
    material_type_raw = document_record.get("material_type")
    material_type = MaterialType(material_type_raw) if material_type_raw else None
    origin = DataOrigin(document_record["data_origin"])
    project = Project(
        id=document_record["project_id"],
        name=f"P0 retrieval evaluation ({document_record['project_id']})",
    )
    document = Document(
        id=document_record["document_id"],
        project_id=project.id,
        file_name=document_record["file_name"],
        document_role=role,
        material_type=material_type,
        data_origin=origin,
        external_processing_allowed=bool(document_record["external_provider_allowed"]),
        external_processing_note=document_record["license_note"],
        sha256=actual_hash,
        size_bytes=local_path.stat().st_size,
        storage_path=document_record["local_path"],
    )
    policy = DataPolicy(
        data_origin=origin,
        external_processing_allowed=document.external_processing_allowed,
        external_processing_note=document_record["license_note"],
    )
    request = ParseDocumentInput(
        project=project,
        document=document,
        local_path=local_path,
        data_policy=policy,
    )
    return PdfplumberParser().parse(request)


def load_parsed_document(document_record: dict[str, Any], blocks_dir: Path | None = None) -> Any:
    """Load a cached ParsedDocument, or parse locally on demand if the PDF exists."""

    from app.schemas.parsing import ParsedDocument

    dataset_id = document_record.get("dataset_id")
    doc_id = document_record["document_id"]
    base_dir = blocks_dir or (
        default_blocks_dir(dataset_id) if isinstance(dataset_id, str) and dataset_id else None
    )
    if base_dir is not None:
        cache_path = base_dir / f"{doc_id}.json"
        if cache_path.is_file():
            return ParsedDocument.model_validate_json(cache_path.read_text(encoding="utf-8"))
    local_path = resolve_local_path(document_record["local_path"])
    if not local_path.is_file():
        raise FileNotFoundError(
            f"document {doc_id}: no cached parse at {base_dir} and PDF not found at {local_path}"
        )
    return parse_pdf_document(document_record)
