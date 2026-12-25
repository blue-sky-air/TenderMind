"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import type {
  BundleData,
  DocumentUploadMetadata,
  MatchResult,
  MatchReviewRequest,
  MaterialType,
  Risk,
  RiskStatusUpdateRequest,
  Task,
  TaskStatus,
} from "@/lib/types";
import {
  ApiError,
  createAnalysis,
  deleteDocument,
  errorCode,
  errorMessage,
  getAnalysis,
  listDocuments,
  loadProjectBundle,
  loadProjectResults,
  pauseAnalysis,
  resumeAnalysis,
  submitMatchReview,
  updateDocumentMaterialType,
  updateRiskStatus,
  updateTaskStatus,
  uploadDocument,
  type ProjectResults,
} from "@/lib/api";
import { bundleFromAnalysis, isDemoMode, loadDemoAnalysisBundle } from "@/lib/demo";
import { isActiveAnalysisStatus } from "@/lib/viewModel";
import { AnalysisPanel } from "./AnalysisPanel";
import { DocumentPanel } from "./DocumentPanel";
import { AppHeader, ErrorPanel, LoadingPanel, SiteFooter } from "./Shell";
import { Workbench } from "./Workbench";
import { buttonVariants } from "./ui/Button";

interface LoadError {
  code: string;
  message: string;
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

  const handleStartAnalysis = async () => {
    if (mode !== "api" || starting) return;
    setStarting(true);
    setAnalysisError(null);
    setAnalysisNotice(null);
    try {
      const job = await createAnalysis(
        projectId,
        baseDate.trim().length > 0 ? { base_date: baseDate } : {},
      );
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
      if (error instanceof ApiError && error.status === 409) {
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

  return (
    <Workbench
      bundle={bundle}
      mode={mode}
      onReview={mode === "api" ? handleReview : undefined}
      onUpdateTask={mode === "api" ? handleUpdateTask : undefined}
      onUpdateRisk={mode === "api" ? handleUpdateRisk : undefined}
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
  );
}
