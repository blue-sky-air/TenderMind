# P2 真实材料小规模检索诊断报告（首批 5 例）

- 日期：2026-12-23
- 对应任务书：[NEXT_TASK_01_REAL_RETRIEVAL_CASES.md)(../agent_tasks/NEXT_TASK_01_REAL_RETRIEVAL_CASES.md)
- 输入依据：[P2_SCHEME_A.md](P2_SCHEME_A.md)、[EVALUATION.md](EVALUATION.md)、[REAL_EVAL_READINESS.md](REAL_EVAL_READINESS.md)、[QUALITY_MONITORING.md](QUALITY_MONITORING.md)
- 状态：**本地初筛/待审真实案例诊断完成；5 条均为 draft/pending_review，无正式金标，不发布总体质量指标或 P2/P3 总体优劣结论**
- 边界：本轮未调用任何远程 embedding、reranker、LLM 或 MinerU Provider；未修改检索策略、权重、阈值、生产默认配置或解析路由；报告、脱敏 trace 和仓库中不包含真实原文摘录、公司/人员名称、证件编号、API key 或可还原敏感内容。

## 0. 结论摘要

| 项目 | 当前结果 |
|---|---|
| 实际案例数 | **5 条**：`rq_real_t004_r001`、`rq_real_t004_r002`、`rq_real_t004_r004`、`rq_real_t004_r010`、`rq_real_t004_r011` |
| 使用真实文档 | **5 份**：`tender_004`（query 来源招标文件）+ `material_real_001`～`material_real_004`（真实公开公示材料候选池） |
| 真实项目/材料包 | **query 来源项目 1 个**（`tender_004` 的 `proj_t004_real_diag_v0` 诊断分组）；4 份企业材料来自其他公开项目的中标候选人公示，仅作跨项目候选池，**不是任一投标人的完整真实响应材料包** |
| 许可明确情况 | **本地内部研究/展示评测范围内可追溯：5/5 使用文档**（均为 manifest 明确限定仅内部研究/展示评测、不提交 Git、不再分发）；**开放许可、再分发或外部 Provider 许可明确的项目：0 个**；本轮远程外发调用 **0 次** |
| 复核状态 | 全部为内部 AI 初筛准备，`annotation_status=draft`、`pool_status=pending_review`；无 `adjudicated` 判断、无双人盲标、无业务复核者确认；**不得写成 gold / human_adjudicated，也不计算正式 Recall/MRR/nDCG** |
| 主要失败/风险类型（仅本批 5 例初筛观察） | **低排名 2 例**（`r002` 目标块 rank=2；`r010` 目标块 rank=4、第二候选 span rank=18 被 top-6 截断）；**证据/联合要点不完整 2 例**（`r004` 候选材料未覆盖“无在建项目”要点；`r010` 业绩证据分散在 p2/p3，待复核是否需联合）；**材料类型过滤/混合文档依赖**（`r004`/`r010` 依赖 Scheme A 的 `material_type_fallback`；`r011` 因 `excluded_material_type=53` 返回 0 候选，未观察到误召回但不能证明无证据护栏有效） |
| 未观察到的问题（仅限本批） | 未观察到解析块缺失导致的目标丢失、候选定位回查失败或跨项目候选；24/24 个返回候选定位回查通过（`citation_grounding_rate=1.0`）；跨项目候选数 0 |
| 覆盖缺口 | **0 条真实跨文档同主体联合证据**（无同一企业多份真实材料成对样本）；**0 份真实扫描/OCR 内容样本**（仅 `material_real_002`/`003` 第 7 页空白页被标 `page_blank`/`needs_ocr`，不是 OCR 内容页）；无完整真实投标响应材料池 |
| P3 本地原型补充 | `p3_hybrid_rrf` 在这 5 例的 top-6 目标排名与 P2 Scheme A 相同；本地 `p3_hybrid_rrf_rerank` 把 `r001` 目标块从 rank=1 降到 rank=5，未观察到稳定增益；两者均只使用本地模型文件，无远程调用；不作质量结论 |
| 是否建议扩到 20–30 条 | **当前不建议直接扩到 20–30 条正式质量集**。建议先完成本批 5 例业务复核并补齐至少一项完整项目材料池、混合文档材料类型口径、真实 OCR/跨文档样本；若复核确认失败模式有业务价值，再按 **10–15 条（≥2–3 项目）→ 20–30 条**分步扩量 |

> **重要声明**：本报告是 5 条高影响案例的**诊断性初筛记录**，不是生产质量评估。样本仅来自 1 个 query 来源项目 + 4 份其他项目公开公示材料，全部标签待业务复核，不能据此推断 TenderMind 的总体召回率、准确率或 P2/P3 方案整体优劣。

---

## 1. 复核目标、样本选择与纳入/排除

### 1.1 复核目标

本轮只回答四个问题：

1. 这 5 条高影响要求中，候选证据在真实材料里是否存在、能否落到文档/页码/block 或表格行；
2. 固定 P2 Scheme A 在 `top_k=6`、`min_score=0.05` 下是否把候选证据召回、排名如何、过滤漏斗发生了什么；
3. 返回候选的解析定位和引用回查是否可靠，是否存在跨项目候选；
4. 从这 5 例暴露的失败类型，判断是否值得投入业务复核资源扩到 20–30 条真实质量验证集。

### 1.2 样本选择

选择方式：从已有单标注者种子 `data/seed/annotations/tender_004/requirements.json` 与 `matching_cases.json` 中选取 5 个已有对应案例的要求作为起点，未改写原要求、未回填答案线索、未调参。5 条全部放在同一个 `pilot` 分组（`proj_t004_real_diag_v0`），不划分调参/留出两边，避免同材料近重复泄漏。

| query_id | 来源要求 / matching case | 类别 / mandatory | 覆盖目标 | 选择理由 | 复核状态 |
|---|---|---|---|---|---:|---|
| `rq_real_t004_r001` | `t004_r001` / `real_case_001` | `qualification` / `true` | 强制资格的决定性正向证据 + 表格证据 | 正向决定性资格证据；候选来自资格能力条件表 | `draft` / `pending_review` |
| `rq_real_t004_r002` | `t004_r002` / `real_case_004` | `qualification` / `true` | 强制资格的反向/不匹配证据 + 表格字段精度 | 检验“专业资质类别不符”的反向证据是否召回、是否被相近资格表词面挤到低排名 | `draft` / `pending_review` |
| `rq_real_t004_r004` | `t004_r004` / `real_case_002` | `qualification` / `true` | 复合强制要求；证据/联合要点不完整 | 要求包含注册建造师、B 证、无在建项目多个要点；检验候选是否覆盖完整 | `draft` / `pending_review` |
| `rq_real_t004_r010` | `t004_r010` / `real_case_009` | `scoring` / `false` | 业绩表格证据 + 表格解析/联合证据 | 业绩要求涉及时间、角色、证明材料；证据分散在人员表与业绩表 | `draft` / `pending_review` |
| `rq_real_t004_r011` | `t004_r011` / `real_case_008` | `scoring` / `false` | 无证据要求及误召回风险 | 既有材料池未载明三类管理体系认证，用于检验无证据候选与误召回风险 | `draft` / `pending_review`（`no_relevant_evidence_in_pool` 尚未正式确认） |

