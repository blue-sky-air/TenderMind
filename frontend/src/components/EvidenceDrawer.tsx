"use client";

import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  AlertTriangle,
  BookOpen,
  ChevronRight,
  ListTodo,
  Scale,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import type {
  Document,
  MatchReviewRequest,
  ReviewStatus,
  Risk,
  RiskStatus,
  RiskStatusUpdateRequest,
} from "@/lib/types";
import type { RequirementRow } from "@/lib/viewModel";
import { errorMessage } from "@/lib/api";
import {
  CATEGORY_META,
  REVIEW_META,
  TASK_STATUS_LABELS,
  riskStatusOf,
  riskTypeLabel,
  ruleTypeLabel,
} from "@/lib/labels";
import { formatTimestamp } from "@/lib/viewModel";
import { cn } from "@/lib/cn";
import {
  ReviewBadge,
  RiskBadge,
  RiskStatusBadge,
  RuleBadge,
  StatusBadge,
  TaskPriorityBadge,
} from "./badges";
import { EvidenceSourceCard, ProviderBadge } from "./EvidenceSourceCard";
import { PdfPreviewDialog } from "./PdfPreviewDialog";
import { dialogCloseButtonClass, dialogOverlayClass } from "./ui/Dialog";
import { Button } from "./ui/Button";
import { Textarea } from "./ui/Field";

const NAV_ITEMS = [
  { id: "drawer-section-requirement", index: "01", label: "原文" },
  { id: "drawer-section-evidence", index: "02", label: "证据" },
  { id: "drawer-section-rules", index: "03", label: "规则" },
  { id: "drawer-section-explanation", index: "04", label: "说明" },
  { id: "drawer-section-risks", index: "05", label: "风险待办" },
  { id: "drawer-section-review", index: "06", label: "复核" },
];

function SectionHeading({
  index,
  id,
  title,
  icon,
  meta,
}: {
  index: string;
  id: string;
  title: string;
  icon: ReactNode;
  meta?: ReactNode;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      <span className="inline-flex items-center gap-2">
        <span className="grid size-7 place-items-center rounded-lg border border-accent/25 bg-accent/10 text-accent-strong">
          {icon}
        </span>
        <span className="font-mono text-xs font-semibold text-accent-strong">{index}</span>
      </span>
      <h3 id={id} className="text-sm font-semibold text-ink">
        {title}
      </h3>
      {meta}
    </div>
  );
}

