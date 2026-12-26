"use client";

import { useEffect, useMemo, useState } from "react";
import { ChevronDown, Loader2, Settings2 } from "lucide-react";
import type {
  ConsentConflictPolicy,
  Document,
  ModuleRoute,
  PipelineConfig,
  PipelinePresetId,
  RetrieverKind,
} from "@/lib/types";
import { errorMessage } from "@/lib/api";
import {
  CONSENT_POLICY_LABELS,
  EXTERNAL_TARGET_LABELS,
  MODULE_ROUTE_LABELS,
  PARSER_MODE_LABELS,
  PIPELINE_PRESET_META,
  RETRIEVER_LABELS,
} from "@/lib/labels";
import {
  PIPELINE_PRESET_IDS,
  consentConflicts,
  embeddingForRoute,
  matchingPresetId,
  outboundTargetsForConfig,
  presetPipelineConfig,
  rerankerForRoute,
} from "@/lib/pipelinePresets";
import { cn } from "@/lib/cn";
import { Button } from "./ui/Button";
import { Label } from "./ui/Field";
import { Select } from "./ui/Select";

const ROUTE_OPTIONS = (Object.keys(MODULE_ROUTE_LABELS) as ModuleRoute[]).map((value) => ({
  value,
  label: MODULE_ROUTE_LABELS[value],
}));

