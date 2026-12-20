import type {
  DataOrigin,
  MatchStatus,
  ParseStatus,
  ReviewStatus,
  RiskSeverity,
  RuleResultStatus,
  TaskPriority,
} from "@/lib/types";
import {
  DATA_ORIGIN_META,
  PARSE_STATUS_META,
  PROVIDER_KIND_META,
  REVIEW_META,
  RULE_RESULT_META,
  SEVERITY_META,
  STATUS_META,
  TASK_PRIORITY_META,
  type ProviderKind,
} from "@/lib/labels";

const sizeClass = {
  sm: "gap-1.5 px-2 py-0.5 text-[11px]",
  md: "gap-1.5 px-2.5 py-1 text-xs",
} as const;

type BadgeSize = keyof typeof sizeClass;

function BaseBadge({
  icon,
  label,
  badgeClass,
  size = "sm",
  title,
}: {
  icon: string;
  label: string;
  badgeClass: string;
  size?: BadgeSize;
  title?: string;
}) {
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-medium ${sizeClass[size]} ${badgeClass}`}
      title={title}
    >
      <span aria-hidden="true" className="font-mono leading-none">
        {icon}
      </span>
      <span>{label}</span>
    </span>
  );
}

export function StatusBadge({
  status,
  size = "sm",
  title,
}: {
  status: MatchStatus;
  size?: BadgeSize;
  title?: string;
}) {
  const meta = STATUS_META[status];
  return (
    <BaseBadge
      icon={meta.icon}
      label={meta.label}
      badgeClass={meta.badgeClass}
      size={size}
      title={title ?? meta.hint}
    />
  );
}

export function RiskBadge({
  severity,
  size = "sm",
  title,
}: {
  severity: RiskSeverity;
  size?: BadgeSize;
  title?: string;
}) {
  const meta = SEVERITY_META[severity];
  return (
    <BaseBadge
      icon={meta.icon}
      label={meta.label}
      badgeClass={meta.badgeClass}
      size={size}
      title={title ?? meta.hint}
    />
  );
}

export function ReviewBadge({
  status,
  size = "sm",
}: {
  status: ReviewStatus;
  size?: BadgeSize;
}) {
  const meta = REVIEW_META[status];
  return (
    <BaseBadge
      icon={meta.icon}
      label={meta.label}
      badgeClass={meta.badgeClass}
      size={size}
      title={meta.hint}
    />
  );
}

export function RuleBadge({ result }: { result: RuleResultStatus }) {
  const meta = RULE_RESULT_META[result];
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium ${meta.badgeClass}`}
      title={meta.hint}
    >
      <span aria-hidden="true" className="font-mono leading-none">
        {meta.icon}
      </span>
      <span>{meta.label}</span>
    </span>
  );
}

export function DataOriginBadge({ origin }: { origin: DataOrigin }) {
  const meta = DATA_ORIGIN_META[origin];
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded border px-1.5 py-0.5 text-[10px] font-medium ${meta.badgeClass}`}
      title={meta.hint}
    >
      {meta.label}
    </span>
  );
}

export function ParseStatusBadge({ status }: { status: ParseStatus }) {
  const meta = PARSE_STATUS_META[status];
  return <BaseBadge icon={meta.icon} label={meta.label} badgeClass={meta.badgeClass} title={meta.hint} />;
}

export function TaskPriorityBadge({ priority }: { priority: TaskPriority }) {
  const meta = TASK_PRIORITY_META[priority];
  return <BaseBadge icon={meta.icon} label={meta.label} badgeClass={meta.badgeClass} title={meta.hint} />;
}

export function ProviderKindBadge({
  kind,
  size = "sm",
}: {
  kind: ProviderKind;
  size?: BadgeSize;
}) {
  const meta = PROVIDER_KIND_META[kind];
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-medium ${sizeClass[size]} ${meta.badgeClass}`}
      title={meta.hint}
    >
      {meta.label}
    </span>
  );
}
