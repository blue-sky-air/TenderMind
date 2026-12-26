/**
 * Frontend TypeScript mirrors of the frozen P1-00 shared contracts
 * (`backend/app/schemas/*` and `contracts/schemas/*.schema.json`).
 *
 * Do not invent fields here: the contract example in
 * `src/fixtures/complete_analysis.json` is an exact copy of
 * `contracts/examples/complete_analysis.json` and is verified by tests.
 */

export type RequirementCategory =
  | "qualification"
  | "business"
  | "technical"
  | "scoring"
  | "submission";

export type MatchStatus =
  | "matched"
  | "missing"
  | "partially_matched"
  | "mismatch"
  | "expired"
  | "pending_review";

export type RiskSeverity = "critical" | "high" | "medium" | "low" | "info";

export type RiskStatus = "open" | "acknowledged" | "dismissed";

export type ReviewStatus = "unreviewed" | "confirmed" | "needs_followup";

export type RuleResultStatus = "pass" | "fail" | "not_found" | "undetermined";

export type DataOrigin = "public_real" | "synthetic" | "user_upload";

export type DocumentRole = "tender" | "enterprise_material";

export type MaterialType =
  | "business_license"
  | "qualification_certificate"
  | "certification"
  | "project_experience"
  | "personnel_certificate"
  | "financial_document"
  | "technical_document"
  | "credit_record"
  | "tax_social_security"
  | "other";

export type ParseStatus =
  | "uploaded"
  | "parsing"
  | "parsed"
  | "failed"
  | "requires_manual_review";

export type TaskPriority = "high" | "medium" | "low";

export type TaskStatus = "todo" | "in_progress" | "completed";

export type AnalysisJobStatus =
  | "queued"
  | "parsing"
  | "extracting_requirements"
  | "extracting_materials"
  | "retrieving_evidence"
  | "matching"
  | "checking_rules"
  | "paused"
  | "completed"
  | "failed";

export type AnalysisStep =
  | "parsing"
  | "extracting_requirements"
  | "extracting_materials"
  | "retrieving_evidence"
  | "matching"
  | "checking_rules";

export interface BBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  origin: "top_left";
  unit: "normalized_1000";
}

export interface EvidenceRef {
  document_id: string;
  page_number: number;
  block_ids: string[];
  source_text: string;
  bbox: BBox | null;
  quality_flags: string[];
}

export type ExternalTarget = "mineru" | "llm" | "embedding" | "reranker";

export interface ExternalTargets {
  mineru: boolean;
  llm: boolean;
  embedding: boolean;
  reranker: boolean;
}

export interface DataPolicy {
  data_origin: DataOrigin;
  external_processing_allowed: boolean;
  external_processing_note: string | null;
  external_targets?: ExternalTargets;
}

export type ClassificationStatus = "auto_detected" | "auto_uncertain" | "auto_unknown";

export interface Document extends DataPolicy {
  id: string;
  project_id: string;
  file_name: string;
  file_type: "pdf";
  document_role: DocumentRole;
  material_type: MaterialType | null;
  material_type_confidence?: number | null;
  classification_status?: ClassificationStatus | null;
  classification_signals?: string[];
  sha256: string;
  size_bytes: number;
  storage_path: string;
  page_count: number | null;
  parse_status: ParseStatus;
  created_at: string | null;
}