### 1.3 纳入与排除

**纳入**

- `tender_004`：仅作为本轮 query 的来源招标文件；本地 PDF 位于 `data/seed/tenders/raw/`，不入 Git。
- `material_real_001`～`material_real_004`：真实公开中标候选人公示信息表/附件，作为 4 份冻结的**跨项目诊断候选材料池**；不宣称是 `tender_004` 投标人的完整响应材料。
- 5 条 query 使用既有 `requirements.json` 的 `source_text` 定位与 source block，详见第 3.1 节。

**排除**

| 排除对象 | 排除原因 |
|---|---|
| `material_real_005` | 444 页上市公司年度报告，无 `tender_004` matching case/标注关联，体量大且与当前项目不匹配；未使用 |
| `tender_001`、`tender_002`、`tender_003`、`tender_006`、`tender_007`、`tender_008`、`tender_010` | 无与真实企业材料配对的完整项目材料池或无本轮可用真实案例；许可也仅为内部研究/展示，未作为本轮真实案例材料 |
| 本地 PostgreSQL 运行时 35 条上传/验收文档（含 `tender_001` 及节选副本） | 仅 2026-12-21 Phase 1 验收会话的会话级本地授权，不是数据集级或本轮诊断用途授权；且存在重复副本/派生节选；未使用 |
| `retrieval_pilot_v0` 合成 9 份材料及自动金标 | 合成受控集，不能补足真实类别分母；本轮真实诊断不使用合成材料 |
| 其他未选 matching cases（如 `t004_r003`、`t004_r008`、`t004_r014` 等） | 受 3–5 条首轮规模限制，且需避免重复资格/无证据类别；保留为下一批候选 |
| 真实跨文档同主体联合案例 | 当前材料池为不同项目的公示材料，无同一企业多份真实材料成对样本；**记录为缺口，不强行构造伪联合案例** |
| 真实扫描/OCR 内容案例 | 13 份真实候选文档均非扫描内容；`material_real_002`/`003` 第 7 页是空白页被标 `needs_ocr`，无真实 OCR 文本层缺陷样本；**记录为缺口** |

### 1.4 样本项目数与代表性边界

- 独立招标项目：**1 个**（`tender_004`，query 来源）；4 份企业材料来自其他公开项目的中标候选人公示，不是 `tender_004` 的响应包。
- 真实企业材料池：**4 份**（`material_real_001`～`004`），且不是任何一个项目的完整投标响应包。
- 结论只能是“单项目 + 跨项目公示材料池的诊断观察”，不能代表真实投标材料分布、不能计算总体指标、不能外推到其他项目。

---

## 2. 逐文档许可台账摘要

### 2.1 许可口径

本轮只按现有 manifest 的**本地内部研究/展示评测**范围查看和处理，**不解释为开放许可、再分发许可或外部 Provider 处理许可**：

- 查看用途：仅本机受控工作区的 P2/P3 检索诊断与证据定位核对；
- 本轮查看者/初筛者：`internal_ai_preparer`（本地 AI 执行代理，承担学生/初筛角色）；
- 业务复核者：`pending_business_reviewer`（尚未指定，未参与本轮，不产生正式复核结论）；
- 期限：manifest 未单独约定固定期限；本轮仅限当前内部诊断任务，政策/授权变化或复核前不扩大用途；
- 禁止：不将原始 PDF、完整解析文本或可还原原文片段写入报告、测试夹具或 Git；不对外分发；不调用远程 Provider；
- 如合规负责人认为 manifest 说明不足以覆盖本轮本地诊断，本报告全部案例应保持草稿状态并撤回使用，不得升级为正式样本。

### 2.2 本轮实际使用的 5 份真实文档

| document_id | 角色 / 诊断归属 | 本地查看用途与查看者 | 许可来源与依据 | 期限/限制 | 外部 embedding | 外部 reranker | 合规/备注 |
|---|---|---|---|---|---|---|---:|---:|---|
| `tender_004` | `tender`；query 来源 | 允许内部研究/展示评测；`internal_ai_preparer` 初筛查看，`pending_business_reviewer` 待复核 | `data/seed/tenders/manifest.json`（`redistribution_note`；`committed_to_git=false`） | 未单列期限；仅本轮本地诊断；不入 Git、不再分发、不摘录原文 | `unknown`（按拒绝处理） | `unknown`（按拒绝处理） | 公开可下载但页面未明示再分发/外发许可；外部 LLM/MinerU 同样未授权 |
| `material_real_001` | `enterprise_material`；诊断材料池 | 同上 | `data/seed/materials/real/manifest.json`（`redistribution_note`/`compliance_note`；`committed_to_git=false`） | 同上；含公开主体信息，脱敏/合规复核未开始 | `unknown`（按拒绝处理） | `unknown`（按拒绝处理） | 仅内部研究与展示评测；不提交 Git、不再分发 |
| `material_real_002` | `enterprise_material`；诊断材料池 | 同上 | 同上 | 同上；第 7 页空白页由解析器标 `needs_ocr` | `unknown`（按拒绝处理） | `unknown`（按拒绝处理） | 同上 |
| `material_real_003` | `enterprise_material`；诊断材料池 | 同上 | 同上 | 同上；第 7 页空白页由解析器标 `needs_ocr` | `unknown`（按拒绝处理） | `unknown`（按拒绝处理） | 同上 |
| `material_real_004` | `enterprise_material`；诊断材料池 | 同上 | 同上 | 同上 | `unknown`（按拒绝处理） | `unknown`（按拒绝处理） | 同上 |

**说明**：`tender_004` 与 4 份材料均没有 `external_embedding_allowed` / `external_reranker_allowed` 的 `allowed` 记录；按 fail-closed 记为 `unknown`（等同于拒绝）。本轮 P3 只运行本地 `local_transformers` 模型，不经过远程 Provider，不需要也不构成远程外发许可。

