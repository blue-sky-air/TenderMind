from __future__ import annotations

from src.extract import build_requirements, extract_outputs
from src.providers import MockProvider, load_prompt


def test_extraction_produces_17_atomic_grounded_requirements(tender, golden):
    outputs = extract_outputs(tender)
    assert len(outputs) == golden["expected_requirement_count"] == 17
    requirements = build_requirements(tender, outputs)
    assert [req.requirement_id for req in requirements] == [
        f"R{i:03d}" for i in range(1, 18)
    ]
    # Physical page numbers are 1-based and source_text is verbatim on that page.
    pages = {p["page_number"]: p["text"] for p in tender["pages"]}
    for req in requirements:
        assert req.page_number in (1, 2, 3, 4)
        assert req.source_text in pages[req.page_number]


def test_compound_requirement_split_into_atomic_items(tender):
    requirements = build_requirements(tender, extract_outputs(tender))
    by_id = {req.requirement_id: req for req in requirements}
    assert by_id["R005"].source_text == "拟派项目经理须具备机电工程专业二级及以上注册建造师证书"
    assert by_id["R006"].source_text == "提供近3个月在本单位缴纳社保证明"
    assert by_id["R005"].page_number == by_id["R006"].page_number == 2
    assert by_id["R005"].source_sentence == by_id["R006"].source_sentence
    assert by_id["R005"].category.value == "qualification"
    assert by_id["R006"].category.value == "qualification"


def test_scoring_items_are_not_marked_mandatory(tender):
    requirements = build_requirements(tender, extract_outputs(tender))
    scoring = [req for req in requirements if req.category.value == "scoring"]
    assert [req.requirement_id for req in scoring] == ["R014"]
    assert scoring[0].mandatory is False
    assert all(req.mandatory for req in requirements if req.category.value != "scoring")


def test_all_five_categories_present(tender):
    requirements = build_requirements(tender, extract_outputs(tender))
    assert {req.category.value for req in requirements} == {
        "qualification",
        "business",
        "technical",
        "scoring",
        "submission",
    }


def test_mock_provider_labels_itself_and_does_not_claim_real_model():
    provider = MockProvider()
    assert provider.name == "mock"
    assert provider.detail == "deterministic_heuristic_mock"


def test_prompts_are_versioned_files():
    extract_prompt, extract_version = load_prompt("extract_requirements_v1.txt")
    match_prompt, match_version = load_prompt("match_evidence_v1.txt")
    assert extract_version == "extract_requirements_v1"
    assert match_version == "match_evidence_v1"
    assert "{pages_json}" in extract_prompt
    assert "{evidence_candidates_json}" in match_prompt
