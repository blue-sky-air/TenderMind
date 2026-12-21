import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Workbench } from "@/components/Workbench";
import type { BundleData } from "@/lib/types";
import { contractFixture as demoAnalysisBundle, fixtureBundle } from "./helpers";

function renderWorkbench(bundle: BundleData = fixtureBundle, mode: "api" | "demo" = "demo") {
  return {
    user: userEvent.setup(),
    ...render(<Workbench bundle={bundle} mode={mode} />),
  };
}

const fetchSpy = vi.fn();

beforeEach(() => {
  fetchSpy.mockReset();
  vi.stubGlobal("fetch", fetchSpy);
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TenderMind 证据工作台（Fixture 演示模式）", () => {
  it("展示项目头部、演示边界、统计、矩阵与 MinerU 署名；文档与分析位于侧滑面板", async () => {
    const { user } = renderWorkbench();

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "某市政务云安全运维服务采购项目（合成演示）",
    );
    const banner = screen.getByRole("note", { name: "Fixture 演示模式边界" });
    expect(banner).toHaveTextContent(/Fixture 演示模式，未执行真实 AI 分析/);
    expect(banner).toHaveTextContent(/NEXT_PUBLIC_DEMO_MODE=true/);

    expect(screen.getAllByText("合成演示数据").length).toBeGreaterThan(0);

    for (const requirement of demoAnalysisBundle.requirements) {
      expect(screen.getByTestId(`req-row-${requirement.id}`)).toBeInTheDocument();
    }
    expect(screen.getByText("4 / 4")).toBeInTheDocument();
    expect(screen.getByText("1 / 4 已确认")).toBeInTheDocument();

    const mineru = screen.getByRole("region", { name: "MinerU 使用署名" });
    expect(within(mineru).getByText(/LicenseRef-MinerU-Open-Source-License/)).toBeInTheDocument();
    expect(within(mineru).getByRole("link", { name: "MinerU" })).toHaveAttribute(
      "href",
      "https://github.com/opendatalab/MinerU",
    );

    // 文档、上传与分析操作收进“文档与分析”侧滑面板，默认不渲染。
    expect(screen.queryByTitle("synthetic_tender_contract_example.pdf")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /文档与分析/ }));
    const sheet = screen.getByRole("dialog");
    expect(within(sheet).getByText("项目信息")).toBeInTheDocument();
    expect(within(sheet).getByTitle("synthetic_tender_contract_example.pdf")).toBeInTheDocument();
    expect(within(sheet).getByTitle("synthetic_business_license_example.pdf")).toBeInTheDocument();
    expect(within(sheet).getByTitle("synthetic_iso27001_expired_example.pdf")).toBeInTheDocument();
    expect(
      within(sheet).getByTitle("synthetic_project_performance_example.pdf"),
    ).toBeInTheDocument();
    expect(within(sheet).getAllByText("禁止外发").length).toBeGreaterThan(0);
    expect(within(sheet).queryByLabelText("选择招标 PDF")).not.toBeInTheDocument();
    expect(within(sheet).getByText("示例数据")).toBeInTheDocument();
    expect(within(sheet).getAllByTitle(/contract_example_fixture/).length).toBeGreaterThan(0);
    expect(within(sheet).getAllByText(/synthetic_fixture/).length).toBeGreaterThan(0);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("支持按类别、匹配状态与风险等级组合筛选，并可清除筛选", async () => {
    const { user } = renderWorkbench();

    const categoryGroup = screen.getByRole("group", { name: "按要求类别筛选" });
    const statusGroup = screen.getByRole("group", { name: "按匹配状态筛选" });
    const riskGroup = screen.getByRole("group", { name: "按风险等级筛选" });

    await user.click(within(categoryGroup).getByRole("button", { name: /资格要求/ }));
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_004")).not.toBeInTheDocument();
    expect(screen.getByText("3 / 4")).toBeInTheDocument();

    await user.click(within(categoryGroup).getByRole("button", { name: /^全部/ }));
    await user.click(within(statusGroup).getByRole("button", { name: /材料缺失/ }));
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_001")).not.toBeInTheDocument();
    expect(screen.getByText("1 / 4")).toBeInTheDocument();

    await user.click(within(riskGroup).getByRole("button", { name: /高风险/ }));
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_002")).not.toBeInTheDocument();

    await user.click(within(statusGroup).getByRole("button", { name: /已匹配/ }));
    expect(screen.queryByTestId("req-row-req_002")).not.toBeInTheDocument();
    expect(screen.getByText("没有同时符合当前筛选条件的要求")).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "清除筛选" })[0]);
    expect(screen.getByText("4 / 4")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_004")).toBeInTheDocument();
  });

  it("矩阵支持关键词搜索、快捷视图、排序并将状态同步到 URL", async () => {
    const { user } = renderWorkbench();
    const search = screen.getByLabelText("搜索要求或证据");

    await user.type(search, "ISO45001");
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_001")).not.toBeInTheDocument();
    expect(screen.getByText("1 / 4")).toBeInTheDocument();
    expect(window.location.search).toContain("q=ISO45001");

    await user.clear(search);
    await user.type(search, "有效期至2025年6月30日");
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_002")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "清除筛选" }));
    expect(screen.getByText("4 / 4")).toBeInTheDocument();
    expect(window.location.search).toBe("");

    const quickGroup = screen.getByRole("group", { name: "快捷视图" });
    await user.click(within(quickGroup).getByRole("button", { name: /待人工复核/ }));
    expect(screen.queryByTestId("req-row-req_002")).not.toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_004")).toBeInTheDocument();
    expect(window.location.search).toContain("review=unreviewed");

    await user.click(within(quickGroup).getByRole("button", { name: /高 \/ 严重风险/ }));
    expect(window.location.search).toContain("focus=high_risk");
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    await user.click(within(quickGroup).getByRole("button", { name: /高 \/ 严重风险/ }));

    await user.click(screen.getByRole("combobox", { name: "排序方式" }));
    await user.click(await screen.findByRole("option", { name: "按匹配状态" }));
    const orderedRows = screen.getAllByTestId(/^req-row-/);
    expect(orderedRows.map((row) => row.getAttribute("data-testid"))).toEqual([
      "req-row-req_002",
      "req-row-req_003",
      "req-row-req_004",
      "req-row-req_001",
    ]);
    expect(window.location.search).toContain("sort=status");
  });

  it("矩阵支持分页与每页条数切换，并可从 URL 恢复筛选和选中的要求", async () => {
    const requirements = Array.from({ length: 25 }, (_, index) => ({
      ...fixtureBundle.requirements[1],
      id: `req_bulk_${index + 1}`,
      name: `批量要求 ${index + 1}`,
    }));
    const matches = requirements.map((requirement, index) => ({
      ...fixtureBundle.matches[1],
      id: `match_bulk_${index + 1}`,
      requirement_id: requirement.id,
    }));
    const bulkBundle: BundleData = {
      ...fixtureBundle,
      requirements,
      matches,
      risks: [],
      tasks: [],
    };
    const bulkRender = renderWorkbench(bulkBundle);
    const { user } = bulkRender;
    expect(screen.getByTestId("req-row-req_bulk_1")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_bulk_21")).not.toBeInTheDocument();
    expect(screen.getByText("第 1 / 2 页")).toBeInTheDocument();
    expect(screen.getByText(/显示 1–20 条 · 共 25 条/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "下一页" }));
    expect(await screen.findByTestId("req-row-req_bulk_21")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_bulk_1")).not.toBeInTheDocument();
    expect(screen.getByText("第 2 / 2 页")).toBeInTheDocument();
    expect(window.location.search).toContain("page=2");

    await user.click(screen.getByRole("combobox", { name: "每页条数" }));
    await user.click(await screen.findByRole("option", { name: "50 条/页" }));
    expect(screen.getByTestId("req-row-req_bulk_1")).toBeInTheDocument();
    expect(screen.getByText("第 1 / 1 页")).toBeInTheDocument();
    expect(window.location.search).not.toContain("page=");

    // 复位后从 URL 直接恢复筛选与选中要求。
    bulkRender.unmount();
    window.history.replaceState(null, "", "/projects/p1?q=ISO27001&req=req_001");
    const { user: user2 } = renderWorkbench();
    expect(screen.getAllByTestId(/^req-row-/)).toHaveLength(1);
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "ISO27001 信息安全管理体系认证" }),
    ).toBeInTheDocument();
    await user2.keyboard("{Escape}");
    expect(window.location.search).toBe("?q=ISO27001");
  });

  it("点击不同矩阵行打开各自独立的证据详情，展示原文、文件名、物理页码、技术详情与规则", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("req-row-req_001"));
    let dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "ISO27001 信息安全管理体系认证" }),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("synthetic_tender_contract_example.pdf")).toBeInTheDocument();
    expect(within(dialog).getAllByText("物理第 1 页").length).toBeGreaterThan(0);
    expect(within(dialog).getAllByText("印刷页码 1").length).toBeGreaterThan(0);
    expect(within(dialog).getAllByText("block_0001_0002").length).toBeGreaterThan(0);
    expect(within(dialog).getByText("synthetic_iso27001_expired_example.pdf")).toBeInTheDocument();
    expect(within(dialog).getByText("有效期至2025年6月30日")).toBeInTheDocument();
    expect(
      within(dialog).getByText("证书有效期至2025-06-30，早于基准日期2025-08-28。"),
    ).toBeInTheDocument();
    expect(within(dialog).getAllByText(/contract_example_v1/).length).toBeGreaterThan(0);
    expect(within(dialog).getByText("证书有效期校验")).toBeInTheDocument();
    expect(within(dialog).getAllByText("已过期").length).toBeGreaterThan(0);
    expect(within(dialog).queryByText("已匹配")).not.toBeInTheDocument();
    expect(within(dialog).getByRole("navigation", { name: "证据详情导航" })).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "关闭证据详情" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-req_002"));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "营业执照副本" })).toBeInTheDocument();
    expect(
      within(dialog).getByText("synthetic_business_license_example.pdf"),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("名称：星澜智算科技（演示）有限公司")).toBeInTheDocument();
    expect(within(dialog).getAllByText("通过").length).toBeGreaterThan(0);
    expect(within(dialog).queryByText(/有效期至2025年6月30日/)).not.toBeInTheDocument();
  });

  it("缺失场景展示空证据提示，明确不把缺失表述为公司实际不合格", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("req-row-req_003"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("材料缺失边界说明")).toBeInTheDocument();
    expect(within(dialog).getByText(/不能表述为企业实际不具备资格/)).toBeInTheDocument();
    expect(within(dialog).getByText("当前材料集中未找到可引用原文")).toBeInTheDocument();
    expect(within(dialog).getByText("0 处")).toBeInTheDocument();
    expect(within(dialog).getByText(/当前上传的合成材料中未找到ISO45001认证证书/)).toBeInTheDocument();
    expect(
      within(dialog).queryByText("synthetic_iso27001_expired_example.pdf"),
    ).not.toBeInTheDocument();
    expect(within(dialog).getByText(/未找到证据不等于企业实际不具备资格/)).toBeInTheDocument();
  });

  it("不一致与过期场景展示失败规则结果，不会显示为已匹配", async () => {
    const { user } = renderWorkbench();

    const expiredRow = screen.getByTestId("req-row-req_001");
    expect(within(expiredRow).getByText("已过期")).toBeInTheDocument();
    expect(within(expiredRow).queryByText("已匹配")).not.toBeInTheDocument();

    const matchedRow = screen.getByTestId("req-row-req_002");
    expect(within(matchedRow).getByText("已匹配")).toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-req_004"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "类似政务云运维项目业绩" })).toBeInTheDocument();
    expect(within(dialog).getByText("合同签订日期：2021年11月20日")).toBeInTheDocument();
    expect(
      within(dialog).getByText("合同签订日期2021-11-20早于门槛日期2022-01-01。"),
    ).toBeInTheDocument();
    expect(within(dialog).getAllByText("不通过").length).toBeGreaterThan(0);
    expect(within(dialog).getByText("不一致")).toBeInTheDocument();
    expect(within(dialog).queryByText("已匹配")).not.toBeInTheDocument();
  });

  it("侧栏风险与待办分 Tab 展示，点击条目可追溯到对应要求与证据", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("risk-risk_001"));
    let dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "ISO27001 信息安全管理体系认证" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /待办/ }));
    await user.click(screen.getByTestId("task-task_001"));
    dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "ISO27001 信息安全管理体系认证" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");

    await user.click(screen.getByTestId("task-task_003"));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "类似政务云运维项目业绩" })).toBeInTheDocument();
    expect(within(dialog).getByText("补充符合时间要求的类似项目业绩")).toBeInTheDocument();
  });

  it("风险侧栏支持按处理状态筛选与确认/忽略/恢复，并联动矩阵风险列与高风险统计", async () => {
    const { user } = renderWorkbench();
    expect(screen.getByRole("link", { name: /查看报告/ })).toHaveAttribute(
      "href",
      "/projects/proj_demo_001/report",
    );

    expect(within(screen.getByTestId("stat-high-risk")).getByText("3")).toBeInTheDocument();
    let riskCard = screen.getByTestId("risk-card-risk_001");
    await user.click(within(riskCard).getByRole("button", { name: "确认风险" }));
    expect(within(riskCard).getByText("已确认")).toBeInTheDocument();
    expect(within(screen.getByTestId("req-row-req_001")).getByText("高风险")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-high-risk")).getByText("3")).toBeInTheDocument();

    await user.click(within(riskCard).getByRole("button", { name: "忽略" }));
    expect(within(riskCard).getByText("已忽略")).toBeInTheDocument();
    expect(within(screen.getByTestId("req-row-req_001")).getByText("无风险")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-high-risk")).getByText("2")).toBeInTheDocument();
    expect(
      within(screen.getByRole("group", { name: "快捷视图" })).getByRole("button", {
        name: /高 \/ 严重风险/,
      }),
    ).toHaveTextContent("2");

    const statusFilter = screen.getByRole("group", { name: "按风险处理状态筛选" });
    await user.click(within(statusFilter).getByRole("button", { name: /已忽略/ }));
    expect(screen.getByTestId("risk-card-risk_001")).toBeInTheDocument();
    expect(screen.queryByTestId("risk-card-risk_002")).not.toBeInTheDocument();
    await user.click(within(statusFilter).getByRole("button", { name: /已确认/ }));
    expect(screen.getByText("该处理状态下暂无风险记录。")).toBeInTheDocument();
    await user.click(within(statusFilter).getByRole("button", { name: /^全部/ }));

    riskCard = screen.getByTestId("risk-card-risk_001");
    await user.click(within(riskCard).getByRole("button", { name: "恢复待处理" }));
    expect(within(riskCard).getByText("待处理")).toBeInTheDocument();
    expect(within(screen.getByTestId("req-row-req_001")).getByText("高风险")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-high-risk")).getByText("3")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("证据抽屉内可为风险填写处理备注并忽略，矩阵与统计同步更新", async () => {
    const { user } = renderWorkbench();
    await user.click(screen.getByTestId("req-row-req_001"));
    const dialog = screen.getByRole("dialog");
    const riskItem = within(dialog).getByTestId("drawer-risk-risk_001");
    await user.type(
      within(riskItem).getByLabelText("风险处理备注（可选）"),
      "证书已过期，需尽快更换",
    );
    await user.click(within(riskItem).getByRole("button", { name: "忽略" }));
    await waitFor(() => {
      expect(within(dialog).getByTestId("drawer-risk-risk_001")).toHaveTextContent("已忽略");
    });
    expect(
      within(dialog).getByTestId("drawer-risk-risk_001"),
    ).toHaveTextContent("处理备注：证书已过期，需尽快更换");

    await user.keyboard("{Escape}");
    expect(within(screen.getByTestId("req-row-req_001")).getByText("无风险")).toBeInTheDocument();
    expect(within(screen.getByTestId("stat-high-risk")).getByText("2")).toBeInTheDocument();
  });

  it("演示模式下可直接切换待办状态并更新统计与完成度（仅本地状态）", async () => {
    const { user } = renderWorkbench();
    await user.click(screen.getByRole("tab", { name: /待办/ }));
    const card = screen.getByTestId("task-card-task_001");
    const select = within(card).getByRole("combobox", { name: /任务状态：/ });
    expect(select).toHaveTextContent("待处理");
    await user.click(select);
    await user.click(await screen.findByRole("option", { name: "已完成" }));
    expect(select).toHaveTextContent("已完成");
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("支持键盘 Enter 打开矩阵行、Esc 关闭并恢复焦点", async () => {
    renderWorkbench();

    const row = screen.getByTestId("req-row-req_004");
    row.focus();
    expect(row).toHaveFocus();
    fireEvent.keyDown(row, { key: "Enter" });
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "类似政务云运维项目业绩" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "关闭证据详情" })).toHaveFocus();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(row).toHaveFocus());
  });

  it("演示引擎 / 模拟数据与模型分析元数据不会混淆，并明确标注数据来源", async () => {
    const bundle = fixtureBundle;
    const stubBundle = {
      ...bundle,
      matches: bundle.matches.map((match) => ({
        ...match,
        provider: "contract_stub",
        model: "stub_model",
      })),
    };
    const { user } = renderWorkbench(stubBundle, "api");

    expect(screen.getAllByText("合成演示数据").length).toBeGreaterThan(0);
    expect(screen.queryByRole("note", { name: "Fixture 演示模式边界" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /文档与分析/ }));
    const sheet = screen.getByRole("dialog");
    expect(within(sheet).getAllByText("演示引擎").length).toBeGreaterThan(0);
    expect(within(sheet).getAllByText("stub_model").length).toBeGreaterThan(0);
    expect(within(sheet).queryByText("模型分析")).not.toBeInTheDocument();
    expect(within(sheet).queryByText("示例数据")).not.toBeInTheDocument();
  });

  it("演示模式人工复核仅改本地状态，明确标注不持久化，并可恢复未复核", async () => {
    const { user } = renderWorkbench();

    expect(screen.getByText("1 / 4 已确认")).toBeInTheDocument();
    expect(within(screen.getByTestId("req-row-req_003")).getByText("未复核")).toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-req_003"));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/仅更新当前页面本地状态，不持久化/)).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("复核备注"), "已核实，需补交 ISO45001 证书");
    await user.click(within(dialog).getByRole("button", { name: "确认通过" }));
    expect(
      await within(dialog).findByText(/演示模式：复核状态仅更新本地状态，不持久化/),
    ).toBeInTheDocument();
    expect(within(dialog).getAllByText("已确认").length).toBeGreaterThan(0);

    await user.keyboard("{Escape}");
    expect(within(screen.getByTestId("req-row-req_003")).getByText("已确认")).toBeInTheDocument();
    expect(screen.getByText("2 / 4 已确认")).toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-req_003"));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).getByLabelText("复核备注")).toHaveValue("已核实，需补交 ISO45001 证书");
    await user.click(within(dialog).getByRole("button", { name: "恢复未复核" }));
    expect(within(dialog).getAllByText("未复核").length).toBeGreaterThan(0);

    await user.keyboard("{Escape}");
    expect(within(screen.getByTestId("req-row-req_003")).getByText("未复核")).toBeInTheDocument();
    expect(screen.getByText("1 / 4 已确认")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
