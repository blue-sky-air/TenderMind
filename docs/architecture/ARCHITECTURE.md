# TenderMind Phase 1 架构与共享契约

- 版本基线：P1-00（分支 `phase1/contracts`，基于 `b86c54c`）
- 适用范围：Phase 1 真实数据垂直闭环与可审查分析链路
- 本文只记录可执行决策、边界与接口，不重复产品愿景；共享契约的唯一可执行定义在 `backend/app/schemas/`，JSON Schema 在 `contracts/schemas/`，完整示例在 `contracts/examples/`。

## 1. 技术决策

| 领域 | 决策 | 执行边界 |
|---|---|---|
| 普通 PDF | `pdfplumber` 本地解析（P1-01） | 输出共享 `ParsedDocument`，保留物理页码、文本、行/表格 bbox 和 warning；bbox 统一 `top_left + normalized_1000` |
| 扫描件/复杂版面 | 远程 MinerU API（P1-01） | 不下载本地 MinerU 模型；调用前必须通过 `ensure_external_processing_allowed(document, target="mineru")` |
| LLM | OpenAI 兼容 Provider（P1-02） | `base_url` / `api_key` / `model` 由环境配置驱动，不在业务代码写死模型；调用前必须通过 `ensure_external_processing_allowed(document, target="llm")` |
| Embedding/RAG | 先材料类型过滤 + 结构化字段 + BM25（P1-02） | 不默认引入 pgvector；召回限定 `project_id` 与材料类型，LLM 只判断候选证据 |
| 规则 | Python 确定性规则（P1-02） | 日期、金额、企业名称、证书有效期不交给 LLM 最终裁定；规则失败必须反映到匹配状态与人工复核 |
| 工作流 | 显式状态机 + 数据库任务表 + 单 Worker（P1-03） | 不使用 LangGraph、多 Agent、RAGFlow、Celery、Redis |
| 后端 | Python 3.12 + FastAPI + Pydantic + SQLAlchemy + Alembic | 模块化单体；统一 API 前缀 `/api/v1` |
| 前端 | Next.js / React / TypeScript（P1-04） | 在仓库内形成 `frontend/`；`experiments/mini_demo/` 仅作为历史实验保留 |
| 存储 | PostgreSQL + 本地文件存储 | 上传文件在 `data/uploads/<project_id>/`，路径与业务结果关联；刷新页面后结果可恢复 |
| 许可 | 核心链路不依赖 PyMuPDF/AGPL；界面保留 MinerU 署名 | `backend/pyproject.toml`/`uv.lock` 不加入 PyMuPDF、Docling、MinerU SDK、LangGraph、RAGFlow、Celery、Redis |
| 数据外发 | 默认禁止，按文档显式授权 | 同时约束 MinerU 与 LLM；配置 API Key 不等于允许上传内容 |

## 2. 工程结构与所有权

```text
backend/
├── app/
│   ├── api/                 # P1-03
│   ├── core/                # P1-00：config.py / policy.py；其他任务只新增独立文件
│   ├── schemas/             # P1-00：全部共享 Pydantic 契约
│   ├── ports.py             # P1-00：解析/分析服务接口
│   ├── models/              # P1-03
│   ├── db/                  # P1-03
│   ├── repositories/        # P1-03
│   ├── services/projects/   # P1-03
│   ├── services/parsing/    # P1-01
│   ├── services/analysis/   # P1-02
│   ├── services/review/     # P1-03
│   ├── providers/mineru/    # P1-01
│   ├── providers/llm/       # P1-02
│   └── worker/              # P1-03
├── prompts/                 # P1-02
├── tests/
│   ├── contracts/           # P1-00
│   ├── parsing/             # P1-01
│   ├── analysis/            # P1-02
│   └── api/                 # P1-03
├── pyproject.toml           # P1-00 独占
├── uv.lock                  # P1-00 独占
└── scripts/export_contract_schemas.py  # P1-00
contracts/
├── schemas/                 # P1-00：由 Pydantic 导出的 JSON Schema
└── examples/                # P1-00：合成完整示例与解析示例
frontend/                    # P1-04
evaluation/parsing/          # P1-01
evaluation/ai_matching/      # P1-02
docs/README.md               # 文档索引（当前文档与历史归档）
docs/architecture/           # 架构与共享契约、流程图
docs/delivery/phase1/        # 最终验收报告
docs/archive/                # 历史探索、开发计划与任务级交付记录
data/seed/                   # 种子数据（当前结构见 data/seed/README.md）
data/uploads/                # 运行数据，已被 .gitignore 忽略
experiments/                 # 已验收探索，只读，不在本阶段重写
```

