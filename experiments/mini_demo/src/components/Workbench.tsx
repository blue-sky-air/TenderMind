"use client";

import { useCallback, useMemo, useState } from "react";
import type { DemoData, DocumentInfo, MatchingStatus, RequirementItem, ReviewStatus, RiskLevel } from "@/lib/types";
import { RISK_META, RISK_ORDER, STATUS_META, STATUS_ORDER } from "@/lib/labels";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { ReviewBadge, RiskBadge, StatusBadge } from "./badges";

type StatusFilter = MatchingStatus | "all";
type RiskFilter = RiskLevel | "all";

const baseFilterButton =
  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-signal";
const activeFilterButton = "border-signal/50 bg-signal/10 text-signal";
const inactiveFilterButton =
  "border-line bg-abyss-850 text-mist-300 hover:border-mist-500/50 hover:text-mist-100";

function StatCard({
  label,
  value,
  hint,
  accent,
}: {
  label: string;
  value: number | string;
  hint: string;
  accent: "neutral" | "ok" | "risk" | "signal";
}) {
  const textClass = {
    neutral: "text-mist-100",
    ok: "text-ok",
    risk: "text-risk",
    signal: "text-signal",
  }[accent];
  const barClass = {
    neutral: "bg-mist-500/60",
    ok: "bg-ok",
    risk: "bg-risk",
    signal: "bg-signal",
  }[accent];

  return (
    <div className="relative overflow-hidden rounded-xl border border-line bg-abyss-900/80 px-4 py-4">
      <span className={`absolute inset-y-0 left-0 w-0.5 ${barClass}`} aria-hidden="true" />
      <div className="text-[11px] font-medium uppercase tracking-[0.14em] text-mist-500">{label}</div>
      <div className={`mt-1.5 font-mono text-2xl font-semibold leading-none ${textClass}`}>
        {value}
      </div>
      <p className="mt-2 text-[11px] leading-relaxed text-mist-500">{hint}</p>
    </div>
  );
}

function FileChip({ document }: { document: DocumentInfo }) {
  return (
    <div
      className="flex min-w-0 items-center gap-2 rounded-lg border border-line/80 bg-abyss-950/40 px-2.5 py-2"
      title={document.file_name}
    >
      <span
        className="grid h-6 w-6 shrink-0 place-items-center rounded border border-line bg-abyss-800 font-mono text-[8px] text-mist-500"
        aria-hidden="true"
      >
        PDF
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-xs text-mist-100">{document.short_name}</div>
        <div className="truncate font-mono text-[10px] text-mist-500">
          {document.pages} 页 · {document.id}
        </div>
      </div>
      <span className="shrink-0 rounded border border-warn/25 bg-warn/5 px-1.5 py-0.5 text-[9px] text-warn">
        合成
      </span>
    </div>
  );
}

