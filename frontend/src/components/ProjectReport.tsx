"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { ArrowLeft, FileText, Printer, ShieldAlert } from "lucide-react";
import type {
  AnalysisJob,
  BundleData,
  Document,
  EvidenceRef,
  MatchStatus,
  Risk,
  RequirementCategory,
} from "@/lib/types";
import { errorCode, errorMessage, loadProjectBundle } from "@/lib/api";
import {
  bundleFromAnalysis,
  demoProjectDescription,
  isDemoMode,
  loadDemoAnalysisBundle,
} from "@/lib/demo";
import {
  ANALYSIS_STATUS_META,
  CATEGORY_META,
  CATEGORY_ORDER,
  DATA_ORIGIN_META,
  DOCUMENT_ROLE_LABELS,
  MATERIAL_TYPE_LABELS,
  RISK_STATUS_META,
  STATUS_ORDER,
  TASK_STATUS_LABELS,
  riskStatusOf,
  riskTypeLabel,
  ruleTypeLabel,
} from "@/lib/labels";
import {
  buildRequirementRows,
  formatTimestamp,
  severityRank,
  statusCountsForRows,
  type RequirementRow,
} from "@/lib/viewModel";
import {
  DataOriginBadge,
  ReviewBadge,
  RiskBadge,
  RiskStatusBadge,
  RuleBadge,
  StatusBadge,
  TaskPriorityBadge,
  TaskStatusBadge,
} from "./badges";
import { AppHeader, DemoModeBanner, ErrorPanel, LoadingPanel, SiteFooter } from "./Shell";
import { Button, buttonVariants } from "./ui/Button";

interface LoadError {
  code: string;
  message: string;
}

function ReportSection({
  id,
  index,
  title,
  description,
  children,
}: {
  id: string;
  index: string;
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section
      data-testid={`report-section-${id}`}
      aria-labelledby={`report-${id}-heading`}
      className="report-section border-t border-line pt-7 first:border-t-0 first:pt-0"
    >
      <div className="flex items-start gap-3">
        <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg border border-accent/25 bg-accent/10 font-mono text-xs font-semibold text-accent-strong">
          {index}
        </span>
        <div className="min-w-0">
          <h2 id={`report-${id}-heading`} className="text-lg font-semibold text-ink">
            {title}
          </h2>
          {description ? (
            <p className="mt-1 text-xs leading-relaxed text-ink-faint">{description}</p>
          ) : null}
        </div>
      </div>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function EmptyNote({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-xl border border-dashed border-line-strong bg-canvas/35 px-4 py-4 text-xs text-ink-faint">
      {children}
    </p>
  );
}

function ReportStat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border border-line bg-canvas/40 px-3 py-3">
      <div className="text-xs text-ink-faint">{label}</div>
      <div className="mt-1.5 text-xl font-semibold tabular-nums text-ink">{value}</div>
    </div>
  );
}

