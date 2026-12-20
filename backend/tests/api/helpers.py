"""Shared helpers for P1-03 API/worker integration tests."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings

BASE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n%%EOF\n"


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


def pdf_bytes(marker: str = "default") -> bytes:
    return BASE_PDF + f"% marker: {marker}\n".encode()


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
