# TenderMind 仓库清理计划书

- 日期：2026-12-23
- 基线：`main` @ `25a5995`（= `origin/main`，无 ahead/behind）
- 状态：**已执行（2026-12-23）**。本文件执行完毕后已移入 `docs/archive/` 并从索引移除（本计划书不是长期文档，清理后不应与主计划并列存在）。执行偏差记录见 §10 末尾「执行记录」。
- 主计划书：`docs/PRODUCTION_IMPROVEMENT_PLAN.md`（未提交草稿，本次清理将其确立为唯一路线图，其余计划书全部降级为它的附件、证据或归档）

## 0. 结论摘要

| 问题 | 数量 | 裁决要点 |
|---|---|---|
| 已修改未提交 | 21 文件，+1670/-91 | 全部保留，按 4 个主题分 4 个提交（C1–C4），不丢弃任何已验证代码 |
| 未跟踪新代码 | 后端服务+测试 23 文件 | 全部保留，分属 C2/C3/C4；P3 原型明确标注「未接入生产默认路径」 |
| 未跟踪文档 | `docs/` 31 个 md + `evaluation/` 29 个 md | 按类型重组：路线图 1 份、检索区 6 份、解析区 1 份、任务书只留现行 8 份 |
| 可再生生成物误入仓库候选 | reports 40 文件（4.1 MB）、worksheets 15 文件、诊断 JSON 1 个 | 只保留最终版报告 14 个，其余 26 个报告 + 全部生成工作表移出 git（先备份到 `data/tmp/`，可再生） |
| 已完成任务书 | `docs/agent_tasks/` 中 8 份（A–H） | 全部移入 `docs/archive/agent_tasks/`，只留追溯索引，不再当待派任务 |

一句话：**代码不用删，文档要按「路线图 / 规范 / 证据报告 / 任务书」四类分开，生成物不进 git，已完成的一律归档。**

## 1. 现状审计（2026-12-23 实测）

### 1.1 Git 状态

- 分支：`main` 与 `origin/main` 同步（`25a5995 优化目录结构`）；暂存区为空，**没有任何分片提交**，全部工作堆在一个工作区。
- 已修改 21 个文件；未跟踪 151 个文件（约 14.1 万行，其中报告 JSON 占约 7 万行，真实代码约 2.5 万行）。
- `explore/*`（5 个）与 `phase1/*`（5 个）分支全部已 merged 进 `main`，本地仍留着 4 个 worktree（`TenderMind-ai-matching` 等）——清理提交后另行处理，本次不动（见 §12）。

### 1.2 未提交代码的四个主题（均已验证健康）

实测 `backend/.venv/bin/python -m pytest backend/tests -q`：**269 passed, 1 skipped**（pgvector 集成测试缺 `P3_TEST_PG_DSN`，属预期跳过）。未提交代码不是半成品，不应删除，应分片提交：

| 主题 | 包含什么 | 是否已进生产路径 |
|---|---|---|
| C1 PDF 上传预检 | `documents.py` 的 `_preflight_pdf`、加密/损坏/零页拒绝、`MAX_PDF_PAGES=500` 配置 | 是，独立小改动 |
| C2 P2 方案 A 检索 | `retrieval.py` 新增 `RetrievalConfig`/`scheme_a_v1`/trace（+715 行），engine 改用 `PRODUCTION_RETRIEVAL_CONFIG`，软化强词/材料类型、上下文扩展、多样性、结构化加分 | **是，方案 A 已成生产默认**（`engine.py:296`） |
| C3 检索诊断持久化 | 新表 `retrieval_diagnostics` + migration `0003`、schema/repo/service 三层、worker 写诊断、results 路由只读接口 | 是（任务 H 交付） |
| C4 P3 效果优先原型 | `backend/app/services/retrieval/` 8 文件（本地 embedding、混合检索、向量索引、远程 SiliconFlow provider、p2_rerank），配置默认关闭，许可闸门 fail-closed | **否**，仅被 `evaluation/` 工具与测试引用，生产 engine 零引用 |

另有一组离线资产：`evaluation/retrieval/`（P0 评测集+工具+报告+标注应用，95 文件）与 `evaluation/parsing/diagnose_parsing_quality.py`（P1 离线诊断，2548 行，无测试、无生产代码改动）。

