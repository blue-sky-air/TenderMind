"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  AlertTriangle,
  ArrowUpDown,
  Building2,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Clock,
  FileSearch,
  FileText,
  Files,
  Filter,
  Hash,
  Info,
  LayoutGrid,
  ListTodo,
  Loader2,
  Search,
  ShieldAlert,
  UploadCloud,
  X,
} from "lucide-react";
import type {
  BundleData,
  Document,
  MatchResult,
  MatchReviewRequest,
  MatchStatus,
  RequirementCategory,
  Risk,
  RiskSeverity,
  RiskStatus,
  RiskStatusUpdateRequest,
  Task,
  TaskStatus,
} from "@/lib/types";
import {
  ANALYSIS_STATUS_META,
  ANALYSIS_STEP_LABELS,
  ANALYSIS_STEP_ORDER,
  CATEGORY_META,
  CATEGORY_ORDER,
  DATA_ORIGIN_META,
  RISK_STATUS_META,
  RISK_STATUS_ORDER,
  SEVERITY_META,
  SEVERITY_ORDER,
  STATUS_META,
  STATUS_ORDER,
  TASK_STATUS_LABELS,
  riskStatusOf,
  riskTypeLabel,
} from "@/lib/labels";
import {
  buildRequirementRows,
  formatTimestamp,
  getPrintedPageNumber,
  isActiveAnalysisStatus,
  severityRank,
  sortRisks,
  statusCountsForRows,
  summarizeProviders,
  type RequirementRow,
} from "@/lib/viewModel";
import { PAGE_SIZES, useWorkbenchFilterState, type PageSize, type SortKey } from "@/lib/useWorkbenchFilters";
import { demoProjectDescription } from "@/lib/demo";
import { errorMessage } from "@/lib/api";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { cn } from "@/lib/cn";
import { EvidenceDrawer } from "./EvidenceDrawer";
import {
  DataOriginBadge,
  ParseStatusBadge,
  ReviewBadge,
  RiskBadge,
  RiskStatusBadge,
  StatusBadge,
  TaskPriorityBadge,
} from "./badges";
import { ProviderBadge } from "./EvidenceSourceCard";
import { AppHeader, DemoModeBanner, SiteFooter } from "./Shell";
import { Button, buttonVariants } from "./ui/Button";
import { Input } from "./ui/Field";
import { Select } from "./ui/Select";
import { Sheet } from "./ui/Dialog";
import { StatCard } from "./ui/StatCard";
import { EmptyState } from "./ui/EmptyState";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./ui/Tabs";
import { useToast } from "./ui/Toast";

const baseFilterButton =
  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium leading-5 transition-colors";
const activeFilterButton = "border-accent/50 bg-accent/12 text-accent-strong";
const inactiveFilterButton =
  "border-line bg-surface text-ink-muted hover:border-line-strong hover:text-ink";

const SORT_OPTIONS: Array<{ value: SortKey; label: string }> = [
  { value: "original", label: "原始顺序" },
  { value: "risk", label: "风险从高到低" },
  { value: "status", label: "按匹配状态" },
  { value: "category", label: "按要求类别" },
];

function DefaultDocumentList({ documents }: { documents: Document[] }) {
  return (
    <section aria-labelledby="default-docs-heading" className="rounded-2xl border border-line bg-canvas/45 p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 id="default-docs-heading" className="text-sm font-semibold text-ink">
          文件与解析状态
        </h2>
        <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
          共 {documents.length} 份
        </span>
      </div>
      <div className="mt-3 grid gap-2">
        {documents.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line-strong bg-canvas/35 px-3 py-3 text-xs text-ink-faint">
            暂无文档。
          </p>
        ) : (
          documents.map((document) => (
            <div
              key={document.id}
              title={document.file_name}
              className="flex items-start justify-between gap-3 rounded-xl border border-line bg-surface/60 px-3 py-2.5"
            >
              <div className="min-w-0">
                <div className="break-all text-sm text-ink">{document.file_name}</div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-ink-faint">
                  <span>{document.page_count ? `${document.page_count} 页` : "页数未知"}</span>
                  <DataOriginBadge origin={document.data_origin} />
                  <span>{document.external_processing_allowed ? "允许外发" : "禁止外发"}</span>
                </div>
              </div>
              <ParseStatusBadge status={document.parse_status} />
            </div>
          ))
        )}
      </div>
    </section>
  );
}

