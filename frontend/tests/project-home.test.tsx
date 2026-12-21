import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProjectHome } from "@/components/ProjectHome";
import type { DashboardSummary } from "@/lib/types";
import { contractFixture as demoAnalysisBundle } from "./helpers";

const routerPush = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: routerPush }),
}));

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
  routerPush.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const project = {
  id: "proj_1",
  name: "某市政务云运维服务采购项目",
  project_code: "T-2025-001",
  purchaser: "某市大数据局",
  description: "真实 API 项目",
  created_at: "2025-08-28T08:40:00Z",
  updated_at: "2025-08-28T09:00:06Z",
};

const otherProject = {
  id: "proj_2",
  name: "某区数据治理平台项目",
  project_code: "T-2025-002",
  purchaser: "某区政数局",
  description: "另一个真实 API 项目",
  created_at: "2025-08-20T08:40:00Z",
  updated_at: "2025-08-21T09:00:06Z",
};

const summary: DashboardSummary = {
  project_count: 1,
  analyzed_project_count: 1,
  pending_review_count: 2,
  high_risk_count: 3,
};

function createRouter(handlers: {
  projects?: () => Response | Promise<Response>;
  summary?: () => Response | Promise<Response>;
  create?: (init?: RequestInit) => Response | Promise<Response>;
}) {
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = String(input);
    const method = init?.method ?? "GET";
    if (method === "GET" && url.endsWith("/dashboard/summary")) {
      return handlers.summary ? handlers.summary() : jsonResponse(summary);
    }
    if (method === "GET" && url.endsWith("/projects")) {
      return handlers.projects ? handlers.projects() : jsonResponse([project]);
    }
    if (method === "POST" && url.endsWith("/projects")) {
      return handlers.create
        ? handlers.create(init)
        : jsonResponse({ code: "not_found", message: "未模拟创建接口" }, 404);
    }
    return jsonResponse({ code: "not_found", message: `未模拟接口 ${method} ${url}` }, 404);
  };
}

