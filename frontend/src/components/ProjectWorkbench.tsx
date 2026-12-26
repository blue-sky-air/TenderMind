"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import type {
  BundleData,
  ConsentConflictPolicy,
  DocumentUploadMetadata,
  ExternalTarget,
  MatchResult,
  MatchReviewRequest,
  MaterialType,
  PipelineBlocker,
  PipelineConfig,
  Project,
  ProjectUpdateRequest,
  Risk,
  RiskStatusUpdateRequest,
  Task,
  TaskStatus,
} from "@/lib/types";
import {
  ApiError,
  createAnalysis,
  deleteProject,
  deleteDocument,
  errorCode,
  errorMessage,
  getAnalysis,
  getPipelineConfig,
  listDocuments,
  loadProjectBundle,
  loadProjectResults,
  pauseAnalysis,
  resumeAnalysis,
  submitMatchReview,
  updateDocumentMaterialType,
  updatePipelineConfig,
  updateProject,
  updateRiskStatus,
  updateTaskStatus,
  uploadDocument,
  type ProjectResults,
} from "@/lib/api";
import { EXTERNAL_TARGET_LABELS, PIPELINE_PRESET_META } from "@/lib/labels";
import { matchingPresetId } from "@/lib/pipelinePresets";
import { bundleFromAnalysis, isDemoMode, loadDemoAnalysisBundle } from "@/lib/demo";
import { isActiveAnalysisStatus } from "@/lib/viewModel";
import { AnalysisPanel } from "./AnalysisPanel";
import { DocumentPanel } from "./DocumentPanel";
import { PipelineProfilePanel } from "./PipelineProfilePanel";
import { Modal } from "./ui/Dialog";
import { Button } from "./ui/Button";
import { AppHeader, ErrorPanel, LoadingPanel, SiteFooter } from "./Shell";
import { Workbench } from "./Workbench";
import { buttonVariants } from "./ui/Button";
import { Input, Label, Textarea } from "./ui/Field";

interface LoadError {
  code: string;
  message: string;
}

