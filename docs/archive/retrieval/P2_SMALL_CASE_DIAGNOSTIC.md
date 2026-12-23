# P2 小规模高影响案例诊断（流程演练）

- 日期：2026-12-23
- 任务书：[P2_TASK_E_SMALL_CASE_DIAGNOSTIC.md](../agent_tasks/P2_TASK_E_SMALL_CASE_DIAGNOSTIC.md)
- 输入依据：[P2 检索改进报告](../../retrieval/P2_SCHEME_A.md)、[P3 reranker 失败核查](../../retrieval/P3_REMOTE.md)、[P3 真实评测样本就绪度](../../retrieval/REAL_EVAL_READINESS.md)、[P2 检索质量监控方案](../../retrieval/QUALITY_MONITORING.md)
- 状态：**流程演练（仅合成 pilot）；没有形成真实材料质量结论**
- 边界：本次未调用任何远程 API；未修改检索实现、配置、排序、过滤规则或生产默认；未把临时目录中的原文复制到报告或 Git；报告不含原文摘录、主体信息、凭据或未授权派生文本。

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 复核案例数 | **4 条**：`rq_tender001_r01`、`rq_tender001_r17`、`rq_tender001_cross_subject`、`rq_tender001_r07` |
| 数据与许可范围 | 仅使用 `retrieval_pilot_v0` 合成受控 pilot 的既有 P2 Scheme A trace、报告、自动金标和合成材料冻结块元数据；**未使用任何真实材料正文或真实项目材料池** |
| 主要失败类型（仅这 4 例的计数，不作比例或总体推断） | 有正证据低排名（`RANKING_LOW`）**3 例**；无证据误召回（`STRONG_TERM_LEXICAL_MISS` 主因，伴随材料类型规则回退/低信息量词项过阈值）**1 例** |
| 未观察到的问题（仅限本批 4 例） | 无候选未召回；无解析块定位缺失；无跨项目候选；24/24 返回候选定位回查通过；无候选级引用回查失败 |
| 标注与复核状态 | 金标全部来自 `synthetic_generator` 自动生成；`annotation_status=generated`，不是 `human_adjudicated`，没有双人标注、业务复核或仲裁记录；`cross_subject` 的派生说明仍待人工确认 |
| 真实质量对照集建议 | **有条件值得投入，但当前不直接启动 20–30 条正式真实质量对照集**。先补齐逐份本地查看授权记录、真实完整材料池、真实项目 3–5 例诊断、双人标注与业务复核、项目级切分，再扩展到 20–30 条；不得用合成 pilot 补足真实分母 |

> **流程演练声明**：本地真实材料查看范围无法按任务要求逐份核对到“指定复核者、用途、授权依据”的记录，因此本报告只完成合成 pilot 的流程演练与失败类型诊断。它不构成真实材料检索质量结论，也不构成对 P2 方案在生产/真实语料上的效果判断。

## 1. 复核范围与案例选择理由

案例从现有 P2 Scheme A 报告的 4 个错误案例中全部纳入，没有为凑数增加第 5 例；样本不足的类别如实缩小范围。

| 案例 | P2 Scheme A 触发信号 | 证据结构 | 选择理由 |
|---|---|---|---|
| `rq_tender001_r01` | `low_rank`：首个相关候选 rank=2 | 单文档、单证据组、text+table 多 span | 覆盖“有证据低排名/错块占首位”；文档 rank=1 已命中但为首个错误块，证据块在 rank=2 命中 |
| `rq_tender001_r17` | `low_rank`：首个相关候选 rank=3 | 3 个正证据组（2 decisive + 1 grade 2），涉及 3 份合成材料 | 覆盖“有证据块低排名”；所有金标组均已进入 top-6，但前两位被非证据文本块占据 |
| `rq_tender001_cross_subject` | `low_rank`：联合组完成 rank=6 | 跨文档联合组（`joint_support=true`），两个必需 table 事实块 | 覆盖“跨文档联合证据排名靠后”；联合组在 @6 恰好完整，属于近阈值案例 |
| `rq_tender001_r07` | `no_evidence_false_retrieval`：返回 6 个候选，`judged_false=6` | 无证据 query（材料池 9 份合成材料均无相关证据） | 覆盖“无证据误召回”；唯一仍保留的误召回案例 |

补充说明：

- 引用回查问题在本批未形成可复核失败案例：4 例在报告中 `citation_grounding_rate=1.0`，共 24/24 候选定位通过；离线 pilot 不产生模型引用，`CIT-2` 没有可观测数据，列为 `UNKNOWN`，没有强行纳入“引用失败”案例。
- 解析缺失在本批未出现：4 例目标金标块与 24 个候选块均能在冻结块元数据中定位，目标块无 warning、`needs_ocr=false`；且 pilot 没有真实扫描/OCR 样本，不能据此判断真实 OCR 解析风险。
- 4 例均为合成企业材料上的检索案例；`tender_001` 只作为已入库 pilot 查询元数据来源，本报告没有对其真实正文进行复核、引用或摘录。

## 2. 许可状态、数据与配置

### 2.1 本地查看授权核对与真实复核阻塞

