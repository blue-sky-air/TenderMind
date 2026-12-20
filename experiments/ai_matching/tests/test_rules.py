from __future__ import annotations

import pytest

from src.rules import (
    evaluate_amount_threshold,
    evaluate_certificate_validity,
    evaluate_company_name_consistency,
    evaluate_rules_for_requirement,
    extract_labeled_names,
)
from src.schemas import Requirement


def make_req(source_text: str, requirement_id: str = "R003") -> Requirement:
    return Requirement(
        requirement_id=requirement_id,
        document_id="doc",
        category="qualification",
        mandatory=True,
        page_number=1,
        source_text=source_text,
        source_sentence=source_text + "。",
    )


def test_certificate_expiry_before_equal_after_base_date():
    req = make_req("资质证书须在有效期内")
    before = evaluate_certificate_validity(
        req, "企业名称：甲公司\n有效期至：2026年6月30日", "2026-12-20"
    )
    same_day = evaluate_certificate_validity(
        req, "有效期至：2026年12月20日", "2026-12-20"
    )
    after = evaluate_certificate_validity(
        req, "有效期至：2027年1月1日", "2026-12-20"
    )
    assert before is not None and before.result.value == "fail"
    assert before.inputs == {"base_date": "2026-12-20", "expiry_date": "2026-06-30"}
    assert "已过期" in before.reason
    assert same_day is not None and same_day.result.value == "pass"
    assert after is not None and after.result.value == "pass"


def test_certificate_rule_returns_none_without_expiry_date():
    req = make_req("资质证书须在有效期内")
    assert evaluate_certificate_validity(req, "无日期文本", "2026-12-20") is None


def test_company_name_consistency_detects_conflict_and_normalizes_whitespace():
    req = make_req("投标人未被列入失信被执行人名单", "R007")
    conflict = evaluate_company_name_consistency(
        req,
        "承诺单位：华信智联科技（北京）有限公司\n未被列入失信被执行人名单。",
        "华信智联科技有限公司",
    )
    assert conflict is not None
    assert conflict.result.value == "fail"
    assert conflict.inputs["registered_name"] == "华信智联科技有限公司"
    assert "不一致" in conflict.reason

    same = evaluate_company_name_consistency(
        req, "企业名称： 华信智联　科技有限公司", "华信智联科技有限公司"
    )
    assert same is not None and same.result.value == "pass"


def test_company_name_rule_ignores_project_name_field():
    names = extract_labeled_names("项目名称：合成园区网络改造项目\n承包人：华信智联科技有限公司")
    assert names == [{"label": "承包人", "value": "华信智联科技有限公司"}]


def test_company_name_rule_returns_none_when_no_name_field():
    req = make_req("投标文件须在2027年1月15日前递交")
    assert evaluate_company_name_consistency(req, "本页未出现名称字段", "甲公司") is None


def test_amount_threshold_boundary_and_failure_reason():
    req = make_req("投标人近三年类似项目合同累计金额不低于人民币300万元", "R010")
    fail = evaluate_amount_threshold(
        req,
        "业绩一：合同金额人民币128万元\n业绩二：合同金额人民币86万元",
    )
    assert fail is not None
    assert fail.result.value == "fail"
    assert fail.inputs["observed_total_wan"] == 214.0
    assert fail.inputs["threshold_wan"] == 300.0
    assert "低于要求阈值" in fail.reason

    exact = evaluate_amount_threshold(req, "合同金额人民币200万元\n合同金额人民币100万元")
    assert exact is not None and exact.result.value == "pass"


def test_amount_rule_returns_none_without_threshold_or_amounts():
    req = make_req("投标人须提供类似项目合同协议书和中标通知书", "R008")
    assert evaluate_amount_threshold(req, "合同金额人民币128万元") is None
    req_with_threshold = make_req("合同累计金额不低于人民币300万元", "R010")
    assert evaluate_amount_threshold(req_with_threshold, "没有金额") is None


def test_combined_rule_triggers_are_deterministic_and_record_inputs():
    req = make_req("资质证书须在有效期内", "R003")
    text = "企业名称：华信智联科技有限公司\n有效期至：2026年6月30日"
    first = evaluate_rules_for_requirement(req, text, "华信智联科技有限公司", "2026-12-20")
    second = evaluate_rules_for_requirement(req, text, "华信智联科技有限公司", "2026-12-20")
    assert [r.model_dump() for r in first] == [r.model_dump() for r in second]
    assert {r.rule_type.value for r in first} == {
        "certificate_validity",
        "company_name_consistency",
    }
    assert all(r.provider == "deterministic_rule" for r in first)
    assert all(r.inputs and r.reason for r in first)