代码侧唯一不达标处：ruff 在 evaluation 工具中报 53 个问题（`monitor_retrieval_quality.py` 14 个、`diagnose_parsing_quality.py` 12 个等，几乎全是可自动修复的风格项，仅 1 个 `F841` 未用变量）。生产区 `backend/app` 仅 `retrieval.py` 2 个 UP037。处理方式见 §10 第 5 步，不阻塞分片提交。

### 1.3 文档为什么乱（根因）

1. **按阶段编号平铺**：P0/P1/P2/P3 的计划、报告、设计、诊断全在 `docs/` 根目录平铺 14 份，无类型区分；同名主题（如监控）拆成规格+实现附录两份。
2. **计划与报告混写**：P0 是未勾完的执行规范（17 个未勾选），P2/P3 多为已完成报告，却和现行任务书并列，看不出哪些还有效。
3. **任务书三代同堂**：`agent_tasks/` 里现行黑客松任务（3）、赛后候选（5）、已完成前序任务（8）共 17 份，其 README 已自认 A–H「已完成并交付，不应当作当前待派任务」，但文件仍在活跃目录。
4. **生成物与手写文档同级**：`evaluation/retrieval/reports/` 的 40 个文件中，26 个是可由工具重跑的中间实验产物（消融实验 trace、重复基线、>900 KB 的对比 JSON）；`worksheets/` 15 个文件全是 `make_blind_worksheet.py` 的生成输出，其中 A/B 两份工作表字节级完全相同。
5. **索引与正文脱节**：已提交的 `docs/README.md` 索引未收录 P1 系列 2 份、P2 诊断 3 份、P3 门槛/失败复核 2 份；`DEVELOPER_GUIDE.md` 与根 `README.md` 对 CLEAR 后的新配置（`MAX_PDF_PAGES`、scheme_a、诊断接口、远程开关）**零提及，已过期**。

### 1.4 敏感信息与数据边界（提交前已核）

- 密钥扫描：未跟踪文件中仅测试内的假密钥（`secret-key-...`、`test-siliconflow-...`），无真实密钥；`.env` 被 gitignore 覆盖，不会误提交。
- 数据集 `retrieval_pilot_v0`：judgments 为合成自动金标（135 条，`synthetic_generator`）；`materials_blocks.json` 仅含 9 份合成材料（syn_001–009），不含 `tender_001` 原文块。
- 真实案例 trace（`real_case_diagnostic_v0_p2_scheme_a_sanitized_trace.jsonl`，5 行）只含文档 ID/页码/分数/哈希、不含原文片段；提交前仍需人工抽查一遍（见 §10 第 3 步）。

## 2. 清理原则

1. **一主计划**：`PRODUCTION_IMPROVEMENT_PLAN.md` 是唯一路线图。所有阶段性计划书合并/降级为它的附件，不再产生新的平级「计划书」。
2. **四类分开**：路线图（`docs/` 根）、规范与报告（`docs/retrieval/`、`docs/parsing/`）、证据数据（`evaluation/`）、过程档案（`docs/archive/`）。
3. **生成物不进 git**：凡可由工具一键重跑的报告 JSON/trace/工作表，只留最终结论版 md（+ 最终版 JSON），其余移出仓库、纳入 `.gitignore`。删除指「移出 git 并预先备份到 `data/tmp/`」，不是物理销毁。
4. **完成即归档**：任务书、阶段报告交付后移入 `docs/archive/`，活跃目录只留未执行/进行中。
5. **代码按主题分片提交**：每个提交可独立回滚（C1 独立，C2→C3→C4 有依赖顺序，见 §8）；文档合并与对应代码在同一或紧邻提交内落地，引用路径同步更新。

## 3. 目标目录结构

