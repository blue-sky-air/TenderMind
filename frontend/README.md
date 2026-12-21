# TenderMind Phase 1 前端（P1-04）

Next.js / React / TypeScript 前端，位于仓库 `frontend/`。它通过真实后端 API（`/api/v1`）完成 Phase 1 业务闭环，同时保留一个只能显式开启的独立 Fixture 演示模式。

## 功能范围

- 项目列表、创建项目和进入项目工作台（`/`、`/projects/[projectId]`）。
- 招标文件 / 企业材料分区上传：真实 multipart 上传，提交 `data_origin`、`external_processing_allowed`、`external_processing_note`、`document_role`、`material_type`，展示真实 `parse_status`。不显示虚假上传进度。
- 启动分析、轮询真实 `AnalysisJob` 状态与步骤完成时间；失败时展示安全 `error_code` / `error_message` 和“重试分析”入口。不显示虚假百分比，失败不会回退到 Mock。
- 符合性矩阵：按类别、匹配状态、风险等级组合筛选；每行独立证据。
- 证据抽屉：要求原文、材料原文、文件名、文档 ID、物理页码、`block_ids`、`quality_flags`、bbox 状态、匹配解释、Provider 元数据、规则结果、风险/待办和人工复核。
- 风险与待办列表；`missing` 始终表述为“当前材料中未找到证据”，不表述为企业实际不合格。
- 人工复核：真实模式调用 `POST /matches/{match_id}/review` 并以后端返回结果更新界面，刷新后保留；仅 Fixture 演示模式使用本地状态并明确标注不持久化。
- 数据来源与 Provider 标识：区分合成 / 公开真实 / 用户上传，以及 Fixture 示例 / Contract Stub / Mock / 真实 Provider 结果。
- 页脚包含 MinerU 使用署名与许可说明。
- 不实现 PDF Viewer、文本高亮、bbox 叠加或报告导出（Phase 2）。

## 环境与安装

要求 Node.js `>=20.9.0`（本任务实测 Node `v24.22.3`、npm `11.19.1`）。

```bash
cd frontend
npm ci
cp .env.example .env.local   # 可选；不提交 .env.local
```

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | 真实后端 API 基础地址 |
| `NEXT_PUBLIC_DEMO_MODE` | `false`（未设置） | 只有显式 `true` 才启用只读 P1-00 契约示例 Fixture；默认请求后端且失败时不切换 Fixture |

`NEXT_PUBLIC_*` 在 `next build` 时写入客户端产物，切换模式后需要重新构建。

## 运行与验证

```bash
# 开发（真实 API 模式；需先启动后端，CORS 默认允许 http://localhost:3000）
npm run dev

# Fixture 演示模式（显式开启，不请求后端）
NEXT_PUBLIC_DEMO_MODE=true npm run dev

# 检查
npm test
npm run typecheck
npm run build

# 生产启动
npm run start -- -p 3000
```

默认模式下，浏览器打开 `/` 会请求 `GET /projects`；打开 `/projects/{id}` 会并行请求项目详情、文档、当前分析任务、要求、匹配、风险与待办。后端不可用时显示 `network_error` 等安全错误与重试按钮，不会渲染 Fixture。

## 真实 API 与 Fixture 模式边界

### 真实 API 模式（默认）

- 请求 `NEXT_PUBLIC_API_BASE_URL` 下的 `/api/v1` 接口：项目 CRUD、文档上传/列表、创建/查询分析任务、要求/匹配/风险/待办列表、人工复核。
- 上传使用 `multipart/form-data`，字段：`file`、`data_origin`、`external_processing_allowed`（`"true"`/`"false"`）、`external_processing_note`（可选）、`document_role`（`tender` / `enterprise_material`）、`material_type`（企业材料必填）。
- `GET /analysis` 返回 404 视为“尚无分析任务”（`null`）；`requirements/matches/risks/tasks` 的 404 视为空列表（兼容分析尚未开始的实现）。其他错误均显示错误，不吞掉。
- `POST /analysis` 返回 `AnalysisJob`；若返回 409，前端刷新当前任务状态并展示提示。
- 人工复核提交 `MatchReviewRequest`（`review_status`、`review_note`），使用返回的 `MatchResult` 更新界面。
- 匹配筛选（类别/状态/风险）在前端对已加载结果执行，不依赖后端筛选参数。
- P1-00 API 列表没有 `provider_runs` 查询端点，因此真实 API 模式从匹配结果的 `provider`/`model`/`prompt_version`/`provider_run_id` 展示 Provider 标识；Fixture 模式额外展示契约示例中的 `provider_runs`。
- 默认模式不会读取 Fixture 数据；Fixture JSON 通过动态 import 仅在 `NEXT_PUBLIC_DEMO_MODE=true` 时加载。