公共文件冲突规则：

- 其他任务不修改 `backend/pyproject.toml`、`backend/uv.lock`、根 `.gitignore`、根 `.env.example`、`backend/tests/conftest.py`。
- 其他任务不修改 `backend/app/schemas/`、`backend/app/core/config.py`、`backend/app/core/policy.py`、`backend/app/ports.py`；缺少接口或依赖时在各自交付文档提出，由协调者统一调整。
- `data/seed/` 和 `experiments/` 只读；新结果写入 `evaluation/` 或本地忽略目录。
- `data/seed/tenders/raw/*`、`data/seed/materials/real/*`、`data/uploads/`、本地原始解析输出不得入库。

## 3. 外部数据许可与演示模式

### 3.1 文档外发字段

`documents` 契约（`app.schemas.document.Document` / `DataPolicy`）保存：

- `data_origin`：`public_real` / `synthetic` / `user_upload`。
- `external_processing_allowed`：布尔值，默认 `false`。
- `external_processing_note`：授权依据或限制说明；`external_processing_allowed=true` 时必须非空，否则 Pydantic 校验失败。

闸门规则：

1. `public_real` 不自动允许外发。
2. 私有、敏感或许可不明材料保持 `false`；Agent/Provider 不得自行改写为 `true`。
3. MinerU Provider 和 LLM Provider 发网络请求前分别调用 `app.core.policy.ensure_external_processing_allowed(document, target="mineru" | "llm")`；未授权抛出 `ExternalProcessingDenied`。
4. 未授权但可本地解析的文档可完成本地文本提取，不得进入远程 MinerU/LLM。
5. 未授权且必须远程处理的页面标记 `requires_manual_review` 或明确失败，不绕过闸门。
6. `ParseDocumentInput` 强制 `data_policy` 与 `document` 自身保存的外发字段一致，防止调用方用单独参数绕过。
7. 日志、异常和 API 响应默认不记录完整原文、Authorization、API Key 或 Cookie；`Settings` 中的密钥使用 `SecretStr`。

### 3.2 真实与演示模式

- `DEMO_MODE=false` 是默认值（`.env.example` 与 `Settings` 默认值一致）。
- 只有显式 `DEMO_MODE=true` 才允许明确标记的 Contract Stub/Fixture Provider；Stub 输出必须带 `provider`/`model` 标识（例如 `contract_stub`），不得称为 AI 结果或用于 P1-02 模型评测。
- API 返回 `data_origin` 和 `provider` 元数据，前端据此展示“合成/演示/Mock/真实模型”。
- 真实模式调用失败时不得自动退回 Mock 并显示成功；应保留错误或转人工复核。
- `contracts/examples/complete_analysis.json` 是合成契约示例，`provider_run.call_count=0`，不冒充真实模型/MinerU 调用。

## 4. 冻结的共享契约

所有模型均 `extra="forbid"`；修改字段或枚举需要协调者统一更新 Pydantic、Schema、示例与测试。

### 4.1 证据引用 `EvidenceRef` / `BBox`

字段：`document_id`、`page_number`（>=1，PDF 物理页码）、`block_ids`（非空、唯一、指向已持久化解析块）、`source_text`（非空）、`bbox`（可空）、`quality_flags`（字符串数组）。

- `page_number` 从 1 开始；MinerU 的 0-based `page_idx` 只能在解析适配层转换。
- 没有可靠 bbox 时为 `null`，不生成虚假坐标；共享 bbox 固定 `origin="top_left"`、`unit="normalized_1000"`，坐标 0..1000 且 `x1>x0`、`y1>y0`；解析器原始坐标保留在本地原始输出。
- `app.schemas.validation.verify_evidence_ref(evidence, parsed_documents)` 校验：文档存在、页码不越界、`block_ids` 存在于该页、引用块连续、`source_text` 去除全部空白后是引用块文本的连续子串；伪造或改写原文会抛出 `EvidenceValidationError`。
- `verify_match_evidence` 额外要求非 `missing`/`pending_review` 状态至少有一条证据。
- LLM 自报置信度不得当作真实概率；使用 `quality_flags` 与人工复核状态表达风险。

