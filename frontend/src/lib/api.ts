import type {
  AnalysisCreateRequest,
  AnalysisJob,
  BundleData,
  DashboardSummary,
  Document,
  DocumentUploadMetadata,
  HealthResponse,
  MatchResult,
  MatchReviewRequest,
  MaterialType,
  PipelineConfig,
  PipelineConfigPreviewResponse,
  Project,
  ProjectCreateRequest,
  ProjectDetail,
  ProjectUpdateRequest,
  Requirement,
  Risk,
  RiskStatusUpdateRequest,
  Task,
  TaskStatus,
  TaskStatusUpdateRequest,
} from "./types";

const DEFAULT_API_BASE_URL = "http://localhost:8000/api/v1";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown> | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  const base = configured && configured.length > 0 ? configured : DEFAULT_API_BASE_URL;
  return base.replace(/\/+$/, "");
}

export function errorCode(error: unknown): string {
  if (error instanceof ApiError) return error.code;
  return "unexpected_error";
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message.trim().length > 0) {
    return error.message;
  }
  return "发生未知错误，请重试。";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

async function toApiError(response: Response): Promise<ApiError> {
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (isRecord(payload)) {
    const code = typeof payload.code === "string" ? payload.code : `http_${response.status}`;
    const message =
      typeof payload.message === "string" && payload.message.trim().length > 0
        ? payload.message
        : `后端请求失败（HTTP ${response.status}）。`;
    const details = isRecord(payload.details) ? payload.details : null;
    return new ApiError(response.status, code, message, details);
  }
  return new ApiError(
    response.status,
    `http_${response.status}`,
    `后端请求失败（HTTP ${response.status}）。`,
  );
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  json?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.formData !== undefined) {
    body = options.formData;
  }

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      method: options.method ?? "GET",
      headers,
      body,
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      0,
      "network_error",
      "无法连接后端服务，请确认后端 API 已启动且网络可达。",
    );
  }

  if (!response.ok) {
    throw await toApiError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(
      response.status,
      "invalid_response",
      "后端返回了无法解析的响应。",
    );
  }
}

function projectPath(projectId: string, suffix = ""): string {
  return `/projects/${encodeURIComponent(projectId)}${suffix}`;
}

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>("/health", { signal });
}

export async function listProjects(signal?: AbortSignal): Promise<Project[]> {
  return request<Project[]>("/projects", { signal });
}

export async function getDashboardSummary(signal?: AbortSignal): Promise<DashboardSummary> {
  return request<DashboardSummary>("/dashboard/summary", { signal });
}

export async function createProject(payload: ProjectCreateRequest): Promise<Project> {
  return request<Project>("/projects", {
    method: "POST",
    json: payload,
  });
}

export async function updateProject(
  projectId: string,
  payload: ProjectUpdateRequest,
): Promise<Project> {
  return request<Project>(projectPath(projectId), { method: "PATCH", json: payload });
}

export async function getProject(projectId: string, signal?: AbortSignal): Promise<ProjectDetail> {
  return request<ProjectDetail>(projectPath(projectId), { signal });
}

export async function listDocuments(projectId: string, signal?: AbortSignal): Promise<Document[]> {
  return request<Document[]>(projectPath(projectId, "/documents"), { signal });
}

export interface UploadDocumentInput {
  file: File;
  metadata: DocumentUploadMetadata;
}

export function documentFileUrl(
  documentId: string,
  options: { download?: boolean; page?: number } = {},
): string {
  const base = `${getApiBaseUrl()}/documents/${encodeURIComponent(documentId)}/file`;
  const withQuery = options.download ? `${base}?download=true` : base;
  if (!options.download && options.page && options.page > 0) {
    return `${withQuery}#page=${options.page}`;
  }
  return withQuery;
}

export async function deleteProject(projectId: string): Promise<void> {
  await request<void>(projectPath(projectId, ""), { method: "DELETE" });
}

export async function deleteDocument(
  projectId: string,
  documentId: string,
  cascade = false,
): Promise<void> {
  const suffix = cascade ? "?cascade=true" : "";
  await request<void>(
    projectPath(projectId, `/documents/${encodeURIComponent(documentId)}${suffix}`),
    { method: "DELETE" },
  );
}

export async function uploadDocument(
  projectId: string,
  input: UploadDocumentInput,
): Promise<Document> {
  const formData = new FormData();
  formData.append("file", input.file, input.file.name);
  formData.append("data_origin", input.metadata.data_origin);
  formData.append(
    "external_processing_allowed",
    input.metadata.external_processing_allowed ? "true" : "false",
  );
  if (input.metadata.external_processing_note) {
    formData.append("external_processing_note", input.metadata.external_processing_note);
  }
  if (input.metadata.external_targets) {
    formData.append(
      "external_mineru_allowed",
      input.metadata.external_targets.mineru ? "true" : "false",
    );
    formData.append(
      "external_llm_allowed",
      input.metadata.external_targets.llm ? "true" : "false",
    );
    formData.append(
      "external_embedding_allowed",
      input.metadata.external_targets.embedding ? "true" : "false",
    );
    formData.append(
      "external_reranker_allowed",
      input.metadata.external_targets.reranker ? "true" : "false",
    );
  }
  formData.append("document_role", input.metadata.document_role);
  if (input.metadata.material_type) {
    formData.append("material_type", input.metadata.material_type);
  }
  if (input.metadata.material_type_auto) {
    formData.append("material_type_auto", "true");
  }
  return request<Document>(projectPath(projectId, "/documents"), {
    method: "POST",
    formData,
  });
}