### Fixture 演示模式（显式 `NEXT_PUBLIC_DEMO_MODE=true`）

- 数据来自 `src/fixtures/complete_analysis.json`，它是仓库 `contracts/examples/complete_analysis.json` 的逐字节等价副本（`tests/fixture.test.ts` 断言一致）。
- 页面显著标注“Fixture 演示模式，未执行真实 AI 分析”；上传和分析操作只读；人工复核仅改本地状态，刷新恢复初始值。
- 不发起任何后端请求，不把 Fixture 标记为真实模型结果（Provider 显示“Fixture 示例”，数据来源显示“合成演示数据”）。

## 测试

```bash
npm test        # 5 个测试文件，39 个测试
```

- `tests/fixture.test.ts`：与 P1-00 契约示例一致、旧字段未混入、引用闭合、证据与状态一致性、合成边界。
- `tests/api.test.ts`：REST 路径、JSON/multipart 请求体、404 语义、错误映射、网络失败安全信息。
- `tests/workbench.test.tsx`：Fixture 工作台交互、组合筛选、独立证据抽屉、缺失语义、规则失败不显示已匹配、键盘打开/关闭、本地复核、Provider/Stub 标识、MinerU 署名。
- `tests/project-home.test.tsx`：项目列表加载/失败/重试、创建项目、Demo Mode 隔离与零请求。
- `tests/project-workbench.test.tsx`：真实 API 加载/失败、分区上传与外发说明校验、真实任务状态轮询、失败与重试、人工复核成功/失败持久化、Demo Mode 隔离。

## 目录

```text
frontend/
├── src/
│   ├── app/                    # App Router 页面、图标与全局样式
│   ├── components/             # ProjectHome / ProjectWorkbench / Workbench / 抽屉 / 上传 / 分析 / 徽标 / Shell
│   ├── fixtures/               # P1-00 契约示例副本（仅 Demo Mode 懒加载）
│   └── lib/                    # 共享契约类型、API 客户端、标签、视图模型、Demo 加载器
├── tests/                      # Vitest + Testing Library 测试
├── .env.example
├── package.json / package-lock.json
└── README.md
```

## 与后端集成注意事项

1. 确认上传 multipart 字段名与上述一致（`file` 等）；如 P1-03 使用不同字段名，只需调整 `src/lib/api.ts::uploadDocument`。
2. 后端 `CORS_ORIGINS` 需包含前端来源（根 `.env.example` 默认 `http://localhost:3000`）。
3. 前端假定 `POST /projects` 返回 `Project`，`POST /projects/{id}/documents` 返回 `Document`，`POST /projects/{id}/analysis` 返回 `AnalysisJob`，`POST /matches/{id}/review` 返回更新后的 `MatchResult`，错误响应符合 `ErrorResponse`。
4. 若后端将“尚无分析任务”实现为 200 + `null` 而非 404，`getAnalysis` 也能接受 `null`；若 `requirements` 等在分析前返回其他错误码，需要后端对齐或在集成时调整。
5. 根 `docker-compose.yml` 已提供 `frontend` 服务；`NEXT_PUBLIC_API_BASE_URL` 与 `NEXT_PUBLIC_DEMO_MODE` 作为构建参数传入，修改后需重新执行 `docker compose build frontend`。

## MinerU 署名

文档解析可选使用 [MinerU](https://github.com/opendatalab/MinerU)（OpenDataLab 开源项目，`LicenseRef-MinerU-Open-Source-License`，Apache-2.0 及附加条款）。按其附加条款，向第三方提供在线服务时须在产品界面或公开文档显著位置标明使用了 MinerU；前端页脚保留该署名与链接。本前端不包含 MinerU SDK 或本地模型权重，仅在文档显式允许外部处理后由后端调用远程解析服务。