### 4.2 枚举

| 枚举 | 值 |
|---|---|
| `RequirementCategory` | `qualification`、`business`、`technical`、`scoring`、`submission` |
| `MatchStatus` | `matched`、`missing`、`partially_matched`、`mismatch`、`expired`、`pending_review` |
| `RiskSeverity` | `critical`、`high`、`medium`、`low`、`info` |
| `ReviewStatus` | `unreviewed`、`confirmed`、`needs_followup` |
| `RuleResultStatus` | `pass`、`fail`、`not_found`、`undetermined` |
| `DataOrigin` | `public_real`、`synthetic`、`user_upload` |
| `DocumentRole` | `tender`、`enterprise_material` |
| `MaterialType` | `business_license`、`qualification_certificate`、`certification`、`project_experience`、`personnel_certificate`、`financial_document`、`technical_document`、`credit_record`、`tax_social_security`、`other` |
| `ParseStatus` | `uploaded`、`parsing`、`parsed`、`failed`、`requires_manual_review` |
| `TaskPriority` | `high`、`medium`、`low` |
| `TaskStatus` | `todo`、`in_progress`、`completed` |
| `AnalysisJobStatus` | `queued`、`parsing`、`extracting_requirements`、`extracting_materials`、`retrieving_evidence`、`matching`、`checking_rules`、`completed`、`failed` |
| `AnalysisStep` | 六个执行步骤（不含 `queued`/`completed`/`failed`） |

### 4.3 业务模型与一致性约束

- `Requirement`：`id`、`project_id`、`category`、`name`、`description`、`mandatory`、`condition`（可空 JSON 对象）、`source: EvidenceRef`、`extraction_warnings: string[]`。评分项与强制资格项通过 `category` + `mandatory` 分开表达，不因出现“证书”等字样自动设为强制资格项。
- `RuleResult`：`rule_type`、`result`、`reason`、`inputs`、`provider`（默认 `deterministic_rule`）。
- `MatchResult`：`id`、`requirement_id`、`status`、`reasoning`、`evidence[]`、`rule_results[]`、`requires_human_review`、`review_status`、`review_note`、`reviewed_at`、`provider`、`model`、`prompt_version`、`provider_run_id`。
  - `missing` 只表示当前上传材料集中未找到证据，且 `evidence` 必须为空。
  - 非 `missing`/`pending_review` 至少一条证据；否则应降级为 `pending_review`。
  - `partially_matched`、`mismatch`、`expired`、`pending_review` 必须 `requires_human_review=true`。
  - 任一规则 `fail` 时状态不得为 `matched`，且必须 `requires_human_review=true`；`expired` 至少有一条失败规则；`matched` 的所有规则结果必须为 `pass`（无规则时允许）。
  - `provider`/`model`/`prompt_version`/`provider_run_id` 必填，用于真实/Mock 来源区分与 ProviderRun 关联。
- `Risk`：`id`、`project_id`、`requirement_id`、`match_id`、`risk_type`、`severity`、`description`、`evidence[]`、`suggestion`、`requires_human_review`。
- `Task`：`id`、`project_id`、`requirement_id`（可空）、`risk_id`（可空）、`title`、`description`、`priority`、`status`；`requirement_id` 与 `risk_id` 至少一个非空。
- `ProviderRunMeta` / `ProviderRun`：`id`、`provider`、`model`、`prompt_version`、`input_hash`（SHA-256 hex）、`output_hash`（可空）、`call_count`、`token_usage`（prompt/completion/total tokens）、`latency_ms`、`success`、`error_code`、`error_message`；`ProviderRun` 追加 `project_id`、`analysis_job_id`、`created_at`。失败运行必须有安全 `error_code`/`error_message`；Schema 不包含完整 Prompt/Response 字段。
- `ProjectAnalysisBundle`：完整示例快照，交叉校验文档/要求/匹配/风险/任务/ProviderRun 引用与所有证据原文。