### 2.3 未使用候选文档的许可摘要（供后续扩量参考）

| document_id | 许可状态 | 外部 Provider | 本轮未使用原因 |
|---|---|---|---:|---|
| `tender_001` | 公开可下载、未明示再分发；仅内部研究/展示；`documents.jsonl` 中 `external_provider_allowed=false` | 未授权 | 已有合成 pilot；无真实企业材料完整配池与其配套真实案例 |
| `tender_002` | 仅内部研究/展示；`committed_to_git=false` | `unknown`→拒绝 | 无 query 标注、无真实材料池 |
| `tender_003` | 同上 | `unknown`→拒绝 | 无 query 标注、无真实材料池 |
| `tender_006` | 同上 | `unknown`→拒绝 | 无 query 标注、无真实材料池 |
| `tender_007` | 同上 | `unknown`→拒绝 | 无 query 标注、无真实材料池 |
| `tender_008` | 同上 | `unknown`→拒绝 | 无 query 标注、无真实材料池 |
| `tender_010` | 同上 | `unknown`→拒绝 | 无 query 标注、无真实材料池 |
| `material_real_005` | 仅内部研究/展示；`committed_to_git=false` | `unknown`→拒绝 | 444 页年报，无项目关联/标注/完整配池，体积与用途不适合本轮 |

结论：本轮**没有开放许可或远程外发许可明确的项目**；可用于本地内部诊断范围的可追溯文档为上述 5 份（全部仅限内部研究/展示评测），但这不等于正式评测授权或再分发授权。

---

## 3. 数据集、配置与解析基础

### 3.1 本地诊断数据集与冻结配置

| 项 | 值 |
|---|---|
| 本地数据集（忽略目录，不入 Git） | `data/tmp/retrieval/real_case_diagnostic_v0/dataset` |
| 数据集 ID / 状态 | `real_case_diagnostic_v0` / `pilot`（单项目诊断，非正式集） |
| 项目分组 / split | `proj_t004_real_diag_v0` / 全部 `pilot`（`pilot_single_project_not_statistically_independent`） |
| 文档数 / query 数 / judgments | 5 份真实文档（1 招标 + 4 企业材料）/ 5 条 query / **0 条 adjudicated 或 draft judgments** |
| query 标注状态 | 全部 `draft`，`pool_status=pending_review`，`annotator_ids=["internal_ai_preparer"]`，`reviewer_id=null` |
| 评审参考日期 | `2025-05-16`（`tender_004` seed 参考日期，来源为招标文件投标截止/开标时间） |
| 解析器 | 本地 `pdfplumber 0.11.11`；parser profile `config_hash=2c61ed1123a7502f229085892fc8140f6f98936a51aa67cc9f7b9acef6fe6556` |
| 材料类型映射 | 4 份混合公示材料统一标为 `other`（综合公示材料）；**这是为避免把公示附件误标成证书/业绩原件而做的显式假设，待业务复核；会直接影响材料类型过滤与 P3 向量通道** |
| P2 检索器 / 策略版本 | `bm25_scheme_a` / `scheme_a_v1`（`PRODUCTION_RETRIEVAL_CONFIG` 未改动） |
| P2 `retrieval_config_hash` | `624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5` |
| P2 `retrieval_policy_hash`（trace `diagnostics.config_hash`） | `89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c` |
| P2 `implementation_sha256` | `d0047b7da780d213f409b611fa76edd683106ba6d97423863d367b371c4887e6` |
| P2 设置 | `top_k=6`、`min_score=0.05`、`strong_term_policy=soft_coverage`、`material_type_policy=soft_fallback`、`diversity_policy=document_block_type`、`expand_adjacent_blocks=1`、`facts_summary` 离线禁用 |
| 完整本地 trace（忽略目录） | `data/tmp/retrieval/real_case_diagnostic_v0/reports/real_case_diagnostic_v0_p2_scheme_a_trace.jsonl`（第 1–5 行对应 r001、r002、r004、r010、r011） |
| 仓库内脱敏 trace | `evaluation/retrieval/reports/real_case_diagnostic_v0_p2_scheme_a_sanitized_trace.jsonl`（同顺序；保留排名/定位/分数/配置 hash，移除候选 `matched_terms`） |
| P2 本地报告（忽略目录） | `data/tmp/retrieval/real_case_diagnostic_v0/reports/real_case_diagnostic_v0_p2_scheme_a.{json,md}` |
| 宽候选诊断探针（仅诊断，非配置对比） | `top_k=53`、`data/tmp/retrieval/real_case_diagnostic_v0/reports/probe_top53/`；因 `top_k` 改变，其 `retrieval_config_hash=6f7793d8362dde0b6894f493787ab30917d5dae330dde05277a0a4b1c3fdaa8d`，不替代主配置 |

**定位约定**：页码为 1-based PDF 物理页码；block ID 形如 `block_pNNNN_bNNNN`；表格行号使用解析表 `ParsedTable.rows` 的 0-based 行索引（仅作行级定位提示，正式 `table_coordinates` 仍待复核）；候选 `evidence_group_id` 在当前离线 trace 中恒为 `null`。

### 3.2 解析与材料类型观察（影响检索的前提事实）

- 4 份材料共 53 个非空 block、19 页；`tender_004` 共 152 页、3,639 blocks。
- `material_real_001`：2 页，表格结构 warning 页面 `1, 2`；`material_real_004`：3 页，表格结构 warning 页面 `1, 2`。
- `material_real_002` / `material_real_003`：各 7 页；第 7 页无文本、无图像，解析器报 `page_blank` 并把第 7 页标 `needs_ocr=true`，文档级 warning 为 `pages_need_ocr` + `table_warnings_present`；表格 warning 页面 `1–6`。manifest 写 `scanned=false`、`ocr_needed=false`，与解析器“空白页按 needs_ocr 处理”的口径不同。**这不是真实扫描件/OCR 内容样本**，只是候选材料池中的空白末页；`t004_r011` 的无证据结论因此只能标待审。
- 4 份材料的表格页普遍带 `missing_cells` info warning；warning 不直接等于解析错误，但意味着整表 block 可能混合多个字段/条目，表格行级证据必须由复核者确认。
- 检索配置因材料类型 `other` 产生的实际行为：
  - `r001` / `r002` 的 `allowed_material_types` 为全部 10 类（查询未触发特定类型规则），53 个 block 全部进入 `eligible_blocks`；
  - `r004` 仅允许 `personnel_certificate`，触发 `material_type_fallback_candidates=29`；`r010` 仅允许 `project_experience`，触发 `material_type_fallback_candidates=43`；两者依赖 Scheme A 的 `soft_fallback` 才召回到 `other` 混合材料；
  - `r011` 仅允许 `certification`/`qualification_certificate`，`excluded_material_type=53`，全部 block 被硬过滤，返回 0 候选。**因此 r011 的 0 误召回不能证明无证据护栏有效，只能说明当前类型映射下被类型门槛拦截。**

