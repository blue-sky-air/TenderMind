"""Export Pydantic contracts to deterministic JSON Schema files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
SCHEMAS_DIR = REPO_ROOT / "contracts" / "schemas"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.registry import SCHEMA_MODELS  # noqa: E402


def schema_payload(name: str) -> dict:
    return SCHEMA_MODELS[name].model_json_schema(mode="validation")


def render_schema(name: str) -> str:
    return json.dumps(schema_payload(name), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_schemas() -> list[Path]:
    SCHEMAS_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in sorted(SCHEMA_MODELS):
        path = SCHEMAS_DIR / f"{name}.schema.json"
        path.write_text(render_schema(name), encoding="utf-8")
        written.append(path)
    return written


def main() -> None:
    paths = write_schemas()
    print(f"Wrote {len(paths)} JSON Schema files to {SCHEMAS_DIR}")


if __name__ == "__main__":
    main()
