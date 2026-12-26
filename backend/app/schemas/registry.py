"""Registry of Pydantic models exported to `contracts/schemas/`."""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.analysis_job import AnalysisJob
from app.schemas.api import (
    AnalysisCreateRequest,
    DashboardSummary,
    DocumentUploadMetadata,
    ErrorResponse,
    HealthResponse,
    MatchReviewRequest,
    ProjectCreate,
    ProjectDetail,
    ProjectUpdate,
    RiskStatusUpdate,
    TaskStatusUpdate,
)
from app.schemas.bundle import ProjectAnalysisBundle
from app.schemas.document import Document
from app.schemas.evidence import EvidenceRef
from app.schemas.matching import MatchResult
from app.schemas.parsing import ParsedDocument
from app.schemas.project import Project
from app.schemas.provider import ProviderRun
from app.schemas.requirement import Requirement
from app.schemas.risk import Risk
from app.schemas.task import Task

SCHEMA_MODELS: dict[str, type[BaseModel]] = {
    "analysis_create": AnalysisCreateRequest,
    "analysis_job": AnalysisJob,
    "dashboard_summary": DashboardSummary,
    "document": Document,
    "document_upload": DocumentUploadMetadata,
    "error_response": ErrorResponse,
    "evidence_ref": EvidenceRef,
    "health_response": HealthResponse,
    "match_result": MatchResult,
    "match_review": MatchReviewRequest,
    "parsed_document": ParsedDocument,
    "project": Project,
    "project_analysis_bundle": ProjectAnalysisBundle,
    "project_create": ProjectCreate,
    "project_detail": ProjectDetail,
    "project_update": ProjectUpdate,
    "provider_run": ProviderRun,
    "requirement": Requirement,
    "risk": Risk,
    "risk_status_update": RiskStatusUpdate,
    "task": Task,
    "task_status_update": TaskStatusUpdate,
}
