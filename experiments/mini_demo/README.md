# TenderMind EXP-05：核心价值链路 Mini Demo

> **合成演示数据，未执行真实 AI 分析。** 本项目、采购单位、投标企业、证书编号、金额、人员与日期均为明显虚构的合成数据，页面直接读取静态 fixture，未调用模型、解析器或 OCR。

这是一个可运行、可点击的交互原型，用来验证 TenderMind 的核心表达是否清楚：**用户能看到招标要求、匹配材料、风险以及对应的原始证据。**

- 默认分支：`explore/mini-demo`
- 任务文档：[../../docs/archive/exploration/05_MINI_DEMO.md](../../docs/archive/exploration/05_MINI_DEMO.md)
- 演示脚本：[DEMO_SCRIPT.md](DEMO_SCRIPT.md)
- 交付说明：[DELIVERY.md](DELIVERY.md)
- 合成数据说明：[fixtures/README.md](fixtures/README.md)

## 功能范围（P0）

- **项目摘要**：项目名称、采购单位、投标主体、投标截止时间、最高限价、演示文件列表和分析概况。
- **符合性矩阵**：8 条要求，展示类别、要求摘要、材料摘要、六类匹配状态、风险等级和人工复核状态。
- **筛选**：支持按匹配状态、风险等级筛选，支持组合筛选和清除筛选。
- **证据详情抽屉**：点击任意矩阵行或右侧待办打开；同时展示要求原文与材料原文、文件名、物理页码、匹配解释、规则结果、关联待办与人工复核按钮。
- **风险与待办**：6 条静态待办，把过期、缺失、金额冲突、负偏离与经验不足映射为后续动作，并可跳回对应证据。
- **可访问性与视觉区分**：状态、风险、复核均同时使用图标/符号与文字，不只依赖颜色；矩阵行支持 `Enter` / `空格` 打开，抽屉支持 `Esc` 关闭。

## 快速开始

环境要求：Node.js `>= 20.9.0`（实测 `v24.22.3`）、npm（实测 `11.19.1`）。

```bash
cd experiments/mini_demo
npm ci
npm run dev
```

默认访问 <http://localhost:3000>。如需指定端口：

```bash
npm run dev -- -p 3100
```

生产构建与启动：

```bash
npm run build
npm run start
```

其他检查：

```bash
npm run typecheck   # TypeScript 类型检查
npm test            # Vitest：fixture 契约 + 交互测试，共 14 个测试
```

## 合成演示场景

| 要求 | 场景 | 匹配状态 | 风险 | 证据定位 |
|---|---|---|---|---|
| REQ-001 | ITSS 二级证书有效 | `matched` | 低 | ITSS 证书物理第 1 页 |
| REQ-002 | ISO 27001 证书已过期 | `expired` | 高 | ISO 27001 证书物理第 1 页 |
| REQ-003 | 2025 年度财务审计报告未在材料集中找到 | `missing` | 高 | 无材料证据，明确标注“缺失不等于企业实际不合格” |
| REQ-004 | 合同金额 ¥3.20M 与验收结算 ¥2.98M 冲突，且仅见 1 项业绩 | `mismatch` | 高 | 合同第 1 页 + 验收结算单第 1 页 |
| REQ-005 | P1 故障承诺 30 分钟响应，负偏离 15 分钟要求 | `mismatch` | 高 | 服务响应承诺函第 2 页 |
| REQ-006 | PMP 有效，但履历仅证明 3 年 7 个月经验 | `partially_matched` | 中 | PMP 证书第 1 页 + 履历第 2 页 |
| REQ-007 | 数据不出境书面承诺覆盖要求 | `matched` | 低 | 数据不出境承诺函第 1 页 |
| REQ-008 | 开标一览表金额字迹模糊，无法判定是否超限 | `pending_review` | 中 | 开标一览表扫描件第 1 页（合成演示场景） |

六类匹配状态均有覆盖；正常匹配、材料缺失、证书过期、信息冲突四类核心场景互相区分。所有状态和风险直接来自 `fixtures/demo-data.json`，前端不做随机生成，也没有定时器或虚假分析进度。

## 数据与 Mock 边界

- `provider: "fixture"`、`analysis_mode: "fixture_static"`；界面顶部、项目摘要和抽屉中均有合成演示标注。
- fixture 为人工整理的文本证据，**没有 bbox 坐标，也没有假 PDF 页面截图**；界面只展示文件名、物理页码与原文，不伪造定位框或 PDF 视觉能力。
- 人工复核按钮仅切换当前页面本地状态，界面明确标注“本地原型，不持久化”，刷新后恢复 fixture 初始值。
- 未实现真实登录、权限、数据库、文件上传解析、模型调用、后台任务和报告导出。

## 目录结构

```text
experiments/mini_demo/
├── README.md
├── DELIVERY.md
├── DEMO_SCRIPT.md
├── fixtures/
│   ├── README.md
│   └── demo-data.json              # 合成演示 fixture（唯一数据源）
├── screenshots/                    # 实际运行截图（Chromium headless 生成）
│   ├── desktop-workbench.png
│   ├── desktop-workbench-full.png
│   ├── desktop-evidence-drawer.png
│   ├── desktop-evidence-drawer-full.png
│   └── mobile-workbench.png
├── src/
│   ├── app/                        # Next.js App Router 页面与全局样式
│   ├── components/                 # 工作台、证据抽屉、徽标组件
│   └── lib/                        # 类型、标签映射与 fixture 读取
├── tests/                          # fixture 契约测试 + 工作台交互测试
├── package.json / package-lock.json
├── next.config.ts / postcss.config.mjs / vitest.config.mts / tsconfig.json
└── .gitignore
```

## 截图

- 工作台首屏：[screenshots/desktop-workbench.png](screenshots/desktop-workbench.png)
- 工作台全页：[screenshots/desktop-workbench-full.png](screenshots/desktop-workbench-full.png)
- 冲突场景证据抽屉：[screenshots/desktop-evidence-drawer.png](screenshots/desktop-evidence-drawer.png)
- 证据抽屉完整内容：[screenshots/desktop-evidence-drawer-full.png](screenshots/desktop-evidence-drawer-full.png)
- 移动端 390px 视口：[screenshots/mobile-workbench.png](screenshots/mobile-workbench.png)
