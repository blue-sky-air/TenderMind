import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Workbench } from "@/components/Workbench";
import { demoData } from "@/lib/data";

function renderWorkbench() {
  return {
    user: userEvent.setup(),
    ...render(<Workbench data={demoData} />),
  };
}

describe("TenderMind Mini Demo 工作台", () => {
  it("展示项目摘要、合成边界、全部文件与 8 条要求", () => {
    renderWorkbench();

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "智慧政务云平台运维服务采购项目（合成演示）",
    );
    expect(screen.getByText(/合成演示数据，未执行真实 AI 分析/)).toBeInTheDocument();
    expect(screen.getByText("演示文件列表")).toBeInTheDocument();
    expect(screen.getByTitle("doc_demo_001_tender_招标文件_合成演示.pdf")).toBeInTheDocument();
    expect(screen.getByTitle("doc_demo_007_commitment_数据不出境承诺函_合成演示.pdf")).toBeInTheDocument();
    expect(screen.getByText(/未提供 2025 年度财务审计报告文件/)).toBeInTheDocument();

    for (const requirement of demoData.requirements) {
      expect(screen.getByTestId(`req-row-${requirement.id}`)).toBeInTheDocument();
    }
  });

  it("支持按匹配状态与风险等级组合筛选，并可清除筛选", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByRole("button", { name: "材料缺失1" }));
    expect(screen.getByTestId("req-row-REQ-003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-REQ-001")).not.toBeInTheDocument();
    expect(screen.getByText("1 / 8")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "高风险4" }));
    expect(screen.getByTestId("req-row-REQ-003")).toBeInTheDocument();
    expect(screen.queryByTestId("req-row-REQ-006")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "已匹配2" }));
    expect(screen.queryByTestId("req-row-REQ-001")).not.toBeInTheDocument();
    expect(screen.getByText("没有同时符合当前筛选条件的要求")).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "清除筛选" })[0]);
    expect(screen.getByText("8 / 8")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-REQ-001")).toBeInTheDocument();
    expect(screen.getByTestId("req-row-REQ-003")).toBeInTheDocument();
  });

  it("点击不同矩阵行打开各自独立的证据详情，包含文件名、物理页码与原文", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("req-row-REQ-001"));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "ITSS 运行维护能力二级及以上" })).toBeInTheDocument();
    expect(within(dialog).getByText("doc_demo_001_tender_招标文件_合成演示.pdf")).toBeInTheDocument();
    expect(within(dialog).getByText("物理第 3 页")).toBeInTheDocument();
    expect(within(dialog).getByText("印刷页码 2")).toBeInTheDocument();
    expect(within(dialog).getByText(/3\.1\.2 资格要求/)).toBeInTheDocument();
    expect(within(dialog).getByText("doc_demo_002_itss_运维能力证书_合成演示.pdf")).toBeInTheDocument();
    expect(within(dialog).getByText("物理第 1 页")).toBeInTheDocument();
    expect(within(dialog).getByText(/有效期至 2027 年 8 月 31 日/)).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "关闭证据详情" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-REQ-002"));
    dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "ISO 27001 认证在有效期内" })).toBeInTheDocument();
    expect(within(dialog).getByText("doc_demo_003_iso27001_信息安全认证_合成演示.pdf")).toBeInTheDocument();
    expect(within(dialog).getByText(/早于投标截止日 2027-01-15，已过期/)).toBeInTheDocument();
    expect(within(dialog).queryByText(/3\.1\.2 资格要求/)).not.toBeInTheDocument();
  });

  it("缺失场景展示空证据提示，明确不把缺失表述为确定不合格", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("req-row-REQ-003"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("材料缺失边界说明")).toBeInTheDocument();
    expect(within(dialog).getByText(/不能表述为企业实际不具备资格/)).toBeInTheDocument();
    expect(within(dialog).getByText("当前材料集中未找到可引用原文")).toBeInTheDocument();
    expect(within(dialog).getByText(/已检索 8 份企业材料/)).toBeInTheDocument();
    expect(within(dialog).getByText("0 处")).toBeInTheDocument();
    expect(within(dialog).queryByText("doc_demo_003_iso27001_信息安全认证_合成演示.pdf")).not.toBeInTheDocument();
  });

  it("冲突场景同时展示合同与验收两份证据及冲突规则结果", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("req-row-REQ-004"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("证据 1 / 2")).toBeInTheDocument();
    expect(within(dialog).getByText("证据 2 / 2")).toBeInTheDocument();
    expect(within(dialog).getByText(/合同金额人民币叁佰贰拾万元整（¥3,200,000\.00）/)).toBeInTheDocument();
    expect(within(dialog).getByText(/最终结算金额人民币贰佰玖拾捌万元整（¥2,980,000\.00）/)).toBeInTheDocument();
    expect(within(dialog).getByText(/相差 ¥220,000\.00，存在信息冲突/)).toBeInTheDocument();
    expect(within(dialog).getByText(/近三年类似业绩数量不少于 2 项/)).toBeInTheDocument();
  });

  it("从风险待办点击可追溯到对应要求证据", async () => {
    const { user } = renderWorkbench();

    await user.click(screen.getByTestId("task-TASK-003"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "近三年 ≥300 万元政务云运维业绩" })).toBeInTheDocument();
    expect(within(dialog).getByText(/核对合同与结算金额冲突并补充业绩/)).toBeInTheDocument();
  });

  it("人工复核只改本地状态，标注不持久化，并可恢复初始值", async () => {
    const { user } = renderWorkbench();

    expect(within(screen.getByTestId("req-row-REQ-002")).getByText("未复核")).toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-REQ-002"));
    let dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/本地原型，不持久化/)).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "确认通过" }));
    expect(within(dialog).getByText("已本地修改（未持久化）")).toBeInTheDocument();
    expect(within(dialog).getByText("已确认")).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(within(screen.getByTestId("req-row-REQ-002")).getByText("已确认")).toBeInTheDocument();
    expect(screen.getByText(/3 \/ 8 已确认/)).toBeInTheDocument();

    await user.click(screen.getByTestId("req-row-REQ-002"));
    dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "恢复初始" }));
    expect(within(dialog).getByText("未复核")).toBeInTheDocument();
    expect(within(dialog).queryByText("已本地修改（未持久化）")).not.toBeInTheDocument();
  });

  it("支持键盘 Enter 打开矩阵行证据", () => {
    renderWorkbench();

    fireEvent.keyDown(screen.getByTestId("req-row-REQ-006"), { key: "Enter" });
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "项目经理 PMP 与 5 年经验" })).toBeInTheDocument();
    expect(within(dialog).getByText(/合计 3 年 7 个月/)).toBeInTheDocument();
  });
});
