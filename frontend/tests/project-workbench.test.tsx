import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProjectWorkbench } from "@/components/ProjectWorkbench";
import { contractFixture as demoAnalysisBundle } from "./helpers";
import type { AnalysisJob, Document, MatchResult, Task } from "@/lib/types";
import { presetPipelineConfig } from "@/lib/pipelinePresets";

const demoProjectId = demoAnalysisBundle.project.id;

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

type FixtureBundle = typeof demoAnalysisBundle;

function makeApiBundle(): FixtureBundle {
  const bundle = JSON.parse(JSON.stringify(demoAnalysisBundle)) as FixtureBundle;
  bundle.project = {
    ...bundle.project,
    id: "proj_1",
    name: "真实 API 测试项目",
    description: "来自真实 FastAPI 后端的项目（测试）",
  };
  bundle.analysis_job = { ...bundle.analysis_job, project_id: "proj_1" };
  bundle.documents = bundle.documents.map((document) => ({
    ...document,
    project_id: "proj_1",
    data_origin: "user_upload" as const,
  }));
  bundle.requirements = bundle.requirements.map((requirement) => ({
    ...requirement,
    project_id: "proj_1",
  }));
  bundle.matches = bundle.matches.map((match) => ({
    ...match,
    provider: "openai_compatible",
    model: "test-model",
    prompt_version: "analysis_v1",
    provider_run_id: "prun_real_001",
  }));
  bundle.risks = bundle.risks.map((risk) => ({ ...risk, project_id: "proj_1" }));
  bundle.tasks = bundle.tasks.map((task) => ({ ...task, project_id: "proj_1" }));
  return bundle;
}

interface RouterState {
  bundle: FixtureBundle;
  documents: Document[];
  job: AnalysisJob | null;
  completed: boolean;
  gate?: Promise<void>;
  onRequest?: (
    method: string,
    path: string,
    init?: RequestInit,
    url?: URL,
  ) => Response | Promise<Response> | null;
}

function createRouter(state: RouterState) {
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input));
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = init?.method ?? "GET";
    const custom = state.onRequest?.(method, path, init, url);
    if (custom) return custom;
    if (method === "GET" && path === "/projects/proj_1") {
      if (state.gate) await state.gate;
      return jsonResponse({ project: state.bundle.project, documents: state.documents });
    }
    if (method === "GET" && path === "/projects/proj_1/analysis") {
      if (state.job === null) {
        return jsonResponse(
          { code: "analysis_job_not_found", message: "项目尚未创建分析任务" },
          404,
        );
      }
      return jsonResponse(state.job);
    }
    if (method === "GET" && path === "/projects/proj_1/documents") {
      return jsonResponse(state.documents);
    }
    if (method === "GET" && path === "/projects/proj_1/pipeline-config") {
      return jsonResponse(presetPipelineConfig("local_privacy_v1"));
    }
    if (method === "PUT" && path === "/projects/proj_1/pipeline-config") {
      return jsonResponse(JSON.parse(String(init?.body)));
    }
    if (method === "GET" && path === "/projects/proj_1/requirements") {
      return jsonResponse(state.completed ? state.bundle.requirements : []);
    }
    if (method === "GET" && path === "/projects/proj_1/matches") {
      return jsonResponse(state.completed ? state.bundle.matches : []);
    }
    if (method === "GET" && path === "/projects/proj_1/risks") {
      return jsonResponse(state.completed ? state.bundle.risks : []);
    }
    if (method === "GET" && path === "/projects/proj_1/tasks") {
      return jsonResponse(state.completed ? state.bundle.tasks : []);
    }
    return jsonResponse({ code: "not_found", message: `未模拟接口 ${method} ${path}` }, 404);
  };
}

function makeState(overrides: Partial<RouterState> = {}): RouterState {
  const bundle = makeApiBundle();
  return {
    bundle,
    documents: bundle.documents,
    job: bundle.analysis_job,
    completed: true,
    ...overrides,
  };
}

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function openDocsSheet(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: /文档与分析/ }));
  return screen.getByRole("dialog");
}

