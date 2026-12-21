import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export type BadgeTone = "neutral" | "accent" | "ok" | "warn" | "risk" | "info";

const toneClass: Record<BadgeTone, string> = {
  neutral: "border-line-strong bg-elevated text-ink-muted",
  accent: "border-accent/40 bg-accent/10 text-accent-strong",
  ok: "border-ok/30 bg-ok/10 text-ok",
  warn: "border-warn/35 bg-warn/10 text-warn",
  risk: "border-risk/35 bg-risk/10 text-risk",
  info: "border-info/35 bg-info/10 text-info",
};

export function Badge({
  children,
  tone = "neutral",
  className,
  icon,
  title,
}: {
  children: ReactNode;
  tone?: BadgeTone;
  className?: string;
  icon?: ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium leading-5",
        toneClass[tone],
        className,
      )}
    >
      {icon}
      {children}
    </span>
  );
}
