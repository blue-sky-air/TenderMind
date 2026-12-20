"use client";

import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { Document, MatchReviewRequest, ReviewStatus } from "@/lib/types";
import type { RequirementRow } from "@/lib/viewModel";
import { errorMessage } from "@/lib/api";
import { CATEGORY_META, TASK_STATUS_LABELS } from "@/lib/labels";
import {
  ReviewBadge,
  RiskBadge,
  RuleBadge,
  StatusBadge,
  TaskPriorityBadge,
} from "./badges";
import { EvidenceSourceCard, ProviderBadge } from "./EvidenceSourceCard";

function SectionHeading({
  index,
  id,
  title,
  meta,
}: {
  index: string;
  id: string;
  title: string;
  meta?: ReactNode;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      <span className="font-mono text-[10px] font-semibold tracking-wider text-signal">{index}</span>
      <h3 id={id} className="text-sm font-semibold tracking-wide text-white">
        {title}
      </h3>
      {meta}
    </div>
  );
}

export function EvidenceDrawer({
  row,
  documentMap,
  mode,
  printedPageLookup,
  onSubmitReview,
  onClose,
}: {
  row: RequirementRow;
  documentMap: Map<string, Document>;
  mode: "api" | "demo";
  printedPageLookup: (documentId: string, pageNumber: number) => number | null;
  onSubmitReview: (request: MatchReviewRequest) => Promise<void>;
  onClose: () => void;
}) {
  const { requirement, match, risks, tasks } = row;
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLElement>(null);
  const onCloseRef = useRef(onClose);
  const [noteDraft, setNoteDraft] = useState(match?.review_note ?? "");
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
    const previousOverflow = document.body.style.overflow;
    closeButtonRef.current?.focus();
    document.body.style.overflow = "hidden";

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key === "Tab" && dialogRef.current) {
        const focusable = Array.from(
          dialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        ).filter((element) => element.offsetParent !== null || element === document.activeElement);
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      previousActive?.focus?.();
    };
  }, []);

  const requirementDocument = documentMap.get(requirement.source.document_id);
  const categoryLabel = CATEGORY_META[requirement.category].label;
  const requiresReview = match?.requires_human_review ?? true;
  const reviewStatus = match?.review_status ?? "unreviewed";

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
          : "Fixture 演示模式：复核状态仅更新本地状态，不持久化。",
      );
    } catch (error) {
      setReviewError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end" data-testid="evidence-drawer">
      <div
        className="absolute inset-0 bg-abyss-950/80 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="evidence-drawer-title"
        className="relative z-10 flex h-full w-full max-w-[720px] flex-col border-l border-line bg-abyss-900 shadow-[-24px_0_60px_rgba(0,0,0,0.45)]"
      >
        <header className="flex items-start justify-between gap-4 border-b border-line bg-abyss-900/95 px-5 py-4 sm:px-6">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-medium uppercase tracking-[0.16em] text-signal">
              <span>证据详情</span>
              <span className="font-mono normal-case tracking-normal text-mist-500">
                {requirement.id}
              </span>
              <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[10px] normal-case tracking-normal text-mist-300">
                {categoryLabel}
              </span>
              <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[10px] normal-case tracking-normal text-mist-300">
                {requirement.mandatory ? "强制要求" : "非强制 / 条件项"}
              </span>
            </div>
            <h2
              id="evidence-drawer-title"
              className="mt-1.5 text-lg font-semibold leading-snug text-white sm:text-xl"
            >
              {requirement.name}
            </h2>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {match ? (
                <StatusBadge status={match.status} size="md" />
              ) : (
                <span className="rounded-full border border-line bg-abyss-800 px-2.5 py-1 text-xs text-mist-300">
                  尚未生成匹配结果
                </span>
              )}
              {row.highestSeverity ? <RiskBadge severity={row.highestSeverity} size="md" /> : null}
              {match ? (
                <ReviewBadge status={match.review_status} size="md" />
              ) : null}
              {requiresReview ? (
                <span className="rounded-full border border-warn/40 bg-warn/10 px-2.5 py-1 text-[11px] text-warn">
                  需人工复核
                </span>
              ) : null}
            </div>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            className="shrink-0 rounded-lg border border-line bg-abyss-800 px-3 py-1.5 text-xs text-mist-300 transition hover:border-mist-500/60 hover:text-white"
            aria-label="关闭证据详情"
          >
            关闭 <span className="ml-1 font-mono text-[10px] text-mist-500">Esc</span>
          </button>
        </header>

        <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5 sm:px-6">
          {match?.status === "missing" ? (
            <div
              className="rounded-xl border border-warn/35 bg-warn/5 px-4 py-3 text-sm leading-relaxed text-mist-300"
              role="note"
            >
              <div className="font-medium text-warn">材料缺失边界说明</div>
              <p className="mt-1">
                “材料缺失”只表示当前上传材料集中未找到证据，不能表述为企业实际不具备资格或不合格。请先核实是否漏交材料。
              </p>
            </div>
          ) : null}

          <section aria-labelledby="drawer-requirement-heading">
            <SectionHeading index="01" id="drawer-requirement-heading" title="招标要求原文" />
            <p className="mb-3 rounded-xl border border-line bg-abyss-850/60 px-4 py-3 text-sm leading-7 text-mist-300">
              {requirement.description}
            </p>
            {requirement.condition ? (
              <pre className="mb-3 overflow-x-auto rounded-xl border border-line bg-abyss-950/50 px-4 py-3 font-mono text-[11px] leading-relaxed text-mist-300">
                {JSON.stringify(requirement.condition, null, 2)}
              </pre>
            ) : null}
            {requirement.extraction_warnings.length > 0 ? (
              <div
                className="mb-3 rounded-xl border border-warn/30 bg-warn/5 px-4 py-3 text-xs leading-relaxed text-warn"
                role="note"
              >
                <div className="font-medium">要求提取 warning</div>
                <ul className="mt-1 list-disc space-y-1 pl-4">
                  {requirement.extraction_warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            <EvidenceSourceCard
              source={requirement.source}
              document={requirementDocument}
              printedPageNumber={printedPageLookup(
                requirement.source.document_id,
                requirement.source.page_number,
              )}
            />
          </section>

          <section aria-labelledby="drawer-evidence-heading">
            <SectionHeading
              index="02"
              id="drawer-evidence-heading"
              title="材料证据"
              meta={
                <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[10px] text-mist-300">
                  {match ? `${match.evidence.length} 处` : "0 处"}
                </span>
              }
            />
            {!match ? (
              <div className="rounded-xl border border-dashed border-line bg-abyss-950/40 px-4 py-6 text-center text-xs text-mist-500">
                尚未生成匹配结果，因此没有可引用材料证据。
              </div>
            ) : match.evidence.length === 0 ? (
              <div className="rounded-xl border border-dashed border-line bg-abyss-950/40 px-4 py-6 text-center">
                <div className="mx-auto grid size-10 place-items-center rounded-full border border-line bg-abyss-850 font-mono text-lg text-mist-500">
                  ∅
                </div>
                <p className="mt-3 text-sm font-medium text-mist-100">当前材料集中未找到可引用原文</p>
                <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-mist-500">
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
                  />
                ))}
              </div>
            )}
          </section>

          <section aria-labelledby="drawer-rules-heading">
            <SectionHeading index="03" id="drawer-rules-heading" title="规则结果" />
            {!match || match.rule_results.length === 0 ? (
              <p className="rounded-xl border border-dashed border-line bg-abyss-950/30 px-4 py-3 text-xs text-mist-500">
                当前匹配没有确定性规则结果。规则缺失不会被解释为已通过。
              </p>
            ) : (
              <div className="overflow-hidden rounded-xl border border-line bg-abyss-950/40">
                {match.rule_results.map((rule, index) => (
                  <div
                    key={`${rule.rule_type}-${index}`}
                    className={`flex items-start justify-between gap-3 px-4 py-3.5 ${
                      index > 0 ? "border-t border-line/60" : ""
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[10px] text-mist-500">{rule.rule_type}</span>
                        <span className="text-sm text-mist-100">{rule.reason}</span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-mist-500">
                        <span className="font-mono">provider: {rule.provider}</span>
                        {Object.keys(rule.inputs).length > 0 ? (
                          <code className="break-all font-mono">
                            inputs: {JSON.stringify(rule.inputs)}
                          </code>
                        ) : null}
                      </div>
                    </div>
                    <RuleBadge result={rule.result} />
                  </div>
                ))}
              </div>
            )}
          </section>

          <section aria-labelledby="drawer-explanation-heading">
            <SectionHeading index="04" id="drawer-explanation-heading" title="匹配解释与来源" />
            <p className="rounded-xl border border-line bg-abyss-850/60 px-4 py-3.5 text-sm leading-7 text-mist-300">
              {match?.reasoning ?? "尚未生成匹配结果。"}
            </p>
            {match ? (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <ProviderBadge
                  provider={match.provider}
                  model={match.model}
                  promptVersion={match.prompt_version}
                />
                <span className="rounded border border-line bg-abyss-950/50 px-2 py-1 font-mono text-[10px] text-mist-500">
                  provider_run_id: {match.provider_run_id}
                </span>
                <span className="rounded border border-line bg-abyss-950/50 px-2 py-1 font-mono text-[10px] text-mist-500">
                  match_id: {match.id}
                </span>
              </div>
            ) : null}
          </section>

          <section aria-labelledby="drawer-risks-heading">
            <SectionHeading
              index="05"
              id="drawer-risks-heading"
              title="风险与关联待办"
              meta={
                <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[10px] text-mist-300">
                  {risks.length} 项风险 · {tasks.length} 项待办
                </span>
              }
            />
            <div className="space-y-3">
              {risks.length === 0 && tasks.length === 0 ? (
                <p className="rounded-xl border border-dashed border-line bg-abyss-950/30 px-4 py-3 text-xs text-mist-500">
                  当前没有与此要求关联的风险或待办。
                </p>
              ) : null}
              {risks.map((risk) => (
                <div key={risk.id} className="rounded-xl border border-line bg-abyss-850/60 px-4 py-3.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <RiskBadge severity={risk.severity} />
                    <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[10px] text-mist-300">
                      {risk.risk_type}
                    </span>
                    <span className="font-mono text-[10px] text-mist-500">{risk.id}</span>
                    {risk.requires_human_review ? (
                      <span className="text-[10px] text-warn">需人工复核</span>
                    ) : null}
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-mist-100">{risk.description}</p>
                  <p className="mt-1 text-xs leading-relaxed text-mist-500">
                    建议：{risk.suggestion}
                  </p>
                </div>
              ))}
              {tasks.map((task) => (
                <div key={task.id} className="rounded-xl border border-line bg-abyss-850/60 px-4 py-3.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <TaskPriorityBadge priority={task.priority} />
                    <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[10px] text-mist-300">
                      {TASK_STATUS_LABELS[task.status]}
                    </span>
                    <span className="font-mono text-[10px] text-mist-500">{task.id}</span>
                  </div>
                  <div className="mt-2 text-sm font-medium text-mist-100">{task.title}</div>
                  <p className="mt-1 text-xs leading-relaxed text-mist-500">{task.description}</p>
                </div>
              ))}
            </div>
          </section>

          <section aria-labelledby="drawer-review-heading">
            <SectionHeading index="06" id="drawer-review-heading" title="人工复核" />
            <div className="rounded-xl border border-line bg-abyss-850/60 px-4 py-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-sm text-mist-100">当前复核状态</div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                    <ReviewBadge status={reviewStatus} size="md" />
                    {match?.reviewed_at ? (
                      <span className="font-mono text-[10px] text-mist-500">
                        复核时间 {match.reviewed_at}
                      </span>
                    ) : null}
                  </div>
                </div>
              </div>

              <label className="mt-4 block text-xs text-mist-300">
                复核备注
                <textarea
                  value={noteDraft}
                  onChange={(event) => setNoteDraft(event.target.value)}
                  disabled={!match || saving}
                  rows={3}
                  placeholder="填写复核依据、补充材料说明或后续跟进事项"
                  className="mt-1.5 w-full rounded-lg border border-line bg-abyss-950/60 px-3 py-2 text-sm text-mist-100 placeholder:text-mist-500/70 disabled:opacity-50"
                />
              </label>

              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={!match || saving}
                  onClick={() => handleReview("confirmed")}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${
                    reviewStatus === "confirmed"
                      ? "border-ok/50 bg-ok/15 text-ok"
                      : "border-line bg-abyss-900 text-mist-300 hover:border-ok/40 hover:text-ok"
                  }`}
                >
                  确认通过
                </button>
                <button
                  type="button"
                  disabled={!match || saving}
                  onClick={() => handleReview("needs_followup")}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${
                    reviewStatus === "needs_followup"
                      ? "border-warn/50 bg-warn/15 text-warn"
                      : "border-line bg-abyss-900 text-mist-300 hover:border-warn/40 hover:text-warn"
                  }`}
                >
                  标记需跟进
                </button>
                {reviewStatus !== "unreviewed" ? (
                  <button
                    type="button"
                    disabled={!match || saving}
                    onClick={() => handleReview("unreviewed")}
                    className="rounded-lg border border-line bg-abyss-900 px-3 py-1.5 text-xs text-mist-500 transition hover:text-mist-100 disabled:opacity-50"
                  >
                    恢复未复核
                  </button>
                ) : null}
                {saving ? (
                  <span className="text-[11px] text-mist-500" role="status">
                    正在保存复核…
                  </span>
                ) : null}
              </div>

              {reviewError ? (
                <p
                  role="alert"
                  className="mt-3 rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
                >
                  复核保存失败：{reviewError}
                </p>
              ) : null}
              {savedNotice ? (
                <p
                  role="status"
                  className="mt-3 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok"
                >
                  {savedNotice}
                </p>
              ) : null}

              <p className="mt-3 border-t border-line/60 pt-3 text-[11px] leading-relaxed text-mist-500">
                {mode === "api"
                  ? "提交后调用真实后端接口 POST /matches/{match_id}/review 保存复核状态与备注；刷新页面后仍保留。保存失败时不会假装成功。"
                  : "Fixture 演示模式：复核操作仅更新当前页面本地状态，不持久化；刷新页面后恢复契约示例初始值。"}
              </p>
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}
