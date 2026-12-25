"""Shared enums frozen by P1-00."""

from enum import StrEnum


class RequirementCategory(StrEnum):
    qualification = "qualification"
    business = "business"
    technical = "technical"
    scoring = "scoring"
    submission = "submission"


class MatchStatus(StrEnum):
    matched = "matched"
    missing = "missing"
    partially_matched = "partially_matched"
    mismatch = "mismatch"
    expired = "expired"
    pending_review = "pending_review"


class RiskSeverity(StrEnum):
    critical = "critical"
    high = "high"
    medium = "medium"
    low = "low"
    info = "info"


class RiskStatus(StrEnum):
    open = "open"
    acknowledged = "acknowledged"
    dismissed = "dismissed"


class ReviewStatus(StrEnum):
    unreviewed = "unreviewed"
    confirmed = "confirmed"
    needs_followup = "needs_followup"


class RuleResultStatus(StrEnum):
    pass_ = "pass"
    fail = "fail"
    not_found = "not_found"
    undetermined = "undetermined"


class DataOrigin(StrEnum):
    public_real = "public_real"
    synthetic = "synthetic"
    user_upload = "user_upload"


class DocumentRole(StrEnum):
    tender = "tender"
    enterprise_material = "enterprise_material"


class MaterialType(StrEnum):
    business_license = "business_license"
    qualification_certificate = "qualification_certificate"
    certification = "certification"
    project_experience = "project_experience"
    personnel_certificate = "personnel_certificate"
    financial_document = "financial_document"
    technical_document = "technical_document"
    credit_record = "credit_record"
    tax_social_security = "tax_social_security"
    other = "other"


class ParseStatus(StrEnum):
    uploaded = "uploaded"
    parsing = "parsing"
    parsed = "parsed"
    failed = "failed"
    requires_manual_review = "requires_manual_review"


class TaskPriority(StrEnum):
    high = "high"
    medium = "medium"
    low = "low"


class TaskStatus(StrEnum):
    todo = "todo"
    in_progress = "in_progress"
    completed = "completed"


class AnalysisJobStatus(StrEnum):
    queued = "queued"
    parsing = "parsing"
    extracting_requirements = "extracting_requirements"
    extracting_materials = "extracting_materials"
    retrieving_evidence = "retrieving_evidence"
    matching = "matching"
    checking_rules = "checking_rules"
    paused = "paused"
    completed = "completed"
    failed = "failed"


class AnalysisStep(StrEnum):
    parsing = "parsing"
    extracting_requirements = "extracting_requirements"
    extracting_materials = "extracting_materials"
    retrieving_evidence = "retrieving_evidence"
    matching = "matching"
    checking_rules = "checking_rules"