---

## 4. 逐案例诊断

> 所有案例均为内部 AI 初筛、`pending_review`；下表的候选证据与初筛判断均不是正式标签，不写入 `judgments.jsonl`。候选表只列元数据（文档、页、block、分数），不含原文摘录。

### 4.1 `rq_real_t004_r001`：强制资格正向决定性证据

**元信息与候选证据（待审）**

| 项 | 值 |
|---|---|
| 来源 / 类别 | `t004_r001` / `real_case_001`；`qualification`，`mandatory=true` |
| 复核状态 | `draft` / `pending_review`；单初筛者，无业务复核 |
| 候选证据（初筛） | `material_real_003`，第 6 页，`block_0006_0000`（整页资格能力条件表 block；表内第 2 个候选人条目对应解析表 rows 3–4，0-based）；候选判断：正向决定性（grade=3 proposed，`supports`），待复核 |
| P2 配置 / trace | 同第 3.1 节；本地完整 trace 第 1 行；脱敏 trace 第 1 行 |
| 证据定位说明 | 第 6 页表格含多个候选人行；`block_0006_0000` 是整页表 block，候选引用能落到 block，但**不能自动等价于行级精确引用**；需业务复核者确认第 2 个候选人条目及其资质字段 |

**P2 Scheme A 候选与排名**

| rank | 文档 | 页 | block 窗口 | score | 目标命中 | 观察 |
|---:|---|---:|---|---:|---|---|
| 1 | `material_real_003` | 6 | `block_0006_0000` | 1.35 | **是** | 资格能力条件表 block；首位命中 |
| 2 | `material_real_002` | 6 | `block_0006_0000` | 1.1212 | 否 | 其他项目资格能力条件表，词面相近 |
| 3 | `material_real_004` | 2 | `block_0002_0001` + `block_0002_0002` | 1.0430 | 否 | 同页相邻扩展（anchor `block_0002_0002`） |
| 4 | `material_real_001` | 1 | `block_0001_0004` + `block_0001_0005` | 1.0332 | 否 | 扩展窗口 |
| 5 | `material_real_001` | 2 | `block_0002_0002`–`block_0002_0004` | 0.6225 | 否 | 扩展窗口 |
| 6 | `material_real_004` | 3 | `block_0003_0001`–`block_0003_0003` | 0.6225 | 否 | 扩展窗口 |

**过滤与诊断**：`total_blocks=53`、`excluded_material_type=0`、`eligible_blocks=53`、`excluded_no_matched_terms=13`、`truncated_by_top_k=27`、`returned=6`、`material_type_fallback_candidates=0`、`structured_boosted_candidates=0`、`diversity_suppressed=7`、`context_expanded_candidates=4`。

**观察事实、根因与未决项**

- 观察事实：目标表格 block 排在 **rank=1**；P2 Scheme A 在 `top_k=6` 内召回候选证据；`citation_grounding_rate=1.0`（6/6），跨项目候选 0。
- 初筛根因：**未观察到本 query 的检索召回/排名失败**（候选证据存在且 rank=1）。但引用定位粒度是整表 block，不是单个表格行/单元格。
- 未决项：grade=3、正向极性以及“第 2 个候选人条目对应行”需业务复核；整表 block 是否允许作为决定性引用，需要结合 P0 表格行定位规范确认。

---

### 4.2 `rq_real_t004_r002`：强制资格反向/不匹配证据

**元信息与候选证据（待审）**

| 项 | 值 |
|---|---|
| 来源 / 类别 | `t004_r002` / `real_case_004`；`qualification`，`mandatory=true` |
| 复核状态 | `draft` / `pending_review`；单初筛者，无业务复核 |
| 候选证据（初筛） | `material_real_004`，第 1 页，`block_0001_0005`（整页投标单位基本情况表；解析表 row 6 为“资质、等级”字段，0-based）；候选判断：反向/不匹配证据（grade=3 proposed，`contradicts`）或范围不符，待复核 |
| P2 配置 / trace | 同第 3.1 节；本地完整 trace 第 2 行；脱敏 trace 第 2 行 |
| 证据定位说明 | 该表 block 同时包含“经营范围”和“资质、等级”等字段；“经营范围”行包含要求专业词面，而“资质、等级”行显示不同总承包类别。**块级命中混合了经营范围词面与资质字段，必须复核行级证据后再决定是否构成反向决定性证据**；正式原文值保留本地不摘录 |

**P2 Scheme A 候选与排名**

| rank | 文档 | 页 | block 窗口 | score | 目标命中 | 观察 |
|---:|---|---:|---|---:|---|---|
| 1 | `material_real_003` | 6 | `block_0006_0000` | 1.35 | 否 | 其他项目资格能力条件表；含大量“专业承包/资质/二级”相近词面，非目标证据 |
| 2 | `material_real_004` | 1 | `block_0001_0004` + `block_0001_0005` | 1.3063 | **是** | 扩展窗口，anchor `block_0001_0005`；目标块在 rank=2 |
| 3 | `material_real_002` | 6 | `block_0006_0000` | 1.1764 | 否 | 同类资格表 block |
| 4 | `material_real_001` | 2 | `block_0002_0008`–`block_0002_0010` | 0.6585 | 否 | 人员/业绩表窗口 |
| 5 | `material_real_001` | 2 | `block_0002_0002`–`block_0002_0004` | 0.5174 | 否 | 扩展窗口 |
| 6 | `material_real_004` | 3 | `block_0003_0001`–`block_0003_0003` | 0.5174 | 否 | 扩展窗口 |

**过滤与诊断**：`total_blocks=53`、`excluded_material_type=0`、`eligible_blocks=53`、`excluded_no_matched_terms=13`、`truncated_by_top_k=30`、`returned=6`、`material_type_fallback_candidates=0`、`diversity_suppressed=4`、`context_expanded_candidates=4`。

**观察事实、根因与未决项**

