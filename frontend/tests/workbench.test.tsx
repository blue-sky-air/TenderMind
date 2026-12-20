import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Workbench } from "@/components/Workbench";
import { contractFixture as demoAnalysisBundle, fixtureBundle } from "./helpers";

function renderWorkbench() {
  return {
    user: userEvent.setup(),
    ...render(<Workbench bundle={fixtureBundle} mode="demo" />),
  };
}

const fetchSpy = vi.fn();

beforeEach(() => {
  fetchSpy.mockReset();
  vi.stubGlobal("fetch", fetchSpy);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TenderMind Phase 1 证据工作台（Fixture 演示模式）", () => {
  it("展示项目摘要、Fixture 边界、文件、数据来源与 Provider 标识、4 条要求与 MinerU 署名", () => {
    renderWorkbench();

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "某市政务云安全运维服务采购项目（合成演示）",
    );
    const banner = screen.getByRole("note", { name: "Fixture 演示模式边界" });
    expect(banner).toHaveTextContent(/Fixture 演示模式，未执行真实 AI 分析/);
    expect(banner).toHaveTextContent(/NEXT_PUBLIC_DEMO_MODE=true/);

    expect(screen.getByTitle("synthetic_tender_contract_example.pdf")).toBeInTheDocument();
    expect(screen.getByTitle("synthetic_business_license_example.pdf")).toBeInTheDocument();
    expect(screen.getByTitle("synthetic_iso27001_expired_example.pdf")).toBeInTheDocument();
    expect(screen.getByTitle("synthetic_project_performance_example.pdf")).toBeInTheDocument();

    expect(screen.getAllByText("合成演示数据").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/contract_example_fixture/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/synthetic_fixture/).length).toBeGreaterThan(0);
    expect(screen.getByText("Fixture 示例")).toBeInTheDocument();
    expect(screen.getAllByText("禁止外发").length).toBeGreaterThan(0);
    expect(screen.getByText(/数据来自 P1-00 共享契约示例/)).toBeInTheDocument();

    for (const requirement of demoAnalysisBundle.requirements) {
      expect(screen.getByTestId(`req-row-${requirement.id}`)).toBeInTheDocument();
    }

    const mineru = screen.getByRole("region", { name: "MinerU 使用署名" });
    expect(within(mineru).getByText(/LicenseRef-MinerU-Open-Source-License/)).toBeInTheDocument();
    expect(within(mineru).getByRole("link", { name: "MinerU" })).toHaveAttribute(
      "href",
      "https://github.com/opendatalab/MinerU",
    );
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("支持按类别、匹配状态与风险等级组合筛选，并可清除筛选", async () => {
    const { user } = renderWorkbench();

    const categoryGroup = screen.getByRole("group", { name: "按要求类别筛选" });
    const statusGroup = screen.getByRole("group", { name: "按匹配状态筛选" });
    const riskGroup = screen.getByRole("group", { name: "按风险等级筛选" });

    await user.click(within(categoryGroup).getByRole("button", { name: "资格要求3" }));
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_004")).not.toBeInTheDocument();
    expect(screen.getByText("3 / 4")).toBeInTheDocument();

    await user.click(within(categoryGroup).getByRole("button", { name: "全部4" }));
    await user.click(within(statusGroup).getByRole("button", { name: "材料缺失1" }));
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_001")).not.toBeInTheDocument();
    expect(screen.getByText("1 / 4")).toBeInTheDocument();

    await user.click(within(riskGroup).getByRole("button", { name: "高风险3" }));
    expect(screen.getByTestId("req-row-req_003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-req_002")).not.toBeInTheDocument();

    await user.click(within(statusGroup).getByRole("button", { name: "已匹配1" }));
    expect(screen.queryByTestId("req-row-req_002")).not.toBeInTheDocument();
    expect(screen.getByText("没有同时符合当前筛选条件的要求")).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "清除筛选" })[0]);
    expect(screen.getByText("4 / 4")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_001")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-req_004")).toBeInTheDocument();
  });

  it("点击不同矩阵行打开各自独立的证据详情，展示原文、文件名、物理页码、block 与规则", async () => {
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
    expect(within(dialog).getByText(/contract_example_v1/)).toBeInTheDocument();
    expect(within(dialog).getAllByText("已过期").length).toBeGreaterThan(0);
    expect(within(dialog).queryByText("已匹配")).not.toBeInTheDocument();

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

  it("从风险与待办条目点击可追溯到对应要求与证据", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("risk-risk_001"));
    let dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "ISO27001 信息安全管理体系认证" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");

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

  it("Contract Stub / Mock 与真实 Provider 元数据不会混淆，并明确标注数据来源", () => {
    const bundle = fixtureBundle;
    const stubBundle = {
      ...bundle,
      matches: bundle.matches.map((match) => ({
        ...match,
        provider: "contract_stub",
        model: "stub_model",
      })),
    };
    render(<Workbench bundle={stubBundle} mode="api" />);

    expect(screen.getAllByText("Contract Stub").length).toBeGreaterThan(0);
    expect(screen.queryByText("Provider 结果")).not.toBeInTheDocument();
    expect(screen.getAllByText("合成演示数据").length).toBeGreaterThan(0);
    expect(screen.queryByText(/Fixture 演示模式/)).not.toBeInTheDocument();
  });

  it("Fixture 演示模式人工复核仅改本地状态，明确标注不持久化，并可恢复未复核", async () => {
    const { user } = renderWorkbench();

    expect(screen.getByText("1 / 4 已确认")).toBeInTheDocument();
    expect(within(screen.getByTestId("req-row-req_003")).getByText("未复核")).toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-req_003"));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/仅更新当前页面本地状态，不持久化/)).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("复核备注"), "已核实，需补交 ISO45001 证书");
    await user.click(within(dialog).getByRole("button", { name: "确认通过" }));
    expect(
      within(dialog).getByText(/Fixture 演示模式：复核状态仅更新本地状态，不持久化/),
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