describe("项目工作台（真实 API 模式）", () => {
  it("加载真实项目数据后展示工作台、数据来源与模型标识", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const state = makeState({ gate });
    fetchMock.mockImplementation(createRouter(state));

    render(<ProjectWorkbench projectId="proj_1" demoMode={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("正在加载项目与任务数据…");

    await act(async () => {
      release();
    });

    expect(
      await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/实时 API 模式/)).toBeInTheDocument();
    expect(screen.getAllByText("用户上传材料").length).toBeGreaterThan(0);
    expect(screen.queryByRole("note", { name: "Fixture 演示模式边界" })).not.toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "MinerU 使用署名" })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(7);

    const user = userEvent.setup();
    const sheet = await openDocsSheet(user);
    expect(within(sheet).getByTitle("synthetic_tender_contract_example.pdf")).toBeInTheDocument();
    expect(within(sheet).getAllByText("test-model").length).toBeGreaterThan(0);
    expect(within(sheet).getByText("模型分析")).toBeInTheDocument();
    expect(within(sheet).queryByText("示例数据")).not.toBeInTheDocument();
    expect(within(sheet).getAllByTitle(/openai_compatible/).length).toBeGreaterThan(0);
  });

  it("流水线档位面板可切换预设并保存", async () => {
    const state = makeState();
    fetchMock.mockImplementation(createRouter(state));
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} />);
    expect(await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" })).toBeInTheDocument();

    const user = userEvent.setup();
    const sheet = await openDocsSheet(user);
    expect(within(sheet).getAllByText("本地隐私档").length).toBeGreaterThan(0);
    await user.click(within(sheet).getByRole("button", { name: /远程质量档/ }));
    await user.click(within(sheet).getByRole("button", { name: "保存配置" }));
    expect(await within(sheet).findByText(/流水线配置已保存/)).toBeInTheDocument();
    const putCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).includes("/pipeline-config") && (init as RequestInit)?.method === "PUT",
    );
    expect(putCall).toBeDefined();
    const body = JSON.parse(String((putCall?.[1] as RequestInit).body)) as {
      preset_id: string;
      parser_mode: string;
      embedding: { route: string; dimensions: number };
      reranker: { route: string; model_id: string };
    };
    expect(body.preset_id).toBe("remote_quality_v1");
    expect(body.parser_mode).toBe("auto");
    expect(body.embedding).toMatchObject({ route: "remote", dimensions: 2560 });
    expect(body.reranker).toMatchObject({
      route: "remote",
      model_id: "Qwen/Qwen3-Reranker-4B",
    });
  });

  it("后端失败展示安全错误与重试入口，绝不自动切换到演示数据", async () => {
    let fail = true;
    const state = makeState();
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input));
      if (fail && url.pathname.endsWith("/api/v1/projects/proj_1")) {
        fail = false;
        return jsonResponse({ code: "database_unavailable", message: "数据库暂时不可用" }, 503);
      }
      return createRouter(state)(input, init);
    });
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("database_unavailable");
    expect(alert).toHaveTextContent("数据库暂时不可用");
    expect(screen.queryByText(demoAnalysisBundle.project.name)).not.toBeInTheDocument();
    expect(screen.queryByText(/Fixture 演示模式/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "重试" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" }),
    ).toBeInTheDocument();
  });

  it("在文档与分析面板中分区上传招标文件：校验外发说明、调用 multipart API 并刷新列表", async () => {
    const state = makeState({ documents: [] });
    const uploadDoc: Document = {
      ...makeApiBundle().documents[0],
      id: "doc_new_tender",
      file_name: "new_tender.pdf",
      data_origin: "synthetic",
      external_processing_allowed: false,
      external_processing_note: null,
      parse_status: "uploaded",
    };
    let uploadInit: RequestInit | undefined;
    let resolveUpload!: (response: Response) => void;
    state.onRequest = (method, path, init) => {
      if (method === "POST" && path === "/projects/proj_1/documents") {
        uploadInit = init;
        state.documents = [uploadDoc];
        return new Promise<Response>((resolve) => {
          resolveUpload = resolve;
        });
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });

    const sheet = await openDocsSheet(user);
    const tenderRegion = within(sheet).getByRole("region", { name: "上传招标文件" });
    const enterpriseRegion = within(sheet).getByRole("region", { name: "上传企业材料" });
    expect(within(enterpriseRegion).getByLabelText("材料类型")).toBeInTheDocument();

    const file = new File(["%PDF-1.4"], "new_tender.pdf", { type: "application/pdf" });
    await user.upload(within(tenderRegion).getByLabelText("选择招标 PDF"), file);
    expect(within(tenderRegion).getByText("new_tender.pdf")).toBeInTheDocument();

    await user.click(within(tenderRegion).getByRole("combobox", { name: "数据来源" }));
    await user.click(await screen.findByRole("option", { name: "合成演示数据" }));

    await user.click(within(tenderRegion).getByLabelText(/允许外部处理/));
    await user.click(within(tenderRegion).getByRole("button", { name: "上传招标文件" }));
    expect(
      await within(tenderRegion).findByText("允许外部处理时必须填写外发许可说明。"),
    ).toBeInTheDocument();
    expect(uploadInit).toBeUndefined();

    await user.click(within(tenderRegion).getByLabelText(/允许外部处理/));
    await user.click(within(tenderRegion).getByRole("button", { name: "上传招标文件" }));
    expect(
      await within(tenderRegion).findByRole("button", { name: "正在上传…" }),
    ).toBeDisabled();

    expect(uploadInit?.method).toBe("POST");
    expect(uploadInit?.body).toBeInstanceOf(FormData);
    const form = uploadInit?.body as FormData;
    expect((form.get("file") as File).name).toBe("new_tender.pdf");
    expect(form.get("data_origin")).toBe("synthetic");
    expect(form.get("external_processing_allowed")).toBe("false");
    expect(form.get("document_role")).toBe("tender");
    expect(form.get("material_type")).toBeNull();

    resolveUpload(jsonResponse(uploadDoc, 201));
    expect(await within(sheet).findByText("已上传：new_tender.pdf")).toBeInTheDocument();
    expect(await within(sheet).findByTestId("document-doc_new_tender")).toBeInTheDocument();
    expect(within(sheet).getAllByText("已上传 · 待解析").length).toBeGreaterThan(0);
    expect(within(sheet).getAllByText("合成演示数据").length).toBeGreaterThan(0);
  });

  it("支持批量选择多份文件并按顺序逐份上传", async () => {
    const state = makeState({ documents: [] });
    const uploadedDocs: Document[] = [];
    const baseDoc = makeApiBundle().documents[0];
    state.onRequest = (method, path, init) => {
      if (method === "POST" && path === "/projects/proj_1/documents") {
        const form = init?.body as FormData;
        const file = form.get("file") as File;
        const doc: Document = {
          ...baseDoc,
          id: `doc_${uploadedDocs.length + 1}`,
          file_name: file.name,
          data_origin: "user_upload",
          external_processing_allowed: false,
          external_processing_note: null,
          parse_status: "uploaded",
        };
        uploadedDocs.push(doc);
        state.documents = [...uploadedDocs];
        return jsonResponse(doc, 201);
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });
    const sheet = await openDocsSheet(user);
    const tenderRegion = within(sheet).getByRole("region", { name: "上传招标文件" });
    const file1 = new File(["%PDF-1.4 a"], "a.pdf", { type: "application/pdf" });
    const file2 = new File(["%PDF-1.4 b"], "b.pdf", { type: "application/pdf" });
    await user.upload(within(tenderRegion).getByLabelText("选择招标 PDF"), [file1, file2]);
    expect(within(tenderRegion).getByText("a.pdf")).toBeInTheDocument();
    expect(within(tenderRegion).getByText("b.pdf")).toBeInTheDocument();
    await user.click(within(tenderRegion).getByRole("button", { name: "上传招标文件（2）" }));
    expect(await within(tenderRegion).findByText("已上传：a.pdf")).toBeInTheDocument();
    expect(await within(tenderRegion).findByText("已上传：b.pdf")).toBeInTheDocument();
    const postCalls = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(postCalls).toHaveLength(2);
    expect(uploadedDocs.map((doc) => doc.file_name)).toEqual(["a.pdf", "b.pdf"]);
  });

  it("轮询真实分析任务状态并在完成后加载要求、匹配、风险与待办", async () => {
    const bundle = makeApiBundle();
    const activeJob: AnalysisJob = {
      ...bundle.analysis_job,
      status: "parsing",
      current_step: "parsing",
      step_completed_at: {},
      completed_at: null,
      started_at: "2025-08-28T09:00:01Z",
      heartbeat_at: "2025-08-28T09:00:02Z",
    };
    const state = makeState({
      bundle,
      job: activeJob,
      completed: false,
    });
    let analysisCalls = 0;
    state.onRequest = (method, path) => {
      if (method === "GET" && path === "/projects/proj_1/analysis") {
        analysisCalls += 1;
        if (analysisCalls === 1) return jsonResponse(activeJob);
        if (analysisCalls === 2) {
          return jsonResponse({
            ...activeJob,
            status: "matching",
            current_step: "matching",
            step_completed_at: { parsing: "2025-08-28T09:00:01Z" },
          });
        }
        state.completed = true;
        return jsonResponse({
          ...bundle.analysis_job,
          status: "completed",
          current_step: null,
          completed_at: "2025-08-28T09:00:06Z",
        });
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={10} />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("解析文档中").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "分析进行中…" })).toBeDisabled();
    expect(screen.queryByTestId("req-row-req_001")).not.toBeInTheDocument();
    expect(screen.queryByText(/\d+%/)).not.toBeInTheDocument();

    await waitFor(
      () => {
        expect(screen.getAllByText("分析完成").length).toBeGreaterThan(0);
      },
      { timeout: 3000 },
    );
    expect(await screen.findByTestId("req-row-req_001")).toBeInTheDocument();
    const sheet = await openDocsSheet(user);
    expect(
      within(sheet).getByRole("button", { name: "重新启动分析" }),
    ).toBeEnabled();
    expect(analysisCalls).toBeGreaterThanOrEqual(3);
  });

  it("重新启动分析需要二次确认，确认后立即清空上一轮结果", async () => {
    const state = makeState();
    let postCount = 0;
    state.onRequest = (method, path) => {
      if (method === "POST" && path === "/projects/proj_1/analysis") {
        postCount += 1;
        const queuedJob: AnalysisJob = {
          ...state.bundle.analysis_job,
          id: "job_new_2",
          status: "queued",
          current_step: null,
          completed_at: null,
          step_completed_at: {},
        };
        state.job = queuedJob;
        state.completed = false;
        return jsonResponse(queuedJob, 201);
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);

    expect(await screen.findByTestId("req-row-req_001")).toBeInTheDocument();
    const sheet = await openDocsSheet(user);
    await user.click(within(sheet).getByRole("button", { name: "重新启动分析" }));

    const confirmDialog = await screen.findByRole("dialog");
    expect(within(confirmDialog).getByText("重新启动分析？")).toBeInTheDocument();
    expect(
      within(confirmDialog).getByText(/清空全部人工复核结果与任务进度/),
    ).toBeInTheDocument();
    await user.click(within(confirmDialog).getByRole("button", { name: "取消" }));
    expect(postCount).toBe(0);
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();

    await user.click(within(sheet).getByRole("button", { name: "重新启动分析" }));
    const secondConfirm = await screen.findByRole("dialog");
    await user.click(within(secondConfirm).getByRole("button", { name: "确认重新启动" }));

    expect((await screen.findAllByText("排队中")).length).toBeGreaterThan(0);
    expect(screen.queryByTestId("req-row-req_001")).not.toBeInTheDocument();
    expect(postCount).toBe(1);
  });

  it("分析失败展示安全错误与重试入口，重试时重新提交真实分析请求", async () => {
    const bundle = makeApiBundle();
    const failedJob: AnalysisJob = {
      ...bundle.analysis_job,
      id: "job_failed_1",
      status: "failed",
      current_step: null,
      error_code: "provider_not_configured",
      error_message: "分析 Provider 未配置",
      completed_at: "2025-08-28T09:00:06Z",
      step_completed_at: {},
    };
    const state = makeState({ bundle, job: failedJob, completed: false });
    let startInit: RequestInit | undefined;
    state.onRequest = (method, path, init) => {
      if (method === "POST" && path === "/projects/proj_1/analysis") {
        startInit = init;
        const queuedJob: AnalysisJob = {
          ...failedJob,
          id: "job_retry_2",
          status: "queued",
          current_step: null,
          attempt: 2,
          error_code: null,
          error_message: null,
          started_at: null,
          heartbeat_at: null,
          completed_at: null,
        };
        state.job = queuedJob;
        return jsonResponse(queuedJob, 202);
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" }),
    ).toBeInTheDocument();
    expect(screen.getByText("上次分析失败")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_001")).not.toBeInTheDocument();

    const sheet = await openDocsSheet(user);
    const alert = within(sheet).getByRole("alert");
    expect(alert).toHaveTextContent("provider_not_configured");
    expect(alert).toHaveTextContent("分析 Provider 未配置");

    fireEvent.change(within(sheet).getByLabelText("基准日期（可选）"), {
      target: { value: "2025-08-28" },
    });
    await user.click(within(sheet).getByRole("button", { name: "重试分析" }));

    expect((await screen.findAllByText("排队中")).length).toBeGreaterThan(0);
    expect(startInit?.method).toBe("POST");
    expect(JSON.parse(startInit?.body as string)).toEqual({ base_date: "2025-08-28" });
    expect(within(sheet).getByRole("button", { name: "分析进行中…" })).toBeDisabled();
  });

  it("人工复核调用真实 API 并持久化结果到矩阵与抽屉", async () => {
    const state = makeState();
    const reviewRequests: Array<{ path: string; body: unknown }> = [];
    state.onRequest = (method, path, init) => {
      if (method === "POST" && path === "/matches/match_003/review") {
        const payload = JSON.parse(String(init?.body)) as {
          review_status: "confirmed" | "needs_followup" | "unreviewed";
          review_note: string | null;
        };
        reviewRequests.push({ path, body: payload });
        const updated: MatchResult = {
          ...state.bundle.matches.find((match) => match.id === "match_003")!,
          review_status: payload.review_status,
          review_note: payload.review_note,
          reviewed_at: "2025-08-28T11:00:00Z",
        };
        state.bundle.matches = state.bundle.matches.map((match) =>
          match.id === updated.id ? updated : match,
        );
        return jsonResponse(updated);
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });

    expect(screen.getByText("1 / 4 已确认")).toBeInTheDocument();
    await user.click(screen.getByTestId("req-row-req_003"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/刷新页面后仍保留/)).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("复核备注"), "已核对材料并确认补交计划");
    await user.click(within(dialog).getByRole("button", { name: "确认通过" }));

    expect(
      await within(dialog).findByText("复核状态已提交并保存到后端。"),
    ).toBeInTheDocument();
    expect(within(dialog).getAllByText("已确认").length).toBeGreaterThan(0);
    expect(reviewRequests).toHaveLength(1);
    expect(reviewRequests[0]).toEqual({
      path: "/matches/match_003/review",
      body: { review_status: "confirmed", review_note: "已核对材料并确认补交计划" },
    });

    await user.keyboard("{Escape}");
    expect(within(screen.getByTestId("req-row-req_003")).getByText("已确认")).toBeInTheDocument();
    expect(screen.getByText("2 / 4 已确认")).toBeInTheDocument();
  });

  it("人工复核失败显示安全错误，不伪造持久化成功", async () => {
    const state = makeState();
    state.onRequest = (method, path) => {
      if (method === "POST" && path === "/matches/match_003/review") {
        return jsonResponse({ code: "review_failed", message: "数据库写入失败" }, 500);
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });

    await user.click(screen.getByTestId("req-row-req_003"));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "确认通过" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "复核保存失败：数据库写入失败",
    );
    expect(within(dialog).getAllByText("未复核").length).toBeGreaterThan(0);
    await user.keyboard("{Escape}");
    expect(within(screen.getByTestId("req-row-req_003")).getByText("未复核")).toBeInTheDocument();
    expect(screen.getByText("1 / 4 已确认")).toBeInTheDocument();
  });

  it("风险状态更新调用真实 PATCH 接口，失败时保留原状态并显示错误", async () => {
    const state = makeState();
    const patchRequests: Array<{ path: string; body: unknown }> = [];
    let failNext = false;
    state.onRequest = (method, path, init) => {
      if (method === "PATCH" && path.startsWith("/projects/proj_1/risks/")) {
        const payload = JSON.parse(String(init?.body)) as {
          status: "open" | "acknowledged" | "dismissed";
          status_note?: string | null;
        };
        patchRequests.push({ path, body: payload });
        if (failNext) {
          return jsonResponse({ code: "risk_update_failed", message: "数据库写入失败" }, 500);
        }
        const riskId = path.split("/").pop()!;
        const updated = {
          ...state.bundle.risks.find((risk) => risk.id === riskId)!,
          status: payload.status,
          status_note: payload.status_note ?? null,
          status_updated_at: "2025-08-28T12:00:00Z",
        };
        state.bundle.risks = state.bundle.risks.map((risk) =>
          risk.id === updated.id ? updated : risk,
        );
        return jsonResponse(updated);
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });

    await user.click(
      within(screen.getByTestId("risk-card-risk_001")).getByRole("button", {
        name: "确认风险",
      }),
    );
    expect(
      await within(screen.getByTestId("risk-card-risk_001")).findByText("已确认"),
    ).toBeInTheDocument();
    expect(patchRequests).toEqual([
      {
        path: "/projects/proj_1/risks/risk_001",
        body: { status: "acknowledged", status_note: null },
      },
    ]);

    failNext = true;
    await user.click(
      within(screen.getByTestId("risk-card-risk_001")).getByRole("button", { name: "忽略" }),
    );
    expect(
      await within(screen.getByTestId("risk-card-risk_001")).findByRole("alert"),
    ).toHaveTextContent("更新失败：数据库写入失败");
    expect(within(screen.getByTestId("risk-card-risk_001")).getByText("已确认")).toBeInTheDocument();
  });

  it("证据抽屉与文档卡片可打开 PDF 原文预览，定位到证据页码并提供打开/下载链接", async () => {
    const state = makeState();
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });

    await user.click(screen.getByTestId("req-row-req_001"));
    const drawer = screen.getByRole("dialog");
    const pageButtons = within(drawer).getAllByRole("button", { name: /物理第 1 页/ });
    await user.click(pageButtons[0]);
    const preview = await screen.findByTestId("pdf-preview-dialog");
    expect(
      within(preview).getByRole("heading", {
        name: "synthetic_tender_contract_example.pdf",
      }),
    ).toBeInTheDocument();
    const iframe = within(preview).getByTitle("synthetic_tender_contract_example.pdf 原文预览");
    expect(iframe).toHaveAttribute(
      "src",
      "http://localhost:8000/api/v1/documents/doc_demo_tender/file#page=1",
    );
    expect(within(preview).getByRole("link", { name: /新标签页打开/ })).toHaveAttribute(
      "href",
      "http://localhost:8000/api/v1/documents/doc_demo_tender/file#page=1",
    );
    expect(within(preview).getByRole("link", { name: /下载文件/ })).toHaveAttribute(
      "href",
      "http://localhost:8000/api/v1/documents/doc_demo_tender/file?download=true",
    );
    await user.click(within(preview).getByRole("button", { name: "关闭预览" }));
    expect(screen.queryByTestId("pdf-preview-dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "关闭证据详情" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    const sheet = await openDocsSheet(user);
    const docCard = within(sheet).getByTestId("document-doc_demo_tender");
    await user.click(within(docCard).getByRole("button", { name: "预览原文" }));
    const cardPreview = await screen.findByTestId("pdf-preview-dialog");
    expect(
      within(cardPreview).getByTitle("synthetic_tender_contract_example.pdf 原文预览"),
    ).toHaveAttribute(
      "src",
      "http://localhost:8000/api/v1/documents/doc_demo_tender/file#page=1",
    );
  });

  it("删除被引用的文档需二次确认，级联删除后清空分析结果并回到引导态", async () => {
    const state = makeState();
    const deleteCascadeFlags: boolean[] = [];
    state.onRequest = (method, path, _init, url) => {
      if (method === "DELETE" && path === "/projects/proj_1/documents/doc_demo_license") {
        const cascade = url?.searchParams.get("cascade") === "true";
        deleteCascadeFlags.push(cascade);
        if (!cascade) {
          return jsonResponse(
            {
              code: "document_in_use",
              message: "该文档已被分析结果引用或项目已有分析任务；删除将同时清空分析结果，请确认后重试",
            },
            409,
          );
        }
        state.documents = state.documents.filter((document) => document.id !== "doc_demo_license");
        state.completed = false;
        state.job = null;
        return new Response(null, { status: 204 });
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });

    const sheet = await openDocsSheet(user);
    const docCard = within(sheet).getByTestId("document-doc_demo_license");
    await user.click(
      within(docCard).getByRole("button", {
        name: "删除文档 synthetic_business_license_example.pdf",
      }),
    );

    let modal = await screen.findByTestId("delete-document-dialog");
    expect(within(modal).getByText("删除文档？")).toBeInTheDocument();
    await user.click(within(modal).getByRole("button", { name: "确认删除" }));

    await waitFor(() => {
      expect(
        within(screen.getByTestId("delete-document-dialog")).getByText(
          "该文档已被分析结果引用",
        ),
      ).toBeInTheDocument();
    });
    modal = screen.getByTestId("delete-document-dialog");
    expect(
      within(modal).getByText(/清空本项目的全部分析结果/),
    ).toBeInTheDocument();
    expect(deleteCascadeFlags).toEqual([false]);

    await user.click(
      within(modal).getByRole("button", { name: "删除文档并清空分析结果" }),
    );
    await waitFor(() => {
      expect(screen.queryByTestId("delete-document-dialog")).not.toBeInTheDocument();
    });
    expect(deleteCascadeFlags).toEqual([false, true]);
    expect(within(sheet).queryByTestId("document-doc_demo_license")).not.toBeInTheDocument();
    expect(within(sheet).getByTestId("document-doc_demo_tender")).toBeInTheDocument();

    await user.click(within(sheet).getByRole("button", { name: "关闭" }));
    expect(await screen.findByText(/从上传文档开始/)).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_001")).not.toBeInTheDocument();
    expect(screen.getAllByText("尚未开始分析").length).toBeGreaterThan(0);
  });

  it("待办状态更新调用真实 PATCH 接口并持久化到界面，失败时保留原状态", async () => {
    const state = makeState();
    const patchRequests: Array<{ path: string; body: unknown }> = [];
    let failNext = false;
    state.onRequest = (method, path, init) => {
      if (method === "PATCH" && path.startsWith("/projects/proj_1/tasks/")) {
        const payload = JSON.parse(String(init?.body)) as { status: Task["status"] };
        patchRequests.push({ path, body: payload });
        if (failNext) {
          return jsonResponse({ code: "task_update_failed", message: "数据库写入失败" }, 500);
        }
        const taskId = path.split("/").pop()!;
        const updated: Task = {
          ...state.bundle.tasks.find((task) => task.id === taskId)!,
          status: payload.status,
        };
        state.bundle.tasks = state.bundle.tasks.map((task) =>
          task.id === updated.id ? updated : task,
        );
        return jsonResponse(updated);
      }
      return null;
    };
    fetchMock.mockImplementation(createRouter(state));
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId="proj_1" demoMode={false} pollIntervalMs={60000} />);
    await screen.findByRole("heading", { level: 1, name: "真实 API 测试项目" });

    await user.click(screen.getByRole("tab", { name: /待办/ }));
    const card = screen.getByTestId("task-card-task_001");
    const select = within(card).getByRole("combobox", { name: /任务状态：/ });
    expect(select).toHaveTextContent("待处理");
    await user.click(select);
    await user.click(await screen.findByRole("option", { name: "进行中" }));

    expect(select).toHaveTextContent("进行中");
    expect(patchRequests).toHaveLength(1);
    expect(patchRequests[0]).toEqual({
      path: "/projects/proj_1/tasks/task_001",
      body: { status: "in_progress" },
    });

    failNext = true;
    await user.click(select);
    await user.click(await screen.findByRole("option", { name: "已完成" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "更新失败：数据库写入失败",
    );
    expect(select).toHaveTextContent("进行中");
  });
});

describe("项目工作台 Demo Mode 隔离", () => {
  it("显式 demo 模式使用演示示例且零网络请求、只读且不显示上传/分析操作", async () => {
    const user = userEvent.setup();
    render(<ProjectWorkbench projectId={demoProjectId} demoMode pollIntervalMs={60000} />);

    expect(fetchMock).not.toHaveBeenCalled();
    expect(
      await screen.findByRole("heading", { level: 1, name: demoAnalysisBundle.project.name }),
    ).toBeInTheDocument();
    expect(screen.getByRole("note", { name: "Fixture 演示模式边界" })).toBeInTheDocument();
    expect(screen.queryByLabelText("选择招标 PDF")).not.toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();

    const sheet = await openDocsSheet(user);
    expect(within(sheet).queryByLabelText("选择招标 PDF")).not.toBeInTheDocument();
    expect(within(sheet).getByText(/演示模式为只读/)).toBeInTheDocument();
    expect(within(sheet).queryByRole("button", { name: "启动分析" })).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("演示模式下未知项目 ID 显示错误而不是猜测或请求后端", async () => {
    render(<ProjectWorkbench projectId="unknown" demoMode />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("fixture_project_unknown");
    expect(screen.queryByText(demoAnalysisBundle.project.name)).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
