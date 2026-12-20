"""Complete project analysis snapshot bundle used by the contract example."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.analysis_job import AnalysisJob
from app.schemas.document import Document
from app.schemas.enums import DocumentRole
from app.schemas.matching import MatchResult
from app.schemas.parsing import ParsedDocument
from app.schemas.project import Project
from app.schemas.provider import ProviderRun
from app.schemas.requirement import Requirement
from app.schemas.risk import Risk
from app.schemas.task import Task
from app.schemas.validation import (
    EvidenceValidationError,
    verify_evidence_ref,
    verify_evidence_refs,
    verify_match_evidence,
)


class ProjectAnalysisBundle(BaseModel):
    """Self-contained snapshot: requirement → evidence → match → rule → risk → task."""

    model_config = ConfigDict(extra="forbid")

    project: Project
    documents: list[Document]
    parsed_documents: list[ParsedDocument] = Field(default_factory=list)
    analysis_job: AnalysisJob
    requirements: list[Requirement]
    matches: list[MatchResult]
    risks: list[Risk]
    tasks: list[Task]
    provider_runs: list[ProviderRun] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_cross_references(self) -> ProjectAnalysisBundle:
        project_id = self.project.id

        documents_by_id: dict[str, Document] = {}
        for document in self.documents:
            if document.project_id != project_id:
                raise ValueError(
                    f"document {document.id} project_id {document.project_id} "
                    f"!= project {project_id}"
                )
            if document.id in documents_by_id:
                raise ValueError(f"duplicate document id {document.id}")
            documents_by_id[document.id] = document

        if self.analysis_job.project_id != project_id:
            raise ValueError("analysis_job.project_id must equal project.id")

        parsed_by_id: dict[str, ParsedDocument] = {}
        for parsed in self.parsed_documents:
            document = documents_by_id.get(parsed.document_id)
            if document is None:
                raise ValueError(f"parsed document {parsed.document_id} is not in documents")
            if parsed.document_id in parsed_by_id:
                raise ValueError(f"duplicate parsed document id {parsed.document_id}")
            if (
                parsed.document_role != document.document_role
                or parsed.material_type != document.material_type
            ):
                raise ValueError(
                    f"parsed document {parsed.document_id} role/material_type must match document"
                )
            parsed_by_id[parsed.document_id] = parsed

        requirements_by_id: dict[str, Requirement] = {}
        for requirement in self.requirements:
            if requirement.project_id != project_id:
                raise ValueError(f"requirement {requirement.id} project_id mismatch")
            if requirement.id in requirements_by_id:
                raise ValueError(f"duplicate requirement id {requirement.id}")
            source_document = documents_by_id.get(requirement.source.document_id)
            if source_document is None:
                raise ValueError(
                    f"requirement {requirement.id} source document "
                    f"{requirement.source.document_id} is not in documents"
                )
            if source_document.document_role != DocumentRole.tender:
                raise ValueError(f"requirement {requirement.id} source must be a tender document")
            if parsed_by_id:
                try:
                    verify_evidence_ref(requirement.source, parsed_by_id)
                except EvidenceValidationError as exc:
                    raise ValueError(f"requirement {requirement.id}: {exc}") from exc
            requirements_by_id[requirement.id] = requirement

        provider_runs_by_id: dict[str, ProviderRun] = {}
        for provider_run in self.provider_runs:
            if provider_run.project_id != project_id:
                raise ValueError(f"provider_run {provider_run.id} project_id mismatch")
            if provider_run.analysis_job_id is not None and provider_run.analysis_job_id != (
                self.analysis_job.id
            ):
                raise ValueError(f"provider_run {provider_run.id} analysis_job_id mismatch")
            if provider_run.id in provider_runs_by_id:
                raise ValueError(f"duplicate provider_run id {provider_run.id}")
            provider_runs_by_id[provider_run.id] = provider_run

        matches_by_id: dict[str, MatchResult] = {}
        for match in self.matches:
            if match.id in matches_by_id:
                raise ValueError(f"duplicate match id {match.id}")
            if match.requirement_id not in requirements_by_id:
                raise ValueError(
                    f"match {match.id} references unknown requirement {match.requirement_id}"
                )
            if match.provider_run_id not in provider_runs_by_id:
                raise ValueError(
                    f"match {match.id} references unknown provider_run {match.provider_run_id}"
                )
            for evidence in match.evidence:
                if evidence.document_id not in documents_by_id:
                    raise ValueError(
                        f"match {match.id} evidence document {evidence.document_id} "
                        "is not in documents"
                    )
            if parsed_by_id:
                try:
                    verify_match_evidence(match, parsed_by_id)
                except EvidenceValidationError as exc:
                    raise ValueError(f"match {match.id}: {exc}") from exc
            matches_by_id[match.id] = match

        risks_by_id: dict[str, Risk] = {}
        for risk in self.risks:
            if risk.id in risks_by_id:
                raise ValueError(f"duplicate risk id {risk.id}")
            if risk.project_id != project_id:
                raise ValueError(f"risk {risk.id} project_id mismatch")
            if risk.requirement_id not in requirements_by_id:
                raise ValueError(
                    f"risk {risk.id} references unknown requirement {risk.requirement_id}"
                )
            if risk.match_id not in matches_by_id:
                raise ValueError(f"risk {risk.id} references unknown match {risk.match_id}")
            for evidence in risk.evidence:
                if evidence.document_id not in documents_by_id:
                    raise ValueError(
                        f"risk {risk.id} evidence document {evidence.document_id} "
                        "is not in documents"
                    )
            if parsed_by_id:
                try:
                    verify_evidence_refs(risk.evidence, parsed_by_id)
                except EvidenceValidationError as exc:
                    raise ValueError(f"risk {risk.id}: {exc}") from exc
            risks_by_id[risk.id] = risk

        task_ids: set[str] = set()
        for task in self.tasks:
            if task.id in task_ids:
                raise ValueError(f"duplicate task id {task.id}")
            task_ids.add(task.id)
            if task.project_id != project_id:
                raise ValueError(f"task {task.id} project_id mismatch")
            if task.requirement_id is not None and task.requirement_id not in requirements_by_id:
                raise ValueError(
                    f"task {task.id} references unknown requirement {task.requirement_id}"
                )
            if task.risk_id is not None and task.risk_id not in risks_by_id:
                raise ValueError(f"task {task.id} references unknown risk {task.risk_id}")

        return self
