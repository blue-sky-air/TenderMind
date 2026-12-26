import type {
  Document,
  ExternalTarget,
  ModuleRoute,
  PipelineConfig,
  PipelinePresetId,
  RetrievalParams,
} from "./types";

export const DEFAULT_QUERY_INSTRUCTION = "为以下招投标要求检索相关的企业材料证据";
export const QWEN_RERANK_INSTRUCTION =
  "Given a tender requirement, retrieve passages from enterprise materials that contain relevant evidence for assessing compliance, whether supporting or contradicting, especially facts about entities, certificates and validity, project experience, dates, amounts, personnel and technical parameters.";
export const REMOTE_RERANKER_INSTRUCTION =
  "Given a tender requirement, retrieve enterprise material passages that contain decisive evidence for assessing compliance. Passages that contradict the requirement are equally relevant: expired or wrong-scope certificates, contract dates before a threshold, amounts below a threshold, mismatched entity names or credit codes, and technical parameters below required values must rank highly when present.";
export const LOCAL_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-0.6B";
export const LOCAL_EMBEDDING_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3";
export const REMOTE_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-4B";
export const LOCAL_RERANKER_MODEL = "Qwen/Qwen3-Reranker-0.6B";
export const LOCAL_RERANKER_REVISION = "e61197ed45024b0ed8a2d74b80b4d909f1255473";
export const REMOTE_RERANKER_MODEL = "Qwen/Qwen3-Reranker-4B";

export function defaultRetrievalParams(): RetrievalParams {
  return {
    top_k: 6,
    candidate_pool_k: 20,
    rrf_k: 60,
    bm25_weight: 3.0,
    vector_weight: 1.0,
    structured_weight: 0.0,
    min_bm25_score: 0.05,
    vector_min_score: 0.0,
    vector_standalone_min_score: 0.6,
    context_window_blocks: 1,
    max_candidates_per_document: 3,
    max_candidates_per_document_block_type: 1,
    rerank_pool_k: 12,
    rerank_mode: "pure",
    rerank_blend_alpha: 1.0,
    max_passage_chars: 1200,
    material_type_policy: "hard_filter",
    material_type_prior_weight: 0.0,
  };
}

export function presetPipelineConfig(presetId: PipelinePresetId): PipelineConfig {
  const base = {
    config_version: 1,
    preset_id: presetId,
    consent_conflict_policy: "block" as const,
    retrieval_params: defaultRetrievalParams(),
    llm: { route_id: "remote_default" },
  };
  if (presetId === "local_privacy_v1") {
    return {
      ...base,
      parser_mode: "local_only",
      retriever: "bm25_scheme_a",
      embedding: {
        route: "none",
        model_id: null,
        dimensions: null,
        revision: null,
        query_instruction: DEFAULT_QUERY_INSTRUCTION,
        max_length: 512,
        batch_size: 16,
      },
      reranker: {
        route: "none",
        model_id: null,
        revision: null,
        instruction: QWEN_RERANK_INSTRUCTION,
        max_length: 1024,
        batch_size: 8,
      },
    };
  }
  if (presetId === "local_enhanced_v1") {
    return {
      ...base,
      parser_mode: "local_only",
      retriever: "hybrid",
      embedding: {
        route: "local",
        model_id: LOCAL_EMBEDDING_MODEL,
        dimensions: null,
        revision: LOCAL_EMBEDDING_REVISION,
        query_instruction: DEFAULT_QUERY_INSTRUCTION,
        max_length: 512,
        batch_size: 16,
      },
      reranker: {
        route: "local",
        model_id: LOCAL_RERANKER_MODEL,
        revision: LOCAL_RERANKER_REVISION,
        instruction: QWEN_RERANK_INSTRUCTION,
        max_length: 1024,
        batch_size: 8,
      },
    };
  }
  return {
    ...base,
    parser_mode: "auto",
    retriever: "hybrid",
    embedding: {
      route: "remote",
      model_id: REMOTE_EMBEDDING_MODEL,
      dimensions: 2560,
      revision: null,
      query_instruction: DEFAULT_QUERY_INSTRUCTION,
      max_length: 512,
      batch_size: 16,
    },
    reranker: {
      route: "remote",
      model_id: REMOTE_RERANKER_MODEL,
      revision: null,
      instruction: REMOTE_RERANKER_INSTRUCTION,
      max_length: 1024,
      batch_size: 64,
    },
    retrieval_params: {
      ...defaultRetrievalParams(),
      rerank_pool_k: 20,
      rerank_mode: "rrf_blend",
      rerank_blend_alpha: 0.7,
    },
  };
}