function RiskCard({
  risk,
  linkedRequirementName,
  onOpen,
  onStatusChange,
}: {
  risk: Risk;
  linkedRequirementName: string | null;
  onOpen: (requirementId: string) => void;
  onStatusChange: (riskId: string, request: RiskStatusUpdateRequest) => Promise<void>;
}) {
  const [updating, setUpdating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const status = riskStatusOf(risk);

  const handleStatusChange = async (nextStatus: RiskStatus) => {
    if (updating) return;
    setUpdating(true);
    setError(null);
    try {
      await onStatusChange(risk.id, {
        status: nextStatus,
        status_note: nextStatus === "open" ? null : risk.status_note ?? null,
      });
    } catch (updateError) {
      setError(errorMessage(updateError));
    } finally {
      setUpdating(false);
    }
  };

  return (
    <div
      data-testid={`risk-card-${risk.id}`}
      className={cn(
        "min-w-0 rounded-xl border border-line bg-canvas/45 p-3",
        status === "dismissed" && "opacity-75",
      )}
    >
      <button
        type="button"
        data-testid={`risk-${risk.id}`}
        onClick={() => onOpen(risk.requirement_id)}
        className="block w-full min-w-0 rounded-lg text-left transition-colors hover:text-accent-strong"
      >
        <div className="flex flex-wrap items-center gap-1.5">
          <RiskBadge severity={risk.severity} />
          <span className="max-w-full break-all rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
            {riskTypeLabel(risk.risk_type)}
          </span>
          <RiskStatusBadge status={status} />
        </div>
        <p className="mt-2 break-words text-sm leading-relaxed text-ink-muted">{risk.description}</p>
        <p className="mt-1.5 break-words text-xs leading-relaxed text-ink-faint">
          建议：{risk.suggestion}
        </p>
        {linkedRequirementName ? (
          <p className="mt-2 break-words text-xs text-accent-strong">关联要求：{linkedRequirementName} →</p>
        ) : null}
      </button>
      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-line/70 pt-2.5">
        <div className="flex flex-wrap items-center gap-1">
          {status !== "acknowledged" ? (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs hover:text-warn"
              disabled={updating}
              onClick={() => handleStatusChange("acknowledged")}
            >
              确认风险
            </Button>
          ) : null}
          {status !== "dismissed" ? (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs text-ink-faint hover:text-ink"
              disabled={updating}
              onClick={() => handleStatusChange("dismissed")}
            >
              忽略
            </Button>
          ) : null}
          {status !== "open" ? (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs"
              disabled={updating}
              onClick={() => handleStatusChange("open")}
            >
              恢复待处理
            </Button>
          ) : null}
        </div>
        {updating ? (
          <Loader2 className="size-3.5 animate-spin text-ink-faint" aria-hidden="true" />
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="mt-2 text-xs text-risk">
          更新失败：{error}
        </p>
      ) : null}
    </div>
  );
}

function TaskCard({
  task,
  linkedRequirementName,
  targetRequirementId,
  onOpen,
  onStatusChange,
}: {
  task: Task;
  linkedRequirementName: string | null;
  targetRequirementId: string | null;
  onOpen: (requirementId: string) => void;
  onStatusChange: (taskId: string, status: TaskStatus) => Promise<void>;
}) {
  const [updating, setUpdating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleStatusChange = async (value: string) => {
    if (updating || value === task.status) return;
    setUpdating(true);
    setError(null);
    try {
      await onStatusChange(task.id, value as TaskStatus);
    } catch (updateError) {
      setError(errorMessage(updateError));
    } finally {
      setUpdating(false);
    }
  };

  return (
    <div
      data-testid={`task-card-${task.id}`}
      className="rounded-xl border border-line bg-canvas/45 p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <TaskPriorityBadge priority={task.priority} />
        <div className="flex items-center gap-1.5">
          {updating ? (
            <Loader2 className="size-3.5 animate-spin text-ink-faint" aria-hidden="true" />
          ) : null}
          <Select
            size="sm"
            ariaLabel={`任务状态：${task.title}`}
            value={task.status}
            onValueChange={handleStatusChange}
            disabled={updating}
            options={(Object.keys(TASK_STATUS_LABELS) as TaskStatus[]).map((status) => ({
              value: status,
              label: TASK_STATUS_LABELS[status],
            }))}
            className="h-7 w-[92px] px-2 text-xs"
          />
        </div>
      </div>
      <button
        type="button"
        data-testid={`task-${task.id}`}
        disabled={!targetRequirementId}
        onClick={() => {
          if (targetRequirementId) onOpen(targetRequirementId);
        }}
        className="mt-2 block w-full rounded-lg text-left transition-colors hover:text-accent-strong disabled:cursor-default disabled:hover:text-ink"
      >
        <div
          className={cn(
            "text-sm font-medium leading-snug",
            task.status === "completed" ? "text-ink-faint line-through" : "text-ink",
          )}
        >
          {task.title}
        </div>
        <p className="mt-1 text-xs leading-relaxed text-ink-faint">{task.description}</p>
        <div className="mt-2 flex items-center justify-between gap-2 text-xs">
          <span className="truncate text-ink-faint">
            {linkedRequirementName ?? "查看关联风险"}
          </span>
          {targetRequirementId ? (
            <span className="shrink-0 text-accent-strong">查看证据 →</span>
          ) : null}
        </div>
      </button>
      {error ? (
        <p role="alert" className="mt-2 text-xs text-risk">
          更新失败：{error}
        </p>
      ) : null}
    </div>
  );
}

export function Workbench({
  bundle,
  mode,
  onReview,
  onUpdateTask,
  onUpdateRisk,
  analysisSlot,
  documentsSlot,
  pipelineProfileSlot,
  pipelineBadge,
  projectSettingsSlot,
}: {
  bundle: BundleData;
  mode: "api" | "demo";
  onReview?: (matchId: string, request: MatchReviewRequest) => Promise<MatchResult>;
  onUpdateTask?: (taskId: string, status: TaskStatus) => Promise<Task>;
  onUpdateRisk?: (riskId: string, request: RiskStatusUpdateRequest) => Promise<Risk>;
  analysisSlot?: ReactNode;
  documentsSlot?: ReactNode;
  pipelineProfileSlot?: ReactNode;
  pipelineBadge?: ReactNode;
  projectSettingsSlot?: ReactNode;
}) {
  const { project, documents, provider_runs } = bundle;
  const { toast } = useToast();
  const { state, update, resetFilters } = useWorkbenchFilterState();
  const isDesktop = useMediaQuery("(min-width: 768px)", true);
  const [matches, setMatches] = useState<MatchResult[]>(bundle.matches);
  const [tasks, setTasks] = useState<Task[]>(bundle.tasks);
  const [risks, setRisks] = useState<Risk[]>(bundle.risks);
  const [riskStatusFilter, setRiskStatusFilter] = useState<RiskStatus | "all">("all");
  const [rightTab, setRightTab] = useState<"risks" | "tasks">("risks");
  const [docsOpen, setDocsOpen] = useState(false);
  const [docsSection, setDocsSection] = useState<"documents" | "settings">("documents");

  useEffect(() => {
    setMatches(bundle.matches);
  }, [bundle.matches]);

  useEffect(() => {
    setTasks(bundle.tasks);
  }, [bundle.tasks]);

  useEffect(() => {
    setRisks(bundle.risks);
  }, [bundle.risks]);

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

  const pendingReviewCount = useMemo(
    () => rows.filter((row) => row.match?.review_status === "unreviewed").length,
    [rows],
  );
  const highRiskRowCount = useMemo(
    () =>
      rows.filter((row) => row.highestSeverity === "critical" || row.highestSeverity === "high")
        .length,
    [rows],
  );

  const filteredRows = useMemo(() => {
    const needle = state.query.trim().toLowerCase();
    const filtered = rows.filter((row) => {
      if (state.category !== "all" && row.requirement.category !== state.category) return false;
      if (state.status !== "all" && row.match?.status !== state.status) return false;
      if (state.risk !== "all" && !row.severities.includes(state.risk)) return false;
      if (state.review === "unreviewed" && row.match?.review_status !== "unreviewed") {
        return false;
      }
      if (state.focus === "high_risk") {
        if (row.highestSeverity !== "critical" && row.highestSeverity !== "high") return false;
      }
      if (needle) {
        const haystack = [
          row.requirement.name,
          row.requirement.description,
          row.match?.reasoning ?? "",
          ...(row.match?.evidence.map((evidence) => {
            const doc = documentMap.get(evidence.document_id);
            return `${doc?.file_name ?? ""} ${evidence.source_text}`;
          }) ?? []),
        ]
          .join("\n")
          .toLowerCase();
        if (!haystack.includes(needle)) return false;
      }
      return true;
    });
    const sorted = [...filtered];
    if (state.sort === "risk") {
      sorted.sort((a, b) => {
        const rankA = a.highestSeverity
          ? severityRank(a.highestSeverity)
          : Number.MAX_SAFE_INTEGER;
        const rankB = b.highestSeverity
          ? severityRank(b.highestSeverity)
          : Number.MAX_SAFE_INTEGER;
        if (rankA !== rankB) return rankA - rankB;
        return a.requirement.name.localeCompare(b.requirement.name, "zh-Hans-CN");
      });
    } else if (state.sort === "status") {
      sorted.sort((a, b) => {
        const indexA = a.match ? STATUS_ORDER.indexOf(a.match.status) : STATUS_ORDER.length;
        const indexB = b.match ? STATUS_ORDER.indexOf(b.match.status) : STATUS_ORDER.length;
        if (indexA !== indexB) return indexA - indexB;
        return a.requirement.name.localeCompare(b.requirement.name, "zh-Hans-CN");
      });
    } else if (state.sort === "category") {
      sorted.sort(
        (a, b) =>
          CATEGORY_ORDER.indexOf(a.requirement.category) -
          CATEGORY_ORDER.indexOf(b.requirement.category),
      );
    }
    return sorted;
  }, [rows, documentMap, state.category, state.status, state.risk, state.review, state.focus, state.query, state.sort]);

  const totalPages = Math.max(1, Math.ceil(filteredRows.length / state.pageSize));
  const currentPage = Math.min(Math.max(state.page, 1), totalPages);
  const paginatedRows = filteredRows.slice(
    (currentPage - 1) * state.pageSize,
    currentPage * state.pageSize,
  );
  const rangeStart = filteredRows.length === 0 ? 0 : (currentPage - 1) * state.pageSize + 1;
  const rangeEnd = Math.min(currentPage * state.pageSize, filteredRows.length);

  const selectedRow = state.selectedId
    ? rows.find((row) => row.requirement.id === state.selectedId)
    : undefined;

  const providerSummaries = useMemo(() => summarizeProviders(matches), [matches]);
  const sortedRisks = useMemo(() => sortRisks(risks), [risks]);
  const riskStatusCounts = useMemo(() => {
    const counts: Record<RiskStatus, number> = { open: 0, acknowledged: 0, dismissed: 0 };
    for (const risk of risks) {
      counts[riskStatusOf(risk)] += 1;
    }
    return counts;
  }, [risks]);
  const filteredRisks = useMemo(
    () =>
      riskStatusFilter === "all"
        ? sortedRisks
        : sortedRisks.filter((risk) => riskStatusOf(risk) === riskStatusFilter),
    [sortedRisks, riskStatusFilter],
  );
  const requirementById = useMemo(
    () => new Map(bundle.requirements.map((requirement) => [requirement.id, requirement])),
    [bundle.requirements],
  );
  const riskRequirementId = useMemo(
    () => new Map(risks.map((risk) => [risk.id, risk.requirement_id])),
    [risks],
  );

  const openRequirement = useCallback(
    (requirementId: string) => {
      update({ selectedId: requirementId });
    },
    [update],
  );
  const closeDrawer = useCallback(() => {
    update({ selectedId: null });
  }, [update]);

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

  const handleUpdateTask = useCallback(
    async (taskId: string, status: TaskStatus) => {
      const task = tasks.find((item) => item.id === taskId);
      if (!task) {
        throw new Error("未找到指定待办任务。");
      }
      let updated: Task;
      if (mode === "api") {
        if (!onUpdateTask) {
          throw new Error("待办状态更新接口未接入。");
        }
        updated = await onUpdateTask(taskId, status);
      } else {
        updated = { ...task, status };
      }
      setTasks((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      toast({
        title: "待办状态已更新",
        description: `“${updated.title}”已标记为${TASK_STATUS_LABELS[status]}。`,
        tone: "ok",
      });
    },
    [mode, onUpdateTask, tasks, toast],
  );

  const handleUpdateRisk = useCallback(
    async (riskId: string, request: RiskStatusUpdateRequest) => {
      const risk = risks.find((item) => item.id === riskId);
      if (!risk) {
        throw new Error("未找到指定风险记录。");
      }
      let updated: Risk;
      if (mode === "api") {
        if (!onUpdateRisk) {
          throw new Error("风险状态更新接口未接入。");
        }
        updated = await onUpdateRisk(riskId, request);
      } else {
        const note = request.status_note?.trim() ?? "";
        updated = {
          ...risk,
          status: request.status,
          status_note: note.length > 0 ? note : null,
          status_updated_at: new Date().toISOString(),
        };
      }
      setRisks((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      toast({
        title: "风险状态已更新",
        description: `“${riskTypeLabel(updated.risk_type)}”已标记为${RISK_STATUS_META[request.status].label}。`,
        tone: "ok",
      });
    },
    [mode, onUpdateRisk, risks, toast],
  );

  const filtersActive =
    state.category !== "all" ||
    state.status !== "all" ||
    state.risk !== "all" ||
    state.review !== "all" ||
    state.focus !== "all" ||
    state.query.trim().length > 0;

  const confirmedCount = rows.filter((row) => row.match?.review_status === "confirmed").length;
  const matchedCount = statusCounts.matched;
  const highPriorityTasks = tasks.filter((task) => task.priority === "high").length;
  const mediumPriorityTasks = tasks.filter((task) => task.priority === "medium").length;
  const progressPct = rows.length > 0 ? Math.round((confirmedCount / rows.length) * 100) : 0;

  const allowedExternalCount = documents.filter(
    (document) => document.external_processing_allowed,
  ).length;
  const originCounts = documents.reduce<Record<string, number>>((acc, document) => {
    acc[document.data_origin] = (acc[document.data_origin] ?? 0) + 1;
    return acc;
  }, {});

  const resolveTaskRequirement = (requirementId: string | null, riskId: string | null) =>
    requirementId ?? (riskId ? riskRequirementId.get(riskId) ?? null : null);

  const toggleCategoryFilter = (category: RequirementCategory) => {
    update({ category: state.category === category ? "all" : category });
  };
  const toggleStatusFilter = (status: MatchStatus) => {
    update({ status: state.status === status ? "all" : status });
  };
  const toggleRiskFilter = (risk: RiskSeverity) => {
    update({ risk: state.risk === risk ? "all" : risk });
  };

  const job = bundle.analysis_job;
  const analysisActive = isActiveAnalysisStatus(job?.status);
  const analysisStatusMeta = job ? ANALYSIS_STATUS_META[job.status] : null;

  const evidenceFilesFor = (row: RequirementRow): string[] =>
    row.match
      ? Array.from(
          new Set(
            row.match.evidence.map(
              (evidence) =>
                documentMap.get(evidence.document_id)?.file_name ?? evidence.document_id,
            ),
          ),
        )
      : [];

  const renderRowLabels = (row: RequirementRow) => (
    <>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
          {CATEGORY_META[row.requirement.category].label}
        </span>
        <span className="rounded-full border border-line px-2 py-0.5 text-xs text-ink-faint">
          {row.requirement.mandatory ? "强制" : "非强制 / 条件项"}
        </span>
      </div>
    </>
  );

  return (
    <div className="min-h-screen">
      <AppHeader mode={mode} right={null} />

      <main className="mx-auto max-w-[1480px] overflow-x-clip px-4 py-5 sm:px-6 lg:px-8">
        {mode === "demo" ? (
          <div className="mb-4">
            <DemoModeBanner />
          </div>
        ) : null}

        <section
          aria-labelledby="project-summary-heading"
          className="relative overflow-hidden border border-line bg-surface p-5 sm:p-7"
        >
          <div className="flex flex-col gap-5 xl:flex-row xl:items-start xl:justify-between">
            <div className="min-w-0">
              <Link
                href="/"
                className="inline-flex items-center gap-1 border border-line bg-canvas px-2.5 py-1.5 text-xs font-medium text-ink-muted transition-colors hover:border-line-strong hover:text-ink"
              >
                <ChevronLeft className="size-3.5" aria-hidden="true" />
                退出项目
              </Link>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-faint">
                <span>项目工作台</span>
              </div>
              <h1
                id="project-summary-heading"
                className="mt-1.5 max-w-3xl text-3xl font-semibold leading-[1.16] tracking-[-0.045em] text-ink sm:text-[38px]"
              >
                {project.name}
              </h1>
              <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-muted">
                {(mode === "demo"
                  ? demoProjectDescription(project.description)
                  : project.description) ?? "暂无项目描述。"}
              </p>
              <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-ink-faint">
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="size-3.5 shrink-0" aria-hidden="true" />
                  更新于 {formatTimestamp(project.updated_at)}
                </span>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-2">
                {analysisStatusMeta ? (
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium leading-5 ${analysisStatusMeta.badgeClass}`}
                    title={analysisStatusMeta.hint}
                  >
                    <span
                      aria-hidden="true"
                      className={`size-1.5 rounded-full ${analysisStatusMeta.dotClass ?? "bg-ink-faint"}`}
                    />
                    {analysisStatusMeta.label}
                  </span>
                ) : (
                  <span className="rounded-full border border-line-strong bg-elevated px-2.5 py-1 text-xs text-ink-muted">
                    尚未开始分析
                  </span>
                )}
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-elevated px-2.5 py-1 text-xs text-ink-muted">
                  <Files className="size-3.5" aria-hidden="true" />
                  文档 {documents.length} 份
                </span>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-elevated px-2.5 py-1 text-xs text-ink-muted">
                  <ClipboardList className="size-3.5" aria-hidden="true" />
                  待复核 {pendingReviewCount}
                </span>
                {pipelineBadge}
                {(Object.keys(DATA_ORIGIN_META) as Array<keyof typeof DATA_ORIGIN_META>).map(
                  (origin) =>
                    originCounts[origin] ? (
                      <span key={origin} className="inline-flex items-center gap-1">
                        <DataOriginBadge origin={origin} />
                        <span className="text-xs text-ink-faint">× {originCounts[origin]}</span>
                      </span>
                    ) : null,
                )}
              </div>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button variant="secondary" onClick={() => { setDocsSection("settings"); setDocsOpen(true); }}>
                项目设置
              </Button>
              <Link
                href={`/projects/${project.id}/report`}
                className={buttonVariants({ variant: "outline" })}
              >
                <FileText className="size-4" aria-hidden="true" />
                查看报告
              </Link>
              <Button variant="secondary" onClick={() => { setDocsSection("documents"); setDocsOpen(true); }}>
                <Files className="size-4" aria-hidden="true" />
                文档与分析
              </Button>
            </div>
          </div>
        </section>

        <section aria-label="项目进度与待办概览" className="mt-6 grid gap-x-5 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label="要求总数"
            value={rows.length}
            hint={`资格 ${categoryCounts.qualification} · 商务 ${categoryCounts.business} · 技术 ${categoryCounts.technical} · 评分 ${categoryCounts.scoring} · 提交 ${categoryCounts.submission}`}
            icon={LayoutGrid}
            tone="neutral"
            active={!filtersActive}
            onClick={resetFilters}
            testId="stat-total"
          />
          <StatCard
            label="已匹配"
            value={matchedCount}
            hint={`材料缺失 ${statusCounts.missing} · 已过期 ${statusCounts.expired} · 不一致 ${statusCounts.mismatch} · 待复核 ${statusCounts.pending_review}`}
            icon={CheckCircle2}
            tone="ok"
            active={state.status === "matched"}
            onClick={() => update({ status: state.status === "matched" ? "all" : "matched" })}
            testId="stat-matched"
          />
          <StatCard
            label="高风险要求"
            value={highRiskRowCount}
            hint={`共 ${risks.length} 条风险记录，严重与高风险优先处理`}
            icon={ShieldAlert}
            tone="risk"
            active={state.focus === "high_risk"}
            onClick={() => update({ focus: state.focus === "high_risk" ? "all" : "high_risk" })}
            testId="stat-high-risk"
          />
          <StatCard
            label="后续待办"
            value={tasks.length}
            hint={`${highPriorityTasks} 项高优先 · ${mediumPriorityTasks} 项中优先`}
            icon={ListTodo}
            tone="accent"
            active={rightTab === "tasks"}
            onClick={() => setRightTab("tasks")}
            testId="stat-tasks"
          />
        </section>

        {rows.length === 0 ? (
          <section id="matrix-heading" aria-labelledby="empty-matrix-heading" className="mt-5 rounded-2xl border border-line bg-surface px-5 py-10 sm:px-8">
            {analysisActive && job ? (
              <div className="mx-auto max-w-2xl text-center">
                <span className="mx-auto grid size-12 place-items-center rounded-2xl border border-info/35 bg-info/10 text-info">
                  <Loader2 className="size-5 animate-spin" aria-hidden="true" />
                </span>
                <h2 id="empty-matrix-heading" className="mt-4 text-lg font-semibold text-ink">正在分析项目…</h2>
                <p className="mt-1.5 text-sm text-ink-muted">
                  当前状态：{ANALYSIS_STATUS_META[job.status].label}
                  {job.current_step ? ` · ${ANALYSIS_STEP_LABELS[job.current_step]}` : ""}
                </p>
                <ol
                  className="mx-auto mt-5 grid max-w-xl gap-2 text-left sm:grid-cols-2"
                  aria-label="分析步骤"
                >
                  {ANALYSIS_STEP_ORDER.map((step, index) => {
                    const done =
                      Boolean(job.step_completed_at?.[step]) || job.status === "completed";
                    const current = job.status === step;
                    return (
                      <li
                        key={step}
                        className={cn(
                          "flex items-center gap-2 rounded-xl border px-3 py-2 text-xs",
                          current
                            ? "border-info/40 bg-info/10 text-info"
                            : done
                              ? "border-ok/25 bg-ok/[0.06] text-ok"
                              : "border-line bg-canvas/45 text-ink-faint",
                        )}
                      >
                        <span className="font-mono">{String(index + 1).padStart(2, "0")}</span>
                        <span className="flex-1">{ANALYSIS_STEP_LABELS[step]}</span>
                        {current ? (
                          <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                        ) : null}
                      </li>
                    );
                  })}
                </ol>
                <div className="mt-5 flex flex-wrap justify-center gap-2">
                  <Button variant="primary" disabled>
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    分析进行中…
                  </Button>
                  <Button variant="secondary" onClick={() => setDocsOpen(true)}>
                    查看分析详情
                  </Button>
                </div>
                <p className="mt-3 text-xs text-ink-faint">
                  状态来自后端真实任务进度，不展示虚假百分比。
                </p>
              </div>
            ) : job?.status === "failed" ? (
              <EmptyState
                icon={AlertTriangle}
                title="上次分析失败"
                description={`${job.error_code ?? "unknown_error"}：${job.error_message ?? "后端未提供安全错误信息"}`}
                action={
                  <Button variant="primary" size="sm" onClick={() => setDocsOpen(true)}>
                    查看并重试分析
                  </Button>
                }
              />
            ) : (
              <div className="mx-auto max-w-3xl">
                <div className="text-center">
                  <span className="mx-auto grid size-12 place-items-center rounded-2xl border border-accent/30 bg-accent/10 text-accent-strong">
                    <FileSearch className="size-5" aria-hidden="true" />
                  </span>
                  <h2 className="mt-4 text-lg font-semibold text-ink">
                    从上传文档开始，生成可追溯的符合性分析
                  </h2>
                  <p className="mx-auto mt-1.5 max-w-xl text-sm leading-relaxed text-ink-muted">
                    {mode === "demo"
                      ? "演示模式为只读示例；在实时模式下可上传招标文件与企业材料并启动分析。"
                      : "上传一份招标文件和若干企业材料，启动分析后即可在这里逐条核对要求、证据、规则与风险。"}
                  </p>
                </div>
                <ol className="mt-6 grid gap-3 sm:grid-cols-3">
                  {[
                    {
                      index: "1",
                      icon: UploadCloud,
                      title: "准备文档",
                      desc:
                        documents.length > 0
                          ? `已有 ${documents.length} 份文档就绪`
                          : "上传招标文件与企业材料 PDF",
                      done: documents.length > 0,
                    },
                    {
                      index: "2",
                      icon: Loader2,
                      title: "启动分析",
                      desc: job
                        ? `当前状态：${ANALYSIS_STATUS_META[job.status].label}`
                        : "提取要求、匹配证据并校验规则",
                      done: job?.status === "completed",
                    },
                    {
                      index: "3",
                      icon: LayoutGrid,
                      title: "核对矩阵",
                      desc: "逐条查看证据原文与人工复核",
                      done: false,
                    },
                  ].map((step) => (
                    <li
                      key={step.index}
                      className="rounded-2xl border border-line bg-canvas/45 px-4 py-4"
                    >
                      <div className="flex items-center justify-between">
                        <span
                          className={cn(
                            "grid size-8 place-items-center rounded-lg border",
                            step.done
                              ? "border-ok/30 bg-ok/10 text-ok"
                              : "border-line-strong bg-elevated text-ink-muted",
                          )}
                        >
                          <step.icon className="size-4" aria-hidden="true" />
                        </span>
                        <span className="font-mono text-xs text-ink-faint">
                          0{step.index}
                        </span>
                      </div>
                      <div className="mt-3 text-sm font-medium text-ink">{step.title}</div>
                      <p className="mt-1 text-xs leading-relaxed text-ink-faint">
                        {step.desc}
                      </p>
                    </li>
                  ))}
                </ol>
                <div className="mt-6 flex justify-center">
                  <Button variant="primary" onClick={() => setDocsOpen(true)}>
                    <Files className="size-4" aria-hidden="true" />
                    {documents.length === 0 ? "上传文档并开始" : "打开文档与分析"}
                  </Button>
                </div>
              </div>
            )}
          </section>
        ) : (
          <div className="mt-5 grid min-w-0 gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
            <section
              aria-labelledby="matrix-heading"
              className="overflow-hidden rounded-2xl border border-line bg-surface"
            >
              <header className="flex flex-col gap-3 border-b border-line px-5 py-4 sm:flex-row sm:items-end sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 id="matrix-heading" className="text-base font-semibold text-ink">
                      符合性矩阵
                    </h2>
                    <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
                      {filteredRows.length} / {rows.length}
                    </span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink-faint">
                    点击任意行查看原文、材料证据、规则校验与人工复核；支持搜索、排序与分页。
                    {mode === "demo"
                      ? " 演示数据来自共享示例，未执行真实分析。"
                      : " 状态与证据来自后端持久化分析结果。"}
                  </p>
                </div>
                {filtersActive ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={resetFilters}
                    className="self-start sm:self-auto"
                  >
                    <X className="size-3.5" aria-hidden="true" />
                    清除筛选
                  </Button>
                ) : null}
              </header>

              <div className="space-y-3 border-b border-line px-5 py-4">
                <div className="flex flex-col gap-2 lg:flex-row lg:items-center">
                  <div className="relative min-w-0 flex-1 lg:max-w-sm">
                    <Search
                      className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-ink-faint"
                      aria-hidden="true"
                    />
                    <Input
                      type="search"
                      aria-label="搜索要求或证据"
                      value={state.query}
                      onChange={(event) => update({ query: event.target.value })}
                      placeholder="搜索要求或证据原文…"
                      className="pl-9"
                    />
                  </div>
                  <div className="flex items-center gap-2">
                    <ArrowUpDown className="size-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
                    <Select
                      ariaLabel="排序方式"
                      value={state.sort}
                      onValueChange={(value) => update({ sort: value as SortKey })}
                      options={SORT_OPTIONS}
                      className="w-[152px]"
                    />
                  </div>
                  <div
                    role="group"
                    aria-label="快捷视图"
                    className="flex flex-wrap items-center gap-2 lg:ml-auto"
                  >
                    <button
                      type="button"
                      aria-pressed={state.review === "unreviewed"}
                      onClick={() =>
                        update({
                          review: state.review === "unreviewed" ? "all" : "unreviewed",
                          focus: "all",
                        })
                      }
                      className={`${baseFilterButton} ${
                        state.review === "unreviewed" ? activeFilterButton : inactiveFilterButton
                      }`}
                    >
                      待人工复核
                      <span className="text-xs opacity-70">{pendingReviewCount}</span>
                    </button>
                    <button
                      type="button"
                      aria-pressed={state.focus === "high_risk"}
                      onClick={() =>
                        update({
                          focus: state.focus === "high_risk" ? "all" : "high_risk",
                          review: "all",
                        })
                      }
                      className={`${baseFilterButton} ${
                        state.focus === "high_risk" ? activeFilterButton : inactiveFilterButton
                      }`}
                    >
                      高 / 严重风险
                      <span className="text-xs opacity-70">{highRiskRowCount}</span>
                    </button>
                  </div>
                </div>

                <div className="flex items-start gap-2">
                  <Filter className="mt-1.5 size-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
                  <div className="min-w-0 flex-1 space-y-2">
                    <div
                      role="group"
                      aria-label="按要求类别筛选"
                      className="flex flex-wrap items-center gap-2"
                    >
                      <span className="w-14 shrink-0 text-xs text-ink-faint">要求类别</span>
                      <button
                        type="button"
                        aria-pressed={state.category === "all"}
                        onClick={() => update({ category: "all" })}
                        className={`${baseFilterButton} ${
                          state.category === "all" ? activeFilterButton : inactiveFilterButton
                        }`}
                      >
                        全部
                        <span className="text-xs opacity-70">{rows.length}</span>
                      </button>
                      {CATEGORY_ORDER.map((category) => {
                        const active = state.category === category;
                        return (
                          <button
                            key={category}
                            type="button"
                            aria-pressed={active}
                            onClick={() => toggleCategoryFilter(category)}
                            className={`${baseFilterButton} ${
                              active ? activeFilterButton : inactiveFilterButton
                            }`}
                          >
                            {CATEGORY_META[category].label}
                            <span className="text-xs opacity-70">
                              {categoryCounts[category]}
                            </span>
                          </button>
                        );
                      })}
                    </div>

                    <div
                      role="group"
                      aria-label="按匹配状态筛选"
                      className="flex flex-wrap items-center gap-2"
                    >
                      <span className="w-14 shrink-0 text-xs text-ink-faint">匹配状态</span>
                      <button
                        type="button"
                        aria-pressed={state.status === "all"}
                        onClick={() => update({ status: "all" })}
                        className={`${baseFilterButton} ${
                          state.status === "all" ? activeFilterButton : inactiveFilterButton
                        }`}
                      >
                        全部
                        <span className="text-xs opacity-70">{rows.length}</span>
                      </button>
                      {STATUS_ORDER.map((status) => {
                        const meta = STATUS_META[status];
                        const active = state.status === status;
                        return (
                          <button
                            key={status}
                            type="button"
                            aria-pressed={active}
                            onClick={() => toggleStatusFilter(status)}
                            className={`${baseFilterButton} ${
                              active ? activeFilterButton : inactiveFilterButton
                            }`}
                            title={meta.hint}
                          >
                            <span
                              aria-hidden="true"
                              className={`size-1.5 rounded-full ${meta.dotClass ?? "bg-ink-faint"}`}
                            />
                            {meta.label}
                            <span className="text-xs opacity-70">
                              {statusCounts[status]}
                            </span>
                          </button>
                        );
                      })}
                    </div>

                    <div
                      role="group"
                      aria-label="按风险等级筛选"
                      className="flex flex-wrap items-center gap-2"
                    >
                      <span className="w-14 shrink-0 text-xs text-ink-faint">风险等级</span>
                      <button
                        type="button"
                        aria-pressed={state.risk === "all"}
                        onClick={() => update({ risk: "all" })}
                        className={`${baseFilterButton} ${
                          state.risk === "all" ? activeFilterButton : inactiveFilterButton
                        }`}
                      >
                        全部风险
                        <span className="text-xs opacity-70">{rows.length}</span>
                      </button>
                      {SEVERITY_ORDER.map((severity) => {
                        const meta = SEVERITY_META[severity];
                        const active = state.risk === severity;
                        return (
                          <button
                            key={severity}
                            type="button"
                            aria-pressed={active}
                            onClick={() => toggleRiskFilter(severity)}
                            className={`${baseFilterButton} ${
                              active ? activeFilterButton : inactiveFilterButton
                            }`}
                            title={meta.hint}
                          >
                            <span
                              aria-hidden="true"
                              className={`size-1.5 rounded-full ${meta.dotClass ?? "bg-ink-faint"}`}
                            />
                            {meta.label}
                            <span className="text-xs opacity-70">
                              {riskCounts[severity]}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </div>

              {filteredRows.length === 0 ? (
                <EmptyState
                  icon={Search}
                  title="没有同时符合当前筛选条件的要求"
                  description="可调整关键词、类别、匹配状态、风险等级或快捷视图筛选。"
                  className="m-5 border-0 bg-transparent py-12"
                  action={
                    <Button variant="outline" size="sm" onClick={resetFilters}>
                      清除筛选
                    </Button>
                  }
                />
              ) : isDesktop ? (
                <div className="overflow-x-auto">
                  <table className="w-full table-fixed border-collapse text-left text-sm">
                    <thead>
                      <tr className="border-b border-line bg-canvas/40 text-xs font-medium text-ink-faint">
                        <th scope="col" className="w-[28%] px-5 py-3 font-medium">
                          要求
                        </th>
                        <th scope="col" className="w-[34%] px-3 py-3 font-medium">
                          材料证据
                        </th>
                        <th scope="col" className="w-[14%] px-3 py-3 font-medium">
                          匹配状态
                        </th>
                        <th scope="col" className="w-[10%] px-3 py-3 font-medium">
                          风险
                        </th>
                        <th scope="col" className="w-[14%] px-5 py-3 font-medium">
                          人工复核
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {paginatedRows.map((row) => {
                        const requirement = row.requirement;
                        const match = row.match;
                        const active = state.selectedId === requirement.id;
                        const evidenceFiles = evidenceFilesFor(row);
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
                            className={`group cursor-pointer border-b border-line/60 align-top transition-colors last:border-b-0 ${
                              active ? "bg-accent/[0.06]" : "hover:bg-elevated/40"
                            }`}
                          >
                            <td className="relative px-5 py-4">
                              {active ? (
                                <span
                                  className="absolute inset-y-2 left-0 w-0.5 rounded-r bg-accent"
                                  aria-hidden="true"
                                />
                              ) : null}
                              {renderRowLabels(row)}
                              <div className="mt-2 font-medium text-ink transition-colors group-hover:text-accent-strong">
                                {requirement.name}
                              </div>
                              <div className="mt-1 max-w-md text-xs leading-relaxed text-ink-faint">
                                {requirement.description}
                              </div>
                            </td>
                            <td className="px-3 py-4 text-xs text-ink-muted">
                              <div className="flex items-start gap-2">
                                <Files
                                  className="mt-0.5 size-3.5 shrink-0 text-ink-faint"
                                  aria-hidden="true"
                                />
                                <div>
                                  {match && match.evidence.length > 0 ? (
                                    <>
                                      <div className="leading-relaxed">
                                        {evidenceFiles.length > 0
                                          ? evidenceFiles.join("、")
                                          : "存在可引用证据"}
                                      </div>
                                      <div className="mt-1 text-xs text-ink-faint">
                                        {match.evidence.length} 处证据 · 可追溯到原文
                                      </div>
                                    </>
                                  ) : match?.status === "missing" ? (
                                    <>
                                      <div className="leading-relaxed">
                                        当前上传材料中未找到证据
                                      </div>
                                      <div className="mt-1 text-xs text-warn/90">
                                        仅表示材料缺失，不代表企业实际不合格
                                      </div>
                                    </>
                                  ) : (
                                    <>
                                      <div className="leading-relaxed">0 处可引用证据</div>
                                      <div className="mt-1 text-xs text-warn/90">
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
                                <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-faint">
                                  待分析
                                </span>
                              )}
                            </td>
                            <td className="px-3 py-4">
                              {row.highestSeverity ? (
                                <span className="inline-flex flex-wrap items-center gap-1.5">
                                  <RiskBadge severity={row.highestSeverity} />
                                  {row.severities.length > 1 ? (
                                    <span className="text-xs text-ink-faint">
                                      +{row.severities.length - 1}
                                    </span>
                                  ) : null}
                                </span>
                              ) : (
                                <span className="text-xs text-ink-faint">无风险</span>
                              )}
                            </td>
                            <td className="px-5 py-4">
                              {match ? (
                                <ReviewBadge status={match.review_status} />
                              ) : (
                                <span className="text-xs text-ink-faint">—</span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="divide-y divide-line/60">
                  {paginatedRows.map((row) => {
                    const requirement = row.requirement;
                    const match = row.match;
                    const evidenceFiles = evidenceFilesFor(row);
                    return (
                      <button
                        key={requirement.id}
                        type="button"
                        data-testid={`req-card-${requirement.id}`}
                        onClick={() => openRequirement(requirement.id)}
                        className="block w-full px-4 py-4 text-left transition-colors hover:bg-elevated/40"
                      >
                        {renderRowLabels(row)}
                        <div className="mt-2 text-sm font-medium text-ink">
                          {requirement.name}
                        </div>
                        <p className="mt-1 text-xs leading-relaxed text-ink-faint">
                          {requirement.description}
                        </p>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          {match ? <StatusBadge status={match.status} /> : null}
                          {row.highestSeverity ? <RiskBadge severity={row.highestSeverity} /> : null}
                          {match ? <ReviewBadge status={match.review_status} /> : null}
                        </div>
                        {match && match.evidence.length > 0 ? (
                          <p className="mt-2 text-xs text-ink-faint">
                            证据：{evidenceFiles.join("、") || "存在可引用证据"}（
                            {match.evidence.length} 处）
                          </p>
                        ) : null}
                      </button>
                    );
                  })}
                </div>
              )}

              <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3.5 text-xs text-ink-faint">
                <span>
                  {filteredRows.length === 0
                    ? "共 0 条"
                    : `显示 ${rangeStart}–${rangeEnd} 条 · 共 ${filteredRows.length} 条`}
                  {filtersActive && filteredRows.length !== rows.length
                    ? `（全部 ${rows.length} 条）`
                    : ""}
                </span>
                <div className="flex shrink-0 items-center gap-2">
                  <Select
                    size="sm"
                    ariaLabel="每页条数"
                    value={String(state.pageSize)}
                    onValueChange={(value) =>
                      update({ pageSize: Number(value) as PageSize })
                    }
                    options={PAGE_SIZES.map((size) => ({
                      value: String(size),
                      label: `${size} 条/页`,
                    }))}
                    className="h-8 w-[108px]"
                  />
                  <Button
                    variant="secondary"
                    size="icon"
                    aria-label="上一页"
                    className="size-8"
                    disabled={currentPage <= 1}
                    onClick={() => update({ page: currentPage - 1 })}
                  >
                    <ChevronLeft className="size-4" aria-hidden="true" />
                  </Button>
                  <span className="min-w-[84px] text-center text-ink-muted">
                    第 {currentPage} / {totalPages} 页
                  </span>
                  <Button
                    variant="secondary"
                    size="icon"
                    aria-label="下一页"
                    className="size-8"
                    disabled={currentPage >= totalPages}
                    onClick={() => update({ page: currentPage + 1 })}
                  >
                    <ChevronRight className="size-4" aria-hidden="true" />
                  </Button>
                </div>
              </footer>
            </section>

            <aside className="min-w-0 lg:sticky lg:top-[76px] lg:self-start">
              <section className="overflow-hidden rounded-2xl border border-line bg-surface">
                <Tabs
                  value={rightTab}
                  onValueChange={(value) => setRightTab(value as "risks" | "tasks")}
                >
                  <div className="border-b border-line px-4 pb-4 pt-4">
                    <div className="flex items-center justify-between gap-2">
                      <h2 id="action-heading" className="text-base font-semibold text-ink">
                        风险与待办
                      </h2>
                      <span className="text-xs text-ink-faint">
                        {sortedRisks.length} 风险 · {tasks.length} 待办
                      </span>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-ink-faint">
                      将缺失、过期、不一致与待复核转换为可追踪动作。
                    </p>
                    <TabsList className="mt-3" aria-label="风险与待办切换">
                      <TabsTrigger value="risks">
                        <ShieldAlert className="size-3.5" aria-hidden="true" />
                        风险
                        <span className="rounded-full bg-canvas px-1.5 text-xs text-ink-faint">
                          {sortedRisks.length}
                        </span>
                      </TabsTrigger>
                      <TabsTrigger value="tasks">
                        <ListTodo className="size-3.5" aria-hidden="true" />
                        待办
                        <span className="rounded-full bg-canvas px-1.5 text-xs text-ink-faint">
                          {tasks.length}
                        </span>
                      </TabsTrigger>
                    </TabsList>
                  </div>

                  <TabsContent
                    value="risks"
                    className="min-w-0 max-h-[520px] space-y-2 overflow-x-hidden overflow-y-auto p-3"
                  >
                    <div
                      role="group"
                      aria-label="按风险处理状态筛选"
                      className="flex flex-wrap items-center gap-1.5 px-0.5 pb-1"
                    >
                      <button
                        type="button"
                        aria-pressed={riskStatusFilter === "all"}
                        onClick={() => setRiskStatusFilter("all")}
                        className={`${baseFilterButton} ${
                          riskStatusFilter === "all" ? activeFilterButton : inactiveFilterButton
                        }`}
                      >
                        全部
                        <span className="text-xs opacity-70">{sortedRisks.length}</span>
                      </button>
                      {RISK_STATUS_ORDER.map((status) => (
                        <button
                          key={status}
                          type="button"
                          aria-pressed={riskStatusFilter === status}
                          onClick={() => setRiskStatusFilter(status)}
                          className={`${baseFilterButton} ${
                            riskStatusFilter === status ? activeFilterButton : inactiveFilterButton
                          }`}
                          title={RISK_STATUS_META[status].hint}
                        >
                          <span
                            aria-hidden="true"
                            className={`size-1.5 rounded-full ${RISK_STATUS_META[status].dotClass ?? "bg-ink-faint"}`}
                          />
                          {RISK_STATUS_META[status].label}
                          <span className="text-xs opacity-70">{riskStatusCounts[status]}</span>
                        </button>
                      ))}
                    </div>
                    {filteredRisks.length === 0 ? (
                      <p className="rounded-xl border border-dashed border-line-strong bg-canvas/40 px-3 py-3 text-xs text-ink-faint">
                        {sortedRisks.length === 0
                          ? "当前没有风险记录。"
                          : "该处理状态下暂无风险记录。"}
                      </p>
                    ) : (
                      filteredRisks.map((risk) => {
                        const linked = requirementById.get(risk.requirement_id);
                        return (
                          <RiskCard
                            key={risk.id}
                            risk={risk}
                            linkedRequirementName={linked?.name ?? null}
                            onOpen={openRequirement}
                            onStatusChange={handleUpdateRisk}
                          />
                        );
                      })
                    )}
                  </TabsContent>

                  <TabsContent
                    value="tasks"
                    className="min-w-0 max-h-[520px] space-y-2 overflow-x-hidden overflow-y-auto p-3"
                  >
                    {tasks.length === 0 ? (
                      <p className="rounded-xl border border-dashed border-line-strong bg-canvas/40 px-3 py-3 text-xs text-ink-faint">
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
                          <TaskCard
                            key={task.id}
                            task={task}
                            linkedRequirementName={linkedRequirement?.name ?? null}
                            targetRequirementId={targetRequirementId}
                            onOpen={openRequirement}
                            onStatusChange={handleUpdateTask}
                          />
                        );
                      })
                    )}
                  </TabsContent>
                </Tabs>

                <div className="space-y-3 border-t border-line bg-canvas/40 px-4 py-4">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="text-ink-faint">人工复核进度</span>
                    <span className="font-medium text-ink-muted">
                      {confirmedCount} / {rows.length} 已确认
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-elevated">
                    <div
                      className="h-full rounded-full bg-accent transition-all"
                      style={{ width: `${progressPct}%` }}
                    />
                  </div>
                  <p className="text-xs leading-relaxed text-ink-faint">
                    {mode === "api"
                      ? "复核操作会提交到后端并持久化，刷新页面后恢复已保存结果。"
                      : "演示模式：复核仅更新本地状态，刷新后恢复示例初始值。"}
                  </p>
                  <div className="rounded-xl border border-line bg-surface px-3 py-2.5 text-xs leading-relaxed text-ink-faint">
                    <span className="inline-flex items-center gap-1 font-medium text-ink-muted">
                      <Info className="size-3.5" aria-hidden="true" />
                      边界提醒
                    </span>
                    <p className="mt-1">
                      “材料缺失”只表示当前上传材料中未找到证据，不能表述为企业实际不具备资格或不合格。
                    </p>
                  </div>
                </div>
              </section>
            </aside>
          </div>
        )}

        <SiteFooter />
      </main>

      <Sheet
        open={docsOpen}
        onOpenChange={setDocsOpen}
        title={docsSection === "settings" ? "项目设置" : "文件材料与分析"}
        description={docsSection === "settings" ? "查看项目资料并管理项目生命周期。" : "上传并管理文档、查看解析状态，启动或重新运行分析任务。"}
        testId="docs-sheet"
        widthClassName="max-w-[720px]"
      >
        <div className="space-y-5 p-5 sm:p-6">
          {docsSection === "settings" ? <section
            aria-labelledby="project-info-heading"
            className="rounded-2xl border border-line bg-canvas/45 p-4"
          >
            <h2 id="project-info-heading" className="text-sm font-semibold text-ink">
              项目信息
            </h2>
            <dl className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
              {[
                { label: "采购单位", value: project.purchaser ?? "未填写" },
                { label: "项目编号", value: project.project_code ?? "未填写" },
                { label: "创建时间", value: formatTimestamp(project.created_at) },
                { label: "更新时间", value: formatTimestamp(project.updated_at) },
                {
                  label: "外发许可",
                  value: `${allowedExternalCount} 份允许 / ${documents.length - allowedExternalCount} 份禁止`,
                },
                { label: "项目 ID", value: project.id, mono: true },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-xl border border-line bg-surface/60 px-3 py-2.5"
                >
                  <dt className="text-ink-faint">{item.label}</dt>
                  <dd className={`mt-1 break-all text-ink ${item.mono ? "font-mono" : ""}`}>
                    {item.value}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="mt-3 space-y-2 rounded-xl border border-line bg-surface/60 px-3 py-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-ink-faint">数据来源</span>
                {documents.length === 0 ? (
                  <span className="text-ink-faint">暂无文档</span>
                ) : (
                  (Object.keys(DATA_ORIGIN_META) as Array<keyof typeof DATA_ORIGIN_META>).map(
                    (origin) =>
                      originCounts[origin] ? (
                        <span key={origin} className="inline-flex items-center gap-1.5">
                          <DataOriginBadge origin={origin} />
                          <span className="text-ink-faint">× {originCounts[origin]}</span>
                        </span>
                      ) : null,
                  )
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-ink-faint">分析引擎</span>
                {providerSummaries.length === 0 ? (
                  <span className="text-ink-faint">尚无匹配结果</span>
                ) : (
                  providerSummaries.map((summary) => (
                    <span
                      key={`${summary.provider}-${summary.model}-${summary.promptVersion}`}
                      className="inline-flex items-center gap-1.5"
                    >
                      <ProviderBadge
                        provider={summary.provider}
                        model={summary.model}
                        promptVersion={summary.promptVersion}
                      />
                      <span className="text-ink-faint">× {summary.count}</span>
                    </span>
                  ))
                )}
                {provider_runs.length > 0 ? (
                  <span className="text-ink-faint">
                    运行记录 {provider_runs.length} 条（调用合计{" "}
                    {provider_runs.reduce((sum, run) => sum + run.call_count, 0)} 次）
                  </span>
                ) : null}
              </div>
            </div>
          </section> : null}

          {docsSection === "settings" ? (
            projectSettingsSlot
          ) : (
            <>
              {pipelineProfileSlot}
              {analysisSlot}
              {documentsSlot ?? <DefaultDocumentList documents={documents} />}
              <p className="text-xs leading-relaxed text-ink-faint">
                证据引用统一使用 PDF 物理页码（从 1 开始）与已持久化的 block 标识；当前仅展示原文、页码与定位标识，不提供页面高亮。
              </p>
            </>
          )}
        </div>
      </Sheet>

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
          onUpdateRisk={handleUpdateRisk}
          onClose={closeDrawer}
        />
      ) : null}
    </div>
  );
}
