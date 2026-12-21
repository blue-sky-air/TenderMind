# TenderMind 下一阶段开发计划书

## Phase 1：真实数据垂直闭环与可审查分析链路

- 日期：2026-12-20
- 当前基线：`b86c54c`（五个探索分支已全部合并）
- 文档状态：可分派
- 执行方式：共享契约先行，四条工作线并行，协调者统一集成和验收
- 前置文档：`docs/PROJECT_PLAN.md`、`docs/exploration/README.md` 以及 `experiments/*/DELIVERY.md`

> 本计划不是把探索代码直接拼成完整 MVP，而是把已经验证过的解析、证据匹配和 Mini Demo 收敛为一条真实、可持久化、可复核的业务链路。

---

# 1. 已对齐的技术决策

| 领域 | 本阶段决策 | 边界 |
|---|---|---|
| 普通 PDF | pdfplumber 本地解析 | 保留物理页码、文本、行/表格 bbox 和 warning |
| 扫描件/复杂版面 | 远程 MinerU API | 不下载本地 MinerU 大模型；必须经过外发许可检查 |
| LLM | 可替换的 OpenAI 兼容 Provider | 不写死模型；DeepSeek/Qwen 等通过真实 Ground Truth A/B 选型 |
| Embedding/RAG | 先做材料类型过滤、结构化字段和 BM25 | 召回不足时再申请增加 pgvector，不在本阶段默认引入 |
| 规则 | Python 确定性规则 | 日期、金额、企业名称、证书有效期不交给 LLM 最终裁定 |
| 工作流 | 显式状态机 + 数据库任务表 + 单 Worker | 不使用 LangGraph、多 Agent 或 RAGFlow |
| 后端 | Python 3.12 + FastAPI + Pydantic + SQLAlchemy + Alembic | 模块化单体，不拆微服务 |
| 前端 | 沿用 Mini Demo 的 Next.js/React/TypeScript | 在仓库内形成 `frontend/`，保留 `experiments/mini_demo/` 作为历史实验 |
| 数据存储 | PostgreSQL + 本地文件存储 | 页面刷新后可恢复；文件路径与业务结果关联 |
| 许可 | 接受 MinerU 署名及相关约束 | 核心链路不依赖 PyMuPDF/AGPL；界面保留 MinerU 使用说明 |
| 数据外发 | 默认禁止，按文档显式授权 | 同时约束 MinerU 和 LLM，不因配置 API Key 就允许上传内容 |

---

# 2. Phase 1 目标

## 2.1 必须跑通的业务闭环

使用一份公开真实招标文件和明确标记的合成企业材料，完成：

```text
创建项目
  → 上传一份招标文件和多份企业材料
  → 创建分析任务
  → 本地/远程文档解析
  → 真实 LLM 提取结构化要求与企业事实
  → 项目内证据召回
  → 匹配状态与确定性规则检查
  → 生成风险和待办
  → 保存结果
  → 前端符合性矩阵、证据详情、风险与人工复核
  → 刷新页面后恢复结果
```

## 2.2 本阶段验收重点

1. 结果是真实处理产生，不以 fixture 冒充真实 AI 分析。
2. 每条非缺失、非待复核结论都能回到原始文档、物理页码、block 和连续原文。
3. 外部服务不可用时明确失败或转人工，不静默切换到伪造结果。
4. 模型可替换，并保留同题评测记录，不凭宣传参数确定主模型。
5. 外部数据闸门有自动化测试：未授权文档不会调用 MinerU 或 LLM。
6. 页面展示的分析进度来自真实任务状态，刷新后结果仍存在。

## 2.3 非目标

以下事项不进入 Phase 1：

- 完整商业 SaaS、登录、多租户、SSO 和复杂权限。
- 自动提交投标、自动生成完整投标书。
- DOCX/XLSX 的完整解析；可保留接口和明确的不支持提示。
- 多 Agent 自主协商、复杂工作流编排和图数据库。
- 全站招标爬虫。
- 大规模向量基准、模型训练或本地大模型部署。
- PDF bbox 高亮、完整 PDF Viewer、PDF 报告导出；这些在 Phase 2 处理。
- 为追求页面数量而制作无真实业务价值的 Dashboard。

---

# 3. 演示数据与外部服务策略

## 3.1 主样本

默认使用：