export const PIPELINE_PRESET_IDS: PipelinePresetId[] = [
  "local_privacy_v1",
  "local_enhanced_v1",
  "remote_quality_v1",
];

export function matchingPresetId(config: PipelineConfig | null): PipelinePresetId | null {
  if (!config) return null;
  const core = (value: PipelineConfig) => {
    const copy = { ...value, preset_id: null, consent_conflict_policy: undefined };
    return JSON.stringify(copy);
  };
  const target = core(config);
  return PIPELINE_PRESET_IDS.find((id) => core(presetPipelineConfig(id)) === target) ?? null;
}

export function outboundTargetsForConfig(config: PipelineConfig): ExternalTarget[] {
  const targets: ExternalTarget[] = [];
  if (config.parser_mode !== "local_only") targets.push("mineru");
  if (config.llm.route_id !== "local_default") targets.push("llm");
  if (config.embedding.route === "remote") targets.push("embedding");
  if (config.reranker.route === "remote") targets.push("reranker");
  const order: ExternalTarget[] = ["mineru", "llm", "embedding", "reranker"];
  return order.filter((target) => targets.includes(target));
}

export interface ConsentConflict {
  documentId: string;
  fileName: string;
  target: ExternalTarget;
}

export function documentAllowsTarget(document: Document, target: ExternalTarget): boolean {
  if (document.external_targets) return document.external_targets[target];
  return document.external_processing_allowed;
}

export function consentConflicts(
  config: PipelineConfig,
  documents: Document[],
): ConsentConflict[] {
  const required = outboundTargetsForConfig(config);
  const conflicts: ConsentConflict[] = [];
  for (const document of documents) {
    for (const target of required) {
      if (!documentAllowsTarget(document, target)) {
        conflicts.push({ documentId: document.id, fileName: document.file_name, target });
      }
    }
  }
  return conflicts;
}

export function embeddingForRoute(
  route: ModuleRoute,
  previous: PipelineConfig["embedding"],
): PipelineConfig["embedding"] {
  if (route === "none") {
    return { ...previous, route, model_id: null, dimensions: null, revision: null };
  }
  if (route === "local") {
    return {
      ...previous,
      route,
      model_id: LOCAL_EMBEDDING_MODEL,
      dimensions: null,
      revision: LOCAL_EMBEDDING_REVISION,
    };
  }
  return {
    ...previous,
    route,
    model_id: REMOTE_EMBEDDING_MODEL,
    dimensions: 2560,
    revision: null,
  };
}

export function rerankerForRoute(
  route: ModuleRoute,
  previous: PipelineConfig["reranker"],
): PipelineConfig["reranker"] {
  if (route === "none") {
    return { ...previous, route, model_id: null, revision: null };
  }
  if (route === "local") {
    return {
      ...previous,
      route,
      model_id: LOCAL_RERANKER_MODEL,
      revision: LOCAL_RERANKER_REVISION,
      instruction: QWEN_RERANK_INSTRUCTION,
      batch_size: 8,
    };
  }
  return {
    ...previous,
    route,
    model_id: REMOTE_RERANKER_MODEL,
    revision: null,
    instruction: REMOTE_RERANKER_INSTRUCTION,
    batch_size: 64,
  };
}
