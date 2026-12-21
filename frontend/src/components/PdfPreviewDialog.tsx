"use client";

import { useEffect, useState } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  AlertTriangle,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  X,
} from "lucide-react";
import { documentFileUrl } from "@/lib/api";
import { buttonVariants } from "./ui/Button";
import { dialogCloseButtonClass, dialogOverlayClass } from "./ui/Dialog";

export function PdfPreviewDialog({
  open,
  onOpenChange,
  documentId,
  fileName,
  page,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  documentId: string;
  fileName: string;
  page?: number | null;
}) {
  const [loaded, setLoaded] = useState(false);
  const [timedOut, setTimedOut] = useState(false);

  useEffect(() => {
    setLoaded(false);
    setTimedOut(false);
    if (!open) return;
    const timer = window.setTimeout(() => setTimedOut(true), 8000);
    return () => window.clearTimeout(timer);
  }, [open, documentId, page]);

  const pageNumber = page && page > 0 ? page : null;

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className={dialogOverlayClass} />
        <DialogPrimitive.Content
          data-testid="pdf-preview-dialog"
          className="fixed inset-3 z-[80] flex flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-[0_32px_90px_-20px_rgba(0,0,0,0.9)] tm-dialog-in sm:inset-6 lg:inset-10"
        >
          <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3 sm:px-5">
            <div className="flex min-w-0 items-center gap-3">
              <span
                className="grid size-9 shrink-0 place-items-center rounded-lg border border-accent/25 bg-accent/10 text-accent-strong"
                aria-hidden="true"
              >
                <FileText className="size-4" />
              </span>
              <div className="min-w-0">
                <DialogPrimitive.Title className="truncate text-sm font-semibold text-ink">
                  {fileName}
                </DialogPrimitive.Title>
                <DialogPrimitive.Description className="mt-0.5 text-xs text-ink-faint">
                  {pageNumber ? `定位到物理第 ${pageNumber} 页` : "原文预览"} · 浏览器原生 PDF
                  阅读器（暂不支持文本高亮）
                </DialogPrimitive.Description>
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <a
                href={documentFileUrl(documentId, pageNumber ? { page: pageNumber } : {})}
                target="_blank"
                rel="noreferrer"
                className={buttonVariants({ variant: "secondary", size: "sm" })}
              >
                <ExternalLink className="size-3.5" aria-hidden="true" />
                新标签页打开
              </a>
              <a
                href={documentFileUrl(documentId, { download: true })}
                className={buttonVariants({ variant: "secondary", size: "sm" })}
              >
                <Download className="size-3.5" aria-hidden="true" />
                下载文件
              </a>
              <DialogPrimitive.Close aria-label="关闭预览" className={dialogCloseButtonClass}>
                <X className="size-4" aria-hidden="true" />
              </DialogPrimitive.Close>
            </div>
          </header>
          <div className="relative min-h-0 flex-1 bg-canvas">
            <iframe
              key={`${documentId}-${pageNumber ?? "start"}`}
              title={`${fileName} 原文预览`}
              src={documentFileUrl(documentId, pageNumber ? { page: pageNumber } : {})}
              className="h-full w-full border-0 bg-white"
              onLoad={() => setLoaded(true)}
            />
            {!loaded && !timedOut ? (
              <div className="pointer-events-none absolute inset-0 grid place-items-center bg-canvas/85">
                <div className="flex flex-col items-center text-xs text-ink-muted">
                  <Loader2 className="size-5 animate-spin text-accent" aria-hidden="true" />
                  <p className="mt-2">正在加载 PDF 原文…</p>
                </div>
              </div>
            ) : null}
            {timedOut && !loaded ? (
              <div className="absolute inset-0 grid place-items-center bg-canvas/95 p-6 text-center">
                <div className="max-w-md">
                  <span className="mx-auto grid size-11 place-items-center rounded-xl border border-warn/35 bg-warn/10 text-warn">
                    <AlertTriangle className="size-5" aria-hidden="true" />
                  </span>
                  <p className="mt-3 text-sm font-medium text-ink">
                    PDF 预览加载失败或响应较慢
                  </p>
                  <p className="mt-1.5 text-xs leading-relaxed text-ink-faint">
                    可能是文件缺失，或当前浏览器不支持内嵌 PDF。请使用上方“新标签页打开”或“下载文件”查看原文。
                  </p>
                </div>
              </div>
            ) : null}
          </div>
          <p className="shrink-0 border-t border-line bg-surface px-4 py-2 text-xs text-ink-faint sm:px-5">
            若预览区域为空白，表示浏览器未加载内嵌 PDF；可通过新标签页或下载查看。
          </p>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
