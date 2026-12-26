import type {
  AnalysisJobStatus,
  AnalysisStep,
  ConsentConflictPolicy,
  DataOrigin,
  DocumentRole,
  ExternalTarget,
  MatchStatus,
  MaterialType,
  ModuleRoute,
  ParserMode,
  ParseStatus,
  PipelinePresetId,
  RequirementCategory,
  RetrieverKind,
  ReviewStatus,
  RiskSeverity,
  RiskStatus,
  RuleResultStatus,
  TaskPriority,
  TaskStatus,
} from "./types";

export interface BadgeMeta {
  label: string;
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
    hint: "找到有效证据且确定性规则通过",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  missing: {
    label: "材料缺失",
    hint: "当前上传材料中未找到证据，不等于企业实际不合格",
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
    dotClass: "bg-ink-faint",
  },
  partially_matched: {
    label: "部分匹配",
    hint: "部分条件满足，仍需人工复核",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  mismatch: {
    label: "不一致",
    hint: "材料与要求不一致或确定性规则失败，需要人工复核",
    badgeClass: "border-risk/35 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  expired: {
    label: "已过期",
    hint: "存在证据但有效期规则失败，需要人工复核",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
  pending_review: {
    label: "待人工复核",
    hint: "证据不足、冲突或规则无法判定，需要人工核对",
    badgeClass: "border-accent/40 bg-accent/10 text-accent-strong",
    dotClass: "bg-accent",
  },
};

export const SEVERITY_ORDER: RiskSeverity[] = ["critical", "high", "medium", "low", "info"];

export const SEVERITY_META: Record<RiskSeverity, BadgeMeta> = {
  critical: {
    label: "严重风险",
    hint: "严重风险，需优先人工处理",
    badgeClass: "border-risk/55 bg-risk/15 text-risk",
    dotClass: "bg-risk",
  },
  high: {
    label: "高风险",
    hint: "高风险，需人工处理",
    badgeClass: "border-risk/35 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  medium: {
    label: "中风险",
    hint: "中风险，需要跟进",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
  low: {
    label: "低风险",
    hint: "低风险",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  info: {
    label: "提示",
    hint: "仅提示，不构成风险结论",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
};

export const RISK_STATUS_ORDER: RiskStatus[] = ["open", "acknowledged", "dismissed"];

export const RISK_STATUS_META: Record<RiskStatus, BadgeMeta> = {
  open: {
    label: "待处理",
    hint: "风险尚未人工处理",
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
    dotClass: "bg-ink-faint",
  },
  acknowledged: {
    label: "已确认",
    hint: "人工已确认该风险成立，仍需跟进处理",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
  dismissed: {
    label: "已忽略",
    hint: "人工已忽略该风险，不计入高风险统计与矩阵风险列",
    badgeClass: "border-line bg-canvas text-ink-faint",
    dotClass: "bg-line-strong",
  },
};

export function riskStatusOf(risk: { status?: RiskStatus }): RiskStatus {
  return risk.status ?? "open";
}

export const REVIEW_META: Record<ReviewStatus, BadgeMeta> = {
  unreviewed: {
    label: "未复核",
    hint: "尚未进行人工复核",
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
    dotClass: "bg-ink-faint",
  },
  confirmed: {
    label: "已确认",
    hint: "人工复核已确认",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  needs_followup: {
    label: "需跟进",
    hint: "人工复核标记为需跟进",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
};

export const RULE_RESULT_META: Record<RuleResultStatus, BadgeMeta> = {
  pass: {
    label: "通过",
    hint: "确定性规则通过",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  fail: {
    label: "不通过",
    hint: "确定性规则不通过，匹配状态不得展示为已匹配",
    badgeClass: "border-risk/35 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  not_found: {
    label: "未检出",
    hint: "未检出规则所需字段",
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
    dotClass: "bg-ink-faint",
  },
  undetermined: {
    label: "无法判定",
    hint: "规则无法判定，需人工复核",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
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
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
  },
};

export const PARSE_STATUS_META: Record<ParseStatus, BadgeMeta> = {
  uploaded: {
    label: "已上传 · 待解析",
    hint: "文件已保存，尚未完成解析",
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
    dotClass: "bg-ink-faint",
  },
  parsing: {
    label: "解析中",
    hint: "真实解析任务进行中",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  parsed: {
    label: "解析完成",
    hint: "解析结果已持久化",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  failed: {
    label: "解析失败",
    hint: "解析失败，请查看错误信息或重试分析",
    badgeClass: "border-risk/35 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  requires_manual_review: {
    label: "需人工核对",
    hint: "解析存在提示或需要人工核对",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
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
    hint: "任务已入队，等待处理",
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
    dotClass: "bg-ink-faint",
  },
  parsing: {
    label: "解析文档中",
    hint: "正在解析招标文件和企业材料",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  extracting_requirements: {
    label: "提取要求中",
    hint: "正在提取结构化招标要求",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  extracting_materials: {
    label: "提取企业材料中",
    hint: "正在提取企业材料事实",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  retrieving_evidence: {
    label: "检索证据中",
    hint: "正在项目内召回候选证据",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  matching: {
    label: "匹配中",
    hint: "正在执行要求匹配",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  checking_rules: {
    label: "规则检查中",
    hint: "正在执行确定性规则检查",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  paused: {
    label: "已暂停",
    hint: "分析已暂停，已完成阶段的结果已存档，继续后不会重跑",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
  completed: {
    label: "分析完成",
    hint: "分析任务已完成，结果来自已持久化的真实任务数据",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  failed: {
    label: "分析失败",
    hint: "分析任务失败，不会自动回退为演示结果",
    badgeClass: "border-risk/35 bg-risk/10 text-risk",
    dotClass: "bg-risk",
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
    hint: "高优先待办",
    badgeClass: "border-risk/35 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  medium: {
    label: "中优先",
    hint: "中优先待办",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
  low: {
    label: "低优先",
    hint: "低优先待办",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
};

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  todo: "待处理",
  in_progress: "进行中",
  completed: "已完成",
};

export const TASK_STATUS_META: Record<TaskStatus, BadgeMeta> = {
  todo: {
    label: "待处理",
    hint: "尚未开始",
    badgeClass: "border-line-strong bg-elevated text-ink-muted",
    dotClass: "bg-ink-faint",
  },
  in_progress: {
    label: "进行中",
    hint: "正在处理中",
    badgeClass: "border-info/35 bg-info/10 text-info",
    dotClass: "bg-info",
  },
  completed: {
    label: "已完成",
    hint: "已标记完成",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
};

export const RISK_TYPE_LABELS: Record<string, string> = {
  expired_certificate: "证书已过期",
  missing_material: "材料缺失",
  requirement_mismatch: "要求不一致",
};

export function riskTypeLabel(value: string): string {
  return RISK_TYPE_LABELS[value] ?? value;
}

export const RULE_TYPE_LABELS: Record<string, string> = {
  certificate_validity: "证书有效期校验",
  company_name_consistency: "企业名称一致性校验",
  date_threshold: "日期门槛校验",
  amount_threshold: "金额门槛校验",
  credit_code_consistency: "统一社会信用代码一致性校验",
};

export function ruleTypeLabel(value: string): string {
  return RULE_TYPE_LABELS[value] ?? value;
}

export type ProviderKind = "fixture" | "stub" | "mock" | "real";

export const PROVIDER_KIND_META: Record<
  ProviderKind,
  { label: string; hint: string; badgeClass: string }
> = {
  fixture: {
    label: "示例数据",
    hint: "来自共享契约合成示例，未执行真实模型调用",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
  },
  stub: {
    label: "演示引擎",
    hint: "后端演示用 Stub 输出，不是真实 AI 分析结果",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
  },
  mock: {
    label: "模拟数据",
    hint: "Mock 输出，不代表真实模型结果",
    badgeClass: "border-warn/35 bg-warn/10 text-warn",
  },
  real: {
    label: "模型分析",
    hint: "由配置的模型服务生成，可在技术详情中核对模型与版本",
    badgeClass: "border-accent/40 bg-accent/10 text-accent-strong",
  },
};

export const PIPELINE_PRESET_META: Record<
  PipelinePresetId,
  { label: string; hint: string; badgeClass: string; summary: string }
> = {
  local_privacy_v1: {
    label: "本地隐私档",
    hint: "解析与检索留在本地；LLM 仍为远程（本地 LLM 未验证）",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
    summary: "本地解析＋BM25；无 GPU；成本最低",
  },
  local_enhanced_v1: {
    label: "本地增强档",
    hint: "向量检索与重排在本机模型完成，材料不出本地（LLM 除外）",
    badgeClass: "border-info/35 bg-info/10 text-info",
    summary: "本地解析＋本地 Qwen3 Embedding/Reranker；需要 GPU",
  },
  remote_quality_v1: {
    label: "远程质量档",
    hint: "MinerU、远程 Embedding/Reranker 与 LLM 均可外发",
    badgeClass: "border-accent/40 bg-accent/10 text-accent-strong",
    summary: "自动解析路由＋远程 Qwen3 4B；质量优先，成本最高",
  },
};

export const PARSER_MODE_LABELS: Record<ParserMode, string> = {
  local_only: "仅本地解析",
  auto: "本地优先，扫描页转远程",
  forced_remote: "强制远程解析",
};

export const RETRIEVER_LABELS: Record<RetrieverKind, string> = {
  bm25_scheme_a: "BM25 方案 A",
  hybrid: "混合检索（BM25＋向量）",
};

export const MODULE_ROUTE_LABELS: Record<ModuleRoute, string> = {
  none: "关闭",
  local: "本地模型",
  remote: "远程 API",
};

export const CONSENT_POLICY_LABELS: Record<ConsentConflictPolicy, string> = {
  block: "冲突时拦截",
  auto_downgrade: "冲突时自动降档",
};

export const EXTERNAL_TARGET_LABELS: Record<ExternalTarget, string> = {
  mineru: "远程解析",
  llm: "LLM",
  embedding: "远程 Embedding",
  reranker: "远程 Reranker",
};

export function providerKind(provider: string): ProviderKind {
  const normalized = provider.toLowerCase();
  if (normalized.includes("fixture")) return "fixture";
  if (normalized.includes("stub")) return "stub";
  if (normalized.includes("mock")) return "mock";
  return "real";
}