function DrawerRiskItem({
  risk,
  onUpdateRisk,
}: {
  risk: Risk;
  onUpdateRisk?: (riskId: string, request: RiskStatusUpdateRequest) => Promise<void>;
}) {
  const status = riskStatusOf(risk);
  const [noteDraft, setNoteDraft] = useState(risk.status_note ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setNoteDraft(risk.status_note ?? "");
    setError(null);
  }, [risk.id, risk.status_note, risk.status]);

  const handleUpdate = async (nextStatus: RiskStatus) => {
    if (!onUpdateRisk || saving) return;
    setSaving(true);
    setError(null);
    try {
      const trimmed = noteDraft.trim();
      await onUpdateRisk(risk.id, {
        status: nextStatus,
        status_note: nextStatus === "open" ? null : trimmed.length > 0 ? trimmed : null,
      });
    } catch (updateError) {
      setError(errorMessage(updateError));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      data-testid={`drawer-risk-${risk.id}`}
      className={cn(
        "rounded-xl border border-line bg-canvas/45 px-4 py-3.5",
        status === "dismissed" && "opacity-75",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <RiskBadge severity={risk.severity} />
        <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
          {riskTypeLabel(risk.risk_type)}
        </span>
        <RiskStatusBadge status={status} />
        {risk.requires_human_review ? (
          <span className="text-xs text-warn">需人工复核</span>
        ) : null}
      </div>
      <p className="mt-2 text-sm leading-relaxed text-ink">{risk.description}</p>
      <p className="mt-1.5 text-xs leading-relaxed text-ink-faint">建议：{risk.suggestion}</p>
      {risk.status_note ? (
        <p className="mt-2 rounded-lg border border-line bg-surface/70 px-2.5 py-2 text-xs leading-relaxed text-ink-muted">
          处理备注：{risk.status_note}
        </p>
      ) : null}
      {onUpdateRisk ? (
        <div className="mt-3 border-t border-line/70 pt-3">
          <label
            htmlFor={`drawer-risk-note-${risk.id}`}
            className="block text-xs font-medium text-ink-muted"
          >
            风险处理备注（可选）
          </label>
          <Textarea
            id={`drawer-risk-note-${risk.id}`}
            value={noteDraft}
            onChange={(event) => setNoteDraft(event.target.value)}
            disabled={saving}
            rows={2}
            placeholder="记录确认或忽略该风险的依据"
            className="mt-1.5"
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {status !== "acknowledged" ? (
              <Button
                variant="secondary"
                size="sm"
                disabled={saving}
                onClick={() => handleUpdate("acknowledged")}
                className="hover:border-warn/40 hover:text-warn"
              >
                确认风险
              </Button>
            ) : null}
            {status !== "dismissed" ? (
              <Button
                variant="ghost"
                size="sm"
                disabled={saving}
                onClick={() => handleUpdate("dismissed")}
              >
                忽略
              </Button>
            ) : null}
            {status !== "open" ? (
              <Button
                variant="ghost"
                size="sm"
                disabled={saving}
                onClick={() => handleUpdate("open")}
              >
                恢复待处理
              </Button>
            ) : null}
            {saving ? (
              <span role="status" className="text-xs text-ink-faint">
                正在保存风险状态…
              </span>
            ) : null}
          </div>
          {error ? (
            <p role="alert" className="mt-2 text-xs text-risk">
              风险状态更新失败：{error}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function TechnicalDetails({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <details className="group rounded-xl border border-line bg-canvas/45">
      <summary className="flex cursor-pointer items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-faint transition-colors hover:text-ink-muted">
        <ChevronRight
          className="size-3.5 transition-transform group-open:rotate-90"
          aria-hidden="true"
        />
        {label}
      </summary>
      <div className="border-t border-line px-3 py-2.5 text-xs leading-relaxed text-ink-faint">
        {children}
      </div>
    </details>
  );
}

export function EvidenceDrawer({
  row,
  documentMap,
  mode,
  printedPageLookup,
  onSubmitReview,
  onUpdateRisk,
  onClose,
}: {
  row: RequirementRow;
  documentMap: Map<string, Document>;
  mode: "api" | "demo";
  printedPageLookup: (documentId: string, pageNumber: number) => number | null;
  onSubmitReview: (request: MatchReviewRequest) => Promise<void>;
  onUpdateRisk?: (riskId: string, request: RiskStatusUpdateRequest) => Promise<void>;
  onClose: () => void;
}) {
  const { requirement, match, risks, tasks } = row;
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  const [noteDraft, setNoteDraft] = useState(match?.review_note ?? "");
  const [preview, setPreview] = useState<{
    documentId: string;
    fileName: string;
    page: number;
  } | null>(null);
  const [saving, setSaving] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    setNoteDraft(match?.review_note ?? "");
  }, [match?.id, match?.review_note]);

  useEffect(() => {
    setSavedNotice(null);
    setReviewError(null);
  }, [requirement.id]);

  useEffect(() => {
    const previousActive = document.activeElement as HTMLElement | null;
    return () => {
      previousActive?.focus?.();
    };
  }, []);

  const requirementDocument = documentMap.get(requirement.source.document_id);
  const categoryLabel = CATEGORY_META[requirement.category].label;
  const requiresReview = match?.requires_human_review ?? true;
  const reviewStatus = match?.review_status ?? "unreviewed";
  const handlePreview =
    mode === "api"
      ? (documentId: string, pageNumber: number) => {
          const document = documentMap.get(documentId);
          setPreview({
            documentId,
            fileName: document?.file_name ?? documentId,
            page: pageNumber,
          });
        }
      : undefined;

  const handleReview = async (status: ReviewStatus) => {
    if (!match || saving) return;
    setSaving(true);
    setReviewError(null);
    setSavedNotice(null);
    const trimmedNote = noteDraft.trim();
    try {
      await onSubmitReview({
        review_status: status,
        review_note: status === "unreviewed" ? null : trimmedNote.length > 0 ? trimmedNote : null,
      });
      setSavedNotice(
        mode === "api"
          ? "复核状态已提交并保存到后端。"
          : "演示模式：复核状态仅更新本地状态，不持久化。",
      );
    } catch (error) {
      setReviewError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const scrollToSection = (id: string) => {
    const container = scrollRef.current;
    const target = document.getElementById(id);
    if (!container || !target) return;
    if (typeof container.scrollTo === "function") {
      container.scrollTo({ top: target.offsetTop - 12, behavior: "smooth" });
    } else {
      target.scrollIntoView?.();
    }
  };

  return (
    <>
    <DialogPrimitive.Root
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className={dialogOverlayClass} />
        <DialogPrimitive.Content
          data-testid="evidence-drawer"
          aria-labelledby="evidence-drawer-title"
          {...({ "aria-describedby": undefined } as Record<string, undefined>)}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            closeButtonRef.current?.focus();
          }}
          className="fixed inset-y-0 right-0 z-[70] flex h-full w-full max-w-[800px] flex-col border-l border-line bg-surface shadow-[-24px_0_60px_rgba(0,0,0,0.5)] tm-sheet-in"
        >
          <header className="shrink-0 border-b border-line bg-surface px-5 pt-4 sm:px-6">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-xs text-ink-faint">
                  <span className="font-medium text-accent-strong">证据详情</span>
                  <span className="rounded-md border border-line bg-elevated px-1.5 py-0.5 text-ink-muted">
                    {categoryLabel}
                  </span>
                  <span className="rounded-md border border-line bg-elevated px-1.5 py-0.5 text-ink-muted">
                    {requirement.mandatory ? "强制要求" : "非强制 / 条件项"}
                  </span>
                </div>
                <DialogPrimitive.Title
                  id="evidence-drawer-title"
                  className="mt-1.5 text-lg font-semibold leading-snug text-ink sm:text-xl"
                >
                  {requirement.name}
                </DialogPrimitive.Title>
                <div className="mt-2.5 flex flex-wrap items-center gap-2">
                  {match ? (
                    <StatusBadge status={match.status} size="md" />
                  ) : (
                    <span className="rounded-full border border-line bg-elevated px-2.5 py-1 text-xs text-ink-muted">
                      尚未生成匹配结果
                    </span>
                  )}
                  {row.highestSeverity ? (
                    <RiskBadge severity={row.highestSeverity} size="md" />
                  ) : null}
                  {match ? <ReviewBadge status={match.review_status} size="md" /> : null}
                  {requiresReview ? (
                    <span className="rounded-full border border-warn/35 bg-warn/10 px-2.5 py-1 text-xs text-warn">
                      需人工复核
                    </span>
                  ) : null}
                </div>
              </div>
              <DialogPrimitive.Close
                ref={closeButtonRef}
                aria-label="关闭证据详情"
                className={dialogCloseButtonClass}
              >
                <X className="size-4" aria-hidden="true" />
              </DialogPrimitive.Close>
            </div>

            <nav aria-label="证据详情导航" className="mt-3 flex gap-1 overflow-x-auto">
              {NAV_ITEMS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => scrollToSection(item.id)}
                  className="inline-flex shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2.5 py-2 text-xs font-medium text-ink-faint transition-colors hover:border-accent/60 hover:text-ink"
                >
                  <span className="font-mono text-accent-strong/80">{item.index}</span>
                  {item.label}
                </button>
              ))}
            </nav>
          </header>

          <div
            ref={scrollRef}
            className="min-h-0 flex-1 space-y-8 overflow-y-auto px-5 py-5 sm:px-6"
          >
            {match?.status === "missing" ? (
              <div
                className="rounded-xl border border-warn/35 bg-warn/[0.06] px-4 py-3 text-sm leading-relaxed text-ink-muted"
                role="note"
              >
                <div className="flex items-center gap-1.5 font-medium text-warn">
                  <AlertTriangle className="size-4" aria-hidden="true" />
                  材料缺失边界说明
                </div>
                <p className="mt-1.5">
                  “材料缺失”只表示当前上传材料集中未找到证据，不能表述为企业实际不具备资格或不合格。请先核实是否漏交材料。
                </p>
              </div>
            ) : null}

            <section
              id="drawer-section-requirement"
              aria-labelledby="drawer-requirement-heading"
            >
              <SectionHeading
                index="01"
                id="drawer-requirement-heading"
                title="招标要求原文"
                icon={<BookOpen className="size-3.5" aria-hidden="true" />}
              />
              <p className="mb-3 rounded-xl border border-line bg-elevated/40 px-4 py-3 text-sm leading-7 text-ink">
                {requirement.description}
              </p>
              {requirement.extraction_warnings.length > 0 ? (
                <div
                  className="mb-3 rounded-xl border border-warn/30 bg-warn/5 px-4 py-3 text-xs leading-relaxed text-warn"
                  role="note"
                >
                  <div className="font-medium">提取提示</div>
                  <ul className="mt-1 list-disc space-y-1 pl-4">
                    {requirement.extraction_warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <div className="space-y-3">
                <EvidenceSourceCard
                  source={requirement.source}
                  document={requirementDocument}
                  printedPageNumber={printedPageLookup(
                    requirement.source.document_id,
                    requirement.source.page_number,
                  )}
                  onPreview={handlePreview}
                />
                {requirement.condition ? (
                  <TechnicalDetails label="技术详情（结构化条件与要求 ID）">
                    <div className="mb-2 flex flex-wrap items-center gap-1.5">
                      <span>要求 ID</span>
                      <code className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-ink-muted">
                        {requirement.id}
                      </code>
                    </div>
                    <pre className="overflow-x-auto rounded-lg border border-line bg-surface px-3 py-2 font-mono text-xs leading-relaxed text-ink-muted">
                      {JSON.stringify(requirement.condition, null, 2)}
                    </pre>
                  </TechnicalDetails>
                ) : (
                  <TechnicalDetails label="技术详情（要求 ID）">
                    <code className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-ink-muted">
                      {requirement.id}
                    </code>
                  </TechnicalDetails>
                )}
              </div>
            </section>

            <section id="drawer-section-evidence" aria-labelledby="drawer-evidence-heading">
              <SectionHeading
                index="02"
                id="drawer-evidence-heading"
                title="材料证据"
                icon={<Scale className="size-3.5" aria-hidden="true" />}
                meta={
                  <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
                    {match ? `${match.evidence.length} 处` : "0 处"}
                  </span>
                }
              />
              {!match ? (
                <div className="rounded-xl border border-dashed border-line-strong bg-canvas/40 px-4 py-6 text-center text-xs text-ink-faint">
                  尚未生成匹配结果，因此没有可引用材料证据。
                </div>
              ) : match.evidence.length === 0 ? (
                <div className="rounded-xl border border-dashed border-line-strong bg-canvas/40 px-4 py-6 text-center">
                  <div className="mx-auto grid size-10 place-items-center rounded-full border border-line-strong bg-elevated text-ink-faint">
                    <Scale className="size-4" aria-hidden="true" />
                  </div>
                  <p className="mt-3 text-sm font-medium text-ink">当前材料集中未找到可引用原文</p>
                  <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-ink-faint">
                    未找到证据不等于企业实际不具备资格；需人工确认是否漏交或尚未补充。状态为
                    {match.status === "missing" ? "材料缺失" : "待人工复核"}时，不伪造证据原文或定位。
                  </p>
                </div>
              ) : (
                <div className="space-y-3">
                  {match.evidence.map((evidence, index) => (
                    <EvidenceSourceCard
                      key={`${evidence.document_id}-${evidence.page_number}-${evidence.block_ids.join("_")}-${index}`}
                      source={evidence}
                      document={documentMap.get(evidence.document_id)}
                      printedPageNumber={printedPageLookup(
                        evidence.document_id,
                        evidence.page_number,
                      )}
                      indexLabel={
                        match.evidence.length > 1
                          ? `证据 ${index + 1} / ${match.evidence.length}`
                          : undefined
                      }
                      onPreview={handlePreview}
                    />
                  ))}
                </div>
              )}
            </section>

            <section id="drawer-section-rules" aria-labelledby="drawer-rules-heading">
              <SectionHeading
                index="03"
                id="drawer-rules-heading"
                title="规则结果"
                icon={<Scale className="size-3.5" aria-hidden="true" />}
              />
              {!match || match.rule_results.length === 0 ? (
                <p className="rounded-xl border border-dashed border-line-strong bg-canvas/40 px-4 py-3 text-xs text-ink-faint">
                  当前匹配没有确定性规则结果。规则缺失不会被解释为已通过。
                </p>
              ) : (
                <div className="space-y-2.5">
                  {match.rule_results.map((rule, index) => (
                    <div
                      key={`${rule.rule_type}-${index}`}
                      className="rounded-xl border border-line bg-canvas/45 px-4 py-3.5"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-ink">
                            {ruleTypeLabel(rule.rule_type)}
                          </div>
                          <p className="mt-1 text-sm leading-relaxed text-ink-muted">
                            {rule.reason}
                          </p>
                        </div>
                        <RuleBadge result={rule.result} />
                      </div>
                      <div className="mt-2.5">
                        <TechnicalDetails label="技术详情（规则类型、Provider 与输入）">
                          <div className="space-y-1.5">
                            <div>
                              规则类型：
                              <code className="font-mono text-ink-muted">{rule.rule_type}</code>
                            </div>
                            <div>
                              Provider：
                              <code className="font-mono text-ink-muted">{rule.provider}</code>
                            </div>
                            {Object.keys(rule.inputs).length > 0 ? (
                              <pre className="overflow-x-auto rounded-lg border border-line bg-surface px-2.5 py-2 font-mono text-xs leading-relaxed text-ink-muted">
                                {JSON.stringify(rule.inputs, null, 2)}
                              </pre>
                            ) : null}
                          </div>
                        </TechnicalDetails>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section
              id="drawer-section-explanation"
              aria-labelledby="drawer-explanation-heading"
            >
              <SectionHeading
                index="04"
                id="drawer-explanation-heading"
                title="匹配解释与来源"
                icon={<Sparkles className="size-3.5" aria-hidden="true" />}
              />
              <p className="rounded-xl border border-line bg-elevated/40 px-4 py-3.5 text-sm leading-7 text-ink-muted">
                {match?.reasoning ?? "尚未生成匹配结果。"}
              </p>
              {match ? (
                <>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <ProviderBadge
                      provider={match.provider}
                      model={match.model}
                      promptVersion={match.prompt_version}
                    />
                  </div>
                  <div className="mt-2.5">
                    <TechnicalDetails label="技术详情（模型、版本与运行记录 ID）">
                      <dl className="grid gap-1.5 sm:grid-cols-2">
                        <div>
                          provider：
                          <code className="font-mono text-ink-muted">{match.provider}</code>
                        </div>
                        <div>
                          model：
                          <code className="font-mono text-ink-muted">{match.model}</code>
                        </div>
                        <div>
                          prompt_version：
                          <code className="font-mono text-ink-muted">
                            {match.prompt_version}
                          </code>
                        </div>
                        <div>
                          match_id：
                          <code className="break-all font-mono text-ink-muted">{match.id}</code>
                        </div>
                        <div className="sm:col-span-2">
                          provider_run_id：
                          <code className="break-all font-mono text-ink-muted">
                            {match.provider_run_id}
                          </code>
                        </div>
                      </dl>
                    </TechnicalDetails>
                  </div>
                </>
              ) : null}
            </section>

            <section id="drawer-section-risks" aria-labelledby="drawer-risks-heading">
              <SectionHeading
                index="05"
                id="drawer-risks-heading"
                title="风险与关联待办"
                icon={<ShieldAlert className="size-3.5" aria-hidden="true" />}
                meta={
                  <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
                    {risks.length} 项风险 · {tasks.length} 项待办
                  </span>
                }
              />
              <div className="space-y-2.5">
                {risks.length === 0 && tasks.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-line-strong bg-canvas/40 px-4 py-3 text-xs text-ink-faint">
                    当前没有与此要求关联的风险或待办。
                  </p>
                ) : null}
                {risks.map((risk) => (
                  <DrawerRiskItem key={risk.id} risk={risk} onUpdateRisk={onUpdateRisk} />
                ))}
                {tasks.map((task) => (
                  <div
                    key={task.id}
                    className="rounded-xl border border-line bg-canvas/45 px-4 py-3.5"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <TaskPriorityBadge priority={task.priority} />
                      <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
                        {TASK_STATUS_LABELS[task.status]}
                      </span>
                    </div>
                    <div className="mt-2 flex items-start gap-2 text-sm font-medium text-ink">
                      <ListTodo className="mt-0.5 size-4 shrink-0 text-ink-faint" aria-hidden="true" />
                      {task.title}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-ink-faint">
                      {task.description}
                    </p>
                  </div>
                ))}
              </div>
            </section>

            <section id="drawer-section-review" aria-labelledby="drawer-review-heading">
              <SectionHeading
                index="06"
                id="drawer-review-heading"
                title="人工复核"
                icon={<Scale className="size-3.5" aria-hidden="true" />}
              />
              <div className="rounded-xl border border-line bg-elevated/40 px-4 py-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-sm text-ink">当前复核状态</div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      <ReviewBadge status={reviewStatus} size="md" />
                      {match?.reviewed_at ? (
                        <span className="text-xs text-ink-faint">
                          复核时间 {formatTimestamp(match.reviewed_at)}
                        </span>
                      ) : null}
                    </div>
                  </div>
                  <span className="text-xs text-ink-faint">
                    {REVIEW_META[reviewStatus].hint}
                  </span>
                </div>
                <p className="mt-3 border-t border-line/70 pt-3 text-xs leading-relaxed text-ink-faint">
                  复核备注与操作按钮固定在抽屉底部，滚动时始终可用。
                  {mode === "api"
                    ? "提交后调用后端接口保存复核状态与备注，刷新页面后仍保留；保存失败时不会假装成功。"
                    : "演示模式：复核操作仅更新当前页面本地状态，不持久化；刷新页面后恢复示例初始值。"}
                </p>
              </div>
            </section>
          </div>

          <footer className="shrink-0 border-t border-line bg-surface px-5 py-4 sm:px-6">
            <label htmlFor="review-note" className="block text-xs font-medium text-ink-muted">
              复核备注
            </label>
            <Textarea
              id="review-note"
              value={noteDraft}
              onChange={(event) => setNoteDraft(event.target.value)}
              disabled={!match || saving}
              rows={2}
              placeholder="填写复核依据、补充材料说明或后续跟进事项"
              className="mt-1.5"
            />
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button
                variant={reviewStatus === "confirmed" ? "outline" : "secondary"}
                size="sm"
                disabled={!match || saving}
                onClick={() => handleReview("confirmed")}
                className={cn(
                  reviewStatus === "confirmed" && "border-ok/50 bg-ok/15 text-ok",
                  reviewStatus !== "confirmed" && "hover:border-ok/40 hover:text-ok",
                )}
              >
                确认通过
              </Button>
              <Button
                variant={reviewStatus === "needs_followup" ? "outline" : "secondary"}
                size="sm"
                disabled={!match || saving}
                onClick={() => handleReview("needs_followup")}
                className={cn(
                  reviewStatus === "needs_followup" && "border-warn/50 bg-warn/15 text-warn",
                  reviewStatus !== "needs_followup" && "hover:border-warn/40 hover:text-warn",
                )}
              >
                标记需跟进
              </Button>
              {reviewStatus !== "unreviewed" ? (
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!match || saving}
                  onClick={() => handleReview("unreviewed")}
                >
                  恢复未复核
                </Button>
              ) : null}
              {saving ? (
                <span className="text-xs text-ink-faint" role="status">
                  正在保存复核…
                </span>
              ) : null}
            </div>
            {reviewError ? (
              <p
                role="alert"
                className="mt-2.5 rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
              >
                复核保存失败：{reviewError}
              </p>
            ) : null}
            {savedNotice ? (
              <p
                role="status"
                className="mt-2.5 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok"
              >
                {savedNotice}
              </p>
            ) : null}
          </footer>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
    {preview ? (
      <PdfPreviewDialog
        open
        onOpenChange={(open) => {
          if (!open) setPreview(null);
        }}
        documentId={preview.documentId}
        fileName={preview.fileName}
        page={preview.page}
      />
    ) : null}
    </>
  );
}
