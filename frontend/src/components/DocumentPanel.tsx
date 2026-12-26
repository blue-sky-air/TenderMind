"use client";

import { useRef, useState } from "react";
import type { DragEvent, FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileText,
  Loader2,
  RefreshCw,
  Trash2,
  UploadCloud,
  X,
  XCircle,
} from "lucide-react";
import type {
  Document,
  DocumentUploadMetadata,
  DataOrigin,
  ExternalTarget,
  ExternalTargets,
  MaterialType,
} from "@/lib/types";
import { ApiError, errorCode, errorMessage } from "@/lib/api";
import {
  DATA_ORIGIN_META,
  EXTERNAL_TARGET_LABELS,
  MATERIAL_TYPE_LABELS,
  PARSE_STATUS_META,
} from "@/lib/labels";
import { formatBytes, formatTimestamp } from "@/lib/viewModel";
import { cn } from "@/lib/cn";
import { DataOriginBadge, ParseStatusBadge } from "./badges";
import { PdfPreviewDialog } from "./PdfPreviewDialog";
import { Button } from "./ui/Button";
import { Checkbox } from "./ui/Checkbox";
import { Input, Label } from "./ui/Field";
import { Modal } from "./ui/Dialog";
import { Select } from "./ui/Select";

interface UploadCardProps {
  role: "tender" | "enterprise_material";
  title: string;
  submitLabel: string;
  onUpload: (file: File, metadata: DocumentUploadMetadata) => Promise<void>;
}

const DATA_ORIGIN_OPTIONS: DataOrigin[] = ["user_upload", "synthetic", "public_real"];
const MATERIAL_TYPE_OPTIONS = Object.keys(MATERIAL_TYPE_LABELS) as MaterialType[];

interface QueueEntry {
  key: string;
  name: string;
  status: "pending" | "uploading" | "success" | "error";
  message?: string;
}

function fileKey(file: File): string {
  return `${file.name}-${file.size}-${file.lastModified}`;
}

