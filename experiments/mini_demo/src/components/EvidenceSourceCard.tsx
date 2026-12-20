import type { DocumentInfo, EvidenceSource } from "@/lib/types";

export function EvidenceSourceCard({
  source,
  document,
  synthetic,
  indexLabel,
}: {
  source: EvidenceSource;
  document?: DocumentInfo;
  synthetic?: boolean;
  indexLabel?: string;
}) {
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
              {document?.document_type ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span>{document.document_type}</span>
                </>
              ) : null}
              {synthetic ? (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="rounded border border-warn/30 bg-warn/5 px-1.5 py-0.5 text-warn">
                    合成演示件
                  </span>
                </>
              ) : null}
            </div>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <span className="rounded-full border border-signal/30 bg-signal/10 px-2.5 py-1 text-[11px] font-medium text-signal">
            物理第 {source.page_number} 页
          </span>
          {source.printed_page_number !== undefined ? (
            <span
              className="rounded-full border border-line bg-abyss-900 px-2.5 py-1 text-[11px] text-mist-500"
              title="印刷页码仅作对照，证据定位统一使用 PDF 物理页码"
            >
              印刷页码 {source.printed_page_number}
            </span>
          ) : null}
        </div>
      </div>
      <blockquote className="mt-3 whitespace-pre-wrap break-words border-l-2 border-signal/50 bg-abyss-950/50 px-4 py-3 text-sm leading-7 text-mist-100">
        {source.source_text}
      </blockquote>
      <p className="mt-2 text-[10px] leading-relaxed text-mist-500">
        原文摘录来自静态合成 fixture；未提供 bbox 坐标或页面截图，也不伪造定位框。
      </p>
    </article>
  );
}