| 数据类别 | 现有许可状态 | 本轮处理 |
|---|---|---|
| `retrieval_pilot_v0` 中 9 份合成企业材料 `syn_001`～`syn_009` | manifest 与 `documents.jsonl` 均标记 `synthetic=true`、`committed_to_git=true`，明确可用于本地评测与仓库共享；`external_provider_allowed=false` | **使用**（仅合成材料；仅看元数据/定位/分数，不摘录正文） |
| 真实招标文件 `tender_001` | `public_real`；平台未明示再分发许可；pilot `license_note` 仅允许复用已入库 `source_text` 定位片段，新增 quote 需逐份确认；pilot 中 `external_provider_allowed=false` | 仅使用已入库的 pilot 查询/自动判断元数据；不新增真实正文复核、不摘录 |
| 其余 7 份真实招标文件、5 份真实企业材料（`material_real_001`～`005`） | manifest 仅标注“仅内部研究与展示评测”，未设置 `external_provider_allowed`，无逐份本地查看授权依据、指定复核者和用途记录 | **不使用** |
| 本地 PostgreSQL 35 条验收文档/节选副本 | 仅有 2026-12-21 Phase 1 本地验收会话授权；含重复副本与 `tender_001` 节选；不是数据集级或正式评测许可 | **不使用** |
| 真实材料远程外发 | 全部未获 embedding/reranker 目标级许可；本任务也不允许远程调用 | **不使用、不调用** |

关于会话中的补充说明：用户回复“本地查看范围确认都可查看与公开”。本报告将其记录为**概括性查看说明**，但它没有给出逐份文档的授权依据、指定复核者身份、使用用途/期限，也没有形成可审计的授权记录；“公开可下载/可查看”也不能按任务书推定评测许可或外发许可。按任务书第 2 步的 fail-closed 要求，本轮**未据此使用真实材料**，仅用合成 pilot 完成流程演练。

真实材料复核阻塞项（需要在后续任务中解除）：

1. 缺少逐份文档的本地查看授权记录：授权依据、指定复核者 ID/角色、用途（仅本地诊断/标注/正式评测）、期限与范围不明确。
2. 现有真实企业材料不是任一招标项目的完整响应材料池；`tender_004` matching cases 使用的 `material_real_001`～`004` 来自其他公开项目，不能直接当作 `tender_004` 的完整真实材料池。
3. 目前没有真实项目上的 P2 Scheme A 离线检索 trace、冻结材料池或逐文档许可快照；只有合成 pilot 的检索结果。
4. 没有真实语料的人工双盲标注、业务复核/仲裁记录，也没有真实 OCR/扫描或已复核表格行/跨文档/无证据样本。
5. `tender_001` 的真实解析块虽然存在，但其 pilot 许可说明只覆盖已入库定位片段；本轮不将真实正文纳入复核。

### 2.2 数据版本、配置与复现身份

| 项 | 值 |
|---|---|
| 数据集 | `retrieval_pilot_v0`（`status=pilot`，`label_provenance=synthetic_generator`，`quality_conclusion_allowed` 不成立） |
| 项目与规模 | 1 个项目 `proj_tender_001`；15 条 query（7 正证据 / 8 无证据）；10 份文档（`tender_001` + 9 份合成企业材料）；135 条自动判断；134 个 evidence groups |
| 数据切分 | 全部 `pilot`；`split_status=pilot_single_project_not_statistically_independent`；不是留出集 |
| 来源 revision | `25a59953965214f9e769f8139e0855ceaa8df26e` |
| 检索器 / 配置版本 | `bm25_scheme_a` / `scheme_a_v1`（`PRODUCTION_RETRIEVAL_CONFIG` 未改动） |
| 报告 `retrieval_config_hash` | `624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5` |
| 策略 hash（报告 `retrieval_policy_hash` / trace `diagnostics.config_hash`） | `89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c` |
| `implementation_sha256` | `d0047b7da780d213f409b611fa76edd683106ba6d97423863d367b371c4887e6`（已核对，与当前工作区 `backend/app/services/analysis/retrieval.py` 一致） |
| 检索设置 | `top_k=6`、`min_score=0.05`、`strong_term_policy=soft_coverage`、`material_type_policy=soft_fallback`、`diversity_policy=document_block_type`、`expand_adjacent_blocks=1`、`facts_summary` 离线基线禁用 |
| 解析器 | `pdfplumber 0.11.11`，manifest 配置 hash `2c61ed1123a7502f229085892fc8140f6f98936a51aa67cc9f7b9acef6fe6556` |
| Trace 来源 | `evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl`（第 1/6/10/15 行分别对应 `r01`/`r07`/`r17`/`cross_subject`） |
| 报告来源 | `evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a.{json,md}` |
| 金标来源 | `evaluation/retrieval/datasets/retrieval_pilot_v0/judgments.jsonl`（`label_source=synthetic_generator`） |
| 冻结块元数据 | `data/tmp/retrieval/retrieval_pilot_v0/blocks/syn_*.json`（本地忽略目录；本报告只派生 block 类型、长度、warning 等元数据，不复制正文） |

> Hash 口径提醒：报告顶层 `retrieval_config_hash=624b...` 包含策略字段、`top_k/min_score` 与实现文件 SHA-256；trace 的 `diagnostics.config_hash=89d7...` 只覆盖策略字段，等于报告中的 `retrieval_policy_hash`。下文每例均同时列出，避免混用。

## 3. 逐案例诊断

通用说明：

- 4 例的复核状态均为：**流程演练 / `synthetic_generator` 自动标签 / 未经人工复核（非 `human_adjudicated`）**。
- 下表 block 定位均位于各文档第 1 页；为压缩表格，block ID 省略前缀 `block_0001_`，例如 `0030` 表示 `block_0001_0030`。
- trace 中 `anchor_block_type` 当前为 `null`；anchor 类型与块长度由冻结块元数据只读关联得到。trace 的 `evidence_group_id` 恒为 `null`，金标命中通过 `(document_id, page_number, block_ids)` 与 `judgments.jsonl` 的 span 交集判定。
- 表格中的“金标命中”只表示候选窗口是否覆盖该 query 的 grade≥2 证据 span；不代表人工确认的最终相关性。

### 3.1 `rq_tender001_r01`（有证据低排名）

**元信息**

