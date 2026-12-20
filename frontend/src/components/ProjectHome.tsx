"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import type { Project } from "@/lib/types";
import { createProject, errorCode, errorMessage, listProjects } from "@/lib/api";
import { isDemoMode, loadDemoAnalysisBundle } from "@/lib/demo";
import { formatTimestamp } from "@/lib/viewModel";
import { AppHeader, DemoModeBanner, ErrorPanel, LoadingPanel, SiteFooter } from "./Shell";

interface LoadError {
  code: string;
  message: string;
}

function ProjectCard({
  project,
  href,
  badge,
}: {
  project: Project;
  href: string;
  badge?: string;
}) {
  return (
    <article className="rounded-xl border border-line bg-abyss-900/80 px-4 py-4 transition hover:border-signal/35">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="break-words text-base font-semibold text-white">{project.name}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-mist-500">
            <span className="rounded border border-line bg-abyss-850 px-1.5 py-0.5 font-mono">
              {project.project_code ?? "未填写项目编号"}
            </span>
            <span className="font-mono">{project.id}</span>
            {badge ? (
              <span className="rounded border border-warn/30 bg-warn/5 px-1.5 py-0.5 text-warn">
                {badge}
              </span>
            ) : null}
          </div>
        </div>
        <Link
          href={href}
          className="shrink-0 rounded-lg border border-signal/40 bg-signal/10 px-3 py-1.5 text-xs font-medium text-signal transition hover:bg-signal/15"
        >
          进入工作台 →
        </Link>
      </div>
      {project.description ? (
        <p className="mt-2 text-xs leading-relaxed text-mist-300">{project.description}</p>
      ) : null}
      <dl className="mt-3 grid gap-2 text-[11px] sm:grid-cols-3">
        <div>
          <dt className="text-mist-500">采购单位</dt>
          <dd className="mt-0.5 text-mist-200">{project.purchaser ?? "未填写"}</dd>
        </div>
        <div>
          <dt className="text-mist-500">创建时间</dt>
          <dd className="mt-0.5 font-mono text-mist-200">{formatTimestamp(project.created_at)}</dd>
        </div>
        <div>
          <dt className="text-mist-500">更新时间</dt>
          <dd className="mt-0.5 font-mono text-mist-200">{formatTimestamp(project.updated_at)}</dd>
        </div>
      </dl>
    </article>
  );
}