```text
docs/
├── README.md                      # 索引（唯一入口，只列下述现行文档）
├── CLEANUP_PLAN.md                # 本文件，执行后移 archive
├── PRODUCTION_IMPROVEMENT_PLAN.md # ★ 唯一路线图（原样保留在根目录）
├── PROJECT_PLAN.md                # 已提交，保留原地 + 加「背景文档」横幅（不重写 1691 行）
├── DEVELOPER_GUIDE.md             # 已提交，追加一节新配置说明（见 §4.4），不重写
├── architecture/                  # 不动
├── delivery/phase1/               # 不动
├── retrieval/                     # 【新建】P0–P3 全部现行文档收敛于此（6 份）
│   ├── EVALUATION.md              # P0 规范 + 数据/许可边界（合并，见 §4.1）
│   ├── P2_SCHEME_A.md             # P2 首轮报告（改名移动）
│   ├── QUALITY_MONITORING.md      # 监控规格+实现附录合并（见 §4.2）
│   ├── REAL_CASE_DIAGNOSTIC.md    # 真实案例诊断（NEXT_TASK_01 进行中）
│   ├── REAL_EVAL_READINESS.md     # 真实样本就绪门槛（有失效条件，见 §4.3）
│   └── P3_REMOTE.md               # P3 四份合并为一份实验总记录（见 §4.3）
├── parsing/
│   └── OCR_ROUTING.md             # P1 任务 C 设计提案（未实施，保留为提案）
└── agent_tasks/                   # 只留现行：README + HACKATHON×3 + NEXT×5（共 9 份）
    └── docs/archive/
        ├── agent_tasks/           # A–H 已完成任务书（8 份，新建子目录）
        └── retrieval/             # P2 小案例流程演练稿（过程记录）
evaluation/
├── parsing/                       # diagnose 脚本 + DIAGNOSTICS_REPORT.md 保留；诊断 JSON 不进 git
└── retrieval/
    ├── README.md                  # 瘦身为速查入口（链回 docs/retrieval/EVALUATION.md）
    ├── schema/ datasets/ tools/   # 全部保留提交（P0 核心资产）
    ├── annotation_app/            # 保留提交（自包含盲标工具，隔离于生产代码）
    ├── worksheets/                # 只留 README，生成文件出 git
    └── reports/                   # 只留最终版 14 个文件（见 §6.3），其余出 git
```

清理后活跃 md 计数：`docs/` 根 14 份平级未跟踪 → 根目录只剩路线图 1 份，检索主题从根目录 10 份收敛为 `retrieval/` 6 份。

## 4. `docs/` 逐文件裁决

### 4.1 合并组 A：检索评测规范（P0）

| 源文件 | 行数 | 裁决 |
|---|---|---|
| `docs/P0_RETRIEVAL_EVALUATION_PLAN.md` | 547 | **并入** `docs/retrieval/EVALUATION.md` 作为主体（§5 标注规范、§8 指标定义为唯一权威版本） |
| `evaluation/retrieval/README.md`（标注规范摘要/指标口径两节） | 327 | 与上重复：摘要节删除改为链回 EVALUATION.md；`evaluation/retrieval/README.md` 瘦身为「数据集状态+工具命令速查+指针」约 60 行 |
| `evaluation/retrieval/reports/p0_r1_root_cause_review.md` | 219 | **保留原地**：它是 P2 改造的根因证据（非计划），移入 §6.3 保留名单 |

合并时提取 P0 未勾选的 17 项中仍未完成的部分（人工双盲升级 v1）——已由 `NEXT_TASK_01` 承接，不重复抄入新文档，只在 EVALUATION.md §落地步骤注明对应任务书。

### 4.2 合并组 B：P2 三条线

| 源文件 | 行数 | 裁决 |
|---|---|---|
| `docs/P2_RETRIEVAL_IMPROVEMENT_REPORT.md` | 109 | **保留、改名** `docs/retrieval/P2_SCHEME_A.md`，随 C2 提交 |
| `docs/P2_RETRIEVAL_QUALITY_MONITORING.md`（456 行规格） | 456 | **合并**为 `docs/retrieval/QUALITY_MONITORING.md` 主体（含 §9 任务 H 落地记录） |
| `docs/P2_RETRIEVAL_QUALITY_MONITORING_IMPLEMENTATION.md`（140 行附录） | 140 | 并入同上文件末尾「实现附录」一节后删原文件（原就是自称附录的文档） |
| `docs/P2_SMALL_CASE_DIAGNOSTIC.md` | 362 | **归档** `docs/archive/retrieval/`：其自述为「流程演练（仅合成 pilot），无真实材料结论」，是过程记录不是现行报告；QUALITY_MONITORING.md 引用的结论已转述，归档不丢信息 |
| `docs/P2_REAL_CASE_RETRIEVAL_DIAGNOSTIC.md` | 456 | **保留、改名** `docs/retrieval/REAL_CASE_DIAGNOSTIC.md`：5 例真实案例仍是 draft/pending_review，是 NEXT_TASK_01 的进行中产物；头部状态行保留，待金标冻结后转为报告或归档 |