| 项 | 值 |
|---|---|
| 数据集 / Query / 项目 | `retrieval_pilot_v0` / `rq_tender001_r01` / `proj_tender_001`；`qualification`，`mandatory=true` |
| 池状态 | `has_positive_evidence`；1 个正证据组（其中 1 个 decisive） |
| 复核状态 | 流程演练；`synthetic_generator` 自动标签；未经人工复核（非 `human_adjudicated`） |
| Trace 定位 | `retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl` 第 1 行；报告 `per_query` 同名记录 |
| 配置 hash | `retrieval_config_hash=624b...`；策略 `89d7...`（同第 2.2 节） |
| 金标证据组 | `eg_rq_tender001_r01_syn_001`：`syn_001`，page 1，span `block_0001_0001`（text，8 字符）与 `block_0001_0028`（table，369 字符）；grade=3，supports |

**候选与定位**

| rank | 文档 | block 窗口 | anchor（类型/长度） | score（关键分项） | 金标命中 | 观察 |
|---:|---|---|---|---:|---|---|
| 1 | `syn_001` | `0011-0013` | `0012`（text/47） | 1.475（norm 1.0，strong 1.0，structured 0.5） | 否 | 非金标文本块排首位 |
| 2 | `syn_001` | `0027-0028` | `0028`（table/369） | 0.496854（norm 0.121854，strong 0.5） | 是（`0028`） | 首个相关候选；table 事实块 |
| 3 | `syn_001` | `0000-0002` | `0001`（text/8） | 1.447823（norm 0.972823，strong 1.0，structured 0.5） | 是（`0001`） | 分数高于 rank 2，但排在其后 |
| 4 | `syn_001` | `0026-0028` | `0027`（text/58） | 0.85395（norm 0.37895，strong 1.0，structured 0.5） | 是（经相邻扩展覆盖 `0028`） | 扩展窗口命中 |
| 5 | `syn_001` | `0025-0027` | `0026`（text/14） | 0.626398（norm 0.251398，strong 0.5） | 否 | — |
| 6 | `syn_001` | `0024-0026` | `0025`（text/63） | 0.523604（norm 0.148604，strong 0.5） | 否 | — |

**观察事实**

- 证据指标：Evidence Recall@1=0.0，@3=1.0，@6=1.0；MRR=0.5；文档 Success@1=1.0，但 @1 存在 `wrong_block_only_gold_document_ids=["syn_001"]` 与 `document_hit_without_evidence_block=true`；`error_cases` 记为 `low_rank: first relevant candidate rank=2`。
- 过滤漏斗：`total_blocks=287`、`excluded_project=0`、`excluded_material_type=258`、`excluded_strong_term_document=0`、`eligible_blocks=29`、`excluded_no_matched_terms=23`、`excluded_below_min_score=0`、`truncated_by_top_k=0`、`returned=6`。
- 策略计数：`strong_term_fallback_candidates=0`、`material_type_fallback_candidates=0`、`structured_boosted_candidates=3`、`diversity_suppressed=4`、`diversity_backfilled=4`、`context_expanded_candidates=6`、`deduplicated_candidates=0`。所有 6 个候选均来自唯一允许类型文档 `syn_001`。
- 引用回查：`citation_grounding_rate=1.0`（6/6）；所有候选 block 均可在冻结块中定位，无缺失。

**根因分类与依据**

- 主归因：**`RANKING_LOW`（证据块低排名）**。证据块 `syn_001 block_0001_0028` 已在 rank 2 命中且窗口经相邻扩展覆盖，`0001` 也在 rank 3 候选窗口内；不是候选未召回，不是材料类型/强词误过滤，也不是解析缺失。
- 次因/伴随观察：**`CONTEXT_TABLE_BOUNDARY`（长表格字段块与短说明/模板文本块的排序竞争）**。rank 1 的非金标文本块长度仅 47 字符且 `normalized_bm25=1.0`、`strong_term=1.0`、`structured=0.5`；rank 2 的 table 事实块长 369 字符、`normalized_bm25=0.121854`、`strong_term=0.5`。配置启用了按 `(document_id, anchor_block_type)` 的多样性与 overflow backfill；rank 2 分数低于 rank 3，说明最终 rank 顺序不是分数降序（与监控方案第 1.3 节口径一致）。
- 可能解释（不作因果外推）：短说明块与查询词面重合更高，长表格事实块受长度归一无优势；多样性首轮保留了一个 text 与一个 table 候选，使 table 证据块进入 rank 2，但未能使其成为 rank 1。逐候选 `selection_stage` 未落盘，无法仅凭 trace 证明 rank 2 的首轮/回填归属。

**未决项**

- 没有人工业务复核确认 `block_0001_0001`（短标题 span）与 `block_0001_0028`（table 事实 span）在最终证据判定中的权重关系。
- trace 未记录 `selection_stage`；`anchor_block_type` 未落盘，本报告的 block 类型来自冻结块元数据关联。
- 合成标签来自生成器，不能推断真实证照类材料的低排名机制或发生率。

---

### 3.2 `rq_tender001_r17`（有证据低排名/近阈值）

**元信息**

| 项 | 值 |
|---|---|
| 数据集 / Query / 项目 | `retrieval_pilot_v0` / `rq_tender001_r17` / `proj_tender_001`；`scoring`，`mandatory=false` |
| 池状态 | `has_positive_evidence`；3 个正证据组（2 个 decisive，1 个 grade=2） |
| 复核状态 | 流程演练；`synthetic_generator` 自动标签；未经人工复核（非 `human_adjudicated`） |
| Trace 定位 | `retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl` 第 10 行 |
| 配置 hash | `retrieval_config_hash=624b...`；策略 `89d7...`（同第 2.2 节） |
| 金标证据组 | `eg_rq_tender001_r17_syn_004`：`syn_004` page 1 `block_0001_0030`（table/365），grade=3，supports；`eg_rq_tender001_r17_syn_005`：`syn_005` page 1 `block_0001_0030`（table/321），grade=3，contradicts；`eg_rq_tender001_r17_syn_006`：`syn_006` page 1 `block_0001_0030`（table/350），grade=2，unknown |

