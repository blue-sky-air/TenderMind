"use client";

import * as ToastPrimitive from "@radix-ui/react-toast";
import { X } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

type ToastTone = "ok" | "risk" | "info";

interface ToastInput {
  title: string;
  description?: string;
  tone?: ToastTone;
}

interface ToastItem extends ToastInput {
  id: number;
}

const ToastContext = createContext<{ toast: (input: ToastInput) => void } | null>(null);

const toneClass: Record<ToastTone, string> = {
  ok: "border-ok/35",
  risk: "border-risk/40",
  info: "border-accent/40",
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const toast = useCallback((input: ToastInput) => {
    setItems((current) => [...current, { ...input, id: Date.now() + Math.random() }]);
  }, []);
  const value = useMemo(() => ({ toast }), [toast]);

  return (
    <ToastContext.Provider value={value}>
      <ToastPrimitive.Provider swipeDirection="right">
        {children}
        {items.map((item) => (
          <ToastPrimitive.Root
            key={item.id}
            duration={4000}
            onOpenChange={(open) => {
              if (!open) {
                setItems((current) => current.filter((entry) => entry.id !== item.id));
              }
            }}
            className={cn(
              "flex items-start justify-between gap-3 rounded-xl border bg-elevated px-4 py-3 text-sm text-ink shadow-[0_20px_50px_-12px_rgba(0,0,0,0.75)] tm-dialog-in",
              toneClass[item.tone ?? "info"],
            )}
          >
            <div className="min-w-0">
              <ToastPrimitive.Title className="font-medium text-ink">
                {item.title}
              </ToastPrimitive.Title>
              {item.description ? (
                <ToastPrimitive.Description className="mt-0.5 text-xs leading-relaxed text-ink-muted">
                  {item.description}
                </ToastPrimitive.Description>
              ) : null}
            </div>
            <ToastPrimitive.Close
              aria-label="关闭通知"
              className="mt-0.5 rounded-md p-1 text-ink-faint transition-colors hover:bg-canvas hover:text-ink"
            >
              <X className="size-3.5" aria-hidden="true" />
            </ToastPrimitive.Close>
          </ToastPrimitive.Root>
        ))}
        <ToastPrimitive.Viewport className="fixed bottom-4 right-4 z-[100] flex w-[calc(100vw-2rem)] max-w-sm flex-col gap-2 outline-none" />
      </ToastPrimitive.Provider>
    </ToastContext.Provider>
  );
}

export function useToast(): { toast: (input: ToastInput) => void } {
  const context = useContext(ToastContext);
  return context ?? { toast: () => undefined };
}