export interface Project {
  id: string;
  name: string;
  project_code: string | null;
  purchaser: string | null;
  description: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface Requirement {
  id: string;
  project_id: string;
  category: RequirementCategory;
  name: string;
  description: string;
  mandatory: boolean;
  condition: Record<string, unknown> | null;
  source: EvidenceRef;
  extraction_warnings: string[];
}

export interface RuleResult {
  rule_type: string;
  result: RuleResultStatus;
  reason: string;
  inputs: Record<string, unknown>;
  provider: string;
}

export interface MatchResult {
  id: string;
  requirement_id: string;
  status: MatchStatus;
  reasoning: string;
  evidence: EvidenceRef[];
  rule_results: RuleResult[];
  requires_human_review: boolean;
  review_status: ReviewStatus;
  review_note: string | null;
  reviewed_at: string | null;
  provider: string;
  model: string;
  prompt_version: string;
  provider_run_id: string;
}

export interface Risk {
  id: string;
  project_id: string;
  requirement_id: string;
  match_id: string;
  risk_type: string;
  severity: RiskSeverity;
  description: string;
  evidence: EvidenceRef[];
  suggestion: string;
  requires_human_review: boolean;
  status?: RiskStatus;
  status_note?: string | null;
  status_updated_at?: string | null;
}

export interface Task {
  id: string;
  project_id: string;
  requirement_id: string | null;
  risk_id: string | null;
  title: string;
  description: string;
  priority: TaskPriority;
  status: TaskStatus;
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface ProviderRunMeta {
  id: string;
  provider: string;
  model: string;
  prompt_version: string;
  input_hash: string;
  output_hash: string | null;
  call_count: number;
  token_usage: TokenUsage | null;
  latency_ms: number | null;
  success: boolean;
  error_code: string | null;
  error_message: string | null;
}

export interface ProviderRun extends ProviderRunMeta {
  project_id: string;
  analysis_job_id: string | null;
  created_at: string;
}

export type ParserMode = "local_only" | "auto" | "forced_remote";
export type RetrieverKind = "bm25_scheme_a" | "hybrid";
export type ModuleRoute = "none" | "local" | "remote";
export type ConsentConflictPolicy = "block" | "auto_downgrade";
export type PipelinePresetId = "local_privacy_v1" | "local_enhanced_v1" | "remote_quality_v1";

export interface EmbeddingConfig {
  route: ModuleRoute;
  model_id: string | null;
  dimensions: number | null;
  revision: string | null;
  query_instruction: string;
  max_length: number;
  batch_size: number;
}

export interface RerankerConfig {
  route: ModuleRoute;
  model_id: string | null;
  revision: string | null;
  instruction: string;
  max_length: number;
  batch_size: number;
}

export interface LLMConfig {
  route_id: string;
}

export interface RetrievalParams {
  top_k: number;
  candidate_pool_k: number;
  rrf_k: number;
  bm25_weight: number;
  vector_weight: number;
  structured_weight: number;
  min_bm25_score: number;
  vector_min_score: number;
  vector_standalone_min_score: number;
  context_window_blocks: number;
  max_candidates_per_document: number;
  max_candidates_per_document_block_type: number;
  rerank_pool_k: number;
  rerank_mode: "pure" | "rrf_blend";
  rerank_blend_alpha: number;
  max_passage_chars: number;
  material_type_policy: string;
  material_type_prior_weight: number;
}

export interface PipelineConfig {
  config_version: number;
  preset_id: PipelinePresetId | null;
  parser_mode: ParserMode;
  retriever: RetrieverKind;
  embedding: EmbeddingConfig;
  reranker: RerankerConfig;
  llm: LLMConfig;
  consent_conflict_policy: ConsentConflictPolicy;
  retrieval_params: RetrievalParams;
}

export interface PipelineDowngrade {
  module: string;
  from_value: string;
  to_value: string;
  reason_code: string;
  document_ids: string[];
}

export interface PipelineBlocker {
  module: string;
  target: string | null;
  document_id: string | null;
  reason_code: string;
  message: string;
}

export interface PipelineSnapshot {
  config_version: number;
  preset_id: PipelinePresetId | null;
  customized: boolean;
  selected: PipelineConfig;
  effective: PipelineConfig;
  selected_config_hash: string;
  effective_config_hash: string;
  downgrades: PipelineDowngrade[];
  outbound_targets: string[];
  providers: Array<Record<string, unknown>>;
}

export interface PipelineConfigPreviewResponse {
  project_id: string;
  selected: PipelineConfig;
  effective: PipelineConfig | null;
  preset_id: PipelinePresetId | null;
  customized: boolean;
  effective_config_hash: string | null;
  outbound_targets: string[];
  downgrades: PipelineDowngrade[];
  blockers: PipelineBlocker[];
}

export interface AnalysisJob {
  id: string;
  project_id: string;
  status: AnalysisJobStatus;
  current_step: AnalysisStep | null;
  base_date: string | null;
  attempt: number;
  pause_requested?: boolean;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  heartbeat_at: string | null;
  completed_at: string | null;
  step_completed_at: Partial<Record<AnalysisStep, string>>;
  pipeline_snapshot?: PipelineSnapshot | null;
  pipeline_config_hash?: string | null;
}

export interface ProjectDetail {
  project: Project;
  documents: Document[];
}

/** Minimal parsed-document view used for the fixture's printed page numbers. */
export interface ParsedDocumentLite {
  document_id: string;
  pages: Array<{
    page_number: number;
    printed_page_number: number | null;
  }>;
}

/** Complete snapshot shape of `contracts/examples/complete_analysis.json`. */
export interface ProjectAnalysisBundle {
  project: Project;
  documents: Document[];
  parsed_documents?: ParsedDocumentLite[];
  analysis_job: AnalysisJob;
  requirements: Requirement[];
  matches: MatchResult[];
  risks: Risk[];
  tasks: Task[];
  provider_runs?: ProviderRun[];
}

/** Unified view data consumed by the workbench UI in both API and demo modes. */
export interface BundleData {
  project: Project;
  documents: Document[];
  analysis_job: AnalysisJob | null;
  requirements: Requirement[];
  matches: MatchResult[];
  risks: Risk[];
  tasks: Task[];
  provider_runs: ProviderRun[];
  parsed_documents: ParsedDocumentLite[];
}

export interface DashboardSummary {
  project_count: number;
  analyzed_project_count: number;
  pending_review_count: number;
  high_risk_count: number;
}

export interface ProjectCreateRequest {
  name: string;
  project_code?: string | null;
  purchaser?: string | null;
  description?: string | null;
}

export interface ProjectUpdateRequest {
  name: string;
  project_code: string | null;
  purchaser: string | null;
  description: string | null;
}

export interface AnalysisCreateRequest {
  base_date?: string | null;
  consent_resolution?: ConsentConflictPolicy | null;
  remember_consent_resolution?: boolean;
}

export interface DocumentUploadMetadata extends DataPolicy {
  document_role: DocumentRole;
  material_type: MaterialType | null;
  material_type_auto?: boolean;
}

export interface DocumentMaterialTypeUpdateRequest {
  material_type: MaterialType;
}

export interface MatchReviewRequest {
  review_status: ReviewStatus;
  review_note?: string | null;
}

export interface TaskStatusUpdateRequest {
  status: TaskStatus;
}

export interface RiskStatusUpdateRequest {
  status: RiskStatus;
  status_note?: string | null;
}

export interface HealthResponse {
  status: "ok";
  demo_mode: boolean;
}

export interface ErrorResponse {
  code: string;
  message: string;
  details: Record<string, unknown> | null;
}