- 观察事实：目标 block 在 **rank=2**，被其他项目的资格能力条件表 block（rank=1）压过；目标块通过 anchor 扩展进入候选窗口；`citation_grounding_rate=1.0`（6/6）。
- 初筛根因：**低排名（RANKING_LOW）**为主，伴随相近资格表词面竞争 + 整表 block 字段混合导致的**表格行定位精度不足**。不是候选未召回，也不是解析块缺失。
- 未决项：该 material 的“资质、等级”字段是否足以构成反向决定性证据，还是仅说明未在公示表中列出要求资质，需业务复核；若确认是反向证据，它仍应是等级 3 相关证据，不应标成 0；若仅经营范围包含相关词面，则不能作为决定性证据。

---

### 4.3 `rq_real_t004_r004`：复合强制要求与证据完整性

**元信息与候选证据（待审）**

| 项 | 值 |
|---|---|
| 来源 / 类别 | `t004_r004` / `real_case_002`；`qualification`，`mandatory=true` |
| 复核状态 | `draft` / `pending_review`；单初筛者，无业务复核 |
| 候选证据（初筛） | `material_real_003`，第 6 页，`block_0006_0000`（资格能力条件表；第 2 个候选人条目 rows 3–4，0-based）：候选支持注册建造师/B 证要点；候选判断：部分支持（grade=2 proposed，`supports` 或 `mixed` 待复核）；“无负责的在建项目”要点未在候选表 block 中找到 |
| P2 配置 / trace | 同第 3.1 节；本地完整 trace 第 3 行；脱敏 trace 第 3 行 |
| 证据定位说明 | 同 4.1 的整表 block；即使候选证据 block rank=1，其内容只覆盖复合要求的部分要点；不能把“块已召回”当成“要求完整满足” |

**P2 Scheme A 候选与排名**

| rank | 文档 | 页 | block 窗口 | score | 目标命中 | 观察 |
|---:|---|---:|---|---:|---|---|
| 1 | `material_real_003` | 6 | `block_0006_0000` | 1.275 | **是** | 资格能力条件表；部分要点覆盖 |
| 2 | `material_real_002` | 6 | `block_0006_0000` | 1.2521 | 否 | 另一项目资格能力条件表，词面相近 |
| 3 | `material_real_004` | 2 | `block_0002_0001` + `block_0002_0002` | 0.5749 | 否 | 扩展窗口；含项目经理证书字段但材料不同 |
| 4 | `material_real_001` | 2 | `block_0002_0008`–`block_0002_0010` | 0.5235 | 否 | 扩展窗口 |
| 5 | `material_real_001` | 2 | `block_0002_0007`–`block_0002_0009` | 0.0730 | 否 | 扩展窗口；低分回填候选 |
| 6 | `material_real_004` | 3 | `block_0003_0006`–`block_0003_0008` | 0.0730 | 否 | 扩展窗口；低分回填候选 |

**过滤与诊断**：`total_blocks=53`、`excluded_material_type=0`、`eligible_blocks=53`、`excluded_no_matched_terms=24`、`truncated_by_top_k=15`、`returned=6`、`allowed_material_types=["personnel_certificate"]`、`material_type_fallback_candidates=29`、`structured_boosted_candidates=6`、`strong_term_fallback_candidates=0`、`diversity_suppressed=8`、`context_expanded_candidates=4`。

**观察事实、根因与未决项**

- 观察事实：目标 block **rank=1**；Scheme A 通过 `soft_fallback` 将 `other` 混合材料纳入候选（29 个 fallback 目标），目标命中不受影响；排名 5/6 的候选分数降到 0.073，带来低分回填噪声。`citation_grounding_rate=1.0`（6/6）。
- 初筛根因：**证据/联合要点不完整（材料内容缺口）**：候选表 block 只覆盖复合要求的一部分，未覆盖“无负责的在建项目”要点；不是检索漏召回或低排名。业务复核需确认该要点应由公示材料证明、还是属于公示材料本身不载明的事项；如果材料池内确实没有任何相关证据，应保持 `pending_review`/`partial`，不得自动判满足。
- 次因观察：**材料类型过滤依赖**——本 query 的 `allowed_material_types` 仅有 `personnel_certificate`，若没有 `soft_fallback`，4 份 `other` 材料将全部被过滤；同时回填候选噪声表明 `soft_fallback` 需配合业务材料类型口径评估。

---

### 4.4 `rq_real_t004_r010`：业绩表格证据与低排名/联合完整性

**元信息与候选证据（待审）**

| 项 | 值 |
|---|---|
| 来源 / 类别 | `t004_r010` / `real_case_009`；`scoring`，`mandatory=false` |
| 复核状态 | `draft` / `pending_review`；单初筛者，无业务复核 |
| 候选证据 A（初筛） | `material_real_004`，第 2 页，`block_0002_0002`（人员/证书与业绩项目名称表；解析表 row 4 为“业绩项目名称”字段，0-based） |
| 候选证据 B（初筛） | `material_real_004`，第 3 页，`block_0003_0008`（项目业绩情况表；解析表 row 2 为业绩条目，0-based） |
| 候选判断（初筛） | 两个 span 可能分别提供“人员关联的业绩项目名称”和“业绩完成时间/项目信息”，但均未显示“设计项目负责人”角色及中标通知书/设计合同；**候选相关性与是否需联合判断均为 pending_review** |
| P2 配置 / trace | 同第 3.1 节；本地完整 trace 第 4 行；脱敏 trace 第 4 行；宽探针 trace 第 4 行（仅诊断） |
| 证据定位说明 | 第 2 页目标 block 出现在 rank=4 的扩展窗口；第 3 页目标 table block 不在 `top_k=6` 候选内，`top_k=53` 宽探针中位于 rank=18（anchor `block_0003_0008`），说明是低排名/被 top-k 截断，不是解析不存在 |

**P2 Scheme A 主配置候选与排名（top_k=6）**

| rank | 文档 | 页 | block 窗口 | score | 目标命中 | 观察 |
|---:|---|---:|---|---:|---|---|
| 1 | `material_real_001` | 2 | `block_0002_0008`–`block_0002_0010` | 1.1833 | 否 | 人员表 + 空占位业绩表；非目标材料/目标项目的有效业绩证据，词面/表头占优，属于错误块首位 |
| 2 | `material_real_002` | 6 | `block_0006_0000` | 0.8006 | 否 | 资格能力条件表；与业绩主题弱相关 |
| 3 | `material_real_003` | 6 | `block_0006_0000` | 0.7970 | 否 | 同上 |
| 4 | `material_real_004` | 2 | `block_0002_0001` + `block_0002_0002` | 0.5313 | **是（仅候选证据 A）** | 扩展窗口，anchor `block_0002_0002` |
| 5 | `material_real_001` | 2 | `block_0002_0000`–`block_0002_0002` | 0.2622 | 否 | 扩展窗口 |
| 6 | `material_real_004` | 3 | `block_0003_0000` + `block_0003_0001` | 0.2622 | 否 | 第 3 页标题/章节文本，不是目标业绩表 block |

