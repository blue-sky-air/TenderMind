"use client";

import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;
export const DialogTitle = DialogPrimitive.Title;
export const DialogDescription = DialogPrimitive.Description;

export const dialogOverlayClass =
  "fixed inset-0 z-[60] bg-black/70 backdrop-blur-sm tm-overlay-in";

export const dialogCloseButtonClass =
  "inline-flex size-8 shrink-0 items-center justify-center rounded-lg border border-line-strong bg-elevated text-ink-muted transition-colors hover:border-accent/40 hover:text-ink";

export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  testId,
  size = "md",
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  testId?: string;
  size?: "sm" | "md" | "lg";
}) {
  const widthClass = {
    sm: "max-w-sm",
    md: "max-w-lg",
    lg: "max-w-2xl",
  }[size];
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className={dialogOverlayClass} />
        <DialogPrimitive.Content
          data-testid={testId}
          className={cn(
            "fixed left-1/2 top-1/2 z-[70] flex max-h-[88vh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-[0_32px_80px_-24px_rgba(0,0,0,0.85)] tm-dialog-in",
            widthClass,
          )}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
            <div className="min-w-0">
              <DialogPrimitive.Title className="text-base font-semibold text-ink">
                {title}
              </DialogPrimitive.Title>
              {description ? (
                <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-ink-muted">
                  {description}
                </DialogPrimitive.Description>
              ) : null}
            </div>
            <DialogPrimitive.Close aria-label="关闭" className={dialogCloseButtonClass}>
              <X className="size-4" aria-hidden="true" />
            </DialogPrimitive.Close>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer ? (
            <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-canvas/40 px-5 py-3.5">
              {footer}
            </footer>
          ) : null}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  testId,
  widthClassName = "max-w-[680px]",
  headerExtra,
  bodyClassName,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  testId?: string;
  widthClassName?: string;
  headerExtra?: ReactNode;
  bodyClassName?: string;
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className={dialogOverlayClass} />
        <DialogPrimitive.Content
          data-testid={testId}
          className={cn(
            "fixed inset-y-0 right-0 z-[70] flex h-full w-full flex-col border-l border-line bg-surface shadow-[-24px_0_60px_rgba(0,0,0,0.5)] tm-sheet-in",
            widthClassName,
          )}
        >
          <header className="flex shrink-0 items-start justify-between gap-4 border-b border-line bg-surface px-5 py-4 sm:px-6">
            <div className="min-w-0">
              <DialogPrimitive.Title className="text-lg font-semibold text-ink">
                {title}
              </DialogPrimitive.Title>
              {description ? (
                <DialogPrimitive.Description className="mt-1 text-sm leading-relaxed text-ink-muted">
                  {description}
                </DialogPrimitive.Description>
              ) : null}
              {headerExtra}
            </div>
            <DialogPrimitive.Close aria-label="关闭" className={dialogCloseButtonClass}>
              <X className="size-4" aria-hidden="true" />
            </DialogPrimitive.Close>
          </header>
          <div className={cn("min-h-0 flex-1 overflow-y-auto", bodyClassName)}>{children}</div>
          {footer ? (
            <footer className="shrink-0 border-t border-line bg-surface px-5 py-4 sm:px-6">
              {footer}
            </footer>
          ) : null}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
