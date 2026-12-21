import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn";

export type StatTone = "neutral" | "accent" | "ok" | "warn" | "risk" | "info";

const toneClass: Record<StatTone, { icon: string; value: string }> = {
  neutral: { icon: "border-line-strong bg-elevated text-ink-muted", value: "text-ink" },
  accent: { icon: "border-accent/30 bg-accent/10 text-accent-strong", value: "text-accent-strong" },
  ok: { icon: "border-ok/30 bg-ok/10 text-ok", value: "text-ok" },
  warn: { icon: "border-warn/30 bg-warn/10 text-warn", value: "text-warn" },
  risk: { icon: "border-risk/30 bg-risk/10 text-risk", value: "text-risk" },
  info: { icon: "border-info/30 bg-info/10 text-info", value: "text-info" },
};

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = "neutral",
  onClick,
  active = false,
  testId,
}: {
  label: string;
  value: number | string;
  hint?: string;
  icon: LucideIcon;
  tone?: StatTone;
  onClick?: () => void;
  active?: boolean;
  testId?: string;
}) {
  const tones = toneClass[tone];
  const content = (
    <>
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium text-ink-muted">{label}</span>
        <span
          className={cn(
            "grid size-8 shrink-0 place-items-center rounded-lg border",
            tones.icon,
          )}
        >
          <Icon className="size-4" aria-hidden="true" />
        </span>
      </div>
      <div className={cn("mt-2 text-[28px] font-semibold leading-none tabular-nums tracking-tight", tones.value)}>
        {value}
      </div>
      {hint ? <p className="mt-2.5 text-xs leading-relaxed text-ink-faint">{hint}</p> : null}
    </>
  );

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-pressed={active}
        data-testid={testId}
        className={cn(
          "group rounded-2xl border px-4 py-4 text-left transition-all",
          active
            ? "border-accent/55 bg-accent/[0.07]"
            : "border-line bg-surface hover:border-line-strong hover:bg-elevated/60",
        )}
      >
        {content}
      </button>
    );
  }

  return (
    <div data-testid={testId} className="rounded-2xl border border-line bg-surface px-4 py-4">
      {content}
    </div>
  );
}