### 4.3 合并组 C：P3 四份 → 一份

| 源文件 | 行数 | 裁决 |
|---|---|---|
| `docs/P3_EFFECT_FIRST_PROTOTYPE.md` | 183 | **并入** `docs/retrieval/P3_REMOTE.md` 主体（原型实现+基准+回退） |
| `docs/P3_REMOTE_API_TEST_PLAN.md` | 139 | 并入同文件「远程试验计划与命令」一节（首轮结论已在其中，与下重复部分只保留一份表述） |
| `docs/P3_RERANK_FAILURE_REVIEW.md` | 137 | 并入同文件「失败案例复核」附录 |
| `docs/P3_REMOTE_COST_RELIABILITY_GATES.md` | 484 | 并入同文件「成本与可靠性门槛」一章（门槛表是 NEXT_TASK_04 的决策输入，保留全文） |
| `docs/P3_REAL_EVAL_SAMPLE_READINESS.md` | 404 | **保留、改名** `docs/retrieval/REAL_EVAL_READINESS.md` 单独成文：它是许可/留出就绪门槛清单，与 P0 规范互补不重复；**失效条件**：NEXT_TASK_01 冻结首个真实评测集时，本文件盘点结论即过期，届时归档并在 EVALUATION.md 留一句结论 |

### 4.4 P1 解析线与已提交文档

| 源文件 | 行数 | 裁决 |
|---|---|---|
| `docs/P1_PARSING_QUALITY_REPORT.md` | 185 | **删除（合并后）**：§2 的预检已落代码 C1、§3 = `DIAGNOSTICS_REPORT.md`、§4 = 下行设计稿；仅 §5「统一后续清单」需抽取——写入 `NEXT_TASK_05` 背景节和主计划 P1 行，抽完即可删 |
| `docs/P1_PARSING_SIGNALS_AND_OCR_ROUTING.md` | 181 | **保留、改名** `docs/parsing/OCR_ROUTING.md`：明确标注的设计提案（未动生产路由），NEXT_TASK_05 输入 |
| `docs/PRODUCTION_IMPROVEMENT_PLAN.md` | 303 | **原地保留、随首个文档提交入库**；仅需把 §9 表中 P0 链接改为 `retrieval/EVALUATION.md` |
| `docs/PROJECT_PLAN.md`（已提交 1691 行） | — | 保留原路径（`README.md`、`DEVELOPER_GUIDE.md`、`experiments/` 多处引用，移动成本高于收益），头部加横幅：「产品背景文档；当前路线以 PRODUCTION_IMPROVEMENT_PLAN.md 为准」 |
| `docs/DEVELOPER_GUIDE.md`（已提交） | 663 | **追加一节**「检索默认配置与诊断接口」（scheme_a_v1 为生产默认、诊断表与 migration 0003、远程开关默认关、`MAX_PDF_PAGES`），约 30 行，不动其余章节 |
| `docs/README.md`（已修改未提交 +9 行） | — | 按 §3 目标结构重写索引表：只列现行文档，归档区只留一句话指针到 `archive/README.md` |

### 4.5 `docs/agent_tasks/` 逐文件裁决（17 份 → 现行 9 份）

| 文件 | 裁决 |
|---|---|
| `HACKATHON_TASK_01/02/03_*.md`（3） | **现行**，原地保留，随主计划入库（主计划 §1.1 的 H0 任务） |
| `NEXT_TASK_02/03/04/05_*.md`（4） | **现行（赛后候选）**，原地保留 |
| `NEXT_TASK_01_REAL_RETRIEVAL_CASES.md` | **进行中**，保留原地，头部加状态：首批 5 例已由 `REAL_CASE_DIAGNOSTIC.md` 产出 draft 状态，待金标冻结 |
| `P3_TASK_A/B/C/D_*.md`、`P2_TASK_E/F/H_*.md`、`P3_TASK_G_*.md`（8） | **全部归档** `docs/archive/agent_tasks/`：`agent_tasks/README.md` 自述 A–H 已交付。归档目录建一页索引：任务 → 交付物映射（A→P3_REMOTE 失败复核附录；B→REAL_EVAL_READINESS；C→P3_REMOTE 门槛章；D→QUALITY_MONITORING 规格；E→archive 诊断稿；F→QUALITY_MONITORING 实现附录+`monitor_retrieval_quality.py`；G→P3_REMOTE+`test_p3_remote_providers.py`，无独立报告；H→QUALITY_MONITORING §9+诊断代码 C3） |
| `agent_tasks/README.md` | 重写为现行索引：只保留「当前一周（3）+ 赛后候选（5）」两表，删除 A–H 相关三节，改为一句归档指针 |

