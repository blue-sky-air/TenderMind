import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProjectReport } from "@/components/ProjectReport";
import { contractFixture as demoAnalysisBundle } from "./helpers";

const demoProjectId = demoAnalysisBundle.project.id;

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
  vi.restoreAllMocks();
});

function makeApiBundle() {
  const bundle = JSON.parse(JSON.stringify(demoAnalysisBundle));
  bundle.project = { ...bundle.project, id: "proj_1", name: "真实报告测试项目" };
  bundle.analysis_job = { ...bundle.analysis_job, project_id: "proj_1" };
  bundle.documents = bundle.documents.map((document: { project_id: string }) => ({
    ...document,
    project_id: "proj_1",
  }));
  bundle.requirements = bundle.requirements.map((requirement: { project_id: string }) => ({
    ...requirement,
    project_id: "proj_1",
  }));
  bundle.matches = bundle.matches.map((match: { provider: string }) => ({
    ...match,
    provider: "openai_compatible",
  }));
  bundle.risks = bundle.risks.map(
    (risk: { id: string; project_id: string; severity: string }) => ({
      ...risk,
      project_id: "proj_1",
      status: risk.id === "risk_001" ? "dismissed" : "open",
      status_note: risk.id === "risk_001" ? "经核实无需处理" : null,
      status_updated_at: risk.id === "risk_001" ? "2025-08-28T12:00:00Z" : null,
    }),
  );
  bundle.tasks = bundle.tasks.map((task: { project_id: string }) => ({
    ...task,
    project_id: "proj_1",
  }));
  return bundle;
}

function createRouter(bundle: ReturnType<typeof makeApiBundle>, options: { failOnce?: boolean } = {}) {
  let fail = Boolean(options.failOnce);
  return async (input: RequestInfo | URL): Promise<Response> => {
    const url = new URL(String(input));
    const path = url.pathname.replace(/^\/api\/v1/, "");
    if (path === "/projects/proj_1") {
      if (fail) {
        fail = false;
        return jsonResponse({ code: "service_unavailable", message: "报告数据暂不可用" }, 503);
      }
      return jsonResponse({ project: bundle.project, documents: bundle.documents });
    }
    if (path === "/projects/proj_1/analysis") return jsonResponse(bundle.analysis_job);
    if (path === "/projects/proj_1/requirements") return jsonResponse(bundle.requirements);
    if (path === "/projects/proj_1/matches") return jsonResponse(bundle.matches);
    if (path === "/projects/proj_1/risks") return jsonResponse(bundle.risks);
    if (path === "/projects/proj_1/tasks") return jsonResponse(bundle.tasks);
    return jsonResponse({ code: "not_found", message: "not found" }, 404);
  };
}

describe("初评报告中心", () => {
  it("演示模式零网络请求渲染 9 段式报告，支持返回工作台与浏览器打印导出", async () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => undefined);
    const user = userEvent.setup();
    render(<ProjectReport projectId={demoProjectId} demoMode />);

    expect(fetchMock).not.toHaveBeenCalled();
    expect(
      await screen.findByRole("heading", { level: 1, name: demoAnalysisBundle.project.name }),
    ).toBeInTheDocument();
    expect(screen.getByRole("note", { name: "Fixture 演示模式边界" })).toBeInTheDocument();
    expect(screen.getByText("TenderMind 初评报告")).toBeInTheDocument();
    expect(screen.getByText(/AI 辅助生成 · 需人工复核/)).toBeInTheDocument();

    const expectedSections = [
      "overview",
      "requirements-summary",
      "qualification",
      "technical-business",
      "match-overview",
      "risks",
      "missing-materials",
      "tasks",
      "evidence-index",
    ];
    for (const id of expectedSections) {
      expect(screen.getByTestId(`report-section-${id}`)).toBeInTheDocument();
    }
    expect(screen.getByRole("heading", { level: 2, name: "项目概览" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "招标要求摘要" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "资格条件分析" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "技术 / 商务要求分析" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "材料匹配总览" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "风险清单" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "缺失 / 待补材料清单" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "待办建议" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "证据索引" })).toBeInTheDocument();

    const risksSection = screen.getByTestId("report-section-risks");
    expect(within(risksSection).getByText("证书已过期")).toBeInTheDocument();
    expect(within(risksSection).getAllByText("待处理").length).toBeGreaterThan(0);
    const evidenceSection = screen.getByTestId("report-section-evidence-index");
    expect(
      within(evidenceSection).getAllByText("synthetic_tender_contract_example.pdf").length,
    ).toBeGreaterThan(0);
    expect(within(evidenceSection).getAllByText("物理第 1 页").length).toBeGreaterThan(0);
    expect(within(evidenceSection).getAllByText("招标要求来源").length).toBeGreaterThan(0);
    expect(within(evidenceSection).getAllByText("匹配证据").length).toBeGreaterThan(0);

    expect(screen.getByRole("link", { name: /返回工作台/ })).toHaveAttribute(
      "href",
      `/projects/${demoProjectId}`,
    );
    await user.click(screen.getByRole("button", { name: /打印 \/ 导出 PDF/ }));
    expect(printSpy).toHaveBeenCalledTimes(1);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("API 模式渲染真实数据，忽略的风险计入已忽略并在概览统计中排除", async () => {
    const bundle = makeApiBundle();
    fetchMock.mockImplementation(createRouter(bundle));
    render(<ProjectReport projectId="proj_1" demoMode={false} />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "真实报告测试项目" }),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(6);
    expect(screen.queryByRole("note", { name: "Fixture 演示模式边界" })).not.toBeInTheDocument();

    const overview = screen.getByTestId("report-section-overview");
    expect(within(overview).getByText("高风险要求").parentElement).toHaveTextContent("2");
    const risksSection = screen.getByTestId("report-section-risks");
    expect(within(risksSection).getByText("已忽略")).toBeInTheDocument();
    expect(within(risksSection).getByText(/经核实无需处理/)).toBeInTheDocument();
    expect(within(risksSection).getAllByText("待处理").length).toBeGreaterThan(0);
  });

  it("加载失败展示安全错误与重试入口", async () => {
    const bundle = makeApiBundle();
    fetchMock.mockImplementation(createRouter(bundle, { failOnce: true }));
    const user = userEvent.setup();
    render(<ProjectReport projectId="proj_1" demoMode={false} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("service_unavailable");
    expect(alert).toHaveTextContent("报告数据暂不可用");
    await user.click(screen.getByRole("button", { name: "重试" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "真实报告测试项目" }),
    ).toBeInTheDocument();
  });

  it("演示模式下未知项目 ID 显示错误且不请求后端", async () => {
    render(<ProjectReport projectId="unknown" demoMode />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("fixture_project_unknown");
    await waitFor(() => expect(fetchMock).not.toHaveBeenCalled());
  });
});
