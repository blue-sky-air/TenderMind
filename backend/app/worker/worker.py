"""Single DB-backed worker that executes analysis jobs stage by stage."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.policy import ExternalProcessingDenied
from app.core.time import utcnow
from app.db.session import Database
from app.models.tables import DocumentRow
from app.ports import AnalysisInput, AnalysisResult, ParseDocumentInput
from app.repositories import analysis as analysis_repo
from app.repositories import documents as document_repo
from app.repositories import projects as project_repo
from app.repositories import retrieval_diagnostics as diagnostic_repo
from app.schemas.analysis_job import AnalysisJob
from app.schemas.document import DataPolicy, Document
from app.schemas.enums import AnalysisJobStatus, AnalysisStep, DocumentRole, ParseStatus
from app.schemas.parsing import ParsedDocument
from app.schemas.validation import (
    EvidenceValidationError,
    verify_evidence_ref,
    verify_evidence_refs,
    verify_match_evidence,
)
from app.services.projects.storage import resolve_document_path
from app.worker.config import WorkerSettings
from app.worker.errors import ProviderNotConfiguredError, WorkerStageError
from app.worker.providers import (
    AnalyzerResolver,
    ParserResolver,
    resolve_analysis_provider,
    resolve_document_parser,
)

TERMINAL_STATUSES = {AnalysisJobStatus.completed.value, AnalysisJobStatus.failed.value}
ACTIVE_STATUS_VALUES = {
    status.value
    for status in (
        AnalysisJobStatus.parsing,
        AnalysisJobStatus.extracting_requirements,
        AnalysisJobStatus.extracting_materials,
        AnalysisJobStatus.retrieving_evidence,
        AnalysisJobStatus.matching,
        AnalysisJobStatus.checking_rules,
    )
}


class Worker:
    """Claim queued jobs from PostgreSQL and execute them in explicit stages."""

    def __init__(
        self,
        *,
        settings: Settings,
        database: Database,
        worker_settings: WorkerSettings | None = None,
        parser_resolver: ParserResolver | None = None,
        analyzer_resolver: AnalyzerResolver | None = None,
        now: Callable[[], datetime] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings
        self.db = database
        self.worker_settings = worker_settings or WorkerSettings()
        self.parser_resolver = parser_resolver or resolve_document_parser
        # Custom resolvers keep their original Settings-only signature. The
        # default real resolver additionally receives persisted data policies.
        self.analyzer_resolver = analyzer_resolver
        self._now = now or utcnow
        self.logger = logger or logging.getLogger("tendermind.worker")

    # ------------------------------------------------------------------
    # Queue recovery and claiming
    # ------------------------------------------------------------------
    def recover_stale_jobs(self) -> list[str]:
        now = self._now()
        changed: list[str] = []
        with self.db.session() as session:
            stale_rows = analysis_repo.list_stale_active_job_rows(
                session,
                now=now,
                timeout_seconds=self.worker_settings.heartbeat_timeout_seconds,
            )
            for row in stale_rows:
                job_id = row.id
                previous_status = row.status
                attempt = row.attempt
                if row.attempt < self.worker_settings.max_attempts:
                    analysis_repo.requeue_stale_job_row(session, row, now)
                    self.logger.warning(
                        "stale analysis job %s (%s) requeued; attempt=%s",
                        job_id,
                        previous_status,
                        attempt + 1,
                    )
                else:
                    analysis_repo.fail_job_row(
                        session,
                        row,
                        code="heartbeat_timeout",
                        message="任务心跳超时且达到最大尝试次数",
                        now=now,
                    )
                    self.logger.error(
                        "stale analysis job %s (%s) failed: heartbeat timeout, attempts exhausted",
                        job_id,
                        previous_status,
                    )
                changed.append(job_id)
        return changed

    def claim_next_job(self) -> AnalysisJob | None:
        with self.db.session() as session:
            return analysis_repo.claim_next_queued_job(session, self._now())

    def run_once(self) -> str | None:
        self.recover_stale_jobs()
        job = self.claim_next_job()
        if job is None:
            return None
        self.logger.info("analysis job %s claimed (attempt=%s)", job.id, job.attempt)
        self._execute_job(job.id)
        return job.id

    # ------------------------------------------------------------------
    # Job execution
    # ------------------------------------------------------------------
    def _execute_job(self, job_id: str) -> None:
        try:
            self._run_parsing_stage(job_id)
            self._run_analysis_stages(job_id)
        except Exception as exc:  # noqa: BLE001 - mapped to safe status/error below
            self._handle_failure(job_id, exc)

    def _handle_failure(self, job_id: str, exc: Exception) -> None:
        now = self._now()
        with self.db.session() as session:
            row = analysis_repo.get_job_row(session, job_id)
            if row is None or row.status in TERMINAL_STATUSES:
                return
            stage_status = row.status
            code, message = self._map_failure(exc, stage_status)
            try:
                analysis_repo.fail_job_row(
                    session,
                    row,
                    code=code,
                    message=message,
                    now=now,
                )
            except Exception:  # noqa: BLE001 - never mask the original failure loop
                session.rollback()
                self.logger.error(
                    "analysis job %s could not transition from %s to failed",
                    job_id,
                    stage_status,
                )
                return
            self.logger.error(
                "analysis job %s failed in %s: code=%s (%s)",
                job_id,
                stage_status,
                code,
                type(exc).__name__,
            )

    def _map_failure(self, exc: Exception, stage_status: str) -> tuple[str, str]:
        if isinstance(exc, ExternalProcessingDenied):
            return ("external_processing_denied", "文档未授权外发处理，已拒绝远程调用")
        if isinstance(exc, ProviderNotConfiguredError):
            return ("provider_not_configured", str(exc))
        if isinstance(exc, WorkerStageError):
            return (exc.code, exc.message)
        if stage_status == AnalysisJobStatus.parsing.value:
            return ("parsing_failed", "文档解析失败")
        return ("analysis_failed", "分析执行失败")

    def _touch_heartbeat_session(self, session: Session, job_id: str, now: datetime) -> None:
        row = analysis_repo.get_job_row(session, job_id)
        if row is not None and row.status not in TERMINAL_STATUSES:
            row.heartbeat_at = now

    def _heartbeat(self, job_id: str) -> None:
        now = self._now()
        with self.db.session() as session:
            self._touch_heartbeat_session(session, job_id, now)
            session.commit()

    def _set_document_status(self, document_id: str, status: ParseStatus) -> None:
        now = self._now()
        with self.db.session() as session:
            row = session.get(DocumentRow, document_id)
            if row is not None:
                document_repo.set_document_parse_status(session, row, status, now)
                session.commit()

    def _run_parsing_stage(self, job_id: str) -> None:
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            project_id = job_row.project_id
            project_row = project_repo.get_project_row(session, project_id)
            if project_row is None:
                raise WorkerStageError("project_not_found", "分析任务所属项目不存在")
            project = project_repo.project_to_schema(project_row)
            documents = [
                document_repo.document_to_schema(row)
                for row in document_repo.list_document_rows(session, project_id)
            ]

        if not documents:
            raise WorkerStageError("tender_document_required", "分析任务缺少文档")

        parser = self.parser_resolver(self.settings)
        for document in documents:
            self._parse_one_document(job_id, project, document, parser)

        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            analysis_repo.transition_job_row(
                session,
                job_row,
                target=AnalysisJobStatus.extracting_requirements,
                now=now,
                completed_step=AnalysisStep.parsing.value,
            )

    def _parse_one_document(
        self,
        job_id: str,
        project,
        document: Document,
        parser,
    ) -> None:
        self._set_document_status(document.id, ParseStatus.parsing)
        self._heartbeat(job_id)
        local_path = resolve_document_path(self.settings, document.storage_path)
        if not local_path.is_file():
            self._set_document_status(document.id, ParseStatus.failed)
            raise WorkerStageError("parsing_failed", "文档文件不可读或已丢失")

        request = ParseDocumentInput(
            project=project,
            document=document,
            local_path=local_path,
            data_policy=DataPolicy(
                data_origin=document.data_origin,
                external_processing_allowed=document.external_processing_allowed,
                external_processing_note=document.external_processing_note,
            ),
        )
        try:
            parsed_raw = parser.parse(request)
        except ExternalProcessingDenied:
            self._set_document_status(document.id, ParseStatus.requires_manual_review)
            raise
        except Exception as exc:  # noqa: BLE001 - provider errors mapped to safe job error
            self._set_document_status(document.id, ParseStatus.failed)
            raise WorkerStageError("parsing_failed", "文档解析失败") from exc

        try:
            parsed = (
                parsed_raw
                if isinstance(parsed_raw, ParsedDocument)
                else ParsedDocument.model_validate(parsed_raw)
            )
        except Exception as exc:  # noqa: BLE001 - invalid provider payload
            self._set_document_status(document.id, ParseStatus.failed)
            raise WorkerStageError("parsing_failed", "文档解析结果不符合共享契约") from exc

        if (
            parsed.document_id != document.id
            or parsed.file_name != document.file_name
            or parsed.document_role != document.document_role
            or parsed.material_type != document.material_type
        ):
            self._set_document_status(document.id, ParseStatus.failed)
            raise WorkerStageError("parsing_failed", "解析结果与文档元数据不一致")

        now = self._now()
        with self.db.session() as session:
            doc_row = session.get(DocumentRow, document.id)
            if doc_row is None:
                raise WorkerStageError("document_not_found", "文档记录不存在")
            document_repo.replace_parsed_document(session, doc_row, parsed, now)
            self._touch_heartbeat_session(session, job_id, now)
            session.commit()

    def _load_analysis_input(self, job_id: str) -> tuple[str, AnalysisInput, dict[str, Document]]:
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            project_id = job_row.project_id
            project_row = project_repo.get_project_row(session, project_id)
            if project_row is None:
                raise WorkerStageError("project_not_found", "分析任务所属项目不存在")
            project = project_repo.project_to_schema(project_row)
            document_rows = document_repo.list_document_rows(session, project_id)
            document_policies = {
                row.id: document_repo.document_to_schema(row) for row in document_rows
            }
            parsed_documents: list[ParsedDocument] = []
            for doc_row in document_rows:
                if (
                    doc_row.parsed_document is None
                    or doc_row.parse_status != ParseStatus.parsed.value
                ):
                    raise WorkerStageError("parsing_incomplete", "文档尚未完成解析")
                try:
                    parsed = ParsedDocument.model_validate(doc_row.parsed_document)
                except Exception as exc:  # noqa: BLE001 - corrupted persisted snapshot
                    raise WorkerStageError("parsing_incomplete", "文档解析结果不可用") from exc
                if parsed.document_id != doc_row.id:
                    raise WorkerStageError("parsing_incomplete", "文档解析结果与文档记录不一致")
                parsed_documents.append(parsed)
            tenders = [
                item for item in parsed_documents if item.document_role == DocumentRole.tender
            ]
            if len(tenders) != 1:
                raise WorkerStageError("tender_document_required", "分析任务需要一份招标文件")
            base_date = job_row.base_date or self._now().date()
            analysis_input = AnalysisInput(
                project=project,
                tender=tenders[0],
                enterprise_materials=[
                    item
                    for item in parsed_documents
                    if item.document_role == DocumentRole.enterprise_material
                ],
                base_date=base_date,
                demo_mode=self.settings.demo_mode,
            )
            return project_id, analysis_input, document_policies

    def _validate_analysis_result(
        self,
        raw_result,
        *,
        project_id: str,
        analysis_input: AnalysisInput,
    ) -> AnalysisResult:
        try:
            result = (
                raw_result
                if isinstance(raw_result, AnalysisResult)
                else AnalysisResult.model_validate(raw_result)
            )
        except Exception as exc:  # noqa: BLE001 - invalid provider payload
            raise WorkerStageError("analysis_result_invalid", "分析结果不符合共享契约") from exc

        parsed_documents = {
            analysis_input.tender.document_id: analysis_input.tender,
            **{doc.document_id: doc for doc in analysis_input.enterprise_materials},
        }
        for requirement in result.requirements:
            if requirement.project_id != project_id:
                raise WorkerStageError("analysis_result_invalid", "分析结果项目标识不一致")
            if requirement.source.document_id != analysis_input.tender.document_id:
                raise WorkerStageError("evidence_validation_failed", "分析结果证据引用校验失败")
            try:
                verify_evidence_ref(requirement.source, parsed_documents)
            except EvidenceValidationError as exc:
                raise WorkerStageError(
                    "evidence_validation_failed", "分析结果证据引用校验失败"
                ) from exc
        for match in result.matches:
            try:
                verify_match_evidence(match, parsed_documents)
            except EvidenceValidationError as exc:
                raise WorkerStageError(
                    "evidence_validation_failed", "分析结果证据引用校验失败"
                ) from exc
        for risk in result.risks:
            if risk.project_id != project_id:
                raise WorkerStageError("analysis_result_invalid", "分析结果项目标识不一致")
            try:
                verify_evidence_refs(risk.evidence, parsed_documents)
            except EvidenceValidationError as exc:
                raise WorkerStageError(
                    "evidence_validation_failed", "分析结果证据引用校验失败"
                ) from exc
        for task in result.tasks:
            if task.project_id != project_id:
                raise WorkerStageError("analysis_result_invalid", "分析结果项目标识不一致")
        return result

    @staticmethod
    def _analyze_with_optional_diagnostics(analyzer, analysis_input: AnalysisInput):
        analyze_with_diagnostics = getattr(analyzer, "analyze_with_diagnostics", None)
        if callable(analyze_with_diagnostics):
            outcome = analyze_with_diagnostics(analysis_input)
            if not (isinstance(outcome, tuple) and len(outcome) == 2):
                raise WorkerStageError(
                    "analysis_result_invalid", "分析诊断输出不符合共享契约"
                )
            return outcome[0], outcome[1]
        return analyzer.analyze(analysis_input), None

    def _persist_retrieval_diagnostics(
        self,
        *,
        job_id: str,
        project_id: str,
        diagnostics,
    ) -> bool:
        """Persist diagnostics in an isolated transaction after job completion.

        Failure is logged with a stable code and never retried or allowed to
        alter the completed analysis result.
        """

        if diagnostics is None or not hasattr(diagnostics, "retrieval_diagnostics"):
            return False
        records = list(diagnostics.retrieval_diagnostics or [])
        try:
            with self.db.session() as session:
                job_row = analysis_repo.get_job_row(session, job_id)
                if job_row is None:
                    raise WorkerStageError("job_not_found", "分析任务不存在")
                count = diagnostic_repo.replace_job_retrieval_diagnostics(
                    session,
                    job_id=job_id,
                    project_id=project_id,
                    job_attempt=job_row.attempt,
                    records=records,
                    now=self._now(),
                )
                session.commit()
        except Exception as exc:  # noqa: BLE001 - diagnostics must not fail the job
            self.logger.warning(
                "retrieval_diagnostics_persist_failed job=%s records=%s error=%s",
                job_id,
                len(records),
                type(exc).__name__,
            )
            return False
        self.logger.info(
            "retrieval diagnostics persisted: job=%s rows=%s",
            job_id,
            count,
        )
        return True

    def _run_analysis_stages(self, job_id: str) -> None:
        project_id, analysis_input, document_policies = self._load_analysis_input(job_id)
        if self.analyzer_resolver is None:
            analyzer = resolve_analysis_provider(
                self.settings,
                document_policies=document_policies,
            )
        else:
            analyzer = self.analyzer_resolver(self.settings)
        self._heartbeat(job_id)
        raw_result, diagnostics = self._analyze_with_optional_diagnostics(
            analyzer, analysis_input
        )
        self._heartbeat(job_id)
        result = self._validate_analysis_result(
            raw_result,
            project_id=project_id,
            analysis_input=analysis_input,
        )

        # Stage: extracting_requirements (requirements + provider runs persist here)
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            analysis_repo.persist_requirements_and_provider_runs(
                session,
                job_id=job_id,
                project_id=project_id,
                result=result,
                now=now,
            )
            analysis_repo.transition_job_row(
                session,
                job_row,
                target=AnalysisJobStatus.extracting_materials,
                now=now,
                completed_step=AnalysisStep.extracting_requirements.value,
            )

        # Stage: extracting_materials (enterprise parsed docs already persisted)
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            analysis_repo.transition_job_row(
                session,
                job_row,
                target=AnalysisJobStatus.retrieving_evidence,
                now=now,
                completed_step=AnalysisStep.extracting_materials.value,
            )

        # Stage: retrieving_evidence (evidence refs were verified above)
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            analysis_repo.transition_job_row(
                session,
                job_row,
                target=AnalysisJobStatus.matching,
                now=now,
                completed_step=AnalysisStep.retrieving_evidence.value,
            )

        # Stage: matching (persist matches before rules/risks/tasks)
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            analysis_repo.persist_matches(
                session,
                job_id=job_id,
                project_id=project_id,
                matches=result.matches,
                now=now,
            )
            analysis_repo.transition_job_row(
                session,
                job_row,
                target=AnalysisJobStatus.checking_rules,
                now=now,
                completed_step=AnalysisStep.matching.value,
            )

        # Stage: checking_rules (persist risks/tasks and complete job)
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            analysis_repo.persist_risks_and_tasks(
                session,
                job_id=job_id,
                project_id=project_id,
                risks=result.risks,
                tasks=result.tasks,
                now=now,
            )
            analysis_repo.transition_job_row(
                session,
                job_row,
                target=AnalysisJobStatus.completed,
                now=now,
                completed_step=AnalysisStep.checking_rules.value,
            )
        # Read-only diagnostics are persisted after the main result transaction
        # commits and in a separate transaction; failures are isolated/logged.
        self._persist_retrieval_diagnostics(
            job_id=job_id,
            project_id=project_id,
            diagnostics=diagnostics,
        )
        self.logger.info(
            "analysis job %s completed: requirements=%s matches=%s risks=%s tasks=%s",
            job_id,
            len(result.requirements),
            len(result.matches),
            len(result.risks),
            len(result.tasks),
        )