**候选与定位**

| rank | 文档 | block 窗口 | anchor（类型/长度） | score（关键分项） | 金标命中 | 观察 |
|---:|---|---|---|---:|---|---|
| 1 | `syn_004` | `0010-0012` | `0011`（text/55） | 1.504167（norm 1.0，strong 0.8333，structured 0.75） | 否 | 非金标文本块排首位 |
| 2 | `syn_005` | `0009-0011` | `0010`（text/66） | 1.474643（norm 0.970476，strong 0.8333，structured 0.75） | 否 | 非金标文本块排第二 |
| 3 | `syn_005` | `0029-0030` | `0030`（table/321） | 0.817791（norm 0.238624，strong 0.8333，structured 0.75，table_field 0.5） | 是（`0030`） | 首个相关候选；grade=3 contradicts |
| 4 | `syn_004` | `0029-0030` | `0030`（table/365） | 0.662654（norm 0.16682，strong 0.6667，structured 0.25，table_field 0.5） | 是（`0030`） | grade=3 supports |
| 5 | `syn_006` | `0029-0030` | `0030`（table/350） | 0.655188（norm 0.167688，strong 0.5，structured 0.25，table_field 0.5） | 是（`0030`） | grade=2 unknown |
| 6 | `syn_006` | `0000-0002` | `0001`（text/12） | 0.552408（norm 0.139908，strong 0.5，structured 0.25） | 否 | 非金标文本块 |

**观察事实**

- 证据指标：Evidence Recall@1=0.0、@3=0.333333、@5=1.0、@6=1.0；decisive Recall@3=0.5、@5=1.0；MRR=0.333333；`wrong_block_only_gold_document_ids` 在 @1/@3 为 `["syn_004"]`，@5/@6 清空；`error_cases` 记为 `low_rank: first relevant candidate rank=3`。
- 过滤漏斗：`total_blocks=287`、`excluded_project=0`、`excluded_material_type=194`、`excluded_strong_term_document=0`、`eligible_blocks=93`、`excluded_no_matched_terms=80`、`excluded_below_min_score=0`、`truncated_by_top_k=3`、`returned=6`。
- 策略计数：`strong_term_fallback_candidates=0`、`material_type_fallback_candidates=0`、`structured_boosted_candidates=13`、`diversity_suppressed=4`、`diversity_backfilled=0`、`context_expanded_candidates=6`、`deduplicated_candidates=0`。排除的 194 个块为非 `project_experience` 材料；3 份金标文档均未被类型或强词门槛过滤。
- 引用回查：`citation_grounding_rate=1.0`（6/6）；所有候选块均可定位。

**根因分类与依据**

- 主归因：**`RANKING_LOW`（证据块低排名）**。3 个金标组分别在 rank 3/4/5 命中，@6 全部召回；不是候选漏召回，不是解析缺失，也不是过滤误伤；`truncated_by_top_k=3` 但被截断的并非本 query 的目标金标块。
- 次因/伴随观察：**`CONTEXT_TABLE_BOUNDARY`（长 table 事实块相对短文本块的排序劣势）**。rank 1/2 是 55–66 字符的文本块，BM25 约 88.6–89.3、`normalized_bm25` 约 0.97–1.0、`structured=0.75`；rank 3/4/5 的 321–365 字符 table 事实块 BM25 约 71.7–73.2、`normalized_bm25` 约 0.17–0.24，即使获得 `strong_term`、`material_type`、`structured`、`table_field` 加分仍低于前两名。
- 可能解释（不作因果外推）：合成文档中的说明/页眉类短块与 query 词面高度重合，长表格事实块因长度归一和字段分散而排名靠后；该解释与 P3 reranker 核查中“短标签/说明块获得高排序分”的观察方向一致，但本任务不据此推断真实语料或任何模型的整体能力。

**未决项**

- `truncated_by_top_k=3` 的另外落选候选未保存在 trace 中（只有 top-6）；无法确认它们在完整排序中的具体分数与位置。
- 各金标组 grade 2/3 与 polarity（supports/contradicts/unknown）均为合成生成器标注，没有业务复核确认。
- `anchor_block_type`/`selection_stage` 未在 trace 中保存；本报告类型由冻结块元数据关联。

---

### 3.3 `rq_tender001_cross_subject`（跨文档联合证据低排名）

**元信息**

| 项 | 值 |
|---|---|
| 数据集 / Query / 项目 | `retrieval_pilot_v0` / `rq_tender001_cross_subject` / `proj_tender_001`；`qualification`，`mandatory=true` |
| 池状态 | `has_positive_evidence`；1 个正证据组（joint_support=true，relation_type=`cross_document_conflict`） |
| 复核状态 | 流程演练；`synthetic_generator` 自动标签；未经人工复核（非 `human_adjudicated`）；派生说明待人工确认 |
| Trace 定位 | `retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl` 第 15 行 |
| 配置 hash | `retrieval_config_hash=624b...`；策略 `89d7...`（同第 2.2 节） |
| 金标证据组 | `eg_cross_subject_conflict`：`syn_001` page 1 `block_0001_0028`（table/369，grade=3，supports）与 `syn_006` page 1 `block_0001_0030`（table/350，grade=3，contradicts）；两组共同构成联合证据，必须都命中才算完整 |
| 标签备注 | 该 query 的 `derivation_note` 说明来自既有 matching cases 草稿，招标原文未单列该原子表述，**待人工确认是否纳入正式金标** |

**候选与定位**