export function ProjectHome({ demoMode }: { demoMode?: boolean }) {
  const mode: "api" | "demo" = (demoMode ?? isDemoMode()) ? "demo" : "api";
  const [projects, setProjects] = useState<Project[]>([]);
  const [demoProject, setDemoProject] = useState<Project | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<LoadError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [name, setName] = useState("");
  const [projectCode, setProjectCode] = useState("");
  const [purchaser, setPurchaser] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<LoadError | null>(null);
  const [createdProject, setCreatedProject] = useState<Project | null>(null);

  useEffect(() => {
    if (mode === "demo") {
      let cancelled = false;
      setLoading(true);
      setLoadError(null);
      loadDemoAnalysisBundle()
        .then((bundle) => {
          if (cancelled) return;
          setDemoProject(bundle.project);
          setLoading(false);
        })
        .catch(() => {
          if (cancelled) return;
          setLoadError({
            code: "fixture_load_failed",
            message: "无法加载内置的 P1-00 契约示例。",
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
      setProjects((current) => [created, ...current.filter((item) => item.id !== created.id)]);
      setCreatedProject(created);
      setName("");
      setProjectCode("");
      setPurchaser("");
      setDescription("");
    } catch (error: unknown) {
      setCreateError({ code: errorCode(error), message: errorMessage(error) });
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="min-h-screen">
      <AppHeader mode={mode} subtitle="招投标符合性核查 · 项目列表" />
      <main className="mx-auto max-w-[1200px] px-4 py-5 sm:px-6 lg:px-8">
        {mode === "demo" ? <DemoModeBanner /> : null}

        <section
          aria-labelledby="projects-heading"
          className={`relative overflow-hidden rounded-2xl border border-line bg-abyss-900/80 px-5 py-5 sm:px-6 ${
            mode === "demo" ? "mt-5" : ""
          }`}
        >
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h1 id="projects-heading" className="text-xl font-semibold text-white sm:text-2xl">
                项目
              </h1>
              <p className="mt-1 text-xs leading-relaxed text-mist-500">
                {mode === "demo"
                  ? "Fixture 演示模式仅展示 P1-00 契约示例项目，不请求后端。"
                  : "创建项目后上传招标文件与企业材料，启动真实分析任务并进入证据工作台。"}
              </p>
            </div>
          </div>

          {mode === "demo" ? (
            <div className="mt-5">
              {loading ? (
                <LoadingPanel message="正在加载 Fixture 演示项目…" />
              ) : loadError ? (
                <ErrorPanel
                  title="Fixture 加载失败"
                  code={loadError.code}
                  message={loadError.message}
                />
              ) : demoProject ? (
                <ProjectCard
                  project={demoProject}
                  href={`/projects/${demoProject.id}`}
                  badge="Fixture 演示 · 非真实项目"
                />
              ) : null}
            </div>
          ) : (
            <>
              {loading ? (
                <div className="mt-5">
                  <LoadingPanel message="正在加载项目列表…" />
                </div>
              ) : loadError ? (
                <div className="mt-5">
                  <ErrorPanel
                    title="项目列表加载失败"
                    code={loadError.code}
                    message={loadError.message}
                    onRetry={() => setReloadKey((value) => value + 1)}
                  />
                </div>
              ) : projects.length === 0 ? (
                <p className="mt-5 rounded-xl border border-dashed border-line bg-abyss-950/35 px-4 py-6 text-center text-sm text-mist-500">
                  还没有项目。请使用下方表单创建第一个项目。
                </p>
              ) : (
                <div className="mt-5 grid gap-3">
                  {projects.map((project) => (
                    <ProjectCard key={project.id} project={project} href={`/projects/${project.id}`} />
                  ))}
                </div>
              )}

              <section
                aria-labelledby="create-project-heading"
                className="mt-6 rounded-xl border border-line bg-abyss-950/35 px-4 py-4"
              >
                <h2 id="create-project-heading" className="text-sm font-semibold text-mist-100">
                  创建项目
                </h2>
                <form onSubmit={handleCreate} className="mt-3 grid gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="project-name" className="block text-[11px] text-mist-300">
                      项目名称
                    </label>
                    <input
                      id="project-name"
                      type="text"
                      value={name}
                      onChange={(event) => setName(event.target.value)}
                      placeholder="例如：某市政务云运维服务采购项目"
                      className="mt-1 w-full rounded-lg border border-line bg-abyss-900 px-3 py-2 text-sm text-mist-100 placeholder:text-mist-500/70"
                    />
                  </div>
                  <div>
                    <label htmlFor="project-code" className="block text-[11px] text-mist-300">
                      项目编号（可选）
                    </label>
                    <input
                      id="project-code"
                      type="text"
                      value={projectCode}
                      onChange={(event) => setProjectCode(event.target.value)}
                      className="mt-1 w-full rounded-lg border border-line bg-abyss-900 px-3 py-2 text-sm text-mist-100"
                    />
                  </div>
                  <div>
                    <label htmlFor="project-purchaser" className="block text-[11px] text-mist-300">
                      采购单位（可选）
                    </label>
                    <input
                      id="project-purchaser"
                      type="text"
                      value={purchaser}
                      onChange={(event) => setPurchaser(event.target.value)}
                      className="mt-1 w-full rounded-lg border border-line bg-abyss-900 px-3 py-2 text-sm text-mist-100"
                    />
                  </div>
                  <div>
                    <label htmlFor="project-description" className="block text-[11px] text-mist-300">
                      项目描述（可选）
                    </label>
                    <input
                      id="project-description"
                      type="text"
                      value={description}
                      onChange={(event) => setDescription(event.target.value)}
                      className="mt-1 w-full rounded-lg border border-line bg-abyss-900 px-3 py-2 text-sm text-mist-100"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    {createError ? (
                      <p
                        role="alert"
                        className="mb-2 rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk"
                      >
                        {createError.code}: {createError.message}
                      </p>
                    ) : null}
                    {createdProject ? (
                      <p
                        role="status"
                        className="mb-2 flex flex-wrap items-center gap-2 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok"
                      >
                        <span>已创建项目：{createdProject.name}</span>
                        <Link
                          href={`/projects/${createdProject.id}`}
                          className="underline underline-offset-2 hover:text-mist-100"
                        >
                          进入项目工作台 →
                        </Link>
                      </p>
                    ) : null}
                    <button
                      type="submit"
                      disabled={creating}
                      className="rounded-lg border border-signal/40 bg-signal/10 px-3 py-1.5 text-xs font-medium text-signal transition hover:bg-signal/15 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {creating ? "正在创建项目…" : "创建项目"}
                    </button>
                  </div>
                </form>
              </section>
            </>
          )}
        </section>

        <SiteFooter />
      </main>
    </div>
  );
}
