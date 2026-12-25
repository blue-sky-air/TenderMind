"""Project, document upload, validation, and error API tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.api.helpers import create_project, make_settings, pdf_bytes, upload_document


def test_health_reports_status_and_demo_mode_without_secrets(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body == {"status": "ok", "demo_mode": True}
    assert "secret" not in response.text.lower()
    assert "password" not in response.text.lower()


def test_project_create_list_and_detail(client: TestClient) -> None:
    created = create_project(client, name="河南某平台项目")
    project_id = created["id"]

    listing = client.get("/api/v1/projects")
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()] == [project_id]

    detail = client.get(f"/api/v1/projects/{project_id}")
    assert detail.status_code == 200
    assert detail.json()["project"]["id"] == project_id
    assert detail.json()["documents"] == []

    missing = client.get("/api/v1/projects/proj_missing")
    assert missing.status_code == 404
    assert missing.json()["code"] == "project_not_found"
    assert set(missing.json()) == {"code", "message", "details"}

    invalid = client.post("/api/v1/projects", json={"name": "   "})
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "validation_error"
    assert "stack" not in invalid.text.lower()


def test_upload_pdf_validates_policy_and_saves_file(
    client: TestClient, settings: Settings, upload_dir: Path
) -> None:
    project = create_project(client)
    project_id = project["id"]
    file_bytes = pdf_bytes("upload-ok")

    response = upload_document(
        client,
        project_id,
        file_name="招标文件.PDF",
        content=file_bytes,
        data_origin="public_real",
        document_role="tender",
    )
    assert response.status_code == 201, response.text
    document = response.json()
    assert document["file_name"] == "招标文件.PDF"
    assert document["file_type"] == "pdf"
    assert document["data_origin"] == "public_real"
    assert document["external_processing_allowed"] is False
    assert document["parse_status"] == "uploaded"
    assert document["size_bytes"] == len(file_bytes)
    assert document["page_count"] == 1
    assert len(document["sha256"]) == 64

    stored = upload_dir / project_id / f"{document['id']}.pdf"
    assert stored.is_file()
    assert stored.read_bytes() == file_bytes
    assert document["storage_path"].endswith(f"{project_id}/{document['id']}.pdf")
    assert settings.upload_dir == upload_dir

    detail = client.get(f"/api/v1/projects/{project_id}")
    assert [item["id"] for item in detail.json()["documents"]] == [document["id"]]

    listed = client.get(f"/api/v1/projects/{project_id}/documents")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [document["id"]]


def test_upload_rejects_corrupt_encrypted_and_zero_page_pdfs_without_residue(
    client: TestClient,
    upload_dir: Path,
) -> None:
    project = create_project(client)
    project_id = project["id"]
    project_dir = upload_dir / project_id

    cases = [
        ("header-only.pdf", b"%PDF-1.4\n%%EOF\n", "invalid_pdf"),
        (
            "truncated.pdf",
            b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\n",
            "invalid_pdf",
        ),
        ("encrypted.pdf", pdf_bytes("encrypted", encrypted_password="secret"), "pdf_encrypted"),
        (
            "encrypted-empty-password.pdf",
            pdf_bytes("encrypted-empty", encrypted_password=""),
            "pdf_encrypted",
        ),
        ("zero-pages.pdf", pdf_bytes("zero-pages", pages=0), "pdf_zero_pages"),
    ]
    for file_name, content, expected_code in cases:
        response = upload_document(
            client,
            project_id,
            file_name=file_name,
            content=content,
        )
        assert response.status_code == 422, (file_name, response.text)
        assert response.json()["code"] == expected_code, (file_name, response.json())
        assert not project_dir.exists() or list(project_dir.iterdir()) == []

    assert client.get(f"/api/v1/projects/{project_id}/documents").json() == []

    accepted = upload_document(
        client,
        project_id,
        file_name="valid-after-failures.pdf",
        content=pdf_bytes("valid-after-failures"),
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["page_count"] == 1
    assert [path.name for path in project_dir.iterdir()] == [f"{accepted.json()['id']}.pdf"]


def test_upload_enforces_configurable_pdf_page_limit(
    test_database_url: str,
    upload_dir: Path,
) -> None:
    limited_settings = make_settings(
        test_database_url,
        upload_dir / "page-limit",
        max_pdf_pages=2,
    )
    limited_app = create_app(settings=limited_settings)
    with TestClient(limited_app) as limited_client:
        project = create_project(limited_client)
        project_id = project["id"]
        project_dir = limited_settings.resolved_upload_dir / project_id

        oversized = upload_document(
            limited_client,
            project_id,
            file_name="three-pages.pdf",
            content=pdf_bytes("three-pages", pages=3),
        )
        assert oversized.status_code == 422
        assert oversized.json()["code"] == "pdf_too_many_pages"
        assert oversized.json()["details"] == {"max_pages": 2}
        assert not project_dir.exists() or list(project_dir.iterdir()) == []
        assert limited_client.get(f"/api/v1/projects/{project_id}/documents").json() == []

        at_limit = upload_document(
            limited_client,
            project_id,
            file_name="two-pages.pdf",
            content=pdf_bytes("two-pages", pages=2),
        )
        assert at_limit.status_code == 201, at_limit.text
        assert at_limit.json()["page_count"] == 2


def test_upload_requires_note_when_external_processing_allowed(client: TestClient) -> None:
    project = create_project(client)
    rejected = upload_document(
        client,
        project["id"],
        external_processing_allowed=True,
        external_processing_note=None,
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "validation_error"

    accepted = upload_document(
        client,
        project["id"],
        file_name="allowed.pdf",
        external_processing_allowed=True,
        external_processing_note="协调者已确认该合成样本允许外发。",
    )
    assert accepted.status_code == 201
    body = accepted.json()
    assert body["external_processing_allowed"] is True
    assert body["external_processing_note"].startswith("协调者已确认")


def test_upload_rejects_invalid_files_size_and_duplicates(
    client: TestClient,
    test_database_url: str,
    upload_dir: Path,
) -> None:
    project = create_project(client)
    project_id = project["id"]

    bad_ext = upload_document(client, project_id, file_name="tender.txt")
    assert bad_ext.status_code == 422
    assert bad_ext.json()["code"] == "invalid_file_type"

    fake_pdf = upload_document(client, project_id, file_name="fake.pdf", content=b"not a real pdf")
    assert fake_pdf.status_code == 422
    assert fake_pdf.json()["code"] == "invalid_pdf"

    empty_pdf = upload_document(client, project_id, file_name="empty.pdf", content=b"")
    assert empty_pdf.status_code == 422
    assert empty_pdf.json()["code"] == "empty_file"

    material_without_type = upload_document(client, project_id, document_role="enterprise_material")
    assert material_without_type.status_code == 422
    assert material_without_type.json()["code"] == "validation_error"

    first = upload_document(client, project_id, file_name="same.pdf", content=pdf_bytes("same"))
    assert first.status_code == 201
    duplicate = upload_document(
        client, project_id, file_name="other-name.pdf", content=pdf_bytes("same")
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "duplicate_document"
    assert duplicate.json()["details"]["document_id"] == first.json()["id"]

    small_settings = make_settings(test_database_url, upload_dir / "small", max_upload_bytes=64)
    small_app = create_app(settings=small_settings)
    with TestClient(small_app) as small_client:
        small_project = create_project(small_client)
        oversized = upload_document(
            small_client,
            small_project["id"],
            content=pdf_bytes("this payload is longer than 64 bytes"),
        )
        assert oversized.status_code == 413
        assert oversized.json()["code"] == "file_too_large"

    metadata_app = create_app(settings=make_settings(test_database_url, upload_dir / "metadata"))
    with TestClient(metadata_app) as metadata_client:
        metadata_project = create_project(metadata_client)
        json_upload = metadata_client.post(
            f"/api/v1/projects/{metadata_project['id']}/documents",
            data={
                "metadata": (
                    '{"data_origin":"user_upload","document_role":"tender",'
                    '"external_processing_allowed":false}'
                )
            },
            files={"file": ("json-meta.pdf", pdf_bytes("json-meta"), "application/pdf")},
        )
        assert json_upload.status_code == 201, json_upload.text
        assert json_upload.json()["data_origin"] == "user_upload"
        bad_json = metadata_client.post(
            f"/api/v1/projects/{metadata_project['id']}/documents",
            data={"metadata": "not-json"},
            files={"file": ("bad-meta.pdf", pdf_bytes("bad-meta"), "application/pdf")},
        )
        assert bad_json.status_code == 422
        assert bad_json.json()["code"] == "validation_error"

    missing_project = upload_document(client, "proj_missing")
    assert missing_project.status_code == 404
    assert missing_project.json()["code"] == "project_not_found"


def test_auto_material_type_classification_and_manual_correction(
    client: TestClient,
) -> None:
    project = create_project(client)
    project_id = project["id"]

    # Text-layer keywords drive auto-detection (ISO9001 certificate text).
    detected = upload_document(
        client,
        project_id,
        file_name="iso9001-certificate.pdf",
        content=pdf_bytes("ISO9001 certificate quality management"),
        document_role="enterprise_material",
        material_type_auto=True,
    )
    assert detected.status_code == 201, detected.text
    body = detected.json()
    assert body["material_type"] == "certification"
    assert body["classification_status"] == "auto_detected"
    assert body["material_type_confidence"] is not None
    assert body["material_type_confidence"] > 0.5
    assert "iso9001" in body["classification_signals"]

    # No recognizable keywords -> other + auto_unknown warning state.
    unknown = upload_document(
        client,
        project_id,
        file_name="mystery.pdf",
        content=pdf_bytes("plain generic content"),
        document_role="enterprise_material",
        material_type_auto=True,
    )
    assert unknown.status_code == 201, unknown.text
    unknown_body = unknown.json()
    assert unknown_body["material_type"] == "other"
    assert unknown_body["classification_status"] == "auto_unknown"
    assert unknown_body["material_type_confidence"] == 0.0

    # Manual correction clears classification metadata.
    corrected = client.patch(
        f"/api/v1/projects/{project_id}/documents/{unknown_body['id']}",
        json={"material_type": "financial_document"},
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["material_type"] == "financial_document"
    assert corrected.json()["classification_status"] is None
    assert corrected.json()["material_type_confidence"] is None
    assert corrected.json()["classification_signals"] == []

    # Tender documents cannot be retyped.
    tender = upload_document(
        client, project_id, file_name="tender2.pdf", content=pdf_bytes("tender2")
    )
    assert tender.status_code == 201, tender.text
    rejected = client.patch(
        f"/api/v1/projects/{project_id}/documents/{tender.json()['id']}",
        json={"material_type": "other"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "invalid_document_role"
