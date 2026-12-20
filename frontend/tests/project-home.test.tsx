import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProjectHome } from "@/components/ProjectHome";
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

describe("项目列表与创建（真实 API 模式）", () => {
  it("展示加载状态并从真实 API 渲染项目列表", async () => {
    let resolveFetch!: (response: Response) => void;
    fetchMock.mockReturnValueOnce(
      new Promise<Response>((resolve) => {
        resolveFetch = resolve;
      }),
    );

    render(<ProjectHome demoMode={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("正在加载项目列表…");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/api/v1/projects");

    await act(async () => {
      resolveFetch(jsonResponse([project]));
    });

    expect(await screen.findByRole("heading", { name: project.name })).toBeInTheDocument();
    expect(screen.getByText("T-2025-001")).toBeInTheDocument();
    expect(screen.getByText("真实 API 项目")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: /进入工作台/ });
    expect(links[0]).toHaveAttribute("href", "/projects/proj_1");
    expect(screen.queryByRole("note", { name: "Fixture 演示模式边界" })).not.toBeInTheDocument();
  });

  it("后端失败时展示安全错误与重试入口，不自动切换 Fixture", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ code: "service_unavailable", message: "后端暂不可用，请稍后重试" }, 503),
    );
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("service_unavailable");
    expect(alert).toHaveTextContent("后端暂不可用，请稍后重试");
    expect(screen.queryByText(demoAnalysisBundle.project.name)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("note", { name: "Fixture 演示模式边界" }),
    ).not.toBeInTheDocument();

    fetchMock.mockResolvedValueOnce(jsonResponse([project]));
    await user.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByRole("heading", { name: project.name })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("创建项目提交 POST /projects 并展示进入工作台入口", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);
    expect(await screen.findByText("还没有项目。请使用下方表单创建第一个项目。")).toBeInTheDocument();

    await user.type(screen.getByLabelText("项目名称"), project.name);
    await user.type(screen.getByLabelText("项目编号（可选）"), project.project_code);
    await user.type(screen.getByLabelText("采购单位（可选）"), project.purchaser);
    await user.type(screen.getByLabelText("项目描述（可选）"), project.description);

    fetchMock.mockResolvedValueOnce(jsonResponse(project, 201));
    await user.click(screen.getByRole("button", { name: "创建项目" }));

    expect(await screen.findByText(new RegExp(`已创建项目：${project.name}`))).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("http://localhost:8000/api/v1/projects");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({
      name: project.name,
      project_code: project.project_code,
      purchaser: project.purchaser,
      description: project.description,
    });
    const createdLink = screen.getByRole("link", { name: /进入项目工作台/ });
    expect(createdLink).toHaveAttribute("href", "/projects/proj_1");
  });

  it("创建失败显示安全错误，不伪造成功项目", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);
    await screen.findByText("还没有项目。请使用下方表单创建第一个项目。");

    await user.type(screen.getByLabelText("项目名称"), project.name);
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ code: "duplicate_project", message: "项目名称已存在" }, 409),
    );
    await user.click(screen.getByRole("button", { name: "创建项目" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("duplicate_project");
    expect(alert).toHaveTextContent("项目名称已存在");
    expect(screen.queryByText(/已创建项目/)).not.toBeInTheDocument();
  });

  it("空项目名称在前端校验失败，不发送创建请求", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    const user = userEvent.setup();
    render(<ProjectHome demoMode={false} />);
    await screen.findByText("还没有项目。请使用下方表单创建第一个项目。");

    await user.click(screen.getByRole("button", { name: "创建项目" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("validation_error");
    expect(alert).toHaveTextContent("请填写项目名称");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("Demo Mode 隔离", () => {
  it("只有显式 NEXT_PUBLIC_DEMO_MODE=true 才显示契约示例且零网络请求", async () => {
    vi.stubEnv("NEXT_PUBLIC_DEMO_MODE", "true");
    render(<ProjectHome />);

    expect(fetchMock).not.toHaveBeenCalled();
    expect(await screen.findByRole("note", { name: "Fixture 演示模式边界" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: demoAnalysisBundle.project.name }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /进入工作台/ })).toHaveAttribute(
      "href",
      `/projects/${demoProjectId}`,
    );
    expect(screen.queryByLabelText("项目名称")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("未设置或为 false 时默认请求后端，不读取 fixture", async () => {
    vi.stubEnv("NEXT_PUBLIC_DEMO_MODE", "false");
    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    render(<ProjectHome />);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("还没有项目。请使用下方表单创建第一个项目。")).toBeInTheDocument();
    expect(screen.queryByText(demoAnalysisBundle.project.name)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("note", { name: "Fixture 演示模式边界" }),
    ).not.toBeInTheDocument();
  });
});