function RequirementDetailCard({
  row,
  documentMap,
  showCategory = false,
}: {
  row: RequirementRow;
  documentMap: Map<string, Document>;
  showCategory?: boolean;
}) {
  const { requirement, match } = row;
  const sourceDocument = documentMap.get(requirement.source.document_id);
  return (
    <div className="rounded-xl border border-line bg-canvas/40 px-4 py-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {showCategory ? (
              <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-ink-muted">
                {CATEGORY_META[requirement.category].label}
              </span>
            ) : null}
            <span className="rounded-full border border-line px-2 py-0.5 text-ink-faint">
              {requirement.mandatory ? "强制要求" : "非强制 / 条件项"}
            </span>
            <span className="text-ink-faint">
              来源：{sourceDocument?.file_name ?? requirement.source.document_id} · 物理第{" "}
              {requirement.source.page_number} 页
            </span>
          </div>
          <h3 className="mt-1.5 text-sm font-semibold text-ink">{requirement.name}</h3>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {match ? (
            <StatusBadge status={match.status} />
          ) : (
            <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-faint">
              待分析
            </span>
          )}
          {row.highestSeverity ? <RiskBadge severity={row.highestSeverity} /> : null}
          {match ? <ReviewBadge status={match.review_status} /> : null}
        </div>
      </div>

      <p className="mt-2 text-xs leading-relaxed text-ink-muted">{requirement.description}</p>

      {match ? (
        <>
          <p className="mt-2 text-xs leading-relaxed text-ink-muted">
            <span className="font-medium text-ink">匹配说明：</span>
            {match.reasoning}
          </p>
          {match.evidence.length > 0 ? (
            <div className="mt-2.5 space-y-1.5">
              <div className="text-xs font-medium text-ink">材料证据</div>
              {match.evidence.map((evidence, index) => {
                const document = documentMap.get(evidence.document_id);
                return (
                  <blockquote
                    key={`${evidence.document_id}-${evidence.page_number}-${index}`}
                    className="rounded-r-lg border-l-2 border-accent/50 bg-surface/70 px-3 py-2 text-xs leading-relaxed text-ink-muted"
                  >
                    <div className="mb-1 text-ink-faint">
                      {document?.file_name ?? evidence.document_id} · 物理第{" "}
                      {evidence.page_number} 页
                    </div>
                    {evidence.source_text}
                  </blockquote>
                );
              })}
            </div>
          ) : (
            <p className="mt-2 text-xs text-ink-faint">未找到可引用材料证据。</p>
          )}
          {match.rule_results.length > 0 ? (
            <div className="mt-2.5 space-y-1.5">
              <div className="text-xs font-medium text-ink">规则校验</div>
              {match.rule_results.map((rule, index) => (
                <div
                  key={`${rule.rule_type}-${index}`}
                  className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-line/80 px-2.5 py-2 text-xs"
                >
                  <div className="min-w-0 leading-relaxed">
                    <span className="text-ink">{ruleTypeLabel(rule.rule_type)}：</span>
                    <span className="text-ink-muted">{rule.reason}</span>
                  </div>
                  <RuleBadge result={rule.result} />
                </div>
              ))}
            </div>
          ) : null}
        </>
      ) : (
        <p className="mt-2 text-xs text-ink-faint">尚未生成匹配结果。</p>
      )}
    </div>
  );
}

interface EvidenceIndexEntry {
  key: string;
  documentId: string;
  fileName: string;
  pageNumber: number;
  blockIds: string[];
  sourceText: string;
  usages: string[];
}

