# EXP-05 核心价值链路 Mini Demo 交付说明

日期：2026-12-20

## 1. 任务与结论

完成了 TenderMind 核心价值链路的可运行交互原型：一个单页工作台，串联“项目摘要 → 符合性矩阵 → 证据详情抽屉 → 风险与待办 → 人工复核本地状态”。

关键结论：

1. **核心表达可以用一个轻量 Next.js 单页闭环验证。** 8 条要求覆盖正常匹配、材料缺失、证书过期、信息冲突、响应负偏离、部分匹配和待人工复核；每条要求点击后都有各自独立的原文、文件名、物理页码、规则结果和解释，没有共用说明。
2. **“要求 → 证据 → 规则 → 风险/待办”的可追溯表达成立。** 证据抽屉同时展示要求原文与材料原文，并通过 `document_id + page_number + source_text` 定位；右侧 6 条待办可直接跳回对应要求与证据，缺失场景明确写出“不等于企业实际不具备资格”。
3. **当前仍只是交互与视觉验证。** 所有数据来自人工编写的静态合成 fixture，未执行真实解析、OCR、模型调用或规则引擎；没有 bbox、PDF Viewer、持久化或后台任务。下一步必须先由协调者确定真实化路径和共享证据 Schema，再决定接入 EXP-03/04 输出。

## 2. 变更清单

全部改动位于独占目录 `experiments/mini_demo/`（当前在独立 worktree `/home/blue/code/TenderMind-mini-demo`，分支 `explore/mini-demo`），未修改根目录 README、根级依赖、根级 `.gitignore`、Docker、CI、`docs/exploration/` 或其他任务目录。

### 代码与工程配置

- `src/app/layout.tsx`、`src/app/page.tsx`、`src/app/globals.css`：Next.js App Router 入口、页面元信息与深色主题样式（Tailwind CSS v4）。
- `src/components/Workbench.tsx`：核心工作台（项目摘要、文件列表、概况卡片、矩阵、组合筛选、风险与待办、本地复核状态管理）。
- `src/components/EvidenceDrawer.tsx`：证据详情抽屉（要求原文、材料证据、规则判断、匹配解释、关联待办、人工复核；支持 Esc 关闭、焦点管理与滚动锁定）。
- `src/components/EvidenceSourceCard.tsx`：单条证据卡片（文件名、物理页码、印刷页码对照、原文摘录、合成标记与 bbox 边界提示）。
- `src/components/badges.tsx`：匹配状态、风险等级、复核状态、规则结果徽标（符号 + 文字，不只依赖颜色）。
- `src/lib/types.ts`：fixture 与界面使用的 TypeScript 类型。
- `src/lib/labels.ts`：六类匹配状态、风险、复核与规则结果的中文标签和样式映射。
- `src/lib/data.ts`：静态 import `fixtures/demo-data.json` 与辅助查找函数。
- `next.config.ts`、`postcss.config.mjs`、`vitest.config.mts`、`tsconfig.json`、`package.json`、`package-lock.json`、`next-env.d.ts`、`.gitignore`。

### 数据（合成 fixture）

- `fixtures/demo-data.json`：唯一数据源，包含 1 个虚构项目、9 份合成文件元数据（1 招标 + 8 企业材料）、8 条要求、6 条待办。
- `fixtures/README.md`：fixture 字段契约、场景覆盖与合成边界说明。

### 测试

- `tests/setup.ts`：Testing Library / jest-dom 初始化。
- `tests/fixture.test.ts`：6 个 fixture 契约测试（合成标记、ID 唯一性、六类状态与四类场景、物理页码与连续 `source_text`、缺失语义、风险与待办映射）。
- `tests/workbench.test.tsx`：8 个交互测试（摘要与文件列表、组合筛选与清除、不同行打开独立抽屉、缺失空证据提示、冲突双证据、待办跳转、本地复核可恢复、键盘 Enter 打开）。

### 文档与生成物

