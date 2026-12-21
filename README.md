# TenderMind

TenderMind 是一个面向中文招标文件与企业投标材料的智能分析工作台。它把招标文件解析、要求提取、企业材料匹配、确定性规则检查、证据回溯、风险提示和人工复核串成一条可审查的业务链路，帮助使用者回答：

- 招标文件提出了哪些资格、商务、技术、评分和提交要求？
- 当前上传的企业材料能否支撑这些要求？
- 每条结论来自哪份文件、哪个物理页、哪个文本块和哪段原文？
- 哪些材料缺失、过期、不一致、部分匹配或需要人工复核？

项目当前用于比赛展示与技术验证，重点不是让模型“给一个看似合理的答案”，而是让每条答案都能回到原始材料，并在证据不足时明确转人工，而不是编造结论。

> 注意：`missing` 只表示**当前上传材料集中未找到证据**，不代表企业实际不具备资格或能力。

## 目录

- [核心功能](#核心功能)
- [当前验收状态](#当前验收状态)
- [技术架构](#技术架构)
- [快速开始](#快速开始)
- [三种运行模式](#三种运行模式)
- [配置说明](#配置说明)
- [本地开发](#本地开发)
- [基本使用流程](#基本使用流程)
- [API 概览](#api-概览)
- [证据与数据契约](#证据与数据契约)
- [测试与验证](#测试与验证)
- [真实评测](#真实评测)
- [项目结构](#项目结构)
- [常见问题](#常见问题)
- [已知限制与后续方向](#已知限制与后续方向)
- [文档索引](#文档索引)

## 核心功能

| 模块 | 当前能力 |
|---|---|
| 项目管理 | 创建项目、查看项目列表和项目详情；每个 Phase 1 项目使用一份招标文件和多份企业材料 |
| 文档上传 | 分区上传招标文件和企业材料；校验 PDF 扩展名、文件头、大小和项目内重复 SHA-256 |
| 本地解析 | 使用 pdfplumber 提取文本、行级 block、表格、物理页码和 bbox，保留 OCR/空白页/表格 warning |
| 远程解析 | 通过真实 MinerU API 处理扫描件或配置的复杂文档；支持上传、轮询、下载和结果适配 |
| 要求提取 | 两阶段候选块选择与原子要求提取，区分资格、商务、技术、评分和提交要求 |
| 企业事实提取 | 提取企业名称、信用代码、证书、项目业绩、人员、财务和技术参数，并保留证据引用 |
| 证据检索 | 项目与材料类型过滤，结合结构化事实和 BM25 返回 top-k 候选，不让模型遍历无关全库 |
| 匹配与规则 | 支持 matched、missing、partially_matched、mismatch、expired、pending_review 六类状态 |
| 确定性检查 | 使用 Python 规则判断证书有效期、企业名称/信用代码、合同签订日期和金额阈值 |
| 风险与待办 | 根据真实匹配结果生成缺失材料、过期、冲突和人工复核待办 |
| 证据工作台 | 类别/状态/风险筛选，独立证据抽屉，展示原文、文件名、物理页码、block、规则和 Provider |
| 人工复核 | 保存复核状态、备注和复核时间；刷新页面后从 PostgreSQL 恢复 |
| 后台任务 | 数据库任务表、显式状态机、单 Worker、分阶段提交、心跳恢复、有限重试和幂等执行 |
| 数据外发控制 | 文档级显式授权；未授权文档不会发送给 MinerU 或 LLM |

## 当前验收状态

截至 **2026-12-21**，Phase 1 已完成真实垂直闭环验收：

- 真实公开招标文件 `tender_001` 与 9 份合成企业材料已通过 FastAPI、PostgreSQL、单 Worker 和真实 LLM 完整分析。
- 真实 MinerU 完成 73 页对照解析；共享输出包含 616 个有效 block、42 个表格。
- 真实模型同题评测完成一次：51 次真实调用全部成功，25 条抽样 Ground Truth 命中 23 条，10 个匹配案例状态全部符合预期。
- 主项目数据库中的要求、匹配和风险证据均通过独立回查，失败规则不会展示为通过。
- 后端 130 项测试、前端 40 项测试通过；前端类型检查、生产构建、容器启动和数据库迁移检查通过。
- 前端容器、后端容器、Worker 和 PostgreSQL 已实际运行，人工复核在页面刷新后仍然保留。

完整指标、限制和验收证据见 [Phase 1 真实闭环最终验收报告](docs/delivery/phase1/PHASE_1_ACCEPTANCE.md)。单次模型结果不代表稳定性，备用模型尚未完成对比评测。

## 技术架构

### 架构图

```text
浏览器
  └─ Next.js / React / TypeScript 前端
       └─ FastAPI 模块化单体 /api/v1
            ├─ 项目、上传、分析任务、结果和人工复核 API
            ├─ PostgreSQL：业务数据、解析快照、任务与 ProviderRun
            ├─ 本地文件存储：data/uploads/
            └─ 独立单 Worker
                 ├─ pdfplumber 本地解析
                 ├─ MinerU 远程复杂文档解析（需授权）
                 ├─ OpenAI 兼容 LLM（需授权）
                 ├─ BM25 候选召回
                 ├─ 确定性规则引擎
                 └─ 分阶段持久化、恢复与幂等执行
```

### 技术选型

- **前端**：Next.js、React、TypeScript、Tailwind CSS、Vitest。
- **后端**：Python 3.12、FastAPI、Pydantic、SQLAlchemy、Alembic。
- **数据库**：PostgreSQL 16，证据和规则结果使用经过 Pydantic 校验的 JSONB。
- **解析**：普通文本型 PDF 使用 pdfplumber；扫描件/复杂文档使用远程 MinerU。
- **模型**：可替换的 OpenAI 兼容 Provider，不在业务代码中写死模型名称。
- **检索**：材料类型过滤、结构化字段和 BM25；当前不默认引入向量数据库。
- **任务编排**：显式状态机和数据库任务表，不使用 LangGraph、RAGFlow、Celery、Redis 或多 Agent 工作流。

### 核心证据链

```text
Document → Page → Block → Requirement
                       ↘ EvidenceRef ↙
                          Match → RuleResult
                             ↓
                          Risk → Task

ProviderRun 记录 Provider、模型、Prompt 版本、哈希、调用次数、token、延迟和安全错误。
```

所有解析器统一输出 `document_id + 1-based page_number + block_id + source_text + bbox`。MinerU 的 0-based `page_idx` 和原始坐标只允许在适配层转换，不能泄漏到业务层。

## 快速开始

### 环境要求

使用 Docker Compose 的推荐方式只需要：

- Docker Engine 与 Docker Compose v2。
- 可用的 8000、3000 和 5432 端口。
- 如需真实分析：一个 OpenAI 兼容模型 API；如需远程复杂文档解析：MinerU API。

本地开发还需要：

- Python 3.12（项目已使用 conda 环境验证）。
- Node.js `>=20.9.0`（当前实测 Node.js 24）和 npm。
- uv（用于 Python 依赖锁定和安装）。

### 1. 准备环境变量

在仓库根目录执行：

```bash
# 已有 .env 时不会覆盖
if [ ! -f .env ]; then
  cp .env.example .env
fi
```

编辑 `.env`。真实分析至少需要：

```dotenv
DEMO_MODE=false
LLM_BASE_URL=https://your-openai-compatible-endpoint/v1
LLM_API_KEY=replace-with-your-key
LLM_MODEL=your-model-id
```

`.env` 已被 `.gitignore` 排除。不要把真实 API Key 写入 `.env.example`、README、测试、交付文档或 Git 提交。

如果只想先看界面，不配置模型也可以：

- 后端 `DEMO_MODE=false` 时，项目、上传和健康检查可运行，但创建真实分析会明确返回 `analysis_provider_not_configured`。
- 如需不依赖外部 API 的演示，请直接查看下文[三种运行模式](#三种运行模式)。

### 2. 启动完整服务

```bash
docker compose up -d --build
docker compose ps
```

backend 启动时会自动执行 `alembic upgrade head`，Worker 会等待 PostgreSQL 和 backend 健康后启动。

检查服务：

```bash
curl http://127.0.0.1:8000/api/v1/health
curl -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/
```

真实模式健康响应示例：

```json
{"status":"ok","demo_mode":false}
```

### 3. 打开应用

- 前端工作台：<http://localhost:3000/>
- 后端 OpenAPI 文档：<http://localhost:8000/docs>
- 后端健康检查：<http://localhost:8000/api/v1/health>

### 4. 查看日志与停止

```bash
# 查看日志
docker compose logs -f backend worker frontend

# 检查迁移与 ORM 是否一致
docker compose exec backend alembic check

# 停止服务；PostgreSQL 数据卷默认保留
docker compose down
```

`docker compose down -v` 会删除数据库数据卷，除非明确需要清空本地数据，否则不要使用。

## 三种运行模式

真实结果、Contract Stub 和前端 Fixture 是三条不同链路，界面会显示对应 Provider/模式标识，不能把它们都称为“真实 AI 分析”。

| 模式 | 后端 `DEMO_MODE` | 前端 `NEXT_PUBLIC_DEMO_MODE` | 数据来源 | 是否访问外部模型 |
|---|---|---|---|---|
| 真实模式 | `false` | `false` | 真实 API、pdfplumber、真实 LLM；可选真实 MinerU | 按配置和文档授权 |
| API/Worker 演示 | `true` | `false` | 真实 API 和数据库，但解析/分析使用 `contract_stub` | 否 |
| 纯前端 Fixture | 任意 | `true` | P1-00 合成契约示例，前端只读 | 否，前端不请求后端 |

### 真实模式

配置真实 `LLM_*`，保持两个 Demo 开关为 `false`。外部服务不可用时显示真实错误或转人工，不会自动回退到 Stub。

### API/Worker 演示

在根 `.env` 设置：

```dotenv
DEMO_MODE=true
NEXT_PUBLIC_DEMO_MODE=false
```

然后启动 Compose。此模式可演示项目、上传、PostgreSQL、Worker、任务状态和复核持久化，但 Provider 为 `contract_stub`，不是模型结果。

### 纯前端 Fixture

本地启动前端即可，无需后端：

```bash
cd frontend
npm ci
NEXT_PUBLIC_DEMO_MODE=true npm run dev
```

Fixture 上传和分析操作为只读，复核只修改本地状态，刷新后恢复初始值。Compose 中切换该开关后必须重新构建前端：

```bash
docker compose build frontend
docker compose up -d frontend
```

## 配置说明

### 后端与数据库

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DEMO_MODE` | `false` | `true` 才允许默认 Contract Stub |
| `LOG_LEVEL` | `INFO` | 后端日志级别 |
| `POSTGRES_USER/PASSWORD/DB` | 本地开发值 | Compose 数据库初始化与连接共用配置 |
| `POSTGRES_HOST` | `localhost` | 本机运行地址；Compose 内自动覆盖为 `postgres` |
| `POSTGRES_PORT` | `5432` | 宿主机 PostgreSQL 端口映射 |
| `DATABASE_URL` | 本地 psycopg URL | SQLAlchemy 连接串；Compose 内自动覆盖 |
| `UPLOAD_DIR` | `data/uploads` | 上传文件目录；容器内为 `/app/data/uploads` |
| `MAX_UPLOAD_BYTES` | `52428800` | 单文件上传大小上限 |
| `CORS_ORIGINS` | `http://localhost:3000` | 逗号分隔的前端来源 |

### LLM

| 变量 | 是否必需 | 说明 |
|---|---|---|
| `LLM_BASE_URL` | 真实分析必需 | OpenAI 兼容 API 根地址，Provider 会追加 `/chat/completions` |
| `LLM_API_KEY` | 真实分析必需 | 仅放在本地 `.env` 或密钥管理系统 |
| `LLM_MODEL` | 真实分析必需 | 主模型 API ID，不是展示名称 |
| `LLM_BACKUP_MODEL` | 否 | 仅预留手动切换/后续 A/B，不自动 fallback |
| `LLM_TIMEOUT_SECONDS` | 否 | 单次请求超时，默认 60 秒 |
| `LLM_MAX_RETRIES` | 否 | 超时、传输错误和部分 HTTP 状态的有限重试 |
| `LLM_ENABLE_THINKING` | 否 | 部分兼容网关的思考开关；留空则不发送该字段 |
| `LLM_REASONING_EFFORT` | 否 | Provider 特定的 reasoning effort，例如支持的端点可使用 `none` |

主模型和备用模型都应通过同一套 Ground Truth 评测后再决定，不建议只按模型宣传参数选型。当前实现不做实时多模型投票，也不自动切换备用模型。

### MinerU 与 Worker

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

普通带文本层 PDF 不配置 MinerU 也可本地解析。扫描页或被强制远程的文档需要 MinerU 配置和显式外发许可，否则明确失败或转人工，不会伪造成功。

### 前端

`frontend/.env.example` 提供：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | 浏览器访问的后端 API 地址 |
| `NEXT_PUBLIC_DEMO_MODE` | `false` | 只有显式 `true` 才加载只读 Fixture |

`NEXT_PUBLIC_*` 会写入构建产物。修改后需要重新 `npm run build` 或 `docker compose build frontend`，只重启容器不会切换模式。

## 本地开发

以下方式适合修改代码；只运行项目时使用 Docker Compose 即可。

### 后端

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

在另一个已激活 `tendermind` 环境的终端启动单 Worker：

```bash
cd backend
PYTHONPATH=. python -m app.worker
```

只执行一轮 Worker 可用：

```bash
PYTHONPATH=. python -m app.worker --once
```

### 前端

```bash
cd frontend
npm ci

# 可选：已有文件时不要覆盖
if [ ! -f .env.local ]; then
  cp .env.example .env.local
fi

npm run dev
```

本地后端默认允许 `http://localhost:3000`。如果修改前端端口或部署地址，请同步调整 `CORS_ORIGINS` 和 `NEXT_PUBLIC_API_BASE_URL`。

## 基本使用流程

1. **创建项目**：填写项目名称和可选项目编号、采购人、描述。
2. **上传招标文件**：选择 `tender`，填写 `data_origin`。公开真实文件也不会自动获得外发许可。
3. **上传企业材料**：选择 `enterprise_material` 和材料类型，例如营业执照、认证证书、项目业绩、人员证书、财务或技术材料。
4. **决定是否允许外部处理**：只有明确授权时才开启 `external_processing_allowed`，并填写授权依据或限制说明。
5. **启动分析**：可填写基准日期；历史 `tender_001` 评测使用 `2025-08-28`。
6. **查看真实进度**：页面轮询 `AnalysisJob`，显示实际步骤和完成时间，不展示虚假百分比。
7. **审查符合性矩阵**：按类别、状态和风险筛选，逐行打开证据抽屉。
8. **检查证据与规则**：核对招标原文、材料原文、物理页码、block、匹配解释和确定性规则。
9. **处理风险与待办**：补充材料或确认缺失、过期、冲突和待复核项。
10. **人工复核**：提交确认或需跟进状态及备注；真实模式下会持久化到 PostgreSQL。

## API 概览

统一前缀：`/api/v1`。

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/projects` | 创建项目 |
| `GET` | `/projects` | 项目列表 |
| `GET` | `/projects/{project_id}` | 项目及文档概况 |
| `POST` | `/projects/{project_id}/documents` | multipart 上传 PDF 与数据策略 |
| `GET` | `/projects/{project_id}/documents` | 文档和解析状态 |
| `POST` | `/projects/{project_id}/analysis` | 创建分析任务 |
| `GET` | `/projects/{project_id}/analysis` | 当前分析状态 |
| `GET` | `/projects/{project_id}/requirements` | 要求列表 |
| `GET` | `/projects/{project_id}/matches` | 匹配结果，支持状态/风险筛选 |
| `GET` | `/projects/{project_id}/risks` | 风险列表 |
| `GET` | `/projects/{project_id}/tasks` | 待办列表 |
| `POST` | `/matches/{match_id}/review` | 保存人工复核 |
| `GET` | `/health` | 健康检查 |

上传支持独立 multipart 字段，也支持 `metadata` JSON 字段。独立字段包括：

- `file`
- `data_origin`：`public_real` / `synthetic` / `user_upload`
- `document_role`：`tender` / `enterprise_material`
- `material_type`：企业材料必填，招标文件禁止传
- `external_processing_allowed`：默认 `false`
- `external_processing_note`：允许外发时必填

错误响应统一包含稳定的 `code`、安全的 `message` 和可选 `details`，不返回堆栈或密钥。

## 证据与数据契约

共享定义位于：

- Pydantic：`backend/app/schemas/`
- JSON Schema：`contracts/schemas/`
- 合成完整示例：`contracts/examples/complete_analysis.json`
- 服务端口：`backend/app/ports.py`

关键约束：

- 页码从 1 开始且必须连续，block ID 在文档内唯一。
- `source_text` 经空白规范化后，必须是引用页面/block 的连续原文子串。
- 没有可靠 bbox 时使用 `null`，不生成虚假坐标。
- 非 `missing`、非 `pending_review` 的匹配至少需要一条有效证据。
- 规则失败不能显示为 `matched`；`expired` 必须有失败的确定性规则支撑。
- `partially_matched`、`mismatch`、`expired` 和 `pending_review` 必须要求人工复核。
- ProviderRun 默认只保存哈希和运行元数据，不保存完整 Prompt/Response 原文。

## 测试与验证

### 后端

在激活 Python 3.12 环境后执行：

```bash
cd backend
python -m pytest tests -q
ruff check .
ruff format --check .
```

API/Worker 测试使用真实 PostgreSQL，不会退化为 SQLite。先启动数据库：

```bash
docker compose up -d postgres
```

可用 `TEST_DATABASE_URL` 指定独立测试库。迁移检查：

```bash
docker compose exec backend alembic check
```

### 前端

```bash
cd frontend
npm ci
npm test
npm run typecheck
npm run build
```

### 数据集

```bash
# 完整校验；需要本地真实 raw PDF
python3 experiments/dataset/validate.py

# 未下载真实 PDF 时，仅校验 JSON 和合成材料
python3 experiments/dataset/validate.py --allow-missing-raw
```

真实原始 PDF 默认不入库。重新获取方式和 SHA-256 见 [种子数据集说明](data/seed/README.md)。

## 真实评测

以下命令会使用真实本地样本或真实外部服务。执行外部评测前，必须确认招标文件、合成材料和使用目的均允许外发。

### 离线就绪检查

```bash
PYTHONPATH=backend python evaluation/ai_matching/run_evaluation.py --check
```

检查 Prompt 版本、25 条 Ground Truth 原文回查、10 个匹配案例和 9 份合成材料标记；不发起模型调用。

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

真实 ZIP 和完整解析输出只保存在被忽略的 `data/tmp/`。两个真实脚本未传 `--allow-external` 时都会以退出码 2 拒绝执行。

## 项目结构

```text
TenderMind/
├── backend/
│   ├── app/
│   │   ├── api/                 # FastAPI 路由
│   │   ├── core/                # 配置、外发闸门、错误与时间
│   │   ├── schemas/             # 共享 Pydantic 契约
│   │   ├── models/              # PostgreSQL ORM
│   │   ├── repositories/        # 数据访问
│   │   ├── services/
│   │   │   ├── parsing/         # pdfplumber 与解析路由
│   │   │   ├── analysis/        # 提取、BM25、匹配、规则、风险
│   │   │   ├── projects/        # 项目、上传与任务
│   │   │   └── review/          # 人工复核
│   │   ├── providers/
│   │   │   ├── mineru/          # 远程 MinerU 客户端与适配器
│   │   │   └── llm/             # OpenAI 兼容 Provider
│   │   ├── worker/              # 单 Worker、恢复、Stub 与 Provider 接线
│   │   ├── db/                  # 数据库连接
│   │   └── ports.py             # 解析/分析服务端口
│   ├── migrations/              # Alembic 迁移
│   ├── prompts/                 # 版本化模型 Prompt
│   ├── tests/                   # 契约、解析、分析、API/Worker 测试
│   └── pyproject.toml / uv.lock
├── frontend/                    # Next.js 真实工作台与 Fixture
├── contracts/                   # JSON Schema 与合成契约示例
├── evaluation/                  # 解析、模型和 Phase 1 验收结果
├── experiments/                 # 已验收的早期探索，不是正式业务实现
├── data/
│   ├── seed/                    # 种子标注、合成材料与来源说明
│   ├── uploads/                 # 本地上传文件，忽略入库
│   └── tmp/                     # 原始解析与运行输出，忽略入库
├── docs/
│   ├── architecture/            # 可执行架构决策
│   ├── development/             # Phase 1 计划
│   ├── delivery/                # 各任务交付与最终验收
│   └── exploration/             # 探索任务说明
├── .env.example
├── docker-compose.yml
└── README.md
```

## 常见问题

### 创建分析时返回 `analysis_provider_not_configured`

真实模式没有完整配置 `LLM_BASE_URL`、`LLM_API_KEY` 和 `LLM_MODEL`。请完成配置，或明确改用 `DEMO_MODE=true` 的 Contract Stub 演示；系统不会自动退回 Stub。

### 普通 PDF 能否不配置 MinerU？

可以。普通文本型 PDF 默认使用本地 pdfplumber。只有扫描页或 `MINERU_FORCE_REMOTE_DOCUMENT_IDS` 指定的文档才需要远程 MinerU。

### 为什么公开文件仍被拒绝外发？

`public_real` 只表示来源，不等于授权。必须在上传时显式设置 `external_processing_allowed=true` 并填写说明。该闸门分别约束 MinerU 和 LLM。

### 为什么结果显示很多 missing 或 pending_review？

`missing` 是当前材料集未找到证据；`pending_review` 常见于信息不足、主体冲突、解析 warning 或规则无法确定。它们都不是系统自动判定企业不合格。

### 修改 Demo 环境变量后页面没有变化

`NEXT_PUBLIC_*` 是构建期配置。请重新构建前端；后端 `DEMO_MODE` 变化则重启 backend 和 Worker。

### Docker 创建的运行目录导致本地写入权限不足

Linux 上可检查 `data/uploads` 和 `data/tmp` 的所有者。如是 Docker root 创建，可在仓库根目录执行：

```bash
sudo chown -R "$USER:$USER" data/uploads data/tmp
```

### 如何排查启动失败？

```bash
docker compose ps
docker compose logs backend worker frontend
docker compose config
```

重点检查端口占用、数据库凭据、模型配置、CORS 和运行目录权限。

## 已知限制与后续方向

当前限制已如实保留在验收报告中：

- 真实主模型只完成一次正式评测，备用模型未评测，不能据此宣称长期稳定或完成多模型 A/B。
- 模型额外提取要求较多，25 条抽样 Ground Truth 不能覆盖全部合理要求，额外结果仍需人工抽查。
- MinerU 有少量 OCR 字符差异，严格证据契约会拒绝无法回查的引用。
- 合成 PDF 水印字符可能混入主体名称，确定性规则会因此转人工复核。
- 单 Worker 的长时间同步分析期间没有独立心跳线程；当前应按单 Worker 部署。
- 跨页要求不能由单个 `EvidenceRef` 拼接，当前会拒绝或转人工。
- 尚未实现登录、多租户、复杂权限、完整商业 SaaS 和自动提交投标。

Phase 2 候选方向：

- PDF 页面渲染、文本高亮和 bbox 叠加。
- 报告导出与完整证据索引。
- DOCX/XLSX、更多低质量扫描件和复杂表格。
- pgvector/Embedding 与 BM25 混合召回对照。
- 重复模型评测、备用模型对比和额外要求人工抽样复核。
- 演示预置项目、故障演练、权限和私有部署治理。

## 文档索引

| 文档 | 内容 |
|---|---|
| [架构与共享契约](docs/architecture/ARCHITECTURE.md) | 技术决策、数据策略、Schema、状态机、API 和端口 |
| [Phase 1 开发计划](docs/development/PHASE_1_PLAN.md) | 目标、任务拆分、验收标准与完成定义 |
| [Phase 1 最终验收](docs/delivery/phase1/PHASE_1_ACCEPTANCE.md) | 真实模型、MinerU、数据库、Worker 和容器实测结果 |
| [前端说明](frontend/README.md) | 前端运行、真实 API/Fixture 边界与测试 |
| [种子数据集说明](data/seed/README.md) | 数据来源、合成材料、标注口径、下载与哈希 |
| [模型评测报告](evaluation/ai_matching/REPORT.md) | 真实模型指标、方法、限制和主备模型说明 |
| [解析评估报告](evaluation/parsing/REPORT.md) | pdfplumber 与真实 MinerU 对照 |
| [项目计划书](docs/PROJECT_PLAN.md) | 产品目标与整体规划 |
| [探索任务入口](docs/exploration/README.md) | 早期数据、开源、解析、AI 和 Mini Demo 探索 |

第三方解析使用 MinerU 时，界面保留 MinerU / OpenDataLab 署名与许可说明。真实公开招标原始 PDF 的再分发许可未明示，因此默认只保存在本地忽略目录，不提交到 Git。