**过滤与诊断**：`total_blocks=53`、`excluded_material_type=0`、`eligible_blocks=53`、`excluded_no_matched_terms=10`、`truncated_by_top_k=28`、`returned=6`、`allowed_material_types=["project_experience"]`、`material_type_fallback_candidates=43`、`structured_boosted_candidates=6`、`strong_term_fallback_candidates=0`、`diversity_suppressed=9`、`context_expanded_candidates=4`。宽探针（`top_k=53`，仅诊断）中目标 A rank=4、目标 B rank=18。

**观察事实、根因与未决项**

- 观察事实：主配置 `top_k=6` 只召回候选证据 A（rank=4）且为扩展窗口；首位是错误人员表/空占位业绩表窗口；候选证据 B 被 top-k 截断（宽探针 rank=18）；`citation_grounding_rate=1.0`（6/6）。
- 初筛根因：**低排名（RANKING_LOW）+ 联合证据不完整**（若业务复核认为目标 A 与目标 B 必须联合判断，则 top-6 仅命中一半；若只需 A，则仍为 rank=4 低排名）。次因：**表格边界/解析粒度**——第 2/3 页均为表格，第 3 页目标为表格 block，整表 block 与低信息量标题/占位表竞争；且 p2/p3 表格 warning 说明需结构复核。
- 未决项：目标 A/B 是否构成等级 2/3 证据、是否必须联合、是否可用第 2 页人员表的“业绩项目名称”替代第 3 页完成时间，均需业务复核；材料中未见角色/中标通知书/设计合同，不能自动判为满足。

---

### 4.5 `rq_real_t004_r011`：无证据要求与误召回风险

**元信息与无证据候选判断（待审）**

| 项 | 值 |
|---|---|
| 来源 / 类别 | `t004_r011` / `real_case_008`；`scoring`，`mandatory=false` |
| 复核状态 | `draft` / `pending_review`；**未写成 `no_relevant_evidence_in_pool` / `adjudicated`** |
| 材料池检查范围 | 4 份材料全部进入检查：53 个可解析非空 block；文档级检索词面核对未见三体系认证/认证证书表述；**但 `material_real_002`/`003` 第 7 页为空白页并被标 `needs_ocr`，且只有单初筛者，未完成双人全池复核** |
| 无证据结论（初筛） | 当前可解析材料池中未找到相关证据；判断依据是 4 份材料的可解析文本、快速词面核对和既有 matching case `real_case_008`；**不能确认企业不具备认证，也不能作为正式无证据金标** |
| P2 配置 / trace | 同第 3.1 节；本地完整 trace 第 5 行；脱敏 trace 第 5 行 |

**P2 Scheme A 结果**

- 返回候选：**0 个**。
- 诊断：`total_blocks=53`、`allowed_material_types=["certification","qualification_certificate"]`、`excluded_material_type=53`、`eligible_blocks=0`、`returned=0`；所有候选在进入 BM25 前被材料类型硬过滤。
- 引用回查：无返回候选，`citation_grounding_rate=N/A`；无跨项目候选。

**观察事实、根因与未决项**

- 观察事实：本 query **未观察到无证据误召回**（0 候选，不是 6 个假候选），但该结果由材料类型过滤单独决定：4 份混合公示材料均被标为 `other`，不在 `certification`/`qualification_certificate` 允许类型内，未进入后续 BM25/强词/阈值判断。
- 初筛根因：**无证据误召回未出现，但风险判定为未知（材料类型过滤掩盖）**。如果生产文档分类器把这类“资格能力条件表/公示附件”标成 `qualification_certificate`，或者调整材料类型规则，该 query 可能会返回候选；本轮不能据此宣称 P2 无证据护栏有效。
- 未决项：需完成全池双人复核（包括第 7 页空白页人工确认）、确认材料类型口径，并在类型放宽/真实完整材料池下复测误召回风险；在此之前保持 `pending_review`。

---

### 4.6 P3 本地原型补充观察（不作为质量结论）

在固定同一 5 条 query、同一材料池、同一 `top_k=6`/`min_score=0.05` 下，额外记录了已有 P3 本地原型的输出。**没有调参、没有远程调用、没有改生产默认**；只运行本地缓存模型（`local_transformers`，`local_files_only=true`）。

| 项 | 值 |
|---|---|
| 运行命令 | `evaluation/retrieval/tools/evaluate_p3_hybrid.py`，`--variants bm25_scheme_a,p3_hybrid_rrf,p3_hybrid_rrf_rerank`，`--ml-python /home/blue/anaconda3/envs/doc-hermes/bin/python` |
| 报告 / trace（本地忽略目录） | `data/tmp/retrieval/real_case_diagnostic_v0/reports/p3_local/real_case_diagnostic_v0_p3_local.{json,md}`；trace `..._trace.jsonl`（15 行 = 3 个变体 × 5 query） |
| P3 变体配置 hash | `p3_hybrid_rrf=8d28318c0746529e84898d31ed82fb01e9075f6f542127e5cb3dee8a977f323a`；`p3_hybrid_rrf_rerank=3b13ee4b303aa75ce1c2b40f588667aff25b87a51c707656f7ccf2881687e3b0` |
| 本地模型 | embedding `Qwen/Qwen3-Embedding-0.6B` rev `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`；reranker `BAAI/bge-reranker-base` rev `2cfc18c9415c912f9d8155881c133215df768a70` |
| 外发/质量状态 | `external_provider_used=false`；`quality_conclusion_allowed=false`；无远程调用 |

| query_id | P2 Scheme A 目标块排名 | `p3_hybrid_rrf` 目标块排名 | `p3_hybrid_rrf_rerank` 目标块排名 | P3 本地观察 |
|---|---:|---:|---:|---|
| `rq_real_t004_r001` | 1 | 1 | **5** | 本地 reranker 把目标整表 block 从融合 rank=1 降到 rank=5；rank=1 变为另一页 block（未观察到增益） |
| `rq_real_t004_r002` | 2 | 2 | 2 | 与 P2 相同；目标仍在 rank=2 |
| `rq_real_t004_r004` | 1 | 1 | 1 | 与 P2 相同；向量候选 0（`material_type` 硬过滤排除了 `other` 材料） |
| `rq_real_t004_r010` | 4（目标 A）；目标 B top-6 外（P2 宽探针 rank=18） | 4；目标 B top-6 外 | 4；目标 B top-6 外 | 向量候选 0（`project_experience` 硬过滤排除了 `other` 材料）；未改善排名/联合完整性 |
| `rq_real_t004_r011` | 0（类型过滤） | 0 | 0 | 无候选；无法检验护栏 |