- 招标文件：`tender_001`，本地路径 `data/seed/raw/henan_ai_support_platform_tender_2025.pdf`。
- 企业材料：`data/seed/synthetic/` 中的 9 份合成 PDF。
- 要求评测参考：`data/seed/requirements_ground_truth.json` 中 25 条抽样标注。
- 匹配评测参考：`data/seed/matching_cases.json` 中 10 个案例，基准日期为 `2025-08-28`。

注意：25 条要求是主样本的抽样 Ground Truth，不是全量标注。模型额外提取出的合理要求不能直接算错；精确率只针对人工复核范围报告。

## 3.2 外发许可字段

`documents` 必须保存：

- `data_origin`：`public_real` / `synthetic` / `user_upload`。
- `external_processing_allowed`：布尔值，默认 `false`。
- `external_processing_note`：授权依据或限制说明。

约束：

1. `public_real` 不自动等于允许外发；种子样本的许可由协调者显式配置。
2. 私有、敏感或许可不明材料保持 `false`，不得由 Agent 自行改成 `true`。
3. MinerU Provider 和 LLM Provider 在发网络请求前分别检查该字段。
4. 未授权但可本地解析的文档可以完成本地文本提取，不得进入远程 MinerU/LLM。
5. 未授权且必须远程处理的页面标记 `requires_manual_review` 或明确失败，不绕过闸门。
6. 日志默认不记录完整原文、Authorization、API Key 或 Cookie。

## 3.3 真实与演示模式

- 正式 API 默认 `DEMO_MODE=false`。
- `DEMO_MODE=true` 才能使用明确标记的 Contract Stub/Fixture Provider。
- API 返回 `data_origin` 和 `provider` 元数据，前端据此展示“合成/演示/Mock/真实模型”。
- 真实模式调用失败时，不得自动退回 Mock 并显示成功。

---

# 4. 目标工程结构与所有权

```text
TenderMind/
├── backend/
│   ├── app/
│   │   ├── api/                    # P1-03
│   │   ├── core/                   # P1-00 基础配置；其他任务只新增独立文件
│   │   ├── schemas/                # P1-00
│   │   ├── ports.py                # P1-00：并行开发所需服务接口
│   │   ├── models/                 # P1-03
│   │   ├── db/                     # P1-03
│   │   ├── repositories/           # P1-03
│   │   ├── services/
│   │   │   ├── projects/           # P1-03
│   │   │   ├── parsing/            # P1-01
│   │   │   ├── analysis/           # P1-02
│   │   │   └── review/             # P1-03
│   │   ├── providers/
│   │   │   ├── mineru/             # P1-01
│   │   │   └── llm/                # P1-02
│   │   └── worker/                 # P1-03
│   ├── prompts/                    # P1-02
│   ├── tests/
│   │   ├── contracts/              # P1-00
│   │   ├── parsing/                # P1-01
│   │   ├── analysis/               # P1-02
│   │   └── api/                    # P1-03
│   ├── pyproject.toml              # P1-00 独占
│   └── uv.lock                     # P1-00 独占
├── contracts/
│   ├── schemas/                    # P1-00
│   └── examples/                   # P1-00
├── frontend/                       # P1-04
├── evaluation/
│   ├── parsing/                    # P1-01
│   └── ai_matching/                # P1-02
├── docs/
│   ├── architecture/               # P1-00
│   └── delivery/phase1/            # 各任务只新增自己的文件
├── data/
│   ├── seed/                       # 已有共享只读数据
│   └── uploads/                    # 本地运行数据，不入库
├── experiments/                    # 已验收探索，不在本阶段重写
├── .env.example                    # P1-00 独占
├── .gitignore                      # P1-00 独占
└── docker-compose.yml              # P1-03 独占
```

公共文件冲突规则：

- 其他任务不修改 `pyproject.toml`、`uv.lock`、根 `.gitignore`、根 `.env.example`。
- 其他任务不修改 `backend/tests/conftest.py`；可在自己的测试子目录新增局部 conftest。
- 缺少依赖时在自己的交付文档提出，不私自改公共依赖文件。
- `data/seed/` 和 `experiments/` 只读；新结果写入 `evaluation/` 或本地忽略目录。
- 协调者负责处理集成时发现的接口遗漏和公共文件调整。

---

# 5. 必须冻结的共享契约

P1-00 将本节转换为 Pydantic 模型、JSON Schema 和可校验示例。后续任务不得各自发明不兼容字段。

