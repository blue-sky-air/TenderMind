import type { MatchingStatus, ReviewStatus, RiskLevel, RuleResult } from "@/lib/types";
import { REVIEW_META, RISK_META, RULE_RESULT_META, STATUS_META } from "@/lib/labels";

const sizeClass = {
  sm: "gap-1.5 px-2 py-0.5 text-[11px]",
  md: "gap-1.5 px-2.5 py-1 text-xs",
} as const;

export function StatusBadge({
  status,
  size = "sm",
  title,
}: {
  status: MatchingStatus;
  size?: keyof typeof sizeClass;
  title?: string;
}) {
  const meta = STATUS_META[status];
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-medium ${sizeClass[size]} ${meta.badgeClass}`}
      title={title ?? meta.hint}
    >
      <span aria-hidden="true" className="font-mono leading-none">
        {meta.icon}
      </span>
      <span>{meta.label}</span>
    </span>
  );
}

export function RiskBadge({
  level,
  size = "sm",
  title,
}: {
  level: RiskLevel;
  size?: keyof typeof sizeClass;
  title?: string;
}) {
  const meta = RISK_META[level];
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-medium ${sizeClass[size]} ${meta.badgeClass}`}
      title={title ?? `${meta.label}（来自静态 fixture）`}
    >
      <span aria-hidden="true" className="font-mono leading-none">
        {meta.icon}
      </span>
      <span>{meta.label}</span>
    </span>
  );
}

export function ReviewBadge({
  status,
  size = "sm",
}: {
  status: ReviewStatus;
  size?: keyof typeof sizeClass;
}) {
  const meta = REVIEW_META[status];
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-medium ${sizeClass[size]} ${meta.badgeClass}`}
    >
      <span aria-hidden="true" className="font-mono leading-none">
        {meta.icon}
      </span>
      <span>{meta.label}</span>
    </span>
  );
}

export function RuleBadge({ result }: { result: RuleResult }) {
  const meta = RULE_RESULT_META[result];
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium ${meta.badgeClass}`}
    >
      <span aria-hidden="true" className="font-mono leading-none">
        {meta.icon}
      </span>
      <span>{meta.label}</span>
    </span>
  );
}
