# TenderMind

**让招标文件里的每一条要求，都能找到出处、对上材料、说清结论。**

TenderMind 是一个面向中文招投标场景的智能符合性分析工作台。你只需要上传一份招标文件和若干企业材料，它就会帮你梳理要求、匹配证据、检查硬性条件，并把缺失、过期、冲突和需要人工判断的地方整理出来。

投标前真正耗时的，往往不是“把 PDF 读一遍”，而是：

- 几十上百页的招标文件里，到底有哪些资格、商务、技术、评分和提交要求？
- 营业执照、证书、业绩合同、人员材料、财务报告和技术方案，哪一份能证明哪一条？
- 证书有没有过期？企业名称和信用代码是否一致？合同日期、金额达不达标？
- 哪些材料没找到、哪些互相矛盾，接下来该补什么、谁来确认？

TenderMind 把这些事情串成一条完整的流程：

```text
上传 PDF → 自动解析 → 提取要求与材料事实 → 检索并匹配证据 → 规则校验 → 风险待办与人工复核
```

它不追求让模型“直接给一个像样的答案”。每一条自动结论都要能回到原始文件、物理页码和文本块；证据不足、规则冲突或版面不可靠时，系统会明确转人工，而不是编造结论。


> **目录**
>
> - [项目说明](#项目说明)
> - [核心亮点](#核心亮点)
> - [部署与运行](#部署与运行)
> - [使用指南](#使用指南)
> - [运行模式](#运行模式)
> - [常见问题](#常见问题)
> - [当前边界](#当前边界)
> - [深入文档](#深入文档)


## 项目说明

**解决什么问题。** 投标前最耗时、最容易漏项的不是“读一遍招标文件”，而是把几十上百页招标要求逐条拆开后，逐一在营业执照、资质证书、业绩合同、人员与财务材料中找对应证据，并核对证书是否过期、主体名称与统一社会信用代码是否一致、合同日期与金额是否达标。人工做这件事慢、易漏、且结论难以复核；直接把全文丢给大模型又会产生无法回查的“像样答案”。TenderMind 要解决的正是这条可审计的符合性链路：每条要求有出处、每份证据能定位、每个硬条件由规则判定、每个不确定项进入人工复核。

**怎么做的（主线概括）。** 上传招标文件和企业材料后，系统先把 PDF 解析成带页码的文本块，从招标文件里拆出一条条原子要求，再抽取企业材料中的事实证据；接着在当前项目的材料中检索候选证据，让模型只在候选片段里判断是否满足，最后用确定性规则核验证书有效期、主体一致性和业绩日期/金额门槛。未满足、过期、冲突或拿不准的结果会生成风险与待办，进入人工复核闭环，而不是由模型直接下结论。

在主线之下，项目没有让大模型一次读完所有文件直接生成答案，而是把判断拆成“可标准化的解析结果 + 可回查的证据块 + 受限的模型判断 + 确定性的规则与状态归并”，由一条可恢复的任务流水线串起来：

```text
浏览器（Next.js 工作台）
      │  REST + 任务状态轮询
      ▼
FastAPI 后端 ──► PostgreSQL（项目/文档/任务/结果/复核） + data/uploads（PDF）
      │  只建任务，不在请求线程里分析
      ▼
单 Worker（状态机：queued → parsing → extracting_requirements → extracting_materials
           → retrieving_evidence → matching → checking_rules → completed）
      │
      ├─ 1. 解析标准化：pdfplumber 本地优先；扫描页/复杂版面按授权转 MinerU
      │     统一输出 ParsedDocument：物理页码、block_id、bbox、表格与解析 warning
      ├─ 2. 要求提取：先让模型选候选 block，再抽取原子 Requirement
      │     确定性后处理：引用回查、评分项归一、复合条款拆分、稳定 ID 去重
      ├─ 3. 材料事实：严格 JSON Schema 抽取企业身份/证书/业绩/人员/财务/技术参数
      │     每条事实必须带可回查 EvidenceRef，校验失败的事实直接丢弃
      ├─ 4. 证据检索：仅在当前项目企业材料内召回（按材料类型/强短语约束 + BM25；
      │     增强档叠加向量 + RRF + 重排），只把 top-k 候选交给下一步
      ├─ 5. 受限匹配：模型只能在候选片段内选证据并给状态/理由
      │     引用二次回查（文档/页码/block/连续原文），伪造或越界引用被过滤
      ├─ 6. 规则校验：证书有效期、名称/信用代码一致性、业绩日期/金额阈值由纯 Python
      │     规则判定；失败规则覆盖模型结论，规则失败绝不显示为 matched
      └─ 7. 状态归一化与闭环：无证据/冲突/解析告警/调用失败 → pending_review；
            非 matched 生成风险与待办；复核状态与备注写入数据库
```

**各环节具体做法。**

- **解析与证据契约**：普通文本型 PDF 走本地 `pdfplumber`，无文本层的扫描页在文档级外发授权通过后转 MinerU；两种解析器统一适配为带 1-based 物理页码、block、bbox、解析警告的 `ParsedDocument`，缺页、跳页、重复 block 会被校验拦截，不会静默进入下游。
- **要求提取两阶段**：先把招标文件按约 12000 字符切块，让模型筛选可能含要求的 `block_id`（返回 ID 全部不可信时回退整块，避免丢要求）；再抽取带类别、强制性、页码、引用块和连续原文的原子要求。随后用确定性代码剔除引用回查失败的草稿、把评分项修正为非强制、按标点拆分复合条款，并用稳定哈希 ID 去重。
- **材料事实抽取**：Prompt 输出受 `extra="forbid"` 的严格 Schema 约束，按 block 分块抽取企业身份、证书、业绩、人员、财务报告和技术参数；facts 没有有效 `EvidenceRef` 不保留，多块结果按字段合并。
- **受控检索**：`EvidenceIndex` 只查当前 `project_id` 下的企业材料；按要求关键词推断材料类型、强领域短语必须命中、中文二元组 + 英文/数字 token + 领域等价词建 BM25Plus 索引，默认返回 top-k=6。没召回候选就直接判为 `missing`，不调用 LLM。增强档在同一候选契约上接入 Embedding（Qwen3 0.6B 本地 / 4B 远程）、RRF 融合与 Qwen3-Reranker，且向量索引与重排实现按项目快照固定，不混用。
- **模型不自由发挥**：匹配阶段只把要求、解析警告和 top-k 候选块发给 LLM，要求按 JSON Schema 返回状态、理由与证据引用。返回的每条引用还要经过 `verify_evidence_ref`：文档存在、页码合法、block 属于该页、`source_text` 去除空白后是引用块文本的连续子串；不在本次候选集合内的引用同样被丢弃。
- **硬规则与状态不变量**：四类确定性规则（`certificate_validity`、`company_name_consistency`、`project_date_threshold`、`amount_threshold`）用纯 Python 实现并记录规则输入与原因。归一化逻辑保证：只有 `matched` 必须所有规则通过且无否定语境；规则失败按类型落为 `expired` / `mismatch` / `pending_review`；模型自报过期但没有失败规则、非 `missing` 却带不出有效证据、来源块有表格/版面警告时一律降级 `pending_review`；`missing` 只表示当前材料包内没找到证据。
- **风险、待办与人工复核**：每条非 `matched` 结果生成一条风险与一条待办（缺失/过期/冲突/部分匹配/待复核分别对应不同严重级别与优先级），ID 用稳定哈希避免重跑重复。证据抽屉可查看原文、页码、block、引用片段、规则输入、Provider/Prompt 版本，并把 `confirmed` / `needs_followup` 和备注存回 PostgreSQL。
- **工程可靠性与数据边界**：FastAPI 请求只建任务，独立单 Worker 轮询执行；分阶段提交解析快照、要求、材料提取结果和按批匹配结果，心跳超时自动重排，中断后跳过已存档阶段续跑，并支持暂停/继续。每次分析在排队时冻结档位与许可快照；MinerU、LLM、Embedding、Reranker 四类外发目标按文档逐份授权，未授权在发起网络请求前 fail-closed（有零调用测试），许可冲突先拦截、用户确认后才可整项目自动降档并留痕。演示模式统一标记为 `contract_stub`，不冒充真实模型结果。

**用了哪些技术。** 后端为 FastAPI＋PostgreSQL＋单 Worker 状态机（分阶段落库、断点续跑、暂停/继续），前端为 Next.js 工作台；文档解析以本地 pdfplumber 为主、扫描页自动转远程 MinerU，统一输出带页码与 bbox 的标准化结构；大模型走 OpenAI 兼容接口并以严格 JSON Schema 约束结构化输出（引用回查失败的草稿直接丢弃）；检索为中文 BM25＋强词/材料类型受控回退＋结构化数字匹配，并已模块化为可按项目切换的三档流水线（本地隐私档、本地增强档、远程质量档），本地增强使用 Qwen3-Embedding-0.6B 与 Qwen3-Reranker-0.6B（本地子进程），远程档使用 SiliconFlow 上的同家族 4B 模型与 MinerU，企业可按数据外发意愿与预算逐模块替换为本地或远程服务。

**做到哪一步。** Phase 1 真实垂直闭环已完成并可一键 Docker 部署：真实模型同题评测中要求提取 Recall 0.92、匹配状态 10/10、引用回查 655/655 通过（单次运行结果，详见评测报告）；模块化三档已接入生产路径并可项目级运行时切换，合成 benchmark（11 个合成项目、137 条要求，含长文档与跨页表格/OCR 噪声切片）已完成三档对比与远程档单独调参验证。尚未完成的是商业化外围能力（多租户登录、报告导出、DOCX/XLSX、本地 LLM 实测），见下文“当前边界”。

**数据边界。** 默认禁止外发、逐份授权：每份文档须单独开启外部处理并填写授权说明，MinerU、LLM、Embedding、Reranker 四类外发目标独立许可，未授权时在任何网络调用前失败关闭（零调用可测）；许可冲突先拦截报错，用户确认后才可整项目自动降档到本地实现，实际生效配置会写进任务快照明示。演示模式的 stub 结果明确标识、绝不冒充真实 AI 结论；真实公开文件在确认许可前只保存在本地、不随仓库分发。


## 核心亮点

- **每条结论都能回到原文**：证据抽屉里直接展示招标要求和企业材料的原文、文件名、物理页码、block 标识和引用片段，而不是一句无法核对的“模型认为满足”。
- **把长文档拆成可检查的要求**：自动区分资格、商务、技术、评分和提交要求，把复合条款拆成一条条原子要求，减少“一大段话到底算不算满足”的模糊地带。
- **只把相关片段交给模型**：先从当前项目的企业材料里检索候选证据，再让模型在有限片段中判断，控制成本和无关干扰。
- **硬规则不交给模型猜**：证书有效期、企业名称与信用代码一致性、合同签订日期和金额阈值由确定性规则核验；规则失败的结果不会被展示为“已匹配”。
- **风险、待办、人工复核连成闭环**：所有缺失、过期、冲突和不确定项都会生成风险与待办，复核状态和备注保存到数据库，刷新页面不丢失。
- **默认禁止把文件发给外部服务**：每个文档都要逐份授权并填写说明，MinerU / LLM / Embedding / Reranker 四类外发目标独立许可；`public_real` 来源不会自动获得授权，配置了 API Key 也不等于允许外发；许可冲突先拦截、可选整项目自动降档且实际生效配置全程留痕。
- **隐私与成本可调的模块化三档**：同一套流水线按项目一键切换本地隐私档（本地解析＋BM25）、本地增强档（本地 Qwen3 Embedding/Reranker）、远程质量档（MinerU＋远程同家族模型），逐模块也可替换为本地或远程服务；本地模型经子进程在本机推理，Docker 支持挂载宿主 ML 环境与 GPU 直通，见 [Docker 部署说明](docs/DOCKER_DEPLOYMENT.md)。
- **用合成 benchmark 驱动选型而非凭感觉**：11 个合成项目、137 条原子要求（含 44 页长文档、跨页表格、OCR 噪声与错误主体干扰件）已完成三档解析/检索/端到端对比，远程档参数在 dev 集单独调优（显式反证 instruction＋RRF 融合）后在 holdout 上验证；所有结论标注合成边界，不外推为真实材料准确率。

## 部署与运行

推荐使用 Docker Compose。下面的命令都在仓库根目录执行。

### 环境要求

- Docker Engine 与 Docker Compose v2（可用 `docker --version`、`docker compose version` 检查）。
- 本机端口 `3000`、`8000`、`5432` 未被占用。
- 能访问 Docker 镜像源和依赖源。
- 如需真实分析：一个 OpenAI 兼容的模型 API；扫描件或复杂版面解析还需要配置 MinerU。

### 第一步：准备配置文件

```bash
# 已有 .env 时不会覆盖
if [ ! -f .env ]; then
  cp .env.example .env
fi
```

`.env` 已被 `.gitignore` 排除，请只把真实密钥放在本地 `.env`，不要提交到 Git。

**如果你想直接体验真实分析**，编辑 `.env`，至少填好：

```dotenv
DEMO_MODE=false
LLM_BASE_URL=https://your-openai-compatible-endpoint/v1
LLM_API_KEY=replace-with-your-key
LLM_MODEL=your-model-id
```

- `LLM_BASE_URL` 是 API 根地址，后端会自动在其后追加 `/chat/completions`。
- `LLM_MODEL` 填模型 API ID，不是展示名称。
- 普通带文本层的 PDF 不需要 MinerU，可以不配置 `MINERU_*`；扫描件或复杂文档才需要 `MINERU_API_URL` 和 `MINERU_API_KEY`。

**如果暂时没有模型 API**，只想先看界面和完整任务流程，可以先用演示模式：

```dotenv
DEMO_MODE=true
NEXT_PUBLIC_DEMO_MODE=false
```

演示模式下项目、上传、数据库、Worker、任务状态和人工复核都能正常走通，但分析结果来自 `contract_stub`，**不是真实 AI 结果**。

### 第二步：启动服务

```bash
docker compose up -d --build
```

首次执行会拉取 PostgreSQL 镜像、构建后端与前端镜像，可能需要几分钟。启动后：

- `postgres` 提供数据库；
- `backend` 启动前会自动执行数据库迁移，然后监听 `8000` 端口；
- `worker` 等待数据库和后端就绪后开始轮询分析任务；
- `frontend` 等待后端健康后启动，监听 `3000` 端口。

`-d` 表示在后台运行，命令结束后服务不会随终端关闭。

### 第三步：确认服务正常

```bash
# 查看四个服务的状态：postgres 和 backend 应显示 healthy
docker compose ps

# 检查后端和数据库连接，正常返回 {"status":"ok","demo_mode":false}
curl http://127.0.0.1:8000/api/v1/health

# 检查前端是否能访问，正常返回 200
curl -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/
```

然后打开：

- 前端工作台：<http://localhost:3000/>
- 后端 OpenAPI 文档：<http://localhost:8000/docs>
- 后端健康检查：<http://localhost:8000/api/v1/health>

> 健康检查只能说明后端和数据库通了，不能证明模型密钥一定可用。启动分析时如果模型配置有误，页面会显示真实错误码，不会自动切到演示结果。

### 启动、停止与日常检查

| 你想做什么 | 命令 | 说明 |
|---|---|---|
| 启动或重新启动 | `docker compose up -d` | 代码或配置有变化时加 `--build`；`.env` 有变化时可加 `--force-recreate` |
| 查看服务状态 | `docker compose ps` | 看哪些服务在运行、是否健康 |
| 查看实时日志 | `docker compose logs -f backend worker frontend` | `Ctrl+C` 退出日志查看，不会停止服务 |
| 暂停服务 | `docker compose stop` | 停止容器但保留容器；之后可用 `docker compose start` 恢复 |
| 关闭并删除容器 | `docker compose down` | 保留数据库数据卷和 `data/uploads/` 中的上传文件 |
| 彻底清空数据库 | `docker compose down -v` | 删除 PostgreSQL 数据卷，项目、任务、结果和复核记录都会丢失，慎用 |
| 检查迁移是否一致 | `docker compose exec backend alembic check` | 排查 ORM 与数据库迁移是否同步 |

修改 `.env` 后：

```bash
# 让 backend 和 worker 重新读取配置
docker compose up -d --force-recreate backend worker
```

如果修改了 `NEXT_PUBLIC_*` 变量，必须重新构建前端才会生效：

```bash
docker compose build frontend
docker compose up -d frontend
```

## 使用指南

服务启动后，打开 <http://localhost:3000/>，按下面的步骤完成一次分析。

### 1. 创建项目

在首页填写项目名称，可选填写项目编号、采购人和描述，然后创建项目。

当前每个项目包含：

- **一份招标文件**；
- **多份企业材料**；
- 所有文件目前仅支持 PDF。

### 2. 上传招标文件

在项目工作台选择招标文件（`tender`），上传 PDF。

需要同时选择**数据来源**：

- `user_upload`：你自己的文件；
- `synthetic`：合成演示材料；
- `public_real`：公开真实文件。

数据来源只表示文件从哪里来，**不代表允许外发**。真实分析需要调用 LLM，所以必须勾选“允许外部处理”并填写授权依据或限制说明；否则分析会明确失败，不会偷偷发送。

### 3. 上传企业材料

上传营业执照、资质证书、体系认证、项目业绩、人员证书、财务材料、技术方案等 PDF，并选择对应的**材料类型**。

材料类型会帮助系统在检索时优先查找相关材料。例如“项目业绩”要求会优先从 `project_experience` 类型材料中找证据。每份真实分析要使用的材料同样需要显式勾选“允许外部处理”并填写说明。

### 4. 设置基准日期并启动分析

在“分析任务”区域选择**基准日期**（可选），然后点击“启动分析”。

- 基准日期用于判断证书是否过期、合同签订日期是否满足门槛；不填则使用当天日期。
- 如果你在复现历史评测样本，可以填 `2025-08-28`。
- 分析在后台 Worker 中执行，关闭浏览器页面不会中断任务。

页面会轮询真实任务状态，展示解析、要求提取、材料提取、证据检索、匹配、规则检查等步骤和实际完成时间，不显示虚假百分比。

### 5. 查看符合性结果

分析完成后，在工作台按**要求类别、匹配状态、风险等级**筛选结果。匹配状态含义：

| 状态 | 含义 |
|---|---|
| `matched` | 有可回查证据支撑，且没有失败规则 |
| `missing` | 当前上传的材料集中没有找到证据，**不代表企业实际不具备** |
| `partially_matched` | 只满足部分要点，需要人工复核 |
| `mismatch` | 证据与要求明确冲突，需要人工复核 |
| `expired` | 证书或证照已过期，必须有失败的有效期规则支撑 |
| `pending_review` | 信息不足、证据冲突、解析有警告、模型调用失败或提交类要求，转人工判断 |

点击任意一行或“查看证据”，打开证据抽屉，可以核对：

- 招标要求原文和来源页码；
- 企业材料原文、文件名、物理页码、block 标识和引用片段；
- 匹配解释和使用的 Provider、模型、Prompt 版本；
- 确定性规则的结果、输入和原因；
- 关联的风险、待办和人工复核。

### 6. 处理风险、待办与人工复核

所有非 `matched` 的结果都会生成风险和待办，页面上可以查看缺失材料、过期、冲突和待复核事项。

在证据抽屉底部可以保存人工复核：

- `confirmed`：已确认；
- `needs_followup`：需跟进；
- 可以填写复核备注，也可以恢复为未复核。

真实模式下复核状态和备注会保存到 PostgreSQL，刷新页面后仍然保留。

> 重新点击“启动分析”会先清空该项目上一轮的分析结果，再重新计算。

## 运行模式

| 模式 | 后端 `DEMO_MODE` | 前端 `NEXT_PUBLIC_DEMO_MODE` | 数据来源 | 是否访问外部模型 |
|---|---|---|---|---|
| 真实模式 | `false` | `false` | 真实 API、pdfplumber、真实 LLM；可选真实 MinerU | 按文档授权 |
| API/Worker 演示 | `true` | `false` | 真实 API 和数据库，但解析与分析使用 `contract_stub` | 否 |
| 纯前端 Fixture | 任意 | `true` | 前端内置只读示例，不请求后端 | 否 |

切换到纯前端 Fixture 模式只需要启动前端：

```bash
cd frontend
npm ci
NEXT_PUBLIC_DEMO_MODE=true npm run dev
```

该模式下的上传和分析操作只读，人工复核只改本地状态，刷新后恢复初始值。三种模式的产物都会在界面上标明来源，不会把演示结果当成真实 AI 结果。

## 常见问题

### 启动分析时提示 `analysis_provider_not_configured`

真实模式下 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 没有配置完整。补齐 `.env` 后执行：

```bash
docker compose up -d --force-recreate backend worker
```

如果你只是想演示流程，可把 `DEMO_MODE=true` 后再重建这两个服务。

### 分析失败，提示 `external_processing_denied`

有文档没有开启“允许外部处理”。真实分析会把相关片段发送给 LLM，或把扫描件发送给 MinerU，因此每份需要参与分析的文档都必须显式授权并填写说明。请新建项目重新上传并勾选授权（同一项目内重复文件会被拒绝），或补充上传尚未提交的材料。

### 为什么结果里有很多 `missing` 或 `pending_review`？

`missing` 只表示当前上传的材料里没有找到可回查证据，可能是确实没上传，也可能是材料表述与要求对不上；`pending_review` 常见于信息不足、主体名称冲突、表格解析警告或模型调用失败。它们都不是系统自动判定企业不合格，需要人工确认。

### 修改了 `.env`，但页面没有变化

- 后端相关变量：执行 `docker compose up -d --force-recreate backend worker`；
- `NEXT_PUBLIC_*` 变量：必须重新构建前端，`docker compose build frontend && docker compose up -d frontend`；
- 只执行 `docker compose restart` 不会重新读取修改后的环境变量。

### 页面或接口打不开、容器启动失败

按顺序检查：

```bash
docker compose ps
docker compose logs --tail=100 backend worker frontend
docker compose config
```

重点看端口是否被占用、数据库密码是否一致、`.env` 是否有多余字符、模型配置是否完整。如果本地开发遇到 `data/uploads` 或 `data/tmp` 权限问题，可以执行：

```bash
sudo chown -R "$USER:$USER" data/uploads data/tmp
```

### 现在支持哪些文件？一个项目能放几份招标文件？

Phase 1 仅支持 PDF，每个项目只支持一份招标文件、多份企业材料。DOCX、XLSX、PDF 页面渲染高亮和报告导出尚未实现。

## 当前边界

项目目前完成了 Phase 1 的真实垂直闭环，适合比赛展示、技术验证和内部试用，还不是完整的商业 SaaS：

- 暂无登录、多租户和复杂权限；
- 暂不支持 PDF 在线预览、文本高亮、bbox 叠加和报告导出；
- 单 Worker 部署；长同步分析期间有独立心跳线程更新心跳、引擎按子阶段回报进度，各阶段结果分阶段落库（解析→要求→材料事实→匹配按批→规则），Worker 中断后恢复时跳过已存档阶段继续（见开发者指南）；
- `missing` 只表示当前材料未找到证据，最终结论需要人工复核；
- 真实主模型只做过一次正式同题评测，长期稳定性和多模型对比仍需继续验证。

真实数据使用和公开文件再分发前，请先确认许可和外发合规要求。

## 开发者文档


- [开发者技术指南](docs/DEVELOPER_GUIDE.md)：系统架构、分析流水线、证据契约、确定性规则、任务恢复、配置、API、本地开发、测试与评测。
- [Docker 部署与运行时说明](docs/DOCKER_DEPLOYMENT.md)：四容器职责与卷、环境变量注入、本地 ML 挂载与 GPU 直通宿主配置、排障速查。
- [架构与共享契约](docs/architecture/ARCHITECTURE.md)：Phase 1 的架构决策、共享 Schema 和接口契约。
- [Phase 1 最终验收报告](docs/delivery/phase1/PHASE_1_ACCEPTANCE.md)：真实模型、MinerU、数据库、Worker 和容器的验收结果。
- [模型评测报告](evaluation/ai_matching/REPORT.md) 与 [解析评测报告](evaluation/parsing/REPORT.md)：真实模型和解析器的指标、方法与限制。
- [前端说明](frontend/README.md) 与 [种子数据集说明](data/seed/README.md)：前端开发、API/Fixture 边界、样本来源和哈希。
- [扩充真实数据集来源调研](experiments/dataset/SOURCE_RESEARCH_EXPANDED.md)：新增 5 份真实招标文件、5 份真实企业材料的来源、哈希、合规说明与测评用法；配套 `data/seed/tenders/manifest.json`、`data/seed/materials/real/manifest.json` 与 `data/seed/annotations/tender_004/`。
- [项目计划书](docs/PROJECT_PLAN.md)：产品目标、阶段规划和整体背景。
- [文档索引](docs/README.md)：当前有效文档、历史归档与流程图说明。

> 使用 MinerU 时，界面保留 MinerU / OpenDataLab 署名与许可说明。真实公开招标原始 PDF 的再分发许可未明示，因此只保存在本地忽略目录，不提交到 Git。
