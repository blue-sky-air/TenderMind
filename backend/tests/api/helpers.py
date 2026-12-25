"""Shared helpers for P1-03 API/worker integration tests."""

from __future__ import annotations

import hashlib
import io
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings

_PDF_PASSWORD_PADDING = (
    b"(\xbfN^Nu\x8aAd\x00NV\xff\xfa\x01\x08..\x00\xb6\xd0h>\x80/\x0c\xa9\xfedSiz"
)


def _rc4(key: bytes, data: bytes) -> bytes:
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) & 0xFF
        state[i], state[j] = state[j], state[i]
    i = j = 0
    result = bytearray()
    for byte in data:
        i = (i + 1) & 0xFF
        j = (j + state[i]) & 0xFF
        state[i], state[j] = state[j], state[i]
        result.append(byte ^ state[(state[i] + state[j]) & 0xFF])
    return bytes(result)


def _encrypted_trailer_values(password: str) -> tuple[str, str, str]:
    owner = b"\x00" * 32
    permissions = 0xFFFFFFFC
    doc_id = b"tendermind-test-doc"
    padded = (password.encode("latin1") + _PDF_PASSWORD_PADDING)[:32]
    digest = hashlib.md5()
    digest.update(padded)
    digest.update(owner)
    digest.update(permissions.to_bytes(4, "little"))
    digest.update(doc_id)
    key = digest.digest()[:5]
    user = _rc4(key, _PDF_PASSWORD_PADDING)
    return owner.hex(), user.hex(), doc_id.hex()


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_settings(
    test_database_url: str,
    upload_dir,
    **overrides: object,
) -> Settings:
    values: dict[str, object] = {
        "demo_mode": True,
        "database_url": test_database_url,
        "upload_dir": upload_dir,
        "max_upload_bytes": 1024 * 1024,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def pdf_bytes(
    marker: str = "default",
    *,
    pages: int = 1,
    encrypted_password: str | None = None,
) -> bytes:
    """Build a small structurally valid PDF fixture for upload/parse tests."""

    if pages < 0:
        raise ValueError("pages must be non-negative")
    font_object = 3 + pages * 2
    objects: dict[int, bytes] = {}
    kid_refs: list[str] = []
    for page_index in range(1, pages + 1):
        page_object = 3 + (page_index - 1) * 2
        content_object = page_object + 1
        kid_refs.append(f"{page_object} 0 R")
        content = (
            f"BT /F1 12 Tf 72 720 Td (Page {page_index} marker: "
            f"{_escape_pdf_text(marker)}) Tj ET"
        ).encode("latin1", errors="ignore")
        objects[page_object] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_object} 0 R "
            f"/Resources << /Font << /F1 {font_object} 0 R >> >> >>"
        ).encode("ascii")
        objects[content_object] = (
            f"<< /Length {len(content)} >>\nstream\n".encode("ascii")
            + content
            + b"\nendstream"
        )

    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(kid_refs)}] /Count {pages} >>".encode(
        "ascii"
    )
    objects[font_object] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    max_object = font_object
    encryption_values = ""
    if encrypted_password is not None:
        max_object = font_object + 1
        owner_hex, user_hex, doc_id_hex = _encrypted_trailer_values(encrypted_password)
        objects[max_object] = (
            f"<< /Filter /Standard /V 1 /R 2 /O <{owner_hex}> /U <{user_hex}> /P -4 >>"
        ).encode("ascii")
        encryption_values = (
            f" /Encrypt {max_object} 0 R /ID [<{doc_id_hex}> <{doc_id_hex}>]"
        )

    output = io.BytesIO()
    output.write(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for object_id in range(1, max_object + 1):
        offsets[object_id] = output.tell()
        output.write(f"{object_id} 0 obj\n".encode("ascii"))
        output.write(objects[object_id])
        output.write(b"\nendobj\n")
    xref_offset = output.tell()
    output.write(f"xref\n0 {max_object + 1}\n".encode("ascii"))
    output.write(b"0000000000 65535 f \n")
    for object_id in range(1, max_object + 1):
        output.write(f"{offsets[object_id]:010d} 00000 n \n".encode("ascii"))
    output.write(
        (
            f"trailer\n<< /Size {max_object + 1} /Root 1 0 R{encryption_values} >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return output.getvalue()


def create_project(
    client: TestClient,
    *,
    name: str = "测试招标项目",
    project_code: str | None = "TEST-2025-001",
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/projects",
        json={
            "name": name,
            "project_code": project_code,
            "purchaser": "测试采购人",
            "description": "P1-03 集成测试合成项目",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def upload_document(
    client: TestClient,
    project_id: str,
    *,
    file_name: str = "tender.pdf",
    content: bytes | None = None,
    data_origin: str = "synthetic",
    document_role: str = "tender",
    material_type: str | None = None,
    material_type_auto: bool = False,
    external_processing_allowed: bool = False,
    external_processing_note: str | None = "合成测试材料，默认禁止外发。",
):
    data: dict[str, str] = {
        "data_origin": data_origin,
        "document_role": document_role,
        "external_processing_allowed": str(external_processing_allowed).lower(),
    }
    if external_processing_note is not None:
        data["external_processing_note"] = external_processing_note
    if material_type is not None:
        data["material_type"] = material_type
    if material_type_auto:
        data["material_type_auto"] = "true"
    return client.post(
        f"/api/v1/projects/{project_id}/documents",
        data=data,
        files={
            "file": (
                file_name,
                content if content is not None else pdf_bytes(file_name),
                "application/pdf",
            )
        },
    )


def create_project_with_documents(
    client: TestClient,
    *,
    tender_marker: str = "tender",
    include_material: bool = True,
) -> dict[str, Any]:
    project = create_project(client)
    tender = upload_document(
        client,
        project["id"],
        file_name="tender.pdf",
        content=pdf_bytes(tender_marker),
        document_role="tender",
    )
    assert tender.status_code == 201, tender.text
    material = None
    if include_material:
        material_response = upload_document(
            client,
            project["id"],
            file_name="business_license.pdf",
            content=pdf_bytes(f"{tender_marker}-material"),
            document_role="enterprise_material",
            material_type="business_license",
        )
        assert material_response.status_code == 201, material_response.text
        material = material_response.json()
    return {"project": project, "tender": tender.json(), "material": material}