function UploadCard({ role, title, submitLabel, onUpload }: UploadCardProps) {
  const inputId = `upload-file-${role}`;
  const originId = `upload-origin-${role}`;
  const allowedId = `upload-allowed-${role}`;
  const noteId = `upload-note-${role}`;
  const materialId = `upload-material-${role}`;
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [dataOrigin, setDataOrigin] = useState<DataOrigin>("user_upload");
  const [externalAllowed, setExternalAllowed] = useState(false);
  const [externalTargets, setExternalTargets] = useState<ExternalTargets>({
    mineru: true,
    llm: true,
    embedding: true,
    reranker: true,
  });
  const [externalNote, setExternalNote] = useState("");
  const [materialType, setMaterialType] = useState<MaterialType | "auto">("auto");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [queue, setQueue] = useState<QueueEntry[]>([]);

  const addFiles = (incoming: File[]) => {
    if (incoming.length === 0) return;
    setError(null);
    const pdfFiles = incoming.filter((item) => item.name.toLowerCase().endsWith(".pdf"));
    const rejectedCount = incoming.length - pdfFiles.length;
    if (pdfFiles.length === 0) {
      setError("仅支持 PDF 文件；DOCX/XLSX 解析暂不支持。");
      return;
    }
    if (rejectedCount > 0) {
      setError(`已忽略 ${rejectedCount} 个非 PDF 文件；仅支持 PDF 文件。`);
    }
    setFiles((current) => {
      const seen = new Set(current.map(fileKey));
      const next = [...current];
      for (const item of pdfFiles) {
        const key = fileKey(item);
        if (!seen.has(key)) {
          seen.add(key);
          next.push(item);
        }
      }
      return next;
    });
  };

  const removeFile = (target: File) => {
    const key = fileKey(target);
    setFiles((current) => current.filter((item) => fileKey(item) !== key));
  };

  const handleDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault();
    setDragging(false);
    if (submitting) return;
    addFiles(Array.from(event.dataTransfer.files ?? []));
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    if (files.length === 0) {
      setError("请先选择 PDF 文件。");
      return;
    }
    if (files.some((item) => !item.name.toLowerCase().endsWith(".pdf"))) {
      setError("仅支持 PDF 文件；DOCX/XLSX 解析暂不支持。");
      return;
    }
    if (externalAllowed && externalNote.trim().length === 0) {
      setError("允许外部处理时必须填写外发许可说明。");
      return;
    }
    if (
      externalAllowed &&
      !externalTargets.mineru &&
      !externalTargets.llm &&
      !externalTargets.embedding &&
      !externalTargets.reranker
    ) {
      setError("至少选择一个允许的外发目标，或关闭外部处理开关。");
      return;
    }

    const metadata: DocumentUploadMetadata = {
      data_origin: dataOrigin,
      external_processing_allowed: externalAllowed,
      external_processing_note: externalNote.trim().length > 0 ? externalNote.trim() : null,
      external_targets: externalAllowed ? externalTargets : undefined,
      document_role: role,
      material_type:
        role === "enterprise_material" && materialType !== "auto" ? materialType : null,
      material_type_auto: role === "enterprise_material" && materialType === "auto",
    };

    const entries: QueueEntry[] = files.map((item) => ({
      key: fileKey(item),
      name: item.name,
      status: "pending",
    }));
    setQueue(entries);
    setSubmitting(true);
    const succeeded: string[] = [];
    for (const item of files) {
      const key = fileKey(item);
      setQueue((current) =>
        current.map((entry) =>
          entry.key === key ? { ...entry, status: "uploading", message: undefined } : entry,
        ),
      );
      try {
        await onUpload(item, metadata);
        succeeded.push(key);
        setQueue((current) =>
          current.map((entry) =>
            entry.key === key
              ? { ...entry, status: "success", message: `已上传：${item.name}` }
              : entry,
          ),
        );
      } catch (uploadError) {
        setQueue((current) =>
          current.map((entry) =>
            entry.key === key
              ? {
                  ...entry,
                  status: "error",
                  message: `${errorCode(uploadError)}: ${errorMessage(uploadError)}`,
                }
              : entry,
          ),
        );
      }
    }
    setFiles((current) => current.filter((item) => !succeeded.includes(fileKey(item))));
    if (succeeded.length > 0) {
      setExternalAllowed(false);
      setExternalNote("");
      if (fileInputRef.current && succeeded.length === entries.length) {
        fileInputRef.current.value = "";
      }
    }
    setSubmitting(false);
  };

  return (
    <section
      aria-labelledby={`${role}-upload-heading`}
      className="rounded-2xl border border-line bg-canvas/45 p-4"
    >
      <h3 id={`${role}-upload-heading`} className="flex items-center gap-2 text-sm font-semibold text-ink">
        <UploadCloud className="size-4 text-accent-strong" aria-hidden="true" />
        {title}
      </h3>
      <form onSubmit={handleSubmit} className="mt-3 space-y-3">
        <label
          htmlFor={inputId}
          onDragOver={(event) => {
            event.preventDefault();
            if (!submitting) setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={cn(
            "flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-4 py-5 text-center transition-colors",
            dragging
              ? "border-accent bg-accent/10"
              : "border-line-strong bg-surface/50 hover:border-accent/50 hover:bg-accent/[0.04]",
            submitting && "pointer-events-none opacity-60",
          )}
        >
          <span className="grid size-9 place-items-center rounded-full border border-line-strong bg-elevated text-ink-muted">
            <UploadCloud className="size-4" aria-hidden="true" />
          </span>
          <span className="mt-2 text-sm font-medium text-ink">
            选择 {role === "tender" ? "招标 PDF" : "企业材料 PDF"} 或拖拽到此处
          </span>
          <span className="mt-1 text-xs text-ink-faint">支持批量选择，仅限 PDF 文件</span>
          <input
            ref={fileInputRef}
            id={inputId}
            type="file"
            accept="application/pdf,.pdf"
            multiple
            aria-label={role === "tender" ? "选择招标 PDF" : "选择企业材料 PDF"}
            onChange={(event) => {
              addFiles(Array.from(event.target.files ?? []));
              if (fileInputRef.current) fileInputRef.current.value = "";
            }}
            className="sr-only"
          />
        </label>

        {files.length > 0 ? (
          <ul className="space-y-1.5" aria-label="待上传文件">
            {files.map((item) => (
              <li
                key={fileKey(item)}
                className="flex items-center gap-2 rounded-lg border border-line bg-surface px-2.5 py-2 text-xs text-ink"
              >
                <FileText className="size-3.5 shrink-0 text-accent-strong" aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate" title={item.name}>
                  {item.name}
                </span>
                <span className="shrink-0 text-ink-faint">{formatBytes(item.size)}</span>
                <button
                  type="button"
                  onClick={() => removeFile(item)}
                  disabled={submitting}
                  aria-label={`移除 ${item.name}`}
                  className="rounded p-0.5 text-ink-faint transition-colors hover:bg-elevated hover:text-ink disabled:opacity-50"
                >
                  <X className="size-3.5" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        ) : null}

        {role === "enterprise_material" ? (
          <div>
            <Label htmlFor={materialId}>材料类型</Label>
            <Select
              id={materialId}
              value={materialType}
              onValueChange={(value) => setMaterialType(value as MaterialType | "auto")}
              options={[
                { value: "auto", label: "自动识别（推荐，批量上传）" },
                ...MATERIAL_TYPE_OPTIONS.map((type) => ({
                  value: type,
                  label: MATERIAL_TYPE_LABELS[type],
                })),
              ]}
              className="mt-1.5"
            />
            {materialType === "auto" ? (
              <p className="mt-1.5 text-xs leading-relaxed text-ink-faint">
                按文件文本内容自动判断类型；识别不出的归为「其他」并在列表中提醒，可手动修改。
                扫描件无文本层时无法识别，请上传后核对。
              </p>
            ) : null}
          </div>
        ) : null}

        <div>
          <Label htmlFor={originId}>数据来源</Label>
          <Select
            id={originId}
            value={dataOrigin}
            onValueChange={(value) => setDataOrigin(value as DataOrigin)}
            options={DATA_ORIGIN_OPTIONS.map((origin) => ({
              value: origin,
              label: DATA_ORIGIN_META[origin].label,
            }))}
            className="mt-1.5"
          />
          <p className="mt-1.5 text-xs leading-relaxed text-ink-faint">
            {DATA_ORIGIN_META[dataOrigin].hint}
          </p>
        </div>

        <div className="rounded-xl border border-line bg-surface/60 px-3 py-3">
          <Checkbox
            id={allowedId}
            checked={externalAllowed}
            onCheckedChange={(checked) => {
              setExternalAllowed(checked);
              if (checked) {
                setExternalTargets({
                  mineru: true,
                  llm: true,
                  embedding: true,
                  reranker: true,
                });
              }
            }}
            disabled={submitting}
            label="允许外部处理（远程 MinerU / LLM / Embedding / Reranker）"
            description="默认禁止外发；开启后四类目标默认允许，可逐项关闭。即使配置了 API Key，未显式授权也不会进入远程处理。"
          />
          {externalAllowed ? (
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              {(Object.keys(EXTERNAL_TARGET_LABELS) as ExternalTarget[]).map((target) => (
                <Checkbox
                  key={target}
                  id={`${allowedId}-${target}`}
                  checked={externalTargets[target]}
                  onCheckedChange={(checked) =>
                    setExternalTargets((current) => ({ ...current, [target]: checked }))
                  }
                  disabled={submitting}
                  label={EXTERNAL_TARGET_LABELS[target]}
                />
              ))}
            </div>
          ) : null}
          {externalAllowed ? (
            <div className="mt-3">
              <Label htmlFor={noteId} className="text-warn">
                外发许可说明（必填）
              </Label>
              <Input
                id={noteId}
                type="text"
                value={externalNote}
                onChange={(event) => setExternalNote(event.target.value)}
                placeholder="填写授权依据或限制说明"
                className="mt-1.5 border-warn/35"
              />
            </div>
          ) : null}
        </div>

        {error ? (
          <p
            role="alert"
            className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
          >
            {error}
          </p>
        ) : null}

        {queue.length > 0 ? (
          <ul className="space-y-1.5" aria-live="polite">
            {queue.map((entry) => (
              <li
                key={entry.key}
                className={cn(
                  "flex items-center gap-2 rounded-lg border px-2.5 py-2 text-xs",
                  entry.status === "success"
                    ? "border-ok/30 bg-ok/10 text-ok"
                    : entry.status === "error"
                      ? "border-risk/35 bg-risk/10 text-risk"
                      : "border-line bg-surface text-ink-muted",
                )}
              >
                {entry.status === "success" ? (
                  <CheckCircle2 className="size-3.5 shrink-0" aria-hidden="true" />
                ) : entry.status === "error" ? (
                  <XCircle className="size-3.5 shrink-0" aria-hidden="true" />
                ) : entry.status === "uploading" ? (
                  <Loader2 className="size-3.5 shrink-0 animate-spin" aria-hidden="true" />
                ) : (
                  <FileText className="size-3.5 shrink-0" aria-hidden="true" />
                )}
                <span className="min-w-0 flex-1 truncate">
                  {entry.status === "success"
                    ? entry.message
                    : entry.status === "error"
                      ? `${entry.name}：${entry.message}`
                      : entry.status === "uploading"
                        ? `正在上传 ${entry.name}…`
                        : `${entry.name} 等待上传`}
                </span>
              </li>
            ))}
          </ul>
        ) : null}

        <Button
          type="submit"
          variant="primary"
          size="sm"
          loading={submitting}
          disabled={submitting}
          className="w-full sm:w-auto"
        >
          {submitting ? "正在上传…" : files.length > 1 ? `${submitLabel}（${files.length}）` : submitLabel}
        </Button>
      </form>
    </section>
  );
}

function DocumentCard({
  document,
  mode,
  onPreview,
  onRequestDelete,
  onUpdateMaterialType,
}: {
  document: Document;
  mode: "api" | "demo";
  onPreview?: (document: Document) => void;
  onRequestDelete?: (document: Document) => void;
  onUpdateMaterialType?: (document: Document, materialType: MaterialType) => Promise<void>;
}) {
  const parseMeta = PARSE_STATUS_META[document.parse_status];
  const [changingType, setChangingType] = useState(false);
  const [typeChangeError, setTypeChangeError] = useState<string | null>(null);
  const classification = document.classification_status;
  const confidencePct =
    document.material_type_confidence != null
      ? Math.round(document.material_type_confidence * 100)
      : null;
  const handleTypeChange = async (value: string) => {
    if (!onUpdateMaterialType || document.material_type === value) return;
    setChangingType(true);
    setTypeChangeError(null);
    try {
      await onUpdateMaterialType(document, value as MaterialType);
    } catch (error) {
      setTypeChangeError(errorMessage(error));
    } finally {
      setChangingType(false);
    }
  };
  return (
    <article
      data-testid={`document-${document.id}`}
      className="rounded-xl border border-line bg-canvas/45 px-3.5 py-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2.5">
          <span
            className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg border border-line-strong bg-elevated text-ink-muted"
            aria-hidden="true"
          >
            <FileText className="size-4" />
          </span>
          <div className="min-w-0">
            <div
              className="break-all text-sm font-medium text-ink"
              title={document.file_name}
            >
              {document.file_name}
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-faint">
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
        </div>
        <ParseStatusBadge status={document.parse_status} />
      </div>
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        <DataOriginBadge origin={document.data_origin} />
        <span
          className={`rounded-md border px-1.5 py-0.5 text-xs ${
            document.external_processing_allowed
              ? "border-warn/30 bg-warn/5 text-warn"
              : "border-line bg-surface text-ink-faint"
          }`}
          title={
            document.external_processing_allowed
              ? document.external_processing_note ?? "已授权外部处理"
              : "默认禁止外发，不进入远程 MinerU / LLM"
          }
        >
          {document.external_processing_allowed ? "允许外发" : "禁止外发"}
        </span>
        <span className="text-xs text-ink-faint">{parseMeta.hint}</span>
      </div>
      {document.external_processing_allowed && document.external_processing_note ? (
        <p className="mt-1.5 text-xs text-warn/90">
          外发说明：{document.external_processing_note}
        </p>
      ) : null}
      {classification ? (
        <div
          className={cn(
            "mt-2 rounded-lg border px-2.5 py-2 text-xs leading-relaxed",
            classification === "auto_detected"
              ? "border-line bg-surface/60 text-ink-muted"
              : "border-warn/35 bg-warn/[0.06] text-warn",
          )}
        >
          {classification === "auto_unknown" ? (
            <span>未识别到材料类型，已归为「其他」，请在下方手动确认类型。</span>
          ) : classification === "auto_uncertain" ? (
            <span>
              自动识别置信度较低
              {confidencePct != null ? `（${confidencePct}%）` : ""}，暂定为「
              {document.material_type ? MATERIAL_TYPE_LABELS[document.material_type] : "其他"}
              」，请核对是否正确。
            </span>
          ) : (
            <span>
              自动识别为「
              {document.material_type ? MATERIAL_TYPE_LABELS[document.material_type] : "其他"}」
              {confidencePct != null ? `（置信度 ${confidencePct}%）` : ""}。
            </span>
          )}
          {document.classification_signals && document.classification_signals.length > 0 ? (
            <span className="mt-0.5 block text-ink-faint">
              依据：{document.classification_signals.join("、")}
            </span>
          ) : null}
        </div>
      ) : null}
      {mode === "api" &&
      document.document_role === "enterprise_material" &&
      onUpdateMaterialType ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Label htmlFor={`material-type-${document.id}`} className="text-xs">
            材料类型
          </Label>
          <Select
            id={`material-type-${document.id}`}
            value={document.material_type ?? "other"}
            onValueChange={(value) => void handleTypeChange(value)}
            disabled={changingType}
            options={MATERIAL_TYPE_OPTIONS.map((type) => ({
              value: type,
              label: MATERIAL_TYPE_LABELS[type],
            }))}
            className="w-36"
          />
          {changingType ? (
            <span className="text-xs text-ink-faint">保存中…</span>
          ) : (
            <span className="text-xs text-ink-faint">选错可直接改，分析开始后不能改</span>
          )}
          {typeChangeError ? (
            <span role="alert" className="text-xs text-risk">
              {typeChangeError}
            </span>
          ) : null}
        </div>
      ) : null}
      <p className="mt-2 text-xs text-ink-faint">
        上传于 {formatTimestamp(document.created_at)}
      </p>
      {mode === "api" ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-line/70 pt-2.5">
          {onPreview ? (
            <Button
              variant="secondary"
              size="sm"
              className="h-7 px-2.5 text-xs"
              onClick={() => onPreview(document)}
            >
              <Eye className="size-3.5" aria-hidden="true" />
              预览原文
            </Button>
          ) : null}
          {onRequestDelete ? (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs text-risk hover:bg-risk/10 hover:text-risk"
              aria-label={`删除文档 ${document.file_name}`}
              onClick={() => onRequestDelete(document)}
            >
              <Trash2 className="size-3.5" aria-hidden="true" />
              删除
            </Button>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

export function DocumentPanel({
  documents,
  mode,
  onUpload,
  onRefresh,
  onDelete,
  onUpdateMaterialType,
}: {
  documents: Document[];
  mode: "api" | "demo";
  onUpload?: (file: File, metadata: DocumentUploadMetadata) => Promise<void>;
  onRefresh?: () => Promise<void>;
  onDelete?: (documentId: string, cascade: boolean) => Promise<void>;
  onUpdateMaterialType?: (documentId: string, materialType: MaterialType) => Promise<void>;
}) {
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [previewTarget, setPreviewTarget] = useState<{
    documentId: string;
    fileName: string;
    page: number;
  } | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Document | null>(null);
  const [deletePhase, setDeletePhase] = useState<"confirm" | "cascade">("confirm");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const openDeleteDialog = (document: Document) => {
    setDeleteTarget(document);
    setDeletePhase("confirm");
    setDeleteError(null);
  };

  const closeDeleteDialog = () => {
    if (deleting) return;
    setDeleteTarget(null);
    setDeleteError(null);
    setDeletePhase("confirm");
  };

  const handleConfirmDelete = async (cascade: boolean) => {
    if (!deleteTarget || !onDelete || deleting) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await onDelete(deleteTarget.id, cascade);
      setDeleteTarget(null);
      setDeletePhase("confirm");
    } catch (error) {
      if (!cascade && error instanceof ApiError && error.code === "document_in_use") {
        setDeletePhase("cascade");
      } else {
        setDeleteError(errorMessage(error));
      }
    } finally {
      setDeleting(false);
    }
  };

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
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-semibold text-ink">文件与解析状态</h2>
          <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
            共 {documents.length} 份
          </span>
        </div>
        {mode === "api" && onRefresh ? (
          <Button variant="secondary" size="sm" onClick={handleRefresh} disabled={refreshing}>
            <RefreshCw
              className={cn("size-3.5", refreshing && "animate-spin")}
              aria-hidden="true"
            />
            {refreshing ? "刷新中…" : "刷新文档状态"}
          </Button>
        ) : null}
      </div>

      {refreshError ? (
        <p
          role="alert"
          className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
        >
          刷新文档失败：{refreshError}
        </p>
      ) : null}

      {mode === "demo" ? (
        <p
          role="note"
          className="rounded-xl border border-warn/25 bg-warn/[0.05] px-3.5 py-2.5 text-xs leading-relaxed text-ink-muted"
        >
          演示模式为只读：文件、解析状态与数据来源来自共享契约示例，不提供上传或解析操作。
        </p>
      ) : (
        <div className="grid gap-4">
          <UploadCard
            role="tender"
            title="上传招标文件"
            submitLabel="上传招标文件"
            onUpload={onUpload ?? (async () => undefined)}
          />
          <UploadCard
            role="enterprise_material"
            title="上传企业材料"
            submitLabel="上传企业材料"
            onUpload={onUpload ?? (async () => undefined)}
          />
        </div>
      )}

      <div className="space-y-4">
        <div>
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink-muted">
            招标文件
            <span className="text-ink-faint">{tenderDocuments.length} 份</span>
          </div>
          <div className="grid gap-2">
            {tenderDocuments.length === 0 ? (
              <p className="rounded-xl border border-dashed border-line-strong bg-canvas/35 px-3 py-3 text-xs text-ink-faint">
                尚未上传招标文件。
              </p>
            ) : (
              tenderDocuments.map((document) => (
                <DocumentCard
                  key={document.id}
                  document={document}
                  mode={mode}
                  onPreview={
                    mode === "api"
                      ? (item) =>
                          setPreviewTarget({
                            documentId: item.id,
                            fileName: item.file_name,
                            page: 1,
                          })
                      : undefined
                  }
                  onRequestDelete={
                    mode === "api" && onDelete ? openDeleteDialog : undefined
                  }
                />
              ))
            )}
          </div>
        </div>
        <div>
          <div className="mb-2 flex items-center gap-2 text-xs font-medium text-ink-muted">
            企业材料
            <span className="text-ink-faint">{enterpriseDocuments.length} 份</span>
          </div>
          <div className="grid gap-2">
            {enterpriseDocuments.length === 0 ? (
              <p className="rounded-xl border border-dashed border-line-strong bg-canvas/35 px-3 py-3 text-xs text-ink-faint">
                尚未上传企业材料。
              </p>
            ) : (
              enterpriseDocuments.map((document) => (
                <DocumentCard
                  key={document.id}
                  document={document}
                  mode={mode}
                  onPreview={
                    mode === "api"
                      ? (item) =>
                          setPreviewTarget({
                            documentId: item.id,
                            fileName: item.file_name,
                            page: 1,
                          })
                      : undefined
                  }
                  onRequestDelete={
                    mode === "api" && onDelete ? openDeleteDialog : undefined
                  }
                  onUpdateMaterialType={
                    mode === "api" && onUpdateMaterialType
                      ? (item, materialType) => onUpdateMaterialType(item.id, materialType)
                      : undefined
                  }
                />
              ))
            )}
          </div>
        </div>
      </div>

      {previewTarget ? (
        <PdfPreviewDialog
          open
          onOpenChange={(open) => {
            if (!open) setPreviewTarget(null);
          }}
          documentId={previewTarget.documentId}
          fileName={previewTarget.fileName}
          page={previewTarget.page}
        />
      ) : null}

      <Modal
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) closeDeleteDialog();
        }}
        title={deletePhase === "cascade" ? "该文档已被分析结果引用" : "删除文档？"}
        description={
          deletePhase === "cascade"
            ? undefined
            : "删除后无法恢复；若文档已被分析结果引用，系统会继续提示确认。"
        }
        testId="delete-document-dialog"
        size="md"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              disabled={deleting}
              onClick={closeDeleteDialog}
            >
              取消
            </Button>
            {deletePhase === "confirm" ? (
              <Button
                variant="danger"
                size="sm"
                loading={deleting}
                onClick={() => handleConfirmDelete(false)}
              >
                确认删除
              </Button>
            ) : (
              <Button
                variant="danger"
                size="sm"
                loading={deleting}
                onClick={() => handleConfirmDelete(true)}
              >
                删除文档并清空分析结果
              </Button>
            )}
          </>
        }
      >
        {deleteTarget ? (
          <div className="space-y-3 text-sm leading-relaxed text-ink-muted">
            <div className="flex items-start gap-2.5 rounded-xl border border-line bg-canvas/50 px-3.5 py-3">
              <FileText className="mt-0.5 size-4 shrink-0 text-ink-faint" aria-hidden="true" />
              <div className="min-w-0">
                <div className="break-all font-medium text-ink">{deleteTarget.file_name}</div>
                <div className="mt-1 text-xs text-ink-faint">
                  {PARSE_STATUS_META[deleteTarget.parse_status].label} ·{" "}
                  {deleteTarget.page_count ? `${deleteTarget.page_count} 页` : "页数未知"}
                </div>
              </div>
            </div>
            {deletePhase === "cascade" ? (
              <div className="rounded-xl border border-warn/35 bg-warn/[0.06] px-3.5 py-3 text-xs text-ink-muted">
                <div className="flex items-center gap-1.5 font-medium text-warn">
                  <AlertTriangle className="size-4" aria-hidden="true" />
                  删除将同时清空本项目的全部分析结果，且不可恢复
                </div>
                <ul className="mt-2 list-disc space-y-1 pl-4">
                  <li>全部要求、匹配、风险与待办</li>
                  <li>全部人工复核结果、任务进度与风险处理状态</li>
                  <li>当前分析任务记录（需重新上传文档后再次启动分析）</li>
                </ul>
              </div>
            ) : null}
            {deleteError ? (
              <p
                role="alert"
                className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
              >
                删除失败：{deleteError}
              </p>
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
