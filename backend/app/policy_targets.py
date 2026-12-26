"""External-processing target names shared by schemas and policy gates."""

from __future__ import annotations

from typing import Literal

ExternalTarget = Literal["mineru", "llm", "embedding", "reranker"]

EXTERNAL_TARGETS: tuple[ExternalTarget, ...] = ("mineru", "llm", "embedding", "reranker")
