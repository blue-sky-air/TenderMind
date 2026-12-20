"use client";

import type { AnalysisJob, AnalysisStep } from "@/lib/types";
import { ANALYSIS_STATUS_META, ANALYSIS_STEP_LABELS, ANALYSIS_STEP_ORDER } from "@/lib/labels";
import { formatTimestamp, isActiveAnalysisStatus } from "@/lib/viewModel";

function AnalysisStatusBadge({ job }: { job: AnalysisJob }) {
  const meta = ANALYSIS_STATUS_META[job.status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-1 text-xs font-medium ${meta.badgeClass}`}
      title={meta.hint}
    >
      <span aria-hidden="true" className="font-mono leading-none">
        {meta.icon}
      </span>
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
  starting: boolean;
  refreshing?: boolean;
  error: string | null;
  notice: string | null;
}) {
  const active = isActiveAnalysisStatus(job?.status);
  const stepCompleted = (step: AnalysisStep): string | null => {
    const value = job?.step_completed_at?.[step];
    if (value) return value;
    return null;
  };
  const isStepDone = (step: AnalysisStep): boolean =>
    Boolean(job?.step_completed_at?.[step]) ||
    job?.status === "completed" ||
    (job?.status === "checking_rules" && step !== "checking_rules");
  const isStepActive = (step: AnalysisStep): boolean => job?.status === step;

  return (
    <section
      aria-labelledby="analysis-heading"
      className="rounded-2xl border border-line bg-abyss-900/80 px-5 py-5 sm:px-6"
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="analysis-heading" className="text-sm font-semibold text-mist-100">
              分析任务
            </h2>
            {job ? (
              <AnalysisStatusBadge job={job} />
            ) : (
              <span className="rounded-full border border-line bg-abyss-800 px-2.5 py-1 text-[11px] text-mist-300">
                尚未创建任务
              </span>
            )}
          </div>
          <p className="mt-1 max-w-2xl text-[11px] leading-relaxed text-mist-500">
            {mode === "demo"
              ? "Fixture 演示模式展示契约示例中的已完成任务快照；不调用后端，也不模拟进度。"
              : "任务状态来自后端 AnalysisJob，通过轮询真实状态更新；不展示虚假百分比。分析失败不会自动切换为 Mock。"}
          </p>
        </div>

        {mode === "api" ? (
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <label htmlFor="analysis-base-date" className="block text-[10px] text-mist-500">
                基准日期（可选）
              </label>
              <input
                id="analysis-base-date"
                type="date"
                value={baseDate}
                onChange={(event) => onBaseDateChange(event.target.value)}
                className="mt-1 rounded-lg border border-line bg-abyss-950/60 px-2.5 py-1.5 text-xs text-mist-100"
              />
            </div>
            <button
              type="button"
              onClick={onStart}
              disabled={starting || active}
              className="rounded-lg border border-signal/40 bg-signal/10 px-3 py-1.5 text-xs font-medium text-signal transition hover:bg-signal/15 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {starting
                ? "正在提交分析任务…"
                : active
                  ? "分析进行中…"
                  : job?.status === "failed"
                    ? "重试分析"
                    : job?.status === "completed"
                      ? "重新启动分析"
                      : "启动分析"}
            </button>
            {onRefresh ? (
              <button
                type="button"
                onClick={onRefresh}
                disabled={refreshing}
                className="rounded-lg border border-line bg-abyss-850 px-3 py-1.5 text-xs text-mist-300 transition hover:border-signal/40 hover:text-signal disabled:opacity-50"
              >
                {refreshing ? "刷新中…" : "刷新状态"}
              </button>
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

      {job ? (
        <div className="mt-4 space-y-4">
          <dl className="grid gap-2 text-[11px] sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
              <dt className="text-mist-500">任务 ID / 尝试次数</dt>
              <dd className="mt-0.5 break-all font-mono text-mist-200">
                {job.id} · attempt {job.attempt}
              </dd>
            </div>
            <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
              <dt className="text-mist-500">当前步骤</dt>
              <dd className="mt-0.5 text-mist-200">
                {job.current_step ? ANALYSIS_STEP_LABELS[job.current_step] : "无（非执行中）"}
              </dd>
            </div>
            <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
              <dt className="text-mist-500">创建 / 开始时间</dt>
              <dd className="mt-0.5 font-mono text-mist-200">
                {formatTimestamp(job.created_at)} / {formatTimestamp(job.started_at)}
              </dd>
            </div>
            <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
              <dt className="text-mist-500">心跳 / 完成时间</dt>
              <dd className="mt-0.5 font-mono text-mist-200">
                {formatTimestamp(job.heartbeat_at)} / {formatTimestamp(job.completed_at)}
              </dd>
            </div>
          </dl>

          {job.status === "failed" ? (
            <div
              role="alert"
              className="rounded-lg border border-risk/35 bg-risk/5 px-3 py-2.5 text-xs leading-relaxed text-risk"
            >
              <div className="font-medium">分析任务失败</div>
              <div className="mt-1 font-mono text-[11px]">
                {job.error_code ?? "unknown_error"}: {job.error_message ?? "后端未提供安全错误信息"}
              </div>
              <p className="mt-1 text-[11px] text-mist-300">
                失败不会被静默替换为 Mock 结果；请核对后端 Provider/解析配置后使用“重试分析”。
              </p>
            </div>
          ) : null}

          <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3" aria-label="分析步骤">
            {ANALYSIS_STEP_ORDER.map((step, index) => {
              const done = isStepDone(step);
              const current = isStepActive(step);
              return (
                <li
                  key={step}
                  className={`rounded-lg border px-3 py-2.5 text-[11px] ${
                    current
                      ? "border-info/45 bg-info/10"
                      : done
                        ? "border-ok/25 bg-ok/5"
                        : "border-line/80 bg-abyss-950/35"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[10px] text-mist-500">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span
                      className={
                        current ? "text-info" : done ? "text-ok" : "text-mist-500"
                      }
                    >
                      {current ? "执行中" : done ? "已完成" : "未开始"}
                    </span>
                  </div>
                  <div className="mt-1 text-mist-100">{ANALYSIS_STEP_LABELS[step]}</div>
                  <div className="mt-1 font-mono text-[10px] text-mist-500">
                    {formatTimestamp(stepCompleted(step))}
                  </div>
                </li>
              );
            })}
          </ol>

          {job.base_date ? (
            <p className="text-[11px] text-mist-500">基准日期：{job.base_date}</p>
          ) : null}
        </div>
      ) : (
        <p className="mt-4 rounded-xl border border-dashed border-line bg-abyss-950/30 px-4 py-3 text-xs text-mist-500">
          {mode === "demo"
            ? "Fixture 示例没有分析任务。"
            : "尚未创建分析任务。上传招标文件和企业材料后点击“启动分析”。"}
        </p>
      )}
    </section>
  );
}
