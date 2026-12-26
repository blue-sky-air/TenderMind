"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  ArrowRight,
  ArrowUpDown,
  FolderPlus,
  Plus,
  Search,
  X,
} from "lucide-react";
import type { Project } from "@/lib/types";
import {
  createProject,
  errorCode,
  errorMessage,
  listProjects,
} from "@/lib/api";
import { demoProjectDescription, isDemoMode, loadDemoAnalysisBundle } from "@/lib/demo";
import { bundleFromAnalysis } from "@/lib/demo";
import { formatTimestamp } from "@/lib/viewModel";
import { AppHeader, DemoModeBanner, ErrorPanel, LoadingPanel, SiteFooter } from "./Shell";
import { Button } from "./ui/Button";
import { Input, Label, Textarea } from "./ui/Field";
import { Modal } from "./ui/Dialog";
import { Select } from "./ui/Select";
import { EmptyState } from "./ui/EmptyState";
import { Skeleton } from "./ui/Skeleton";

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
}: {
  project: Project;
  href: string;
  badge?: string;
  description?: string | null;
}) {
  const shownDescription = description === undefined ? project.description : description;
  return (
    <article className="group relative flex min-h-[240px] flex-col border border-line border-t-[3px] border-t-accent bg-surface transition-[border-color,box-shadow,transform] hover:-translate-y-0.5 hover:border-line-strong hover:border-t-accent hover:shadow-[0_12px_32px_-24px_rgba(23,110,105,0.45)]">
      <Link
        href={href}
        className="flex flex-1 flex-col px-5 pb-4 pt-4 focus-visible:outline-offset-[-3px] sm:px-6 sm:pt-4"
      >
        <div className="flex items-center justify-between gap-3 border-b border-line pb-2.5 text-xs font-semibold uppercase tracking-[0.12em] text-ink-faint">
          <span className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="size-1.5 bg-accent" />
            项目索引
          </span>
          <span className="max-w-[55%] truncate font-mono text-xs tracking-normal text-ink-muted">
            {project.project_code || "编号待补充"}
          </span>
        </div>

        <div className="flex flex-1 flex-col justify-center py-4">
          <h3 className="max-w-[24ch] text-[25px] font-semibold leading-[1.25] tracking-[-0.045em] text-ink transition-colors group-hover:text-accent-strong sm:text-[28px]">
            {project.name}
          </h3>
          {shownDescription ? (
            <p className="mt-2.5 line-clamp-2 max-w-[58ch] text-[15px] leading-relaxed text-ink-muted">
              {shownDescription}
            </p>
          ) : null}
        </div>

        <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-4 border-t border-line pt-2.5">
          <div className="min-w-0">
            <p className="text-xs font-medium tracking-[0.04em] text-ink-faint">采购单位</p>
            <p className="mt-1 truncate text-sm font-medium text-ink-muted">
              {project.purchaser || "尚未填写"}
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-accent-strong">
            查看档案
            <ArrowRight
              className="size-3.5 transition-transform group-hover:translate-x-0.5"
              aria-hidden="true"
            />
          </span>
        </div>
      </Link>
      <div className="flex min-h-10 items-center justify-between gap-3 border-t border-line bg-canvas/35 px-5 text-xs text-ink-faint sm:px-6">
        {badge ? <span className="truncate text-warn">{badge}</span> : <span />}
        <span className="shrink-0">更新于 {formatTimestamp(project.updated_at ?? project.created_at)}</span>
      </div>
    </article>
  );
}

export function ProjectHome({ demoMode }: { demoMode?: boolean }) {
  const mode: "api" | "demo" = (demoMode ?? isDemoMode()) ? "demo" : "api";
  const router = useRouter();
  const [projects, setProjects] = useState<Project[]>([]);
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
    listProjects(controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        setProjects(items);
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

  return (
    <div className="min-h-screen">
      <AppHeader mode={mode} subtitle="招投标符合性核查 · 项目总览" />
      <main className="mx-auto max-w-[1480px] px-4 py-7 sm:px-6 lg:px-10">
        {mode === "demo" ? <DemoModeBanner /> : null}

        <section
          aria-labelledby="projects-heading"
          className={mode === "demo" ? "mt-5" : ""}
        >
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <p className="text-xs font-medium uppercase tracking-[0.2em] text-accent-strong">PROJECT LIBRARY</p>
              <h1 id="projects-heading" className="mt-2 text-3xl font-semibold tracking-[-0.04em] text-ink sm:text-4xl">
                项目档案
              </h1>
              <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-muted">
                {mode === "demo"
                  ? "当前展示共享契约合成示例项目，不请求后端。"
                  : "浏览项目档案，继续处理招标要求、材料证据与人工复核。"}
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
            <div className="mt-6">
              <div className="grid gap-5 md:grid-cols-2" aria-hidden="true">
                {[0, 1].map((item) => (
                  <Skeleton key={item} className="h-[240px] rounded-none" />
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
              <section aria-labelledby="project-list-heading" className="mt-8">
                <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                  <div className="flex items-center gap-2">
                    <h2 id="project-list-heading" className="text-lg font-semibold tracking-tight text-ink">
                      全部项目
                    </h2>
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
                    <div className="grid gap-5 md:grid-cols-2">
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

    </div>
  );
}