- `README.md`：项目说明、启动方式、场景速览、边界与目录。
- `DEMO_SCRIPT.md`：2–3 分钟业务讲解与操作路径。
- `DELIVERY.md`：本文件。
- `screenshots/`：实际运行截图（Chromium headless）：
  - `desktop-workbench.png`（首屏 1440×1200）
  - `desktop-workbench-full.png`（全页 1440×2237）
  - `desktop-evidence-drawer.png`（REQ-004 冲突抽屉 1440×1200）
  - `desktop-evidence-drawer-full.png`（REQ-004 抽屉完整内容，2200 高视口）
  - `mobile-workbench.png`（390×844 视口）

## 3. 运行/复现方法

### 环境版本（实测）

- Node.js `v24.22.3`（`package.json` 要求 `>=20.9.0`）
- npm `11.19.1`
- Next.js `16.5.3`（React `19.3.1`、React DOM `19.3.1`）
- TypeScript `7.1.2`
- Tailwind CSS `4.3.5` + `@tailwindcss/postcss` `4.3.5`
- Vitest `5.1.2` + jsdom `31.3.0` + Testing Library `16.3.3`
- 浏览器验证：系统 Chromium（headless，无新增浏览器依赖）

### 安装与启动

```bash
cd experiments/mini_demo
npm ci
npm run dev          # 默认 http://localhost:3000
# 或指定端口：npm run dev -- -p 3100
```

### 生产构建与启动

```bash
npm run build
npm run start        # 默认 http://localhost:3000；可用 -- -p 3100
```

### 检查与测试

```bash
npm run typecheck    # tsc --noEmit
npm test             # vitest run，共 2 个测试文件、14 个测试
```

### 输入与预期输出

- 输入：`fixtures/demo-data.json`（无需其他任务目录、API Key、网络服务或环境变量）。
- 预期输出：浏览器打开工作台，可见 8 条要求的符合性矩阵；筛选可用；点击任意矩阵行或待办打开对应证据抽屉；人工复核按钮只改变当前页面状态并在刷新后恢复。
- `npm test` 预期输出：`Test Files  2 passed (2)`、`Tests  14 passed (14)`。
- `npm run build` 预期输出：静态生成 `/` 路由成功，无 TypeScript 错误。

## 4. 实际验证记录

验证日期：2026-12-20。以下均为实际执行的命令与结果。

### 干净依赖安装与最终检查

```bash
npm ci
# 结果：added 128 packages, audited 135 packages, found 0 vulnerabilities

npm test
# 结果：Test Files 2 passed (2)，Tests 14 passed (14)，约 1.0s

npm run typecheck
# 结果：tsc --noEmit 无错误退出

npm run build
# 结果：Next.js 16.5.3 (Turbopack) 编译成功，生成静态页面 / 与 /_not-found
```

### 生产运行与浏览器实测

- 运行 `npm run start -- -p 3100 -H 127.0.0.1`，`curl` 获取首页 HTML 成功（约 71 KB）。
- 使用系统 Chromium headless + DevTools Protocol 实测：
  - 桌面 1440×1200 首屏与全页截图成功；全页内容高度 2237px。
  - 点击 `REQ-004` 行后证据抽屉正常打开并截图，包含两份冲突证据、三条规则结果、匹配解释、关联待办与人工复核区。
  - 移动端 390×844 视口检查：`innerWidth=390`、`document.documentElement.scrollWidth=390`、`body.scrollWidth=390`，页面无横向溢出（矩阵表格在容器内部横向滚动）。
  - 浏览器控制台：`console messages: none`，无运行时异常。
- 截图路径见 `screenshots/`，文档中已引用。

### 失败与修正记录（如实记录）