export async function updateDocumentMaterialType(
  projectId: string,
  documentId: string,
  materialType: MaterialType,
): Promise<Document> {
  return request<Document>(
    projectPath(projectId, `/documents/${encodeURIComponent(documentId)}`),
    { method: "PATCH", json: { material_type: materialType } },
  );
}

export async function getPipelineConfig(
  projectId: string,
  signal?: AbortSignal,
): Promise<PipelineConfig> {
  return request<PipelineConfig>(projectPath(projectId, "/pipeline-config"), { signal });
}

export async function updatePipelineConfig(
  projectId: string,
  config: PipelineConfig,
): Promise<PipelineConfig> {
  return request<PipelineConfig>(projectPath(projectId, "/pipeline-config"), {
    method: "PUT",
    json: config,
  });
}

export async function previewPipelineConfig(
  projectId: string,
  config?: PipelineConfig,
): Promise<PipelineConfigPreviewResponse> {
  return request<PipelineConfigPreviewResponse>(
    projectPath(projectId, "/pipeline-config/preview"),
    { method: "POST", json: { config: config ?? null } },
  );
}

export async function createAnalysis(
  projectId: string,
  payload: AnalysisCreateRequest = {},
): Promise<AnalysisJob> {
  const body: Record<string, unknown> = {};
  if (payload.base_date && payload.base_date.trim().length > 0) {
    body.base_date = payload.base_date.trim();
  }
  if (payload.consent_resolution) {
    body.consent_resolution = payload.consent_resolution;
  }
  if (payload.remember_consent_resolution) {
    body.remember_consent_resolution = true;
  }
  return request<AnalysisJob>(projectPath(projectId, "/analysis"), {
    method: "POST",
    json: body,
  });
}

/** `GET /analysis` returns 404 before any job exists; map that to `null`. */
export async function pauseAnalysis(projectId: string): Promise<AnalysisJob> {
  return request<AnalysisJob>(projectPath(projectId, "/analysis/pause"), { method: "POST" });
}

export async function resumeAnalysis(projectId: string): Promise<AnalysisJob> {
  return request<AnalysisJob>(projectPath(projectId, "/analysis/resume"), { method: "POST" });
}

export async function getAnalysis(
  projectId: string,
  signal?: AbortSignal,
): Promise<AnalysisJob | null> {
  try {
    return await request<AnalysisJob>(projectPath(projectId, "/analysis"), { signal });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      return null;
    }
    throw error;
  }
}

async function listOptional<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  try {
    return await request<T[]>(path, { signal });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      return [];
    }
    throw error;
  }
}

export async function listRequirements(
  projectId: string,
  signal?: AbortSignal,
): Promise<Requirement[]> {
  return listOptional<Requirement>(projectPath(projectId, "/requirements"), signal);
}

export async function listMatches(
  projectId: string,
  signal?: AbortSignal,
): Promise<MatchResult[]> {
  return listOptional<MatchResult>(projectPath(projectId, "/matches"), signal);
}

export async function listRisks(projectId: string, signal?: AbortSignal): Promise<Risk[]> {
  return listOptional<Risk>(projectPath(projectId, "/risks"), signal);
}

export async function listTasks(projectId: string, signal?: AbortSignal): Promise<Task[]> {
  return listOptional<Task>(projectPath(projectId, "/tasks"), signal);
}

export async function updateTaskStatus(
  projectId: string,
  taskId: string,
  status: TaskStatus,
): Promise<Task> {
  const payload: TaskStatusUpdateRequest = { status };
  return request<Task>(
    projectPath(projectId, `/tasks/${encodeURIComponent(taskId)}`),
    {
      method: "PATCH",
      json: payload,
    },
  );
}

export async function updateRiskStatus(
  projectId: string,
  riskId: string,
  payload: RiskStatusUpdateRequest,
): Promise<Risk> {
  return request<Risk>(projectPath(projectId, `/risks/${encodeURIComponent(riskId)}`), {
    method: "PATCH",
    json: payload,
  });
}

export async function submitMatchReview(
  matchId: string,
  payload: MatchReviewRequest,
): Promise<MatchResult> {
  return request<MatchResult>(`/matches/${encodeURIComponent(matchId)}/review`, {
    method: "POST",
    json: payload,
  });
}

export interface ProjectResults {
  requirements: Requirement[];
  matches: MatchResult[];
  risks: Risk[];
  tasks: Task[];
}

export async function loadProjectResults(
  projectId: string,
  signal?: AbortSignal,
): Promise<ProjectResults> {
  const [requirements, matches, risks, tasks] = await Promise.all([
    listRequirements(projectId, signal),
    listMatches(projectId, signal),
    listRisks(projectId, signal),
    listTasks(projectId, signal),
  ]);
  return { requirements, matches, risks, tasks };
}

export async function loadProjectBundle(
  projectId: string,
  signal?: AbortSignal,
): Promise<BundleData> {
  const [detail, analysisJob, results] = await Promise.all([
    getProject(projectId, signal),
    getAnalysis(projectId, signal),
    loadProjectResults(projectId, signal),
  ]);
  return {
    project: detail.project,
    documents: detail.documents,
    analysis_job: analysisJob,
    requirements: results.requirements,
    matches: results.matches,
    risks: results.risks,
    tasks: results.tasks,
    provider_runs: [],
    parsed_documents: [],
  };
}