## 5. `evaluation/parsing/` 裁决

| 文件 | 裁决 |
|---|---|
| `diagnose_parsing_quality.py`（2548 行） | 保留提交（C5）：P1 任务 B 离线诊断脚本，生产 parser 零改动；单文件巨型脚本是已知技术债，本次不拆（§12），先修其 12 个 ruff 风格项 |
| `DIAGNOSTICS_REPORT.md`（314 行） | 保留原地提交：与 `REPORT.md` §6 新摘要互链，结论边界声明完整 |
| `parsing_quality_diagnostics.json`（10600 行 / 309 KB） | **出 git**（脚本可完全再生），纳入 `.gitignore`；提交前移入 `data/tmp/` 备份 |
| `REPORT.md`（已修改 +23 行） | 保留修改，随 C5 提交 |

## 6. `evaluation/retrieval/` 裁决（95 个未跟踪文件，5.1 MB）

### 6.1 保留提交：数据集 + schema + 工具（核心资产）

- `datasets/retrieval_pilot_v0/` 7 文件、`schema/` 4 文件：P0 资产本体（synthetic 金标 135 条），全部提交；两个 0 字节文件（`disagreements.jsonl`、`exclusions.jsonl`）保留占位。
- `tools/` 15 文件：校验/脱敏/评测/监控/P3 工具链，全部提交（`monitor_retrieval_quality.py` 4242 行单体先修 ruff，含 1 个 `F841` 必修）。

### 6.2 出 git：`worksheets/` 生成物（15 文件，留 1）

`make_blind_worksheet.py` 可一键再生全目录，故：只保留 `worksheets/retrieval_pilot_v0/README.md`（改为生成说明），其余 14 个（`worksheet_A/B.csv` 字节级重复、9 份 `materials/syn_*.md`、`materials_blocks.json`、`pool_review_template.jsonl`、`query_list.md`）移出 git 并 gitignore。使用流程改为：`run make_blind_worksheet.py → 再启 annotation_app`，写入 worksheets README 与 §6.4 标注应用 README 一句。

### 6.3 `reports/` 40 文件 → 保留 14、移出 26

保留（最终结论版，随 C2/C5 提交）：

```text
p0_r1_root_cause_review.md
retrieval_pilot_v0_p2_00_baseline.{md,json}        # 作为唯一基线
retrieval_pilot_v0_p2_06_scheme_a.{md,json,_trace.jsonl}
retrieval_pilot_v0_p2_summary.json
retrieval_pilot_v0_p2_06_scheme_a_monitoring.md    # JSON 255KB 可再生，不留
p3_components_benchmark.{md,json}
retrieval_pilot_v0_p3_hybrid_comparison.md
retrieval_pilot_v0_p3_remote_embedding.md
retrieval_pilot_v0_p3_remote_rerank.md
real_case_diagnostic_v0_p2_scheme_a_sanitized_trace.jsonl
```

移出 git（先移 `data/tmp/cleanup_backup_20261223/reports/`，再删工作区文件；全部可由 §6.1 工具用 `--retriever` preset 重跑）：`retrieval_pilot_v0_baseline.*` 三件套（与 p2_00 基线重复，留一即可，注意把 `evaluation/retrieval/README.md` 中指向它的链接改到 p2_00）、p2_00 的 trace、`p2_01`~`p2_05` 消融实验三件套 15 个、p2_06 monitoring 的 JSON、p3 三组实验的 JSON+trace 6 个，共 26 个（约 2.4 MB）。

### 6.4 `annotation_app/`（13 文件）：保留、隔离提交

独立 FastAPI+SQLite 盲标应用（含 `test_annotation_app.py` 且在 269 全绿内），是 NEXT_TASK_01 人工复核的现成工具。自包含（自带 Dockerfile/compose/requirements），以单独文档提交（C6）收敛，README.md 头部加一句「评测工具，非产品功能」。`data/tmp/annotation_app/` 数据库已在忽略范围内，无需处理。

## 7. 未提交代码审查结论（与提交顺序）