1. 首次 `npm run typecheck` 失败：`vitest.config.ts` 中的 `esbuild.jsx` 选项不被当前 Vite 8 / Vitest 5 配置类型接受。修正：移除 `esbuild` 配置，改用 `oxc.jsx.runtime = "automatic"`，并将配置改为 `vitest.config.mts` 以消除 ESM/CJS 警告。
2. 首次 `npm test` 有 2 个断言失败（测试本身问题，产品行为正常）：
   - 筛选按钮的无障碍名称不包含已 `aria-hidden` 的符号，测试按 `/^∅\s*材料缺失/` 查找失败；改为按实际名称 `"材料缺失1"` 等查找。
   - 冲突场景中金额文本在证据原文与规则详情中多处出现，`getByText` 命中多个元素；改为断言唯一的两段证据原文子串。
   - 修正后 14 个测试全部通过。
3. 未发现构建或浏览器运行失败项。尚未做 Firefox/Safari 或完整 WCAG 人工审计。

## 5. 数据与依赖来源

- **数据来源**：无外部数据 URL、无第三方样本。`fixtures/demo-data.json` 全部为本次任务人工编写的合成数据，所有主体、证书编号、金额、人员与日期均明显标注“虚构/合成演示”。未使用 EXP-01 种子数据，不依赖 EXP-03/04 输出。
- **第三方代码**：未复制任何第三方仓库代码；仅通过 npm 安装运行与测试依赖，版本锁定在 `package-lock.json`。
- **主要依赖及许可证（按各自包声明，未做正式法务审查）**：
  - `next@16.5.3`、`react@19.3.1`、`react-dom@19.3.1`：MIT
  - `tailwindcss@4.3.5`、`@tailwindcss/postcss@4.3.5`：MIT
  - `typescript@7.1.2`：Apache-2.0
  - `vitest@5.1.2`、`jsdom@31.3.0`、`@testing-library/react@16.3.3`、`@testing-library/jest-dom@8.0.0`、`@testing-library/user-event@14.6.15`、`@types/*`：MIT
- 浏览器截图使用环境已有 Chromium，可执行文件未纳入仓库。

## 6. Mock 与真实边界

### 真实执行的部分

- Next.js 生产构建与静态页面渲染。
- React 本地交互：组合筛选、矩阵行点击与键盘打开、证据抽屉、Esc 关闭与焦点返回、风险待办跳转、人工复核本地状态切换与恢复初始。
- 响应式布局与符号/文字双重状态表达。
- 14 个自动化测试与 Chromium headless 运行截图。

### Fixture / Mock / 未执行的部分

- 项目、企业、证书、合同、人员、金额、日期、状态、风险、规则结果、匹配解释、待办全部来自人工编写的静态 fixture。
- 元信息标记 `provider: "fixture"`、`analysis_mode: "fixture_static"`；页面顶部和摘要显式标注“合成演示数据，未执行真实 AI 分析”。
- 未调用任何模型、PDF 解析器、OCR 或规则引擎；没有后台任务、定时器或虚假处理进度。
- 无 bbox 坐标、无 PDF Viewer、无页面截图；界面只展示文件名、物理页码与原文，不伪造定位能力。
- 人工复核仅改变当前页面的 React state，界面标注“本地原型，不持久化”，刷新页面恢复 fixture 初始值。
- 未实现真实登录、权限、多租户、数据库、文件存储、上传解析、报告导出。

## 7. 已知问题与风险

- 矩阵表格在窄屏下需要容器内横向滚动（`min-w-[840px]`）；页面整体无横向溢出，但移动端表格阅读体验仍可优化。
- 矩阵行使用带 `tabIndex` 和键盘处理的 `<tr>` 模拟交互行，已支持 Enter/空格与焦点样式，但不是原生按钮语义；后续若正式化建议重新评估可访问性结构。
- 右侧风险面板在桌面端 `sticky` 且不单独内部滚动；视口高度很小时需要随页面滚动查看。
- 中文字体依赖系统字体栈（Noto Sans SC / PingFang SC / Microsoft YaHei），未打包 Web Font，不同系统字形会有差异。
- 未做大范围浏览器兼容验证（仅 Chromium headless 截图）；未做完整 WCAG 审计。
- Next.js 16 构建时强制将 `tsconfig.json` 的 `jsx` 更新为 `react-jsx`，该变更已保留并提交，与本项目构建/测试兼容。
- `npm ci` 时审计为 0 漏洞，仅代表安装时点；依赖版本为当前 registry 最新解析结果，后续需通过 lockfile 固定。
- 本原型的数据契约是探索阶段样例，`source_text` 为人工编写而非真实解析产物；接入真实数据前不得把这些 fixture 文本当作可溯源原文。