export function PipelineProfilePanel({
  mode,
  config,
  documents,
  active = false,
  onSave,
}: {
  mode: "api" | "demo";
  config: PipelineConfig | null;
  documents: Document[];
  active?: boolean;
  onSave?: (next: PipelineConfig) => Promise<PipelineConfig>;
}) {
  const [draft, setDraft] = useState<PipelineConfig>(
    () => config ?? presetPipelineConfig("local_privacy_v1"),
  );
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (config) setDraft(config);
  }, [config]);

  const disabled = mode === "demo" || !onSave || active;
  const matchedPreset = useMemo(() => matchingPresetId(draft), [draft]);
  const dirty = useMemo(
    () => JSON.stringify(draft) !== JSON.stringify(config),
    [draft, config],
  );
  const outbound = useMemo(() => outboundTargetsForConfig(draft), [draft]);
  const conflicts = useMemo(() => consentConflicts(draft, documents), [draft, documents]);

  const choosePreset = (presetId: PipelinePresetId) => {
    setError(null);
    setNotice(null);
    setDraft((current) => ({
      ...presetPipelineConfig(presetId),
      consent_conflict_policy: current.consent_conflict_policy,
    }));
  };

  const patch = (next: Partial<PipelineConfig>) => {
    setError(null);
    setNotice(null);
    setDraft((current) => ({ ...current, ...next, preset_id: null }));
  };

  const handleSave = async () => {
    if (!onSave || disabled) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await onSave(draft);
      setDraft(saved);
      setNotice("流水线配置已保存，将在下一次分析中生效。");
    } catch (err: unknown) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      aria-labelledby="pipeline-profile-heading"
      className="rounded-2xl border border-line bg-surface p-4 sm:p-5"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="grid size-8 place-items-center rounded-lg border border-line-strong bg-elevated text-ink-muted">
              <Settings2 className="size-4" aria-hidden="true" />
            </span>
            <h2 id="pipeline-profile-heading" className="text-sm font-semibold text-ink">
              流水线档位
            </h2>
            {matchedPreset ? (
              <span
                className={`rounded-full border px-2.5 py-1 text-xs font-medium leading-5 ${PIPELINE_PRESET_META[matchedPreset].badgeClass}`}
              >
                {PIPELINE_PRESET_META[matchedPreset].label}
              </span>
            ) : (
              <span className="rounded-full border border-warn/35 bg-warn/10 px-2.5 py-1 text-xs font-medium leading-5 text-warn">
                自定义组合
              </span>
            )}
          </div>
          <p className="mt-2 text-xs leading-relaxed text-ink-faint">
            按数据外发意愿与预算选择解析、检索与模型服务；每次分析会冻结当时配置，运行中修改只影响下一次分析。
          </p>
        </div>
      </div>

      <div className="mt-3 grid gap-2" role="group" aria-label="预设档位">
        {PIPELINE_PRESET_IDS.map((presetId) => {
          const meta = PIPELINE_PRESET_META[presetId];
          const selected = matchedPreset === presetId;
          return (
            <button
              key={presetId}
              type="button"
              aria-pressed={selected}
              disabled={disabled}
              onClick={() => choosePreset(presetId)}
              className={cn(
                "rounded-xl border px-3.5 py-3 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-50",
                selected
                  ? "border-accent/50 bg-accent/10 text-accent-strong"
                  : "border-line bg-canvas/45 text-ink hover:border-accent/40",
              )}
            >
              <span className="block text-sm font-medium">{meta.label}</span>
              <span className="mt-0.5 block text-xs text-ink-faint">{meta.summary}</span>
              <span className="mt-1 block text-xs leading-relaxed text-ink-faint">{meta.hint}</span>
            </button>
          );
        })}
      </div>

      <button
        type="button"
        aria-expanded={advancedOpen}
        onClick={() => setAdvancedOpen((value) => !value)}
        className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-ink-muted hover:text-ink"
      >
        <ChevronDown
          className={cn("size-3.5 transition-transform", advancedOpen && "rotate-180")}
          aria-hidden="true"
        />
        高级设置（逐模块选择）
      </button>

      {advancedOpen ? (
        <div className="mt-3 grid gap-3 rounded-xl border border-line bg-canvas/45 p-3.5 sm:grid-cols-2">
          <div>
            <Label htmlFor="pipeline-parser-mode" className="text-xs">
              解析模式
            </Label>
            <Select
              id="pipeline-parser-mode"
              ariaLabel="解析模式"
              size="sm"
              className="mt-1"
              disabled={disabled}
              value={draft.parser_mode}
              onValueChange={(value) => patch({ parser_mode: value as PipelineConfig["parser_mode"] })}
              options={(Object.keys(PARSER_MODE_LABELS) as Array<keyof typeof PARSER_MODE_LABELS>).map(
                (value) => ({ value, label: PARSER_MODE_LABELS[value] }),
              )}
            />
          </div>
          <div>
            <Label htmlFor="pipeline-retriever" className="text-xs">
              检索器
            </Label>
            <Select
              id="pipeline-retriever"
              ariaLabel="检索器"
              size="sm"
              className="mt-1"
              disabled={disabled}
              value={draft.retriever}
              onValueChange={(value) => patch({ retriever: value as RetrieverKind })}
              options={(Object.keys(RETRIEVER_LABELS) as RetrieverKind[]).map((value) => ({
                value,
                label: RETRIEVER_LABELS[value],
              }))}
            />
          </div>
          <div>
            <Label htmlFor="pipeline-embedding" className="text-xs">
              Embedding
            </Label>
            <Select
              id="pipeline-embedding"
              ariaLabel="Embedding 来源"
              size="sm"
              className="mt-1"
              disabled={disabled}
              value={draft.embedding.route}
              onValueChange={(value) => {
                const route = value as ModuleRoute;
                patch({
                  embedding: embeddingForRoute(route, draft.embedding),
                  retriever: route === "none" ? "bm25_scheme_a" : "hybrid",
                });
              }}
              options={ROUTE_OPTIONS}
            />
            <p className="mt-1 text-[11px] leading-relaxed text-ink-faint">
              {draft.embedding.model_id ?? "未启用向量检索"}
              {draft.embedding.dimensions ? ` · ${draft.embedding.dimensions} 维` : ""}
            </p>
          </div>
          <div>
            <Label htmlFor="pipeline-reranker" className="text-xs">
              Reranker
            </Label>
            <Select
              id="pipeline-reranker"
              ariaLabel="Reranker 来源"
              size="sm"
              className="mt-1"
              disabled={disabled}
              value={draft.reranker.route}
              onValueChange={(value) =>
                patch({ reranker: rerankerForRoute(value as ModuleRoute, draft.reranker) })
              }
              options={ROUTE_OPTIONS}
            />
            <p className="mt-1 text-[11px] leading-relaxed text-ink-faint">
              {draft.reranker.model_id ?? "未启用重排"}
            </p>
          </div>
          <div>
            <Label htmlFor="pipeline-llm" className="text-xs">
              LLM 路由
            </Label>
            <Select
              id="pipeline-llm"
              ariaLabel="LLM 路由"
              size="sm"
              className="mt-1"
              disabled={disabled}
              value={draft.llm.route_id}
              onValueChange={(value) => patch({ llm: { route_id: value } })}
              options={[
                { value: "remote_default", label: "远程 LLM（当前验证）" },
                { value: "local_default", label: "本地 LLM（接口预留，未测试）" },
              ]}
            />
          </div>
          <div>
            <Label htmlFor="pipeline-consent-policy" className="text-xs">
              许可冲突处理
            </Label>
            <Select
              id="pipeline-consent-policy"
              ariaLabel="许可冲突处理"
              size="sm"
              className="mt-1"
              disabled={disabled}
              value={draft.consent_conflict_policy}
              onValueChange={(value) =>
                patch({ consent_conflict_policy: value as ConsentConflictPolicy })
              }
              options={(Object.keys(CONSENT_POLICY_LABELS) as ConsentConflictPolicy[]).map(
                (value) => ({ value, label: CONSENT_POLICY_LABELS[value] }),
              )}
            />
          </div>
        </div>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
        <span className="text-ink-faint">实际外发目标：</span>
        {outbound.length > 0 ? (
          outbound.map((target) => (
            <span
              key={target}
              className="rounded-full border border-warn/35 bg-warn/10 px-2 py-0.5 text-warn"
            >
              {EXTERNAL_TARGET_LABELS[target]}
            </span>
          ))
        ) : (
          <span className="text-ok">无（全本地）</span>
        )}
      </div>

      {conflicts.length > 0 ? (
        <p className="mt-3 rounded-lg border border-warn/35 bg-warn/10 px-3 py-2 text-xs leading-relaxed text-warn">
          有 {conflicts.length} 处文档许可未覆盖当前档位所需外发目标，启动分析时将被拦截；可补授权、改档位，或在拦截后选择自动降档。
        </p>
      ) : null}
      {error ? (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-risk/35 bg-risk/10 px-3 py-2 text-xs leading-relaxed text-risk"
        >
          配置保存失败：{error}
        </p>
      ) : null}
      {notice ? (
        <p className="mt-3 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs leading-relaxed text-ok">
          {notice}
        </p>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-[11px] leading-relaxed text-ink-faint">
          {mode === "demo"
            ? "演示模式下档位不可修改，请在真实模式下操作。"
            : active
              ? "分析进行中，配置修改将在下一次分析生效。"
              : "自定义组合未经三档 benchmark 背书，仍会记录实际生效配置。"}
        </p>
        {mode === "api" && onSave ? (
          <Button
            variant="secondary"
            size="sm"
            loading={saving}
            disabled={disabled || !dirty}
            onClick={() => void handleSave()}
          >
            {saving ? <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> : null}
            保存配置
          </Button>
        ) : null}
      </div>
    </section>
  );
}
