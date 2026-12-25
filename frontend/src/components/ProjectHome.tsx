"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  ArrowRight,
  ArrowUpDown,
  Building2,
  CheckCircle2,
  ClipboardList,
  FolderKanban,
  FolderPlus,
  Plus,
  Search,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import type { DashboardSummary, Project } from "@/lib/types";
import {
  createProject,
  deleteProject,
  errorCode,
  errorMessage,
  getDashboardSummary,
  listProjects,
} from "@/lib/api";
import { demoDashboardSummary, demoProjectDescription, isDemoMode, loadDemoAnalysisBundle } from "@/lib/demo";
import { bundleFromAnalysis } from "@/lib/demo";
import { formatTimestamp } from "@/lib/viewModel";
import { AppHeader, DemoModeBanner, ErrorPanel, LoadingPanel, SiteFooter } from "./Shell";
import { Button } from "./ui/Button";
import { Input, Label, Textarea } from "./ui/Field";
import { Modal } from "./ui/Dialog";
import { Select } from "./ui/Select";
import { EmptyState } from "./ui/EmptyState";
import { Skeleton } from "./ui/Skeleton";
import { StatCard } from "./ui/StatCard";

interface LoadError {
  code: string;
  message: string;
}

type SortKey = "updated_desc" | "created_desc" | "name_asc";

const SORT_OPTIONS: Array<{ value: SortKey; label: string }> = [
  { value: "updated_desc", label: "最近更新" },
  { value: "created_desc", label: "最近创建" },
  { value: "name_asc", label: "按名称排序" },
];

function timestampValue(value: string | null): number {
  if (!value) return 0;
  const parsed = new Date(value).getTime();
  return Number.isNaN(parsed) ? 0 : parsed;
}

function ProjectCard({
  project,
  href,
  badge,
  description,
  onDeleteRequest,
}: {
  project: Project;
  href: string;
  badge?: string;
  description?: string | null;
  onDeleteRequest?: (project: Project) => void;
}) {
  const shownDescription = description === undefined ? project.description : description;
  return (
    <article className="group flex flex-col rounded-2xl border border-line bg-surface p-5 transition-all hover:border-accent/40 hover:bg-elevated/40">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl border border-line-strong bg-elevated text-ink-muted transition-colors group-hover:border-accent/40 group-hover:text-accent-strong">
            <FolderKanban className="size-4" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h3 className="break-words text-base font-semibold leading-snug text-ink">
              <Link href={href} className="transition-colors hover:text-accent-strong">
                {project.name}
              </Link>
            </h3>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-faint">
              <span className="rounded-md border border-line bg-canvas/60 px-1.5 py-0.5 font-mono text-ink-muted">
                {project.project_code ?? "未填写编号"}
              </span>
              {badge ? (
                <span className="rounded-full border border-warn/30 bg-warn/10 px-2 py-0.5 text-warn">
                  {badge}
                </span>
              ) : null}
            </div>
          </div>
        </div>
      </div>
      {shownDescription ? (
        <p className="mt-3 line-clamp-2 text-sm leading-relaxed text-ink-muted">
          {shownDescription}
        </p>
      ) : null}
      <dl className="mt-4 grid gap-2 text-xs sm:grid-cols-2">
        <div className="flex items-center gap-1.5 text-ink-muted">
          <Building2 className="size-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
          <dt className="sr-only">采购单位</dt>
          <dd className="truncate">{project.purchaser ?? "未填写采购单位"}</dd>
        </div>
        <div className="text-ink-faint sm:text-right">
          更新于 {formatTimestamp(project.updated_at ?? project.created_at)}
        </div>
      </dl>
      <div className="mt-4 flex items-center justify-between border-t border-line pt-3.5">
        {onDeleteRequest ? (
          <button
            type="button"
            onClick={() => onDeleteRequest(project)}
            aria-label={`删除项目 ${project.name}`}
            className="inline-flex items-center gap-1.5 rounded-lg border border-transparent px-2.5 py-1.5 text-xs font-medium text-risk transition-colors hover:border-risk/35 hover:bg-risk/10"
          >
            <Trash2 className="size-3.5" aria-hidden="true" />
            删除项目
          </button>
        ) : (
          <span />
        )}
        <Link
          href={href}
          className="inline-flex items-center gap-1.5 rounded-lg border border-accent/40 bg-accent/10 px-3 py-1.5 text-xs font-medium text-accent-strong transition-colors hover:bg-accent/20"
        >
          进入工作台
          <ArrowRight className="size-3.5" aria-hidden="true" />
        </Link>
      </div>
    </article>
  );
}