补充事实：`p3_hybrid_rrf` 在 `r001`/`r002` 因 allowed types 为全量而有向量候选（16 个，4 个 standalone 被 gate；13 个，7 个被 gate），但 top-6 顺序未改变；在 `r004`/`r010` 向量候选数为 0，原因是 `HybridRetrievalConfig` 默认 `material_type_policy=hard_filter` 把 `other` 材料排除在向量通道之外。所有有候选的 P3 本地运行 `citation_grounding_rate=1.0`、跨项目候选 0。上述现象仅作后续候选诊断线索，不是 P3 质量结论。

---

## 5. 对 P2 Scheme A 的局部结论与外推限制

### 5.1 本批 5 例的局部观察

1. **召回/定位（仅计数，不算比例）**：4 条有候选证据的 query 中，目标证据块在 P2 Scheme A `top_k=6` 内进入 top-3 的有 3 条（`r001` rank=1、`r002` rank=2、`r004` rank=1）；`r010` 目标 A 在 rank=4 且目标 B 在 top-6 外（宽探针 rank=18）；`r011` 无证据候选 0 个。**不计算 Recall/MRR/nDCG 或总体成功率**。
2. **引用定位**：24/24 返回候选的 `document_id/page_number/block_ids` 均能在本地冻结解析块中定位，`citation_grounding_rate=1.0`，跨项目候选 0；但**这只是候选定位回查，不等于表格行/单元格级证据正确**。`material_real_003`/`material_real_004` 的决定性证据位于整页表 block，行级精度未验证；模型引用回查（CIT-2）在离线检索中无模型调用，记为 `UNKNOWN`/N/A。
3. **低排名与表格粒度**：`r002` 被相近资格表 block 压到 rank=2；`r010` 被错误/空占位人员表窗口占 rank=1，目标表 block 分别 rank=4/rank=18。长表格整块与短文本/模板块竞争、表格行语义分散，是后续真实样本需要重点复核的失败模式。
4. **材料类型是当前最大前提变量**：混合公示材料统一映射为 `other`，导致 `r004`/`r010` 依赖 `soft_fallback` 才能召回，且 `r011` 被类型过滤直接清空。**在业务确认混合材料的 `material_type` 口径前，不能把本批结果解释为纯排序能力，也不能用 r011 的 0 候选证明无证据护栏。**
5. **无证据误召回**：本批未观察到误召回，但 `r011` 的 0 候选被类型过滤主导；真实无证据金标需要双人全池检查 + 业务确认，且要覆盖第 7 页空白页。当前风险结论为**未知**。
6. **证据完整性**：`r004` 复合要求只命中部分要点；`r010` 业绩证据的角色/时间/证明材料关系不完整且待联合判断；这属于“检索返回的候选不能自动等于业务结论完整”，不能归咎于检索或直接标不合格。
7. **解析/OCR**：4 份材料表格页普遍有 `missing_cells` info warning；`material_real_002`/`003` 第 7 页为空白页被标 `needs_ocr`。本轮没有真实扫描/低质量 OCR 证据页，也没有表格单元格 GT；解析缺失根因在本批未出现（返回候选均可定位），但不能外推到真实 OCR 场景。
8. **P3 本地原型**：`p3_hybrid_rrf` 在 5 例中 top-6 排名与 P2 相同；本地 reranker 在 `r001` 把目标从 rank=1 降到 rank=5；向量通道在 `r004`/`r010` 被材料类型硬过滤挡掉。没有观察到可据以支持 P3 优于 P2 的证据，也没有观察到可据以否定 P3 的证据；**quality_conclusion_allowed=false**。

### 5.2 外推限制

- 仅 **1 个 query 来源项目**和 4 份来自其他项目的公示材料，不是完整投标响应材料包，不能代表真实项目/材料分布。
- 仅 **5 条 query**，全部为单初筛者 `draft/pending_review`，无双人一致性、无业务仲裁、无正式指标分母；不能计算总体质量率、不能做 A/B 统计比较、不能证明 P2 或 P3 的生产收益。
- 无真实跨文档同主体配对、无真实扫描/OCR 内容、无表格行/单元格 GT；`r011` 无证据结论未完成全池双人复核。
- 材料类型映射是显式假设，且直接改变过滤与 P3 向量通道行为；映射未由业务确认前，所有涉及材料类型过滤的结论均为条件性观察。
- 4 份真实文档的本地内部研究许可范围、业务复核者与脱敏/外发许可均未完成正式确认；本报告只作内部初筛草稿。

---

## 6. 下一阶段样本扩充建议

### 6.1 是否建议扩到 20–30 条

**结论：当前不建议直接从 5 例扩到 20–30 条正式真实质量验证集；有条件建议先做小步补样和复核，再决定是否扩展到 20–30 条。**

理由与条件：

1. **当前瓶颈不是“query 数量不够”，而是标签、材料和复核未就绪**：5 例全部待审、只有 1 个 query 来源项目、没有完整真实响应包、没有跨文档同主体和真实 OCR 样本；直接扩到 20–30 条仍会缺少正式分母，且会提前消耗复核资源。
2. **已完成的价值**：5 例已经暴露出 3 类值得追踪的真实风险——低排名（`r002`/`r010`）、复合/联合证据不完整（`r004`/`r010`）、混合材料类型映射对过滤/回退及 P3 向量通道的决定性影响；引用定位 24/24 通过，未出现跨项目/解析块缺失。这些足以支持一轮业务复核和后续定向改进设计。
3. **建议路径**：
   - **第 1 步（继续小规模）**：先由业务复核者确认本批 5 例的候选证据、无证据状态、行级表格证据和材料类型口径；
   - **第 2 步（补样到 10–15 条、≥2–3 个项目）**：优先补真实完整响应包、真实扫描/OCR 页、跨文档同主体配对、至少 1 个独立项目；每类前先冻结材料池和许可；
   - **第 3 步（达到复核与分析门槛后再扩到 20–30 条）**：完成双人盲标、业务仲裁、一致性检查，并冻结项目级 split；在项目数 <3 时仍只做描述性案例/计数，不报告总体质量率。
