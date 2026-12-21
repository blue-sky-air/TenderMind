import type {
  DataOrigin,
  MatchStatus,
  ParseStatus,
  ReviewStatus,
  RiskSeverity,
  RiskStatus,
  RuleResultStatus,
  TaskPriority,
  TaskStatus,
} from "@/lib/types";
import {
  DATA_ORIGIN_META,
  PARSE_STATUS_META,
  PROVIDER_KIND_META,
  REVIEW_META,
  RISK_STATUS_META,
  RULE_RESULT_META,
  SEVERITY_META,
  STATUS_META,
  TASK_PRIORITY_META,
  TASK_STATUS_META,
  type ProviderKind,
} from "@/lib/labels";

const sizeClass = {
  sm: "gap-1.5 px-2 py-0.5 text-xs",
  md: "gap-1.5 px-2.5 py-1 text-xs",
} as const;

type BadgeSize = keyof typeof sizeClass;

function BaseBadge({
  label,
  badgeClass,
  dotClass,
  size = "sm",
  title,
}: {
  label: string;
  badgeClass: string;
  dotClass?: string;
  size?: BadgeSize;
  title?: string;
}) {
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-medium leading-5 ${sizeClass[size]} ${badgeClass}`}
      title={title}
    >
      {dotClass ? (
        <span aria-hidden="true" className={`size-1.5 shrink-0 rounded-full ${dotClass}`} />
      ) : null}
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
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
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
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
      size={size}
      title={title ?? meta.hint}
    />
  );
}

export function RiskStatusBadge({
  status,
  size = "sm",
  title,
}: {
  status: RiskStatus;
  size?: BadgeSize;
  title?: string;
}) {
  const meta = RISK_STATUS_META[status];
  return (
    <BaseBadge
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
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
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
      size={size}
      title={meta.hint}
    />
  );
}

export function RuleBadge({ result }: { result: RuleResultStatus }) {
  const meta = RULE_RESULT_META[result];
  return (
    <BaseBadge
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
      title={meta.hint}
    />
  );
}

export function DataOriginBadge({ origin }: { origin: DataOrigin }) {
  const meta = DATA_ORIGIN_META[origin];
  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-md border px-1.5 py-0.5 text-xs font-medium leading-5 ${meta.badgeClass}`}
      title={meta.hint}
    >
      {meta.label}
    </span>
  );
}

export function ParseStatusBadge({ status }: { status: ParseStatus }) {
  const meta = PARSE_STATUS_META[status];
  return (
    <BaseBadge
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
      title={meta.hint}
    />
  );
}

export function TaskPriorityBadge({ priority }: { priority: TaskPriority }) {
  const meta = TASK_PRIORITY_META[priority];
  return (
    <BaseBadge
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
      title={meta.hint}
    />
  );
}

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  const meta = TASK_STATUS_META[status];
  return (
    <BaseBadge
      label={meta.label}
      badgeClass={meta.badgeClass}
      dotClass={meta.dotClass}
      title={meta.hint}
    />
  );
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
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-medium leading-5 ${sizeClass[size]} ${meta.badgeClass}`}
      title={meta.hint}
    >
      {meta.label}
    </span>
  );
}
