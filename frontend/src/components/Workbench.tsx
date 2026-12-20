"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import type {
  BundleData,
  Document,
  MatchResult,
  MatchReviewRequest,
  MatchStatus,
  RequirementCategory,
  RiskSeverity,
} from "@/lib/types";
import {
  CATEGORY_META,
  CATEGORY_ORDER,
  DATA_ORIGIN_META,
  SEVERITY_META,
  SEVERITY_ORDER,
  STATUS_META,
  STATUS_ORDER,
  TASK_STATUS_LABELS,
} from "@/lib/labels";
import {
  buildRequirementRows,
  formatTimestamp,
  getPrintedPageNumber,
  sortRisks,
  statusCountsForRows,
  summarizeProviders,
} from "@/lib/viewModel";
import { EvidenceDrawer } from "./EvidenceDrawer";
import {
  DataOriginBadge,
  ParseStatusBadge,
  ReviewBadge,
  RiskBadge,
  StatusBadge,
  TaskPriorityBadge,
} from "./badges";
import { ProviderBadge } from "./EvidenceSourceCard";
import { AppHeader, DemoModeBanner, SiteFooter } from "./Shell";

type StatusFilter = MatchStatus | "all";
type RiskFilter = RiskSeverity | "all";
type CategoryFilter = RequirementCategory | "all";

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