export function Workbench({ data }: { data: DemoData }) {
  const { project, dataset, documents, requirements, tasks } = data;

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [riskFilter, setRiskFilter] = useState<RiskFilter>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [reviews, setReviews] = useState<Record<string, ReviewStatus>>(() =>
    Object.fromEntries(requirements.map((requirement) => [requirement.id, requirement.initial_review_status])),
  );

  const documentMap = useMemo(
    () => new Map(documents.map((document) => [document.id, document])),
    [documents],
  );

  const statusCounts = useMemo(() => {
    const counts = Object.fromEntries(STATUS_ORDER.map((status) => [status, 0])) as Record<MatchingStatus, number>;
    for (const requirement of requirements) {
      counts[requirement.matching_status] += 1;
    }
    return counts;
  }, [requirements]);

  const riskCounts = useMemo(() => {
    const counts: Record<RiskLevel, number> = { high: 0, medium: 0, low: 0 };
    for (const requirement of requirements) {
      counts[requirement.risk_level] += 1;
    }
    return counts;
  }, [requirements]);

  const filteredRequirements = useMemo(
    () =>
      requirements.filter((requirement) => {
        const statusOk = statusFilter === "all" || requirement.matching_status === statusFilter;
        const riskOk = riskFilter === "all" || requirement.risk_level === riskFilter;
        return statusOk && riskOk;
      }),
    [requirements, statusFilter, riskFilter],
  );

  const selectedRequirement = selectedId
    ? requirements.find((requirement) => requirement.id === selectedId)
    : undefined;
  const selectedTask = selectedRequirement
    ? tasks.find((task) => task.requirement_id === selectedRequirement.id)
    : undefined;
  const selectedReview = selectedRequirement ? reviews[selectedRequirement.id] : undefined;

  const tenderDocuments = useMemo(
    () => documents.filter((document) => document.role === "tender"),
    [documents],
  );
  const enterpriseDocuments = useMemo(
    () => documents.filter((document) => document.role === "enterprise"),
    [documents],
  );

  const toggleStatusFilter = (status: StatusFilter) => {
    setStatusFilter((current) => (current === status ? "all" : status));
  };

  const toggleRiskFilter = (risk: RiskFilter) => {
    setRiskFilter((current) => (current === risk ? "all" : risk));
  };

  const clearFilters = () => {
    setStatusFilter("all");
    setRiskFilter("all");
  };

  const openRequirement = useCallback((requirementId: string) => {
    setSelectedId(requirementId);
  }, []);

  const closeDrawer = useCallback(() => {
    setSelectedId(null);
  }, []);

  const setReview = useCallback((requirementId: string, status: ReviewStatus) => {
    setReviews((current) => ({ ...current, [requirementId]: status }));
  }, []);

  const resetReview = useCallback(
    (requirementId: string) => {
      const initial = requirements.find((requirement) => requirement.id === requirementId)?.initial_review_status;
      if (initial) {
        setReviews((current) => ({ ...current, [requirementId]: initial }));
      }
    },
    [requirements],
  );

  const filtersActive = statusFilter !== "all" || riskFilter !== "all";
  const highPriorityTasks = tasks.filter((task) => task.priority === "high").length;
  const mediumPriorityTasks = tasks.filter((task) => task.priority === "medium").length;
  const confirmedCount = requirements.filter((requirement) => reviews[requirement.id] === "confirmed").length;

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-line/70 bg-abyss-950/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <div className="grid size-9 shrink-0 place-items-center rounded-lg border border-signal/40 bg-signal/10 font-mono text-sm font-bold text-signal">
              TM
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-sm font-semibold tracking-wide text-mist-100">
                <span>TenderMind</span>
                <span className="hidden whitespace-nowrap rounded border border-line px-1.5 py-0.5 font-mono text-[10px] font-normal text-mist-500 sm:inline">
                  EXP-05
                </span>
              </div>
              <div className="truncate text-[11px] text-mist-500">
                招投标符合性核查 · 核心价值链路 Mini Demo
              </div>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <span className="hidden rounded-full border border-line bg-abyss-900 px-2.5 py-1 font-mono text-[10px] text-mist-500 xl:inline-flex">
              provider: {dataset.provider}
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-warn/35 bg-warn/10 px-2.5 py-1 text-[11px] font-medium text-warn">
              <span aria-hidden="true">!</span>
              <span className="hidden sm:inline">合成演示数据 · 未执行真实 AI 分析</span>
              <span className="sm:hidden">合成演示 · 未执行真实分析</span>
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6 lg:px-8">
        <div
          role="note"
          aria-label="演示数据边界"
          className="flex items-start gap-3 rounded-xl border border-warn/30 bg-warn/5 px-4 py-3 text-sm leading-relaxed text-mist-300"
        >
          <span
            className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border border-warn/40 bg-warn/10 font-mono text-xs text-warn"
            aria-hidden="true"
          >
            !
          </span>
          <p>
            <strong className="font-semibold text-warn">合成演示数据，未执行真实 AI 分析。</strong>{" "}
            {dataset.disclaimer} 页面读取静态 fixture（{dataset.analysis_mode}），未调用模型、解析器或 OCR，也不展示虚假分析进度。
          </p>
        </div>

        <section
          aria-labelledby="project-summary-heading"
          className="relative mt-5 overflow-hidden rounded-2xl border border-line bg-abyss-900/80 shadow-[0_24px_60px_-32px_rgba(0,0,0,0.8)]"
        >
          <div
            className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-signal/60 to-transparent"
            aria-hidden="true"
          />
          <div className="border-b border-line/80 px-5 py-5 sm:px-6">
            <div className="flex flex-col gap-5 xl:flex-row xl:items-start xl:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-signal">
                  <span id="project-summary-heading">项目摘要</span>
                  <span className="text-line" aria-hidden="true">
                    /
                  </span>
                  <span className="font-mono normal-case tracking-normal text-mist-500">
                    {project.project_code}
                  </span>
                </div>
                <h1 className="mt-2 max-w-3xl text-2xl font-semibold leading-tight tracking-tight text-white sm:text-[28px]">
                  {project.name}
                </h1>
                <p className="mt-2 max-w-3xl text-sm leading-relaxed text-mist-500">
                  {project.source_note}；分析日期 {project.analysis_date}。界面所有状态与风险均来自静态 fixture。
                </p>
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-2 xl:flex-col xl:items-end">
                <span className="rounded-lg border border-warn/30 bg-warn/5 px-2.5 py-1.5 text-xs font-medium text-warn">
                  合成演示数据 · provider: {dataset.provider}
                </span>
                <span className="rounded-lg border border-line bg-abyss-950/50 px-2.5 py-1.5 font-mono text-[10px] text-mist-500">
                  {dataset.id}
                </span>
              </div>
            </div>

            <dl className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-xl border border-line/80 bg-abyss-950/35 px-3.5 py-3">
                <dt className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">采购单位</dt>
                <dd className="mt-1 text-sm text-mist-100">{project.purchaser}</dd>
              </div>
              <div className="rounded-xl border border-line/80 bg-abyss-950/35 px-3.5 py-3">
                <dt className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">投标主体</dt>
                <dd className="mt-1 text-sm text-mist-100">{project.bidder}</dd>
              </div>
              <div className="rounded-xl border border-line/80 bg-abyss-950/35 px-3.5 py-3">
                <dt className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">投标截止</dt>
                <dd className="mt-1 text-sm text-mist-100">{project.bid_deadline_label}</dd>
              </div>
              <div className="rounded-xl border border-line/80 bg-abyss-950/35 px-3.5 py-3">
                <dt className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">最高限价</dt>
                <dd className="mt-1 text-sm text-mist-100">{project.price_ceiling}</dd>
              </div>
            </dl>
          </div>

          <div className="px-5 py-5 sm:px-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-mist-100">演示文件列表</h2>
              <span className="text-[11px] text-mist-500">
                共 {documents.length} 份 · {tenderDocuments.length} 份招标文件 / {enterpriseDocuments.length} 份企业材料 · 全部标记为合成演示
              </span>
            </div>
            <div className="mt-3 grid gap-4 xl:grid-cols-[minmax(0,0.75fr)_minmax(0,2fr)]">
              <div>
                <div className="mb-2 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  招标文件
                </div>
                <div className="grid gap-2">
                  {tenderDocuments.map((document) => (
                    <FileChip key={document.id} document={document} />
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-2 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  企业材料
                </div>
                <div className="grid gap-2 sm:grid-cols-2 2xl:grid-cols-3">
                  {enterpriseDocuments.map((document) => (
                    <FileChip key={document.id} document={document} />
                  ))}
                </div>
              </div>
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-mist-500">
              未提供 2025 年度财务审计报告文件；{dataset.bbox_note}
            </p>
          </div>
        </section>

        <section aria-label="分析概况" className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label="要求总数"
            value={requirements.length}
            hint="覆盖资格、认证、财务、业绩、响应、人员、安全与报价"
            accent="neutral"
          />
          <StatCard
            label="已匹配"
            value={statusCounts.matched}
            hint={`另有 ${statusCounts.partially_matched} 项部分匹配，需要补充证据`}
            accent="ok"
          />
          <StatCard
            label="高风险"
            value={riskCounts.high}
            hint="证书过期、材料缺失、金额冲突与响应负偏离"
            accent="risk"
          />
          <StatCard
            label="后续待办"
            value={tasks.length}
            hint={`${highPriorityTasks} 项高优先 · ${mediumPriorityTasks} 项中优先 · 静态映射`}
            accent="signal"
          />
        </section>

        <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1fr)_350px]">
          <section
            aria-labelledby="matrix-heading"
            className="overflow-hidden rounded-2xl border border-line bg-abyss-900/80"
          >
            <header className="flex flex-col gap-3 border-b border-line/80 px-5 py-4 sm:flex-row sm:items-end sm:justify-between">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 id="matrix-heading" className="text-base font-semibold text-white">
                    符合性矩阵
                  </h2>
                  <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[11px] text-mist-300">
                    {filteredRequirements.length} / {requirements.length}
                  </span>
                </div>
                <p className="mt-1 text-xs text-mist-500">
                  点击任意行查看对应的要求原文、材料原文、规则结果与人工复核。
                </p>
              </div>
              {filtersActive ? (
                <button
                  type="button"
                  onClick={clearFilters}
                  className="self-start rounded-lg border border-line bg-abyss-850 px-3 py-1.5 text-xs text-mist-300 transition hover:border-signal/40 hover:text-signal sm:self-auto"
                >
                  清除筛选
                </button>
              ) : null}
            </header>

            <div className="space-y-3 border-b border-line/70 px-5 py-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="w-14 shrink-0 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  匹配状态
                </span>
                <button
                  type="button"
                  aria-pressed={statusFilter === "all"}
                  onClick={() => setStatusFilter("all")}
                  className={`${baseFilterButton} ${
                    statusFilter === "all" ? activeFilterButton : inactiveFilterButton
                  }`}
                >
                  全部
                  <span className="font-mono text-[10px] opacity-70">{requirements.length}</span>
                </button>
                {STATUS_ORDER.map((status) => {
                  const meta = STATUS_META[status];
                  const active = statusFilter === status;
                  return (
                    <button
                      key={status}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleStatusFilter(status)}
                      className={`${baseFilterButton} ${active ? activeFilterButton : inactiveFilterButton}`}
                      title={meta.hint}
                    >
                      <span aria-hidden="true" className="font-mono">
                        {meta.icon}
                      </span>
                      {meta.label}
                      <span className="font-mono text-[10px] opacity-70">{statusCounts[status]}</span>
                    </button>
                  );
                })}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="w-14 shrink-0 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  风险等级
                </span>
                <button
                  type="button"
                  aria-pressed={riskFilter === "all"}
                  onClick={() => setRiskFilter("all")}
                  className={`${baseFilterButton} ${
                    riskFilter === "all" ? activeFilterButton : inactiveFilterButton
                  }`}
                >
                  全部风险
                  <span className="font-mono text-[10px] opacity-70">{requirements.length}</span>
                </button>
                {RISK_ORDER.map((risk) => {
                  const meta = RISK_META[risk];
                  const active = riskFilter === risk;
                  return (
                    <button
                      key={risk}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleRiskFilter(risk)}
                      className={`${baseFilterButton} ${active ? activeFilterButton : inactiveFilterButton}`}
                    >
                      <span aria-hidden="true" className="font-mono">
                        {meta.icon}
                      </span>
                      {meta.label}
                      <span className="font-mono text-[10px] opacity-70">{riskCounts[risk]}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {filteredRequirements.length === 0 ? (
              <div className="px-5 py-14 text-center">
                <div className="mx-auto grid size-10 place-items-center rounded-full border border-line bg-abyss-850 font-mono text-lg text-mist-500">
                  ∅
                </div>
                <p className="mt-3 text-sm font-medium text-mist-100">没有同时符合当前筛选条件的要求</p>
                <p className="mt-1 text-xs text-mist-500">可调整匹配状态或风险等级筛选。</p>
                <button
                  type="button"
                  onClick={clearFilters}
                  className="mt-4 rounded-lg border border-signal/40 bg-signal/10 px-3 py-1.5 text-xs text-signal transition hover:bg-signal/15"
                >
                  清除筛选
                </button>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[840px] border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-line/80 bg-abyss-950/40 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                      <th scope="col" className="px-5 py-3 font-medium">
                        要求
                      </th>
                      <th scope="col" className="px-3 py-3 font-medium">
                        材料
                      </th>
                      <th scope="col" className="px-3 py-3 font-medium">
                        匹配状态
                      </th>
                      <th scope="col" className="px-3 py-3 font-medium">
                        风险
                      </th>
                      <th scope="col" className="px-5 py-3 font-medium">
                        人工复核
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredRequirements.map((requirement) => {
                      const active = selectedId === requirement.id;
                      const review = reviews[requirement.id];
                      const statusMeta = STATUS_META[requirement.matching_status];
                      return (
                        <tr
                          key={requirement.id}
                          data-testid={`req-row-${requirement.id}`}
                          tabIndex={0}
                          onClick={() => openRequirement(requirement.id)}
                          onKeyDown={(event) => {
                            if (event.key === "Enter" || event.key === " ") {
                              event.preventDefault();
                              openRequirement(requirement.id);
                            }
                          }}
                          className={`group cursor-pointer border-b border-line/50 align-top transition last:border-b-0 ${
                            active ? "bg-signal/[0.07]" : "hover:bg-abyss-800/55"
                          }`}
                        >
                          <td className="relative px-5 py-4">
                            {active ? (
                              <span
                                className="absolute inset-y-2 left-0 w-0.5 rounded-r bg-signal"
                                aria-hidden="true"
                              />
                            ) : null}
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="rounded border border-line bg-abyss-800 px-1.5 py-0.5 font-mono text-[10px] text-mist-500">
                                {requirement.id}
                              </span>
                              <span className="rounded-full bg-abyss-700/60 px-2 py-0.5 text-[10px] text-mist-300">
                                {requirement.category}
                              </span>
                              {requirement.matching_status !== "matched" ? (
                                <span className="text-[10px] text-mist-500">{requirement.issue_label}</span>
                              ) : null}
                            </div>
                            <div className="mt-1.5 font-medium text-mist-100 group-hover:text-white">
                              {requirement.title}
                            </div>
                            <div className="mt-1 max-w-md text-xs leading-relaxed text-mist-500">
                              {requirement.summary}
                            </div>
                          </td>
                          <td className="px-3 py-4 text-xs text-mist-300">
                            <div className="flex items-start gap-2">
                              <span className="mt-0.5 shrink-0 text-mist-500" aria-hidden="true">
                                ▤
                              </span>
                              <div>
                                <div className="leading-relaxed">{requirement.material_summary}</div>
                                <div className="mt-1 font-mono text-[10px] text-mist-500">
                                  {requirement.evidence.length === 0
                                    ? "0 处可引用证据"
                                    : `${requirement.evidence.length} 处证据 · 物理页码可追溯`}
                                </div>
                              </div>
                            </div>
                          </td>
                          <td className="px-3 py-4">
                            <StatusBadge
                              status={requirement.matching_status}
                              title={statusMeta.hint}
                            />
                          </td>
                          <td className="px-3 py-4">
                            <RiskBadge level={requirement.risk_level} />
                          </td>
                          <td className="px-5 py-4">
                            <ReviewBadge status={review} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-line/70 px-5 py-3 text-[11px] text-mist-500">
              <span>状态、风险与证据来自静态 fixture，未执行真实分析。</span>
              <span>点击行或使用 Enter / 空格打开证据详情</span>
            </footer>
          </section>

          <aside aria-labelledby="risk-heading" className="lg:sticky lg:top-20 lg:self-start">
            <section className="overflow-hidden rounded-2xl border border-line bg-abyss-900/80">
              <header className="border-b border-line/80 px-5 py-4">
                <div className="flex items-center justify-between gap-3">
                  <h2 id="risk-heading" className="text-base font-semibold text-white">
                    风险与待办
                  </h2>
                  <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[11px] text-mist-300">
                    {tasks.length} 项
                  </span>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-mist-500">
                  将缺失、过期、冲突与负偏离映射为可理解的后续动作。点击待办查看对应证据。
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <RiskBadge level="high" title="高优先待办" />
                  <span className="font-mono text-[11px] text-mist-300">{highPriorityTasks} 项</span>
                  <span className="text-line" aria-hidden="true">
                    /
                  </span>
                  <RiskBadge level="medium" title="中优先待办" />
                  <span className="font-mono text-[11px] text-mist-300">{mediumPriorityTasks} 项</span>
                </div>
              </header>

              <div className="divide-y divide-line/60">
                {tasks.map((task) => {
                  const linkedRequirement = requirements.find(
                    (requirement) => requirement.id === task.requirement_id,
                  );
                  return (
                    <button
                      key={task.id}
                      type="button"
                      data-testid={`task-${task.id}`}
                      onClick={() => openRequirement(task.requirement_id)}
                      className="block w-full px-5 py-4 text-left transition hover:bg-abyss-800/55"
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <RiskBadge level={task.priority} />
                        <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[10px] text-mist-300">
                          {task.task_type}
                        </span>
                        <span className="font-mono text-[10px] text-mist-500">{task.requirement_id}</span>
                      </div>
                      <div className="mt-2 text-sm font-medium leading-snug text-mist-100">
                        {task.title}
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-mist-500">{task.description}</p>
                      <div className="mt-2 flex items-center justify-between gap-2 text-[11px]">
                        <span className="text-mist-500">
                          {linkedRequirement ? linkedRequirement.title : "查看关联要求"}
                        </span>
                        <span className="shrink-0 text-signal">查看证据 →</span>
                      </div>
                    </button>
                  );
                })}
              </div>

              <div className="space-y-3 border-t border-line/80 bg-abyss-950/35 px-5 py-4">
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-mist-500">本地复核进度</span>
                  <span className="font-mono text-mist-300">
                    {confirmedCount} / {requirements.length} 已确认
                  </span>
                </div>
                <p className="text-[11px] leading-relaxed text-mist-500">
                  复核操作仅改变本地原型状态，不持久化；刷新后恢复 fixture 初始值。
                </p>
                <div className="rounded-lg border border-line/80 bg-abyss-900/70 px-3 py-2.5 text-[11px] leading-relaxed text-mist-500">
                  <span className="font-medium text-mist-300">边界提醒：</span>
                  “材料缺失”只表示当前材料集中未找到证据，不能表述为企业实际不具备资格。
                </div>
              </div>
            </section>
          </aside>
        </div>

        <footer className="mt-8 flex flex-wrap items-center justify-between gap-2 border-t border-line/60 py-5 text-[11px] text-mist-500">
          <span>TenderMind · EXP-05 核心价值链路 Mini Demo · 合成演示数据</span>
          <span className="font-mono">
            fixture: {dataset.id} · schema {data.schema_version}
          </span>
        </footer>
      </main>

      {selectedRequirement && selectedReview ? (
        <EvidenceDrawer
          requirement={selectedRequirement}
          documentMap={documentMap}
          task={selectedTask}
          review={selectedReview}
          enterpriseDocumentCount={enterpriseDocuments.length}
          onSetReview={setReview}
          onResetReview={resetReview}
          onClose={closeDrawer}
        />
      ) : null}
    </div>
  );
}