function ProjectSettingsEditor({
  project,
  mode,
  onSave,
}: {
  project: Project;
  mode: "api" | "demo";
  onSave: (payload: ProjectUpdateRequest) => Promise<Project>;
}) {
  const [name, setName] = useState(project.name);
  const [purchaser, setPurchaser] = useState(project.purchaser ?? "");
  const [projectCode, setProjectCode] = useState(project.project_code ?? "");
  const [description, setDescription] = useState(project.description ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (saving || mode !== "api") return;
    setSaving(true);
    setError(null);
    setSaved(false);
    const normalizedName = name.trim();
    if (!normalizedName) {
      setError("项目名称不能为空。");
      setSaving(false);
      return;
    }
    try {
      const updated = await onSave({
        name: normalizedName,
        purchaser: purchaser.trim() || null,
        project_code: projectCode.trim() || null,
        description: description.trim() || null,
      });
      setName(updated.name);
      setPurchaser(updated.purchaser ?? "");
      setProjectCode(updated.project_code ?? "");
      setDescription(updated.description ?? "");
      setSaved(true);
    } catch (saveError) {
      setError(errorMessage(saveError));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="border-b border-line pb-5">
      <div>
        <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-ink-faint">PROJECT DETAILS</p>
        <h2 className="mt-1 text-sm font-semibold text-ink">项目信息</h2>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor="settings-project-name">项目名称</Label>
          <Input id="settings-project-name" value={name} onChange={(event) => setName(event.target.value)} disabled={mode !== "api" || saving} placeholder="填写项目名称" className="mt-1.5" />
        </div>
        <div>
          <Label htmlFor="settings-purchaser">采购单位</Label>
          <Input id="settings-purchaser" value={purchaser} onChange={(event) => setPurchaser(event.target.value)} disabled={mode !== "api" || saving} placeholder="填写采购单位" className="mt-1.5" />
        </div>
        <div>
          <Label htmlFor="settings-project-code">项目编号</Label>
          <Input id="settings-project-code" value={projectCode} onChange={(event) => setProjectCode(event.target.value)} disabled={mode !== "api" || saving} placeholder="填写项目编号" className="mt-1.5" />
        </div>
        <div className="sm:col-span-2">
          <Label htmlFor="settings-project-description">项目描述</Label>
          <Textarea
            id="settings-project-description"
            rows={3}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            disabled={mode !== "api" || saving}
            placeholder="填写项目背景、范围或补充说明"
            className="mt-1.5"
          />
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        {mode === "api" ? <Button type="submit" size="sm" loading={saving}>保存项目信息</Button> : <span className="text-xs text-ink-faint">演示项目为只读示例。</span>}
        {saved ? <span role="status" className="text-xs text-ok">项目信息已保存。</span> : null}
        {error ? <span role="alert" className="text-xs text-risk">保存失败：{error}</span> : null}
      </div>
    </form>
  );
}

export function ProjectWorkbench({
  projectId,
  demoMode,
  pollIntervalMs = 1500,
}: {
  projectId: string;
  demoMode?: boolean;
  pollIntervalMs?: number;
}) {
  const mode: "api" | "demo" = (demoMode ?? isDemoMode()) ? "demo" : "api";
  const router = useRouter();

  const [bundle, setBundle] = useState<BundleData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<LoadError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [baseDate, setBaseDate] = useState("");
  const [starting, setStarting] = useState(false);
  const [refreshingAnalysis, setRefreshingAnalysis] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [analysisNotice, setAnalysisNotice] = useState<string | null>(null);
  const [pollTick, setPollTick] = useState(0);
  const [pipelineConfig, setPipelineConfig] = useState<PipelineConfig | null>(null);
  const [consentBlockers, setConsentBlockers] = useState<PipelineBlocker[]>([]);
  const [consentDialogOpen, setConsentDialogOpen] = useState(false);
  const [rememberDowngrade, setRememberDowngrade] = useState(false);
  const [deleteProjectOpen, setDeleteProjectOpen] = useState(false);
  const [deletingProject, setDeletingProject] = useState(false);
  const [deleteProjectError, setDeleteProjectError] = useState<string | null>(null);

  const handleDeleteProject = async () => {
    if (mode !== "api" || deletingProject) return;
    setDeletingProject(true);
    setDeleteProjectError(null);
    try {
      await deleteProject(projectId);
      router.replace("/");
    } catch (error: unknown) {
      setDeleteProjectError(errorMessage(error));
    } finally {
      setDeletingProject(false);
    }
  };

  useEffect(() => {
    if (mode !== "api") return;
    let cancelled = false;
    getPipelineConfig(projectId)
      .then((config) => {
        if (!cancelled) setPipelineConfig(config);
      })
      .catch(() => {
        if (!cancelled) setPipelineConfig(null);
      });
    return () => {
      cancelled = true;
    };
  }, [mode, projectId]);

  const handleSavePipelineConfig = useCallback(
    async (next: PipelineConfig) => {
      const saved = await updatePipelineConfig(projectId, next);
      setPipelineConfig(saved);
      return saved;
    },
    [projectId],
  );

  const handleUpdateProject = useCallback(
    async (payload: ProjectUpdateRequest) => {
      const updated = await updateProject(projectId, payload);
      setBundle((current) => current ? { ...current, project: updated } : current);
      return updated;
    },
    [projectId],
  );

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
              message: `Fixture 演示模式仅内置示例项目 ${demo.project.id}，未请求后端且未自动切换到其他数据。`,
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

  const active = isActiveAnalysisStatus(bundle?.analysis_job?.status);

  useEffect(() => {
    if (mode !== "api" || !active) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const [job, docs] = await Promise.all([
          getAnalysis(projectId),
          listDocuments(projectId),
        ]);
        if (cancelled) return;
        let results: ProjectResults | null = null;
        if (job?.status === "completed") {
          results = await loadProjectResults(projectId);
        }
        if (cancelled) return;
        setAnalysisError(null);
        setBundle((current) => {
          if (!current) return current;
          const next = { ...current, analysis_job: job, documents: docs };
          return results ? { ...next, ...results } : next;
        });
        if (job && isActiveAnalysisStatus(job.status)) {
          setPollTick((value) => value + 1);
        }
      } catch (error: unknown) {
        if (!cancelled) {
          setAnalysisError(errorMessage(error));
        }
      }
    }, pollIntervalMs);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [mode, projectId, active, pollTick, pollIntervalMs]);

  const refreshAnalysis = useCallback(async () => {
    if (mode !== "api") return;
    setRefreshingAnalysis(true);
    setAnalysisError(null);
    try {
      const [job, docs] = await Promise.all([
        getAnalysis(projectId),
        listDocuments(projectId),
      ]);
      let results: ProjectResults | null = null;
      if (job?.status === "completed") {
        results = await loadProjectResults(projectId);
      }
      setBundle((current) => {
        if (!current) return current;
        const next = { ...current, analysis_job: job, documents: docs };
        return results ? { ...next, ...results } : next;
      });
      if (job && isActiveAnalysisStatus(job.status)) {
        setPollTick((value) => value + 1);
      }
    } catch (error: unknown) {
      setAnalysisError(errorMessage(error));
    } finally {
      setRefreshingAnalysis(false);
    }
  }, [mode, projectId]);

  const handleStartAnalysis = async (
    consentResolution?: ConsentConflictPolicy,
    rememberConsentResolution = false,
  ) => {
    if (mode !== "api" || starting) return;
    setStarting(true);
    setAnalysisError(null);
    setAnalysisNotice(null);
    try {
      const job = await createAnalysis(projectId, {
        ...(baseDate.trim().length > 0 ? { base_date: baseDate } : {}),
        ...(consentResolution ? { consent_resolution: consentResolution } : {}),
        ...(rememberConsentResolution ? { remember_consent_resolution: true } : {}),
      });
      let results: ProjectResults | null = null;
      if (job.status === "completed") {
        results = await loadProjectResults(projectId);
      }
      setBundle((current) => {
        if (!current) return current;
        const next = {
          ...current,
          analysis_job: job,
          requirements: [],
          matches: [],
          risks: [],
          tasks: [],
          provider_runs: [],
        };
        return results ? { ...next, ...results } : next;
      });
    } catch (error: unknown) {
      if (error instanceof ApiError && error.code === "pipeline_consent_conflict") {
        const rawBlockers = error.details?.blockers;
        const blockers: PipelineBlocker[] = Array.isArray(rawBlockers)
          ? (rawBlockers as PipelineBlocker[])
          : [];
        setConsentBlockers(blockers);
        setRememberDowngrade(false);
        setConsentDialogOpen(true);
      } else if (error instanceof ApiError && error.status === 409) {
        setAnalysisNotice("后端返回已有活动分析任务，已刷新当前任务状态。");
        await refreshAnalysis();
      } else {
        setAnalysisError(errorMessage(error));
      }
    } finally {
      setStarting(false);
    }
  };

  const handleUpload = useCallback(
    async (file: File, metadata: DocumentUploadMetadata) => {
      if (mode !== "api") {
        throw new Error("Fixture 演示模式不支持上传。");
      }
      const uploaded = await uploadDocument(projectId, { file, metadata });
      setBundle((current) =>
        current
          ? {
              ...current,
              documents: [
                ...current.documents.filter((document) => document.id !== uploaded.id),
                uploaded,
              ],
            }
          : current,
      );
      try {
        const docs = await listDocuments(projectId);
        setBundle((current) => (current ? { ...current, documents: docs } : current));
      } catch {
        // Upload itself succeeded; the response document remains visible and
        // the user can retry via “刷新文档状态”.
      }
    },
    [mode, projectId],
  );

  const handleUpdateMaterialType = useCallback(
    async (documentId: string, materialType: MaterialType) => {
      if (mode !== "api") {
        throw new Error("演示模式不支持修改材料类型。");
      }
      const updated = await updateDocumentMaterialType(projectId, documentId, materialType);
      setBundle((current) =>
        current
          ? {
              ...current,
              documents: current.documents.map((document) =>
                document.id === updated.id ? updated : document,
              ),
            }
          : current,
      );
    },
    [mode, projectId],
  );

  const handlePauseAnalysis = useCallback(async () => {
    if (mode !== "api") return;
    const job = await pauseAnalysis(projectId);
    setAnalysisNotice("已请求暂停，将在当前阶段结束后停下并存档进度。");
    setBundle((current) => (current ? { ...current, analysis_job: job } : current));
  }, [mode, projectId]);

  const handleResumeAnalysis = useCallback(async () => {
    if (mode !== "api") return;
    const job = await resumeAnalysis(projectId);
    setAnalysisNotice("已继续分析，将从存档进度的下一阶段继续。");
    setBundle((current) => (current ? { ...current, analysis_job: job } : current));
  }, [mode, projectId]);

  const handleRefreshDocuments = useCallback(async () => {
    if (mode !== "api") return;
    const docs = await listDocuments(projectId);
    setBundle((current) => (current ? { ...current, documents: docs } : current));
  }, [mode, projectId]);

  const handleReview = useCallback(
    async (matchId: string, request: MatchReviewRequest): Promise<MatchResult> => {
      if (mode !== "api") {
        throw new Error("演示模式使用本地复核状态。");
      }
      const updated = await submitMatchReview(matchId, request);
      setBundle((current) =>
        current
          ? {
              ...current,
              matches: current.matches.map((match) =>
                match.id === updated.id ? updated : match,
              ),
            }
          : current,
      );
      return updated;
    },
    [mode],
  );

  const handleUpdateTask = useCallback(
    async (taskId: string, status: TaskStatus): Promise<Task> => {
      if (mode !== "api") {
        throw new Error("演示模式使用本地待办状态。");
      }
      const updated = await updateTaskStatus(projectId, taskId, status);
      setBundle((current) =>
        current
          ? {
              ...current,
              tasks: current.tasks.map((task) => (task.id === updated.id ? updated : task)),
            }
          : current,
      );
      return updated;
    },
    [mode, projectId],
  );

  const handleUpdateRisk = useCallback(
    async (riskId: string, request: RiskStatusUpdateRequest): Promise<Risk> => {
      if (mode !== "api") {
        throw new Error("演示模式使用本地风险状态。");
      }
      const updated = await updateRiskStatus(projectId, riskId, request);
      setBundle((current) =>
        current
          ? {
              ...current,
              risks: current.risks.map((risk) => (risk.id === updated.id ? updated : risk)),
            }
          : current,
      );
      return updated;
    },
    [mode, projectId],
  );

  const handleDeleteDocument = useCallback(
    async (documentId: string, cascade: boolean): Promise<void> => {
      if (mode !== "api") {
        throw new Error("演示模式不支持删除文档。");
      }
      await deleteDocument(projectId, documentId, cascade);
      try {
        const refreshed = await loadProjectBundle(projectId);
        setBundle(refreshed);
      } catch {
        // Deletion already succeeded; fall back to a local state update.
        setBundle((current) =>
          current
            ? {
                ...current,
                documents: current.documents.filter((document) => document.id !== documentId),
                ...(cascade
                  ? {
                      analysis_job: null,
                      requirements: [],
                      matches: [],
                      risks: [],
                      tasks: [],
                      provider_runs: [],
                    }
                  : {}),
              }
            : current,
        );
      }
    },
    [mode, projectId],
  );

  if (loading) {
    return (
      <div className="min-h-screen">
        <AppHeader mode={mode} />
        <main className="mx-auto max-w-[1440px] px-4 py-8 sm:px-6 lg:px-8">
          <LoadingPanel
            message={
              mode === "demo" ? "正在加载演示示例…" : "正在加载项目与任务数据…"
            }
          />
        </main>
        <div className="mx-auto max-w-[1440px] px-4 sm:px-6 lg:px-8">
          <SiteFooter />
        </div>
      </div>
    );
  }

  if (loadError || !bundle) {
    return (
      <div className="min-h-screen">
        <AppHeader mode={mode} />
        <main className="mx-auto max-w-[1440px] px-4 py-8 sm:px-6 lg:px-8">
          <ErrorPanel
            title="项目工作台加载失败"
            code={loadError?.code ?? "unexpected_error"}
            message={loadError?.message ?? "未获取到项目数据。"}
            onRetry={
              mode === "api"
                ? () => {
                    setReloadKey((value) => value + 1);
                  }
                : undefined
            }
          >
            <Link href="/" className={buttonVariants({ variant: "secondary", size: "sm" })}>
              返回项目列表
            </Link>
          </ErrorPanel>
          <SiteFooter />
        </main>
      </div>
    );
  }

  const snapshot = bundle.analysis_job?.pipeline_snapshot ?? null;
  const badgePresetId = snapshot?.preset_id ?? matchingPresetId(pipelineConfig);
  const pipelineBadge = badgePresetId ? (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium leading-5 ${PIPELINE_PRESET_META[badgePresetId].badgeClass}`}
      title={PIPELINE_PRESET_META[badgePresetId].hint}
    >
      {PIPELINE_PRESET_META[badgePresetId].label}
      {snapshot && snapshot.downgrades.length > 0 ? " · 已自动降档" : ""}
    </span>
  ) : snapshot ? (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-warn/35 bg-warn/10 px-2.5 py-1 text-xs font-medium leading-5 text-warn">
      自定义档位
      {snapshot.downgrades.length > 0 ? " · 已自动降档" : ""}
    </span>
  ) : null;
  const documentNameById = new Map(bundle.documents.map((doc) => [doc.id, doc.file_name]));

  return (
    <>
      <Workbench
        bundle={bundle}
        mode={mode}
        onReview={mode === "api" ? handleReview : undefined}
        onUpdateTask={mode === "api" ? handleUpdateTask : undefined}
        onUpdateRisk={mode === "api" ? handleUpdateRisk : undefined}
        pipelineBadge={pipelineBadge}
        pipelineProfileSlot={
          <PipelineProfilePanel
            mode={mode}
            config={pipelineConfig}
            documents={bundle.documents}
            active={isActiveAnalysisStatus(bundle.analysis_job?.status)}
            onSave={mode === "api" ? handleSavePipelineConfig : undefined}
          />
        }
        projectSettingsSlot={
          <div className="space-y-5">
            <ProjectSettingsEditor project={bundle.project} mode={mode} onSave={handleUpdateProject} />
            <section aria-labelledby="project-settings-heading">
              <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-ink-faint">PROJECT SETTINGS</p>
              <h2 id="project-settings-heading" className="mt-1 text-sm font-semibold text-ink">项目管理</h2>
              {mode === "api" ? (
              <div className="mt-3 flex flex-col gap-3 border border-risk/25 bg-risk/[0.035] p-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="text-sm font-medium text-ink">删除项目</p>
                  <p className="mt-1 text-xs leading-relaxed text-ink-faint">项目及其文档、分析结果和复核记录将一并删除。</p>
                </div>
                <Button variant="danger" size="sm" onClick={() => setDeleteProjectOpen(true)}>删除项目</Button>
              </div>
              ) : (
                <p className="mt-2 text-xs text-ink-faint">演示项目为只读示例。</p>
              )}
              <Modal
              open={deleteProjectOpen}
              onOpenChange={(open) => {
                if (!deletingProject) {
                  setDeleteProjectOpen(open);
                  if (!open) setDeleteProjectError(null);
                }
              }}
              title="删除项目？"
              description={`将永久删除「${bundle?.project.name ?? "此项目"}」的全部文档、分析结果与人工复核记录。`}
              testId="delete-project-dialog"
              size="md"
              footer={
                <>
                  <Button variant="secondary" size="sm" disabled={deletingProject} onClick={() => setDeleteProjectOpen(false)}>取消</Button>
                  <Button variant="danger" size="sm" loading={deletingProject} onClick={() => void handleDeleteProject()}>
                    {deletingProject ? "正在删除…" : "确认删除项目"}
                  </Button>
                </>
              }
            >
              {deleteProjectError ? <p role="alert" className="rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs text-risk">删除失败：{deleteProjectError}</p> : null}
              </Modal>
            </section>
          </div>
        }
        analysisSlot={
        <AnalysisPanel
          mode={mode}
          job={bundle.analysis_job}
          baseDate={baseDate}
          onBaseDateChange={setBaseDate}
          onStart={handleStartAnalysis}
          onRefresh={mode === "api" ? refreshAnalysis : undefined}
          onPause={mode === "api" ? handlePauseAnalysis : undefined}
          onResume={mode === "api" ? handleResumeAnalysis : undefined}
          starting={starting}
          refreshing={refreshingAnalysis}
          error={analysisError}
          notice={analysisNotice}
        />
      }
      documentsSlot={
        <DocumentPanel
          documents={bundle.documents}
          mode={mode}
          onUpload={mode === "api" ? handleUpload : undefined}
          onRefresh={mode === "api" ? handleRefreshDocuments : undefined}
          onDelete={mode === "api" ? handleDeleteDocument : undefined}
          onUpdateMaterialType={mode === "api" ? handleUpdateMaterialType : undefined}
        />
        }
      />
      <Modal
        open={consentDialogOpen}
        onOpenChange={setConsentDialogOpen}
        title="配置冲突"
        description="当前档位所需的文档外发许可或本地模型未就绪，分析尚未启动，也未发送任何远程请求。"
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConsentDialogOpen(false)}>
              取消
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                setConsentDialogOpen(false);
                void handleStartAnalysis("auto_downgrade", rememberDowngrade);
              }}
            >
              自动降档运行
            </Button>
          </>
        }
      >
        <ul className="space-y-2 text-xs leading-relaxed">
          {consentBlockers.map((blocker, index) => (
            <li
              key={`${blocker.module}-${blocker.document_id ?? "none"}-${index}`}
              className="rounded-lg border border-warn/35 bg-warn/10 px-3 py-2 text-warn"
            >
              {blocker.document_id
                ? `${documentNameById.get(blocker.document_id) ?? blocker.document_id}：`
                : ""}
              {blocker.target
                ? `缺少${EXTERNAL_TARGET_LABELS[blocker.target as ExternalTarget] ?? blocker.target}许可`
                : blocker.message}
            </li>
          ))}
        </ul>
        <label className="mt-3 flex items-start gap-2 text-xs leading-relaxed text-ink-muted">
          <input
            type="checkbox"
            checked={rememberDowngrade}
            onChange={(event) => setRememberDowngrade(event.target.checked)}
            className="mt-0.5 accent-[#8b8cf8]"
          />
          记住为项目默认处理方式（下次许可冲突时自动降档，不再拦截）。
        </label>
      </Modal>
    </>
  );
}