## 5.1 证据引用

```json
{
  "document_id": "01UUID...",
  "page_number": 12,
  "block_ids": ["block_0012_0004"],
  "source_text": "对应页面中实际存在的连续原文",
  "bbox": {
    "x0": 100,
    "y0": 200,
    "x1": 800,
    "y1": 250,
    "origin": "top_left",
    "unit": "normalized_1000"
  }
}
```

规则：

- `page_number` 从 1 开始；MinerU 的 0-based `page_idx` 只能在解析适配层转换。
- `source_text` 必须经空白规范化后仍是所引用页面/block 的连续子串。
- 没有可靠 bbox 时为 `null`，不生成虚假坐标。
- 统一坐标为 `top_left + normalized_1000`；解析器原始坐标可保留在本地原始输出，不混入共享契约。
- `block_ids` 指向已持久化的解析块，不能只依赖 LLM 返回的自由文本页码。
- LLM 自报置信度不得直接当成真实概率；使用 `quality_flags` 和人工复核状态表达风险。

## 5.2 要求、匹配和规则

核心枚举：

- 要求类别：`qualification`、`business`、`technical`、`scoring`、`submission`。
- 匹配状态：`matched`、`missing`、`partially_matched`、`mismatch`、`expired`、`pending_review`。
- 风险等级：`critical`、`high`、`medium`、`low`、`info`。
- 复核状态：`unreviewed`、`confirmed`、`needs_followup`。
- 规则结果：`pass`、`fail`、`not_found`、`undetermined`。

最低业务字段：

```text
Requirement
- id / project_id / category / name / description
- mandatory / condition
- source: EvidenceRef
- extraction_warnings[]

MatchResult
- id / requirement_id / status / reasoning
- evidence: EvidenceRef[]
- rule_results[]
- requires_human_review / review_status
- provider / model / prompt_version / provider_run_id

Risk
- id / requirement_id / match_id / risk_type / severity
- description / evidence[] / suggestion / requires_human_review

Task
- id / project_id / requirement_id / risk_id
- title / description / priority / status
```

补充约束：

- `missing` 只表示当前上传材料集中未找到证据。
- `partially_matched`、`mismatch`、`expired`、`pending_review` 必须要求人工复核。
- 非 `missing`/`pending_review` 的匹配至少有一条有效证据；否则降级为 `pending_review`。
- 规则失败状态和匹配状态要一致，例如证书过期不能被最终展示为 `matched`。
- 评分项不能因“出现证书要求字样”自动变为强制资格项。

## 5.3 分析任务状态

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

任何执行中状态都可以进入 `failed`。任务至少保存：

- `id`、`project_id`、`status`、`current_step`。
- `attempt`、`error_code`、可安全展示的 `error_message`。
- `created_at`、`started_at`、`heartbeat_at`、`completed_at`。
- 每一步实际完成时间；没有依据时不输出虚假百分比。

Worker 要求：

- 单 Worker 轮询 `queued` 任务，启动后先认领任务再处理。
- 每个阶段完成后提交状态和中间结果，避免全部放在单个长事务中。
- 对异常任务保留错误，不无限自动重试。
- 能识别并恢复超过心跳阈值的活动任务；恢复策略记录日志。
- 相同任务重复执行不得产生重复要求、匹配、风险和任务记录。

## 5.4 Phase 1 API

