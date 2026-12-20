export type MatchingStatus =
  | "matched"
  | "missing"
  | "partially_matched"
  | "mismatch"
  | "expired"
  | "pending_review";

export type RiskLevel = "high" | "medium" | "low";

export type ReviewStatus = "unreviewed" | "confirmed" | "needs_followup";

export type RuleResult = "pass" | "fail" | "not_found" | "undetermined" | "info";

export type DocumentRole = "tender" | "enterprise";

export interface DatasetInfo {
  id: string;
  label: string;
  provider: string;
  notice: string;
  generated_for: string;
  date: string;
  disclaimer: string;
  analysis_mode: string;
  analysis_note: string;
  bbox_note: string;
}

export interface ProjectInfo {
  id: string;
  name: string;
  project_code: string;
  purchaser: string;
  bidder: string;
  bid_deadline: string;
  bid_deadline_label: string;
  price_ceiling: string;
  analysis_date: string;
  source_note: string;
}

export interface DocumentInfo {
  id: string;
  file_name: string;
  short_name: string;
  role: DocumentRole;
  document_type: string;
  pages: number;
  synthetic: boolean;
  description: string;
}

export interface EvidenceSource {
  document_id: string;
  page_number: number;
  printed_page_number?: number;
  source_text: string;
}

export interface RuleResultItem {
  id: string;
  description: string;
  result: RuleResult;
  detail: string;
}

export interface RequirementItem {
  id: string;
  category: string;
  title: string;
  summary: string;
  matching_status: MatchingStatus;
  risk_level: RiskLevel;
  issue_type: string;
  issue_label: string;
  material_summary: string;
  requirement_source: EvidenceSource;
  evidence: EvidenceSource[];
  rules: RuleResultItem[];
  matching_explanation: string;
  initial_review_status: ReviewStatus;
}

export interface TaskItem {
  id: string;
  requirement_id: string;
  priority: RiskLevel;
  task_type: string;
  title: string;
  description: string;
}

export interface DemoData {
  schema_version: string;
  dataset: DatasetInfo;
  project: ProjectInfo;
  documents: DocumentInfo[];
  requirements: RequirementItem[];
  tasks: TaskItem[];
}