### 4.4 解析输出契约

`ParsedDocument`：`document_id`、`file_name`、`document_role`、`material_type`、`page_count`、`pages[]`、`parser: ParseMetadata`、`warnings[]`。

- `ParsedPage`：`page_number`（>=1）、`printed_page_number`（可空）、`text`、`needs_ocr`、`blocks[]`、`warnings[]`。
- `ParsedBlock`：`block_id`、`page_number`（必须等于所在页）、`block_type`（`text`/`heading`/`list`/`table`/`other`）、`text`、`bbox`（可空）、`lines[]`（文本 + bbox）、`table`（rows + bbox + warnings，可空）、`warnings[]`。
- `WarningItem`：`code`、`message`、`severity`（`info`/`warning`/`error`）、`page_number`（可空）、`block_ids[]`。
- `ParseMetadata`：`provider`、`version`、`mode`（`local`/`remote`）、`external_processing_used`、`duration_ms`、`raw_output_path`。
- 校验强制页码从 1 连续到 `page_count`、页数等于 `page_count`、文档内 `block_id` 唯一、页内块页码一致；缺页/跳页/重复 block 不得静默通过。

### 4.5 分析任务状态机

```text
queued
  → parsing
  → extracting_requirements
  → extracting_materials
  → retrieving_evidence
  → matching
  → checking_rules
  → completed
```

- 任意执行中状态可进入 `failed`；活动状态也可在心跳超时恢复时回到 `queued`（`attempt+1`，清空 `current_step`/`completed_at`，记录日志）。
- `validate_analysis_transition(current, target)` 与 `ALLOWED_ANALYSIS_TRANSITIONS` 定义合法边；`AnalysisJob` 校验活动状态与 `current_step` 一致、`queued` 时 `current_step=null`、`failed` 必须有 `error_code`/`error_message`、终态必须有 `completed_at`。
- 字段：`id`、`project_id`、`status`、`current_step`、`base_date`、`attempt`、`error_code`、`error_message`、`created_at`、`started_at`、`heartbeat_at`、`completed_at`、`step_completed_at`（每一步实际完成时间）；无依据时不输出虚假百分比。
- Worker（P1-03）：单 Worker 轮询 `queued` 并先认领再处理；每阶段提交状态和中间结果，避免单个长事务；异常保留错误、不无限自动重试；识别心跳超时活动任务并记录恢复日志；相同任务重复执行不得产生重复要求/匹配/风险/任务。

### 4.6 Phase 1 API 契约

统一前缀 `/api/v1`；请求/响应均使用 `app.schemas.api` 与共享模型。

| 方法 | 路径 | 用途 | 主要 Schema |
|---|---|---|---|
| POST | `/projects` | 创建项目 | `ProjectCreate` → `Project` |
| GET | `/projects` | 项目列表 | `list[Project]` |
| GET | `/projects/{project_id}` | 项目及文档概况 | `ProjectDetail` |
| POST | `/projects/{project_id}/documents` | 上传文件并提交来源/外发许可 | multipart + `DocumentUploadMetadata` → `Document` |
| GET | `/projects/{project_id}/documents` | 文档及解析状态 | `list[Document]` |
| POST | `/projects/{project_id}/analysis` | 创建分析任务；已有活动任务返回冲突或现任务 | `AnalysisCreateRequest` → `AnalysisJob` |
| GET | `/projects/{project_id}/analysis` | 当前真实任务状态 | `AnalysisJob` |
| GET | `/projects/{project_id}/requirements` | 要求列表 | `list[Requirement]` |
| GET | `/projects/{project_id}/matches` | 匹配结果（可按状态/风险筛选） | `list[MatchResult]` |
| GET | `/projects/{project_id}/risks` | 风险列表 | `list[Risk]` |
| GET | `/projects/{project_id}/tasks` | 待办列表 | `list[Task]` |
| POST | `/matches/{match_id}/review` | 保存人工复核状态和备注 | `MatchReviewRequest` → `MatchResult` |
| GET | `/health` | 健康检查，不暴露配置秘密 | `HealthResponse` |