统一前缀：`/api/v1`。

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/projects` | 创建项目 |
| GET | `/projects` | 项目列表 |
| GET | `/projects/{project_id}` | 项目及文档概况 |
| POST | `/projects/{project_id}/documents` | 上传文件并提交数据来源、外发许可 |
| GET | `/projects/{project_id}/documents` | 文档及解析状态 |
| POST | `/projects/{project_id}/analysis` | 创建分析任务；已有活动任务时返回冲突或现任务 |
| GET | `/projects/{project_id}/analysis` | 查询当前真实任务状态 |
| GET | `/projects/{project_id}/requirements` | 要求列表 |
| GET | `/projects/{project_id}/matches` | 匹配结果，可按状态/风险筛选 |
| GET | `/projects/{project_id}/risks` | 风险列表 |
| GET | `/projects/{project_id}/tasks` | 待办列表 |
| POST | `/matches/{match_id}/review` | 保存人工复核状态和备注 |
| GET | `/health` | 后端健康检查，不暴露配置秘密 |

所有请求和响应使用 Pydantic Schema。错误响应至少包含稳定 `code`、安全 `message` 和可选 `details`，不把堆栈或密钥返回前端。

## 5.5 数据库最小表集合

Phase 1 只创建：

- `projects`
- `documents`
- `document_blocks`
- `requirements`
- `matches`
- `risks`
- `tasks`
- `analysis_jobs`
- `provider_runs`

为控制复杂度，`matches.evidence`、`matches.rule_results`、`risks.evidence` 可先使用经过 Pydantic 校验的 JSONB；本阶段不为了“图”概念额外拆多组弱价值关系表。

`provider_runs` 至少记录 provider、模型、prompt_version、输入输出摘要哈希、调用次数、token usage、延迟、成功/失败和安全错误信息；默认不存完整 Prompt/Response 原文。

---

# 6. 分派顺序与 worktree 安排

## 6.1 两个执行波次

### Wave 0：必须先完成

- **P1-00：共享契约与工程基线**。
- 可由一个 Agent 在现有主目录单独执行，分支 `phase1/contracts`。
- 完成后先交协调者审查并合入 `main`。
- **其他任务必须从这个合并后的新基线开始，不得从旧基线 `b86c54c` 直接并行。**

### Wave 1：四条工作线并行

| 任务 | 分支 | 建议复用的现有 worktree |
|---|---|---|
| P1-01 文档解析与 MinerU | `phase1/parsing` | `/home/blue/code/TenderMind-document-parsing` |
| P1-02 AI 分析与模型评测 | `phase1/analysis` | `/home/blue/code/TenderMind-ai-matching` |
| P1-03 后端、数据库与 Worker | `phase1/backend` | `/home/blue/code/TenderMind-open-source` |
| P1-04 前端真实化 | `phase1/frontend` | `/home/blue/code/TenderMind-mini-demo` |

复用前必须确认对应 worktree 无未提交改动，然后从包含 P1-00 的最新 `main` 创建新分支。不要为了本计划再复制整个项目或建立重复工程。

## 6.2 集成责任

四条工作线完成后，由协调者：

1. 审查交付、运行各分支验证。
2. 依次合并 P1-03、P1-01、P1-02、P1-04。
3. 将 P1-03 的 Contract Stub 替换为真实 P1-01/P1-02 实现。
4. 处理公共文件冲突和接口差异。
5. 跑真实垂直闭环和最终验收，不把“各自测试通过”当作“集成完成”。

---

# 7. 任务 P1-00：共享契约与工程基线

## 7.1 目标

建立最小共享工程，让其他 Agent 能独立开发而不互相修改公共配置。

## 7.2 交付物

1. `backend/pyproject.toml` 与 `uv.lock`，Python 3.12。
2. 基础依赖至少覆盖 FastAPI、Pydantic、SQLAlchemy、Alembic、PostgreSQL driver、httpx、python-multipart、pdfplumber、rank-bm25；开发依赖覆盖 pytest、pytest-asyncio、jsonschema、ruff。
3. 不加入 PyMuPDF、Docling、MinerU SDK、LangGraph、RAGFlow、Celery、Redis。
4. `backend/app/schemas/`、`ports.py` 和必要包骨架。
5. `contracts/schemas/` 与 `contracts/examples/`，包含至少一个完整“要求→证据→匹配→规则→风险→任务”示例。
6. `docs/architecture/ARCHITECTURE.md`：记录本计划第 1、3、4、5 章的可执行决策，不重复堆产品愿景。
7. 根 `.env.example` 和 `.gitignore`。
8. `backend/tests/contracts/`：正例、非法页码、伪造证据、非法状态、缺外发许可等契约测试。
9. `docs/delivery/phase1/P1-00.md`。

## 7.3 服务接口

`ports.py` 至少定义：

- 文档解析输入：项目、文档、本地路径、数据策略；输出：标准化 Page/Block、warning 和解析元数据。
- 分析输入：项目、招标解析结果、企业材料解析结果、基准日期；输出：要求、匹配、规则、风险和任务。
- Provider 运行记录所需元数据。

接口只满足本阶段闭环，不设计通用插件市场。

## 7.4 验收

- JSON Schema 与 Pydantic 示例一致。
- 所有契约测试和 ruff 检查通过。
- 其他四个任务仅依据交付文档即可知道输入/输出，无需阅读对方实现。
- 无真实密钥、无原始私有文档、无大模型文件入库。

---

# 8. 任务 P1-01：pdfplumber 与远程 MinerU 解析通道

## 8.1 目标

将 EXP-03 的解析经验迁入正式后端，同时新增远程 MinerU 适配和统一证据输出。

## 8.2 实现范围

1. **本地通道**：复用 pdfplumber 的文本、行级 block、表格和 bbox 逻辑，按 P1-00 Schema 输出。
2. **页面检测**：识别无文本层页、空白页、表格 warning 和明显异常；warning 不能被吞掉。
3. **MinerU 远程 Provider**：使用 httpx 调用配置的 HTTP API，支持超时、有限重试、轮询/下载结果和状态检查。
4. **MinerU 适配器**：将 0-based 页码和原始 bbox 转为共享契约；保留原始输出到本地任务目录，不入 Git。
5. **路由策略**：普通文本型 PDF 先走 pdfplumber；扫描页或协调者配置的复杂文档走 MinerU。
6. **失败关闭**：远程结果缺页、页码不连续、JSON 不完整或许可不足时，不得静默输出“解析成功”。
7. **表格警告**：保留到页面/block 元数据；受影响的自动结论后续必须能转人工复核。
8. **许可**：配置或前端关于区域提供 MinerU 使用署名信息。

## 8.3 验证

默认测试不访问真实网络：

- pdfplumber 合成样本回归。
- MinerU 使用人工编写且符合公开文档结构的少量响应 fixture，覆盖页码、bbox、缺页、API 错误和超时。
- 未授权文档上断言 HTTP transport 调用次数为 0。
- 相同文档重复解析产生稳定 block ID。

真实验证仅在环境已有配置且样本许可明确时执行：

- 对 `tender_001` 运行本地通道，输出 25 条 Ground Truth 的原文回查结果。
- 对同一批选定页面执行 MinerU 远程对照，记录文本回查、表格结构、页数、warning、耗时和失败。
- 不将 18 页表格 warning 自动解释为 18 个解析错误，也不隐藏。

## 8.4 交付

- 代码与测试。
- `evaluation/parsing/REPORT.md` 和机器可读结果；未执行真实 MinerU 时明确写未验证。
- `docs/delivery/phase1/P1-01.md`，包含运行命令、Provider 配置项、真实/Mock 边界和已知兼容问题。

---

# 9. 任务 P1-02：真实 LLM 分析、证据匹配与模型评测

## 9.1 目标

把 EXP-04 的 Mock 管线升级为真实模型可运行的分析模块，同时保留确定性规则和离线测试。

## 9.2 Provider 要求

- OpenAI 兼容 Chat Completions；Provider 由 `base_url`、`api_key`、`model` 等环境配置驱动。
- 支持 DeepSeek/Qwen 等不同配置，不在业务代码中写死模型名称。
- 超时、有限重试、响应 JSON 解析、Pydantic 严格校验和 ProviderRun 元数据。
- 不在日志、异常和交付文档中打印密钥。
- 真实调用是显式命令；默认 pytest 使用本地假 transport。
- 真实与 Mock 输出分目录保存，指标不混算。

## 9.3 要求提取

采用两阶段思路：

1. 从带 `block_id` 的页面/章节候选中提取原子要求。
2. 校验类别、强制性、来源 block、页码和连续原文，并对复合项拆分。

要求：

- 不让模型自由编造页码；输入中提供候选 block 和页码供其引用。
- 无编号段落、表格、跨页要求必须进入已知限制或人工复核，不能按旧 Mock 的行首编号规则假装覆盖。
- 评分项与强制资格项区分。
- 引用校验失败时拒绝该结论或降级，不做宽松字符串猜测。

## 9.4 企业材料、检索与匹配

- 提取企业名称、证书类型/编号/有效期、项目时间/金额、人员信息等，并保留 EvidenceRef。
- 召回先限定 project_id 和材料类型，再用 BM25 返回 top-k 候选。
- LLM 只对候选证据作匹配判断，不遍历无关全库。
- 明确处理否定语境：“未附”“未包含”“无”“缺”等不得因关键词出现而判定满足。
- 对 EXP-04 的 R008/R013 增加回归用例，但不能仅通过过拟合这两个句子宣称问题解决。
- 证书有效期、企业名称和金额阈值使用确定性规则。
- 证据不足、冲突或无法判定时使用 `pending_review`。
- 根据真实匹配/风险生成缺失材料和复核待办。

## 9.5 同题模型评测

- 使用相同输入、Prompt 版本、Schema 和 golden，分别运行环境已配置的候选模型。
- 至少报告：要求字段、引用回查、匹配状态、规则一致性、无证据结论、Schema 通过率、延迟、token usage。
- 成本不计入硬性限制，但仍记录真实用量；无法获得价格时写未知。
- 25 条 Ground Truth 是抽样，不将额外合理要求直接计为 hallucination；额外结果需人工审查样本。
- 10 个匹配案例使用历史基准日期 `2025-08-28`。
- 不因单次运行就宣称模型稳定；重复运行次数和差异如实记录。

## 9.6 交付

- 代码、Prompt、测试、不同模型独立输出。
- `evaluation/ai_matching/REPORT.md`，给出“推荐主模型/备用模型/未验证项”。
- `docs/delivery/phase1/P1-02.md`。
- 若没有任何真实模型配置，仍可交付代码和离线测试，但 Phase 1 不得据此宣称真实模型链路已验收。

---

# 10. 任务 P1-03：FastAPI、PostgreSQL、文件与 Worker

## 10.1 目标

实现持久化业务骨架，通过 P1-00 的端口接入解析和分析实现；独立开发时使用明确标记的 Contract Stub。

## 10.2 实现范围

1. 项目创建、列表和详情。
2. 文件上传：允许 PDF，校验扩展名、实际文件可读性、大小上限和重复 SHA-256；保存到 `data/uploads/<project_id>/`。
3. 上传时保存 `data_origin`、`external_processing_allowed` 和说明，默认禁止外发。
4. Alembic 初始迁移、必要外键/索引和项目级数据隔离。
5. 分析任务创建、查询和单 Worker 执行。
6. 分阶段保存要求、匹配、风险和任务，避免只在内存保存最终结果。
7. 人工复核接口，保存状态、备注和更新时间。
8. ProviderRun 记录与安全错误处理。
9. `docker-compose.yml` 提供 PostgreSQL、backend、worker；frontend 服务可在集成时补入，不提前修改前端目录。
10. `.env.example` 已有字段的实际读取由 Settings 完成，不硬编码连接或密钥。

## 10.3 Contract Stub 边界

- Stub 只用于 API/Worker 独立测试，输出标记 `provider=contract_stub`。
- `DEMO_MODE=false` 且真实实现未接入时，应返回明确的“分析 Provider 未配置”错误。
- Stub 数据不得被称为 AI 结果，也不得用于 P1-02 模型评测。

## 10.4 验证

- 项目、上传、重复文件、非法文件、任务冲突、状态查询和复核 API 测试。
- Worker 测试覆盖成功、解析失败、分析失败、有限重试、心跳超时恢复和幂等。
- 使用 PostgreSQL 跑迁移与集成测试；不为了图方便暗中换成语义不同的 SQLite。
- 验证项目 A 无法通过 API 读取项目 B 的要求、证据和任务。
- 验证页面刷新所需数据全部可由数据库和文件存储恢复。

## 10.5 交付

- API、迁移、Worker、Compose、测试和启动说明。
- `docs/delivery/phase1/P1-03.md`，写明实际数据库验证、Stub 边界和集成所需接线点。

---

# 11. 任务 P1-04：前端真实化与证据工作台

## 11.1 目标

将 Mini Demo 的交互价值迁入 `frontend/`，通过真实 API 完成 Phase 1 闭环，同时保留可明确识别的独立演示模式。

## 11.2 实现范围

1. 项目列表、创建项目和进入项目工作台。
2. 招标文件/企业材料分区上传，展示真实上传和解析状态。
3. 启动分析、轮询真实 AnalysisJob 状态；失败时展示安全错误和重试入口。
4. 符合性矩阵：类别、状态、风险筛选及每行独立证据。
5. 证据抽屉：要求原文、材料原文、文件名、物理页码、block、匹配解释和规则结果。
6. 风险与待办列表；`missing` 文案不得变成企业实际不合格。
7. 人工复核调用真实 API，刷新后保留；只有 Fixture Mode 可以使用本地状态。
8. 显示数据来源和 Provider 标识；合成、Mock、真实模型结果不得混淆。
9. 在关于/页脚区域加入 MinerU 使用署名。

## 11.3 独立开发模式

- 使用 P1-00 的 Contract Example 驱动界面。
- 只有显式 `NEXT_PUBLIC_DEMO_MODE=true` 才读取 fixture。
- 默认模式必须请求后端；后端失败时显示错误，不自动切换 fixture 冒充成功。
- fixture 中的证据必须满足共享 Schema，不沿用与契约不兼容的旧字段名。

## 11.4 验证

- 保留并适配 Mini Demo 的 fixture 和交互测试。
- 新增 API 成功、加载、失败、真实任务状态、复核持久化请求和 Demo Mode 隔离测试。
- 运行 `npm test`、`npm run typecheck`、`npm run build`。
- 检查窄屏矩阵、证据抽屉键盘操作和加载/错误状态。
- 不伪造上传进度、分析进度或 PDF 高亮能力。

## 11.5 交付

- `frontend/` 完整可运行工程及 lockfile。
- 更新后的测试、启动说明和实际构建结果。
- `docs/delivery/phase1/P1-04.md`，说明真实 API 与 fixture 的边界、未实现项和集成注意事项。

---

# 12. 协调者集成与审查清单

## 12.1 分支审查

- 每条分支基于包含 P1-00 的正确基线。
- 无越界目录修改、无密钥、无私有原始材料、无模型/依赖目录入库。
- DELIVERY 中的命令和实际结果可复现。
- 未真实执行的项目明确标为未验证。

## 12.2 合并后接线

- P1-03 通过端口使用真实 P1-01/P1-02，而不是 Contract Stub。
- 解析输出、LLM 输入、匹配输出和前端类型使用同一契约。
- ProviderRun 与要求/匹配结果关联。
- 所有警告、人工复核状态和错误能传到前端。
- 合并造成的公共文件调整必须单独检查，不机械接受两边全部修改。

## 12.3 最终真实验收用例

输入：

- 一份 `tender_001` 真实公开招标文件。
- 一组明确标记的合成企业材料。

必须验证：

1. 创建项目并上传文件。
2. 本地解析和远程解析路由符合数据许可。
3. 真实 LLM 产生要求和企业事实，ProviderRun 有记录。
4. 至少展示正常匹配、缺失、过期、不匹配和待复核。
5. 每条有效结论的 block、页码和原文通过后端回查。
6. 规则失败不会被前端展示为通过。
7. 人工复核后刷新仍保留。
8. 关闭模型或 MinerU 服务时出现真实错误/待复核，不生成假结果。
9. 未授权文档的网络调用次数为 0。
10. 前端测试、类型检查、构建，后端测试、迁移和数据校验全部通过。

若真实模型或 MinerU 因配置不可用未执行，最终报告必须明确列出未验收项，不用 Mock 结果替代。

---

# 13. 完成定义

Phase 1 只有同时满足以下条件才算完成：

- 五个任务的交付物审查通过。
- 合并后的主目录可以启动前端、后端、PostgreSQL 和 Worker。
- 至少一条真实模型分析链路实际跑通。
- 数据库持久化、证据回查、外发闸门和人工复核经过验证。
- 模型评测报告来自同题真实结果，或者明确说明未能执行。
- 没有通过隐藏 warning、使用 Mock 冒充真实结果或伪造指标来“完成”验收。

---

# 14. Phase 2 候选事项

Phase 1 验收后再排期：

- PDF.js/react-pdf 页面渲染、文本高亮和 bbox 叠加。
- 报告导出和完整证据索引。
- DOCX/XLSX、真实低质量扫描件和更多复杂表格。
- pgvector/Embedding 与 BM25 混合召回对照。
- 更丰富的规则、人工复核筛选和任务状态管理。
- 演示预置项目、离线备用结果与故障演练。
- 权限、私有部署和企业材料治理。

这些事项不得提前挤占 Phase 1 的真实闭环。

---

# 15. Agent 最终回报格式

每个 Agent 完成后必须返回：

```text
任务编号：
分支：
基线 commit：
最终 commit：
DELIVERY 路径：
实际运行的验证命令：
最重要的三条结果：
真实网络/模型调用情况：
已知失败与未验证项：
需要协调者处理的集成问题：
```

只做本地 commit；不自行 push、merge、rebase main 或创建 PR。交付前确认工作区无遗漏文件、无他人改动、无秘密或原始敏感材料。
