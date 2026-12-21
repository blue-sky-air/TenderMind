import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  createAnalysis,
  createProject,
  deleteDocument,
  documentFileUrl,
  getAnalysis,
  getApiBaseUrl,
  getDashboardSummary,
  listProjects,
  loadProjectBundle,
  submitMatchReview,
  updateRiskStatus,
  updateTaskStatus,
  uploadDocument,
} from "@/lib/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("API 客户端", () => {
  it("默认使用本地后端 /api/v1，可通过 NEXT_PUBLIC_API_BASE_URL 覆盖", () => {
    delete process.env.NEXT_PUBLIC_API_BASE_URL;
    expect(getApiBaseUrl()).toBe("http://localhost:8000/api/v1");
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test/api/v1/");
    expect(getApiBaseUrl()).toBe("http://api.example.test/api/v1");
  });

  it("项目列表与创建使用真实 REST 请求", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listProjects();

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/api/v1/projects");
    expect(init.method).toBe("GET");
    expect(init.headers.Accept).toBe("application/json");

    const project = {
      id: "p1",
      name: "测试项目",
      project_code: null,
      purchaser: null,
      description: null,
      created_at: null,
      updated_at: null,
    };
    fetchMock.mockResolvedValueOnce(jsonResponse(project, 201));
    const created = await createProject({ name: "测试项目", purchaser: "某单位" });

    expect(created).toEqual(project);
    const [postUrl, postInit] = fetchMock.mock.calls[1];
    expect(postUrl).toBe("http://localhost:8000/api/v1/projects");
    expect(postInit.method).toBe("POST");
    expect(postInit.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(postInit.body as string)).toEqual({
      name: "测试项目",
      purchaser: "某单位",
    });
  });

  it("上传文档使用 multipart 字段并默认禁止外发", async () => {
    const uploaded = { id: "doc_1" };
    fetchMock.mockResolvedValueOnce(jsonResponse(uploaded, 201));
    const file = new File(["%PDF-1.4"], "tender.pdf", { type: "application/pdf" });

    await uploadDocument("p 1", {
      file,
      metadata: {
        data_origin: "user_upload",
        external_processing_allowed: false,
        external_processing_note: null,
        document_role: "tender",
        material_type: null,
      },
    });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/api/v1/projects/p%201/documents");
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    const form = init.body as FormData;
    expect((form.get("file") as File).name).toBe("tender.pdf");
    expect(form.get("data_origin")).toBe("user_upload");
    expect(form.get("external_processing_allowed")).toBe("false");
    expect(form.get("document_role")).toBe("tender");
    expect(form.get("material_type")).toBeNull();
    expect(form.get("external_processing_note")).toBeNull();
  });

  it("上传企业材料时附带 material_type 与外发许可说明", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ id: "doc_2" }, 201));
    const file = new File(["%PDF-1.4"], "license.pdf", { type: "application/pdf" });
    await uploadDocument("p1", {
      file,
      metadata: {
        data_origin: "public_real",
        external_processing_allowed: true,
        external_processing_note: "公开招标文件，允许远程解析",
        document_role: "enterprise_material",
        material_type: "business_license",
      },
    });
    const form = fetchMock.mock.calls[0][1].body as FormData;
    expect(form.get("external_processing_allowed")).toBe("true");
    expect(form.get("external_processing_note")).toBe("公开招标文件，允许远程解析");
    expect(form.get("material_type")).toBe("business_license");
  });

  it("创建分析任务提交基准日期，404 的分析任务查询映射为 null", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ id: "job1", status: "queued" }, 202));
    await createAnalysis("p1", { base_date: "2025-08-28" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/api/v1/projects/p1/analysis");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ base_date: "2025-08-28" });

    fetchMock.mockResolvedValueOnce(
      jsonResponse({ code: "analysis_not_found", message: "尚无分析任务", details: null }, 404),
    );
    await expect(getAnalysis("p1")).resolves.toBeNull();
  });

  it("人工复核调用真实接口并返回更新后的匹配", async () => {
    const updated = { id: "match_003", review_status: "confirmed", review_note: "已核对" };
    fetchMock.mockResolvedValueOnce(jsonResponse(updated));
    const result = await submitMatchReview("match_003", {
      review_status: "confirmed",
      review_note: "已核对",
    });
    expect(result).toEqual(updated);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/api/v1/matches/match_003/review");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({
      review_status: "confirmed",
      review_note: "已核对",
    });
  });

  it("错误响应映射为稳定 ApiError，网络失败不泄露堆栈或原文", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        { code: "provider_not_configured", message: "分析 Provider 未配置", details: { stage: "analysis" } },
        503,
      ),
    );
    await expect(listProjects()).rejects.toMatchObject({
      name: "ApiError",
      status: 503,
      code: "provider_not_configured",
      message: "分析 Provider 未配置",
      details: { stage: "analysis" },
    });

    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch secret-token-xyz"));
    const error = await listProjects().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("network_error");
    expect((error as ApiError).status).toBe(0);
    expect((error as ApiError).message).not.toContain("secret-token-xyz");
    expect((error as ApiError).message).toContain("无法连接后端服务");
  });

  it("获取首页聚合统计并更新待办状态使用对应 REST 请求", async () => {
    const summary = {
      project_count: 3,
      analyzed_project_count: 1,
      pending_review_count: 2,
      high_risk_count: 4,
    };
    fetchMock.mockResolvedValueOnce(jsonResponse(summary));
    await expect(getDashboardSummary()).resolves.toEqual(summary);
    const [summaryUrl, summaryInit] = fetchMock.mock.calls[0];
    expect(summaryUrl).toBe("http://localhost:8000/api/v1/dashboard/summary");
    expect(summaryInit.method).toBe("GET");

    const updated = { id: "task_1", status: "completed" };
    fetchMock.mockResolvedValueOnce(jsonResponse(updated));
    const result = await updateTaskStatus("p 1", "task 1", "completed");
    expect(result).toEqual(updated);
    const [taskUrl, taskInit] = fetchMock.mock.calls[1];
    expect(taskUrl).toBe("http://localhost:8000/api/v1/projects/p%201/tasks/task%201");
    expect(taskInit.method).toBe("PATCH");
    expect(taskInit.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(taskInit.body as string)).toEqual({ status: "completed" });
  });

  it("风险状态更新、文档删除与 PDF 预览地址使用正确接口", async () => {
    expect(documentFileUrl("doc 1")).toBe(
      "http://localhost:8000/api/v1/documents/doc%201/file",
    );
    expect(documentFileUrl("doc_1", { page: 3 })).toBe(
      "http://localhost:8000/api/v1/documents/doc_1/file#page=3",
    );
    expect(documentFileUrl("doc_1", { download: true })).toBe(
      "http://localhost:8000/api/v1/documents/doc_1/file?download=true",
    );

    const updated = { id: "risk_1", status: "dismissed", status_note: "无需处理" };
    fetchMock.mockResolvedValueOnce(jsonResponse(updated));
    const riskResult = await updateRiskStatus("p1", "risk_1", {
      status: "dismissed",
      status_note: "无需处理",
    });
    expect(riskResult).toEqual(updated);
    const [riskUrl, riskInit] = fetchMock.mock.calls[0];
    expect(riskUrl).toBe("http://localhost:8000/api/v1/projects/p1/risks/risk_1");
    expect(riskInit.method).toBe("PATCH");
    expect(JSON.parse(riskInit.body as string)).toEqual({
      status: "dismissed",
      status_note: "无需处理",
    });

    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(deleteDocument("p 1", "doc/1")).resolves.toBeUndefined();
    const [deleteUrl, deleteInit] = fetchMock.mock.calls[1];
    expect(deleteUrl).toBe("http://localhost:8000/api/v1/projects/p%201/documents/doc%2F1");
    expect(deleteInit.method).toBe("DELETE");

    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await deleteDocument("p1", "doc_1", true);
    const [cascadeUrl, cascadeInit] = fetchMock.mock.calls[2];
    expect(cascadeUrl).toBe(
      "http://localhost:8000/api/v1/projects/p1/documents/doc_1?cascade=true",
    );
    expect(cascadeInit.method).toBe("DELETE");
  });

  it("loadProjectBundle 并行加载项目、任务、要求、匹配、风险与待办", async () => {
    const project = { id: "p1", name: "真实项目" };
    const job = { id: "job1", status: "completed" };
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/projects/p1")) {
        return jsonResponse({ project, documents: [{ id: "d1" }] });
      }
      if (url.endsWith("/projects/p1/analysis")) return jsonResponse(job);
      if (url.endsWith("/projects/p1/requirements")) return jsonResponse([{ id: "r1" }]);
      if (url.endsWith("/projects/p1/matches")) return jsonResponse([{ id: "m1" }]);
      if (url.endsWith("/projects/p1/risks")) return jsonResponse([{ id: "rk1" }]);
      if (url.endsWith("/projects/p1/tasks")) return jsonResponse([{ id: "t1" }]);
      return jsonResponse({ code: "not_found", message: "not found" }, 404);
    });

    const bundle = await loadProjectBundle("p1");
    expect(bundle.project).toEqual(project);
    expect(bundle.documents).toHaveLength(1);
    expect(bundle.analysis_job).toEqual(job);
    expect(bundle.requirements).toHaveLength(1);
    expect(bundle.matches).toHaveLength(1);
    expect(bundle.risks).toHaveLength(1);
    expect(bundle.tasks).toHaveLength(1);
    expect(fetchMock).toHaveBeenCalledTimes(6);
  });
});