已改 21 文件 + 新增后端 16 文件的主题归属与风险：

- **C1 预检**风险最低：拒绝路径均有测试（损坏/加密/零页/超页、失败不留残留文件）。
- **C2 方案 A**是行为变更（生产默认从 baseline 切到 scheme_a_v1）：提交信息须写明 `BREAKING` 级说明（匹配结果可能变化），且必须与 `P2_SCHEME_A.md` + pilot 报告同批落地，禁止单独裸提代码。
- **C3 诊断持久化**依赖 C2 的 trace 数据结构；含新表+migration 0003，提交前在本地库执行一次 `alembic upgrade head` 验证（worker 写入失败不吞异常的兜底逻辑已在 `worker.py` 中，需在 CI 无库环境确认测试用替身——现有测试已全绿）。
- **C4 P3 原型** `services/retrieval/` 全是新文件、零生产引用；同步包含 `config.py` 远程开关与 `policy.py` 新 target 的 hunks——这两处与 C1 的 `MAX_PDF_PAGES` hunks 在同一文件，必须用 `git add -p` 按 hunk 分片，不能按文件整提。
- `engine.py`、`matching.py` 同时含 C2 与 C3 的改动，同样需要 hunk 级分片（C2 提检索调用点，C3 提诊断拼装点）。

## 8. 提交切片（顺序即依赖顺序）

| 提交 | 信息模板 | 内容 | 前置 |
|---|---|---|---|
| C1 | `feat(analysis): reject corrupt/encrypted/oversized PDFs at upload` | `documents.py` 预检、`config.py` MAX_PDF_PAGES hunk、`.env.example`/`docker-compose.yml` 对应行、`tests/api/helpers.py`、`test_projects_documents.py`、（`test_persistence_isolation.py` 若属预检回归一并） | 无 |
| C2 | `feat(retrieval): adopt scheme A (soft filters, context, diversity) as production default` | `retrieval.py`、`engine.py` 检索 hunks、`matching.py` 候选子集 hunks、`test_retrieval.py`、`test_matching.py`、P0 评测资产（evaluation/retrieval 的 datasets/schema/tools/reports 保留集）、`P2_SCHEME_A.md`、`EVALUATION.md` | C1 |
| C3 | `feat(retrieval): persist per-requirement retrieval diagnostics` | 诊断三层新文件、migration 0003、`tables.py`/`models/__init__.py`、`repositories/analysis.py`、`results.py`、`projects/analysis.py`、`worker.py`、`engine.py`/`matching.py` 的诊断 hunks、`test_retrieval_diagnostics.py`、`test_retrieval_diagnostics_persistence.py`、`QUALITY_MONITORING.md`（含任务 H 节） | C2 |
| C4 | `feat(retrieval): add P3 hybrid/remote provider prototype (default off)` | `services/retrieval/` 8 文件、`config.py` 远程 hunks、`policy.py`、`test_p2_rerank.py`、`test_p3_hybrid_retrieval.py`、`test_p3_remote_providers.py`、`P3_REMOTE.md` | C2（引用 `RetrievalConfig`） |
| C5 | `feat(evaluation): P1 parsing quality offline diagnostics + retrieval monitoring tool` | `evaluation/parsing/` 三件保留、`REPORT.md` §6、`tools/monitor_retrieval_quality.py`（或并入 C2；二选一，勿重复）、`backend/tests/evaluation/` 5 文件 | 无（建议 C2 后） |
| C6 | `docs: reorganize plans into roadmap/retrieval/parsing/archive + annotation app` | 主计划书入库、§4 全部文档移动/合并结果、`agent_tasks/README.md` 重写、A–H 归档、`docs/README.md` 索引、DEVELOPER_GUIDE 追加节、PROJECT_PLAN 横幅、evaluation README 瘦身、annotation_app 13 文件、`.gitignore` 变更（§9） | C1–C5 |

> C5 与 C2 的边界：`backend/tests/evaluation/` 同时覆盖 P0 工具与监控报告器，整体提在 C5 即可，C2 只提生产侧测试。若执行中发现 C2 代码被 evaluation 测试依赖，则把 evaluation 测试提前到 C2，C5 只留 parsing 部分。

## 9. `.gitignore` 增量（随 C6 提交）

