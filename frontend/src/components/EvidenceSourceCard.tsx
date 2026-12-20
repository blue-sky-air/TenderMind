import type { Document, EvidenceRef } from "@/lib/types";
import { DOCUMENT_ROLE_LABELS, MATERIAL_TYPE_LABELS, providerKind } from "@/lib/labels";

import { DataOriginBadge, ProviderKindBadge } from "./badges";

export function EvidenceSourceCard({
  source,
  document,
  printedPageNumber,
  indexLabel,
}: {
  source: EvidenceRef;
  document?: Document;
  printedPageNumber?: number | null;
  indexLabel?: string;
}) {
  const synthetic =
    document?.data_origin === "synthetic" || source.quality_flags.includes("synthetic_material");
  return (
    <article className="rounded-xl border border-line bg-abyss-850/60 px-4 py-3.5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span
            className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-signal/25 bg-signal/10 font-mono text-[9px] font-semibold tracking-wide text-signal"
            aria-hidden="true"
          >
            PDF
          </span>
          <div className="min-w-0">
            {indexLabel ? (
              <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-signal">
                {indexLabel}
              </div>
            ) : null}
            <div className="break-all text-sm font-medium leading-snug text-mist-100">
              {document?.file_name ?? source.document_id}
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-mist-500">
              <span className="font-mono">{source.document_id}</span>
              {document ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>{DOCUMENT_ROLE_LABELS[document.document_role]}</span>
                </>
              ) : null}
              {document?.material_type ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>{MATERIAL_TYPE_LABELS[document.material_type]}</span>
                </>
              ) : null}
              {document ? (
                <>
                  <span aria-hidden="true">·</span>
                  <DataOriginBadge origin={document.data_origin} />
                </>
              ) : null}
              {synthetic ? (
                <span className="rounded border border-warn/30 bg-warn/5 px-1.5 py-0.5 text-warn">
                  合成演示件
                </span>
              ) : null}
            </div>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <span className="rounded-full border border-signal/30 bg-signal/10 px-2.5 py-1 text-[11px] font-medium text-signal">
            物理第 {source.page_number} 页
          </span>
          {printedPageNumber !== null && printedPageNumber !== undefined ? (
            <span
              className="rounded-full border border-line bg-abyss-900 px-2.5 py-1 text-[11px] text-mist-500"
              title="印刷页码仅作对照，证据定位统一使用 PDF 物理页码"
            >
              印刷页码 {printedPageNumber}
            </span>
          ) : null}
        </div>
      </div>

      <blockquote className="mt-3 whitespace-pre-wrap break-words border-l-2 border-signal/50 bg-abyss-950/50 px-4 py-3 text-sm leading-7 text-mist-100">
        {source.source_text}
      </blockquote>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <span className="text-[10px] text-mist-500">block_ids:</span>
        {source.block_ids.map((blockId) => (
          <code
            key={blockId}
            className="rounded border border-line bg-abyss-950/60 px-1.5 py-0.5 font-mono text-[10px] text-mist-300"
          >
            {blockId}
          </code>
        ))}
      </div>

      {source.quality_flags.length > 0 ? (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-[10px] text-mist-500">quality_flags:</span>
          {source.quality_flags.map((flag) => (
            <code
              key={flag}
              className="rounded border border-warn/25 bg-warn/5 px-1.5 py-0.5 font-mono text-[10px] text-warn"
            >
              {flag}
            </code>
          ))}
        </div>
      ) : null}

      <p className="mt-2 text-[10px] leading-relaxed text-mist-500">
        {source.bbox
          ? `bbox [${source.bbox.x0}, ${source.bbox.y0}, ${source.bbox.x1}, ${source.bbox.y1}] · ${source.bbox.origin} / ${source.bbox.unit}。仅展示共享契约坐标，Phase 1 不提供 PDF 页面渲染或高亮。`
          : "未提供可靠 bbox；不生成虚假坐标，也不伪造 PDF 定位框。"}
      </p>
    </article>
  );
}

export function DocumentMetaRow({ document }: { document: Document }) {
  return (
    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-mist-500">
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
            : "border-line bg-abyss-900 text-mist-500"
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
    <span className="inline-flex flex-wrap items-center gap-1.5 rounded-lg border border-line bg-abyss-950/50 px-2 py-1 text-[10px] text-mist-300">
      <ProviderKindBadge kind={kind} />
      <span className="font-mono">{provider}</span>
      <span aria-hidden="true">/</span>
      <span className="font-mono">{model}</span>
      {promptVersion ? (
        <>
          <span aria-hidden="true">·</span>
          <span className="font-mono text-mist-500">{promptVersion}</span>
        </>
      ) : null}
    </span>
  );
}
