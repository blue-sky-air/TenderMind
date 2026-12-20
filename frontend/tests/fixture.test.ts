import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  bundleFromAnalysis,
  DEMO_PROJECT_ID,
  loadDemoAnalysisBundle,
} from "@/lib/demo";
import { STATUS_ORDER } from "@/lib/labels";
import type { MatchStatus } from "@/lib/types";
import { contractFixture as demoAnalysisBundle } from "./helpers";

const demoProjectId = DEMO_PROJECT_ID;
const repoExamplePath = path.resolve(
  process.cwd(),
  "../contracts/examples/complete_analysis.json",
);

describe("P1-04 Fixture 使用 P1-00 共享契约示例", () => {
  it("fixture 与仓库契约示例完全一致，不沿用旧 mini_demo 字段", () => {
    const repoExample = JSON.parse(fs.readFileSync(repoExamplePath, "utf8"));
    expect(demoAnalysisBundle).toEqual(repoExample);

    const rawKeys = JSON.stringify(demoAnalysisBundle);
    expect(rawKeys).not.toContain("matching_status");
    expect(rawKeys).not.toContain("requirement_source");
    expect(rawKeys).not.toContain("risk_level");
    expect(rawKeys).not.toContain("initial_review_status");
  });

  it("明确标记为合成契约示例，不冒充真实模型或 MinerU 调用", () => {
    const bundle = demoAnalysisBundle;
    expect(bundle.project.name).toContain("合成演示");
    expect(bundle.project.description).toContain("合成演示数据");
    expect(bundle.documents.length).toBeGreaterThan(0);
    for (const document of bundle.documents) {
      expect(document.data_origin).toBe("synthetic");
      expect(document.external_processing_allowed).toBe(false);
      expect(document.external_processing_note?.trim().length).toBeGreaterThan(0);
    }
    for (const match of bundle.matches) {
      expect(match.provider).toBe("contract_example_fixture");
      expect(match.model).toBe("synthetic_fixture");
      expect(match.prompt_version).toBe("contract_example_v1");
    }
    expect(bundle.provider_runs?.[0]?.call_count).toBe(0);
    expect(bundle.provider_runs?.[0]?.token_usage).toBeNull();
    expect(bundle.analysis_job.status).toBe("completed");
  });

  it("ID 唯一且引用关系闭合", () => {
    const bundle = demoAnalysisBundle;
    const projectId = bundle.project.id;
    const documentIds = bundle.documents.map((document) => document.id);
    const requirementIds = bundle.requirements.map((requirement) => requirement.id);
    const matchIds = bundle.matches.map((match) => match.id);
    const riskIds = bundle.risks.map((risk) => risk.id);
    const taskIds = bundle.tasks.map((task) => task.id);
    const providerRunIds = (bundle.provider_runs ?? []).map((run) => run.id);

    expect(demoProjectId).toBe(projectId);
    for (const ids of [documentIds, requirementIds, matchIds, riskIds, taskIds, providerRunIds]) {
      expect(new Set(ids).size).toBe(ids.length);
    }
    for (const document of bundle.documents) {
      expect(document.project_id).toBe(projectId);
    }
    for (const requirement of bundle.requirements) {
      expect(requirement.project_id).toBe(projectId);
      const sourceDoc = bundle.documents.find(
        (document) => document.id === requirement.source.document_id,
      );
      expect(sourceDoc?.document_role).toBe("tender");
    }
    for (const match of bundle.matches) {
      expect(requirementIds).toContain(match.requirement_id);
      expect(providerRunIds).toContain(match.provider_run_id);
    }
    for (const risk of bundle.risks) {
      expect(risk.project_id).toBe(projectId);
      expect(requirementIds).toContain(risk.requirement_id);
      expect(matchIds).toContain(risk.match_id);
    }
    for (const task of bundle.tasks) {
      expect(task.project_id).toBe(projectId);
      expect(task.requirement_id === null || requirementIds.includes(task.requirement_id)).toBe(true);
      expect(task.risk_id === null || riskIds.includes(task.risk_id)).toBe(true);
      expect(task.requirement_id !== null || task.risk_id !== null).toBe(true);
    }
  });

  it("覆盖 matched / missing / expired / mismatch 且所有证据满足共享 Schema 与状态一致性", () => {
    const bundle = demoAnalysisBundle;
    const documentMap = new Map(bundle.documents.map((document) => [document.id, document]));
    const statuses = new Set<MatchStatus>(bundle.matches.map((match) => match.status));
    for (const expected of ["matched", "missing", "expired", "mismatch"] as MatchStatus[]) {
      expect(statuses.has(expected)).toBe(true);
    }
    expect(STATUS_ORDER).toHaveLength(6);

    for (const requirement of bundle.requirements) {
      const sourceDoc = documentMap.get(requirement.source.document_id);
      expect(sourceDoc).toBeDefined();
      expect(requirement.source.page_number).toBeGreaterThanOrEqual(1);
      expect(requirement.source.page_number).toBeLessThanOrEqual(sourceDoc?.page_count ?? 0);
      expect(requirement.source.block_ids.length).toBeGreaterThan(0);
      expect(new Set(requirement.source.block_ids).size).toBe(requirement.source.block_ids.length);
      expect(requirement.source.source_text.trim().length).toBeGreaterThan(0);
    }

    for (const match of bundle.matches) {
      for (const evidence of match.evidence) {
        const document = documentMap.get(evidence.document_id);
        expect(document, `未找到证据文档 ${evidence.document_id}`).toBeDefined();
        expect(Number.isInteger(evidence.page_number)).toBe(true);
        expect(evidence.page_number).toBeGreaterThanOrEqual(1);
        expect(evidence.page_number).toBeLessThanOrEqual(document?.page_count ?? 0);
        expect(evidence.block_ids.length).toBeGreaterThan(0);
        expect(evidence.source_text.trim().length).toBeGreaterThan(0);
        if (evidence.bbox) {
          expect(evidence.bbox.origin).toBe("top_left");
          expect(evidence.bbox.unit).toBe("normalized_1000");
          expect(evidence.bbox.x1).toBeGreaterThan(evidence.bbox.x0);
          expect(evidence.bbox.y1).toBeGreaterThan(evidence.bbox.y0);
        }
      }

      if (match.status === "missing") {
        expect(match.evidence).toHaveLength(0);
      }
      if (!["missing", "pending_review"].includes(match.status)) {
        expect(match.evidence.length).toBeGreaterThan(0);
      }
      if (match.status === "matched") {
        expect(match.rule_results.every((rule) => rule.result === "pass")).toBe(true);
      }
      if (match.status === "expired" || match.status === "mismatch") {
        expect(match.requires_human_review).toBe(true);
        expect(match.rule_results.some((rule) => rule.result === "fail")).toBe(true);
      }
      expect(match.provider.length).toBeGreaterThan(0);
      expect(match.model.length).toBeGreaterThan(0);
    }
  });

  it("missing 文案明确材料缺失不等于企业实际不合格", () => {
    const missing = demoAnalysisBundle.matches.find((match) => match.status === "missing");
    expect(missing).toBeDefined();
    expect(missing?.reasoning).toContain("当前上传的合成材料中未找到");
    expect(missing?.reasoning).toContain("不代表企业实际不具备该资格");
  });

  it("Fixture 仅在显式 Demo Mode 懒加载，映射后保留契约字段", async () => {
    const loaded = await loadDemoAnalysisBundle();
    expect(loaded).toEqual(demoAnalysisBundle);
    const bundle = bundleFromAnalysis(loaded);
    expect(bundle.project.id).toBe(demoProjectId);
    expect(bundle.analysis_job?.id).toBe(demoAnalysisBundle.analysis_job.id);
    expect(bundle.matches).toHaveLength(demoAnalysisBundle.matches.length);
    expect(bundle.parsed_documents).toHaveLength(4);
    expect(bundle.provider_runs).toHaveLength(1);
  });
});
