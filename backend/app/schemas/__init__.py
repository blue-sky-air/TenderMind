"""Shared Pydantic schemas for TenderMind Phase 1."""

from app.schemas.analysis_job import (
    ACTIVE_ANALYSIS_STATUSES,
    ALLOWED_ANALYSIS_TRANSITIONS,
    TERMINAL_ANALYSIS_STATUSES,
    AnalysisJob,
    AnalysisTransitionError,
    validate_analysis_transition,
)
from app.schemas.api import (
    AnalysisCreateRequest,
    DocumentUploadMetadata,
    ErrorResponse,
    HealthResponse,
    MatchReviewRequest,
    ProjectCreate,
    ProjectDetail,
    ProjectUpdate,
)
from app.schemas.bundle import ProjectAnalysisBundle
from app.schemas.document import DataPolicy, Document
from app.schemas.enums import (
    AnalysisJobStatus,
    AnalysisStep,
    DataOrigin,
    DocumentRole,
    MatchStatus,
    MaterialType,
    ParseStatus,
    RequirementCategory,
    ReviewStatus,
    RiskSeverity,
    RuleResultStatus,
    TaskPriority,
    TaskStatus,
)
from app.schemas.evidence import BBox, EvidenceRef
from app.schemas.matching import MatchResult, RuleResult
from app.schemas.parsing import (
    ParsedBlock,
    ParsedDocument,
    ParsedLine,
    ParsedPage,
    ParsedTable,
    ParseMetadata,
    WarningItem,
)
from app.schemas.project import Project
from app.schemas.provider import ProviderRun, ProviderRunMeta, TokenUsage
from app.schemas.requirement import Requirement
from app.schemas.risk import Risk
from app.schemas.task import Task
from app.schemas.validation import (
    EvidenceValidationError,
    normalize_whitespace,
    verify_evidence_ref,
    verify_evidence_refs,
    verify_match_evidence,
)

__all__ = [
    "ACTIVE_ANALYSIS_STATUSES",
    "ALLOWED_ANALYSIS_TRANSITIONS",
    "TERMINAL_ANALYSIS_STATUSES",
    "AnalysisCreateRequest",
    "AnalysisJob",
    "AnalysisJobStatus",
    "AnalysisStep",
    "AnalysisTransitionError",
    "BBox",
    "DataOrigin",
    "DataPolicy",
    "Document",
    "DocumentRole",
    "DocumentUploadMetadata",
    "ErrorResponse",
    "EvidenceRef",
    "EvidenceValidationError",
    "HealthResponse",
    "MatchResult",
    "MatchReviewRequest",
    "MatchStatus",
    "MaterialType",
    "ParseMetadata",
    "ParseStatus",
    "ParsedBlock",
    "ParsedDocument",
    "ParsedLine",
    "ParsedPage",
    "ParsedTable",
    "Project",
    "ProjectAnalysisBundle",
    "ProjectCreate",
    "ProjectDetail",
    "ProjectUpdate",
    "ProviderRun",
    "ProviderRunMeta",
    "Requirement",
    "RequirementCategory",
    "ReviewStatus",
    "Risk",
    "RiskSeverity",
    "RuleResult",
    "RuleResultStatus",
    "Task",
    "TaskPriority",
    "TaskStatus",
    "TokenUsage",
    "WarningItem",
    "normalize_whitespace",
    "validate_analysis_transition",
    "verify_evidence_ref",
    "verify_evidence_refs",
    "verify_match_evidence",
]