function DefaultDocumentList({ documents }: { documents: Document[] }) {
  const tender = documents.filter((document) => document.document_role === "tender");
  const enterprise = documents.filter(
    (document) => document.document_role === "enterprise_material",
  );
  const renderGroup = (title: string, items: Document[]) => (
    <div>
      <div className="mb-2 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
        {title}
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {items.length === 0 ? (
          <p className="rounded-lg border border-dashed border-line bg-abyss-950/30 px-3 py-2 text-[11px] text-mist-500">
            无文件
          </p>
        ) : (
          items.map((document) => (
            <div
              key={document.id}
              title={document.file_name}
              className="flex min-w-0 items-center gap-2 rounded-lg border border-line/80 bg-abyss-950/40 px-2.5 py-2"
            >
              <span
                className="grid h-6 w-6 shrink-0 place-items-center rounded border border-line bg-abyss-800 font-mono text-[8px] text-mist-500"
                aria-hidden="true"
              >
                PDF
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs text-mist-100">{document.file_name}</div>
                <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px] text-mist-500">
                  <span className="font-mono">{document.id}</span>
                  <span>{document.page_count ? `${document.page_count} 页` : "页数未知"}</span>
                  <DataOriginBadge origin={document.data_origin} />
                  <ParseStatusBadge status={document.parse_status} />
                  <span
                    className={
                      document.external_processing_allowed ? "text-warn" : "text-mist-500"
                    }
                  >
                    {document.external_processing_allowed ? "允许外发" : "禁止外发"}
                  </span>
                </div>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-mist-100">文件与解析状态</h2>
        <span className="text-[11px] text-mist-500">
          共 {documents.length} 份 · {tender.length} 份招标文件 / {enterprise.length} 份企业材料
        </span>
      </div>
      {renderGroup("招标文件", tender)}
      {renderGroup("企业材料", enterprise)}
    </div>
  );
}

export function Workbench({
  bundle,
  mode,
  onReview,
  analysisSlot,
  documentsSlot,
}: {
  bundle: BundleData;
  mode: "api" | "demo";
  onReview?: (matchId: string, request: MatchReviewRequest) => Promise<MatchResult>;
  analysisSlot?: ReactNode;
  documentsSlot?: ReactNode;
}) {
  const { project, documents, risks, tasks, provider_runs } = bundle;
  const [matches, setMatches] = useState<MatchResult[]>(bundle.matches);
  const [categoryFilter, setCategoryFilter] = useState<CategoryFilter>("all");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [riskFilter, setRiskFilter] = useState<RiskFilter>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    setMatches(bundle.matches);
  }, [bundle.matches]);

  const rows = useMemo(
    () =>
      buildRequirementRows({
        requirements: bundle.requirements,
        matches,
        risks,
        tasks,
      }),
    [bundle.requirements, matches, risks, tasks],
  );

  const documentMap = useMemo(
    () => new Map(documents.map((document) => [document.id, document])),
    [documents],
  );

  const categoryCounts = useMemo(() => {
    const counts: Record<RequirementCategory, number> = {
      qualification: 0,
      business: 0,
      technical: 0,
      scoring: 0,
      submission: 0,
    };
    for (const requirement of bundle.requirements) {
      counts[requirement.category] += 1;
    }
    return counts;
  }, [bundle.requirements]);

  const statusCounts = useMemo(() => statusCountsForRows(rows), [rows]);

  const riskCounts = useMemo(() => {
    const counts: Record<RiskSeverity, number> = {
      critical: 0,
      high: 0,
      medium: 0,
      low: 0,
      info: 0,
    };
    for (const row of rows) {
      for (const severity of row.severities) {
        counts[severity] += 1;
      }
    }
    return counts;
  }, [rows]);

  const filteredRows = useMemo(
    () =>
      rows.filter((row) => {
        const categoryOk =
          categoryFilter === "all" || row.requirement.category === categoryFilter;
        const statusOk =
          statusFilter === "all" || row.match?.status === statusFilter;
        const riskOk =
          riskFilter === "all" || row.severities.includes(riskFilter);
        return categoryOk && statusOk && riskOk;
      }),
    [rows, categoryFilter, statusFilter, riskFilter],
  );

  const selectedRow = selectedId
    ? rows.find((row) => row.requirement.id === selectedId)
    : undefined;

  const providerSummaries = useMemo(() => summarizeProviders(matches), [matches]);
  const sortedRisks = useMemo(() => sortRisks(risks), [risks]);
  const requirementById = useMemo(
    () => new Map(bundle.requirements.map((requirement) => [requirement.id, requirement])),
    [bundle.requirements],
  );
  const riskRequirementId = useMemo(
    () => new Map(risks.map((risk) => [risk.id, risk.requirement_id])),
    [risks],
  );

  const openRequirement = useCallback((requirementId: string) => {
    setSelectedId(requirementId);
  }, []);
  const closeDrawer = useCallback(() => setSelectedId(null), []);

  const handleSubmitReview = useCallback(
    async (request: MatchReviewRequest) => {
      const match = selectedRow?.match;
      if (!match) {
        throw new Error("尚未生成匹配结果，无法提交人工复核。");
      }
      let updated: MatchResult;
      if (mode === "api") {
        if (!onReview) {
          throw new Error("后端复核接口未接入。");
        }
        updated = await onReview(match.id, request);
      } else {
        updated = {
          ...match,
          review_status: request.review_status,
          review_note: request.review_note ?? null,
          reviewed_at: new Date().toISOString(),
        };
      }
      setMatches((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
    },
    [mode, onReview, selectedRow],
  );

  const filtersActive =
    categoryFilter !== "all" || statusFilter !== "all" || riskFilter !== "all";
  const clearFilters = () => {
    setCategoryFilter("all");
    setStatusFilter("all");
    setRiskFilter("all");
  };

  const highPriorityTasks = tasks.filter((task) => task.priority === "high").length;
  const mediumPriorityTasks = tasks.filter((task) => task.priority === "medium").length;
  const confirmedCount = rows.filter((row) => row.match?.review_status === "confirmed").length;
  const matchedCount = statusCounts.matched;
  const highRiskRowCount = rows.filter(
    (row) => row.highestSeverity === "critical" || row.highestSeverity === "high",
  ).length;
  const allowedExternalCount = documents.filter(
    (document) => document.external_processing_allowed,
  ).length;
  const originCounts = documents.reduce<Record<string, number>>((acc, document) => {
    acc[document.data_origin] = (acc[document.data_origin] ?? 0) + 1;
    return acc;
  }, {});

  const toggleStatusFilter = (status: StatusFilter) => {
    setStatusFilter((current) => (current === status ? "all" : status));
  };
  const toggleRiskFilter = (risk: RiskFilter) => {
    setRiskFilter((current) => (current === risk ? "all" : risk));
  };
  const toggleCategoryFilter = (category: CategoryFilter) => {
    setCategoryFilter((current) => (current === category ? "all" : category));
  };

  const resolveTaskRequirement = (requirementId: string | null, riskId: string | null) =>
    requirementId ?? (riskId ? riskRequirementId.get(riskId) ?? null : null);

  return (
    <div className="min-h-screen">
      <AppHeader
        mode={mode}
        right={
          providerSummaries.length > 0 ? (
            <span className="hidden rounded-full border border-line bg-abyss-900 px-2.5 py-1 font-mono text-[10px] text-mist-500 xl:inline-flex">
              provider: {providerSummaries[0].provider} / {providerSummaries[0].model}
            </span>
          ) : null
        }
      />

      <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6 lg:px-8">
        {mode === "demo" ? <DemoModeBanner /> : null}

        <section
          aria-labelledby="project-summary-heading"
          className={`relative overflow-hidden rounded-2xl border border-line bg-abyss-900/80 shadow-[0_24px_60px_-32px_rgba(0,0,0,0.8)] ${
            mode === "demo" ? "mt-5" : ""
          }`}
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
                    {project.project_code ?? "未填写项目编号"}
                  </span>
                </div>
                <h1 className="mt-2 max-w-3xl text-2xl font-semibold leading-tight tracking-tight text-white sm:text-[28px]">
                  {project.name}
                </h1>
                <p className="mt-2 max-w-3xl text-sm leading-relaxed text-mist-500">
                  {project.description ?? "暂无项目描述。"}
                </p>
                <dl className="mt-4 grid gap-2 text-xs sm:grid-cols-2 xl:grid-cols-4">
                  <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
                    <dt className="text-[10px] uppercase tracking-[0.12em] text-mist-500">采购单位</dt>
                    <dd className="mt-1 text-mist-100">{project.purchaser ?? "未填写"}</dd>
                  </div>
                  <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
                    <dt className="text-[10px] uppercase tracking-[0.12em] text-mist-500">项目编号</dt>
                    <dd className="mt-1 break-all font-mono text-mist-100">
                      {project.project_code ?? "未填写"}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
                    <dt className="text-[10px] uppercase tracking-[0.12em] text-mist-500">创建时间</dt>
                    <dd className="mt-1 font-mono text-mist-100">
                      {formatTimestamp(project.created_at)}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-line/80 bg-abyss-950/35 px-3 py-2">
                    <dt className="text-[10px] uppercase tracking-[0.12em] text-mist-500">更新时间</dt>
                    <dd className="mt-1 font-mono text-mist-100">
                      {formatTimestamp(project.updated_at)}
                    </dd>
                  </div>
                </dl>
              </div>
              <div className="flex shrink-0 flex-col items-start gap-2 xl:items-end">
                <span className="rounded-lg border border-line bg-abyss-950/50 px-2.5 py-1.5 font-mono text-[10px] text-mist-500">
                  project_id: {project.id}
                </span>
                <span className="text-[11px] text-mist-500">
                  外发许可：{allowedExternalCount} 份允许 / {documents.length - allowedExternalCount} 份禁止
                </span>
              </div>
            </div>

            <div className="mt-5 space-y-2 rounded-xl border border-line/80 bg-abyss-950/30 px-4 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  数据来源
                </span>
                {documents.length === 0 ? (
                  <span className="text-[11px] text-mist-500">暂无文档</span>
                ) : (
                  (Object.keys(DATA_ORIGIN_META) as Array<keyof typeof DATA_ORIGIN_META>).map(
                    (origin) =>
                      originCounts[origin] ? (
                        <span key={origin} className="inline-flex items-center gap-1.5">
                          <DataOriginBadge origin={origin} />
                          <span className="font-mono text-[10px] text-mist-500">
                            × {originCounts[origin]}
                          </span>
                        </span>
                      ) : null,
                  )
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  Provider 标识
                </span>
                {providerSummaries.length === 0 ? (
                  <span className="text-[11px] text-mist-500">尚无匹配结果，因此没有 Provider 元数据。</span>
                ) : (
                  providerSummaries.map((summary) => (
                    <span key={`${summary.provider}-${summary.model}-${summary.promptVersion}`} className="inline-flex items-center gap-1.5">
                      <ProviderBadge
                        provider={summary.provider}
                        model={summary.model}
                        promptVersion={summary.promptVersion}
                      />
                      <span className="font-mono text-[10px] text-mist-500">× {summary.count}</span>
                    </span>
                  ))
                )}
                {provider_runs.length > 0 ? (
                  <span className="text-[10px] text-mist-500">
                    ProviderRun 记录 {provider_runs.length} 条（call_count 合计{" "}
                    {provider_runs.reduce((sum, run) => sum + run.call_count, 0)}）
                  </span>
                ) : null}
              </div>
            </div>
          </div>

          {analysisSlot ? <div className="border-b border-line/80 px-5 py-5 sm:px-6">{analysisSlot}</div> : null}

          <div className="px-5 py-5 sm:px-6">
            {documentsSlot ?? <DefaultDocumentList documents={documents} />}
            <p className="mt-3 text-[11px] leading-relaxed text-mist-500">
              证据引用统一使用 PDF 物理页码（从 1 开始）与已持久化 block_ids；Phase 1 仅展示原文、页码与 block，不制作 PDF 页面截图或 bbox 高亮。
            </p>
          </div>
        </section>

        <section aria-label="分析概况" className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label="要求总数"
            value={rows.length}
            hint={`资格 ${categoryCounts.qualification} · 商务 ${categoryCounts.business} · 技术 ${categoryCounts.technical} · 评分 ${categoryCounts.scoring} · 提交 ${categoryCounts.submission}`}
            accent="neutral"
          />
          <StatCard
            label="已匹配"
            value={matchedCount}
            hint={`材料缺失 ${statusCounts.missing} · 已过期 ${statusCounts.expired} · 不一致 ${statusCounts.mismatch} · 待复核 ${statusCounts.pending_review}`}
            accent="ok"
          />
          <StatCard
            label="高风险要求"
            value={highRiskRowCount}
            hint={`共 ${risks.length} 条风险记录；critical/high 要求优先人工复核`}
            accent="risk"
          />
          <StatCard
            label="后续待办"
            value={tasks.length}
            hint={`${highPriorityTasks} 项高优先 · ${mediumPriorityTasks} 项中优先 · 来自真实任务结果`}
            accent="signal"
          />
        </section>

        <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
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
                    {filteredRows.length} / {rows.length}
                  </span>
                </div>
                <p className="mt-1 text-xs text-mist-500">
                  点击任意行查看该要求独立的原文、材料证据、block、规则结果与人工复核。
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
              <div role="group" aria-label="按要求类别筛选" className="flex flex-wrap items-center gap-2">
                <span className="w-14 shrink-0 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  要求类别
                </span>
                <button
                  type="button"
                  aria-pressed={categoryFilter === "all"}
                  onClick={() => setCategoryFilter("all")}
                  className={`${baseFilterButton} ${
                    categoryFilter === "all" ? activeFilterButton : inactiveFilterButton
                  }`}
                >
                  全部
                  <span className="font-mono text-[10px] opacity-70">{rows.length}</span>
                </button>
                {CATEGORY_ORDER.map((category) => {
                  const active = categoryFilter === category;
                  return (
                    <button
                      key={category}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleCategoryFilter(category)}
                      className={`${baseFilterButton} ${active ? activeFilterButton : inactiveFilterButton}`}
                    >
                      {CATEGORY_META[category].label}
                      <span className="font-mono text-[10px] opacity-70">
                        {categoryCounts[category]}
                      </span>
                    </button>
                  );
                })}
              </div>
              <div role="group" aria-label="按匹配状态筛选" className="flex flex-wrap items-center gap-2">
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
                  <span className="font-mono text-[10px] opacity-70">{rows.length}</span>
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
                      <span className="font-mono text-[10px] opacity-70">
                        {statusCounts[status]}
                      </span>
                    </button>
                  );
                })}
              </div>
              <div role="group" aria-label="按风险等级筛选" className="flex flex-wrap items-center gap-2">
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
                  <span className="font-mono text-[10px] opacity-70">{rows.length}</span>
                </button>
                {SEVERITY_ORDER.map((severity) => {
                  const meta = SEVERITY_META[severity];
                  const active = riskFilter === severity;
                  return (
                    <button
                      key={severity}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleRiskFilter(severity)}
                      className={`${baseFilterButton} ${active ? activeFilterButton : inactiveFilterButton}`}
                      title={meta.hint}
                    >
                      <span aria-hidden="true" className="font-mono">
                        {meta.icon}
                      </span>
                      {meta.label}
                      <span className="font-mono text-[10px] opacity-70">
                        {riskCounts[severity]}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {filteredRows.length === 0 ? (
              <div className="px-5 py-14 text-center">
                <div className="mx-auto grid size-10 place-items-center rounded-full border border-line bg-abyss-850 font-mono text-lg text-mist-500">
                  ∅
                </div>
                <p className="mt-3 text-sm font-medium text-mist-100">
                  没有同时符合当前筛选条件的要求
                </p>
                <p className="mt-1 text-xs text-mist-500">可调整类别、匹配状态或风险等级筛选。</p>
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
                <table className="w-full min-w-[900px] border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-line/80 bg-abyss-950/40 text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                      <th scope="col" className="px-5 py-3 font-medium">
                        要求
                      </th>
                      <th scope="col" className="px-3 py-3 font-medium">
                        材料证据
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
                    {filteredRows.map((row) => {
                      const requirement = row.requirement;
                      const match = row.match;
                      const active = selectedId === requirement.id;
                      const evidenceFiles = match
                        ? Array.from(
                            new Set(
                              match.evidence.map(
                                (evidence) =>
                                  documentMap.get(evidence.document_id)?.file_name ??
                                  evidence.document_id,
                              ),
                            ),
                          )
                        : [];
                      return (
                        <tr
                          key={requirement.id}
                          data-testid={`req-row-${requirement.id}`}
                          tabIndex={0}
                          aria-label={`${requirement.id} ${requirement.name}`}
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
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="rounded border border-line bg-abyss-800 px-1.5 py-0.5 font-mono text-[10px] text-mist-500">
                                {requirement.id}
                              </span>
                              <span className="rounded-full bg-abyss-700/60 px-2 py-0.5 text-[10px] text-mist-300">
                                {CATEGORY_META[requirement.category].label}
                              </span>
                              <span className="rounded-full border border-line px-2 py-0.5 text-[10px] text-mist-500">
                                {requirement.mandatory ? "强制" : "非强制 / 条件项"}
                              </span>
                            </div>
                            <div className="mt-1.5 font-medium text-mist-100 group-hover:text-white">
                              {requirement.name}
                            </div>
                            <div className="mt-1 max-w-md text-xs leading-relaxed text-mist-500">
                              {requirement.description}
                            </div>
                          </td>
                          <td className="px-3 py-4 text-xs text-mist-300">
                            <div className="flex items-start gap-2">
                              <span className="mt-0.5 shrink-0 text-mist-500" aria-hidden="true">
                                ▤
                              </span>
                              <div>
                                {match && match.evidence.length > 0 ? (
                                  <>
                                    <div className="leading-relaxed">
                                      {evidenceFiles.length > 0
                                        ? evidenceFiles.join("、")
                                        : "存在可引用证据"}
                                    </div>
                                    <div className="mt-1 font-mono text-[10px] text-mist-500">
                                      {match.evidence.length} 处证据 · 物理页码可追溯
                                    </div>
                                  </>
                                ) : match?.status === "missing" ? (
                                  <>
                                    <div className="leading-relaxed">
                                      当前上传材料中未找到证据
                                    </div>
                                    <div className="mt-1 text-[10px] text-warn">
                                      仅表示材料缺失，不代表企业实际不合格
                                    </div>
                                  </>
                                ) : (
                                  <>
                                    <div className="leading-relaxed">0 处可引用证据</div>
                                    <div className="mt-1 text-[10px] text-warn">
                                      需人工复核，不会伪造证据
                                    </div>
                                  </>
                                )}
                              </div>
                            </div>
                          </td>
                          <td className="px-3 py-4">
                            {match ? (
                              <StatusBadge status={match.status} />
                            ) : (
                              <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[11px] text-mist-500">
                                待分析
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-4">
                            {row.highestSeverity ? (
                              <span className="inline-flex flex-wrap items-center gap-1.5">
                                <RiskBadge severity={row.highestSeverity} />
                                {row.severities.length > 1 ? (
                                  <span className="font-mono text-[10px] text-mist-500">
                                    +{row.severities.length - 1}
                                  </span>
                                ) : null}
                              </span>
                            ) : (
                              <span className="text-[11px] text-mist-500">无风险</span>
                            )}
                          </td>
                          <td className="px-5 py-4">
                            {match ? (
                              <ReviewBadge status={match.review_status} />
                            ) : (
                              <span className="text-[11px] text-mist-500">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-line/70 px-5 py-3 text-[11px] text-mist-500">
              <span>
                {mode === "demo"
                  ? "状态、风险与证据来自 P1-00 共享契约示例，未执行真实分析。"
                  : "状态、风险与证据来自后端 API 的持久化分析结果。"}
              </span>
              <span>点击行或使用 Enter / 空格打开证据详情</span>
            </footer>
          </section>

          <aside aria-labelledby="risk-heading" className="space-y-4 lg:sticky lg:top-20 lg:self-start">
            <section className="overflow-hidden rounded-2xl border border-line bg-abyss-900/80">
              <header className="border-b border-line/80 px-5 py-4">
                <div className="flex items-center justify-between gap-3">
                  <h2 id="risk-heading" className="text-base font-semibold text-white">
                    风险与待办
                  </h2>
                  <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[11px] text-mist-300">
                    {sortedRisks.length} 风险 · {tasks.length} 待办
                  </span>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-mist-500">
                  将缺失、过期、不一致与待复核转换为可追踪动作；点击条目查看对应要求与证据。
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <TaskPriorityBadge priority="high" />
                  <span className="font-mono text-[11px] text-mist-300">{highPriorityTasks} 项</span>
                  <span className="text-line" aria-hidden="true">
                    /
                  </span>
                  <TaskPriorityBadge priority="medium" />
                  <span className="font-mono text-[11px] text-mist-300">{mediumPriorityTasks} 项</span>
                </div>
              </header>

              <div className="border-b border-line/70 bg-abyss-950/25 px-5 py-3">
                <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  风险列表
                </div>
                <div className="mt-2 space-y-2">
                  {sortedRisks.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-line/80 px-3 py-2 text-[11px] text-mist-500">
                      当前没有风险记录。
                    </p>
                  ) : (
                    sortedRisks.map((risk) => {
                      const linked = requirementById.get(risk.requirement_id);
                      return (
                        <button
                          key={risk.id}
                          type="button"
                          data-testid={`risk-${risk.id}`}
                          onClick={() => openRequirement(risk.requirement_id)}
                          className="block w-full rounded-lg border border-line/70 bg-abyss-900/60 px-3 py-2.5 text-left transition hover:border-signal/30 hover:bg-abyss-800/55"
                        >
                          <div className="flex flex-wrap items-center gap-1.5">
                            <RiskBadge severity={risk.severity} />
                            <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 font-mono text-[10px] text-mist-300">
                              {risk.risk_type}
                            </span>
                            <span className="font-mono text-[10px] text-mist-500">
                              {risk.requirement_id}
                            </span>
                          </div>
                          <p className="mt-2 text-xs leading-relaxed text-mist-200">
                            {risk.description}
                          </p>
                          <p className="mt-1 text-[11px] leading-relaxed text-mist-500">
                            建议：{risk.suggestion}
                          </p>
                          {linked ? (
                            <p className="mt-1 text-[10px] text-signal">关联要求：{linked.name} →</p>
                          ) : null}
                        </button>
                      );
                    })
                  )}
                </div>
              </div>

              <div className="border-b border-line/70 px-5 py-3">
                <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-mist-500">
                  待办列表
                </div>
                <div className="mt-2 space-y-2">
                  {tasks.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-line/80 px-3 py-2 text-[11px] text-mist-500">
                      当前没有待办记录。
                    </p>
                  ) : (
                    tasks.map((task) => {
                      const targetRequirementId = resolveTaskRequirement(
                        task.requirement_id,
                        task.risk_id,
                      );
                      const linkedRequirement = targetRequirementId
                        ? requirementById.get(targetRequirementId)
                        : undefined;
                      return (
                        <button
                          key={task.id}
                          type="button"
                          data-testid={`task-${task.id}`}
                          disabled={!targetRequirementId}
                          onClick={() => {
                            if (targetRequirementId) openRequirement(targetRequirementId);
                          }}
                          className="block w-full rounded-lg border border-line/70 bg-abyss-900/60 px-3 py-2.5 text-left transition hover:border-signal/30 hover:bg-abyss-800/55 disabled:cursor-default disabled:opacity-70"
                        >
                          <div className="flex flex-wrap items-center gap-1.5">
                            <TaskPriorityBadge priority={task.priority} />
                            <span className="rounded-full border border-line bg-abyss-800 px-2 py-0.5 text-[10px] text-mist-300">
                              {TASK_STATUS_LABELS[task.status]}
                            </span>
                            {targetRequirementId ? (
                              <span className="font-mono text-[10px] text-mist-500">
                                {targetRequirementId}
                              </span>
                            ) : null}
                          </div>
                          <div className="mt-2 text-sm font-medium leading-snug text-mist-100">
                            {task.title}
                          </div>
                          <p className="mt-1 text-xs leading-relaxed text-mist-500">
                            {task.description}
                          </p>
                          <div className="mt-2 flex items-center justify-between gap-2 text-[11px]">
                            <span className="text-mist-500">
                              {linkedRequirement ? linkedRequirement.name : "查看关联风险"}
                            </span>
                            {targetRequirementId ? (
                              <span className="shrink-0 text-signal">查看证据 →</span>
                            ) : null}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>

              <div className="space-y-3 bg-abyss-950/35 px-5 py-4">
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-mist-500">人工复核进度</span>
                  <span className="font-mono text-mist-300">
                    {confirmedCount} / {rows.length} 已确认
                  </span>
                </div>
                <p className="text-[11px] leading-relaxed text-mist-500">
                  {mode === "api"
                    ? "复核操作会提交到后端并持久化，刷新页面后恢复已保存结果。"
                    : "Fixture 演示模式：复核仅改变本地状态，刷新后恢复契约示例初始值。"}
                </p>
                <div className="rounded-lg border border-line/80 bg-abyss-900/70 px-3 py-2.5 text-[11px] leading-relaxed text-mist-500">
                  <span className="font-medium text-mist-300">边界提醒：</span>
                  “材料缺失”只表示当前上传材料中未找到证据，不能表述为企业实际不具备资格或不合格。
                </div>
              </div>
            </section>
          </aside>
        </div>

        <SiteFooter />
      </main>

      {selectedRow ? (
        <EvidenceDrawer
          key={selectedRow.requirement.id}
          row={selectedRow}
          documentMap={documentMap}
          mode={mode}
          printedPageLookup={(documentId, pageNumber) =>
            getPrintedPageNumber(bundle, documentId, pageNumber)
          }
          onSubmitReview={handleSubmitReview}
          onClose={closeDrawer}
        />
      ) : null}
    </div>
  );
}
