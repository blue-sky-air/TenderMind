"use client";

import { useRef, useState } from "react";
import type { FormEvent } from "react";
import type { Document, DocumentUploadMetadata, DataOrigin, MaterialType } from "@/lib/types";
import { errorCode, errorMessage } from "@/lib/api";
import {
  DATA_ORIGIN_META,
  MATERIAL_TYPE_LABELS,
  PARSE_STATUS_META,
} from "@/lib/labels";
import { formatBytes, formatTimestamp } from "@/lib/viewModel";
import { DataOriginBadge, ParseStatusBadge } from "./badges";

interface UploadCardProps {
  role: "tender" | "enterprise_material";
  title: string;
  fileLabel: string;
  submitLabel: string;
  onUpload: (file: File, metadata: DocumentUploadMetadata) => Promise<void>;
}

const DATA_ORIGIN_OPTIONS: DataOrigin[] = ["user_upload", "synthetic", "public_real"];
const MATERIAL_TYPE_OPTIONS = Object.keys(MATERIAL_TYPE_LABELS) as MaterialType[];

function UploadCard({
  role,
  title,
  fileLabel,
  submitLabel,
  onUpload,
}: UploadCardProps) {
  const inputId = `upload-file-${role}`;
  const originId = `upload-origin-${role}`;
  const allowedId = `upload-allowed-${role}`;
  const noteId = `upload-note-${role}`;
  const materialId = `upload-material-${role}`;
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dataOrigin, setDataOrigin] = useState<DataOrigin>("user_upload");
  const [externalAllowed, setExternalAllowed] = useState(false);
  const [externalNote, setExternalNote] = useState("");
  const [materialType, setMaterialType] = useState<MaterialType>("business_license");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSuccess(null);

    if (!file) {
      setError("请先选择 PDF 文件。");
      return;
    }
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("仅支持 PDF 文件；DOCX/XLSX 解析不在 Phase 1 范围。");
      return;
    }
    if (externalAllowed && externalNote.trim().length === 0) {
      setError("允许外部处理时必须填写外发许可说明。");
      return;
    }

    const metadata: DocumentUploadMetadata = {
      data_origin: dataOrigin,
      external_processing_allowed: externalAllowed,
      external_processing_note: externalNote.trim().length > 0 ? externalNote.trim() : null,
      document_role: role,
      material_type: role === "enterprise_material" ? materialType : null,
    };

    setSubmitting(true);
    try {
      await onUpload(file, metadata);
      setSuccess(`已上传：${file.name}`);
      setFile(null);
      setExternalAllowed(false);
      setExternalNote("");
      if (fileInputRef.current) fileInputRef.current.value = "";
    } catch (uploadError) {
      setError(`${errorCode(uploadError)}: ${errorMessage(uploadError)}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section
      aria-labelledby={`${role}-upload-heading`}
      className="rounded-xl border border-line bg-abyss-950/35 px-4 py-4"
    >
      <h3 id={`${role}-upload-heading`} className="text-sm font-semibold text-mist-100">
        {title}
      </h3>
      <form onSubmit={handleSubmit} className="mt-3 space-y-3">
        <div>
          <label htmlFor={inputId} className="block text-[11px] text-mist-300">
            {fileLabel}
          </label>
          <input
            ref={fileInputRef}
            id={inputId}
            type="file"
            accept="application/pdf,.pdf"
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              setError(null);
              setSuccess(null);
            }}
            className="mt-1 block w-full text-xs text-mist-300 file:mr-3 file:rounded-lg file:border file:border-line file:bg-abyss-850 file:px-3 file:py-1.5 file:text-xs file:text-mist-100 hover:file:border-signal/40"
          />
        </div>

        {role === "enterprise_material" ? (
          <div>
            <label htmlFor={materialId} className="block text-[11px] text-mist-300">
              材料类型
            </label>
            <select
              id={materialId}
              value={materialType}
              onChange={(event) => setMaterialType(event.target.value as MaterialType)}
              className="mt-1 w-full rounded-lg border border-line bg-abyss-900 px-2.5 py-1.5 text-xs text-mist-100"
            >
              {MATERIAL_TYPE_OPTIONS.map((type) => (
                <option key={type} value={type}>
                  {MATERIAL_TYPE_LABELS[type]}（{type}）
                </option>
              ))}
            </select>
          </div>
        ) : null}

        <div>
          <label htmlFor={originId} className="block text-[11px] text-mist-300">
            数据来源
          </label>
          <select
            id={originId}
            value={dataOrigin}
            onChange={(event) => setDataOrigin(event.target.value as DataOrigin)}
            className="mt-1 w-full rounded-lg border border-line bg-abyss-900 px-2.5 py-1.5 text-xs text-mist-100"
            title={DATA_ORIGIN_META[dataOrigin].hint}
          >
            {DATA_ORIGIN_OPTIONS.map((origin) => (
              <option key={origin} value={origin}>
                {DATA_ORIGIN_META[origin].label}（{origin}）
              </option>
            ))}
          </select>
          <p className="mt-1 text-[10px] leading-relaxed text-mist-500">
            {DATA_ORIGIN_META[dataOrigin].hint}
          </p>
        </div>

        <div className="rounded-lg border border-line/80 bg-abyss-900/50 px-3 py-2.5">
          <label htmlFor={allowedId} className="flex items-start gap-2 text-xs text-mist-300">
            <input
              id={allowedId}
              type="checkbox"
              checked={externalAllowed}
              onChange={(event) => setExternalAllowed(event.target.checked)}
              className="mt-0.5 accent-signal"
            />
            <span>
              允许外部处理（远程 MinerU / LLM）
              <span className="mt-0.5 block text-[10px] leading-relaxed text-mist-500">
                默认禁止外发；即使配置了 API Key，未显式授权也不会进入远程处理。
              </span>
            </span>
          </label>
          {externalAllowed ? (
            <div className="mt-2">
              <label htmlFor={noteId} className="block text-[10px] text-warn">
                外发许可说明（必填）
              </label>
              <input
                id={noteId}
                type="text"
                value={externalNote}
                onChange={(event) => setExternalNote(event.target.value)}
                placeholder="填写授权依据或限制说明"
                className="mt-1 w-full rounded-lg border border-warn/35 bg-abyss-950/60 px-2.5 py-1.5 text-xs text-mist-100 placeholder:text-mist-500/70"
              />
            </div>
          ) : null}
        </div>

        {error ? (
          <p role="alert" className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-[11px] text-risk">
            {error}
          </p>
        ) : null}
        {success ? (
          <p role="status" className="rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-[11px] text-ok">
            {success}
          </p>
        ) : null}

        <button
          type="submit"
          disabled={submitting}
          className="rounded-lg border border-signal/40 bg-signal/10 px-3 py-1.5 text-xs font-medium text-signal transition hover:bg-signal/15 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? "正在上传…" : submitLabel}
        </button>
      </form>
    </section>
  );
}

function DocumentCard({ document }: { document: Document }) {
  const parseMeta = PARSE_STATUS_META[document.parse_status];
  return (
    <article
      data-testid={`document-${document.id}`}
      className="rounded-lg border border-line/80 bg-abyss-950/40 px-3 py-2.5"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="break-all text-xs font-medium text-mist-100" title={document.file_name}>
            {document.file_name}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-mist-500">
            <span className="font-mono">{document.id}</span>
            <span aria-hidden="true">·</span>
            <span>{document.page_count ? `${document.page_count} 页` : "页数未知"}</span>
            <span aria-hidden="true">·</span>
            <span>{formatBytes(document.size_bytes)}</span>
            {document.material_type ? (
              <>
                <span aria-hidden="true">·</span>
                <span>{MATERIAL_TYPE_LABELS[document.material_type]}</span>
              </>
            ) : null}
          </div>
        </div>
        <ParseStatusBadge status={document.parse_status} />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <DataOriginBadge origin={document.data_origin} />
        <span
          className={`rounded border px-1.5 py-0.5 text-[10px] ${
            document.external_processing_allowed
              ? "border-warn/30 bg-warn/5 text-warn"
              : "border-line bg-abyss-900 text-mist-500"
          }`}
          title={
            document.external_processing_allowed
              ? document.external_processing_note ?? "已授权外部处理"
              : "默认禁止外发，不进入远程 MinerU / LLM"
          }
        >
          {document.external_processing_allowed ? "允许外发" : "禁止外发"}
        </span>
        <span className="text-[10px] text-mist-500">{parseMeta.hint}</span>
      </div>
      {document.external_processing_allowed && document.external_processing_note ? (
        <p className="mt-1 text-[10px] text-warn/90">
          外发说明：{document.external_processing_note}
        </p>
      ) : null}
      <p className="mt-1 font-mono text-[10px] text-mist-500">
        created_at: {formatTimestamp(document.created_at)}
      </p>
    </article>
  );
}

export function DocumentPanel({
  documents,
  mode,
  onUpload,
  onRefresh,
}: {
  documents: Document[];
  mode: "api" | "demo";
  onUpload?: (file: File, metadata: DocumentUploadMetadata) => Promise<void>;
  onRefresh?: () => Promise<void>;
}) {
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const tenderDocuments = documents.filter((document) => document.document_role === "tender");
  const enterpriseDocuments = documents.filter(
    (document) => document.document_role === "enterprise_material",
  );

  const handleRefresh = async () => {
    if (!onRefresh || refreshing) return;
    setRefreshing(true);
    setRefreshError(null);
    try {
      await onRefresh();
    } catch (error) {
      setRefreshError(`${errorCode(error)}: ${errorMessage(error)}`);
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-mist-100">文件与解析状态</h2>
        <div className="flex flex-wrap items-center gap-2 text-[11px] text-mist-500">
          <span>
            共 {documents.length} 份 · {tenderDocuments.length} 份招标文件 /{" "}
            {enterpriseDocuments.length} 份企业材料
          </span>
          {mode === "api" && onRefresh ? (
            <button
              type="button"
              onClick={handleRefresh}
              disabled={refreshing}
              className="rounded-lg border border-line bg-abyss-850 px-2.5 py-1 text-[11px] text-mist-300 transition hover:border-signal/40 hover:text-signal disabled:opacity-50"
            >
              {refreshing ? "刷新中…" : "刷新文档状态"}
            </button>
          ) : null}
        </div>
      </div>

      {refreshError ? (
        <p role="alert" className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-[11px] text-risk">
          刷新文档失败：{refreshError}
        </p>
      ) : null}

      {mode === "demo" ? (
        <p
          role="note"
          className="rounded-lg border border-warn/25 bg-warn/5 px-3 py-2 text-[11px] leading-relaxed text-mist-300"
        >
          Fixture 演示模式为只读：文件、解析状态与数据来源来自 P1-00 契约示例，不提供上传或解析操作。
        </p>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <UploadCard
            role="tender"
            title="上传招标文件"
            fileLabel="选择招标 PDF"
            submitLabel="上传招标文件"
            onUpload={onUpload ?? (async () => undefined)}
          />
          <UploadCard
            role="enterprise_material"
            title="上传企业材料"
            fileLabel="选择企业材料 PDF"
            submitLabel="上传企业材料"
            onUpload={onUpload ?? (async () => undefined)}
          />
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,0.8fr)_minmax(0,2fr)]">
        <div>
          <div className="mb-2 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
            招标文件
          </div>
          <div className="grid gap-2">
            {tenderDocuments.length === 0 ? (
              <p className="rounded-lg border border-dashed border-line bg-abyss-950/30 px-3 py-3 text-[11px] text-mist-500">
                尚未上传招标文件。
              </p>
            ) : (
              tenderDocuments.map((document) => (
                <DocumentCard key={document.id} document={document} />
              ))
            )}
          </div>
        </div>
        <div>
          <div className="mb-2 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
            企业材料
          </div>
          <div className="grid gap-2 md:grid-cols-2 2xl:grid-cols-3">
            {enterpriseDocuments.length === 0 ? (
              <p className="rounded-lg border border-dashed border-line bg-abyss-950/30 px-3 py-3 text-[11px] text-mist-500 md:col-span-2 2xl:col-span-3">
                尚未上传企业材料。
              </p>
            ) : (
              enterpriseDocuments.map((document) => (
                <DocumentCard key={document.id} document={document} />
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
