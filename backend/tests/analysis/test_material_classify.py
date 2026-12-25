"""Unit tests for local upload-time material-type classification."""

from __future__ import annotations

from app.schemas.enums import MaterialType
from app.services.projects.classify import classify_material_text


def test_classifies_business_license() -> None:
    result = classify_material_text(
        "营业执照 统一社会信用代码 91310000TEST 登记机关 测试市市场监督管理局 "
        "法定代表人 张三 注册资本 1000万元 经营范围 软件开发"
    )
    assert result.material_type == MaterialType.business_license
    assert result.status == "auto_detected"
    assert result.confidence > 0.6
    assert "营业执照" in result.signals


def test_classifies_certification_and_financial() -> None:
    cert = classify_material_text("ISO9001 质量管理体系认证证书 证书编号 ABC")
    assert cert.material_type == MaterialType.certification
    assert cert.status == "auto_detected"

    financial = classify_material_text(
        "2024年度审计报告 资产负债表 利润表 现金流量表 会计师事务所"
    )
    assert financial.material_type == MaterialType.financial_document
    assert financial.status == "auto_detected"


def test_unknown_text_falls_back_to_other() -> None:
    result = classify_material_text("hello world generic document without keywords")
    assert result.material_type == MaterialType.other
    assert result.status == "auto_unknown"
    assert result.confidence == 0.0


def test_empty_text_is_unknown() -> None:
    result = classify_material_text("")
    assert result.material_type == MaterialType.other
    assert result.status == "auto_unknown"


def test_ambiguous_text_is_uncertain() -> None:
    # Similar scores for two types: a type is proposed but flagged uncertain.
    result = classify_material_text("营业执照 审计报告")
    assert result.status == "auto_uncertain"
    assert result.material_type in {
        MaterialType.business_license,
        MaterialType.financial_document,
    }


def test_filename_hint_counts() -> None:
    result = classify_material_text("", file_name="iso9001_certificate.pdf")
    assert result.material_type == MaterialType.certification
    assert result.status == "auto_uncertain"
    assert any(signal.startswith("文件名:") for signal in result.signals)