| rank | 文档 | block 窗口 | anchor（类型/长度） | score（关键分项） | 金标命中 | 观察 |
|---:|---|---|---|---:|---|---|
| 1 | `syn_001` | `0011-0013` | `0012`（text/47） | 1.44375（norm 1.0，strong 0.75，structured 0.375） | 否 | 非金标文本块排首位 |
| 2 | `syn_006` | `0001-0003` | `0002`（text/26） | 1.050802（norm 0.650802，strong 0.625，structured 0.125） | 否 | 非金标文本块 |
| 3 | `syn_006` | `0029-0030` | `0030`（table/350） | 0.707371（norm 0.144871，strong 0.875，structured 0.375，table_field 0.75） | 是（`syn_006` 侧） | 联合组一侧命中 |
| 4 | `syn_004` | `0000-0002` | `0001`（text/12） | 0.693126（norm 0.299376，strong 0.5，structured 0.125） | 否 | 非金标文档 |
| 5 | `syn_005` | `0000-0002` | `0001`（text/12） | 0.693126（同分，非金标文档） | 否 | 非金标文档 |
| 6 | `syn_001` | `0027-0028` | `0028`（table/369） | 0.620897（norm 0.127147，strong 0.625，structured 0.25，table_field 0.5） | 是（`syn_001` 侧） | 联合组在 rank 6 才完整 |

**观察事实**

- 证据指标：Evidence Recall@1/3/5=0.0、@6=1.0；decisive Recall 同；Joint Complete@1/3/5=0.0、@6=1.0；MRR=0.166667；@6 文档 Success=1.0；`error_cases` 记为 `low_rank: first relevant candidate rank=6`（联合组完成排名）。
- 过滤漏斗：`total_blocks=287`、`excluded_project=0`、`excluded_material_type=0`、`excluded_strong_term_document=72`、`eligible_blocks=215`、`excluded_no_matched_terms=171`、`excluded_below_min_score=0`、`truncated_by_top_k=35`、`returned=6`。被强词文档门槛排除的 72 个块对应 `syn_007`（31 blocks）与 `syn_009`（41 blocks），不是 grade≥2 金标文档；金标文档 `syn_001`/`syn_006` 均进入候选。
- 策略计数：`strong_term_fallback_candidates=0`、`material_type_fallback_candidates=0`、`structured_boosted_candidates=19`、`diversity_suppressed=3`、`diversity_backfilled=0`、`context_expanded_candidates=6`、`deduplicated_candidates=0`。允许材料类型为全部 10 类（跨文档主体规则）。
- 引用回查：`citation_grounding_rate=1.0`（6/6）；所有候选块均可定位。

**根因分类与依据**

- 主归因：**`RANKING_LOW`（证据块低排名）**。两个必需 table 事实块分别位于 rank 3 与 rank 6；联合组在 @6 完整命中，因此不是“跨文档联合证据缺失”，也不是候选召回失败/过滤误伤/解析缺失；但完成位置贴近 `top_k=6` 边界，属于高影响近阈值案例。
- 次因/伴随观察：**`CONTEXT_TABLE_BOUNDARY`（长 table 字段块排序弱）+ 联合完成位于 top-k 边界**。rank 3/6 的 table 事实块长度 350/369，`normalized_bm25` 仅 0.145/0.127；rank 4/5 的非金标短标题块（12 字符）以 0.6931 排在 `syn_001 block_0001_0028`（0.6209）之前，使联合完成被推至 rank 6。
- 可能解释（不作因果外推）：复杂跨文档字段集中在长 table 块，短说明/标题块的词面匹配和长度归一更占优；多样性/上下文扩展保住了两侧证据块进入 top-6，但没有把长字段事实块排到更前。以上为基于现有候选与分数的解释，不能证明唯一因果。

**未决项**

- **标签不确定性**：该 query 的 `derivation_note` 明示为 matching cases 草稿派生、待人工确认；合成生成器标注不能替代业务对“同一招标文件中是否应纳入该原子主体一致性要求”的裁决。若复核不纳入该要求，案例的失败分类也会变化。
- `truncated_by_top_k=35` 的完整落选候选与 `selection_stage` 未保存；无法分析更宽 top-k 下的完整排序分布。
- 需要真实同一企业的完整响应材料池和已复核配对，才能判断该跨文档冲突风险在真实语料中的表现；当前为 0 条已复核真实样本。

---

### 3.4 `rq_tender001_r07`（无证据误召回）

**元信息**

| 项 | 值 |
|---|---|
| 数据集 / Query / 项目 | `retrieval_pilot_v0` / `rq_tender001_r07` / `proj_tender_001`；`business`，`mandatory=true` |
| 池状态 | `no_relevant_evidence_in_pool`；9 份合成材料均被自动判断为 grade=0；无正证据组 |
| 复核状态 | 流程演练；`synthetic_generator` 自动标签；无证据判定未经双人全池复核/业务仲裁（非 `human_adjudicated`） |
| Trace 定位 | `retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl` 第 6 行 |
| 配置 hash | `retrieval_config_hash=624b...`；策略 `89d7...`（同第 2.2 节） |
| 金标/无证据依据 | `queries.jsonl`：`pool_status=no_relevant_evidence_in_pool`，`pool_document_ids` 为 9 份合成材料，`pool_frozen_at=2026-12-22`；`judgments.jsonl` 中该 query 无 grade≥2 组；由 `synthetic_generator` 生成，非人工全池复核 |

**候选与定位**