```gitignore
# Regenerable evaluation artifacts (rerun tools under evaluation/retrieval/tools/)
evaluation/parsing/parsing_quality_diagnostics.json
evaluation/retrieval/worksheets/retrieval_pilot_v0/materials/
evaluation/retrieval/worksheets/retrieval_pilot_v0/materials_blocks.json
evaluation/retrieval/worksheets/retrieval_pilot_v0/pool_review_template.jsonl
evaluation/retrieval/worksheets/retrieval_pilot_v0/query_list.md
evaluation/retrieval/worksheets/retrieval_pilot_v0/worksheet_*.csv
evaluation/retrieval/reports/*.json
!evaluation/retrieval/reports/retrieval_pilot_v0_p2_00_baseline.json
!evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a.json
!evaluation/retrieval/reports/retrieval_pilot_v0_p2_summary.json
!evaluation/retrieval/reports/p3_components_benchmark.json
evaluation/retrieval/reports/*_trace.jsonl
!evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl
!evaluation/retrieval/reports/real_case_diagnostic_v0_p2_scheme_a_sanitized_trace.jsonl
```

注意：已有文件需先移出工作区（§10 第 3 步），`.gitignore` 只防新增，不自动 untrack 已有文件——本次被移出文件均未提交，直接移走即可。

## 10. 执行步骤（按序，每步可停下复核）

- [x] **第 0 步 备份**：`git branch backup/pre-cleanup-20261223`（锚定基线）；把 §6.3 移出名单、§6.2 生成物、诊断 JSON 复制到 `data/tmp/cleanup_backup_20261223/`（保留相对路径，约 4 MB）。
- [x] **第 1 步 修 ruff**：`backend/.venv/bin/python -m ruff check --fix backend/app evaluation/parsing/diagnose_parsing_quality.py evaluation/retrieval/tools`，人工处理剩余（`F841`、PLC0206）并 `pytest` 复跑确认无行为变化。
- [x] **第 2 步 文档合并/移动**（工作区内）：按 §4 建 `docs/retrieval/`、`docs/parsing/`、`docs/archive/agent_tasks/`、`docs/archive/retrieval/`；完成四组合并（EVALUATION / QUALITY_MONITORING / P3_REMOTE / P1_REPORT 抽取后删）；改 `PRODUCTION_IMPROVEMENT_PLAN.md` §9 P0 链接、DEVELOPER_GUIDE 追加节、PROJECT_PLAN 横幅、`docs/README.md` 与 `agent_tasks/README.md` 索引、`evaluation/retrieval/README.md` 瘦身。
- [x] **第 3 步 移出生成物**：按 §5/§6.2/§6.3 把备份过的文件移出工作区（`mv` 到 `data/tmp/cleanup_backup_20261223/` 原位）；人工抽查 `real_case_..._sanitized_trace.jsonl` 无原文片段；改 evaluation README 中 baseline 链接指向 p2_00。
- [x] **第 4 步 加 .gitignore**（§9 全文）并确认 `git status` 中生成物消失。
- [x] **第 5 步 分片提交**：按 §8 的 C1→C6 顺序提交，C2/C3/C4 用 `git add -p` 按 hunk 分文件；每片提交后跑 §11 对应验证子集再继续。
- [x] **第 6 步 收尾**：把本文件 `git mv` 到 `docs/archive/CLEANUP_PLAN.md`（单独 docs 提交或并入 C6 末尾说明）；`git push` 前再跑一次全量测试；推送后另行议题：删除已 merged 的 `explore/*`、`phase1/*` 分支与本地 worktree（不在本计划内执行）。

### 执行记录（2026-12-23）

- 第 0–4 步按计划完成：备份分支 `backup/pre-cleanup-20261223`；41 个生成物（reports 移出名单 26 + worksheets 生成物 14 + 解析诊断 JSON，原位备份到 `data/tmp/cleanup_backup_20261223/` 后移出工作区）；真实案例 trace 经抽查确认仅含元数据键（document/page/分数/哈希），无原文片段字段。
- 第 1 步偏差：evaluation 工具的扩展规则问题未全改（理由见 §11 修订口径）；实际修复 26 项安全自动修复 + F841 + 测试文件 4 处 E501，`backend/app` + `backend/tests` 在项目规则集下 0 error，269 测试全绿。
- 第 5 步偏差：计划 6 提交实际为 **5 提交**。C2（方案 A）与 C3（诊断持久化）原打算按 hunk 分片，但 `engine.py`/`matching.py` 的诊断拼装与方案 A 调用点在同一函数/hunk 内纠缠 hunk 级拆分不可编译，故合并为一提交（提交信息已注明）；`evaluation/retrieval/tools/` 与 `backend/tests/evaluation/` 随 C5 落地（其引用的 P3 服务在 C4 已就位）；`annotation_app/` 本体在 C6、其测试已随 C5 提交（中间提交隔离检出时该测试文件需 C6，本计划最终态一致）。C1 用 `git apply --cached` 按 hunk 分片完成（config/`.env.example` 各只取第 1 个 hunk）。