4. **若业务短期只需要一个决策结论**：先保留 5–10 例诊断案例，不扩到 20–30 条正式集也可以；待 P2/P3 方案选择或合规资源明确后再扩量。

### 6.2 所需复核资源与材料缺口

| 类别 | 当前缺口 | 后续所需 |
|---|---|---|
| 业务复核/仲裁 | 无具备招投标材料理解能力的复核者确认；5 例均为 AI 初筛 | 指定至少 1 名业务复核/仲裁者（关键证据等级、反向证据、无证据、主体/范围/日期/金额冲突）；预计本批 5 例人工复核约 1–2 小时，扩量时需预留多轮复核时间 |
| 第二标注者/标注管理 | 无第二独立标注者、无一致性记录 | 扩充到 20–30 条前安排 2 名独立标注者 + 1 名业务仲裁者 + 数据管理员；先做规范校准和一致性检查 |
| 完整真实项目材料池 | 4 份企业材料是其他项目公开公示附件，不是完整投标响应包 | 获取与目标招标项目对应的完整/经许可的企业材料包（营业执照、资质证书、业绩、人员、财务、技术响应等），逐份登记许可与 hash |
| 跨文档同主体配对 | 0 对；当前 4 份材料无同一企业多份成对材料 | 至少 1 组同一企业多份真实材料（名称/信用代码一致与冲突各至少 1 组），用于主体一致性/联合证据 |
| 真实扫描/OCR 与表格 GT | 0 份真实扫描/OCR 内容；表格仅有 warning，无行/单元格 GT | 3–5 份许可明确的真实低质量扫描/混合页 PDF，建立页级/表格行级 GT；本轮 `material_real_002`/`003` 空白第 7 页不能算 OCR 样本 |
| 材料类型口径 | 4 份混合公示材料被统一标 `other`，未获业务确认 | 由业务/数据管理员确认混合公示附件的 `material_type` 规则与软回退政策；对 `r011` 做类型放宽/真实分类敏感性复核 |
| 许可/合规 | 开放许可 0，远程外发许可 0；本地查看仅 manifest 内部研究范围；脱敏/期限/复核者未正式记录 | 逐文档补齐本地查看复核记录（用途、复核者、期限、限制）与外部 embedding/reranker/LLM/MinerU 独立授权；未完成前保持本地草稿并 fail-closed |
| 独立项目数 | 1 个 query 来源项目 | 扩到 10–15 条前至少补 1–2 个独立项目；扩到 20–30 条建议 ≥2–3 个独立项目，并按项目/模板组切分 |

### 6.3 未决事项（需业务/用户确认）

1. 是否确认本轮 5 份真实文档的本地查看记录可用于内部诊断草稿；是否指定业务复核者（`reviewer_id`）及复核期限；
2. 混合公示材料 `material_type=other` 是否符合业务口径，还是应归为 `qualification_certificate`/`project_experience` 等；这将直接影响 P2 回退和 P3 向量通道；
3. `r004` 的“无负责的在建项目”和 `r010` 的“设计项目负责人业绩”是否属于本批真实材料应证明的要点，相关候选是否应标 `pending_review`、partial 或未来补材料；
4. `r011` 无证据状态是否可在完成第 7 页空白页人工确认和双人全池复核后升级，还是继续保持 `pending_review`；
5. 是否投入补齐完整真实项目材料池、真实 OCR/跨文档样本及复核资源，按 10–15 条 → 20–30 条分步扩量；若需要远程 P3 实验，另行走独立外发许可与 Provider 合规门槛。

---

## 7. 复现信息

本地数据集与完整 trace 位于被 `.gitignore` 排除的 `data/tmp/`，原始 PDF 全文不入 Git；仓库只新增了无 `matched_terms` 的脱敏 trace。复现前需保证原始 PDF 在 `data/seed/` 本地路径且 SHA-256 与 manifest 一致。

```bash
cd /home/blue/code/TenderMind

# 1) 校验本地诊断数据集（PDF hash、parser profile、query source block、许可字段）
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/validate_dataset.py \
  --dataset data/tmp/retrieval/real_case_diagnostic_v0/dataset

# 2) 固定 P2 Scheme A 运行（主配置 top_k=6, min_score=0.05；输出到本地忽略目录）
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/evaluate_retriever.py \
  --dataset data/tmp/retrieval/real_case_diagnostic_v0/dataset \
  --retriever bm25_scheme_a \
  --output-dir data/tmp/retrieval/real_case_diagnostic_v0/reports \
  --report-prefix real_case_diagnostic_v0_p2_scheme_a

# 3) 仅诊断用的宽候选探针（top_k=53；不是生产配置，也不作为主配置对照）
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/evaluate_retriever.py \
  --dataset data/tmp/retrieval/real_case_diagnostic_v0/dataset \
  --retriever bm25_scheme_a --top-k 53 \
  --output-dir data/tmp/retrieval/real_case_diagnostic_v0/reports/probe_top53 \
  --report-prefix real_case_diagnostic_v0_top53_probe

# 4) 可选：P3 本地原型补充观察（仅本地模型；不要加 --confirm-external-processing）
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/evaluate_p3_hybrid.py \
  --dataset data/tmp/retrieval/real_case_diagnostic_v0/dataset \
  --ml-python /home/blue/anaconda3/envs/doc-hermes/bin/python \
  --variants bm25_scheme_a,p3_hybrid_rrf,p3_hybrid_rrf_rerank \
  --output-dir data/tmp/retrieval/real_case_diagnostic_v0/reports/p3_local \
  --report-prefix real_case_diagnostic_v0_p3_local
```

**文件位置**

- 本地完整 P2 trace：`data/tmp/retrieval/real_case_diagnostic_v0/reports/real_case_diagnostic_v0_p2_scheme_a_trace.jsonl`
- 仓库内脱敏 P2 trace：`evaluation/retrieval/reports/real_case_diagnostic_v0_p2_scheme_a_sanitized_trace.jsonl`
- 本地 P2 报告：`data/tmp/retrieval/real_case_diagnostic_v0/reports/real_case_diagnostic_v0_p2_scheme_a.{json,md}`
- 本地宽探针：`data/tmp/retrieval/real_case_diagnostic_v0/reports/probe_top53/`
- 本地 P3 补充：`data/tmp/retrieval/real_case_diagnostic_v0/reports/p3_local/`
- 本地冻结块：`data/tmp/retrieval/real_case_diagnostic_v0/blocks/`
- 种子要求与匹配案例：`data/seed/annotations/tender_004/requirements.json`、`data/seed/annotations/tender_004/matching_cases.json`