export function ProjectHome({ demoMode }: { demoMode?: boolean }) {
  const mode: "api" | "demo" = (demoMode ?? isDemoMode()) ? "demo" : "api";
  const router = useRouter();
  const [projects, setProjects] = useState<Project[]>([]);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<LoadError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("updated_desc");
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [projectCode, setProjectCode] = useState("");
  const [purchaser, setPurchaser] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<LoadError | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Project | null>(null);
  const [deletingProject, setDeletingProject] = useState(false);
  const [deleteProjectError, setDeleteProjectError] = useState<string | null>(null);
  const [demoBadge, setDemoBadge] = useState<string | undefined>(undefined);

  useEffect(() => {
    if (mode === "demo") {
      let cancelled = false;
      setLoading(true);
      setLoadError(null);
      loadDemoAnalysisBundle()
        .then((bundle) => {
          if (cancelled) return;
          const demoBundle = bundleFromAnalysis(bundle);
          setProjects([demoBundle.project]);
          setSummary(demoDashboardSummary(demoBundle));
          setDemoBadge("演示示例 · 非真实项目");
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
    Promise.all([listProjects(controller.signal), getDashboardSummary(controller.signal)])
      .then(([items, summaryData]) => {
        if (controller.signal.aborted) return;
        setProjects(items);
        setSummary(summaryData);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof DOMException && error.name === "AbortError") return;
        setLoadError({ code: errorCode(error), message: errorMessage(error) });
        setLoading(false);
      });
    return () => controller.abort();
  }, [mode, reloadKey]);

  const visibleProjects = useMemo(() => {
    const query = search.trim().toLowerCase();
    const filtered = query
      ? projects.filter((project) =>
          [project.name, project.project_code, project.purchaser, project.description]
            .filter(Boolean)
            .some((field) => String(field).toLowerCase().includes(query)),
        )
      : projects;
    return [...filtered].sort((a, b) => {
      if (sortKey === "name_asc") return a.name.localeCompare(b.name, "zh-Hans-CN");
      if (sortKey === "created_desc") {
        return timestampValue(b.created_at) - timestampValue(a.created_at);
      }
      return (
        timestampValue(b.updated_at ?? b.created_at) - timestampValue(a.updated_at ?? a.created_at)
      );
    });
  }, [projects, search, sortKey]);

  const openCreate = () => {
    setCreateError(null);
    setCreateOpen(true);
  };

  const handleCreate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (creating) return;
    if (name.trim().length === 0) {
      setCreateError({ code: "validation_error", message: "请填写项目名称。" });
      return;
    }
    setCreating(true);
    setCreateError(null);
    try {
      const created = await createProject({
        name: name.trim(),
        project_code: projectCode.trim().length > 0 ? projectCode.trim() : null,
        purchaser: purchaser.trim().length > 0 ? purchaser.trim() : null,
        description: description.trim().length > 0 ? description.trim() : null,
      });
      setName("");
      setProjectCode("");
      setPurchaser("");
      setDescription("");
      setCreateOpen(false);
      router.push(`/projects/${created.id}`);
    } catch (error: unknown) {
      setCreateError({ code: errorCode(error), message: errorMessage(error) });
    } finally {
      setCreating(false);
    }
  };

  const handleConfirmDeleteProject = async () => {
    if (!deleteTarget || deletingProject) return;
    setDeletingProject(true);
    setDeleteProjectError(null);
    try {
      await deleteProject(deleteTarget.id);
      setProjects((current) =>
        current.filter((project) => project.id !== deleteTarget.id),
      );
      setDeleteTarget(null);
      setReloadKey((value) => value + 1);
    } catch (error: unknown) {
      setDeleteProjectError(errorMessage(error));
    } finally {
      setDeletingProject(false);
    }
  };

  const summaryCards = summary
    ? [
        {
          label: "项目总数",
          value: summary.project_count,
          hint: "全部招投标项目",
          icon: FolderKanban,
          tone: "neutral" as const,
          testId: "stat-projects",
        },
        {
          label: "已完成分析",
          value: summary.analyzed_project_count,
          hint: "最新分析任务已完成的项目",
          icon: CheckCircle2,
          tone: "ok" as const,
          testId: "stat-analyzed",
        },
        {
          label: "待复核要求",
          value: summary.pending_review_count,
          hint: "尚未人工复核的匹配结果",
          icon: ClipboardList,
          tone: "accent" as const,
          testId: "stat-pending",
        },
        {
          label: "高风险项",
          value: summary.high_risk_count,
          hint: "严重与高风险记录",
          icon: ShieldAlert,
          tone: "risk" as const,
          testId: "stat-risk",
        },
      ]
    : [];

  return (
    <div className="min-h-screen">
      <AppHeader mode={mode} subtitle="招投标符合性核查 · 项目总览" />
      <main className="mx-auto max-w-[1320px] px-4 py-6 sm:px-6 lg:px-8">
        {mode === "demo" ? <DemoModeBanner /> : null}

        <section
          aria-labelledby="projects-heading"
          className={mode === "demo" ? "mt-5" : ""}
        >
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h1 id="projects-heading" className="text-2xl font-semibold tracking-tight text-ink">
                项目总览
              </h1>
              <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-ink-muted">
                {mode === "demo"
                  ? "当前展示共享契约合成示例项目，不请求后端。"
                  : "管理招投标项目，上传招标文件与企业材料，跟踪要求、证据与人工复核进度。"}
              </p>
            </div>
            {mode === "api" ? (
              <Button variant="primary" onClick={openCreate}>
                <Plus className="size-4" aria-hidden="true" />
                新建项目
              </Button>
            ) : null}
          </div>

          {loading ? (
            <div className="mt-6 space-y-4">
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-hidden="true">
                {[0, 1, 2, 3].map((item) => (
                  <div key={item} className="rounded-2xl border border-line bg-surface px-4 py-4">
                    <div className="flex items-center justify-between">
                      <Skeleton className="h-3 w-16" />
                      <Skeleton className="size-8 rounded-lg" />
                    </div>
                    <Skeleton className="mt-3 h-7 w-14" />
                    <Skeleton className="mt-3 h-3 w-32" />
                  </div>
                ))}
              </div>
              <LoadingPanel message="正在加载项目列表…" />
            </div>
          ) : loadError ? (
            <div className="mt-6">
              <ErrorPanel
                title={mode === "demo" ? "演示示例加载失败" : "项目列表加载失败"}
                code={loadError.code}
                message={loadError.message}
                onRetry={mode === "api" ? () => setReloadKey((value) => value + 1) : undefined}
              />
            </div>
          ) : (
            <>
              <div
                aria-label="数据概览"
                className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4"
              >
                {summaryCards.map((card) => (
                  <StatCard
                    key={card.label}
                    label={card.label}
                    value={card.value}
                    hint={card.hint}
                    icon={card.icon}
                    tone={card.tone}
                    testId={card.testId}
                  />
                ))}
              </div>

              <section aria-labelledby="project-list-heading" className="mt-8">
                <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                  <div className="flex items-center gap-2">
                    <h2 id="project-list-heading" className="text-base font-semibold text-ink">
                      项目列表
                    </h2>
                    <span className="rounded-full border border-line bg-elevated px-2 py-0.5 text-xs text-ink-muted">
                      {visibleProjects.length} / {projects.length}
                    </span>
                  </div>
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <div className="relative sm:w-72">
                      <Search
                        className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-ink-faint"
                        aria-hidden="true"
                      />
                      <Input
                        type="search"
                        aria-label="搜索项目"
                        value={search}
                        onChange={(event) => setSearch(event.target.value)}
                        placeholder="搜索项目名称、编号或采购单位"
                        className="pl-9"
                      />
                    </div>
                    <div className="flex items-center gap-2">
                      <ArrowUpDown className="size-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
                      <Select
                        ariaLabel="排序方式"
                        value={sortKey}
                        onValueChange={(value) => setSortKey(value as SortKey)}
                        options={SORT_OPTIONS}
                        className="w-[140px]"
                      />
                    </div>
                  </div>
                </div>

                <div className="mt-4">
                  {demoBadge && projects.length === 1 ? (
                    <div className="grid gap-4 md:grid-cols-2">
                      <ProjectCard
                        project={projects[0]}
                        href={`/projects/${projects[0].id}`}
                        badge={demoBadge}
                        description={demoProjectDescription(projects[0].description)}
                      />
                    </div>
                  ) : projects.length === 0 ? (
                    <EmptyState
                      icon={FolderPlus}
                      title="还没有项目"
                      description="创建第一个项目，上传招标文件和企业材料，开始招投标符合性分析。"
                      action={
                        mode === "api" ? (
                          <Button variant="primary" size="sm" onClick={openCreate}>
                            <Plus className="size-3.5" aria-hidden="true" />
                            新建项目
                          </Button>
                        ) : undefined
                      }
                    />
                  ) : visibleProjects.length === 0 ? (
                    <EmptyState
                      icon={Search}
                      title="没有匹配的项目"
                      description="尝试调整搜索关键词，或清空搜索查看全部项目。"
                      action={
                        <Button variant="secondary" size="sm" onClick={() => setSearch("")}>
                          <X className="size-3.5" aria-hidden="true" />
                          清空搜索
                        </Button>
                      }
                    />
                  ) : (
                    <div className="grid gap-4 md:grid-cols-2">
                      {visibleProjects.map((project) => (
                        <ProjectCard
                          key={project.id}
                          project={project}
                          href={`/projects/${project.id}`}
                          badge={mode === "demo" ? "演示示例 · 非真实项目" : undefined}
                          onDeleteRequest={
                            mode === "api"
                              ? (target) => {
                                  setDeleteProjectError(null);
                                  setDeleteTarget(target);
                                }
                              : undefined
                          }
                        />
                      ))}
                    </div>
                  )}
                </div>
              </section>
            </>
          )}
        </section>

        <SiteFooter />
      </main>

      {mode === "api" ? (
        <Modal
          open={createOpen}
          onOpenChange={(open) => {
            setCreateOpen(open);
            if (!open) setCreateError(null);
          }}
          title="新建项目"
          description="填写项目基本信息，创建后将直接进入工作台。"
          size="md"
        >
          <form onSubmit={handleCreate} className="space-y-4">
            <div>
              <Label htmlFor="project-name">项目名称</Label>
              <Input
                id="project-name"
                type="text"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="例如：某市政务云运维服务采购项目"
                className="mt-1.5"
              />
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <Label htmlFor="project-code">项目编号（可选）</Label>
                <Input
                  id="project-code"
                  type="text"
                  value={projectCode}
                  onChange={(event) => setProjectCode(event.target.value)}
                  className="mt-1.5"
                />
              </div>
              <div>
                <Label htmlFor="project-purchaser">采购单位（可选）</Label>
                <Input
                  id="project-purchaser"
                  type="text"
                  value={purchaser}
                  onChange={(event) => setPurchaser(event.target.value)}
                  className="mt-1.5"
                />
              </div>
            </div>
            <div>
              <Label htmlFor="project-description">项目描述（可选）</Label>
              <Textarea
                id="project-description"
                rows={3}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                className="mt-1.5"
              />
            </div>
            {createError ? (
              <p
                role="alert"
                className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
              >
                {createError.code}: {createError.message}
              </p>
            ) : null}
            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() => setCreateOpen(false)}
                disabled={creating}
              >
                取消
              </Button>
              <Button type="submit" variant="primary" size="sm" loading={creating}>
                {creating ? "正在创建项目…" : "创建项目"}
              </Button>
            </div>
          </form>
        </Modal>
      ) : null}

      <Modal
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open && !deletingProject) {
            setDeleteTarget(null);
            setDeleteProjectError(null);
          }
        }}
        title="删除项目？"
        description={
          deleteTarget
            ? `将永久删除项目「${deleteTarget.name}」的全部文档、分析结果与人工复核记录，操作不可恢复。`
            : undefined
        }
        testId="delete-project-dialog"
        size="md"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              type="button"
              disabled={deletingProject}
              onClick={() => {
                setDeleteTarget(null);
                setDeleteProjectError(null);
              }}
            >
              取消
            </Button>
            <Button
              variant="danger"
              size="sm"
              loading={deletingProject}
              onClick={() => void handleConfirmDeleteProject()}
            >
              {deletingProject ? "正在删除…" : "确认删除项目"}
            </Button>
          </>
        }
      >
        {deleteProjectError ? (
          <p
            role="alert"
            className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
          >
            删除失败：{deleteProjectError}
          </p>
        ) : null}
      </Modal>
    </div>
  );
}
