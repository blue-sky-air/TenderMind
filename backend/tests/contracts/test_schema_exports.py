"""Contract tests: JSON Schema files stay in sync with Pydantic models and examples."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
import pytest

from app.schemas import ParsedDocument, ProjectAnalysisBundle
from app.schemas.registry import SCHEMA_MODELS


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_schema_files_match_pydantic_models(contracts_root: Path) -> None:
    schemas_dir = contracts_root / "schemas"
    expected_names = {f"{name}.schema.json" for name in SCHEMA_MODELS}
    actual_names = {path.name for path in schemas_dir.glob("*.schema.json")}
    assert actual_names == expected_names
    for name, model in SCHEMA_MODELS.items():
        on_disk = _read_json(schemas_dir / f"{name}.schema.json")
        generated = model.model_json_schema(mode="validation")
        assert on_disk == generated, (
            f"{name}.schema.json is stale; run "
            "`python backend/scripts/export_contract_schemas.py` from the repo root"
        )


def test_complete_example_validates_against_pydantic_and_json_schema(
    contracts_root: Path,
) -> None:
    example = _read_json(contracts_root / "examples" / "complete_analysis.json")
    bundle = ProjectAnalysisBundle.model_validate(example)
    assert bundle.project.id == "proj_demo_001"
    assert len(bundle.requirements) == 4
    assert len(bundle.matches) == 4
    assert {match.status.value for match in bundle.matches} == {
        "matched",
        "missing",
        "expired",
        "mismatch",
    }
    schema = _read_json(contracts_root / "schemas" / "project_analysis_bundle.schema.json")
    jsonschema.Draft202012Validator(schema).validate(example)


def test_parsed_document_example_validates_against_pydantic_and_json_schema(
    contracts_root: Path,
) -> None:
    example = _read_json(contracts_root / "examples" / "parsed_document.json")
    document = ParsedDocument.model_validate(example)
    assert document.page_count == 1
    assert document.pages[0].page_number == 1
    schema = _read_json(contracts_root / "schemas" / "parsed_document.schema.json")
    jsonschema.Draft202012Validator(schema).validate(example)


def test_json_schema_rejects_invalid_enum_and_page(contracts_root: Path) -> None:
    schema = _read_json(contracts_root / "schemas" / "project_analysis_bundle.schema.json")
    validator = jsonschema.Draft202012Validator(schema)
    example = _read_json(contracts_root / "examples" / "complete_analysis.json")

    invalid_status = copy.deepcopy(example)
    invalid_status["matches"][0]["status"] = "approved"
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(invalid_status)

    invalid_page = copy.deepcopy(example)
    invalid_page["requirements"][0]["source"]["page_number"] = 0
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(invalid_page)