| rank | 文档 | block 窗口 | anchor（类型/长度） | score（关键分项） | 是否相关 | 观察 |
|---:|---|---|---|---:|---|---|
| 1 | `syn_009` | `0007-0009` | `0008`（text/56） | 1.35（norm 1.0，material_type 1.0） | 否 | 技术文档文本块 |
| 2 | `syn_005` | `0001-0003` | `0002`（text/22） | 1.324237（norm 0.974237，material_type 1.0） | 否 | 业绩文档页眉/说明块 |
| 3 | `syn_004` | `0001-0003` | `0002`（text/30） | 1.219028（norm 0.869028，material_type 1.0） | 否 | 业绩文档页眉/说明块 |
| 4 | `syn_004` | `0029-0030` | `0030`（table/365） | 0.945517（norm 0.558017，structured 0.25） | 否 | 历史业绩 table 块 |
| 5 | `syn_006` | `0029-0030` | `0030`（table/350） | 0.747163（norm 0.359663，structured 0.25） | 否 | 历史业绩 table 块 |
| 6 | `syn_005` | `0029-0030` | `0030`（table/321） | 0.744968（norm 0.394968，structured 0.25） | 否 | 历史业绩 table 块 |

**观察事实**

- 指标：`returned_count=6`、`no_evidence.candidate_count=6`、`judged_candidate_count=6`、`judged_false_count=6`、`false_retrieval_rate=1.0`；`error_cases` 记为 `no_evidence_false_retrieval: returned 6 candidates, judged_false=6`。
- 过滤漏斗：`total_blocks=287`、`excluded_project=0`、`excluded_material_type=0`、`excluded_strong_term_document=0`、`eligible_blocks=287`、`excluded_no_matched_terms=278`、`excluded_below_min_score=0`、`truncated_by_top_k=1`、`returned=6`。
- 请求特征：`strong_terms=[]`（0 个强词）；`allowed_material_types` 为全部 10 类；`strong_term_fallback_candidates=0`、`material_type_fallback_candidates=0`；`structured_boosted_candidates=3`、`diversity_suppressed=2`、`diversity_backfilled=0`、`context_expanded_candidates=6`、`deduplicated_candidates=0`。
- 6 个候选来自 4 个非相关文档（`syn_009`、`syn_004`、`syn_005`、`syn_006`），且 6 个候选均被自动判断为 grade=0；材料池本身由自动金标确认无相关证据。
- 引用回查：`citation_grounding_rate=1.0`（6/6）；所有候选块均可定位。

**根因分类与依据**

- 主归因：**`STRONG_TERM_LEXICAL_MISS`（强词/词面规则未命中）**。`strong_terms` 为空，强词文档门槛与块门槛没有约束；泛词/低信息量词项即可通过词面匹配。P2 方案 A 的 `soft_coverage` 是在“有强词但文档未命中时”的受控回退，本 query 无强词，相关回退计数为 0，不能把误召回归因于 soft_coverage。
- 次因：**`MATERIAL_TYPE_FILTER`（材料类型规则未命中后回退全量）**。`allowed_material_types` 为 10 类全量、`material_type_policy=soft_fallback`、`material_type_fallback_candidates=0`；实际原因是业务规则没有覆盖该类商务工期要求，回退全量后各类材料均获得 `material_type_prior=1.0`，而不是受控回退被触发。
- 次因：**`RANKING_LOW`（低信息量词项越过 `min_score`）**。287 个块中 278 个无匹配词被排除，剩余 9 个进入后续排序/多样性处理，6 个返回；`excluded_below_min_score=0`，6 个候选分数归一化后在 0.745–1.35 之间，`min_score=0.05` 没有起到拒绝作用。`truncated_by_top_k=1` 与 `diversity_suppressed=2` 只影响返回形态，不改变“泛词候选被返回”的根因判定。

**未决项**

- 该 query 的“无证据”由 `synthetic_generator` 自动生成，未完成真实完整材料池的双人全池审阅与业务仲裁；流程演练中作为无证据案例使用，不能外推为真实无证据判定质量。
- 规则应如何覆盖该类商务工期/交付时间要求、是否应引入低信息量词项/覆盖率门槛或低置信标记，属于后续独立实验设计；本任务不调整阈值、权重、规则或默认配置。

## 4. 汇总归因与事实/解释/未知分离

### 4.1 归因汇总（仅案例计数）

| Query | 观察事实（trace/报告） | 主归因 | 次因/伴随观察 | 复核状态 | 未决/未知 |
|---|---|---|---|---|---|
| `rq_tender001_r01` | 首个相关 rank=2；rank 1 非金标文本；rank 2 table 事实块；@6 全命中 | `RANKING_LOW` | `CONTEXT_TABLE_BOUNDARY`；单文档 diversity 回填（观察：rank 非分数序） | 流程演练；`synthetic_generator`；非人工复核 | `selection_stage` 未落盘；标签未业务复核 |
| `rq_tender001_r17` | 3 个金标组 rank 3/4/5 全中；rank 1/2 非金标文本；@6 Recall=1.0 | `RANKING_LOW` | `CONTEXT_TABLE_BOUNDARY`；长 table 块排序弱 | 流程演练；`synthetic_generator`；非人工复核 | 截断候选未保存；标签未业务复核 |
| `rq_tender001_cross_subject` | 两必需 table 块 rank 3/6；Joint Complete@6=1.0；rank 1/2/4/5 非金标 | `RANKING_LOW` | `CONTEXT_TABLE_BOUNDARY`；联合完成位于 top-k 边界 | 流程演练；`synthetic_generator`；派生说明待人工确认 | 标签不确定性（`LABEL_UNCERTAIN` 风险）；真实跨文档配对=0 |
| `rq_tender001_r07` | 6 候选、6/6 `judged_false`；`strong_terms=[]`；全类型回退；`excluded_below_min_score=0` | `STRONG_TERM_LEXICAL_MISS` | `MATERIAL_TYPE_FILTER`；`RANKING_LOW`（低信息量词项过 `min_score`） | 流程演练；`synthetic_generator`；非人工复核 | 无证据标签未双人复核；规则覆盖/阈值设计未决 |

主归因计数：`RANKING_LOW` 3 例、`STRONG_TERM_LEXICAL_MISS` 1 例；本批未出现解析缺失、候选未召回、引用回查失败或已证实跨项目泄漏。以上是 **4 例诊断计数**，不是发生率、召回率或产品总体质量结论。

