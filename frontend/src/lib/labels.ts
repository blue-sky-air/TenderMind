import type {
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
} from "./types";

export interface BadgeMeta {
  label: string;
  icon: string;
  hint: string;
  badgeClass: string;
  dotClass?: string;
}

export const CATEGORY_ORDER: RequirementCategory[] = [
  "qualification",
  "business",
  "technical",
  "scoring",
  "submission",
];

export const CATEGORY_META: Record<RequirementCategory, { label: string }> = {
  qualification: { label: "资格要求" },
  business: { label: "商务要求" },
  technical: { label: "技术要求" },
  scoring: { label: "评分项" },
  submission: { label: "提交要求" },
};

export const STATUS_ORDER: MatchStatus[] = [
  "matched",
  "missing",
  "partially_matched",
  "mismatch",
  "expired",
  "pending_review",
];

export const STATUS_META: Record<MatchStatus, BadgeMeta> = {
  matched: {
    label: "已匹配",
    icon: "✓",
    hint: "找到有效证据且确定性规则通过",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  missing: {
    label: "材料缺失",
    icon: "∅",
    hint: "当前上传材料中未找到证据，不等于企业实际不合格",
    badgeClass: "border-slate-400/35 bg-slate-400/10 text-slate-200",
    dotClass: "bg-slate-400",
  },
  partially_matched: {
    label: "部分匹配",
    icon: "◐",
    hint: "部分条件满足，仍需人工复核",
    badgeClass: "border-violet/40 bg-violet/10 text-violet",
    dotClass: "bg-violet",
  },
  mismatch: {
    label: "不一致",
    icon: "✕",
    hint: "材料与要求不一致或确定性规则失败，需要人工复核",
    badgeClass: "border-risk/40 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  expired: {
    label: "已过期",
    icon: "◷",
    hint: "存在证据但有效期规则失败，需要人工复核",
    badgeClass: "border-orange/40 bg-orange/10 text-orange",
    dotClass: "bg-orange",
  },
  pending_review: {
    label: "待人工复核",
    icon: "?",
    hint: "证据不足、冲突或规则无法判定，需要人工核对",
    badgeClass: "border-warn/40 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
};

export const SEVERITY_ORDER: RiskSeverity[] = ["critical", "high", "medium", "low", "info"];

export const SEVERITY_META: Record<RiskSeverity, BadgeMeta> = {
  critical: {
    label: "严重风险",
    icon: "✖",
    hint: "严重风险，需优先人工处理",
    badgeClass: "border-risk/60 bg-risk/20 text-risk",
    dotClass: "bg-risk",
  },
  high: {
    label: "高风险",
    icon: "▲",
    hint: "高风险，需人工处理",
    badgeClass: "border-risk/45 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  medium: {
    label: "中风险",
    icon: "◆",
    hint: "中风险，需要跟进",
    badgeClass: "border-warn/45 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
  low: {
    label: "低风险",
    icon: "●",
    hint: "低风险",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  info: {
    label: "提示",
    icon: "i",
    hint: "仅提示，不构成风险结论",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
};

export const REVIEW_META: Record<ReviewStatus, BadgeMeta> = {
  unreviewed: {
    label: "未复核",
    icon: "○",
    hint: "尚未进行人工复核",
    badgeClass: "border-line bg-abyss-800/70 text-mist-300",
  },
  confirmed: {
    label: "已确认",
    icon: "✓",
    hint: "人工复核已确认",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
  },
  needs_followup: {
    label: "需跟进",
    icon: "↗",
    hint: "人工复核标记为需跟进",
    badgeClass: "border-warn/40 bg-warn/10 text-warn",
  },
};

export const RULE_RESULT_META: Record<RuleResultStatus, BadgeMeta> = {
  pass: {
    label: "通过",
    icon: "✓",
    hint: "确定性规则通过",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
  },
  fail: {
    label: "不通过",
    icon: "✕",
    hint: "确定性规则不通过，匹配状态不得展示为已匹配",
    badgeClass: "border-risk/40 bg-risk/10 text-risk",
  },
  not_found: {
    label: "未检出",
    icon: "∅",
    hint: "未检出规则所需字段",
    badgeClass: "border-slate-400/35 bg-slate-400/10 text-slate-200",
  },
  undetermined: {
    label: "无法判定",
    icon: "?",
    hint: "规则无法判定，需人工复核",
    badgeClass: "border-warn/40 bg-warn/10 text-warn",
  },
};

export const DATA_ORIGIN_META: Record<
  DataOrigin,
  { label: string; hint: string; badgeClass: string }
> = {
  public_real: {
    label: "公开真实材料",
    hint: "公开真实材料不自动等于允许外发，仍以文档外发许可字段为准",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  synthetic: {
    label: "合成演示数据",
    hint: "明确标记的合成演示材料，不代表真实企业或项目",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
  },
  user_upload: {
    label: "用户上传材料",
    hint: "用户上传的本地材料，外发许可默认禁止",
    badgeClass: "border-line bg-abyss-800 text-mist-300",
  },
};

export const PARSE_STATUS_META: Record<ParseStatus, BadgeMeta> = {
  uploaded: {
    label: "已上传 · 待解析",
    icon: "↑",
    hint: "文件已保存，尚未完成解析",
    badgeClass: "border-line bg-abyss-800 text-mist-300",
  },
  parsing: {
    label: "解析中",
    icon: "…",
    hint: "真实解析任务进行中",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  parsed: {
    label: "解析完成",
    icon: "✓",
    hint: "解析结果已持久化",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
  },
  failed: {
    label: "解析失败",
    icon: "✕",
    hint: "解析失败，请查看后端安全错误信息或重试分析",
    badgeClass: "border-risk/40 bg-risk/10 text-risk",
  },
  requires_manual_review: {
    label: "需人工核对",
    icon: "?",
    hint: "解析存在 warning 或需要人工核对",
    badgeClass: "border-warn/40 bg-warn/10 text-warn",
  },
};

export const MATERIAL_TYPE_LABELS: Record<MaterialType, string> = {
  business_license: "营业执照",
  qualification_certificate: "资格资质证书",
  certification: "体系认证",
  project_experience: "项目业绩",
  personnel_certificate: "人员证书",
  financial_document: "财务材料",
  technical_document: "技术材料",
  credit_record: "信用记录",
  tax_social_security: "纳税社保材料",
  other: "其他材料",
};

export const DOCUMENT_ROLE_LABELS: Record<DocumentRole, string> = {
  tender: "招标文件",
  enterprise_material: "企业材料",
};

export const ANALYSIS_STATUS_META: Record<AnalysisJobStatus, BadgeMeta> = {
  queued: {
    label: "排队中",
    icon: "…",
    hint: "任务已入队，等待 Worker 认领",
    badgeClass: "border-line bg-abyss-800 text-mist-300",
  },
  parsing: {
    label: "解析文档中",
    icon: "◌",
    hint: "正在解析招标文件和企业材料",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  extracting_requirements: {
    label: "提取要求中",
    icon: "◌",
    hint: "正在提取结构化招标要求",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  extracting_materials: {
    label: "提取企业材料中",
    icon: "◌",
    hint: "正在提取企业材料事实",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  retrieving_evidence: {
    label: "检索证据中",
    icon: "◌",
    hint: "正在项目内召回候选证据",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  matching: {
    label: "匹配中",
    icon: "◌",
    hint: "正在执行要求匹配",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  checking_rules: {
    label: "规则检查中",
    icon: "◌",
    hint: "正在执行确定性规则检查",
    badgeClass: "border-info/35 bg-info/10 text-info",
  },
  completed: {
    label: "分析完成",
    icon: "✓",
    hint: "分析任务已完成，结果来自已持久化的真实任务数据",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
  },
  failed: {
    label: "分析失败",
    icon: "✕",
    hint: "分析任务失败，不自动回退到 Mock",
    badgeClass: "border-risk/40 bg-risk/10 text-risk",
  },
};

export const ANALYSIS_STEP_ORDER: AnalysisStep[] = [
  "parsing",
  "extracting_requirements",
  "extracting_materials",
  "retrieving_evidence",
  "matching",
  "checking_rules",
];

export const ANALYSIS_STEP_LABELS: Record<AnalysisStep, string> = {
  parsing: "解析文档",
  extracting_requirements: "提取招标要求",
  extracting_materials: "提取企业材料事实",
  retrieving_evidence: "项目内证据召回",
  matching: "匹配判断",
  checking_rules: "确定性规则检查",
};

export const TASK_PRIORITY_META: Record<TaskPriority, BadgeMeta> = {
  high: {
    label: "高优先",
    icon: "▲",
    hint: "高优先待办",
    badgeClass: "border-risk/45 bg-risk/10 text-risk",
  },
  medium: {
    label: "中优先",
    icon: "◆",
    hint: "中优先待办",
    badgeClass: "border-warn/45 bg-warn/10 text-warn",
  },
  low: {
    label: "低优先",
    icon: "●",
    hint: "低优先待办",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
  },
};

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  todo: "待处理",
  in_progress: "进行中",
  completed: "已完成",
};

export type ProviderKind = "fixture" | "stub" | "mock" | "real";

export const PROVIDER_KIND_META: Record<
  ProviderKind,
  { label: string; hint: string; badgeClass: string }
> = {
  fixture: {
    label: "Fixture 示例",
    hint: "来自共享契约合成示例，未执行真实模型调用",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
  },
  stub: {
    label: "Contract Stub",
    hint: "后端演示 Stub，不是真实 AI 分析结果",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
  },
  mock: {
    label: "Mock",
    hint: "Mock 输出，不代表真实模型结果",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
  },
  real: {
    label: "Provider 结果",
    hint: "由配置的 Provider 产生，请结合 prompt_version 与 ProviderRun 核对",
    badgeClass: "border-signal/35 bg-signal/10 text-signal",
  },
};

export function providerKind(provider: string): ProviderKind {
  const normalized = provider.toLowerCase();
  if (normalized.includes("fixture")) return "fixture";
  if (normalized.includes("stub")) return "stub";
  if (normalized.includes("mock")) return "mock";
  return "real";
}
