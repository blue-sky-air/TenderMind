"""Contract tests for external processing gate, settings, and ports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.policy import ExternalProcessingDenied, ensure_external_processing_allowed
from app.ports import AnalysisInput, ParseDocumentInput
from app.schemas import (
    DataOrigin,
    DataPolicy,
    Document,
    DocumentRole,
    DocumentUploadMetadata,
    MaterialType,
    ParsedDocument,
    Project,
)


def _load_example(contracts_root: Path) -> dict:
    return json.loads(
        (contracts_root / "examples" / "complete_analysis.json").read_text(encoding="utf-8")
    )


def _minimal_document(**overrides: object) -> Document:
    payload = {
        "id": "doc_policy",
        "project_id": "proj_policy",
        "file_name": "policy.pdf",
        "document_role": "tender",
        "data_origin": "user_upload",
        "sha256": "a" * 64,
        "size_bytes": 10,
        "storage_path": "data/uploads/proj_policy/policy.pdf",
    }
    payload.update(overrides)
    return Document.model_validate(payload)


def test_external_processing_defaults_false_and_requires_note() -> None:
    document = _minimal_document()
    assert document.external_processing_allowed is False
    assert document.external_processing_note is None

    upload = DocumentUploadMetadata.model_validate(
        {
            "document_role": "tender",
            "data_origin": "public_real",
        }
    )
    assert upload.external_processing_allowed is False

    with pytest.raises(ValidationError, match="external_processing_note is required"):
        DocumentUploadMetadata.model_validate(
            {
                "document_role": "tender",
                "data_origin": "public_real",
                "external_processing_allowed": True,
            }
        )
    allowed = DocumentUploadMetadata.model_validate(
        {
            "document_role": "tender",
            "data_origin": "public_real",
            "external_processing_allowed": True,
            "external_processing_note": "协调者已确认该公开样本允许发送至远程服务。",
        }
    )
    assert allowed.external_processing_allowed is True


def test_external_processing_gate_denies_by_default_and_allows_explicit() -> None:
    public_real_denied = _minimal_document(data_origin="public_real")
    assert public_real_denied.external_processing_allowed is False
    for target in ("mineru", "llm"):
        with pytest.raises(ExternalProcessingDenied) as exc_info:
            ensure_external_processing_allowed(public_real_denied, target=target)
        assert public_real_denied.id in str(exc_info.value)
        assert target in str(exc_info.value)

    explicitly_allowed = _minimal_document(
        data_origin="synthetic",
        external_processing_allowed=True,
        external_processing_note="合成材料测试授权外发。",
    )
    ensure_external_processing_allowed(explicitly_allowed, target="mineru")
    ensure_external_processing_allowed(explicitly_allowed, target="llm")

    policy = DataPolicy(data_origin=DataOrigin.user_upload)
    with pytest.raises(ExternalProcessingDenied):
        ensure_external_processing_allowed(policy, target="llm")

    with pytest.raises(ValidationError, match="external_processing_note is required"):
        DataPolicy(data_origin=DataOrigin.user_upload, external_processing_allowed=True)


def test_parse_input_rejects_policy_mismatch_and_role_errors(contracts_root: Path) -> None:
    example = _load_example(contracts_root)
    project = Project.model_validate(example["project"])
    document = Document.model_validate(example["documents"][0])
    matching_policy = DataPolicy.model_validate(
        {
            "data_origin": document.data_origin.value,
            "external_processing_allowed": document.external_processing_allowed,
            "external_processing_note": document.external_processing_note,
        }
    )
    request = ParseDocumentInput(
        project=project,
        document=document,
        local_path=Path("/tmp/synthetic_tender_contract_example.pdf"),
        data_policy=matching_policy,
    )
    assert request.document.id == "doc_demo_tender"

    bypass_policy = DataPolicy.model_validate(
        {
            "data_origin": document.data_origin.value,
            "external_processing_allowed": True,
            "external_processing_note": "试图绕过文档自身的外发策略",
        }
    )
    with pytest.raises(ValidationError, match="data_policy must match"):
        ParseDocumentInput(
            project=project,
            document=document,
            local_path=Path("/tmp/synthetic_tender_contract_example.pdf"),
            data_policy=bypass_policy,
        )

    parsed = {
        item["document_id"]: ParsedDocument.model_validate(item)
        for item in example["parsed_documents"]
    }
    tender = parsed["doc_demo_tender"]
    materials = [
        parsed["doc_demo_license"],
        parsed["doc_demo_iso27001"],
        parsed["doc_demo_performance"],
    ]
    analysis_input = AnalysisInput(
        project=project,
        tender=tender,
        enterprise_materials=materials,
        base_date="2025-08-28",
    )
    assert len(analysis_input.enterprise_materials) == 3

    with pytest.raises(ValidationError, match="document_role=tender"):
        AnalysisInput(
            project=project,
            tender=materials[0],
            enterprise_materials=[],
            base_date="2025-08-28",
        )
    with pytest.raises(ValidationError, match="document_role=enterprise_material"):
        AnalysisInput(
            project=project,
            tender=tender,
            enterprise_materials=[tender],
            base_date="2025-08-28",
        )
    with pytest.raises(ValidationError, match="duplicate parsed document id"):
        AnalysisInput(
            project=project,
            tender=tender,
            enterprise_materials=[materials[0], materials[0]],
            base_date="2025-08-28",
        )


def test_document_role_material_type_rules() -> None:
    with pytest.raises(ValidationError, match="require material_type"):
        _minimal_document(document_role="enterprise_material")
    with pytest.raises(ValidationError, match="must not set material_type"):
        _minimal_document(document_role="tender", material_type=MaterialType.other)
    material = _minimal_document(
        document_role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
    )
    assert material.material_type == MaterialType.business_license


def test_settings_read_env_example_fields_and_mask_secrets(repo_root: Path) -> None:
    env_example = repo_root / ".env.example"
    env_keys = set()
    for raw_line in env_example.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        env_keys.add(key.strip().lower())
        if key.strip() == "DEMO_MODE":
            assert value.strip().lower() == "false"
    assert env_keys
    assert env_keys <= set(Settings.model_fields), (
        f".env.example keys not read by Settings: {sorted(env_keys - set(Settings.model_fields))}"
    )

    settings = Settings(_env_file=None)
    assert settings.demo_mode is False
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.llm_configured is False
    assert settings.mineru_configured is False

    with_secret = Settings(
        _env_file=None,
        llm_base_url="https://example.invalid/v1",
        llm_api_key="super-secret-llm-key",
        llm_model="example-model",
    )
    assert with_secret.llm_configured is True
    assert isinstance(with_secret.llm_api_key, SecretStr)
    assert with_secret.llm_api_key.get_secret_value() == "super-secret-llm-key"
    assert "super-secret-llm-key" not in repr(with_secret)
    assert "super-secret-llm-key" not in str(with_secret)

    blank = Settings(
        _env_file=None,
        llm_base_url="",
        llm_api_key="",
        llm_model="",
        llm_backup_model="",
        llm_enable_thinking="",
        llm_reasoning_effort="",
        mineru_api_url="",
        mineru_api_key="",
    )
    assert blank.llm_base_url is None
    assert blank.llm_api_key is None
    assert blank.llm_model is None
    assert blank.llm_backup_model is None
    assert blank.llm_enable_thinking is None
    assert blank.llm_reasoning_effort is None
    assert blank.mineru_api_url is None
    assert blank.mineru_api_key is None
    assert blank.llm_configured is False
    assert blank.mineru_configured is False
    assert Settings(_env_file=None, llm_enable_thinking="false").llm_enable_thinking is False
