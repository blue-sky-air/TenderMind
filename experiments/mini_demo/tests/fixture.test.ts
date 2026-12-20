import { describe, expect, it } from "vitest";
import { demoData } from "@/lib/data";
import { STATUS_ORDER } from "@/lib/labels";
import type { MatchingStatus } from "@/lib/types";

const documentMap = new Map(demoData.documents.map((document) => [document.id, document]));

describe("mini_demo 合成 fixture 契约", () => {
  it("明确标记为静态合成演示数据，不冒充真实分析", () => {
    expect(demoData.dataset.provider).toBe("fixture");
    expect(demoData.dataset.analysis_mode).toBe("fixture_static");
    expect(demoData.dataset.notice).toContain("合成演示数据");
    expect(demoData.dataset.notice).toContain("未执行真实 AI 分析");
    expect(demoData.dataset.disclaimer).toContain("明显虚构");
    expect(demoData.project.name).toContain("合成演示");
    expect(demoData.documents.every((document) => document.synthetic)).toBe(true);
  });

  it("ID 在样本内唯一，任务只引用已存在的要求", () => {
    const requirementIds = demoData.requirements.map((requirement) => requirement.id);
    const documentIds = demoData.documents.map((document) => document.id);
    const taskIds = demoData.tasks.map((task) => task.id);

    expect(new Set(requirementIds).size).toBe(requirementIds.length);
    expect(new Set(documentIds).size).toBe(documentIds.length);
    expect(new Set(taskIds).size).toBe(taskIds.length);
    expect(requirementIds).toHaveLength(8);

    for (const task of demoData.tasks) {
      expect(requirementIds).toContain(task.requirement_id);
    }
  });

  it("覆盖六类匹配状态，以及正常匹配、缺失、过期和冲突四类核心场景", () => {
    const statuses = new Set<MatchingStatus>(
      demoData.requirements.map((requirement) => requirement.matching_status),
    );
    for (const status of STATUS_ORDER) {
      expect(statuses.has(status)).toBe(true);
    }

    const conflict = demoData.requirements.find(
      (requirement) => requirement.issue_type === "information_conflict",
    );
    expect(conflict).toBeDefined();
    expect(conflict?.matching_status).toBe("mismatch");
    expect(conflict?.evidence).toHaveLength(2);
    expect(conflict?.evidence[0].source_text).toContain("3,200,000.00");
    expect(conflict?.evidence[1].source_text).toContain("2,980,000.00");

    expect(demoData.requirements.some((requirement) => requirement.matching_status === "matched")).toBe(
      true,
    );
    expect(demoData.requirements.some((requirement) => requirement.matching_status === "missing")).toBe(
      true,
    );
    expect(demoData.requirements.some((requirement) => requirement.matching_status === "expired")).toBe(
      true,
    );
  });

  it("所有要求原文与证据都带可定位的文件名、物理页码与连续 source_text", () => {
    for (const requirement of demoData.requirements) {
      const allSources = [requirement.requirement_source, ...requirement.evidence];
      for (const source of allSources) {
        const document = documentMap.get(source.document_id);
        expect(document, `未找到文档 ${source.document_id}`).toBeDefined();
        expect(Number.isInteger(source.page_number)).toBe(true);
        expect(source.page_number).toBeGreaterThanOrEqual(1);
        expect(source.page_number).toBeLessThanOrEqual(document?.pages ?? 0);
        expect(source.source_text.trim().length).toBeGreaterThan(10);
        expect("bbox" in source).toBe(false);
      }
    }
  });

  it("missing 场景没有伪造材料证据，并明确不等于企业实际不合格", () => {
    const missing = demoData.requirements.find(
      (requirement) => requirement.matching_status === "missing",
    );
    expect(missing).toBeDefined();
    expect(missing?.evidence).toHaveLength(0);
    expect(missing?.matching_explanation).toContain("不能推断企业实际不具备该资格");
    expect(missing?.matching_explanation).toContain("材料缺失");
  });

  it("高风险要求都映射到后续待办，且待办优先級与风险一致", () => {
    for (const requirement of demoData.requirements) {
      const task = demoData.tasks.find((item) => item.requirement_id === requirement.id);
      if (requirement.risk_level === "high") {
        expect(task, `${requirement.id} 缺少高风险待办`).toBeDefined();
      }
      if (task && requirement.risk_level !== "low") {
        expect(task.priority).toBe(requirement.risk_level);
      }
    }
  });
});
