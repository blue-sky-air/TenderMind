"""Service ports shared by P1-01 (parsing), P1-02 (analysis) and P1-03 (worker).

These interfaces cover only the Phase 1 vertical loop; no plugin marketplace or
generic workflow abstraction is introduced.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.document import DataPolicy, Document
from app.schemas.enums import DocumentRole
from app.schemas.matching import MatchResult
from app.schemas.parsing import ParsedDocument
from app.schemas.project import Project
from app.schemas.provider import ProviderRunMeta
from app.schemas.requirement import Requirement
from app.schemas.risk import Risk
from app.schemas.task import Task


class ParseDocumentInput(BaseModel):
    """Input for the document parser port (local or remote MinerU)."""

    model_config = ConfigDict(extra="forbid")

    project: Project
    document: Document
    local_path: Path
    data_policy: DataPolicy

    @model_validator(mode="after")
    def _check_input(self) -> ParseDocumentInput:
        if self.document.project_id != self.project.id:
            raise ValueError("document.project_id must equal project.id")
        if (
            self.data_policy.data_origin != self.document.data_origin
            or self.data_policy.external_processing_allowed
            != self.document.external_processing_allowed
            or self.data_policy.external_processing_note != self.document.external_processing_note
        ):
            raise ValueError("data_policy must match the document's saved data policy")
        return self


class AnalysisInput(BaseModel):
    """Input for the analysis engine port."""

    model_config = ConfigDict(extra="forbid")

    project: Project
    tender: ParsedDocument
    enterprise_materials: list[ParsedDocument] = Field(default_factory=list)
    base_date: date
    demo_mode: bool = False

    @model_validator(mode="after")
    def _check_input(self) -> AnalysisInput:
        if self.tender.document_role != DocumentRole.tender:
            raise ValueError("tender parsed document must have document_role=tender")
        seen_ids = {self.tender.document_id}
        for material in self.enterprise_materials:
            if material.document_role != DocumentRole.enterprise_material:
                raise ValueError(
                    f"material {material.document_id} must have document_role=enterprise_material"
                )
            if material.document_id in seen_ids:
                raise ValueError(f"duplicate parsed document id {material.document_id}")
            seen_ids.add(material.document_id)
        return self


class AnalysisResult(BaseModel):
    """Output of the analysis engine port.

    Rules are carried in `MatchResult.rule_results`; provider run metadata is
    returned so P1-03 can persist `provider_runs` and link matches by id.
    """

    model_config = ConfigDict(extra="forbid")

    requirements: list[Requirement] = Field(default_factory=list)
    matches: list[MatchResult] = Field(default_factory=list)
    risks: list[Risk] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list)
    provider_runs: list[ProviderRunMeta] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_result(self) -> AnalysisResult:
        requirement_ids: set[str] = set()
        project_ids: set[str] = set()
        for requirement in self.requirements:
            if requirement.id in requirement_ids:
                raise ValueError(f"duplicate requirement id {requirement.id}")
            requirement_ids.add(requirement.id)
            project_ids.add(requirement.project_id)

        provider_run_ids = {run.id for run in self.provider_runs}
        if len(provider_run_ids) != len(self.provider_runs):
            raise ValueError("duplicate provider_run id")

        match_ids: set[str] = set()
        for match in self.matches:
            if match.id in match_ids:
                raise ValueError(f"duplicate match id {match.id}")
            match_ids.add(match.id)
            if match.requirement_id not in requirement_ids:
                raise ValueError(
                    f"match {match.id} references unknown requirement {match.requirement_id}"
                )
            if match.provider_run_id not in provider_run_ids:
                raise ValueError(
                    f"match {match.id} references unknown provider_run {match.provider_run_id}"
                )

        risk_ids: set[str] = set()
        for risk in self.risks:
            if risk.id in risk_ids:
                raise ValueError(f"duplicate risk id {risk.id}")
            risk_ids.add(risk.id)
            project_ids.add(risk.project_id)
            if risk.requirement_id not in requirement_ids:
                raise ValueError(
                    f"risk {risk.id} references unknown requirement {risk.requirement_id}"
                )
            if risk.match_id not in match_ids:
                raise ValueError(f"risk {risk.id} references unknown match {risk.match_id}")

        task_ids: set[str] = set()
        for task in self.tasks:
            if task.id in task_ids:
                raise ValueError(f"duplicate task id {task.id}")
            task_ids.add(task.id)
            project_ids.add(task.project_id)
            if task.requirement_id is not None and task.requirement_id not in requirement_ids:
                raise ValueError(
                    f"task {task.id} references unknown requirement {task.requirement_id}"
                )
            if task.risk_id is not None and task.risk_id not in risk_ids:
                raise ValueError(f"task {task.id} references unknown risk {task.risk_id}")

        if len(project_ids) > 1:
            raise ValueError("analysis result must belong to a single project")
        return self


@runtime_checkable
class DocumentParserPort(Protocol):
    def parse(self, request: ParseDocumentInput) -> ParsedDocument:
        """Parse one document into the standardized ParsedDocument contract."""
        ...


@runtime_checkable
class AnalysisPort(Protocol):
    def analyze(self, request: AnalysisInput) -> AnalysisResult:
        """Extract requirements, match materials, check rules, and propose risks/tasks."""
        ...
