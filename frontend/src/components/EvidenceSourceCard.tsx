import { BookOpen, ChevronRight, FileText, ExternalLink } from "lucide-react";
import type { Document, EvidenceRef } from "@/lib/types";
import { DOCUMENT_ROLE_LABELS, MATERIAL_TYPE_LABELS, providerKind } from "@/lib/labels";
import { DataOriginBadge, ProviderKindBadge } from "./badges";

export function EvidenceSourceCard({
  source,
  document,
  printedPageNumber,
  indexLabel,
  onPreview,
}: {
  source: EvidenceRef;
  document?: Document;
  printedPageNumber?: number | null;
  indexLabel?: string;
  onPreview?: (documentId: string, pageNumber: number) => void;
}) {
  const synthetic =
    document?.data_origin === "synthetic" || source.quality_flags.includes("synthetic_material");
  return (
    <article className="rounded-xl border border-line bg-canvas/45 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span
            className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-lg border border-accent/25 bg-accent/10 text-accent-strong"
            aria-hidden="true"
          >
            <FileText className="size-4" />
          </span>
          <div className="min-w-0">
            {indexLabel ? (
              <div className="mb-1 text-xs font-medium text-accent-strong">{indexLabel}</div>
            ) : null}
            <div className="break-all text-sm font-medium leading-snug text-ink">
              {document?.file_name ?? source.document_id}
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-faint">
              {document ? (
                <>
                  <span>{DOCUMENT_ROLE_LABELS[document.document_role]}</span>
                  {document.material_type ? (
                    <>
                      <span aria-hidden="true">·</span>
                      <span>{MATERIAL_TYPE_LABELS[document.material_type]}</span>
                    </>
                  ) : null}
                  <DataOriginBadge origin={document.data_origin} />
                </>
              ) : null}
              {synthetic && !document ? (
                <span className="rounded border border-warn/30 bg-warn/5 px-1.5 py-0.5 text-warn">
                  合成演示件
                </span>
              ) : null}
            </div>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          {onPreview ? (
            <button
              type="button"
              onClick={() => onPreview(source.document_id, source.page_number)}
              className="inline-flex items-center gap-1.5 rounded-full border border-accent/35 bg-accent/10 px-2.5 py-1 text-xs font-medium text-accent-strong transition-colors hover:bg-accent/20"
            >
              <BookOpen className="size-3.5" aria-hidden="true" />
              物理第 {source.page_number} 页
              <ExternalLink className="size-3 opacity-70" aria-hidden="true" />
            </button>
          ) : (
            <span className="rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 text-xs font-medium text-accent-strong">
              物理第 {source.page_number} 页
            </span>
          )}
          {printedPageNumber !== null && printedPageNumber !== undefined ? (
            <span
              className="rounded-full border border-line bg-surface px-2.5 py-1 text-xs text-ink-faint"
              title="印刷页码仅作对照，证据定位统一使用 PDF 物理页码"
            >
              印刷页码 {printedPageNumber}
            </span>
          ) : null}
        </div>
      </div>

      <blockquote className="mt-3 whitespace-pre-wrap break-words rounded-r-lg border-l-2 border-accent/60 bg-surface px-4 py-3 text-sm leading-7 text-ink">
        {source.source_text}
      </blockquote>

      <details className="group mt-3 rounded-lg border border-line/80 bg-surface/60">
        <summary className="flex cursor-pointer items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-faint transition-colors hover:text-ink-muted">
          <ChevronRight
            className="size-3.5 transition-transform group-open:rotate-90"
            aria-hidden="true"
          />
          技术详情（文档 ID、block 标识、质量标记与坐标）
        </summary>
        <div className="space-y-2 border-t border-line/80 px-3 py-2.5 text-xs text-ink-faint">
          <div className="flex flex-wrap items-center gap-1.5">
            <span>文档 ID</span>
            <code className="rounded border border-line bg-canvas px-1.5 py-0.5 font-mono text-xs text-ink-muted">
              {source.document_id}
            </code>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span>block_ids</span>
            {source.block_ids.map((blockId) => (
              <code
                key={blockId}
                className="rounded border border-line bg-canvas px-1.5 py-0.5 font-mono text-xs text-ink-muted"
              >
                {blockId}
              </code>
            ))}
          </div>
          {source.quality_flags.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span>quality_flags</span>
              {source.quality_flags.map((flag) => (
                <code
                  key={flag}
                  className="rounded border border-warn/25 bg-warn/5 px-1.5 py-0.5 font-mono text-xs text-warn"
                >
                  {flag}
                </code>
              ))}
            </div>
          ) : null}
          <p className="leading-relaxed">
            {source.bbox
              ? `bbox [${source.bbox.x0}, ${source.bbox.y0}, ${source.bbox.x1}, ${source.bbox.y1}] · ${source.bbox.origin} / ${source.bbox.unit}。当前仅展示共享契约坐标，暂不提供页面高亮。`
              : "未提供可靠 bbox；不生成虚假坐标。"}
          </p>
        </div>
      </details>
    </article>
  );
}

export function DocumentMetaRow({ document }: { document: Document }) {
  return (
    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-ink-faint">
      <span className="font-mono">{document.id}</span>
      <span aria-hidden="true">·</span>
      <span>
        {document.page_count ? `${document.page_count} 页` : "页数未知"} · {document.file_name}
      </span>
      <span aria-hidden="true">·</span>
      <DataOriginBadge origin={document.data_origin} />
      <span
        className={`rounded border px-1.5 py-0.5 ${
          document.external_processing_allowed
            ? "border-warn/30 bg-warn/5 text-warn"
            : "border-line bg-surface text-ink-faint"
        }`}
        title={
          document.external_processing_allowed
            ? document.external_processing_note ?? "已授权外部处理"
            : "默认禁止外发：不会进入远程 MinerU 或 LLM"
        }
      >
        {document.external_processing_allowed ? "允许外发" : "禁止外发"}
      </span>
    </div>
  );
}

export function ProviderBadge({
  provider,
  model,
  promptVersion,
}: {
  provider: string;
  model: string;
  promptVersion?: string;
}) {
  const kind = providerKind(provider);
  return (
    <span
      className="inline-flex flex-wrap items-center gap-1.5 rounded-lg border border-line bg-canvas/50 px-2 py-1 text-xs text-ink-muted"
      title={`${provider}${promptVersion ? ` · ${promptVersion}` : ""}`}
    >
      <ProviderKindBadge kind={kind} />
      <span className="font-mono">{model}</span>
      {promptVersion ? (
        <>
          <span aria-hidden="true" className="text-line-strong">
            ·
          </span>
          <span className="font-mono text-ink-faint">{promptVersion}</span>
        </>
      ) : null}
    </span>
  );
}