export function ProjectReport({
  projectId,
  demoMode,
}: {
  projectId: string;
  demoMode?: boolean;
}) {
  const mode: "api" | "demo" = (demoMode ?? isDemoMode()) ? "demo" : "api";
  const [bundle, setBundle] = useState<BundleData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<LoadError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [generatedAt, setGeneratedAt] = useState("—");

  useEffect(() => {
    setGeneratedAt(formatTimestamp(new Date().toISOString()));
  }, []);

  useEffect(() => {
    if (mode === "demo") {
      let cancelled = false;
      setLoading(true);
      setLoadError(null);
      loadDemoAnalysisBundle()
        .then((demo) => {
          if (cancelled) return;
          if (projectId !== demo.project.id) {
            setBundle(null);
            setLoadError({
              code: "fixture_project_unknown",
              message: "演示模式仅内置示例项目，未请求后端且未自动切换到其他数据。",
            });
          } else {
            setBundle(bundleFromAnalysis(demo));
          }
          setLoading(false);
        })
        .catch(() => {
          if (cancelled) return;
          setLoadError({
            code: "fixture_load_failed",
            message: "无法加载内置的演示示例数据。",
          });
          setLoading(false);
        });
      return () => {
        cancelled = true;
      };
    }

    const controller = new AbortController();
    setLoading(true);
    setLoadError(null);
    loadProjectBundle(projectId, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setBundle(data);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof DOMException && error.name === "AbortError") return;
        setLoadError({ code: errorCode(error), message: errorMessage(error) });
        setLoading(false);
      });
    return () => controller.abort();
  }, [mode, projectId, reloadKey]);

  const rows = useMemo(
    () =>
      bundle
        ? buildRequirementRows({
            requirements: bundle.requirements,
            matches: bundle.matches,
            risks: bundle.risks,
            tasks: bundle.tasks,
          })
        : [],
    [bundle],
  );

  const documentMap = useMemo(
    () => new Map((bundle?.documents ?? []).map((document) => [document.id, document])),
    [bundle],
  );

  const evidenceIndex = useMemo<EvidenceIndexEntry[]>(() => {
    if (!bundle) return [];
    const entries = new Map<string, EvidenceIndexEntry>();
    const add = (source: EvidenceRef, usage: string) => {
      const key = `${source.document_id}|${source.page_number}|${source.block_ids.join(",")}|${source.source_text}`;
      const document = documentMap.get(source.document_id);
      const existing = entries.get(key);
      if (existing) {
        if (!existing.usages.includes(usage)) existing.usages.push(usage);
      } else {
        entries.set(key, {
          key,
          documentId: source.document_id,
          fileName: document?.file_name ?? source.document_id,
          pageNumber: source.page_number,
          blockIds: source.block_ids,
          sourceText: source.source_text,
          usages: [usage],
        });
      }
    };
    for (const requirement of bundle.requirements) add(requirement.source, "招标要求来源");
    for (const match of bundle.matches) {
      for (const evidence of match.evidence) add(evidence, "匹配证据");
    }
    for (const risk of bundle.risks) {
      for (const evidence of risk.evidence) add(evidence, "风险证据");
    }
    return Array.from(entries.values()).sort((a, b) => {
      const fileCompare = a.fileName.localeCompare(b.fileName, "zh-Hans-CN");
      return fileCompare !== 0 ? fileCompare : a.pageNumber - b.pageNumber;
    });
  }, [bundle, documentMap]);

  if (loading) {
    return (
      <div className="min-h-screen">
        <div className="no-print">
          <AppHeader mode={mode} subtitle="招投标符合性核查 · 初评报告" />
        </div>
        <main className="mx-auto max-w-[1080px] px-4 py-8 sm:px-6 lg:px-8">
          <LoadingPanel
            message={mode === "demo" ? "正在加载演示示例…" : "正在加载报告数据…"}
          />
        </main>
      </div>
    );
  }

  if (loadError || !bundle) {
    return (
      <div className="min-h-screen">
        <div className="no-print">
          <AppHeader mode={mode} subtitle="招投标符合性核查 · 初评报告" />
        </div>
        <main className="mx-auto max-w-[1080px] px-4 py-8 sm:px-6 lg:px-8">
          <ErrorPanel
            title="初评报告加载失败"
            code={loadError?.code ?? "unexpected_error"}
            message={loadError?.message ?? "未获取到项目数据。"}
            onRetry={
              mode === "api" ? () => setReloadKey((value) => value + 1) : undefined
            }
          >
            <Link
              href={`/projects/${projectId}`}
              className={buttonVariants({ variant: "secondary", size: "sm" })}
            >
              返回工作台
            </Link>
          </ErrorPanel>
          <div className="no-print">
            <SiteFooter />
          </div>
        </main>
      </div>
    );
  }

  const { project, documents, analysis_job, requirements, matches, risks: bundleRisks, tasks } = bundle;
  const statusCounts = statusCountsForRows(rows);
  const confirmedCount = rows.filter((row) => row.match?.review_status === "confirmed").length;
  const matchedCount = statusCounts.matched;
  const highRiskCount = rows.filter(
    (row) => row.highestSeverity === "critical" || row.highestSeverity === "high",
  ).length;

  const categorySummary = CATEGORY_ORDER.map((category: RequirementCategory) => {
    const categoryRequirements = requirements.filter((item) => item.category === category);
    return {
      category,
      total: categoryRequirements.length,
      mandatory: categoryRequirements.filter((item) => item.mandatory).length,
    };
  });

  const qualificationRows = rows.filter(
    (row) => row.requirement.category === "qualification",
  );
  const technicalBusinessRows = rows.filter(
    (row) => row.requirement.category !== "qualification",
  );
  const nonMatchedRows = rows.filter((row) => row.match?.status !== "matched");
  const riskRows = [...bundleRisks].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
  const activeRiskCount = riskRows.filter((risk) => riskStatusOf(risk) !== "dismissed").length;
  const originCounts = documents.reduce<Record<string, number>>((accumulator, document) => {
    accumulator[document.data_origin] = (accumulator[document.data_origin] ?? 0) + 1;
    return accumulator;
  }, {});
  const job: AnalysisJob | null = analysis_job;
  const analysisStatusLabel = job ? ANALYSIS_STATUS_META[job.status].label : "尚未开始分析";

  return (
    <div className="min-h-screen">
      <div className="no-print">
        <AppHeader mode={mode} subtitle="招投标符合性核查 · 初评报告" />
      </div>
      <main className="mx-auto max-w-[1080px] px-4 py-6 sm:px-6 lg:px-8">
        {mode === "demo" ? (
          <div className="no-print mb-4">
            <DemoModeBanner />
          </div>
        ) : null}

        <div className="no-print mb-4 flex flex-wrap items-center justify-between gap-3">
          <Link
            href={`/projects/${projectId}`}
            className={buttonVariants({ variant: "secondary", size: "sm" })}
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" />
            返回工作台
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-ink-faint">初评报告 · 可打印或另存为 PDF</span>
            <Button variant="primary" onClick={() => window.print()}>
              <Printer className="size-4" aria-hidden="true" />
              打印 / 导出 PDF
            </Button>
          </div>
        </div>

        <article className="report-sheet rounded-2xl border border-line bg-surface px-5 py-7 shadow-[0_24px_60px_-32px_rgba(0,0,0,0.8)] sm:px-10 sm:py-10">
          <header className="border-b border-line pb-6">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0">
                <div className="text-xs font-medium tracking-[0.16em] text-accent-strong">
                  TenderMind 初评报告
                </div>
                <h1 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
                  {project.name}
                </h1>
                <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-muted">
                  {(mode === "demo"
                    ? demoProjectDescription(project.description)
                    : project.description) ?? "暂无项目描述。"}
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {Object.keys(DATA_ORIGIN_META).map((origin) => {
                    const count = originCounts[origin];
                    if (!count) return null;
                    return (
                      <span key={origin} className="inline-flex items-center gap-1">
                        <DataOriginBadge origin={origin as keyof typeof DATA_ORIGIN_META} />
                        <span className="text-xs text-ink-faint">× {count}</span>
                      </span>
                    );
                  })}
                </div>
              </div>
              <div className="shrink-0 rounded-xl border border-warn/35 bg-warn/[0.06] px-3.5 py-2.5 text-xs leading-relaxed">
                <div className="font-semibold text-warn">AI 辅助生成 · 需人工复核</div>
                <div className="mt-1 text-ink-faint">生成时间：{generatedAt}</div>
              </div>
            </div>
          </header>

          <div className="mt-8 space-y-8">
          <ReportSection id="overview" index="01" title="项目概览">
            <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-5">
              <ReportStat label="要求总数" value={rows.length} />
              <ReportStat label="已匹配" value={matchedCount} />
              <ReportStat label="高风险要求" value={highRiskCount} />
              <ReportStat label="后续待办" value={tasks.length} />
              <ReportStat label="人工已确认" value={`${confirmedCount} / ${rows.length}`} />
            </div>
            <dl className="mt-4 grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
              {[
                { label: "采购单位", value: project.purchaser ?? "未填写" },
                { label: "项目编号", value: project.project_code ?? "未填写" },
                { label: "分析状态", value: analysisStatusLabel },
                { label: "基准日期", value: job?.base_date ?? "—" },
                { label: "创建时间", value: formatTimestamp(project.created_at) },
                { label: "更新时间", value: formatTimestamp(project.updated_at) },
                { label: "文档数量", value: `${documents.length} 份` },
                { label: "有效风险数", value: `${activeRiskCount} / ${riskRows.length}` },
              ].map((item) => (
                <div key={item.label} className="rounded-xl border border-line bg-canvas/40 px-3 py-2.5">
                  <dt className="text-ink-faint">{item.label}</dt>
                  <dd className="mt-1 break-all text-ink">{item.value}</dd>
                </div>
              ))}
            </dl>
          </ReportSection>

          <ReportSection
            id="requirements-summary"
            index="02"
            title="招标要求摘要"
            description="按类别统计招标要求数量，并汇总匹配状态分布。"
          >
            {rows.length === 0 ? (
              <EmptyNote>暂无招标要求数据。</EmptyNote>
            ) : (
              <div className="space-y-4">
                <div className="overflow-x-auto rounded-xl border border-line">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-line bg-canvas/40 text-ink-faint">
                        <th className="px-3 py-2 font-medium">要求类别</th>
                        <th className="px-3 py-2 font-medium">要求数量</th>
                        <th className="px-3 py-2 font-medium">其中强制要求</th>
                      </tr>
                    </thead>
                    <tbody>
                      {categorySummary.map((item) => (
                        <tr key={item.category} className="border-b border-line/60 last:border-b-0">
                          <td className="px-3 py-2 text-ink">{CATEGORY_META[item.category].label}</td>
                          <td className="px-3 py-2 tabular-nums text-ink-muted">{item.total}</td>
                          <td className="px-3 py-2 tabular-nums text-ink-muted">{item.mandatory}</td>
                        </tr>
                      ))}
                      <tr className="bg-canvas/30 font-medium">
                        <td className="px-3 py-2 text-ink">合计</td>
                        <td className="px-3 py-2 tabular-nums text-ink">{rows.length}</td>
                        <td className="px-3 py-2 tabular-nums text-ink">
                          {requirements.filter((item) => item.mandatory).length}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-ink-faint">匹配状态分布</span>
                  {STATUS_ORDER.map((status: MatchStatus) =>
                    statusCounts[status] > 0 ? (
                      <span key={status} className="inline-flex items-center gap-1">
                        <StatusBadge status={status} />
                        <span className="text-xs text-ink-faint">× {statusCounts[status]}</span>
                      </span>
                    ) : null,
                  )}
                </div>
              </div>
            )}
          </ReportSection>

          <ReportSection
            id="qualification"
            index="03"
            title="资格条件分析"
            description="逐条列出资格类要求、匹配状态、证据原文与规则校验结果。"
          >
            {qualificationRows.length === 0 ? (
              <EmptyNote>暂无资格条件要求。</EmptyNote>
            ) : (
              <div className="space-y-3">
                {qualificationRows.map((row) => (
                  <RequirementDetailCard
                    key={row.requirement.id}
                    row={row}
                    documentMap={documentMap}
                  />
                ))}
              </div>
            )}
          </ReportSection>

          <ReportSection
            id="technical-business"
            index="04"
            title="技术 / 商务要求分析"
            description="包含技术、商务、评分与提交类要求的逐条分析结果。"
          >
            {technicalBusinessRows.length === 0 ? (
              <EmptyNote>暂无技术、商务、评分或提交类要求。</EmptyNote>
            ) : (
              <div className="space-y-3">
                {technicalBusinessRows.map((row) => (
                  <RequirementDetailCard
                    key={row.requirement.id}
                    row={row}
                    documentMap={documentMap}
                    showCategory
                  />
                ))}
              </div>
            )}
          </ReportSection>

          <ReportSection
            id="match-overview"
            index="05"
            title="材料匹配总览"
            description="全部要求的匹配状态、证据文件、风险与人工复核概况。"
          >
            {rows.length === 0 ? (
              <EmptyNote>暂无匹配结果。</EmptyNote>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-line">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-line bg-canvas/40 text-ink-faint">
                      <th className="px-3 py-2 font-medium">要求</th>
                      <th className="px-3 py-2 font-medium">匹配状态</th>
                      <th className="px-3 py-2 font-medium">材料证据</th>
                      <th className="px-3 py-2 font-medium">风险</th>
                      <th className="px-3 py-2 font-medium">人工复核</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => {
                      const evidenceFiles = row.match
                        ? Array.from(
                            new Set(
                              row.match.evidence.map((evidence) => {
                                const document = documentMap.get(evidence.document_id);
                                return `${document?.file_name ?? evidence.document_id} 第${evidence.page_number}页`;
                              }),
                            ),
                          )
                        : [];
                      return (
                        <tr key={row.requirement.id} className="border-b border-line/60 align-top last:border-b-0">
                          <td className="px-3 py-2.5">
                            <div className="text-ink">{row.requirement.name}</div>
                            <div className="mt-0.5 text-ink-faint">
                              {CATEGORY_META[row.requirement.category].label} ·{" "}
                              {row.requirement.mandatory ? "强制" : "非强制"}
                            </div>
                          </td>
                          <td className="px-3 py-2.5">
                            {row.match ? (
                              <StatusBadge status={row.match.status} />
                            ) : (
                              <span className="text-ink-faint">待分析</span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 text-ink-muted">
                            {row.match && row.match.evidence.length > 0 ? (
                              <>
                                <div>{evidenceFiles.join("、")}</div>
                                <div className="mt-0.5 text-ink-faint">
                                  {row.match.evidence.length} 处证据
                                </div>
                              </>
                            ) : (
                              <span className="text-ink-faint">未找到证据</span>
                            )}
                          </td>
                          <td className="px-3 py-2.5">
                            {row.highestSeverity ? (
                              <RiskBadge severity={row.highestSeverity} />
                            ) : (
                              <span className="text-ink-faint">无风险</span>
                            )}
                          </td>
                          <td className="px-3 py-2.5">
                            {row.match ? (
                              <ReviewBadge status={row.match.review_status} />
                            ) : (
                              <span className="text-ink-faint">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </ReportSection>

          <ReportSection
            id="risks"
            index="06"
            title="风险清单"
            description="包含风险等级、处理状态、处理备注与应对建议。"
          >
            {riskRows.length === 0 ? (
              <EmptyNote>暂无风险记录。</EmptyNote>
            ) : (
              <div className="space-y-2.5">
                {riskRows.map((risk: Risk) => {
                  const status = riskStatusOf(risk);
                  const relatedRequirement = bundle.requirements.find(
                    (requirement) => requirement.id === risk.requirement_id,
                  );
                  return (
                    <div
                      key={risk.id}
                      className="rounded-xl border border-line bg-canvas/40 px-4 py-3.5"
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <RiskBadge severity={risk.severity} />
                        <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
                          {riskTypeLabel(risk.risk_type)}
                        </span>
                        <RiskStatusBadge status={status} />
                        {risk.requires_human_review ? (
                          <span className="text-xs text-warn">需人工复核</span>
                        ) : null}
                      </div>
                      {relatedRequirement ? (
                        <div className="mt-2 text-xs text-ink-faint">
                          关联要求：{relatedRequirement.name}
                        </div>
                      ) : null}
                      <p className="mt-1.5 text-sm leading-relaxed text-ink-muted">
                        {risk.description}
                      </p>
                      <p className="mt-1.5 text-xs leading-relaxed text-ink-faint">
                        建议：{risk.suggestion}
                      </p>
                      {risk.status_note ? (
                        <p className="mt-2 text-xs leading-relaxed text-ink-muted">
                          处理备注：{risk.status_note}
                        </p>
                      ) : null}
                      <div className="mt-1.5 text-xs text-ink-faint">
                        处理状态说明：{RISK_STATUS_META[status].hint}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </ReportSection>

          <ReportSection
            id="missing-materials"
            index="07"
            title="缺失 / 待补材料清单"
            description="列出尚未匹配通过的要求及对应风险建议。"
          >
            {nonMatchedRows.length === 0 ? (
              <EmptyNote>未发现缺失或待补材料。</EmptyNote>
            ) : (
              <div className="space-y-2.5">
                {nonMatchedRows.map((row) => {
                  const riskSuggestion = row.risks[0]?.suggestion;
                  return (
                    <div
                      key={row.requirement.id}
                      className="rounded-xl border border-line bg-canvas/40 px-4 py-3"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        {row.match ? (
                          <StatusBadge status={row.match.status} />
                        ) : (
                          <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-faint">
                            待分析
                          </span>
                        )}
                        <span className="text-sm font-medium text-ink">
                          {row.requirement.name}
                        </span>
                        <span className="text-xs text-ink-faint">
                          {CATEGORY_META[row.requirement.category].label}
                        </span>
                      </div>
                      <p className="mt-1.5 text-xs leading-relaxed text-ink-muted">
                        {row.requirement.description}
                      </p>
                      <p className="mt-1.5 text-xs leading-relaxed text-ink-faint">
                        建议：{riskSuggestion ?? "请核对该要求并补充对应证明材料后重新分析。"}
                      </p>
                    </div>
                  );
                })}
                <p className="flex items-start gap-1.5 border-t border-line pt-3 text-xs leading-relaxed text-ink-faint">
                  <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                  “材料缺失”只表示当前上传材料中未找到证据，不能表述为企业实际不具备资格或不合格。
                </p>
              </div>
            )}
          </ReportSection>

          <ReportSection
            id="tasks"
            index="08"
            title="待办建议"
            description="根据风险与缺失项生成的可跟踪待办及完成状态。"
          >
            {tasks.length === 0 ? (
              <EmptyNote>暂无待办建议。</EmptyNote>
            ) : (
              <div className="space-y-2.5">
                {tasks.map((task) => {
                  const linkedRequirement =
                    bundle.requirements.find(
                      (requirement) => requirement.id === task.requirement_id,
                    ) ??
                    (task.risk_id
                      ? bundle.requirements.find(
                          (requirement) =>
                            requirement.id ===
                            bundleRisks.find((risk) => risk.id === task.risk_id)?.requirement_id,
                        )
                      : undefined);
                  return (
                    <div
                      key={task.id}
                      className="rounded-xl border border-line bg-canvas/40 px-4 py-3"
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <TaskPriorityBadge priority={task.priority} />
                        <TaskStatusBadge status={task.status} />
                        <span className="text-xs text-ink-faint">
                          状态：{TASK_STATUS_LABELS[task.status]}
                        </span>
                      </div>
                      <div className="mt-1.5 text-sm font-medium text-ink">{task.title}</div>
                      <p className="mt-1 text-xs leading-relaxed text-ink-muted">
                        {task.description}
                      </p>
                      {linkedRequirement ? (
                        <p className="mt-1.5 text-xs text-ink-faint">
                          关联要求：{linkedRequirement.name}
                        </p>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </ReportSection>

          <ReportSection
            id="evidence-index"
            index="09"
            title="证据索引"
            description="汇总全部来源原文、文件名、物理页码与引用用途。"
          >
            {evidenceIndex.length === 0 ? (
              <EmptyNote>暂无证据引用。</EmptyNote>
            ) : (
              <div className="space-y-2.5">
                {evidenceIndex.map((entry) => {
                  const document = documentMap.get(entry.documentId);
                  return (
                    <div
                      key={entry.key}
                      className="rounded-xl border border-line bg-canvas/40 px-4 py-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex min-w-0 items-center gap-2 text-xs">
                          <FileText
                            className="size-3.5 shrink-0 text-accent-strong"
                            aria-hidden="true"
                          />
                          <span className="break-all font-medium text-ink">
                            {entry.fileName}
                          </span>
                          <span className="text-ink-faint">
                            物理第 {entry.pageNumber} 页
                          </span>
                          {document ? (
                            <span className="text-ink-faint">
                              {DOCUMENT_ROLE_LABELS[document.document_role]}
                              {document.material_type
                                ? ` · ${MATERIAL_TYPE_LABELS[document.material_type]}`
                                : ""}
                            </span>
                          ) : null}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {entry.usages.map((usage) => (
                            <span
                              key={usage}
                              className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted"
                            >
                              {usage}
                            </span>
                          ))}
                        </div>
                      </div>
                      <blockquote className="mt-2 rounded-r-lg border-l-2 border-accent/50 bg-surface/70 px-3 py-2 text-xs leading-relaxed text-ink-muted">
                        {entry.sourceText}
                      </blockquote>
                      <div className="mt-1.5 text-xs text-ink-faint">
                        定位标识：{entry.blockIds.join("、")}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </ReportSection>
          </div>

          <footer className="mt-8 border-t border-line pt-5 text-xs leading-relaxed text-ink-faint">
            <p className="font-medium text-ink-muted">
              TenderMind 初评报告 · AI 辅助生成，需人工复核
            </p>
            <p className="mt-1">
              本报告由 TenderMind 根据已持久化的分析结果合成，内容为 AI
              辅助分析，不构成最终投标结论；请结合原始招标文件与企业材料逐项复核。
              生成时间：{generatedAt}
            </p>
          </footer>
        </article>

        <div className="no-print">
          <SiteFooter />
        </div>
      </main>
    </div>
  );
}
