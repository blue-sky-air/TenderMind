import type { MatchingStatus, ReviewStatus, RiskLevel, RuleResult } from "./types";

export interface StatusMeta {
  label: string;
  icon: string;
  hint: string;
  badgeClass: string;
  dotClass: string;
}

export const STATUS_ORDER: MatchingStatus[] = [
  "matched",
  "missing",
  "partially_matched",
  "mismatch",
  "expired",
  "pending_review",
];

export const STATUS_META: Record<MatchingStatus, StatusMeta> = {
  matched: {
    label: "已匹配",
    icon: "✓",
    hint: "找到证据且规则通过",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
    dotClass: "bg-ok",
  },
  missing: {
    label: "材料缺失",
    icon: "∅",
    hint: "当前材料集未找到证据",
    badgeClass: "border-slate-400/35 bg-slate-400/10 text-slate-200",
    dotClass: "bg-slate-400",
  },
  partially_matched: {
    label: "部分匹配",
    icon: "◐",
    hint: "部分条件满足，仍有缺口",
    badgeClass: "border-violet/40 bg-violet/10 text-violet",
    dotClass: "bg-violet",
  },
  mismatch: {
    label: "不一致",
    icon: "✕",
    hint: "材料与要求冲突或负偏离",
    badgeClass: "border-risk/40 bg-risk/10 text-risk",
    dotClass: "bg-risk",
  },
  expired: {
    label: "已过期",
    icon: "◷",
    hint: "证据存在但超出有效期",
    badgeClass: "border-orange/40 bg-orange/10 text-orange",
    dotClass: "bg-orange",
  },
  pending_review: {
    label: "待人工复核",
    icon: "?",
    hint: "规则无法判定，需要人工核对",
    badgeClass: "border-warn/40 bg-warn/10 text-warn",
    dotClass: "bg-warn",
  },
};

export const RISK_ORDER: RiskLevel[] = ["high", "medium", "low"];

export const RISK_META: Record<RiskLevel, { label: string; icon: string; badgeClass: string }> = {
  high: {
    label: "高风险",
    icon: "▲",
    badgeClass: "border-risk/45 bg-risk/10 text-risk",
  },
  medium: {
    label: "中风险",
    icon: "◆",
    badgeClass: "border-warn/45 bg-warn/10 text-warn",
  },
  low: {
    label: "低风险",
    icon: "●",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
  },
};

export const REVIEW_META: Record<ReviewStatus, { label: string; icon: string; badgeClass: string }> = {
  unreviewed: {
    label: "未复核",
    icon: "○",
    badgeClass: "border-line bg-abyss-800/70 text-mist-300",
  },
  confirmed: {
    label: "已确认",
    icon: "✓",
    badgeClass: "border-ok/35 bg-ok/10 text-ok",
  },
  needs_followup: {
    label: "需跟进",
    icon: "↗",
    badgeClass: "border-warn/40 bg-warn/10 text-warn",
  },
};

export const RULE_RESULT_META: Record<RuleResult, { label: string; icon: string; badgeClass: string }> = {
  pass: { label: "满足", icon: "✓", badgeClass: "border-ok/35 bg-ok/10 text-ok" },
  fail: { label: "不满足", icon: "✕", badgeClass: "border-risk/40 bg-risk/10 text-risk" },
  not_found: { label: "未检出", icon: "∅", badgeClass: "border-slate-400/35 bg-slate-400/10 text-slate-200" },
  undetermined: { label: "无法判定", icon: "?", badgeClass: "border-warn/40 bg-warn/10 text-warn" },
  info: { label: "提示", icon: "i", badgeClass: "border-info/35 bg-info/10 text-info" },
};
