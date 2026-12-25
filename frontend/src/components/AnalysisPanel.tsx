"use client";

import { useState } from "react";
import {
  Activity,
  Calendar,
  Check,
  ChevronRight,
  Clock,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import type { AnalysisJob, AnalysisStep } from "@/lib/types";
import { errorMessage } from "@/lib/api";
import { ANALYSIS_STATUS_META, ANALYSIS_STEP_LABELS, ANALYSIS_STEP_ORDER } from "@/lib/labels";
import { formatTimestamp, isActiveAnalysisStatus } from "@/lib/viewModel";
import { cn } from "@/lib/cn";
import { Button } from "./ui/Button";
import { Input, Label } from "./ui/Field";
import { Modal } from "./ui/Dialog";

function AnalysisStatusBadge({ job }: { job: AnalysisJob }) {
  const meta = ANALYSIS_STATUS_META[job.status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-medium leading-5 ${meta.badgeClass}`}
      title={meta.hint}
    >
      <span aria-hidden="true" className={`size-1.5 rounded-full ${meta.dotClass ?? "bg-ink-faint"}`} />
      <span>{meta.label}</span>
    </span>
  );
}

export function AnalysisPanel({
  mode,
  job,
  baseDate,
  onBaseDateChange,
  onStart,
  onRefresh,
  onPause,
  onResume,
  starting,
  refreshing = false,
  error,
  notice,
}: {
  mode: "api" | "demo";
  job: AnalysisJob | null;
  baseDate: string;
  onBaseDateChange: (value: string) => void;
  onStart: () => void;
  onRefresh?: () => void;
  onPause?: () => Promise<void>;
  onResume?: () => Promise<void>;
  starting: boolean;
  refreshing?: boolean;
  error: string | null;
  notice: string | null;
}) {
  const [confirmRerun, setConfirmRerun] = useState(false);
  const [pauseBusy, setPauseBusy] = useState(false);
  const [pauseError, setPauseError] = useState<string | null>(null);
  const active = isActiveAnalysisStatus(job?.status);
  const paused = job?.status === "paused";
  const stepCompleted = (step: AnalysisStep): string | null =>
    job?.step_completed_at?.[step] ?? null;
  const isStepDone = (step: AnalysisStep): boolean =>
    Boolean(job?.step_completed_at?.[step]) ||
    job?.status === "completed" ||
    (job?.status === "checking_rules" && step !== "checking_rules");
  const isStepActive = (step: AnalysisStep): boolean =>
    job?.status === step || (job?.status === "paused" && job?.current_step === step);

  const completedRerun = job?.status === "completed";
  const actionLabel = starting
    ? "正在提交分析任务…"
    : active
      ? "分析进行中…"
      : job?.status === "failed"
        ? "重试分析"
        : completedRerun
          ? "重新启动分析"
          : "启动分析";

  const handleStartClick = () => {
    if (completedRerun) {
      setConfirmRerun(true);
      return;
    }
    onStart();
  };

  return (
    <section
      aria-labelledby="analysis-heading"
      className="rounded-2xl border border-line bg-surface p-4 sm:p-5"
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="grid size-8 place-items-center rounded-lg border border-line-strong bg-elevated text-ink-muted">
              <Activity className="size-4" aria-hidden="true" />
            </span>
            <h2 id="analysis-heading" className="text-sm font-semibold text-ink">
              分析任务
            </h2>
            {job ? (
              <AnalysisStatusBadge job={job} />
            ) : (
              <span className="rounded-full border border-line-strong bg-elevated px-2.5 py-1 text-xs text-ink-muted">
                尚未创建任务
              </span>
            )}
          </div>
          <p className="mt-2 max-w-2xl text-xs leading-relaxed text-ink-faint">
            {mode === "demo"
              ? "演示模式展示示例中的已完成任务快照，不调用后端，也不模拟进度。"
              : "任务状态实时同步后端进度，不展示虚假百分比；分析失败不会自动回退为演示结果。"}
          </p>
        </div>

        {mode === "api" ? (
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <Label htmlFor="analysis-base-date" className="text-xs">
                基准日期（可选）
              </Label>
              <Input
                id="analysis-base-date"
                type="date"
                value={baseDate}
                onChange={(event) => onBaseDateChange(event.target.value)}
                className={cn("mt-1 h-8 w-[148px] px-2.5 text-xs")}
              />
            </div>
            {paused && onResume ? (
              <Button
                variant="primary"
                size="sm"
                disabled={pauseBusy}
                className="h-8"
                onClick={() => {
                  setPauseBusy(true);
                  setPauseError(null);
                  void onResume()
                    .catch((err: unknown) => setPauseError(errorMessage(err)))
                    .finally(() => setPauseBusy(false));
                }}
              >
                {pauseBusy ? (
                  <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="size-3.5" aria-hidden="true" />
                )}
                {pauseBusy ? "正在继续…" : "继续分析"}
              </Button>
            ) : (
              <Button
                variant="primary"
                size="sm"
                onClick={handleStartClick}
                disabled={starting || active}
                className="h-8"
              >
                {active ? (
                  <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                ) : completedRerun ? (
                  <RotateCcw className="size-3.5" aria-hidden="true" />
                ) : (
                  <Play className="size-3.5" aria-hidden="true" />
                )}
                {actionLabel}
              </Button>
            )}
            {active && onPause ? (
              <Button
                variant="secondary"
                size="sm"
                disabled={pauseBusy || job?.pause_requested === true}
                className="h-8"
                onClick={() => {
                  setPauseBusy(true);
                  setPauseError(null);
                  void onPause()
                    .catch((err: unknown) => setPauseError(errorMessage(err)))
                    .finally(() => setPauseBusy(false));
                }}
              >
                <Pause className="size-3.5" aria-hidden="true" />
                {job?.pause_requested ? "等待当前阶段结束…" : "暂停"}
              </Button>
            ) : null}
            {onRefresh ? (
              <Button variant="secondary" size="sm" onClick={onRefresh} disabled={refreshing}>
                <RefreshCw
                  className={cn("size-3.5", refreshing && "animate-spin")}
                  aria-hidden="true"
                />
                {refreshing ? "刷新中…" : "刷新状态"}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>

      {error ? (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs leading-relaxed text-risk"
        >
          分析任务错误：{error}
        </p>
      ) : null}
      {notice ? (
        <p
          role="status"
          className="mt-3 rounded-lg border border-info/30 bg-info/10 px-3 py-2 text-xs leading-relaxed text-info"
        >
          {notice}
        </p>
      ) : null}
      {pauseError ? (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs leading-relaxed text-risk"
        >
          暂停/继续操作失败：{pauseError}
        </p>
      ) : null}
      {paused ? (
        <p
          role="status"
          className="mt-3 rounded-lg border border-warn/35 bg-warn/[0.06] px-3 py-2 text-xs leading-relaxed text-warn"
        >
          任务已暂停，已完成阶段的结果已存档；点击“继续分析”将从
          {job?.current_step ? ANALYSIS_STEP_LABELS[job.current_step] : "当前阶段"}
          继续，不会重跑已完成部分。
        </p>
      ) : null}

      {job ? (
        <div className="mt-4 space-y-4">
          <dl className="grid gap-2 text-xs sm:grid-cols-2">
            <div className="rounded-xl border border-line bg-canvas/45 px-3 py-2.5">
              <dt className="text-ink-faint">当前步骤</dt>
              <dd className="mt-1 text-ink">
                {job.current_step ? ANALYSIS_STEP_LABELS[job.current_step] : "无（非执行中）"}
              </dd>
            </div>
            <div className="rounded-xl border border-line bg-canvas/45 px-3 py-2.5">
              <dt className="text-ink-faint">尝试次数</dt>
              <dd className="mt-1 text-ink">第 {job.attempt} 次</dd>
            </div>
            <div className="rounded-xl border border-line bg-canvas/45 px-3 py-2.5">
              <dt className="flex items-center gap-1.5 text-ink-faint">
                <Calendar className="size-3.5" aria-hidden="true" />
                创建 / 开始时间
              </dt>
              <dd className="mt-1 text-ink">
                {formatTimestamp(job.created_at)} / {formatTimestamp(job.started_at)}
              </dd>
            </div>
            <div className="rounded-xl border border-line bg-canvas/45 px-3 py-2.5">
              <dt className="flex items-center gap-1.5 text-ink-faint">
                <Clock className="size-3.5" aria-hidden="true" />
                心跳 / 完成时间
              </dt>
              <dd className="mt-1 text-ink">
                {formatTimestamp(job.heartbeat_at)} / {formatTimestamp(job.completed_at)}
              </dd>
            </div>
          </dl>

          <details className="group rounded-xl border border-line bg-canvas/45">
            <summary className="flex cursor-pointer items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-faint transition-colors hover:text-ink-muted">
              <ChevronRight
                className="size-3.5 transition-transform group-open:rotate-90"
                aria-hidden="true"
              />
              技术详情（任务 ID）
            </summary>
            <div className="border-t border-line px-3 py-2.5 text-xs text-ink-faint">
              <span>任务 ID：</span>
              <code className="break-all rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-ink-muted">
                {job.id}
              </code>
            </div>
          </details>

          {job.status === "failed" ? (
            <div
              role="alert"
              className="rounded-xl border border-risk/35 bg-risk/[0.06] px-3.5 py-3 text-xs leading-relaxed text-risk"
            >
              <div className="font-medium">分析任务失败</div>
              <div className="mt-1 font-mono">
                {job.error_code ?? "unknown_error"}: {job.error_message ?? "后端未提供安全错误信息"}
              </div>
              <p className="mt-1.5 text-ink-muted">
                失败不会被静默替换为演示结果；请核对模型或解析配置后重试分析。
              </p>
            </div>
          ) : null}

          <ol className="grid gap-2 sm:grid-cols-2" aria-label="分析步骤">
            {ANALYSIS_STEP_ORDER.map((step, index) => {
              const done = isStepDone(step);
              const current = isStepActive(step);
              return (
                <li
                  key={step}
                  className={cn(
                    "rounded-xl border px-3 py-2.5 text-xs",
                    current
                      ? "border-info/45 bg-info/10"
                      : done
                        ? "border-ok/25 bg-ok/[0.06]"
                        : "border-line bg-canvas/45",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-ink-faint">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span
                      className={cn(
                        "inline-flex items-center gap-1",
                        current ? "text-info" : done ? "text-ok" : "text-ink-faint",
                      )}
                    >
                      {current ? (
                        <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                      ) : done ? (
                        <Check className="size-3" aria-hidden="true" />
                      ) : (
                        <Clock className="size-3" aria-hidden="true" />
                      )}
                      {current ? (paused ? "已暂停" : "执行中") : done ? "已完成" : "未开始"}
                    </span>
                  </div>
                  <div className="mt-1.5 font-medium text-ink">{ANALYSIS_STEP_LABELS[step]}</div>
                  <div className="mt-1 text-xs text-ink-faint">
                    {formatTimestamp(stepCompleted(step))}
                  </div>
                </li>
              );
            })}
          </ol>

          {job.base_date ? (
            <p className="text-xs text-ink-faint">基准日期：{job.base_date}</p>
          ) : null}
        </div>
      ) : (
        <div className="mt-4 rounded-xl border border-dashed border-line-strong bg-canvas/40 px-4 py-4 text-xs leading-relaxed text-ink-faint">
          {mode === "demo"
            ? "示例中没有分析任务。"
            : "尚未创建分析任务。上传招标文件和企业材料后点击“启动分析”。"}
        </div>
      )}

      <Modal
        open={confirmRerun}
        onOpenChange={setConfirmRerun}
        title="重新启动分析？"
        description="重新分析会覆盖当前项目的分析结果，且无法恢复。"
        size="sm"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setConfirmRerun(false)}>
              取消
            </Button>
            <Button
              variant="danger"
              size="sm"
              onClick={() => {
                setConfirmRerun(false);
                onStart();
              }}
            >
              确认重新启动
            </Button>
          </>
        }
      >
        <ul className="list-disc space-y-1.5 pl-4 text-sm leading-relaxed text-ink-muted">
          <li>清空已有的要求、匹配、风险与待办</li>
          <li>清空全部人工复核结果与任务进度</li>
          <li>清空风险处理状态（如已启用）</li>
          <li>使用最新上传的文档重新生成分析结果</li>
        </ul>
      </Modal>
    </section>
  );
}