## 8. 集成建议

- **可复用数据契约**：`fixtures/demo-data.json` 与 `src/lib/types.ts` 已遵循共享约定的 `document_id`、`page_number`（1 起始物理页码）、`source_text`，并额外保留可选的 `printed_page_number`。`matching_status` 沿用六类状态；`missing` 文案已明确不等于企业实际不具备资格。
- **可复用界面入口**：`<Workbench data={demoData} />` 是目前唯一数据入口；`EvidenceDrawer` 的 `onSetReview` / `onResetReview` 可替换为后续持久化接口，`RiskBadge` / `StatusBadge` 等可继续复用。
- **真实化路径建议**：先由协调者确认 EXP-03/04 输出字段，再增加一层 adapter 将真实结果转换为本 fixture schema；接入时务必同步移除或条件化页面中当前硬编码的“合成演示数据 / 未执行真实分析”横幅与文件“合成”标记，避免真实数据被错误标注或合成数据被误认为真实。
- **Schema 待统一之处**：EXP-03 是否提供 bbox（需说明坐标原点与单位）及 OCR 置信度；EXP-04 的要求/证据/规则/风险字段命名是否与本 fixture 一致；任务字段是否为双方共用。如需要，可在下一轮联调任务中把 `bbox?: { ... }`、`provider: "mock" | "real"` 作为可选扩展加入类型。
- **不兼容/当前限制**：当前直接静态 import JSON，不能表达动态分析状态或真实进度；如果下一轮要求只读 Mock API，需要把 `src/app/page.tsx` 的数据读取改为服务端 fetch/route handler，并补充加载/错误态，但不应添加虚假进度。
- **测试复用**：`tests/fixture.test.ts` 可作为 fixture/真实输出契约测试基线，`tests/workbench.test.tsx` 可作为交互回归基线。

## 9. 需要协调者决定的问题

1. **真实化路径选择**：Mini Demo 下一步是继续作为静态演示、改为只读 Mock API，还是以适配层接入 EXP-03/04 的样例输出？这将决定是否保留当前静态 import 和本地复核实现。
2. **共享 Schema 冻结**：是否把本 fixture 的 `requirement_source` / `evidence[]` / `rules[]` / `tasks[]` 字段作为 EXP-03、EXP-04、EXP-05 的共同联调契约，并明确 bbox 可选扩展、坐标原点/单位与 `provider` 取值规范。
3. **能力优先级**：下一轮是否优先补 PDF 页码高亮/bbox 定位与人工复核持久化，还是先把真实证据文本接入并保持本地复核为演示行为。

## 10. Git 信息

- 基线 commit：`70f26b315381568181b4514b950b01c6aed510d0`（`docs: add parallel exploration tasks`）
- 工作区：独立 worktree `/home/blue/code/TenderMind-mini-demo`
- 分支：`explore/mini-demo`
- 建议提交信息：`explore(mini-demo): build synthetic core value chain prototype`
- 最终 commit hash：本交付提交的 hash（见协调者交付回报；可在该目录执行 `git log -1 --format=%H` 查看，`DELIVERY.md` 与全部交付物位于同一提交）
- 按约定只做本地 commit，未 push、未 merge/rebase main、未创建 PR。
- 本地忽略且未提交的文件：`node_modules/`、`.next/`、`tsconfig.tsbuildinfo` 等；`next-env.d.ts` 作为 Next.js 工程类型声明随仓库提交。
