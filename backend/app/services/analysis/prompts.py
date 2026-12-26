"""Prompt loading for the P1-02 analysis pipeline.

Prompt text files live in `backend/prompts/` and carry the prompt version in
their first line (`# prompt_version: ...`). Versions are recorded on every
ProviderRunMeta / MatchResult so real, fixture and mock runs never mix.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"

_VERSION_RE = re.compile(r"^#\s*prompt_version:\s*(\S+)\s*$", re.MULTILINE)

PROMPT_FILES = {
    "select_requirements": "select_requirement_candidates_v1.txt",
    "extract_requirements": "extract_requirements_v2.txt",
    "extract_materials": "extract_material_facts_v2.txt",
    "match_evidence": "match_evidence_v3.txt",
}


@dataclass(frozen=True)
class PromptTemplate:
    key: str
    version: str
    text: str


@cache
def load_prompt(key: str) -> PromptTemplate:
    file_name = PROMPT_FILES[key]
    path = PROMPTS_DIR / file_name
    text = path.read_text(encoding="utf-8")
    match = _VERSION_RE.search(text)
    if match is None:
        raise ValueError(f"prompt {file_name} is missing '# prompt_version:' header")
    return PromptTemplate(key=key, version=match.group(1), text=text)