## 11. 验收标准

- `git status`：无 modified、untracked 只剩预期忽略项；提交历史出现 C1–C6 六个主题提交，工作区干净。
- `backend/.venv/bin/python -m pytest backend/tests -q`：≥269 passed（可多不可少），pgvector 1 skipped 可接受。
- `ruff check backend/app backend/tests`（项目配置选择集 E/F/I/UP/B）：0 error。evaluation 工具不在项目配置的规则集覆盖内（仓库根目录无 ruff 配置，已提交的旧评测脚本在扩展默认规则下同样报错），第 1 步仅修复其安全自动项与 1 个 F841 真问题；扩展规则（BLE/SIM/EXE 等）留待工具专项议题，不作为本次门槛。
- 文档约定：`docs/` 根目录除路线图/总览/指南外无平铺计划书；`docs/README.md` 索引中的每个链接可打开；`grep -r "P0_RETRIEVAL_EVALUATION_PLAN\|P3_RERANK_FAILURE_REVIEW\|P1_PARSING_QUALITY_REPORT" docs evaluation backend --include="*.md" --include="*.py"` 仅命中 archive 索引或已更新的新路径，无断链。
- 数据约定：`git ls-files evaluation/retrieval/reports` 恰为 §6.3 保留 14 项；`worksheets/` 仅剩 README；仓内最大单文件 < 500 KB（原 932 KB 的 p3 hybrid JSON 已移出）。
- 合并无损：EVALUATION.md 含 P0 的标注规范与指标两节完整原文；QUALITY_MONITORING.md 含实现附录并可通过其中的复现命令生成监控样例 md；P3_REMOTE.md 含门槛表完整原文。

## 12. 明确不做（防止清理扩散成重构）

- 不拆 `monitor_retrieval_quality.py`（4242 行）、`diagnose_parsing_quality.py`（2548 行）等单体工具，不移动 `backend/tests/evaluation/` 的位置——单独议题（后端测试目录收纳 evaluation 测试的历史安排保持现状）。
- 不删 `annotation_app/`、不合并其与生产前端——它是隔离工具，有测试覆盖。
- 不重写 `PROJECT_PLAN.md`/`DEVELOPER_GUIDE.md` 正文，不改 `experiments/` 与已关闭的 phase1/explore 分支内容。
- 不处理分支/worktree 删除、不处理前端与 contracts（本次 git 状态零改动，确非其问题）。
- 不借清理之名新增功能：所有合并都是搬运+去重标题，结论性原文一段不改（改口径须另开议题）。

## 13. 风险与回滚

| 风险 | 缓解 |
|---|---|
| hunk 分片把 C2/C3 改动切碎导致中间提交不可编译 | 每提交后立即跑该层测试子集（C2：`test_retrieval/test_matching`；C3：诊断两套测试；C4：p3 三套测试）；失败则 `git reset --soft HEAD~1` 重切 |
| 删除生成物后发现某报告是唯一证据 | 第 0 步已全量备份到 `data/tmp/cleanup_backup_20261223/`，且保留名单含每组实验的最终结论版；恢复即 `mv` 回原位 |
| 文档合并丢段落 | 按 §11 的「合并无损」逐节对照源文件行数与 §清单；合并提交前用 `git diff --stat` 核对新旧文件行数差在预期去重范围内（每组合并 ≤15% 删减） |
| 真实案例 trace 含敏感片段 | 第 3 步提交前人工抽查并 grep 常见原文特征；有疑虑则连该文件一并移出，仅保留 REAL_CASE_DIAGNOSTIC.md 的脱敏叙述 |
| 推送到远端后他人已基于旧结构引用 | 本次在 `main` 直提六片，推送后在提交信息与 PR 描述中列路径映射表（旧→新）；archive 索引提供旧文件名检索 |