错误响应统一为 `ErrorResponse`：`{ "code": "稳定错误码", "message": "安全可展示信息", "details": { ... } | null }`；不返回堆栈或密钥。项目级数据隔离：项目 A 不得通过 API 读取项目 B 的要求、证据、匹配、风险、任务。

### 4.7 数据库最小表集合与持久化边界

Phase 1 只创建：`projects`、`documents`、`document_blocks`、`requirements`、`matches`、`risks`、`tasks`、`analysis_jobs`、`provider_runs`。

- `documents` 必须保存 `data_origin`、`external_processing_allowed`、`external_processing_note`。
- `matches.evidence`、`matches.rule_results`、`risks.evidence` 可先用经 Pydantic 校验的 JSONB；不额外拆弱价值关系表。
- `provider_runs` 至少记录 provider、模型、prompt_version、输入/输出摘要哈希、调用次数、token usage、延迟、成功/失败与安全错误信息；默认不存完整 Prompt/Response 原文。
- 所有核心表有主键、外键和必要索引；项目级查询必须带 `project_id` 隔离。

## 5. 服务端口 `backend/app/ports.py`

接口面向 Phase 1 闭环，不设计通用插件市场。实现方法为同步函数（调用方可在需要时放入线程池/Worker 执行）。

- `ParseDocumentInput`：`project`、`document`、`local_path: Path`、`data_policy: DataPolicy`；校验 `document.project_id == project.id` 且 `data_policy` 与文档保存字段一致。
- `DocumentParserPort.parse(request) -> ParsedDocument`：P1-01 实现本地 pdfplumber 与远程 MinerU 适配；输出包含标准化 Page/Block、warning 与解析元数据。
- `AnalysisInput`：`project`、`tender: ParsedDocument`（必须是 `tender`）、`enterprise_materials: list[ParsedDocument]`（必须是 `enterprise_material` 且文档 ID 唯一）、`base_date: date`、`demo_mode: bool`。
- `AnalysisResult`：`requirements[]`、`matches[]`（含 `rule_results[]`）、`risks[]`、`tasks[]`、`provider_runs: list[ProviderRunMeta]`。P1-02 必须为每次 Provider 调用生成唯一 `ProviderRunMeta.id`，匹配结果通过 `provider_run_id` 引用它；P1-03 持久化 `provider_runs` 时沿用同一 ID。
- `AnalysisPort.analyze(request) -> AnalysisResult`：P1-02 实现；独立开发时 P1-03 可提供明确标记 `provider=contract_stub` 的 Stub，但 `DEMO_MODE=false` 且真实实现未接入时返回“分析 Provider 未配置”错误。

## 6. 配置与工程基线

- conda 环境：`tendermind`（Python 3.12.16，位于仓库外，不提交）。
- 依赖安装：`backend/pyproject.toml` + `backend/uv.lock`；使用 `uv pip install --python <conda-python> -e ".[dev]"` 安装到 conda 环境，不在仓库内创建 `.venv`。
- 根 `.env.example` 中全部字段由 `backend/app/core/config.py::Settings` 读取；`SecretStr` 用于密码/API Key，默认 `DEMO_MODE=false`。
- 关键配置：`DATABASE_URL`（`postgresql+psycopg://...`）、`UPLOAD_DIR`、`MAX_UPLOAD_BYTES`、`CORS_ORIGINS`、`LLM_BASE_URL`/`LLM_API_KEY`/主模型 `LLM_MODEL`/预留备用模型 `LLM_BACKUP_MODEL`（不自动 fallback）/超时/重试、可选 `LLM_ENABLE_THINKING` 或 `LLM_REASONING_EFFORT`（结构化抽取可关闭/降低思考，如 OpenCode Go 的 `deepseek-v4.1-flash` 可用 `reasoning_effort=none`；留空不下发）、`MINERU_API_URL`/`MINERU_API_KEY`/超时/重试/轮询参数。
- Schema 生成：`python backend/scripts/export_contract_schemas.py`（在仓库根目录执行，输出 `contracts/schemas/*.schema.json`）。
- 验证：`cd backend && ruff check . && ruff format --check . && pytest tests/contracts`。
