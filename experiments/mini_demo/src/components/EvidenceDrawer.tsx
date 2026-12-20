"use client";

import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import type { DocumentInfo, EvidenceSource, RequirementItem, ReviewStatus, TaskItem } from "@/lib/types";
import { EvidenceSourceCard } from "./EvidenceSourceCard";
import { ReviewBadge, RiskBadge, RuleBadge, StatusBadge } from "./badges";

interface EvidenceDrawerProps {
  requirement: RequirementItem;
  documentMap: Map<string, DocumentInfo>;
  task?: TaskItem;
  review: ReviewStatus;
  enterpriseDocumentCount: number;
  onSetReview: (requirementId: string, status: ReviewStatus) => void;
  onResetReview: (requirementId: string) => void;
  onClose: () => void;
}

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
  requirement,
  documentMap,
  task,
  review,
  enterpriseDocumentCount,
  onSetReview,
  onResetReview,
  onClose,
}: EvidenceDrawerProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const previousActive = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    closeButtonRef.current?.focus();
    document.body.style.overflow = "hidden";

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onCloseRef.current();
      }
    };
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      previousActive?.focus?.();
    };
  }, []);

  const requirementDocument = documentMap.get(requirement.requirement_source.document_id);
  const reviewChanged = review !== requirement.initial_review_status;

  return (
    <div className="fixed inset-0 z-50 flex justify-end" data-testid="evidence-drawer">
      <div
        className="absolute inset-0 bg-abyss-950/80 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="evidence-drawer-title"
        className="relative z-10 flex h-full w-full max-w-[700px] flex-col border-l border-line bg-abyss-900 shadow-[-24px_0_60px_rgba(0,0,0,0.45)]"
      >
        <header className="flex items-start justify-between gap-4 border-b border-line bg-abyss-900/95 px-5 py-4 sm:px-6">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-medium uppercase tracking-[0.16em] text-signal">
              <span>证据详情</span>
              <span className="font-mono normal-case tracking-normal text-mist-500">{requirement.id}</span>
              <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[10px] normal-case tracking-normal text-mist-300">
                {requirement.category}
              </span>
            </div>
            <h2
              id="evidence-drawer-title"
              className="mt-1.5 text-lg font-semibold leading-snug text-white sm:text-xl"
            >
              {requirement.title}
            </h2>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <StatusBadge status={requirement.matching_status} size="md" />
              <RiskBadge level={requirement.risk_level} size="md" />
              <span className="rounded-full border border-line bg-abyss-800 px-2.5 py-1 text-xs text-mist-300">
                {requirement.issue_label}
              </span>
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
          {requirement.matching_status === "missing" ? (
            <div
              className="rounded-xl border border-warn/35 bg-warn/5 px-4 py-3 text-sm leading-relaxed text-mist-300"
              role="note"
            >
              <div className="font-medium text-warn">材料缺失边界说明</div>
              <p className="mt-1">
                “材料缺失”只表示当前材料集中未找到证据，不能表述为企业实际不具备资格。请先核实是否漏交材料。
              </p>
            </div>
          ) : null}

          <section aria-labelledby="drawer-requirement-heading">
            <SectionHeading
              index="01"
              id="drawer-requirement-heading"
              title="招标要求原文"
            />
            <EvidenceSourceCard
              source={requirement.requirement_source}
              document={requirementDocument}
              synthetic
            />
          </section>

          <section aria-labelledby="drawer-evidence-heading">
            <SectionHeading
              index="02"
              id="drawer-evidence-heading"
              title="材料证据"
              meta={
                <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[10px] text-mist-300">
                  {requirement.evidence.length} 处
                </span>
              }
            />
            {requirement.evidence.length === 0 ? (
              <div className="rounded-xl border border-dashed border-line bg-abyss-950/40 px-4 py-6 text-center">
                <div className="mx-auto grid size-10 place-items-center rounded-full border border-line bg-abyss-850 font-mono text-lg text-mist-500">
                  ∅
                </div>
                <p className="mt-3 text-sm font-medium text-mist-100">当前材料集中未找到可引用原文</p>
                <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-mist-500">
                  已检索 {enterpriseDocumentCount} 份企业材料（合成演示）。未找到证据不等于企业实际不具备资格；需人工确认是否漏交或尚未补充。
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {requirement.evidence.map((evidence: EvidenceSource, index: number) => (
                  <EvidenceSourceCard
                    key={`${evidence.document_id}-${evidence.page_number}-${index}`}
                    source={evidence}
                    document={documentMap.get(evidence.document_id)}
                    synthetic
                    indexLabel={
                      requirement.evidence.length > 1
                        ? `证据 ${index + 1} / ${requirement.evidence.length}`
                        : undefined
                    }
                  />
                ))}
              </div>
            )}
          </section>

          <section aria-labelledby="drawer-rules-heading">
            <SectionHeading index="03" id="drawer-rules-heading" title="规则判断" />
            <div className="overflow-hidden rounded-xl border border-line bg-abyss-950/40">
              {requirement.rules.map((rule, index) => (
                <div
                  key={rule.id}
                  className={`flex items-start justify-between gap-3 px-4 py-3.5 ${
                    index > 0 ? "border-t border-line/60" : ""
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[10px] text-mist-500">{rule.id}</span>
                      <span className="text-sm text-mist-100">{rule.description}</span>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-mist-500">{rule.detail}</p>
                  </div>
                  <RuleBadge result={rule.result} />
                </div>
              ))}
            </div>
          </section>

          <section aria-labelledby="drawer-explanation-heading">
            <SectionHeading index="04" id="drawer-explanation-heading" title="匹配解释" />
            <p className="rounded-xl border border-line bg-abyss-850/60 px-4 py-3.5 text-sm leading-7 text-mist-300">
              {requirement.matching_explanation}
            </p>
          </section>

          <section aria-labelledby="drawer-task-heading">
            <SectionHeading index="05" id="drawer-task-heading" title="关联待办" />
            {task ? (
              <div className="rounded-xl border border-line bg-abyss-850/60 px-4 py-3.5">
                <div className="flex flex-wrap items-center gap-2">
                  <RiskBadge level={task.priority} />
                  <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[11px] text-mist-300">
                    {task.task_type}
                  </span>
                  <span className="font-mono text-[10px] text-mist-500">{task.id}</span>
                </div>
                <div className="mt-2 text-sm font-medium text-mist-100">{task.title}</div>
                <p className="mt-1 text-xs leading-relaxed text-mist-500">{task.description}</p>
              </div>
            ) : (
              <p className="rounded-xl border border-dashed border-line bg-abyss-950/30 px-4 py-3 text-xs text-mist-500">
                当前 fixture 未为这条要求配置后续待办。
              </p>
            )}
          </section>

          <section aria-labelledby="drawer-review-heading">
            <SectionHeading index="06" id="drawer-review-heading" title="人工复核" />
            <div className="rounded-xl border border-line bg-abyss-850/60 px-4 py-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-sm text-mist-100">当前复核状态</div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                    <ReviewBadge status={review} size="md" />
                    {reviewChanged ? (
                      <span className="text-[11px] text-warn">已本地修改（未持久化）</span>
                    ) : null}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    aria-pressed={review === "confirmed"}
                    onClick={() => onSetReview(requirement.id, "confirmed")}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                      review === "confirmed"
                        ? "border-ok/50 bg-ok/15 text-ok"
                        : "border-line bg-abyss-900 text-mist-300 hover:border-ok/40 hover:text-ok"
                    }`}
                  >
                    确认通过
                  </button>
                  <button
                    type="button"
                    aria-pressed={review === "needs_followup"}
                    onClick={() => onSetReview(requirement.id, "needs_followup")}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                      review === "needs_followup"
                        ? "border-warn/50 bg-warn/15 text-warn"
                        : "border-line bg-abyss-900 text-mist-300 hover:border-warn/40 hover:text-warn"
                    }`}
                  >
                    标记需跟进
                  </button>
                  {reviewChanged ? (
                    <button
                      type="button"
                      onClick={() => onResetReview(requirement.id)}
                      className="rounded-lg border border-line bg-abyss-900 px-3 py-1.5 text-xs text-mist-500 transition hover:text-mist-100"
                    >
                      恢复初始
                    </button>
                  ) : null}
                </div>
              </div>
              <p className="mt-3 border-t border-line/60 pt-3 text-[11px] leading-relaxed text-mist-500">
                本地原型，不持久化：操作只更新当前页面状态，刷新页面后恢复 fixture 初始状态。
              </p>
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}