### 4.2 事实、可能解释与未知项

**观察事实**

1. 4 例均在 `retrieval_pilot_v0` 上由唯一配置 `bm25_scheme_a` / `scheme_a_v1` 产生；报告 `retrieval_config_hash=624b...`、策略 hash `89d7...`、实现 SHA `d004...` 与当前工作区一致；本轮未改代码或配置。
2. 3 例有正证据的案例在 @6 全部召回（Evidence Recall@6=1.0），但首个相关 rank 分别为 2、3、6；问题集中在排序位置/长表格块与短文本块竞争，而非候选缺失。
3. 3 例中均存在非金标文本块（说明/页眉/标题）排在长 table 事实块之前；`anchor_block_type` 在 trace 中缺失，但冻结块元数据显示这些 table 块长度 321–369 字符，而排在前面的文本块长度 8–66 字符。
4. `r07` 在 `strong_terms=[]`、材料类型规则未命中后使用全部 10 类材料，`min_score` 未排除任何低信息量候选；6/6 返回候选均被自动判断为无关。
5. 4 例共 24 个候选全部通过候选定位回查（`citation_grounding_rate=1.0`）；`excluded_project=0`、报告 `cross_project_candidate_count=0`；目标块均存在于冻结块元数据且无 warning/`needs_ocr=false`。
6. 所有标签均为 `synthetic_generator`，不是人工标注；`cross_subject` 派生说明待人工确认；pilot 单项目、全部 split=pilot。

**可能解释（均为基于 trace/元数据的解释，不是已证明的因果结论）**

1. 合成材料中的模板/说明/页眉短块与查询词面重合高，BM25Plus 长度归一和结构化/表格字段加分不足以让 321–369 字符的 table 事实块超过这些短块；多样性/上下文扩展使证据进入 top-6，但未保证首位。
2. `r07` 的查询主题未被现有强词表与材料类型规则覆盖；在“无强词、无类型规则”时静默回退全量材料，再加低信息量泛词通过低阈值，是误召回的主要机制。
3. 单文档池（`r01`）下 diversity 首轮保留 text/table 两种 anchor 后，overflow backfill 把高分文本块排到后位，导致 rank 顺序不是分数降序；这不是漏召回，但会让“首个相关候选 rank”指标受组内选择顺序影响。
4. 以上现象很可能与合成材料的人为标签/模板化文本和自动生成标签有关，不能推断真实招标/企业材料的错误分布或真实系统发生率。

**未知与不可判定**

- 真实材料许可/本地查看授权未逐份确认，且没有真实项目的完整冻结材料池与 P2 Scheme A trace；真实材料上的失败类型、发生率与跨项目泛化均为 `UNKNOWN`。
- 自动金标未经双人独立标注、业务复核/仲裁；`cross_subject` 是否应纳入该原子查询本身待业务确认。
- 离线检索 pilot 没有 LLM 下游匹配与模型引用，`CIT-2` 模型引用回查失败为 `UNKNOWN`；`selection_stage`、完整截断候选快照、`anchor_block_type` 未落盘，部分排序机制只能由现有字段解释。
- 缺少真实扫描/OCR、复杂表格行、同主体真实多材料配对及完整池无证据样本；无法判断真实 OCR 解析/表格证据质量问题。

## 5. 跨项目与标签泄漏风险

### 5.1 跨项目/材料池风险

- **本轮 4 例未见跨项目候选事件**：总报告 `acceptance_checks.cross_project_candidate_count=0`；4 例 trace 的 `excluded_project=0`，所有候选文档均属于 `proj_tender_001`，所有文档 `project_id=proj_tender_001`。但数据集只有 1 个项目，`excluded_project=0` 也不能单独证明多项目共享索引下的隔离能力，跨项目隔离仍需多项目 fixture 或真实多项目 trace 验证。
- **真实候选资产存在项目归属/材料池污染风险**：据 `REAL_EVAL_READINESS.md`，`tender_004` 的 11 条 matching cases 使用的 `material_real_001`～`004` 是其他公开项目的公示材料/年报，不是 `tender_004` 投标人的完整响应材料；若直接把它们当成 `tender_004` 项目案例，会产生项目归属错误与材料池泄漏风险。`material_real_005` 无项目关联、无标注。
- **数据库验收产物有重复/派生风险**：本地 PostgreSQL 35 条文档中 12 个唯一哈希包含 10 个种子原件副本与 2 个 `tender_001` 节选副本；若当作独立真实样本计数，会造成同源重复/标签泄漏，且会话级验收授权不可复用。
- **结论**：已观察到本轮合成 trace 内无跨项目候选；数据集级真实材料项目归属风险存在，需在建立真实评测集前逐份冻结项目与材料池，禁止跨项目混用。

### 5.2 标签泄漏/循环性风险

- **存在标签循环性与过拟合风险**：`retrieval_pilot_v0` 的 judgments 全部由 `synthetic_generator` 依据合成材料生成器事实与 matching cases 自动构造；`annotation_status=generated`、`label_source=synthetic_generator`。若继续在该合成集上反复调参/调规则，容易把生成器模板与标签线索当成检索能力，不能产生可泛化的真实质量结论。
- `cross_subject` 的 `derivation_note` 明示来自既有 matching_cases 草稿、待人工确认；它的“联合冲突”标签有 `LABEL_UNCERTAIN` 风险，不应升级为人工金标。
- `r18_iso9001`/`iso27001`/`iso45001` 由同一 `requirement_id=tender_001_r18` 拆分，项目内模板组/同源变体必须在同一 split；当前所有数据都是 `pilot`，没有独立留出集，不能用于留出评估。
- 当前没有真实双人独立标注或业务仲裁记录，也没有 `human_adjudicated` 真实样本；不得把本报告的自动标签或流程演练结论写成正式真实质量结论。

