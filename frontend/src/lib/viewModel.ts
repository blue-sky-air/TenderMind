import type {
  AnalysisJobStatus,
  BundleData,
  MatchResult,
  MatchStatus,
  Requirement,
  Risk,
  RiskSeverity,
  Task,
} from "./types";
import { providerKind, SEVERITY_ORDER, type ProviderKind } from "./labels";

export interface RequirementRow {
  requirement: Requirement;
  match: MatchResult | null;
  risks: Risk[];
  tasks: Task[];
  severities: RiskSeverity[];
  highestSeverity: RiskSeverity | null;
}

export interface ProviderSummary {
  provider: string;
  model: string;
  promptVersion: string;
  count: number;
  kind: ProviderKind;
}

export const ACTIVE_ANALYSIS_STATUSES: AnalysisJobStatus[] = [
  "queued",
  "parsing",
  "extracting_requirements",
  "extracting_materials",
  "retrieving_evidence",
  "matching",
  "checking_rules",
];

export function isActiveAnalysisStatus(status: AnalysisJobStatus | null | undefined): boolean {
  return status !== null && status !== undefined && ACTIVE_ANALYSIS_STATUSES.includes(status);
}

export function severityRank(severity: RiskSeverity): number {
  const index = SEVERITY_ORDER.indexOf(severity);
  return index === -1 ? Number.MAX_SAFE_INTEGER : index;
}

export function sortRisks(risks: Risk[]): Risk[] {
  return [...risks].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
}

export function buildRequirementRows(
  data: Pick<BundleData, "requirements" | "matches" | "risks" | "tasks">,
): RequirementRow[] {
  const risksByRequirement = new Map<string, Risk[]>();
  for (const risk of data.risks) {
    const list = risksByRequirement.get(risk.requirement_id) ?? [];
    list.push(risk);
    risksByRequirement.set(risk.requirement_id, list);
  }

  const riskById = new Map(data.risks.map((risk) => [risk.id, risk]));
  const tasksByRequirement = new Map<string, Task[]>();
  for (const task of data.tasks) {
    const requirementId =
      task.requirement_id ?? (task.risk_id ? riskById.get(task.risk_id)?.requirement_id : null);
    if (!requirementId) continue;
    const list = tasksByRequirement.get(requirementId) ?? [];
    list.push(task);
    tasksByRequirement.set(requirementId, list);
  }

  const matchesByRequirement = new Map<string, MatchResult>();
  for (const match of data.matches) {
    // One match per requirement in Phase 1; keep the latest if duplicated.
    matchesByRequirement.set(match.requirement_id, match);
  }

  return data.requirements.map((requirement) => {
    const risks = sortRisks(risksByRequirement.get(requirement.id) ?? []);
    // Dismissed risks remain visible in drawers/sidebars but no longer drive
    // matrix risk badges or high-risk statistics.
    const activeRisks = risks.filter((risk) => (risk.status ?? "open") !== "dismissed");
    const severities = Array.from(new Set(activeRisks.map((risk) => risk.severity))).sort(
      (a, b) => severityRank(a) - severityRank(b),
    );
    return {
      requirement,
      match: matchesByRequirement.get(requirement.id) ?? null,
      risks,
      tasks: tasksByRequirement.get(requirement.id) ?? [],
      severities,
      highestSeverity: severities.length > 0 ? severities[0] : null,
    };
  });
}

export function summarizeProviders(matches: MatchResult[]): ProviderSummary[] {
  const map = new Map<string, ProviderSummary>();
  for (const match of matches) {
    const key = `${match.provider}::${match.model}::${match.prompt_version}`;
    const existing = map.get(key);
    if (existing) {
      existing.count += 1;
    } else {
      map.set(key, {
        provider: match.provider,
        model: match.model,
        promptVersion: match.prompt_version,
        count: 1,
        kind: providerKind(match.provider),
      });
    }
  }
  return Array.from(map.values());
}

export function summarizeDataOrigins(data: Pick<BundleData, "documents">): {
  total: number;
  counts: Record<string, number>;
} {
  const counts: Record<string, number> = {};
  for (const document of data.documents) {
    counts[document.data_origin] = (counts[document.data_origin] ?? 0) + 1;
  }
  return { total: data.documents.length, counts };
}

export function statusCountsForRows(rows: RequirementRow[]): Record<MatchStatus, number> {
  const counts: Record<MatchStatus, number> = {
    matched: 0,
    missing: 0,
    partially_matched: 0,
    mismatch: 0,
    expired: 0,
    pending_review: 0,
  };
  for (const row of rows) {
    if (row.match) {
      counts[row.match.status] += 1;
    }
  }
  return counts;
}

export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`;
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function getPrintedPageNumber(
  data: Pick<BundleData, "parsed_documents">,
  documentId: string,
  pageNumber: number,
): number | null {
  const parsed = data.parsed_documents.find((item) => item.document_id === documentId);
  if (!parsed) return null;
  const page = parsed.pages.find((item) => item.page_number === pageNumber);
  return page?.printed_page_number ?? null;
}
