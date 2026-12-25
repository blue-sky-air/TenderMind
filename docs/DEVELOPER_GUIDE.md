# TenderMind 开发者技术指南

本文面向需要理解实现、扩展功能、排查问题或参与评测的开发者。只想部署和使用项目，请先看根目录 [README.md](../README.md)。

- **共享契约的权威定义**：`backend/app/schemas/`（Pydantic）、`contracts/schemas/`（JSON Schema）、`contracts/examples/`（合成示例）
- **架构决策基线**：[docs/architecture/ARCHITECTURE.md](architecture/ARCHITECTURE.md)
- **当前验收结论**：[docs/delivery/phase1/PHASE_1_ACCEPTANCE.md](delivery/phase1/PHASE_1_ACCEPTANCE.md)

## 目录

- [1. 系统架构](#1-系统架构)
- [2. 核心数据链与契约](#2-核心数据链与契约)
- [3. 分析流水线](#3-分析流水线)
- [4. Provider 与数据外发](#4-provider-与数据外发)
- [5. 配置参考](#5-配置参考)
- [6. API 概览](#6-api-概览)
- [7. 本地开发与测试](#7-本地开发与测试)
- [8. 评测与验收](#8-评测与验收)
- [9. 已知限制与后续方向](#9-已知限制与后续方向)
- [10. 检索默认配置、诊断接口与远程原型开关](#10-检索默认配置诊断接口与远程原型开关)
- [11. 文档索引](#11-文档索引)

## 1. 系统架构

### 1.1 运行时拓扑

```text
浏览器
  └─ Next.js / React / TypeScript 前端
       └─ FastAPI 模块化单体 /api/v1
            ├─ 项目、上传、分析任务、结果和人工复核 API
            ├─ PostgreSQL：业务数据、解析快照、任务与 ProviderRun
            ├─ 本地文件存储：data/uploads/
            └─ 独立单 Worker（python -m app.worker）
                 ├─ pdfplumber 本地解析
                 ├─ MinerU 远程复杂文档解析（需授权）
                 ├─ OpenAI 兼容 LLM（需授权）
                 ├─ BM25 候选召回
                 ├─ 确定性规则引擎
                 └─ 分阶段持久化、恢复与幂等执行
```

五个组成部分的职责：

| 组件 | 职责 |
|---|---|
| 前端 | 项目列表、分区上传、任务轮询、符合性矩阵、证据抽屉、风险待办、人工复核、Fixture 演示模式 |
| FastAPI 后端 | 校验请求、读写 PostgreSQL 和本地文件、创建分析任务；不在请求线程里执行分析 |
| 单 Worker | 认领 `queued` 任务，执行解析、分析、校验、分阶段落库和失败处理 |
| PostgreSQL 16 | 项目、文档元数据、解析快照、要求、匹配、风险、待办、任务状态、ProviderRun、人工复核 |
| 本地文件存储 | 上传的 PDF 保存在 `data/uploads/<project_id>/<document_id>.pdf`，Worker 运行时临时输出在 `data/tmp/` |

### 1.2 技术选型

- **前端**：Next.js、React、TypeScript、Tailwind CSS、Vitest。
- **后端**：Python 3.12、FastAPI、Pydantic、SQLAlchemy、Alembic。
- **数据库**：PostgreSQL 16；证据和规则结果使用经 Pydantic 校验的 JSONB。
- **解析**：普通文本型 PDF 用 pdfplumber；扫描页或复杂文档用远程 MinerU。
- **模型**：可替换的 OpenAI 兼容 Provider，不在业务代码里写死模型名称。
- **检索**：项目与材料类型过滤、结构化字段和 BM25；当前不默认引入向量数据库。
- **任务编排**：显式状态机 + 数据库任务表 + 单 Worker；不使用 LangGraph、RAGFlow、Celery、Redis 或多 Agent 工作流。
- **外部数据控制**：默认禁止外发；MinerU 与 LLM 调用前分别通过文档级授权闸门。

### 1.3 代码结构

```text
TenderMind/
├── backend/
│   ├── app/
│   │   ├── api/                 # FastAPI 路由
│   │   ├── core/                # 配置、外发闸门、错误与时间
│   │   ├── schemas/             # 共享 Pydantic 契约与证据校验
│   │   ├── models/              # PostgreSQL ORM
│   │   ├── repositories/        # 数据访问
│   │   ├── services/
│   │   │   ├── parsing/         # pdfplumber 与解析路由
│   │   │   ├── analysis/        # 提取、BM25、匹配、规则、风险
│   │   │   ├── projects/        # 项目、上传与分析任务
│   │   │   └── review/          # 人工复核
│   │   ├── providers/
│   │   │   ├── mineru/          # 远程 MinerU 客户端与适配器
│   │   │   └── llm/             # OpenAI 兼容 Provider
│   │   ├── worker/              # 单 Worker、恢复、Stub 与 Provider 接线
│   │   ├── db/                  # 数据库连接
│   │   └── ports.py             # 解析/分析服务端口
│   ├── migrations/              # Alembic 迁移
│   ├── prompts/                 # 版本化模型 Prompt
│   └── tests/                   # 契约、解析、分析、API/Worker 测试
├── frontend/                    # Next.js 真实工作台与 Fixture
├── contracts/                   # JSON Schema 与合成契约示例
├── evaluation/                  # 解析、模型与 Phase 1 验收结果
├── experiments/                 # 已验收的早期探索，不是正式业务实现
├── data/
│   ├── seed/                    # 种子标注、合成材料与来源说明
│   ├── uploads/                 # 本地上传文件，忽略入库
│   └── tmp/                     # 原始解析与运行输出，忽略入库
├── docs/                        # 文档索引、架构、验收报告与历史归档
├── docker-compose.yml
└── README.md
```

## 2. 核心数据链与契约

### 2.1 证据链

```text
Document → Page → Block → Requirement
                       ↘ EvidenceRef ↙
                          Match → RuleResult
                             ↓
                          Risk → Task

ProviderRun 记录 Provider、模型、Prompt 版本、哈希、调用次数、token、延迟和安全错误。
```

所有解析器统一输出：

```text
document_id + 1-based page_number + block_id + source_text + bbox
```

MinerU 的 0-based `page_idx` 和原始坐标只允许在适配层转换，不能泄漏到业务层。

### 2.2 EvidenceRef 与校验

`EvidenceRef` 字段：`document_id`、`page_number`（>=1 的 PDF 物理页码）、`block_ids`（非空、唯一、指向已持久化解析块）、`source_text`（非空）、`bbox`（可空）、`quality_flags`。

`app.schemas.validation.verify_evidence_ref` 会校验：

- 文档存在，页码不越界；
- `block_ids` 存在于该页，引用块连续；
- `source_text` 去除全部空白后，是引用块文本的连续子串；
- 没有可靠 bbox 时使用 `null`，不生成虚假坐标；共享 bbox 固定为 `origin="top_left"`、`unit="normalized_1000"`，坐标范围 0..1000。

`verify_match_evidence` 额外要求非 `missing`/`pending_review` 状态至少有一条证据。伪造、改写或跨页拼接原文会抛出 `EvidenceValidationError`。

### 2.3 解析输出契约

- `ParsedDocument`：`document_id`、`file_name`、`document_role`、`material_type`、`page_count`、`pages[]`、`parser: ParseMetadata`、`warnings[]`。
- `ParsedPage`：`page_number`（>=1）、`printed_page_number`（可空）、`text`、`needs_ocr`、`blocks[]`、`warnings[]`。
- `ParsedBlock`：`block_id`、`page_number`、`block_type`（`text`/`heading`/`list`/`table`/`other`）、`text`、`bbox`、`lines[]`、`table`（可空）、`warnings[]`。
- `ParseMetadata`：`provider`、`version`、`mode`（`local`/`remote`）、`external_processing_used`、`duration_ms`、`raw_output_path`。

校验强制页码从 1 连续到 `page_count`、页数等于 `page_count`、文档内 `block_id` 唯一、页内块页码一致；缺页、跳页、重复 block 不得静默通过。

### 2.4 核心枚举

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

### 2.5 匹配状态不变量

- `missing` 只表示当前上传材料集中未找到证据，`evidence` 必须为空。
- 非 `missing`/`pending_review` 的匹配至少需要一条有效证据，否则降级为 `pending_review`。
- `partially_matched`、`mismatch`、`expired`、`pending_review` 必须 `requires_human_review=true`。
- 任一规则 `fail` 时状态不得为 `matched`，且必须要求人工复核。
- `expired` 必须有失败的确定性证书有效期规则支撑；模型自报 `expired` 但没有失败规则时降级为 `pending_review`。
- `matched` 的所有规则结果必须为 `pass`（没有规则时允许）。
- 匹配结果必须带有 `provider`、`model`、`prompt_version`、`provider_run_id`，用于区分来源和关联调用审计。

## 3. 分析流水线

### 3.1 任务状态机与执行方式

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

任意执行中状态可进入 `failed`；活动状态可在心跳超时恢复时回到 `queued`（`attempt+1`，清空 `current_step`/`completed_at`）。

实现上的执行顺序：

1. Worker 先执行解析阶段，逐份文档解析并保存 `ParsedDocument` 快照；
2. 解析全部完成后，加载项目、招标文件、企业材料和已保存的数据策略，构造 `AnalysisInput`；
3. `AnalysisEngine.analyze` 完成要求提取、材料事实提取、证据检索、匹配、规则校验、风险与待办生成；
4. Worker 对整包结果做契约校验和所有证据引用回查；
5. 校验通过后，按状态机依次落库要求、ProviderRun、匹配、风险与待办，并推进任务状态。

因此，解析阶段的解析快照是逐文档落库的；其余步骤在引擎内计算完成后，再按阶段校验并持久化，界面上的步骤完成时间对应各阶段的提交时间。

`AnalysisJob` 字段：`id`、`project_id`、`status`、`current_step`、`base_date`、`attempt`、`error_code`、`error_message`、`created_at`、`started_at`、`heartbeat_at`、`completed_at`、`step_completed_at`。其中 `base_date` 不填时默认取任务创建当天。

### 3.2 文档解析

入口：`app.services.parsing.service.DocumentParsingService`，本地解析器为 `PdfplumberParser`。

路由规则：

1. 普通文本 PDF 先走本地 pdfplumber；
2. 如果页面没有文本层且含图片（`page_no_text_layer` warning），说明可能是扫描页，需要 MinerU；
3. 文档 ID 在 `MINERU_FORCE_REMOTE_DOCUMENT_IDS` 中时直接走 MinerU；
4. 任何 MinerU 路由在调用前都必须通过 `ensure_external_processing_allowed(document, target="mineru")`；
5. 未配置 MinerU 或未授权时明确失败或转人工，不会伪造成功，也不会用本地不完整结果冒充远程成功结果。

本地解析输出物理页码、文本 block、行级 block、表格、可用 bbox 和 OCR/空白页/表格 warning。远程 MinerU 由 `providers/mineru` 负责上传、轮询、下载、解析结果适配，并统一转换成共享 `ParsedDocument`。

上传阶段本身校验：`.pdf` 扩展名、`%PDF-` 文件头、文件大小上限（默认 50MB）、非空文件、项目内重复 SHA-256。上传接口只保存文件和元数据，不在此阶段解析。

### 3.3 要求提取

实现：`AnalysisEngine._extract_requirements`，Prompt 位于 `backend/prompts/select_requirement_candidates_v1.txt` 和 `extract_requirements_v1.txt`。

两阶段流程：

1. **候选块选择**：把招标文件 block 按约 12000 字符分块，让模型从每块中选出可能含投标要求的 `block_id`。如果模型返回的 ID 全是编造的，会回退到整块，避免静默丢失要求；如果返回空集合，则跳过该块。
2. **原子要求提取**：把候选块再分块，要求模型输出结构化 `RequirementDraft`。每条要求必须给出类别、是否强制、来源页码、引用块和连续原文。

提取后的确定性后处理：

- 校验 `document_id` 必须属于招标文件，引用的 block 必须出现在本次输入中；
- 通过 `verify_evidence_ref` 回查原文，不通过的草稿直接丢弃并记录诊断；
- 评分项强制修正为非强制（`mandatory=false`），原文或描述带评分措辞但类别不是 `scoring` 的也会被归一化为评分项；
- 复合句按确定性标点规则拆成多条连续子要求，并加“拆分N”后缀；
- 每条要求生成稳定 ID（基于项目、招标文档、页码和规范化原文），重复项跳过；
- 附加页码、block、表格 warning 等 `extraction_warnings`。

当前 Prompt 版本：候选选择 `select_requirement_candidates_v1`，要求提取 `extract_requirements_v1`。

### 3.4 企业材料事实提取

实现：`AnalysisEngine._extract_materials`，Prompt 为 `extract_material_facts_v2.txt`，模型输出由严格 Schema（`extra="forbid"`）约束。

每份企业材料按 block 分块，提取：

- 企业身份：`company_name`、`credit_code`、`legal_representative` 及 `identity_evidence`；
- `certificates`：证书类型、标准、编号、持有人、有效期等；
- `projects`：项目名称、甲方/乙方、合同签订日期、金额等；
- `personnel`：人员及证书信息；
- `financial_reports`：财务报告信息；
- `technical_parameters`：技术参数；
- `notes`。

**无证据不保留**：每条事实必须带可回查的 `EvidenceRef`，且属于当前材料文档；引用无法通过校验的事实会被丢弃，身份信息没有有效证据时也会清空。多个分块的提取结果按字段合并，身份字段取第一个非空值，列表直接拼接。

### 3.5 证据检索

实现：`app.services.analysis.retrieval.EvidenceIndex`，使用 `rank_bm25.BM25Plus`。

设计目标：不让模型遍历无关全库，同时不默认引入向量库。

检索步骤：

1. **限定范围**：只查当前 `project_id` 的企业材料，绝不跨项目；
2. **材料类型过滤**：根据要求文本中的关键词（营业执照、财务、纳税社保、信用、业绩、人员、认证、技术参数等）推断允许的 `MaterialType` 集合；跨文档主体一致性类要求允许全部类型；
3. **强短语约束**：如果要求包含“营业执照、ISO27001、显存带宽、项目经理、投标保证金”等强领域短语，候选必须命中至少一个对应强短语/编号，避免只靠“认证证书/管理体系”等模板词误召回；
4. **排序**：对中文使用字符二元组、英文和数字使用完整 token，并补充 ISO 标准与中文体系名的领域等价词；把材料文本、文件名、材料类型和结构化事实摘要一起建立索引，按 BM25 分数排序；
5. **返回 top-k**：默认 `top_k=6`，低于最小分数的候选不返回。

如果没有召回任何候选，匹配阶段直接生成 `missing`，不调用 LLM。检索代码中仍保留材料类型规则和强短语表，扩展材料类型时应同步更新并补测试。

### 3.6 匹配与状态归一化

实现：`AnalysisEngine._match_requirements`、`app.services.analysis.matching`，Prompt 为 `match_evidence_v1.txt`。

对每条要求：

1. **提交类要求**：`category=submission` 不走企业材料语义匹配，直接记录零调用的 `deterministic_router / manual_submission_route` ProviderRun，状态为 `pending_review`。
2. **无候选**：直接生成 `missing`，记录零调用的 `deterministic_retrieval / bm25_no_candidates` ProviderRun。
3. **有候选**：把要求、相关警告和 top-k 候选块发送给 LLM，要求只依据候选块输出状态、理由和证据引用。
4. **引用二次过滤**：`filter_candidate_evidence` 会丢弃无法在解析结果中回查、不在候选集合内、不属于当前材料或原文超出候选块文本的引用。
5. **确定性规则**：根据通过过滤后的证据文档 ID 运行规则（见 3.7）。
6. **状态归一化**：`normalize_match_status` 综合模型建议、证据、规则和否定语境修正最终状态：
   - `missing` 却带证据 → `pending_review`；
   - 非 `missing`/`pending_review` 但没有有效证据 → `pending_review`；
   - 有失败规则 → 按规则类型覆盖状态（主体一致性失败 → `pending_review`；证书有效期失败 → `expired`；其他失败 → `mismatch`），并要求人工复核；
   - 模型给出 `expired` 但没有失败规则 → `pending_review`；
   - 拟判 `matched` 但证据含否定/缺失语境（如“未附中标通知书”“未包含人员配置章节”）→ `partially_matched`，并要求人工复核；
   - 拟判 `matched` 但存在未通过规则，或来源解析块带表格/版面 warning → `pending_review`。
7. **单条调用失败不拖垮整个任务**：匹配阶段某条要求调用 LLM 最终失败时，该条转为 `pending_review` 并保留失败的 ProviderRun；要求提取或材料提取阶段调用失败会使整次分析失败。
8. **重新匹配的 Provider**：如果引擎通过 `match_requirements` 只重跑匹配（评测使用），也会重新执行证据过滤、规则和归一化。

### 3.7 确定性规则

实现：`app.services.analysis.rules.evaluate_rules`。规则是纯 Python，不调用模型；不适用时返回空，不生成误导性的 `undetermined`。

| 规则 | 触发 | 判定 |
|---|---|---|
| `certificate_validity` | 要求文本含证书/认证/体系/ISO/许可证/资质/有效期等，且证据材料提取到带有效期的证书 | 证书 `valid_until` 与基准日期比较；全部过期则 `fail`，存在有效证书则 `pass`；若要求指定 ISO 编号，只检查对应编号证书 |
| `company_name_consistency` | 该项目存在营业执照提取出的登记名称，且证据材料出现企业名称、信用代码、业绩乙方、证书持有人等 | 以营业执照登记名称/信用代码为基准，比较其他材料主体信息；不一致则 `fail` |
| `project_date_threshold` | 业绩/合同/项目类要求中出现“自 YYYY 年 M 月 D 日起/以来”等日期门槛，且证据业绩有签订日期 | 存在签订日期不早于门槛的业绩则 `pass`，否则 `fail` |
| `amount_threshold` | 要求中出现“不低于/不少于/至少/≥/>= X 万元”，且证据业绩有金额 | 证据中合同金额合计与阈值比较，低于阈值则 `fail` |

规则结果记录 `rule_type`、`result`、`reason`、`inputs`，`provider` 固定为 `deterministic_rule`。规则失败不能显示为 `matched`。

### 3.8 风险与待办

实现：`AnalysisEngine._generate_risks_and_tasks`。

每条非 `matched` 的匹配生成一条 `Risk` 和一条 `Task`：

| 匹配状态 | 风险类型 | 严重级别 | 待办优先级 |
|---|---|---|---|
| `missing` | `missing_evidence` | 强制资格类为 `high`，其余为 `medium` | high / medium |
| `expired` | `certificate_expired` | `critical` | high |
| `mismatch` | `requirement_mismatch` | `high` | high |
| `partially_matched` | `partial_match` | `medium` | medium |
| `pending_review` | `pending_review` | `medium` | medium |

缺失类风险的文案明确使用“当前上传材料集中未找到证据，不代表企业实际不具备”的语义。风险与待办 ID 使用稳定哈希，重复执行不会生成重复项。

### 3.9 持久化、恢复与幂等

- 单 Worker 轮询 `queued` 任务，先原子认领再处理，避免多 Worker 重复认领；当前设计按**单 Worker**部署。
- 阶段状态和中间结果分阶段提交，避免单个长事务。
- 解析阶段每份文档保存 `ParsedDocument` 快照并更新 `parse_status`；解析失败时文档状态记为 `failed`，未授权远程解析则记为 `requires_manual_review`。
- 心跳字段 `heartbeat_at` 在阶段边界更新，且分析期间有独立心跳线程每 15 秒刷新；引擎通过 progress 回调在各子阶段开始时推进 `current_step`。`recover_stale_jobs` 会把心跳超时的活动任务重排为 `queued` 并增加 `attempt`；达到 `WORKER_MAX_ATTEMPTS` 后标记 `failed`（`heartbeat_timeout`）。
- 节点存档续跑：解析快照按文档保存（已解析文档直接跳过重解析）；`extracting_requirements` 完成后要求与该阶段 provider runs 立即落库；`extracting_materials` 完成后材料事实提取结果存入 `analysis_jobs.material_extractions`；`matching` 按每 10 条要求一批落库匹配结果与 runs。Worker 中断后恢复时按已存档内容跳过对应阶段（匹配只补未匹配的要求），风险/待办为确定性本地计算，恢复时重算后落库。无分阶段接口的分析器（演示桩等）仍走整段批量路径（无存档）。
- 暂停/继续：`POST /projects/{id}/analysis/pause` 置 `pause_requested`，Worker 在解析文档间、引擎分块/逐条进度回调与各阶段边界检查并抛 `PauseRequested`，落为 `paused` 状态（保留 `current_step` 作恢复点，已完成存档不丢）；`POST .../analysis/resume` 清除标志并把 `paused` 转回 `queued`（不增加 attempt、不清存档），随后按存档续跑。任务进行中（已置暂停标志）或无已暂停任务时 resume 返回 409；已暂停时不能新建分析任务。
- 要求、匹配、风险、待办使用确定性 ID，项目级结果在落库时替换/幂等写入，重复执行不会产生重复结果。
- 安全错误映射：`ExternalProcessingDenied` → `external_processing_denied`；Provider 未配置 → `provider_not_configured` / `analysis_provider_not_configured`；解析阶段异常 → `parsing_failed`；其他分析异常 → `analysis_failed`。API 和任务只保存安全错误信息，不返回堆栈或密钥。

## 4. Provider 与数据外发

### 4.1 数据外发闸门

实现：`app.core.policy.ensure_external_processing_allowed`。

每个文档保存：

- `data_origin`：`public_real` / `synthetic` / `user_upload`；
- `external_processing_allowed`：布尔值，默认 `false`；
- `external_processing_note`：允许外发时必须非空。

规则：

1. `public_real` 不自动允许外发。
2. 配置 API Key 不等于允许外发。
3. MinerU 和 LLM 发网络请求前分别检查闸门，未授权抛出 `ExternalProcessingDenied`，不产生网络调用。
4. `AnalysisEngine` 在分析前对所有文档做 preflight；未授权文档会导致零 LLM 调用并失败。
5. `ParseDocumentInput` 强制 `data_policy` 与文档自身保存的策略字段一致，防止调用方用单独参数绕过。
6. 日志、异常和 API 响应不记录完整原文、Authorization、API Key 或 Cookie；`Settings` 中密钥使用 `SecretStr`。

### 4.2 LLM Provider

实现：`app.providers.llm.provider.OpenAICompatibleProvider`。

- 读取 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`、`LLM_TIMEOUT_SECONDS`、`LLM_MAX_RETRIES`；
- 请求 `{base_url}/chat/completions`，`temperature=0`，非流式；
- 可选下发 `enable_thinking`（`LLM_ENABLE_THINKING`）和 `reasoning_effort`（`LLM_REASONING_EFFORT`），留空则不发送，兼容不接受扩展字段的网关；
- 每次调用前再次对 `source_documents` 执行 LLM 外发闸门；
- 输出必须是 JSON 对象并通过严格 Pydantic Schema 校验；
- 超时、传输错误、可重试 HTTP 状态（408/409/425/429/500/502/503/504）以及格式/Schema 失败在重试预算内有限重试，带短暂退避；不无限重试，不自动切换备用模型；
- `LLM_BACKUP_MODEL` 仅预留手动切换/后续 A/B，不自动 fallback。

### 4.3 MinerU Provider

目录：`backend/app/providers/mineru/`。

- 通过 `MINERU_API_URL`、`MINERU_API_KEY` 配置；
- 客户端负责上传、轮询、下载远端解析结果，适配器转换为共享 `ParsedDocument`；
- MinerU 原始 0-based `page_idx` 在适配层转成 1-based `page_number`，原始坐标标准化为共享 bbox 契约；
- 轮询间隔和最大轮询次数可配，超时和错误有有限重试；
- 只有解析路由判定需要远程（扫描页/强制远程）且文档明确授权外发时才调用；
- 远程失败直接暴露错误并转失败/人工，不用本地部分结果掩盖。

### 4.4 ProviderRun 审计

`provider_runs` 记录每次 Provider 调用（包括确定性路由/检索的零调用记录）：

- 字段：`id`、`provider`、`model`、`prompt_version`、`input_hash`、`output_hash`、`call_count`、`token_usage`、`latency_ms`、`success`、`error_code`、`error_message`、`project_id`、`analysis_job_id`、`created_at`；
- 哈希为 SHA-256；默认只保存哈希和运行元数据，不保存完整 Prompt/Response 原文；
- 失败运行必须有安全 `error_code`/`error_message`；
- 匹配结果通过 `provider_run_id` 引用对应记录。

### 4.5 运行模式与演示边界

| 模式 | 后端 `DEMO_MODE` | 前端 `NEXT_PUBLIC_DEMO_MODE` | 数据来源 |
|---|---|---|---|
| 真实模式 | `false` | `false` | 真实 API、pdfplumber、真实 LLM、可选真实 MinerU |
| API/Worker 演示 | `true` | `false` | 真实 API、数据库和 Worker，解析与分析使用 `contract_stub` |
| 纯前端 Fixture | 任意 | `true` | 前端内置只读契约示例，不请求后端 |

- 真实模式调用失败时不自动退回 Mock/Stub。
- 只有显式 `DEMO_MODE=true` 才允许 `contract_stub`；输出带 `provider=contract_stub` 标识，不冒充真实模型结果，也不用于模型评测。
- Fixture 模式只在 `NEXT_PUBLIC_DEMO_MODE=true` 时懒加载 `src/fixtures/complete_analysis.json`，上传和分析只读，人工复核只改本地状态，刷新恢复初始值。
- `NEXT_PUBLIC_*` 是构建期配置，修改后必须重新构建前端；`DEMO_MODE` 修改后需要重建/重启 backend 和 worker。

## 5. 配置参考

配置模板：根目录 `.env.example`（Compose 与后端共用）和 `frontend/.env.example`。`.env` 已被忽略，禁止提交真实密钥。

### 5.1 后端与数据库

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DEMO_MODE` | `false` | `true` 才允许默认 Contract Stub |
| `LOG_LEVEL` | `INFO` | 后端日志级别 |
| `POSTGRES_USER/PASSWORD/DB` | 本地开发值 | Compose 数据库初始化与连接共用配置 |
| `POSTGRES_HOST` | `localhost` | 本机运行地址；Compose 内自动覆盖为 `postgres` |
| `POSTGRES_PORT` | `5432` | 宿主机 PostgreSQL 端口映射 |
| `DATABASE_URL` | 本地 psycopg URL | SQLAlchemy 连接串；Compose 内自动覆盖 |
| `UPLOAD_DIR` | `data/uploads` | 上传文件目录；容器内为 `/app/data/uploads` |
| `MAX_UPLOAD_BYTES` | `52428800` | 单文件上传大小上限（50MB） |
| `CORS_ORIGINS` | `http://localhost:3000` | 逗号分隔的前端来源 |

### 5.2 LLM

| 变量 | 是否必需 | 说明 |
|---|---|---|
| `LLM_BASE_URL` | 真实分析必需 | OpenAI 兼容 API 根地址，Provider 追加 `/chat/completions` |
| `LLM_API_KEY` | 真实分析必需 | 只放在本地 `.env` 或密钥管理系统 |
| `LLM_MODEL` | 真实分析必需 | 主模型 API ID，不是展示名称 |
| `LLM_BACKUP_MODEL` | 否 | 仅预留手动切换/后续 A/B，不自动 fallback |
| `LLM_TIMEOUT_SECONDS` | 否 | 单次请求超时，默认 60 秒 |
| `LLM_MAX_RETRIES` | 否 | 超时、传输错误和部分 HTTP 状态的有限重试，默认 2 |
| `LLM_ENABLE_THINKING` | 否 | 部分兼容网关的思考开关；留空不下发 |
| `LLM_REASONING_EFFORT` | 否 | Provider 特定 reasoning effort，例如支持时可填 `none` |

主备模型都应通过同一套 Ground Truth 评测后再决定，当前不做实时多模型投票或自动切换。

### 5.3 MinerU 与 Worker

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MINERU_API_URL` | 空 | MinerU v4 API 根地址 |
| `MINERU_API_KEY` | 空 | MinerU Bearer Token |
| `MINERU_TIMEOUT_SECONDS` | `120` | 单请求超时 |
| `MINERU_MAX_RETRIES` | `2` | 有限重试次数 |
| `MINERU_POLL_INTERVAL_SECONDS` | `5` | 轮询间隔 |
| `MINERU_POLL_MAX_ATTEMPTS` | `60` | 最大轮询次数 |
| `MINERU_FORCE_REMOTE_DOCUMENT_IDS` | 空 | 可选的逗号分隔文档 ID，强制走 MinerU；仍需文档外发许可 |
| `WORKER_HEARTBEAT_TIMEOUT_SECONDS` | `600` | 活动任务心跳超时阈值 |
| `WORKER_MAX_ATTEMPTS` | `2` | 心跳恢复的最大尝试次数 |
| `WORKER_POLL_INTERVAL_SECONDS` | Worker 配置默认值 | 本机 Worker 轮询间隔 |

普通带文本层 PDF 不配置 MinerU 也可本地解析。扫描页或被强制远程的文档需要 MinerU 配置和显式外发许可，否则明确失败或转人工。

### 5.4 前端

| 变量 | 默认值 | 说明 |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | 浏览器访问的后端 API 地址 |
| `NEXT_PUBLIC_DEMO_MODE` | `false` | 只有显式 `true` 才加载只读 Fixture |

## 6. API 概览

统一前缀：`/api/v1`。完整定义可在运行后查看 <http://localhost:8000/docs>。

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/projects` | 创建项目 |
| `GET` | `/projects` | 项目列表 |
| `GET` | `/projects/{project_id}` | 项目详情及文档概况 |
| `POST` | `/projects/{project_id}/documents` | multipart 上传 PDF 与数据策略 |
| `GET` | `/projects/{project_id}/documents` | 文档和解析状态 |
| `POST` | `/projects/{project_id}/analysis` | 创建分析任务；已有活动任务返回 409 |
| `GET` | `/projects/{project_id}/analysis` | 当前分析状态 |
| `GET` | `/projects/{project_id}/requirements` | 要求列表 |
| `GET` | `/projects/{project_id}/matches` | 匹配结果，支持状态/风险筛选 |
| `GET` | `/projects/{project_id}/risks` | 风险列表 |
| `GET` | `/projects/{project_id}/tasks` | 待办列表 |
| `POST` | `/matches/{match_id}/review` | 保存人工复核 |
| `GET` | `/health` | 健康检查（含数据库连通性，不暴露密钥） |

上传支持独立 multipart 字段，也支持 `metadata` JSON 字段。独立字段包括：

- `file`
- `data_origin`：`public_real` / `synthetic` / `user_upload`
- `document_role`：`tender` / `enterprise_material`
- `material_type`：企业材料必填，招标文件禁止传
- `external_processing_allowed`：默认 `false`
- `external_processing_note`：允许外发时必填

约束与语义：

- 每个项目仅支持一份招标文件；创建分析前必须有招标文件；活动任务存在时再次创建返回 `409 analysis_already_active`。
- 创建新分析任务会先清空该项目上一轮分析结果，再入队；`base_date` 未传时取当天。
- 匹配列表支持 `status`、`risk`/`severity` 筛选；风险列表支持 `severity`；待办支持 `status`。
- 错误响应统一为 `{ "code": "稳定错误码", "message": "安全可展示信息", "details": {...} | null }`，不返回堆栈或密钥。
- 项目级数据隔离：项目 A 不能通过 API 读取项目 B 的要求、证据、匹配、风险或待办。

## 7. 本地开发与测试

### 7.1 后端

要求 Python 3.12（项目已在 conda 环境验证）和 uv。

```bash
# 创建并激活 Python 3.12 环境
conda create -y -n tendermind python=3.12
conda activate tendermind

# 安装锁定依赖
cd backend
uv pip install --python "$(command -v python)" -e ".[dev]"

# 启动 PostgreSQL（在仓库根目录执行）
cd ..
docker compose up -d postgres

# 执行迁移并启动 API
cd backend
alembic upgrade head
PYTHONPATH=. uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

另一个已激活 `tendermind` 环境的终端启动单 Worker：

```bash
cd backend
PYTHONPATH=. python -m app.worker
```

只跑一轮：

```bash
PYTHONPATH=. python -m app.worker --once
```

### 7.2 前端

要求 Node.js `>=20.9.0`（当前实测 Node.js 24）和 npm。

```bash
cd frontend
npm ci

if [ ! -f .env.local ]; then
  cp .env.example .env.local
fi

npm run dev
```

本地后端默认允许 `http://localhost:3000`。如果修改前端端口或部署地址，请同步调整 `CORS_ORIGINS` 和 `NEXT_PUBLIC_API_BASE_URL`。

### 7.3 测试与迁移检查

```bash
# 后端（先启动 postgres）
cd backend
python -m pytest tests -q
ruff check .
ruff format --check .

# 前端
cd frontend
npm test
npm run typecheck
npm run build

# 迁移与 ORM 一致性
docker compose exec backend alembic check
```

API/Worker 测试使用真实 PostgreSQL，不降级为 SQLite；可用 `TEST_DATABASE_URL` 指定独立测试库。修改共享契约后需要同步导出 JSON Schema：

```bash
python backend/scripts/export_contract_schemas.py
```

### 7.4 数据集校验

```bash
# 完整校验；需要本地真实 PDF（data/seed/tenders/raw、data/seed/materials/real）
python3 experiments/dataset/validate.py

# 未下载真实 PDF 时，仅校验 JSON 和合成材料
python3 experiments/dataset/validate.py --allow-missing-raw
```

真实原始 PDF 默认不入库，重新获取方式和 SHA-256 见 [data/seed/README.md](../data/seed/README.md)。

## 8. 评测与验收

以下命令会使用真实本地样本或真实外部服务。执行外部评测前必须确认招标文件、合成材料和使用目的允许外发。未传 `--allow-external` 的真实脚本会以退出码 2 拒绝执行。

### 离线就绪检查

```bash
PYTHONPATH=backend python evaluation/ai_matching/run_evaluation.py --check
```

检查 Prompt 版本、25 条 Ground Truth 原文回查、10 个匹配案例和 9 份合成材料标记，不发起模型调用。

### 本地 pdfplumber 评估

```bash
PYTHONPATH=backend python evaluation/parsing/evaluate_local_tender_001.py
```

### 真实 LLM 同题评测

```bash
PYTHONPATH=backend python evaluation/ai_matching/run_evaluation.py \
  --run --allow-external --runs 1
```

如需重复稳定性或备用模型对比，调整 `--runs` 和模型配置。真实输出写入被忽略的 `evaluation/ai_matching/outputs/real/`，提交文档只保留脱敏聚合指标。

### 真实 MinerU 对照

```bash
PYTHONPATH=backend python evaluation/parsing/evaluate_real_mineru.py --allow-external
```

真实 ZIP 和完整解析输出只保存在被忽略的 `data/tmp/`。

### 当前验收摘要

截至 2026-12-21，Phase 1 已完成真实垂直闭环验收：

- 真实公开招标文件 `tender_001` 与 9 份合成企业材料通过 FastAPI、PostgreSQL、单 Worker 和真实 LLM 完整分析；
- 真实 MinerU 完成 73 页对照解析，共享输出包含 616 个有效 block、42 个表格；
- 真实模型同题评测完成一次：51 次真实调用全部成功，25 条抽样 Ground Truth 命中 23 条，10 个匹配案例状态全部符合预期；
- 主项目数据库中的要求、匹配和风险证据均通过独立回查；
- 单次模型结果不代表长期稳定性，备用模型尚未完成对比评测。

完整指标、限制和验收证据见 [Phase 1 真实闭环最终验收报告](delivery/phase1/PHASE_1_ACCEPTANCE.md)。

## 9. 已知限制与后续方向

当前限制：

- 真实主模型只完成一次正式评测，备用模型未评测，不能据此宣称长期稳定或完成多模型 A/B。
- 模型额外提取要求较多，25 条抽样 Ground Truth 不能覆盖全部合理要求，额外结果仍需人工抽查。
- MinerU 有少量 OCR 字符差异，严格证据契约会拒绝无法回查的引用。
- 合成 PDF 水印字符可能混入主体名称，确定性规则会因此转人工复核。
- 单 Worker 部署（心跳线程与分阶段存档已实现，见 3.9；仍不按多 Worker 并发部署）。
- 跨页要求不能由单个 `EvidenceRef` 拼接，当前会拒绝或转人工。
- 尚未实现登录、多租户、复杂权限、完整商业 SaaS 和自动提交投标。
- 前端暂无 PDF 页面渲染、文本高亮、bbox 叠加、报告导出；文件仅支持 PDF。

Phase 2 候选方向：

- PDF 页面渲染、文本高亮和 bbox 叠加；
- 报告导出与完整证据索引；
- DOCX/XLSX、更多低质量扫描件和复杂表格；
- pgvector/Embedding 与 BM25 混合召回对照；
- 重复模型评测、备用模型对比和额外要求人工抽样复核；
- 演示预置项目、故障演练、权限和私有部署治理。

## 10. 检索默认配置、诊断接口与远程原型开关

详细依据：检索评测规范 [retrieval/EVALUATION.md](retrieval/EVALUATION.md)、P2 方案 A 报告 [retrieval/P2_SCHEME_A.md](retrieval/P2_SCHEME_A.md)、质量监控方案 [retrieval/QUALITY_MONITORING.md](retrieval/QUALITY_MONITORING.md)。本节仅记录当前代码事实：

- **生产默认检索是 P2 方案 A（`scheme_a_v1`）**：`backend/app/services/analysis/engine.py` 以 `PRODUCTION_RETRIEVAL_CONFIG` 构造 `EvidenceIndex`。策略要点——强词改为软覆盖回退（覆盖率 ≥0.5 加小 boost，不再整份文档硬门槛）、材料类型改为排序先验加受控越界回退、确定性结构化（数字/字段短语）小幅加分、可选同页相邻 block 上下文扩展、按 `(document_id, block_type)` 多样性选取后 backfill。`RetrievalConfig.baseline()` 保留原始 P0 硬过滤行为供离线对照。每次分析记录 `config_hash` 与逐要求 trace（过滤计数、通道命中、排序原因），trace 不含原文片段。
- **检索诊断持久化**：worker 在分析后把逐要求诊断写入 `retrieval_diagnostics` 表（migration `0003_retrieval_diagnostics`，同一 job 重跑幂等替换），只读接口为 `GET /projects/{project_id}/retrieval-diagnostics`（可选 `analysis_job_id` / `requirement_id` 过滤）。离线只读质量报告器见 `evaluation/retrieval/tools/monitor_retrieval_quality.py`，口径见质量监控文档实现附录。
- **上传预检**：PDF 在落盘前真实打开校验，加密/损坏/零页直接拒绝且不留残留文件；页数上限由 `MAX_PDF_PAGES`（默认 500）控制，见 §5 配置参考。
- **P3 原型未进生产路径**：`backend/app/services/retrieval/`（本地 embedding、混合检索、向量索引、远程 SiliconFlow embedding/reranker）仅供离线评测工具与测试引用，生产分析引擎零引用。远程开关 `REMOTE_EMBEDDING_ENABLED` / `REMOTE_RERANKER_ENABLED` 默认 `false`；启用仍须逐文档通过独立外发许可闸门（target=`embedding`/`reranker`，与 `llm`/`mineru` 许可互不继承），见 §4。

## 11. 文档索引

| 文档 | 内容 |
|---|---|
| [README](../README.md) | 项目介绍、部署运行、使用指南、常见问题 |
| [架构与共享契约](architecture/ARCHITECTURE.md) | 技术决策、数据策略、Schema、状态机、API 和端口 |
| [Phase 1 开发计划（历史归档）](archive/development/PHASE_1_PLAN.md) | 计划目标、任务拆分、验收标准与完成定义 |
| [Phase 1 最终验收](delivery/phase1/PHASE_1_ACCEPTANCE.md) | 真实模型、MinerU、数据库、Worker 和容器实测结果 |
| [前端说明](../frontend/README.md) | 前端运行、真实 API/Fixture 边界与测试 |
| [种子数据集说明](../data/seed/README.md) | 数据来源、合成材料、标注口径、下载与哈希 |
| [模型评测报告](../evaluation/ai_matching/REPORT.md) | 真实模型指标、方法、限制和主备模型说明 |
| [解析评估报告](../evaluation/parsing/REPORT.md) | pdfplumber 与真实 MinerU 对照 |
| [项目计划书（背景文档）](PROJECT_PLAN.md) | 产品目标与整体规划 |
| [生产化改进路线（当前主计划）](PRODUCTION_IMPROVEMENT_PLAN.md) | 当前 H0 演示重点与赛后 P0–P6 路线 |
| [检索评测规范](retrieval/EVALUATION.md) | P0 标注规范、指标定义与许可边界（权威版本） |
| [P2 方案 A 报告](retrieval/P2_SCHEME_A.md) | 轻依赖检索逐项实验与生产默认依据 |
| [探索任务入口（历史归档）](archive/exploration/README.md) | 早期数据、开源、解析、AI 和 Mini Demo 探索 |