## 6. 后续建议与 20–30 条首轮质量对照集决策

### 6.1 是否值得扩展到 20–30 条

**结论：有条件值得投入资源，但当前不应直接建立/启动正式 20–30 条真实质量对照集，更不能据 4 条合成案例估计收益或总体质量。**

| 阶段 | 建议 | 理由/门槛 |
|---|---|---|
| 现在 | 保持 P2 Scheme A 默认不变；将本报告作为**合成流程演练与错误分类模板**；不据本报告调参或改排序/阈值 | 4 例单项目合成自动标签，只适合发现机制与校验诊断流程；本任务禁止参数/默认变更 |
| 下一步（有限投入） | 先解决许可与材料池，完成 **3–5 条真实案例诊断**，并建立逐份许可与复核记录 | 需逐份本地查看授权（指定复核者/用途/授权依据）、真实完整项目材料池、至少 1 名业务复核者、可复现真实 trace；否则真实复核仍阻塞 |
| 满足门槛后 | 扩展到 **20–30 条首轮真实质量对照集**，按项目材料包切分，覆盖业绩、主体一致性、资格证书、技术参数、表格、扫描/OCR、表达改写、无证据等类别 | 需 ≥2–3 个独立且材料池完整的真实项目、双盲标注+仲裁、真实 OCR/表格/跨文档/无证据样本；只有 1 个真实项目时仅作单项目案例研究，不能称跨项目泛化 |

### 6.2 可执行后续工作

1. **建立逐文档许可与查看台账**：为每份真实文档记录 `document_id`、`project_id`、`data_origin`、`license_source_status`、`internal_eval_allowed`、`external_embedding_allowed`、`external_reranker_allowed`、指定复核者角色/ID、用途、期限、`authorization_ref`、脱敏状态；未确认前按拒绝处理，不能以“公开可下载/可查看”替代评测许可。
2. **补齐真实项目完整材料池与冻结元数据**：获取与目标招标项目对应的完整企业响应材料，冻结文档 ID/SHA-256/页数/解析器版本/块快照；禁止把跨项目公示附件或数据库重复副本当作独立项目材料。
3. **先做 3–5 条真实高影响诊断**：优先选取与本次 4 例对应的真实类别（长表格事实块低排名、跨文档主体一致性/联合证据、无证据商务工期误召回），如材料允许再补真实扫描/OCR 与表格行案例；沿用本报告每例的 query ID、配置 hash、trace/证据定位、漏斗、候选排名、引用回查字段，不改变生产配置。
4. **按监控方案执行双人标注与业务仲裁**：至少两名独立标注者完成证据定位/等级/极性/无证据全池检查，业务复核者确认等级 3 与关键关系；未完成前所有记录保持 `pending_review`/`draft`，不得写 `human_adjudicated`。无证据 query 不得仅凭单人或“检索没找到”确认。
5. **把改进实验放到后续独立任务**：在真实已复核数据准备好后，再单独评估模板/水印/说明块降权、table 行/字段级 chunk、无强词时的低信息量词项/覆盖率门槛或低置信标记、材料类型业务规则覆盖等候选方案；本轮不实施、不调参。可按本次观察到的根因设计对照实验，但必须固定配置 hash、保留失败案例与无证据误召回护栏。
6. **补最小工程观测（不改变检索结果）**：后续评测 trace 建议保存 `selection_stage`、`anchor_block_type`、截断前候选快照、逐候选 `citation_grounding` 结果、结构化引用拒绝原因码、`facts_summary` 状态/事实版本；便于区分排序、粒度、过滤与引用层问题，减少只能靠离线重建推断的未知项。

## 7. 复现入口与边界自检

### 7.1 复现定位

- Trace：`evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl`（`rq_tender001_r01` 第 1 行、`rq_tender001_r07` 第 6 行、`rq_tender001_r17` 第 10 行、`rq_tender001_cross_subject` 第 15 行）；每行均含 `retrieval_config_hash=624b...` 与 `diagnostics.config_hash=89d7...`。
- 报告：`evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a.json`（含 `retrieval_config`、`retrieval_config_hash`、`acceptance_checks`、`error_cases`、`per_query`）及同名 `.md`。
- 金标与数据：`evaluation/retrieval/datasets/retrieval_pilot_v0/{manifest.json,documents.jsonl,queries.jsonl,judgments.jsonl,splits.json}`。
- 冻结解析块元数据：`data/tmp/retrieval/retrieval_pilot_v0/blocks/syn_001.json`、`syn_004.json`、`syn_005.json`、`syn_006.json`、`syn_009.json`（仅本地忽略目录；用于核对 page/block 存在性、block 类型与长度，不复制正文到报告或 Git）。
- 配置实现：`backend/app/services/analysis/retrieval.py` 的 `RetrievalConfig.scheme_a_v1()` / `PRODUCTION_RETRIEVAL_CONFIG`；当前工作区 SHA-256 `d0047b7da780d213f409b611fa76edd683106ba6d97423863d367b371c4887e6` 与报告 `implementation_sha256` 一致。

### 7.2 验收自检

- [x] 每个纳入案例均可由 query ID、配置 hash、trace 行号和 page/block 定位复现。
- [x] 观察事实、可能解释、未知/未决项分节记录；许可未确认时未使用真实材料正文。
- [x] 已说明跨项目隔离观察与标签泄漏/循环性风险。
- [x] 未调用远程 API；未调 embedding/reranker、阈值、权重、instruction、候选池或过滤参数；未变更 P2 Scheme A 排序、过滤或生产默认配置。
- [x] 未把自动标签升级为 `human_adjudicated`；报告不含完整原文、主体信息、凭据或未授权派生文本。
- [x] 已明确本报告为合成流程演练，4 例计数不用于估计总体质量或真实材料发生率。