describe("项目总览与创建（真实 API 模式）", () => {
  it("展示加载状态，并行请求项目列表与聚合统计并渲染 Dashboard", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      await gate;
      if (url.endsWith("/dashboard/summary")) return jsonResponse(summary);
      return jsonResponse([project]);
    });

    render(<ProjectHome demoMode={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("正在加载项目列表…");
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls).toContain("http://localhost:8000/api/v1/projects");
    expect(urls).toContain("http://localhost:8000/api/v1/dashboard/summary");

    await act(async () => {
      release();
    });

    expect(
      await screen.findByRole("heading", { name: project.name }),
    ).toBeInTheDocument();
    expect(screen.getByText("T-2025-001")).toBeInTheDocument();
    expect(screen.getByText("真实 API 项目")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-projects")).getByText("1")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-analyzed")).getByText("1")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-pending")).getByText("2")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-risk")).getByText("3")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: /进入工作台/ });
    expect(links[0]).toHaveAttribute("href", "/projects/proj_1");
    expect(screen.queryByRole("note", { name: "Fixture 演示模式边界" })).not.toBeInTheDocument();
  });

  it("后端失败时展示安全错误与重试入口，不自动切换演示数据", async () => {
    let fail = true;
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/projects") && fail) {
        return jsonResponse({ code: "service_unavailable", message: "后端暂不可用，请稍后重试" }, 503);
      }
      if (url.endsWith("/dashboard/summary")) return jsonResponse(summary);
      return jsonResponse([project]);
    });
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("service_unavailable");
    expect(alert).toHaveTextContent("后端暂不可用，请稍后重试");
    expect(screen.queryByText(demoAnalysisBundle.project.name)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("note", { name: "Fixture 演示模式边界" }),
    ).not.toBeInTheDocument();

    fail = false;
    await user.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByRole("heading", { name: project.name })).toBeInTheDocument();
  });

  it("支持搜索项目与按名称排序，空结果可清空搜索", async () => {
    fetchMock.mockImplementation(
      createRouter({ projects: () => jsonResponse([project, otherProject]) }),
    );
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);
    await screen.findByRole("heading", { name: project.name });
    expect(screen.getByRole("heading", { name: otherProject.name })).toBeInTheDocument();
    expect(screen.getByText("2 / 2")).toBeInTheDocument();

    const search = screen.getByLabelText("搜索项目");
    await user.type(search, "数据治理");
    expect(screen.getByRole("heading", { name: otherProject.name })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: project.name })).not.toBeInTheDocument();
    expect(screen.getByText("1 / 2")).toBeInTheDocument();

    await user.clear(search);
    await user.type(search, "不存在的项目");
    expect(screen.getByText("没有匹配的项目")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "清空搜索" }));
    expect(screen.getByRole("heading", { name: project.name })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: otherProject.name })).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "排序方式" }));
    await user.click(await screen.findByRole("option", { name: "按名称排序" }));
    const headings = screen.getAllByRole("heading", { level: 3 });
    expect(headings.map((heading) => heading.textContent)).toEqual([
      otherProject.name,
      project.name,
    ]);
  });

  it("创建项目使用弹层表单，提交 POST /projects 成功后直接进入工作台", async () => {
    fetchMock.mockImplementation(
      createRouter({
        projects: () => jsonResponse([]),
        summary: () =>
          jsonResponse({
            project_count: 0,
            analyzed_project_count: 0,
            pending_review_count: 0,
            high_risk_count: 0,
          }),
        create: () => jsonResponse(project, 201),
      }),
    );
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);
    expect(await screen.findByText("还没有项目")).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "新建项目" })[0]);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("新建项目")).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("项目名称"), project.name);
    await user.type(within(dialog).getByLabelText("项目编号（可选）"), project.project_code);
    await user.type(within(dialog).getByLabelText("采购单位（可选）"), project.purchaser);
    await user.type(within(dialog).getByLabelText("项目描述（可选）"), project.description);
    await user.click(within(dialog).getByRole("button", { name: "创建项目" }));

    expect(routerPush).toHaveBeenCalledWith("/projects/proj_1");
    const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(postCall).toBeDefined();
    const [postUrl, postInit] = postCall!;
    expect(postUrl).toBe("http://localhost:8000/api/v1/projects");
    expect(JSON.parse(postInit.body as string)).toEqual({
      name: project.name,
      project_code: project.project_code,
      purchaser: project.purchaser,
      description: project.description,
    });
  });

  it("创建失败显示安全错误且不跳转，空项目名称在前端校验失败", async () => {
    const create = vi.fn((init?: RequestInit) => {
      const payload = JSON.parse(String(init?.body)) as { name: string };
      if (payload.name === "") return jsonResponse({ code: "unexpected", message: "x" }, 400);
      return jsonResponse({ code: "duplicate_project", message: "项目名称已存在" }, 409);
    });
    fetchMock.mockImplementation(
      createRouter({
        projects: () => jsonResponse([]),
        summary: () =>
          jsonResponse({
            project_count: 0,
            analyzed_project_count: 0,
            pending_review_count: 0,
            high_risk_count: 0,
          }),
        create,
      }),
    );
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);
    await screen.findByText("还没有项目");
    await user.click(screen.getAllByRole("button", { name: "新建项目" })[0]);
    const dialog = await screen.findByRole("dialog");

    await user.click(within(dialog).getByRole("button", { name: "创建项目" }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent("validation_error");
    expect(within(dialog).getByRole("alert")).toHaveTextContent("请填写项目名称");
    expect(create).not.toHaveBeenCalled();

    await user.type(within(dialog).getByLabelText("项目名称"), project.name);
    await user.click(within(dialog).getByRole("button", { name: "创建项目" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("duplicate_project");
    expect(within(dialog).getByRole("alert")).toHaveTextContent("项目名称已存在");
    expect(routerPush).not.toHaveBeenCalled();
    expect(create).toHaveBeenCalledTimes(1);
  });
});

describe("Demo Mode 隔离", () => {
  it("只有显式 NEXT_PUBLIC_DEMO_MODE=true 才展示演示项目与本地统计且零网络请求", async () => {
    vi.stubEnv("NEXT_PUBLIC_DEMO_MODE", "true");
    render(<ProjectHome />);

    expect(fetchMock).not.toHaveBeenCalled();
    expect(await screen.findByRole("note", { name: "Fixture 演示模式边界" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: demoAnalysisBundle.project.name }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "进入工作台" })).toHaveAttribute(
      "href",
      `/projects/${demoProjectId}`,
    );
    expect(screen.queryByRole("button", { name: "新建项目" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("项目名称")).not.toBeInTheDocument();
    expect(within(screen.getByTestId("stat-projects")).getByText("1")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("未设置或为 false 时默认请求后端，不读取演示数据", async () => {
    vi.stubEnv("NEXT_PUBLIC_DEMO_MODE", "false");
    fetchMock.mockImplementation(
      createRouter({
        projects: () => jsonResponse([]),
        summary: () =>
          jsonResponse({
            project_count: 0,
            analyzed_project_count: 0,
            pending_review_count: 0,
            high_risk_count: 0,
          }),
      }),
    );
    render(<ProjectHome />);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(await screen.findByText("还没有项目")).toBeInTheDocument();
    expect(screen.queryByText(demoAnalysisBundle.project.name)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("note", { name: "Fixture 演示模式边界" }),
    ).not.toBeInTheDocument();
  });
});
