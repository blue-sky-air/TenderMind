"""Single DB-backed worker that executes analysis jobs stage by stage."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from types import SimpleNamespace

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
from app.schemas.analysis_job import AnalysisJob, validate_analysis_transition
from app.schemas.document import DataPolicy, Document
from app.schemas.enums import AnalysisJobStatus, AnalysisStep, DocumentRole, ParseStatus
from app.schemas.parsing import ParsedDocument
from app.schemas.pipeline import ParserMode, PipelineSnapshot
from app.schemas.validation import (
    EvidenceValidationError,
    verify_evidence_ref,
    verify_evidence_refs,
    verify_match_evidence,
)
from app.services.analysis.engine import PauseRequested
from app.services.analysis.llm_schemas import MaterialExtractionResponse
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
        self._local_ml_client = None
        self._local_ml_providers: dict[str, tuple[object | None, object | None]] = {}

    def close(self) -> None:
        client = self._local_ml_client
        self._local_ml_client = None
        self._local_ml_providers = {}
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001 - shutdown must not mask the real outcome
                pass

    def _get_local_ml_client(self):
        if self._local_ml_client is None:
            from app.services.retrieval.local_ml_client import LocalMLClient

            self._local_ml_client = LocalMLClient(self.settings.local_ml_python)
        return self._local_ml_client

    def _get_local_ml_providers(
        self, snapshot: PipelineSnapshot
    ) -> tuple[object | None, object | None]:
        """Return cached subprocess-backed local providers for this snapshot.

        Only used when a local ML interpreter is configured (settings or
        ``P3_ML_PYTHON``); otherwise returns ``(None, None)`` and the factory
        falls back to in-process providers, whose failures degrade inside
        the hybrid retriever the same way.
        """
        import os

        effective = snapshot.effective
        wants_local = (
            effective.embedding.route.value == "local" or effective.reranker.route.value == "local"
        )
        if not wants_local:
            return None, None
        if not (self.settings.local_ml_python or os.environ.get("P3_ML_PYTHON")):
            return None, None
        cache_key = effective.model_dump_json()
        cached = self._local_ml_providers.get(cache_key)
        if cached is not None:
            return cached
        from app.services.retrieval.local_ml_client import (
            WorkerEmbeddingProvider,
            WorkerReranker,
        )

        client = self._get_local_ml_client()
        embedder: object | None = None
        reranker: object | None = None
        try:
            if effective.embedding.route.value == "local":
                embedder = WorkerEmbeddingProvider.load(
                    client,
                    model_id=effective.embedding.model_id or "Qwen/Qwen3-Embedding-0.6B",
                    max_length=effective.embedding.max_length,
                    batch_size=effective.embedding.batch_size,
                    query_instruction=effective.embedding.query_instruction,
                    revision=effective.embedding.revision,
                )
            if effective.reranker.route.value == "local":
                reranker = WorkerReranker.load(
                    client,
                    model_id=effective.reranker.model_id or "Qwen/Qwen3-Reranker-0.6B",
                    max_length=effective.reranker.max_length,
                    batch_size=effective.reranker.batch_size,
                    instruction=effective.reranker.instruction,
                    revision=effective.reranker.revision,
                )
        except Exception as exc:  # noqa: BLE001 - degrade to in-process/BM25 paths
            self.logger.warning("local ML subprocess unavailable: %s", type(exc).__name__)
            return None, None
        result = (embedder, reranker)
        self._local_ml_providers[cache_key] = result
        return result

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
        except PauseRequested:
            self._handle_pause(job_id)
        except Exception as exc:  # noqa: BLE001 - mapped to safe status/error below
            self._handle_failure(job_id, exc)

    def _raise_if_paused(self, job_id: str) -> None:
        with self.db.session() as session:
            row = analysis_repo.get_job_row(session, job_id)
            if row is not None and row.pause_requested:
                raise PauseRequested

    def _handle_pause(self, job_id: str) -> None:
        now = self._now()
        with self.db.session() as session:
            row = analysis_repo.get_job_row(session, job_id)
            if row is None or row.status in TERMINAL_STATUSES:
                return
            if row.status == AnalysisJobStatus.paused.value:
                return
            # current_step already names the resume point for active jobs;
            # a just-claimed job sits at parsing. Transition validates the move.
            validate_analysis_transition(AnalysisJobStatus(row.status), AnalysisJobStatus.paused)
            row.status = AnalysisJobStatus.paused.value
            row.heartbeat_at = now
            session.commit()
        self.logger.info("analysis job %s paused by user request", job_id)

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
                exc_info=exc,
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

    # Forward-only sub-stage order used for progress reporting and for
    # tolerating statuses the engine callback may already have advanced.
    _STAGE_ORDER = (
        AnalysisJobStatus.parsing.value,
        AnalysisJobStatus.extracting_requirements.value,
        AnalysisJobStatus.extracting_materials.value,
        AnalysisJobStatus.retrieving_evidence.value,
        AnalysisJobStatus.matching.value,
        AnalysisJobStatus.checking_rules.value,
        AnalysisJobStatus.completed.value,
    )

    def _set_progress(self, job_id: str, step: str) -> None:
        """Persist engine sub-stage progress (best-effort, never raises)."""
        previous_by_target = {
            AnalysisJobStatus.extracting_materials.value: (
                AnalysisJobStatus.extracting_requirements.value
            ),
            AnalysisJobStatus.retrieving_evidence.value: (
                AnalysisJobStatus.extracting_materials.value
            ),
            AnalysisJobStatus.matching.value: (AnalysisJobStatus.retrieving_evidence.value),
        }
        previous = previous_by_target.get(step)
        try:
            now = self._now()
            with self.db.session() as session:
                row = analysis_repo.get_job_row(session, job_id)
                if row is None or row.status in TERMINAL_STATUSES:
                    return
                if row.status == AnalysisJobStatus.paused.value:
                    return
                if row.pause_requested:
                    raise PauseRequested
                if row.status == step:
                    row.heartbeat_at = now
                    session.commit()
                    return
                if previous is None or row.status != previous:
                    return  # already advanced (or not yet at the expected stage)
                analysis_repo.transition_job_row(
                    session,
                    row,
                    target=AnalysisJobStatus(step),
                    now=now,
                    completed_step=previous,
                )
        except PauseRequested:
            raise
        except Exception:  # noqa: BLE001 - progress must never fail analysis
            self.logger.warning("progress update failed job=%s step=%s", job_id, step)

    def _advance_to(
        self,
        session: Session,
        row,
        target: AnalysisJobStatus,
        now: datetime,
    ) -> None:
        """Advance stepwise to ``target`` if not already there or beyond it.

        Always commits: callers persist rows (requirements/matches/risks) in
        the same session and historically relied on the transition's commit.
        """
        target_value = target.value
        if target_value not in self._STAGE_ORDER or row.status not in self._STAGE_ORDER:
            session.commit()
            return
        while self._STAGE_ORDER.index(row.status) < self._STAGE_ORDER.index(target_value):
            current = AnalysisJobStatus(row.status)
            next_value = self._STAGE_ORDER[self._STAGE_ORDER.index(row.status) + 1]
            analysis_repo.transition_job_row(
                session,
                row,
                target=AnalysisJobStatus(next_value),
                now=now,
                completed_step=current.value,
            )
        session.commit()

    @staticmethod
    def _snapshot_from_job_row(job_row) -> PipelineSnapshot | None:
        raw = getattr(job_row, "pipeline_snapshot", None)
        if not raw:
            return None
        try:
            return PipelineSnapshot.model_validate(raw)
        except Exception:  # noqa: BLE001 - legacy/corrupt snapshot falls back to defaults
            return None

    def _resolve_parser(self, parser_mode: ParserMode | None):
        if self.parser_resolver is resolve_document_parser:
            return resolve_document_parser(self.settings, parser_mode=parser_mode)
        import inspect

        parameters = inspect.signature(self.parser_resolver).parameters
        if "parser_mode" in parameters:
            return self.parser_resolver(self.settings, parser_mode=parser_mode)  # type: ignore[call-arg]
        return self.parser_resolver(self.settings)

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
            snapshot = self._snapshot_from_job_row(job_row)
            documents = [
                document_repo.document_to_schema(row)
                for row in document_repo.list_document_rows(session, project_id)
            ]

        if not documents:
            raise WorkerStageError("tender_document_required", "分析任务缺少文档")

        parser_mode = snapshot.effective.parser_mode if snapshot else ParserMode.auto
        parser = self._resolve_parser(parser_mode)
        for document in documents:
            self._raise_if_paused(job_id)
            self._parse_one_document(
                job_id, project, document, parser, expected_parser_mode=parser_mode
            )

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
        *,
        expected_parser_mode: ParserMode | None = None,
    ) -> None:
        # Checkpoint: a document parsed by an earlier attempt is not re-parsed.
        with self.db.session() as session:
            existing_row = session.get(DocumentRow, document.id)
            snapshot = existing_row.parsed_document if existing_row is not None else None
            already_parsed = (
                existing_row is not None
                and existing_row.parse_status == ParseStatus.parsed.value
                and snapshot is not None
            )
        if already_parsed:
            try:
                parsed_check = ParsedDocument.model_validate(snapshot)
                expected_modes: set[str] | None = None
                if expected_parser_mode is ParserMode.local_only:
                    expected_modes = {"local"}
                elif expected_parser_mode is ParserMode.forced_remote:
                    expected_modes = {"remote"}
                if (
                    parsed_check.document_id == document.id
                    and parsed_check.file_name == document.file_name
                    and parsed_check.document_role == document.document_role
                    and parsed_check.material_type == document.material_type
                    and (expected_modes is None or parsed_check.parser.mode in expected_modes)
                ):
                    self.logger.info("document %s already parsed; skipping re-parse", document.id)
                    self._heartbeat(job_id)
                    return
            except Exception:  # noqa: BLE001 - corrupted snapshot falls through to re-parse
                pass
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
                external_targets=document.external_targets,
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

    def _load_analysis_input(
        self, job_id: str
    ) -> tuple[str, AnalysisInput, dict[str, Document], PipelineSnapshot | None]:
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
            return (
                project_id,
                analysis_input,
                document_policies,
                self._snapshot_from_job_row(job_row),
            )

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
                raise WorkerStageError("analysis_result_invalid", "分析诊断输出不符合共享契约")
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

    @staticmethod
    def _is_staged_analyzer(analyzer) -> bool:
        return all(
            hasattr(analyzer, name)
            for name in (
                "extract_requirements",
                "extract_materials",
                "match_requirements",
                "generate_risks_and_tasks",
            )
        )

    def _run_staged_analysis(self, analyzer, job_id: str, project_id: str, analysis_input):
        """Stage-by-stage execution with per-stage DB checkpoints.

        Each completed stage is persisted before moving on, so a job that is
        interrupted (worker restart / stale-heartbeat recovery) resumes
        after the last persisted stage instead of redoing every LLM call.
        Matching persists per batch of requirements.
        """
        parsed_documents = {
            analysis_input.tender.document_id: analysis_input.tender,
            **{doc.document_id: doc for doc in analysis_input.enterprise_materials},
        }
        diagnostic_records: list = []
        self._raise_if_paused(job_id)

        # --- Stage: requirements (checkpoint: requirements + provider runs)
        with self.db.session() as session:
            requirements = analysis_repo.list_job_requirement_schemas(session, job_id)
        if not requirements:
            requirements, runs, _diag = analyzer.extract_requirements(analysis_input)
            for requirement in requirements:
                if (
                    requirement.project_id != project_id
                    or requirement.source.document_id != analysis_input.tender.document_id
                ):
                    raise WorkerStageError("evidence_validation_failed", "分析结果证据引用校验失败")
                try:
                    verify_evidence_ref(requirement.source, parsed_documents)
                except EvidenceValidationError as exc:
                    raise WorkerStageError(
                        "evidence_validation_failed", "分析结果证据引用校验失败"
                    ) from exc
            now = self._now()
            with self.db.session() as session:
                job_row = analysis_repo.get_job_row(session, job_id)
                if job_row is None:
                    raise WorkerStageError("job_not_found", "分析任务不存在")
                analysis_repo.persist_requirements(
                    session,
                    job_id=job_id,
                    project_id=project_id,
                    requirements=list(requirements),
                    provider_runs=list(runs),
                    now=now,
                )
                self._advance_to(session, job_row, AnalysisJobStatus.extracting_materials, now)
        else:
            now = self._now()
            with self.db.session() as session:
                job_row = analysis_repo.get_job_row(session, job_id)
                if job_row is not None:
                    self._advance_to(session, job_row, AnalysisJobStatus.extracting_materials, now)

        # --- Stage: material facts (checkpoint: extractions JSON on the job)
        material_ids = [doc.document_id for doc in analysis_input.enterprise_materials]
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            stored = dict(job_row.material_extractions or {}) if job_row else {}
        if material_ids and all(mid in stored for mid in material_ids):
            extractions = {
                mid: MaterialExtractionResponse.model_validate(stored[mid]) for mid in material_ids
            }
            now = self._now()
            with self.db.session() as session:
                job_row = analysis_repo.get_job_row(session, job_id)
                if job_row is not None:
                    self._advance_to(session, job_row, AnalysisJobStatus.retrieving_evidence, now)
        else:
            extractions, runs, _diag = analyzer.extract_materials(analysis_input)
            now = self._now()
            with self.db.session() as session:
                job_row = analysis_repo.get_job_row(session, job_id)
                if job_row is None:
                    raise WorkerStageError("job_not_found", "分析任务不存在")
                analysis_repo.persist_provider_runs(
                    session,
                    job_id=job_id,
                    project_id=project_id,
                    runs=list(runs),
                    now=now,
                )
                job_row.material_extractions = {
                    doc_id: resp.model_dump(mode="json") for doc_id, resp in extractions.items()
                }
                self._advance_to(session, job_row, AnalysisJobStatus.retrieving_evidence, now)

        # --- Stage: matching (checkpoint: matches persisted per batch)
        with self.db.session() as session:
            done_ids = {
                match.requirement_id
                for match in analysis_repo.list_job_match_schemas(session, job_id)
            }
        remaining = [r for r in requirements if r.id not in done_ids]
        batch_size = 10
        for start in range(0, len(remaining), batch_size):
            self._raise_if_paused(job_id)
            batch = remaining[start : start + batch_size]
            batch_matches, runs, diag = analyzer.match_requirements(
                analysis_input, batch, extractions
            )
            diagnostic_records.extend(getattr(diag, "retrieval_diagnostics", []) or [])
            batch_ids = {r.id for r in batch}
            for match in batch_matches:
                if match.requirement_id not in batch_ids:
                    raise WorkerStageError("evidence_validation_failed", "分析结果证据引用校验失败")
                try:
                    verify_match_evidence(match, parsed_documents)
                except EvidenceValidationError as exc:
                    raise WorkerStageError(
                        "evidence_validation_failed", "分析结果证据引用校验失败"
                    ) from exc
            now = self._now()
            with self.db.session() as session:
                analysis_repo.persist_provider_runs(
                    session,
                    job_id=job_id,
                    project_id=project_id,
                    runs=list(runs),
                    now=now,
                )
                analysis_repo.persist_matches(
                    session,
                    job_id=job_id,
                    project_id=project_id,
                    matches=list(batch_matches),
                    now=now,
                )
                session.commit()

        self._raise_if_paused(job_id)
        # --- Stage: deterministic risks/tasks (cheap; recomputed on resume)
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            matches_all = analysis_repo.list_job_match_schemas(session, job_id)
            self._advance_to(session, job_row, AnalysisJobStatus.checking_rules, now)
        risks, tasks = analyzer.generate_risks_and_tasks(
            analysis_input, list(requirements), list(matches_all)
        )
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            analysis_repo.persist_risks_and_tasks(
                session,
                job_id=job_id,
                project_id=project_id,
                risks=list(risks),
                tasks=list(tasks),
                now=now,
            )
            self._advance_to(session, job_row, AnalysisJobStatus.completed, now)
        self.logger.info(
            "analysis job %s completed (staged): requirements=%s matches=%s risks=%s tasks=%s",
            job_id,
            len(requirements),
            len(matches_all),
            len(risks),
            len(tasks),
        )
        return SimpleNamespace(retrieval_diagnostics=diagnostic_records)

    def _run_analysis_stages(self, job_id: str) -> None:
        project_id, analysis_input, document_policies, snapshot = self._load_analysis_input(job_id)
        if self.analyzer_resolver is None:
            resolver_kwargs: dict[str, object] = {
                "document_policies": document_policies,
            }
            import inspect

            params = inspect.signature(resolve_analysis_provider).parameters
            has_var_kw = any(
                parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in params.values()
            )
            if "pipeline_snapshot" in params or has_var_kw:
                resolver_kwargs["pipeline_snapshot"] = snapshot
            if snapshot is not None and (
                "embedder" in params or "reranker" in params or has_var_kw
            ):
                ml_embedder, ml_reranker = self._get_local_ml_providers(snapshot)
                if "embedder" in params or has_var_kw:
                    resolver_kwargs["embedder"] = ml_embedder
                if "reranker" in params or has_var_kw:
                    resolver_kwargs["reranker"] = ml_reranker
            analyzer = resolve_analysis_provider(self.settings, **resolver_kwargs)  # type: ignore[arg-type]
        else:
            analyzer = self.analyzer_resolver(self.settings)
        # Sub-stage progress: the engine reports each stage as it starts so
        # the UI does not sit on "extracting_requirements" for the whole run.
        if hasattr(analyzer, "_progress_callback"):
            analyzer._progress_callback = lambda step: self._set_progress(job_id, step)  # noqa: SLF001
        self._heartbeat(job_id)
        stop_heartbeat = threading.Event()

        def _heartbeat_loop() -> None:
            while not stop_heartbeat.wait(15):
                try:
                    self._heartbeat(job_id)
                except Exception:  # noqa: BLE001 - heartbeat is best-effort
                    pass

        heartbeat_thread = threading.Thread(
            target=_heartbeat_loop, name="tendermind-heartbeat", daemon=True
        )
        heartbeat_thread.start()
        try:
            if self._is_staged_analyzer(analyzer):
                staged_diagnostics = self._run_staged_analysis(
                    analyzer, job_id, project_id, analysis_input
                )
                self._persist_retrieval_diagnostics(
                    job_id=job_id,
                    project_id=project_id,
                    diagnostics=staged_diagnostics,
                )
                return
            raw_result, diagnostics = self._analyze_with_optional_diagnostics(
                analyzer, analysis_input
            )
        finally:
            stop_heartbeat.set()
            heartbeat_thread.join(timeout=5)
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
            self._advance_to(session, job_row, AnalysisJobStatus.extracting_materials, now)

        # Stage: extracting_materials (enterprise parsed docs already persisted)
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            self._advance_to(session, job_row, AnalysisJobStatus.retrieving_evidence, now)

        # Stage: retrieving_evidence (evidence refs were verified above)
        now = self._now()
        with self.db.session() as session:
            job_row = analysis_repo.get_job_row(session, job_id)
            if job_row is None:
                raise WorkerStageError("job_not_found", "分析任务不存在")
            self._advance_to(session, job_row, AnalysisJobStatus.matching, now)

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
            self._advance_to(session, job_row, AnalysisJobStatus.checking_rules, now)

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
            self._advance_to(session, job_row, AnalysisJobStatus.completed, now)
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
