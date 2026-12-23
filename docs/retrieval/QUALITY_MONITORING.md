# P2 检索质量跟踪与抽样复核方案（Scheme A）

- 状态：方案设计完成；**不修改 P2 排序、阈值、过滤规则或默认配置**
- 日期：2026-12-23
- 适用范围：P2 Scheme A（`PRODUCTION_RETRIEVAL_CONFIG = RetrievalConfig.scheme_a_v1()`）及同接口的后续配置；P3 混合检索/reranker 需先补齐配置身份字段后再纳入同一套跟踪。P2 本地离线分析按内部数据使用范围核验；调用 P3 远程 Provider 另需逐 Provider、逐文档的外发授权与合规门槛，不因监控字段复用而继承许可。
- 直接输入：[P2 检索改进报告](P2_SCHEME_A.md)、[P0-R1 根因复核](../../evaluation/retrieval/reports/p0_r1_root_cause_review.md)、[P2 Scheme A 报告](../../evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a.md) 与同名 trace
- 实现位置参考：`backend/app/services/analysis/retrieval.py`、`backend/app/services/analysis/matching.py`、`backend/app/services/analysis/engine.py`、`evaluation/retrieval/tools/baseline_adapter.py`、`evaluation/retrieval/tools/evaluate_retriever.py`、`evaluation/retrieval/tools/retrieval_metrics.py`
- 重要边界：`retrieval_pilot_v0` 只有 1 个合成项目、15 条 query、自动生成金标；它是字段与回归案例的来源，**不能代表线上发生率，也不能当作上线历史基线**。学生初筛不是金标，未复核样本保持待审。

## 0. 结论摘要

1. **离线 trace 已能直接支持一部分指标**：候选数/零候选、过滤漏斗与回退计数、同一文档重复候选占比、候选定位回查（配合解析文档）、跨项目候选数（配合文档所属项目）、截断与多样性抑制/回填计数。
2. **无证据误召回、决定性证据排名、错 block、跨文档联合完整率离不开标签**：这些指标的分母只能使用已确认无证据或已复核的正证据组；不能仅凭 trace 判定。
3. **生产检索诊断已在任务 H 落库（仅限已完成且使用真实 `AnalysisEngine` 的分析任务）**：worker 现在通过 `analyze_with_diagnostics` 获取逐 requirement 的 `RetrievalTrace`、候选定位、配置身份与结构化引用回查计数，并在分析结果主事务提交后写入 `retrieval_diagnostics`（独立事务、失败隔离、不重试；字段和生命周期见第 9 节）。`analyze()` 的旧调用签名仍保持结果契约不变；demo/Stub、失败/未完成的分析任务不产生诊断行。**生产仍没有**真实复核标签、自动周报服务、自动调阈值或自动改排序；不要把落库完成等同于评测标签、许可或统计充分性已满足。1.4 与第 7 节中其余未落地项继续作为后续任务。
4. 建议先观察三项：**无证据 query 的返回候选比例/候选数**、**决定性证据 Top-K 命中率与排名分布**、**引用回查失败数**；跨项目候选数作为 **0 容忍硬门禁**单独告警。小样本窗口只报计数和案例，不宣称比例或回归。离线报告器已实现，生产 trace 也已为完成且使用真实 `AnalysisEngine` 的分析任务落库。接下来仍需把生产数据接入报告流程，并建立真实复核标签承载方式；落库本身不产生质量结论。

---

## 1. 现有可观测字段与缺口

### 1.1 当前离线 trace 与报告字段

逐 query trace（`evaluation/retrieval/reports/*_trace.jsonl`，由 `baseline_adapter.py` 序列化）：

| 分组 | 现有字段 | 可直接支持的观察 |
|---|---|---|
| 请求/配置 | `query_id`、`retriever_name`、`retrieval_config_hash`、`latency_ms` | 按 query 定位、按配置区分；延迟分布 |
| 候选 | `ranked_candidates[].rank`、`document_id`、`page_number`、`block_ids`、`material_type`、`score`、`score_components`、`matched_terms`、`channel_hits`、`source_sha256`、`evidence_group_id`（当前恒为 `null`）、`filter_trace`（当前恒为空数组） | 候选排名、文档聚合、重复候选、分数构成/通道、词面命中、扩展后的块窗口 |
| 扩展标记 | `context_expanded`、`anchor_block_id`（只有扩展候选才输出） | 是否做了相邻上下文扩展；统计 `context_expanded_candidates` |
| 逐 query 诊断 | `diagnostics.total_blocks`、`excluded_project`、`excluded_material_type`、`excluded_strong_term_document`、`eligible_blocks`、`excluded_below_min_score`、`excluded_no_matched_terms`、`excluded_strong_term_block`、`truncated_by_top_k`、`returned`、`query_token_count`、`strong_terms`、`allowed_material_types`、`top_k`、`min_score`、`config_hash`、`config_version`、`strong_term_policy`、`material_type_policy`、`diversity_policy`、`expand_adjacent_blocks`、`strong_term_fallback_candidates`、`material_type_fallback_candidates`、`structured_boosted_candidates`、`diversity_suppressed`、`diversity_backfilled`、`context_expanded_candidates`、`deduplicated_candidates` | 过滤漏斗逐级复盘、回退/结构化/多样性/扩展触发量、截断量、策略版本 |
| 报告级 | `retrieval_config`（完整策略与 `implementation_sha256`、`retrieval_policy_hash`）、`retrieval_config_hash`、`aggregate`、`slices`、`error_cases`、`diagnostics.filter_totals`、`acceptance_checks.cross_project_candidate_count`、`citation_grounding_rate` | 已计算的 Recall/MRR/nDCG/联合完整率/错误案例、现有分片与跨项目检查 |

### 1.2 生产落库结果字段

| 数据源 | 现有字段 | 可支持的观察 | 限制 |
|---|---|---|---|
| `RequirementRow` / `Requirement` | `project_id`、`category`、`name`、`description`、`mandatory`、`source`（`EvidenceRef`）、`extraction_warnings` | 按项目/类别/强制要求切片；检索 query 文本 = `name + description + source.source_text` | 没有“期望材料类型”或“无证据”标签 |
| `MatchRow` / `MatchResult` | `status`、`reasoning`、`evidence`、`rule_results`、`requires_human_review`、`review_status`（`unreviewed/confirmed/needs_followup`）、`review_note`、`reviewed_at` | 匹配结论、生效引用、解析 warning 传播（`quality_flags`）、人工结论复核状态 | 无候选列表/排名/过滤诊断；被拒绝的引用不落库；`review_status` 是结论复核，不是检索质量金标 |
| `EvidenceRef` | `document_id`、`page_number`、`block_ids`、`source_text`、`bbox`、`quality_flags` | 生效引用的定位与表格/解析 warning 标记 | 只能看到被接受的引用；看不到模型提出但被拒绝的引用 |
| `DocumentRow` / `ParsedDocument` | `project_id`、`material_type`、`parse_status`、`parsed_document`（页/块/表及 warning、`needs_ocr`）、`sha256` | 按文档项目/材料类型/解析质量切片；校验候选定位是否存在 | 任务 H 已保存候选定位；解析质量类别仍需将诊断定位与当前可用的 `ParsedDocument` join，文档删除或解析数据缺失时不能回查 |
| `ProviderRunRow` | `provider/model`、`input_hash`、`output_hash`、token、延迟、错误码 | 匹配调用与失败统计 | 不保存原始输出和候选，只能辅助判断模型调用是否失败 |
| `RetrievalDiagnosticRow` / `retrieval_diagnostics`（任务 H 新增） | `project_id`、`analysis_job_id`、`job_attempt`、`requirement_id`、`match_id`、`requirement_category/mandatory`、`route`、`created_at`、`config_version`、`retrieval_policy_hash`、`retrieval_config_hash`、`implementation_sha256`、`release_version`、`top_k`、`min_score`、`facts_summary_enabled/version`、`config_missing_fields`、`latency_ms`、`trace`、`candidates`、`citation` | 生产逐 requirement 漏斗/回退/截断/候选定位、配置 cohorts、引用回查原因和项目隔离对账 | 不含完整 query/passage/OCR/证据摘录，但保存 `strong_terms`/`matched_terms` 派生词元，仍可能暴露局部查询或业务术语；仅已完成且使用真实 `AnalysisEngine` 的任务落库；失败任务、Stub 和旧任务无行；无 TTL/角色权限策略（见第 9 节） |
| `AnalysisDiagnostics` | 原有计数（含 `match_citations_dropped`）+ `retrieval_diagnostics` 快照列表 | 单元测试/离线调用可观察；worker 从快照列表写入 `retrieval_diagnostics` | 对象本身仍只在进程内；worker 持久化逐 requirement 快照。直接调用 `analyze()` 不返回诊断；失败/未完成任务不会落库 |
| `FilteredEvidence`（内存/持久化） | `dropped_count`、中文 `rejection_reasons`、`proposed_count`、`accepted_count`、`duplicate_ignored_count`、`rejection_events`、`reason_counts` | 离线可细分拒绝原因；生产写入 `retrieval_diagnostics.citation` 的稳定原因码计数 | 原因文本仍只用于可读 reason；机器统计使用 `reason_counts`/`rejected`；仅当实际执行引用回查时写入 |

### 1.3 字段语义陷阱（统计前必须固定口径）

1. **`rank` 是最终返回顺序，不等于分数降序**。多样性策略先选首轮候选，再把 `overflow` 回填到末尾；例如 pilot Scheme A `rq_tender001_r01` 的 rank 1/2/3 分数为 `1.475 / 0.496854 / 1.447823`。排名类指标一律以 `ranked_candidates` 列表顺序（1-based）为准，不要按 `score` 重排后计算排名。生产快照也保存最终顺序，不保存完整落选候选池。
2. **存在两个 hash 名称，容易混用**：
   - 报告顶层 `retrieval_config_hash`（如 pilot 的 `624b...`）由 `baseline_adapter.retrieval_config()` 生成，包含策略字段、`top_k/min_score` 与 `implementation_sha256`；
   - trace 的 `diagnostics.config_hash`（如 `89d7...`）等于 `RetrievalConfig.config_hash`，即报告中的 `retrieval_policy_hash`，只覆盖策略字段。
   跟踪记录必须同时保存两者，并显式使用不同字段名；比较分数还要确认 `top_k/min_score` 与分数归一方式相同（baseline 原始 BM25 分数与 Scheme A 归一化+加权分不可直接比大小）。
3. **`matched_terms` 是分词后的词元交集**，中文按二元切分（如“业执”“执照”），且可能是“合同/包一/包二/30”这类泛词。它适合做人工排查线索，不等于语义术语或“强词命中”。
4. **`evidence_group_id` 和 `filter_trace` 目前是占位字段**：离线 trace 中前者恒为 `null`、后者恒为空；金标必须按 `(document_id, page_number, block_ids)` 与标注 span 做定位重叠关联，不能直接等值 join。
5. **三类“引用失败”不是一回事**：
   - 候选定位回查：候选的 `document_id/page_number/block_ids` 能否在解析文档中定位（现有 `citation_grounding_rate`）；
   - 模型引用回查：LLM 提出的 `EvidenceRef` 被 `filter_candidate_evidence` 拒绝（回查失败、不在候选内、超出候选原文、不在项目范围）；
   - 生效引用的解析质量提示：已接受引用的 `quality_flags` 含表格或页面 warning。
   三者要分开统计，不能合并成单一“引用失败率”。
6. **生产与离线 pilot 的检索输入不完全相同**：生产 `EvidenceIndex` 的 `MaterialRecord.facts_summary` 来自材料抽取事实（`facts_to_search_text`），会进入 `_searchable` 文本文档（用于强词文档门槛等）；离线 baseline 固定 `facts_summary=""`。离线复现生产案例时必须记录 `facts_summary` 是否启用及其内容/抽取版本 hash，否则不可比。
7. **生产索引通常只装入当前项目的材料**：`_match_requirements` 用 `request.enterprise_materials` 建索引，正常路径下 `excluded_project` 会恒为 0；这不能单独证明共享索引场景的项目隔离。跨项目检查仍需看多项目离线/fixture 的 trace，以及生产已接受引用是否全部属于本项目材料。
8. **`allowed_material_types` 全量类型有两种含义**：显式跨文档主体一致性规则（预期全部类型）或无材料类型规则命中后的回退默认全量。仅看输出列表无法区分，建议补 `allowed_types_source`/命中规则字段。
9. **解析 warning 是提示，不是错误数**：`quality_flags`/warning 不能直接等同于检索失败；表格/OCR 切片用于解释差异，不把 warning 数量当质量分数。
10. **`rejection_reasons` 导出的是中文句子而非稳定枚举**：`normalize_match_status` 仍会把 `dropped_count` 追加到 `reasoning`，结果文本不能作为正式统计口径；任务 H 已新增结构化 citation 诊断，生产统计应读取稳定原因码，不解析 `reasoning`。

### 1.4 建议补充的最小字段（任务 H 已落地部分及剩余缺口见第 9 节）

| 优先级 | 建议字段 | 粒度 | 用途 |
|---|---|---|---|
| P0（已落地） | `project_id`、`analysis_job_id`、`requirement_id`、`match_id` | 每次检索请求 | 将 trace 与要求/匹配关联；人工复核记录仍未接入 |
| P0（已落地） | `config_version`、`retrieval_policy_hash`、`retrieval_config_hash`、`implementation_sha256`/发布版本、`top_k`、`min_score`、`facts_summary_enabled` 及事实版本/hash | 每次检索请求或 job | 按配置 hash 分片；发布版本来源仍缺，明确记录缺失状态 |
| P0（已落地） | 持久化逐要求 `RetrievalTrace` 全部诊断字段、`latency_ms` | 每次检索请求 | 已完成且使用真实 `AnalysisEngine` 的任务可统计漏斗、回退、截断与候选列表；失败任务/Stub 无记录 |
| P0（已落地） | 引用拒绝事件：`proposed_count`、`dropped_count`、按原因码计数、受影响 `match_id`、被拒引用定位（不含全文） | 每个 match / 引用 | 已执行引用回查时可统计拒绝数与原因；入选引用的候选 rank 仍缺 |
| P1 | `anchor_block_type`、`context_expanded`（始终输出布尔值）、`selection_stage`（`first_pass`/`backfill`） | 每个候选 | 区分上下文扩展与回填，解释重复候选与非分数序排名 |
| P1 | 候选 `candidate_project_id` 或 `is_same_project`；`allowed_types_source`/命中的材料类型规则；候选 `out_of_type`；`matched_strong_term_rules`/强词来源 | 每次请求 / 每个候选 | 材料类型过滤与项目隔离的可解释归因；目前只能反推 `material_type ∈ allowed_material_types` |
| P1 | 候选/生效证据的 `parse_quality_flags` 或解析质量分类快照（可先用解析文档 join 派生） | 候选定位 / 证据 | 直接按解析质量切片；避免每次监控都回查整份解析文档 |
| P1 | match 与检索关联：`candidate_count`、入选证据对应候选 `rank`、模型建议状态 vs 最终状态 | 每个 match | 区分“检索没给”“模型没采纳”“引用映射错了” |
| P0（流程） | 复核记录表/文件的标签状态、来源、复核角色、归因码、备注 | 每个案例 | 无证据/正证据/联合证据指标的分母来源；不能从 trace 自动推导 |

---

## 2. 指标定义、分母口径与最小案例字段

### 2.1 基本单位与分母

- **检索请求** `q`：一次 `Requirement` 检索；`submission` 类别走人工路由、不发生检索，单独计数并排除出检索质量分母。
- **候选** `c`：`ranked_candidates` 中一个返回窗口（1-based `rank`）；`R(q) = len(ranked_candidates)`。
- **确认无证据 query** `Q_noev`：完整材料池经人工/既有标注流程确认 `pool_status=no_relevant_evidence_in_pool`（并带冻结材料池、复核人）的 query；仅“没找到金标”或未复核的 query 不算确认无证据。
- **确认有正证据 query** `Q_pos`：至少有一个已裁决/业务复核的正证据组（`relevance_grade >= 2`）的 query。`grade=3` 为决定性证据组 `G_dec`；`joint_support=true` 的组为联合组 `G_joint`。
- **候选/引用分母**：`C_ret` 为返回候选总数；`Cite_prop` 为模型提出的引用总数。空分母显示 `N/A`，不要写成 0% 或 100%。
- **标签状态**：`unjudged`/`unreviewed`/`labels_uncertain` 不进入正例/负例分母；报告中同时展示其占比，避免把未标注当 0 或当通过。

**无证据 vs 有证据的区分矩阵（核心口径）：**

| 材料池/标签状态 | 返回 ≥1 候选 | 返回 0 候选 |
|---|---|---|
| 已确认无相关证据 | **A：无证据误召回**（NE 指标；r07 属于此类） | **B：空结果**（单独计数，不等于“有证据成功”，也不等于召回失败） |
| 已确认有正证据 | **C：证据进入 Top-K**；再按决定性排名、仅错块、跨文档联合完整、重复候选细分 | **D：有证据未进入 Top-K**（PE 漏召回；与 A 的过滤/排序原因分开归因） |
| 未复核/无标签 | 待审，只报计数与案例 | 待审，只报计数与案例 |

说明：文档级命中（gold document in top-K）不能替代证据块命中；`wrong_block_only_gold_document` 和 `document_hit_without_evidence_block` 正是把“文档对了但块错了”单列出来的指标。

### 2.2 最小核心指标

记号：`rank(g)` 为证据组首次命中排名；非联合组取任一必需 span 的最早候选排名，联合组取所有必需 span 首次命中排名的最大值（与 `retrieval_metrics.py` 一致）。所有排名按 trace 的 `rank` 字段计。

| 指标 ID | 指标与计算式 | 分母口径 | 所需字段/来源 | 当前可算程度 |
|---|---|---|---|---|
| **NE-1 无证据候选返回比例** | `count(q∈Q_noev: R(q)>0) / count(Q_noev)`；同时报返回候选的 query 数、0 候选 query 数 | 已确认无证据的检索请求；未确认/未复核排除并单列 | trace `returned`/`ranked_candidates` + 确认无证据标签（`pool_status`/复核记录） | 需标签；离线 pilot 可用现有 `pool_status`，生产需抽样复核确认 |
| **NE-2 无证据候选数与无关候选率** | `平均候选数 = Σ_{q∈Q_noev} R(q) / count(Q_noev)`；候选分布（0/1/2–5/≥6）；`无关候选率 = judged_grade0 / judged_candidates`（仅已判候选） | 平均候选数分母为 `Q_noev`；无关率分母为已裁决的候选数，需同时报 `judged_coverage` | trace 候选/`returned` + 候选级 `relevance_grade=0` 标签 | 需标签；pilot 现有 `no_evidence.average_candidate_count`、`false_retrieval_rate`，注意后者是候选级比率，不是 query 返回比例 |
| **PE-1 决定性证据 Top-K 命中率** | 组级 `Decisive Recall@k = count(g∈G_dec: rank(g)<=k) / count(G_dec)`；query 级 `count(q∈Q_dec: min rank(g)<=k) / count(Q_dec)`，`Q_dec` 为含决定性组的已复核 query | `G_dec` 或 `Q_dec`，两者分开报告 | trace 候选定位/排名 + 已裁决证据组（`grade=3`、spans、`joint_support`） | 需标签；离线 evaluator 已能算组级 `decisive_recall` |
| **PE-2 决定性证据排名分布** | 每 query 的 `min rank(g)` 落入桶：`1`、`2–3`、`4–k`、`>k/未命中`；`top1 命中率 = rank=1 的 query / Q_dec`；中位排名（样本足够时）；`低排名 query 数 = rank∈[2,k]`，并单列 `rank=k` 近阈值案例 | `Q_dec`（query 级）；组级分布分母 `G_dec` | 同 PE-1；补充 `truncated_by_top_k`、`eligible_blocks`、`score`/`score_components`、`reasoning`/match | 需标签；排名桶与案例可离线从 trace + gold 直接生成 |
| **PE-3 有证据未召回/仅错块** | `Q_pos 未命中率 = count(q∈Q_pos: 无 grade≥2 组 rank<=k) / count(Q_pos)`；`wrong_block_only_gold_doc_queries` 计数/比例；`document_hit_without_evidence_block` 计数；文档级 Recall/Success 仅作解释，不作成功口径 | `Q_pos` 或金标文档/组数；与 A 类无证据分母严格分开 | trace 候选 + 已裁决正证据 span；现有 `by_k` 字段可复用 | 需标签；pilot 报告已区分文档级与证据块级 |
| **DUP-1 同一文档重复候选占比** | 逐 query `(R(q)-U(q))/R(q)`（`R>0`），`U(q)` 为 top-K 不同 `document_id` 数；汇总主口径为候选加权 `Σ(R-U)/ΣR`，同时报逐 query 宏平均与最大值 | 返回候选总数 `ΣR`（`R=0` 的 query 不进入此指标分母）；同时报有效 query 数 | trace `document_id`；可选重叠窗口占比：同一 query/文档/页内 `block_ids` 有交集的候选数/`C_ret`（用 `block_ids` 计算） | **现有离线 trace 直接可算**；归因时需同时看来源文档池大小与 `diversity_backfilled`，单一文档项目回填会天然偏高 |
| **JOINT-1 跨文档联合证据完整率** | 组级 `Joint Complete@k = count(g∈G_joint: completion_rank(g)<=k) / count(G_joint)`，`completion_rank = max` 所有必需 span 首次命中排名；另有部分命中（仅命中部分 span）计数、缺失 span 的文档/定位、query 级完成计数 | 已复核的联合正证据组 `G_joint`（按 `relation_type=cross_document_conflict` 等另可分片） | trace 候选定位/排名 + 每组的必需 span、`joint_support`、`relation_type` | 需标签；pilot 联合组来自自动金标；离线 `joint_support_complete` 可复用 |
| **CIT-1 候选定位回查失败** | `失败候选数 = 定位无法在解析文档对应页/块中找到的候选数`；`CIT-1 率 = 失败候选数 / C_ret`（对应现有 `citation_grounding_rate = 1 - 失败率`） | 返回候选总数 `C_ret`；分母为 0 时 `N/A` | 离线 trace 或生产 `retrieval_diagnostics.candidates` 的定位 + `ParsedDocument` 的页/块 ID | **离线与已落库生产候选定位可支持**；生产计算还需关联可用解析文档，缺失时记不可验证，不当作通过 |
| **CIT-2 模型引用回查失败** | `失败引用数 = filter_candidate_evidence 的 dropped_count`（重复的有效引用被去重跳过，不计失败；同时记录 `proposed_count`、`accepted_count`、`duplicate_ignored_count`，满足 `proposed = accepted + rejected + duplicate_ignored`）；另报 `受影响 match 数`；按 `parse_verify_failed` / `out_of_project` / `not_in_candidates` / `source_text_mismatch` 拆分；辅助 `拒绝率 = 失败引用数 / (accepted_count + 失败引用数)`（始终先报整数） | `accepted_count + 失败引用数`（拒绝率辅助）；整数失败数不依赖分母 | 生产 `retrieval_diagnostics.citation` 的计数、原因码、拒绝定位与 `match_id`；离线 trace 不含这些结构化事件 | **已完成且实际执行引用回查时可支持**；`citation=NULL` 代表未进入回查阶段，不能当作零失败；离线 reporter 当前不读生产表 |
| **ISO-1 跨项目候选数/引用数** | `跨项目候选数 = Σ_q count(c∈topK(q): project(c.document_id) != project(q))`；`跨项目候选率 = 跨项目候选数 / C_ret`；另报已接受引用中跨项目数、以及被拒原因 `out_of_project` 数。**任何 >0 都是隔离事件，不因比例小而降级** | `C_ret`（比例辅助）；计数为绝对数 | 离线 trace 候选 `document_id` + `documents.jsonl` 项目映射；生产 `retrieval_diagnostics.project_id` + 候选 `document_id` 可关联 `DocumentRow`。`excluded_project` 是过滤漏斗证据 | 离线与已落库生产候选都可做候选级检查；文档已删除或未映射时需显式列出；入选引用可从 `MatchRow.evidence` 对账 |

### 2.3 支撑性诊断指标（用于归因，不是质量目标）

以下均由现有离线 trace 的 `diagnostics` 直接聚合；任务 H 已为已完成且使用真实 `AnalysisEngine` 的生产任务持久化对应诊断字段：

- **候选供给**：平均返回候选数、0 候选 query 数/比例、`returned=top_k` 占比、`truncated_by_top_k` 总量与近阈值案例（配合重建 `top_k=50` 的离线探针，不改变生产配置）。
- **过滤漏斗**：`excluded_project`、`excluded_material_type`、`excluded_strong_term_document`、`excluded_strong_term_block`、`eligible_blocks`、`excluded_no_matched_terms`、`excluded_below_min_score`。
- **策略触发量**：`strong_term_fallback_candidates`、`material_type_fallback_candidates`、`structured_boosted_candidates`、`diversity_suppressed`、`diversity_backfilled`、`context_expanded_candidates`、`deduplicated_candidates`。
- **请求特征**：`query_token_count`、`strong_terms`（空值/命中）、`allowed_material_types`、`config_version`、`top_k`、`min_score`。
- **候选解释**：`score_components`（`bm25`、`normalized_bm25`、`strong_term`、`material_type`、`structured`、`table_field`）、`channel_hits`、`matched_terms`、锚点块与扩展标记。

这些诊断用来解释 NE/PE/CIT/ISO 指标的变化；不要把“回退候选多”直接当成质量差，也不要把 warning 或抑制计数当错误率。

### 2.4 最小案例字段

每个进入自动告警或人工抽样的案例至少保存以下字段（完整复核模板见 4.4）：

- **身份/切片**：`case_id`、`window`、`project_id`、`analysis_job_id`、`requirement_id`、`match_id`（可为空）、`category`、`mandatory`、`config_version`、`retrieval_policy_hash`、`retrieval_config_hash`、`top_k`、`min_score`、`facts_summary_enabled`（如可得）。
- **检索证据**：`returned_count`、候选最小定位列表（`rank`、`document_id`、`page_number`、`block_ids`、`anchor_block_id`/`anchor_block_type`（若有）、`material_type`、`score`、`matched_terms`/`channel_hits` 摘要）、诊断摘要、`latency_ms`。
- **结论/引用证据**：match `status`、`requires_human_review`、`review_status`、生效引用定位与 `quality_flags`、`rejected_citation_count`（若可得）、触发规则/原因。
- **标签与复核**：`pool_evidence_status`（`has_positive`/`no_relevant_evidence`/`unknown`）、候选或证据组的 `relevance_grade`/`decision_polarity`/`joint_support`/必需 span、`review_state`、`reviewer_role`、`reviewer_id`（匿名化内部 ID）、`reviewed_at`、`note`、`attribution_category`（主因/次因）、`followup`。
- **隐私**：聚合导出只放定位符、计数、规则/选项和必要的短摘录或引用标识；完整原文留在原有受权限控制的解析/证据存储中，不因监控导出扩大外发范围。

---

## 3. 异常归因分类与排查入口

归因支持主因 + 次因（最多 2–3 个），但统计时以主因计数为主，避免同一案例被多标签重复放大。分类先按“先验证不变量，再判断标签，再看检索链路”的顺序使用。

### 3.1 分类表

| 归因码 | 典型信号/判据 | 排查入口 | 备注 |
|---|---|---|---|
| `PARSE_BLOCK_MISSING` 解析块缺失 | 金标/人工认为存在的文本在 `ParsedDocument` 找不到；`needs_ocr`、`page_no_text_layer`、`page_blank`、文本抽取 warning；候选定位回查失败 | 文档 `parsed_document` 的页/块/warning；`citation_grounding_rate`；解析报告 `evaluation/parsing/DIAGNOSTICS_REPORT.md` | 先把“解析没出来”与“出来但没检索到”分开 |
| `MATERIAL_TYPE_FILTER` 材料类型过滤/规则回退 | `excluded_material_type>0`；目标文档 `material_type` 不在 `allowed_material_types`；或 `allowed_material_types` 为全量但实际无类型规则命中（`allowed_types_source` 缺失）；`material_type_fallback_candidates` 是否触发 | `diagnostics.excluded_material_type`、`allowed_material_types`、`material_type_policy`；`retrieval.py` 的 `_MATERIAL_TYPE_RULES`/`allowed_material_types`；候选 `material_type` 与文档类型 | 要区分“硬过滤误伤”“类型标注错”“规则未命中回退全量（r07）”“受控回退未触发” |
| `STRONG_TERM_LEXICAL_MISS` 强词/词面未命中 | `strong_terms=[]` 或 `excluded_strong_term_document/block>0`；`excluded_no_matched_terms>0`；候选 `matched_terms` 只有泛词（合同/包一/30 等）；OCR/改写导致词面不同；`strong_term_fallback_candidates` 是否为 0 | `strong_terms`、`query_token_count`、`excluded_no_matched_terms`、`matched_terms`、`strong_term_policy`；`retrieval.py` 的 `_STRONG_PHRASES`/`_strong_terms`/分词 | 无强词命中和“强词存在但未命中”分开记录；泛词跨越 `min_score` 通常同时伴 `RANKING_LOW` |
| `POOL_TRUNCATION` 候选池截断 | `truncated_by_top_k>0`；`returned=top_k`；离线 `top_k=50` 探针显示目标证据 rank>k；目标秩与第 k 名分数接近 | `truncated_by_top_k`、`eligible_blocks`、`top_k`；离线宽 top-k 重建；候选 rank/分数 | 不要把 top-k 截断和过滤后 eligible 为空混为一谈 |
| `RANKING_LOW` 排序低位/模板噪声占位 | 证据已在候选池且 `rank>1`（或在 `4…k` 低位）；rank=1 为说明/页眉/水印/长表格错误块；`score_components` 显示强词/类型/结构化加分或 BM25 长度归一影响；无分数序假设 | `ranked_candidates` 的 rank/score/`score_components`/`anchor_block_id`/块类型（补 `anchor_block_type`）；`matched_terms`；离线宽候选对比 | 低排名不等于漏召回；近阈值 `rank=k` 单列为高优先案例 |
| `CONTEXT_TABLE_BOUNDARY` 上下文/表格边界 | 事实分散在长表格/字段块、相邻块或跨页；只命中说明/标题块；`context_expanded_candidates` 变化；`block_ids` 窗口未覆盖目标字段，扩展不跨页 | `block_ids`、`anchor_block_id`、`context_expanded`、`expand_adjacent_blocks`、表格/块 warning；`parsed_document` 块结构；`matching.filter_candidate_evidence` 的窗口包含关系 | 区分“窗口包含目标但没排上”与“窗口根本没包含” |
| `DIVERSITY_DUPLICATE` 重复候选/多样性副作用 | 同一文档重复占比高；`diversity_suppressed`/`diversity_backfilled` 高；首轮选中与回填顺序造成 rank 非分数序；同一文档/页窗口重叠 | 候选 `document_id`、`block_ids`、`selection_stage`（待补）、`diversity_policy`、`diversity_suppressed/backfilled` | 只有单文档池时回填可能是合理兜底，需结合候选来源文档数判断 |
| `CITATION_MAPPING_ERROR` 引用映射/回查错误 | `filter_candidate_evidence` 拒绝引用（解析块不存在/不连续、source_text 不匹配、不在候选内、不在项目范围）；候选定位回查失败；证据窗口 `block_ids` 与模型引用不一致 | `MatchRow.reasoning` 的丢弃提示、`match_citations_dropped`（内存）、`FilteredEvidence.rejection_reasons`、`EvidenceRef.quality_flags`；`matching.py` 的 `filter_candidate_evidence`、`validation.verify_evidence_ref` | 需补结构化原因码；项目范围拒绝同时归入 `ISO-1` 复核 |
| `CROSS_PROJECT_LEAK` 项目隔离异常 | 候选文档所属项目 ≠ query 项目；已接受引用文档不在当前项目材料集合；`out_of_project` 拒绝理由异常增多或 `excluded_project` 异常 | `ranked_candidates[].document_id` + 文档项目映射；`MatchRow.evidence` 与项目材料集合；`retrieval._search` 的 `project_id` 首道过滤；`matching.filter_candidate_evidence` 的 `allowed_document_ids` | **0 容忍事件**，先停用/隔离再排查，不按普通质量指标排队 |
| `LABEL_UNCERTAIN` 标签不确定 | 无金标/未复核；候选与要求是否相关存在分歧；金标定位缺失或定位歧义；学生初筛与业务复核不一致；无证据池未冻结 | 复核记录 `review_state`/`note`；数据集 `judgments` 的 `judgment_status`/`disagreements`；无证据 `pool_status`/`pool_frozen_at` | 不计作检索失败或成功；保留待审并降低当窗可解释性 |
| `MATCH_LAYER_ERROR` 匹配/结论层错误（检索命中后） | 候选含决定性证据但最终 `missing`/`mismatch`/`pending_review` 无对应规则失败；模型引用没选已召回证据；`matching_call_failures>0` | `MatchRow.status/reasoning/evidence/rule_results`、`Requirement.extraction_warnings`、`ProviderRunRow`；`engine._match_requirements`、`matching.normalize_match_status` | 证明是下游而非检索问题；不要因此改检索排序 |
| `CONFIG_REGRESSION` 配置/实现回归 | 与对照窗口 `retrieval_config_hash`、`retrieval_policy_hash`、`implementation_sha256`、`top_k/min_score` 不同；或同配置下漏斗/排序突变 | 报告 `retrieval_config`、trace 两项 hash、代码版本/发布记录 | 先确认可比性；配置变更后开启新窗口，不与旧配置混算 |
| `UNKNOWN` 证据不足待补 | 缺少 trace/标签/解析块或无法重现，不能归入以上类别 | 补齐字段或离线重放 | 保持待审，不硬猜根因 |

### 3.2 排查顺序

1. **不变量先查**：先看 `ISO-1`（跨项目候选/引用）、`CIT-1/CIT-2`（定位/引用回查）和解析文档存在性；有隔离/引用完整性事件时先记录事件与定位，不混入普通检索质量统计。
2. **确认标签**：看 `Q_noev`/`Q_pos` 是否有业务复核标签，未知则标 `LABEL_UNCERTAIN`，保留待审，不把未复核算成失败或成功。
3. **判断在漏斗哪一段丢的**：
   - `total_blocks` 少/目标块不在解析文档 → `PARSE_BLOCK_MISSING`；
   - `excluded_material_type` 命中目标文档 → `MATERIAL_TYPE_FILTER`；
   - `excluded_strong_term_document/block` 或 `excluded_no_matched_terms` → `STRONG_TERM_LEXICAL_MISS`；
   - 目标在 `eligible_blocks` 但排名 > k → 用同配置离线 `top_k=50` 重建，落到 `POOL_TRUNCATION`/`RANKING_LOW`/`CONTEXT_TABLE_BOUNDARY`/`DIVERSITY_DUPLICATE`；
   - 证据在 top-k 但 rank 低或 top1 错块 → `RANKING_LOW`（结合第 4 节人工复核确认是否词面/模板/长度/窗口原因）。
4. **联合组单独看**：对 `JOINT-1` 不完整案例逐个必需 span 检查“未进入候选池/候选池内被截断/命中但超过 k/窗口未覆盖”，不要只看组级布尔结果。
5. **命中后被下游忽略**：候选和引用正常但结论异常 → `MATCH_LAYER_ERROR`，与检索改动分开跟踪。

### 3.3 Pilot 案例如何映射（仅作回归示例，不作线上基线）

| 案例 | 可观测信号（现有报告/trace） | 主归因 | 次归因/说明 |
|---|---|---|---|
| `rq_tender001_r07` 交货/完工时间 | `strong_terms=[]`；`excluded_material_type=0`；`excluded_strong_term_document=0`；`eligible_blocks=287`；返回 6 个候选，`matched_terms` 为“合同/包一/包二/30”等泛词；无证据池 | `STRONG_TERM_LEXICAL_MISS`（强词规则未覆盖 + 仅泛词命中） | `MATERIAL_TYPE_FILTER`（规则未命中回退全量）、`RANKING_LOW`（`min_score=0.05` 对泛词过松）；典型 A 类“无证据但返回候选” |
| `rq_tender001_r17` 业绩评分（基线） | 3 份金标文档均进入 eligible；`syn_004` 事实块 rank 7 被 `truncated_by_top_k` 截断；top-6 被说明/页眉块和高分错误块占据 | `POOL_TRUNCATION` + `RANKING_LOW` | `CONTEXT_TABLE_BOUNDARY`（长表格块/块粒度）；Scheme A 后首个相关 rank=3、组均入 top-6，跟踪项转为低排名/错块 |
| `rq_tender001_r01` | Scheme A 首个相关候选 rank=2，rank=1 仍是错误说明块 | `RANKING_LOW` | `CONTEXT_TABLE_BOUNDARY`（窗口已包含证据块但排序靠后）；典型 C 类低排名而非漏召回 |
| `rq_tender001_cross_subject`（基线） | `joint_support` 组 `eg_cross_subject_conflict` 0 命中；两事实块 rank 15/14，说明/页眉块占 top-6；Scheme A 联合组在 rank=6 才完成 | `RANKING_LOW` | `CONTEXT_TABLE_BOUNDARY` + `JOINT-1` 完整性；Scheme A 改写为“联合完整但排名靠后”的持续观察案例 |
| `rq_tender001_r12/r13/r18_iso45001/r21` | 无证据 query 返回 0 候选；强词/材料类型硬门槛排除 | 非错误（B 类安全空结果） | 必须与 A 类“无证据但返回候选”分开统计，不能都叫“无证据处理成功/失败” |

---

## 4. 低负担人工抽样与复核流程

### 4.1 抽样优先级

抽样以高影响案例为主，同时保留少量随机对照，避免只看失败案例造成选择偏差。每窗建议量是初始运行配额（可按业务人力调整），不是统计充分性承诺；抽样方式、随机种子、总候选池和未抽中数量必须写入报告。

| 优先级 | 触发案例 | 范围与建议量 | 目标 |
|---|---|---|---|
| **P0 立即处理** | `ISO-1` 跨项目候选/引用 >0；`CIT-1/CIT-2` 引用回查失败；已判 `matched` 但引用被丢弃或解析文档无法定位；工作流校验失败 | 所有发生项全量人工确认并记录事件；不抽样 | 守住项目隔离、引用可回查和自动结论完整性 |
| **P1 窗口重点** | 无证据 query 返回候选（尤其有泛词/无强词/回退全量，`mandatory` 优先）；有正证据但决定性组不在 top-k、rank>1、rank=k 近阈值或 top1 为错块；`JOINT-1` 不完整或仅部分 span 命中；`strong_term_fallback`/`material_type_fallback` 被实际使用；`diversity_backfilled` 高且伴随重复候选；表格/OCR warning 上的决定性/强制要求；新配置窗口首批；`mandatory` 的 `missing`/`pending_review` | 先覆盖所有 P0；P1 按触发类别和切片分层，触达量少则全量，超过建议配额（如每类每窗 10 例）时按固定随机种子抽样并登记总量 | 覆盖 r07/低排名/错块/联合不完整/引用失败等高影响失败 |
| **P2 随机对照** | 未触发 P1 的已返回或 0 候选案例，按项目/材料类型/解析质量/有证据状态分层随机；含少量“无证据 0 候选”和“证据 rank=1”案例 | 每窗建议 10–15 例或按固定比例抽取（如 5%–10% 中取可执行量；先记录实际抽样池） | 估计漏检问题、避免只看异常样本；作为后续更正式抽样的种子 |
| 不进入检索抽样 | `submission` 人工路由、解析失败尚未形成的文档等 | 单独计数/走原流程 | 不与检索质量混分母 |

### 4.2 学生初筛与业务复核分工

| 角色 | 做什么 | 不做什么 | 输出状态 |
|---|---|---|---|
| 自动监控/系统 | 从 trace/结果计算触发信号、分层抽样、生成待办；原样保留未审标记 | 不把未触发当通过；不自动改排序/阈值 | `not_sampled` / `unreviewed` |
| 学生初筛 | 按定位打开页面/块，核对候选是否包含要求所需事实；记录定位、简短摘录/备注、是否明显错块/缺失候选；标注疑似归因；可标记“需要业务复核” | 不做最终相关性/决定性判定；不把初筛当 gold；不改生产 `MatchRow.review_status`；不处理跨项目/引用安全事件定级 | `sampled_pending_triage` → `student_triaged`（`likely_issue` / `likely_ok` / `uncertain`，仅为初筛意见） |
| 业务复核 | 确认候选/证据相关性等级（decisive/supporting/contextual/irrelevant）、无证据池结论、联合组必需 span、错块/漏召回/引用归因；裁决学生与复核分歧；确认 `confirmed_issue`/`confirmed_ok`/`labels_uncertain` | 不要求全量标注；不在复核中直接改检索配置；不把无法判定的案例强行二值化 | `business_confirmed` + 最终标签/归因；持续未决保留 `labels_uncertain`/`deferred` |
| 监控报告 | 只汇总已完成业务复核的标签；同时展示学生初筛数量、业务覆盖率、待审数 | 不用学生初筛比例替代最终质量比例；不隐藏未复核量 | 报告、案例清单与后续任务 |

### 4.3 状态流转与未复核处理

建议监控记录状态（与生产 `MatchRow.review_status` 解耦，避免混淆“结论已确认”和“检索标签已确认”）：

- `not_sampled`：未抽中；只能进入总体计数，不能当作通过。
- `unreviewed`：自动输出但未进入抽样/复核；与生产 `review_status=unreviewed` 对齐展示，但检索质量分母不默认包含为负例/正例。
- `sampled_pending_triage`：已抽中，等待学生初筛。
- `student_triaged`（子状态 `likely_issue` / `likely_ok` / `uncertain`）：仅初筛结果，可与业务复核结果一起展示，但不单独形成正式质量率。
- `pending_business_review`：学生标记异常/不确定、P0 事件、强制要求、跨文档冲突或引用失败需要业务裁决。
- `business_confirmed_issue` / `business_confirmed_ok`：进入正式质量率（仍需满足样本量门槛，见第 6 节）。
- `labels_uncertain`：业务无法判定/证据冲突；从正式分子分母排除并单列其数量和原因。
- `deferred`：需要补材料、重新解析或下一窗复核；保留待审，不默认为通过。

**未复核默认值**：自动结果保持 `unreviewed`；抽样但未初筛保持 `sampled_pending_triage`；学生初筛完未业务复核保持 `student_triaged`；任何环节都不能自动升级为 `confirmed_ok`。

### 4.4 复核记录模板

建议内部 JSONL/表格一行一例，字段示例（尖括号为占位，实际使用匿名化内部 ID；不要放完整原文）：

```json
{
  "case_id": "win_<window>_<project>_<requirement>_<seq>",
  "window": "2026-W01",
  "project_id": "<project_id>",
  "analysis_job_id": "<job_id>",
  "requirement_id": "<requirement_id>",
  "match_id": "<match_id_or_null>",
  "priority": "P0|P1|P2",
  "trigger": ["NO_EVIDENCE_RETURNED", "DECISIVE_LOW_RANK"],
  "category": "scoring",
  "mandatory": true,
  "config_version": "scheme_a_v1",
  "retrieval_policy_hash": "<policy_hash>",
  "retrieval_config_hash": "<combined_config_hash>",
  "top_k": 6,
  "min_score": 0.05,
  "sampling": {"stratum": "no_evidence_returned", "seed": 42, "pool_size": 18},
  "query_text_ref": "<internal locator/hash; no full text in aggregate export>",
  "candidates": [
    {"rank": 1, "document_id": "<doc>", "page_number": 1, "block_ids": ["<b1>"], "anchor_block_id": "<b1>", "material_type": "project_experience", "score_ref": "trace", "matched_terms": ["合同"]}
  ],
  "diagnostics_summary": {"returned": 6, "eligible_blocks": 287, "strong_terms": [], "excluded_material_type": 0, "excluded_strong_term_document": 0},
  "match_status": "missing",
  "review_state": "sampled_pending_triage",
  "pool_evidence_status": "unknown|has_positive|no_relevant_evidence",
  "labels": {"relevance_grade": null, "decision_polarity": null, "joint_support": null, "required_spans": []},
  "citation_recheck": {"candidate_locator_failures": 0, "proposed_citations": null, "rejected_citations": null, "reason_codes": []},
  "attribution_primary": null,
  "attribution_secondary": [],
  "reviewer_role": "system|student|business",
  "reviewer_id": null,
  "reviewed_at": null,
  "notes": "",
  "followup": ""
}
```

受控词表：
- `pool_evidence_status`: `has_positive` / `no_relevant_evidence` / `unknown`
- `labels.relevance_grade`: `3` / `2` / `1` / `0` / `null`（未知不能写成 0）
- `review_state`: 见 4.3
- `attribution_primary`/`attribution_secondary`: 见 3.1 归因码

---

## 5. Trace 是否足以支持切片

> 任务 H 落地后的生产字段映射、配置 cohort 说明和剩余缺口见第 9.4 节；下表保留离线支持度分析。

| 切片维度 | 现有离线 trace/报告支持度 | 现有字段与关联方式 | 缺口/建议 |
|---|---|---|---|
| **按项目** | 离线 dataset + trace 可支持；生产已完成任务可用持久化 trace 做描述性切片 | 离线用 `query_id → queries.jsonl.project_id`，候选文档项目来自 `documents.jsonl`；生产 `retrieval_diagnostics` 记录 `project_id/job_id/requirement_id` 与候选定位 | 无项目级复核标签时仍不能给质量比例；失败任务、Stub 和旧历史任务无诊断行，缺失范围须单列 |
| **按材料类型** | 基本支持（离线）；生产已完成任务可按候选 `material_type` 计数 | 候选 `material_type`、`allowed_material_types`、`material_type_policy`、`material_type_fallback_candidates`；query 期望类型在离线 `expected_material_types` | `allowed_types_source`/命中规则和候选 `out_of_type` 仍缺；生产切片只表示检索输出构成，不能替代标签质量判断 |
| **按解析质量类别** | 需 join，本身不在 trace 中 | 用候选 `(document_id, page_number, block_ids)` join `ParsedDocument` 的页/块/表 warning、`needs_ocr`，或看已接受引用的 `quality_flags` | trace 不内联质量字段；生产可离线 replay join，但实时切片需保存候选定位或解析质量快照。分类可按优先级定义：①`needs_ocr`/无文本层/空白或文本抽取失败 → `ocr_or_text_loss`；②表格块或表格 warning（缺失单元格/不规则行等）→ `table_warning`；③其他非 info warning → `other_warning`；④无上述问题 → `clean`。同一候选取最高优先级，warning 码以解析契约/现有 warning 为准 |
| **按检索配置 hash** | 离线与已完成生产任务均可支持 | 离线报告/trace 与生产 `retrieval_diagnostics` 分别记录 `retrieval_config_hash` 和 `retrieval_policy_hash`，生产另记录实现 hash、版本字段、`top_k/min_score` 与事实摘要状态 | 离线 hash 与生产 canonical hash 不可直接比较；配置变化后开启新窗口，禁止混合比较 |
| **按要求类别/强制性、跨文档/联合、表格/OCR** | 离线报告已有 `slices`；生产已记录 requirement 类别/强制性并可关联解析数据 | `Requirement.category/mandatory`、`judgments` 的 span/`quality_flags`/`relation_type`/`joint_support`；生产快照含 category/mandatory 与候选定位 | 联合/无证据/决定性标签仍来自复核流程，不能仅靠 trace；解析质量切片需 join `ParsedDocument`，尚未内联快照 |
| **按复核阶段/抽样优先级** | 不在 trace 中 | 复核记录 `review_state`、`priority`、`sampling.stratum`、`reviewer_role` | 必须由监控抽样表维护；报告同时展示初筛/业务复核/待审数量 |

---

## 6. 跟踪窗口、统计口径与报告模板

### 6.1 窗口建议

- **事件触发（即时/每批分析完成）**：`ISO-1` 任何 >0、`CIT-1/CIT-2` 引用回查失败、工作流证据校验失败立即记录并处理；不等待周窗口。
- **常规窗口**：建议按自然周（如每周一至周日）或“每完成 20 个项目/每 50 条已复核检索请求”中先达到者截窗；具体周期由业务确认后固定。首 2 个窗口只建立观察与抽样节奏，不宣称基线或回归。
- **配置窗口**：`retrieval_config_hash`/`retrieval_policy_hash`/`config_version`/`top_k/min_score` 任一变化（包括实现修复导致 hash 变化）立即开启新 cohort；新旧 cohort 不合并算同一比例；同 cohort 内才做窗口间比较。
- **样本组成透明**：每窗记录总检索请求数、可评估请求数（已确认无证据/正证据/有复核标签）、抽样框、抽样种子、学生初筛数、业务复核数、待审/不确定数。

### 6.2 何时只报计数/案例，何时可算比例

建议初始门槛如下（可由业务固定后调整，不在计算代码中暗藏阈值）：

| 情形 | 报告方式 |
|---|---|
| `Q_noev` 或 `Q_pos` 很小（建议 `< 30` 条已复核检索请求，或有效分母不足） | **只报计数/排名桶/案例清单**，写“样本不足，不作比例结论”；不把 1 个失败说成“失败率 100%” |
| 某切片（项目/材料类型/解析质量/类别）样本更小 | 只报该切片计数和案例，不跨切片排名 |
| 按项目统计 | 1 个项目只报该项目计数/案例，不作跨项目比较；2 个项目可并列展示各项目计数与描述性比例，但不把项目级 bootstrap 区间解释为稳定不确定性估计；**至少 3 个独立项目且每个项目有足够已复核检索请求后**，才展示项目级比例作为探索性结果。现有 bootstrap 在 `<2` 项目时不可计算，`≥2` 仅表示程序可运行，不代表统计可靠 |
| 标签覆盖率不足（建议业务复核覆盖 `< 60%` 的候选样本，或大量 `labels_uncertain`） | 展示已确认分子/分母 + 覆盖率 + 待审数；不对未复核样本外推比例 |
| 配置 hash 不同/窗口混合/实现变更 | 拆分配置或开启新窗，不做合并比例和趋势结论 |
| 只有 pilot/合成自动金标 | 只作回归案例与字段演练，绝不作线上发生率或“较基线改善”结论 |
| `ISO-1` 跨项目 >0、`CIT-2` 引用失败等完整性事件 | 无论样本量多少，**直接报整数、定位和事件状态**；跨项目为 0 容忍，不用比例淡化 |
| 同配置、标签覆盖足够、分母达到门槛且窗口稳定 | 可算并展示 `分子/分母/比例`（加 `n`、覆盖率和窗口/配置），并可报排名桶/联合计数；统计显著性/回归判断须等跨项目、跨窗口数据稳定后再做。项目级 bootstrap 至少 2 项目才可计算，但 2 项目区间不作可靠推断；≥3 项目且各项目样本足够时才将区间作为探索性辅助，并同时列项目数与逐项目结果 |

### 6.3 报告模板

建议每窗生成一份内部 Markdown/JSON 报告（JSON 保留逐案例字段，Markdown 供人读）：

```text
# P2 检索质量窗口报告：<window_id>
- 数据来源：生产 / 离线重放 / pilot（明确区分）
- 配置：config_version / retrieval_policy_hash / retrieval_config_hash / implementation_sha256 / top_k / min_score / facts_summary
- 代码版本/提交；报告生成时间；负责人
- 窗口起止；纳入/排除的 job/requirement；数据许可与脱敏说明（本地 P2 内部用途、指定查看范围；如含远程 Provider，另列 Provider、目标类型、逐文档授权与授权范围）

## 1. 数据量与复核覆盖
- 检索请求总数、submission 路由排除数、可评估分母（Q_noev/Q_pos/联合组数）
- 抽样框与分层量、学生初筛数、业务复核数、待审/uncertain/deferred 数、覆盖率
- 本窗是否可以计算比例（逐项标注：可算/仅计数）

## 2. 核心指标（分子/分母/比例或计数）
- 无证据：NE-1 返回候选的 query 数/比例；NE-2 平均候选数/分布/无关候选率及 judged_coverage
- 正证据：PE-1 组级 Decisive Recall@k / query 级 top-k 命中；PE-2 排名桶与低排名数；PE-3 未命中与仅错块
- 重复候选：DUP-1 候选加权占比 + 分布 + 来源文档数/回填数
- 联合证据：JOINT-1 完整/部分/缺失组数及跨文档冲突分片
- 引用：CIT-1 候选定位失败数/率；CIT-2 被拒引用数、受影响 match 数、原因码拆分（当前若有字段）
- 隔离：ISO-1 跨项目候选数/引用数（必须 0）+ 事件清单
- 支撑诊断：零候选、截断、过滤漏斗、回退/结构化/多样性/扩展计数

## 3. 归因分布
- 主因计数（按 3.1 码）与次因计数；每个主因关联案例 ID
- 多标签说明；`UNKNOWN`/`LABEL_UNCERTAIN` 单列

## 4. 分片
- 按项目、材料类型、解析质量类别、配置 hash（以及 category/mandatory/joint/table_ocr 若有标签）
- 每行必须有 N/分母和覆盖率；低于门槛只放计数/案例或标 N/A

## 5. 高影响案例清单（不含大段原文）
- case_id、优先级、触发项、项目/要求/材料类型/配置、关键候选定位与排名、当前复核状态、归因、下一步

## 6. 结论边界与后续动作
- 本窗不能得出的结论（样本不足/覆盖不足/仅合成等）
- 待补字段/待业务复核/待补材料
- 是否启动独立改进实验（只提建议，不在本窗改排序/阈值/Provider）
```

报告中的每条比例必须同时显示 `分子/分母`、窗口、配置 hash 和标签来源；只有计数时明确写“仅案例/计数”。

---

## 7. 后续实现建议（独立任务，不在本任务改代码）

本方案只产出观测与复核规范，不改变 P2 Scheme A 的排序、阈值、过滤、默认配置或数据外发行为。这里的 P0 标记表示生产线上稳定监控的优先工程依赖，不是启动 P2 离线评测、案例复核或离线统计口径验证的前置条件。监控方案可以先用离线 trace 落地；以下生产工程化改动另开任务实施：

1. **（P0，任务 H 已落地主体）持久化只读检索诊断**：生产 worker 已使用 `search_with_trace()` 的等价路径，将逐 `requirement` 的 `RetrievalTrace.to_dict()`、候选定位/分数摘要、延迟、两个配置 hash、`top_k/min_score`、`facts_summary_enabled`/事实版本与 `project_id/job_id/requirement_id` 落到 `retrieval_diagnostics`；不把完整原文写入诊断导出，不改检索结果本身。仅完成且使用真实 `AnalysisEngine` 的任务有记录；失败任务、Stub 和标签/报告器仍见第 9 节缺口。
2. **（P0，任务 H 已落地主体）结构化引用回查事件**：`retrieval_diagnostics.citation` 持久化 `proposed_count/accepted_count/dropped_count/duplicate_ignored_count`、稳定原因码计数与拒绝定位，并通过同行的 `match_id` 关联受影响 match；原因码与 `filter_candidate_evidence` 分支一一对应，不解析中文 `reasoning`。候选排名对应关系目前只记录部分拒绝项的 `candidate_rank`，入选引用对应 rank 仍缺。
3. **（P0，任务 H 已落地主体）记录配置与事实版本**：已明确区分 `retrieval_policy_hash` 与 `retrieval_config_hash`，并记录 `implementation_sha256`、`top_k`、`min_score`、`facts_summary_enabled`、`facts_version` 和缺失原因 `config_missing_fields`；仓库尚无可靠发布版本来源，`release_version` 当前为空并标记 `release_version_not_configured`。
4. **（P1，部分落地）补齐候选级解释字段**：任务 H 已在持久化候选中始终保存 `anchor_block_type`、`context_expanded`、`anchor_block_id`、`channel_hits`、`score_components`、`matched_terms`；`selection_stage`、`candidate_project_id`/`is_same_project`、`allowed_types_source`/命中材料类型规则、`out_of_type`、解析质量字段/分类快照仍未落地（见第 9.4 节）。所有字段只读，不改策略逻辑。
5. **（P1，离线版已实现）监控报告器**：`evaluation/retrieval/tools/monitor_retrieval_quality.py` 可从离线 trace 与数据集标签生成第 6.3 节模板；目前没有读取生产 `retrieval_diagnostics` 的适配器，也没有与业务复核记录的连接。后续可补生产只读数据源和复核记录接入，不自动改阈值或调排序。
6. **（P1）复核记录承载方式**：为 4.4 模板提供内部表或受控 JSONL 导出、学生/业务分权与状态流转、与 `MatchRow.review_status` 解耦的检索复核字段；限制访问，不引入远程模型或新的外发。
7. **（P2，可选）** 在不改检索行为前提下，用现有离线 tooling 做固定回归夹具：将 r07、r17、r01、cross_subject、r12/r13/r18_iso45001/r21 纳入每次配置变更的只读回归检查，输出上述指标/案例；任何排序/阈值/配置改动仍需单独实验和审批。

建议分两条线推进。**离线评测线**使用已实现的只读报告器和现有 trace 检查抽样、分母与案例口径，并在有许可的真实复核样本出现后评估是否扩量。**生产监控线**以任务 H 已落库的诊断为输入，先明确访问范围、留存周期和失败写入补采策略，再实现生产只读数据适配与复核记录接入。是否扩大质量统计取决于真实样本、复核覆盖和独立项目数，不能以诊断落库完成代替评测数据门槛。

---

## 8. 现有能力与边界核对

- **当前 trace 能直接支持（离线，以及任务 H 后已完成真实分析任务的生产快照）**：候选数/零候选、过滤漏斗、回退/结构化/多样性/扩展/去重计数、同文档重复候选占比、候选定位回查率（需解析文档）、跨项目候选数（需文档项目映射）、截断与排名/分数/通道解释、手工引用回查结构化原因码计数。
- **需要标签/人工复核**：无证据候选返回比例与候选数、决定性证据 Top-K 命中与排名、仅错块/未召回、跨文档联合完整率、引用拒绝的业务归因；任务 H 仅持久化诊断，不生成标签或复核记录。
- **任务 H 已落地**：逐 requirement 持久化检索 trace、候选定位/分数摘要、两个配置 hash + 实现 hash + `top_k/min_score/facts_summary` 开关与事实版本、结构化引用拒绝计数/原因码/match 关联、`latency_ms`、只读项目范围 API。**仍未落地**：失败任务诊断、复核记录表/标签流程、生产数据适配的自动报告器、`selection_stage`、`candidate_project_id`/`is_same_project`、`allowed_types_source`/命中规则、`out_of_type`、解析质量快照、入选证据候选 rank、`release_version`，以及留存期/访问角色等部署前决策；详见第 9 节。
- **不需要也不应该在本方案做的**：不修改 Scheme A 排序、阈值、过滤、`PRODUCTION_RETRIEVAL_CONFIG`；不加入远程模型；不把合成 pilot 指标当作线上历史基线；不要求全量人工标注；不把学生初筛直接作为质量真值。

---

## 9. 任务 H：生产检索诊断持久化落地与剩余缺口

- 状态：已实现只读持久化与读取接口；**未修改检索排序、阈值、过滤、候选选择、`PRODUCTION_RETRIEVAL_CONFIG` 或任何远程 Provider 外发行为**。
- 实现文件：
  - 迁移：`backend/migrations/versions/0003_retrieval_diagnostics.py`（表 `retrieval_diagnostics`）
  - ORM 模型：`backend/app/models/tables.py`（`RetrievalDiagnosticRow`）及 `backend/app/models/__init__.py`
  - 校验/响应 schema：`backend/app/schemas/retrieval_diagnostics.py`
  - 配置身份/候选/内存快照构造：`backend/app/services/analysis/retrieval_diagnostics.py`
  - 检索/引用诊断采集：`backend/app/services/analysis/engine.py`、`backend/app/services/analysis/matching.py`（`RetrievalTrace` 复用现有类，未改 `retrieval.py`）
  - 持久化与读取仓储：`backend/app/repositories/retrieval_diagnostics.py`、`backend/app/repositories/analysis.py`（清理同 job/项目诊断）
  - worker 接入与失败隔离：`backend/app/worker/worker.py`
  - 只读 API：`GET /api/v1/projects/{project_id}/retrieval-diagnostics?analysis_job_id=&requirement_id=`（`backend/app/api/routes/results.py`、`backend/app/services/projects/analysis.py`）
  - 定向测试：`backend/tests/analysis/test_retrieval_diagnostics.py`、`backend/tests/api/test_retrieval_diagnostics_persistence.py`

### 9.1 表结构与字段（无原文）

`retrieval_diagnostics` 每个 `(analysis_job_id, requirement_id)` 一行（唯一约束），`id` 由 `(analysis_job_id, requirement_id)` 确定性生成（`rdiag_<uuid5>`），便于重复写入时替换而不产生重复行。

| 分组 | 字段 | 说明 |
|---|---|---|
| 关联/身份 | `id`、`project_id`、`analysis_job_id`、`job_attempt`、`requirement_id`、`match_id`、`requirement_category`、`requirement_mandatory`、`route`、`diagnostic_schema_version`、`created_at` | `project_id`/`analysis_job_id` 外键级联删除；`route ∈ {retrieved, submission_route}`；提交类 requirement 记录为 `submission_route` 且 `trace=NULL`，用于从检索质量分母排除；`requirement_category`/`mandatory` 是快照，旧 job 即使当前 requirements 表已被清空仍可切片；`match_id` 关联受影响 match（当前无 FK，保留历史 job 关联） |
| 配置身份 | `config_version`、`retrieval_policy_hash`、`retrieval_config_hash`、`implementation_sha256`、`release_version`、`top_k`、`min_score`、`facts_summary_enabled`、`facts_version`、`config_missing_fields` | `retrieval_policy_hash = RetrievalConfig.config_hash`（等同 trace 的 `diagnostics.config_hash`）；`retrieval_config_hash` 是生产完整配置 canonical hash，覆盖 policy hash、policy 字典、`implementation_sha256`、`release_version`、`top_k/min_score`、`facts_summary_enabled/version` 和缺失字段列表；两者不可混用。`implementation_sha256` 为 `retrieval.py` 文件内容 hash。当前代码无可靠发布版本，`release_version=NULL` 且 `config_missing_fields["release_version"]="release_version_not_configured"`，不填假值。`facts_version` 当前使用材料事实抽取 prompt 版本（如 `extract_material_facts_v2`）；生产 `AnalysisEngine` 固定启用 `facts_summary`，字段记录该开关状态 |
| 逐 requirement 诊断 | `latency_ms`、`trace` | `latency_ms` 为单次 `search_with_trace` 耗时（整数毫秒，`>=0`）；`trace` 复用 `RetrievalTrace.to_dict()` 全部字段（`total_blocks`、过滤计数、`returned`、`query_token_count`、`strong_terms`、`allowed_material_types`、策略字段与回退/结构化/多样性/扩展/去重计数等）。`strong_terms` 是 query 派生值；虽然不是完整 query，仍需按潜在敏感派生数据处理 |
| 候选列表 | `candidates`（JSONB 数组） | 每项含 `rank`（1-based 最终返回顺序，不按分数重排）、`document_id`、页/块定位、锚点、材料类型、分数及分项、`matched_terms`、`channel_hits`、`context_expanded`。**不保存** `source_text`、passage、OCR 全文或证据摘录；但 `matched_terms` 是 query 与材料文本的词元交集，可能暴露局部用语。也不保存 `source_sha256`（可用 `document_id` 关联 `DocumentRow.sha256`） |
| 引用回查 | `citation`（JSONB，可为空） | 仅当实际调用 `filter_candidate_evidence`（即模型返回了引用过滤阶段）时写入：`proposed_count`、`accepted_count`、`dropped_count`、`duplicate_ignored_count`、`reason_counts`（稳定原因码 `parse_verify_failed` / `out_of_project` / `not_in_candidates` / `source_text_mismatch`，含 0 计数）、`rejected`（每项仅 `document_id`、`page_number`、`block_ids`、`reason_code`、可选 `candidate_rank`）。`proposed_count = accepted_count + dropped_count + duplicate_ignored_count`；同表 `match_id` 关联受影响 match。提交路由、零候选或模型调用失败时无引用过滤，`citation=NULL` |

**明确不保存**：完整 query 原文（`requirement.name/description/source.source_text`）、候选/材料 passage 原文、OCR 全文、完整证据 `source_text`、API key/凭据。API 响应与数据库诊断载荷都不包含 `source_text` 字段；中文 `reasoning` 仍只作为人读结果保留在 `matches`，机器统计只使用 `citation.reason_counts`。

### 9.2 配置 cohort 与可比性

- 同一生产配置下，`retrieval_policy_hash` 仅随 `RetrievalConfig` 变化；`retrieval_config_hash` 在 `top_k`、`min_score`、`facts_summary` 开关/版本、`implementation_sha256` 或发布版本变化时都会变化。监控/报告必须先按 `retrieval_config_hash`（以及 `retrieval_policy_hash`/`config_version`）分 cohort，不能混合不同 hash 计算比例或趋势。
- 生产 `retrieval_config_hash` 的 canonical payload 与离线 `baseline_adapter.retrieval_config()` 不完全相同（离线固定 `facts_summary="disabled_for_deterministic_offline_baseline"` 且包含 `retriever_name/algorithm` 等字段）；离线 pilot hash 与生产 hash 不应直接比较，只能分别比较各自 cohort。
- 若某字段无法可靠获取，写入 `config_missing_fields` 原因键而不是伪造值；当前唯一缺项为部署级 `release_version`。

### 9.3 事务、失败与重试语义

- 采集发生在 `_match_requirements` 内：对非 submission requirement 调用 `index.search_with_trace(...)`（显式传入 0.05，并通过 `search_with_trace` 等价路径保持原有检索行为），记录 trace、候选快照与耗时；submission 路由记录 `route=submission_route` 但无 trace；零候选仍记录 `route=retrieved` + 完整 zero-return trace。引用过滤在 `filter_candidate_evidence` 中生成结构化事件并附到同一 requirement 快照。
- worker 优先调用 analyzer 的 `analyze_with_diagnostics`（真实 `AnalysisEngine` 已实现），没有该方法的旧/Stub analyzer 仍走 `analyze()` 且不产生诊断行。分析结果仍按原有分阶段主事务保存（requirements/provider runs → matches → risks/tasks → completed）。
- **失败隔离策略**：诊断写入发生在 job 已完成主事务提交之后，使用独立的数据库 session/事务；写入内容为“删除该 job 旧诊断 + 插入本次快照”，一次尝试、**不自动重试、不阻塞也不改变分析结果**。若写入失败：整个诊断事务回滚（不会出现半写入行，也不会伪装成功），worker 记录稳定告警 `retrieval_diagnostics_persist_failed job=<id> records=<n> error=<ExceptionType>`（不记录敏感错误文本），job 仍为 completed；读取接口此时返回空列表，不能把“无行”解释为“没有检索问题”，需结合 worker 日志/后续补采。若主分析/主结果事务失败，则沿用原失败语义（job failed），不会写入该 job 的诊断；若 worker 在 job completed 提交后、诊断事务提交前崩溃，该 job 也会缺诊断且不会被重试补写，这是当前不重试策略的已知边界。
- **幂等/重试**：同一 job 重复持久化会按唯一 `(analysis_job_id, requirement_id)` 删除后重建（确定性 `id`，不会重复行）；`job_attempt` 记录产生该快照的 job attempt。`clear_job_outputs` 会在同一 job 重试开始清理主输出时一并清理旧诊断；已完成 job 不会被 worker 再次领取，因而不存在无界重试。

### 9.4 指标可用性与剩余缺口（基于第 2 节指标定义）

| 指标/能力 | 任务 H 后的生产可用性 | 依赖字段/说明 |
|---|---|---|
| **NE-1/NE-2** 无证据返回比例、候选数/无关率 | **仍需标签**；trace 数据已可算候选数与返回分布 | `trace.returned`/`candidates` 已落库；`Q_noev`/`relevance_grade=0` 仍依赖人工复核标签/复核记录表，不能由 trace 自动推导 |
| **PE-1/PE-2/PE-3** 决定性证据 Top-K/排名/仅错块 | **仍需标签**；候选定位/排名/分数与诊断已可算 | `candidates` 的 `rank/document_id/page_number/block_ids/score/score_components`、`trace.eligible_blocks/truncated_by_top_k` 可用；决定性 span/联合组/无证据标签仍缺 |
| **JOINT-1** 跨文档联合完整率 | **仍需标签**；候选定位已落库 | 必要 span/`joint_support`/`relation_type` 仍来自复核记录；诊断不判断业务相关性 |
| **DUP-1** 同文档重复候选占比 | **生产可算（已完成真实任务）** | `candidates[].document_id/block_ids` + `trace.diversity_backfilled/diversity_suppressed`；仍建议结合 project/document 池解释 |
| **CIT-1** 候选定位回查失败 | **生产可算（需解析文档仍在/可 join）** | `candidates` 定位 + `ParsedDocument` 页/块；文档被删除或未解析时该候选无法回查，应记为缺失而非通过 |
| **CIT-2** 模型引用回查失败/原因码 | **生产可算（当 `citation` 非空）** | `citation.proposed_count/accepted_count/dropped_count/duplicate_ignored_count`、`reason_counts`、`rejected` 定位、同行 `match_id`；不再解析中文 reasoning。`citation=NULL` 的路由需单独计数而非当作 0 失败 |
| **ISO-1** 跨项目候选/引用 | **候选级可算（需 `DocumentRow` 映射）**；已接受引用级仍可对账 | `candidates[].document_id` 关联 `DocumentRow.project_id`，`trace.excluded_project` 作漏斗证据；若文档已删除无法映射，需保留事件/告警而不是静默排除 |
| **支撑诊断** 候选供给/过滤漏斗/策略触发/请求特征/分数解释 | **生产可算（已完成真实任务）** | `trace` 全部现有字段 + `latency_ms` + `candidates` 的分数/通道/扩展/锚点字段；`context_expanded` 与 `anchor_block_type` 已始终保存 |
| **配置 cohort** | **生产可算** | `retrieval_policy_hash`/`retrieval_config_hash`/`config_version`/`implementation_sha256`/`top_k/min_score`/`facts_summary`/`facts_version`；`release_version` 缺失原因已标注 |
| **P1 候选解释字段（仍缺）** | 部分不可得 | `selection_stage`（首轮/回填，当前 `RetrievalCandidate` 未暴露）；`candidate_project_id`/`is_same_project`（需 join `DocumentRow`，文档删除后缺）；`allowed_types_source`/命中材料类型规则（当前 `allowed_material_types` 未区分显式全量与规则回退）；候选 `out_of_type`；解析质量快照（需 join `ParsedDocument`，未内联）；入选引用的候选 `rank`（`rejected` 仅部分项有 rank）；`source_sha256`（需 join `DocumentRow`） |
| **标签与复核流程（仍缺）** | 不可由 trace 推导 | 复核记录表/JSONL、`pool_status`、`relevance_grade`、`joint_support`、reviewer/状态流转、与 `MatchRow.review_status` 解耦的检索质量标签 |
| **失败任务/Stub/历史任务诊断（仍缺）** | 无持久化 | 仅已完成且真实 `AnalysisEngine` 的 job 落库；分析失败、心跳超时失败、demo `StubAnalysisProvider` 无诊断行；若需失败任务观测需另立任务/决策 |

### 9.5 访问控制与生命周期（已实现部分与部署前决策）

- **已实现的访问控制**：仓库当前没有认证/角色基础设施；新增 `GET /api/v1/projects/{project_id}/retrieval-diagnostics` 只做只读暴露，沿用现有 `require_project` 项目存在性检查、只返回该项目记录并支持 `analysis_job_id`/`requirement_id` 过滤；不新增外发、远程调用或可写接口。访问边界实际依赖现有部署的身份/网络/反向代理控制，不能把它当作已实现按角色分权。
- **已实现的数据生命周期**：`retrieval_diagnostics.project_id` 和 `analysis_job_id` 外键 `ON DELETE CASCADE`；删除项目或删除/清理 analysis job（`clear_project_analysis_and_jobs`、`clear_job_outputs`）会删除对应诊断；创建新分析任务时现有逻辑清理 `requirements/matches/risks/tasks`，**不会删除旧 job 的检索诊断**（与 `provider_runs` 保留历史 job 记录的方式一致；旧记录用快照的 category/mandatory 和 `analysis_job_id` 保持可解释）。未设置 TTL、归档或定期清理任务。
- **部署前待决项（未擅自写入产品政策）**：
  1. **保留期与删除证明**：`retrieval_diagnostics` 应保留多久、是否跨新分析任务长期保留、是否随项目删除立即物理删除、备份/归档与删除证明。当前仅在项目/job 删除时级联清理，无 TTL；需产品或运维确认后另设清理任务/配置。
  2. **读取权限范围与派生词元最小化**：谁能访问项目诊断接口/DB 表、是否需要独立角色或审计日志、是否允许导出到项目外部；评估是否保留 `strong_terms`/`matched_terms` 原值，或改存命中数量/规则 ID。当前仓库无认证/角色基础设施，不能把项目路径过滤视作角色授权。P3 远程 Provider 逐 Provider/逐文档外发授权与本地诊断查看范围保持分离，诊断落库不扩张任何数据外发许可。
  3. **失败写入的运维处置**：当前单次失败只记录 worker 告警、不重试且不写失败标记；是否需要死信/补采任务、失败标记字段或告警阈值需运维确认。若需更强保证，应评估是否在 `analysis_jobs` 增加独立状态而不影响主事务。
  4. **发布版本来源**：`release_version` 目前无仓库配置来源并标记缺失；若监控需要除 `implementation_sha256` 外的发布版本，应提供部署级版本注入方案。
  5. **事实内容精确重放**：当前 `facts_version` 记录抽取 prompt 版本与开关，不保存事实内容或其 hash；若离线重放需要确认具体事实快照，需评估单独版本字段（不得因此保存完整材料原文到诊断表）。
  6. **失败任务、Stub 与补采**：是否要为失败分析或 demo/Stub 任务保留部分诊断、是否增加独立补采/死信机制处理“completed 后诊断写入失败/进程崩溃”的缺失窗口，以及如何避免失败任务的部分/陈旧快照被误当完成结果，需产品/工程确认。

---

# 实现附录：离线只读监控报告器

> 原 `docs/retrieval/QUALITY_MONITORING.md`，2026-12-23 清理合并入本文件（原为本方案的实现附录）。

- 状态：已实现只读离线脚本、pilot 报告样例与纯离线单元测试
- 对应设计：[P2 检索质量跟踪与抽样复核方案（Scheme A）](QUALITY_MONITORING.md)
- 脚本：[`evaluation/retrieval/tools/monitor_retrieval_quality.py`](../../evaluation/retrieval/tools/monitor_retrieval_quality.py)
- 样例报告：[`evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_monitoring.md`](../../evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_monitoring.md)、[同名 JSON（同名 JSON 可再生，不入仓）
- 单元测试：[`backend/tests/evaluation/test_retrieval_monitoring.py`](../../backend/tests/evaluation/test_retrieval_monitoring.py)

> 重要边界：`retrieval_pilot_v0` 是 1 个项目、15 条 query、自动生成金标的合成 pilot。本工具用它验证脚本、分母、字段与回归案例，**不生成线上发生率、真实检索质量结论或历史基线**。输出 `quality_conclusion_allowed=false`，并始终附带 pilot 限制声明。

### 1. 复现命令

在仓库根目录运行（Python 使用已安装后端依赖的环境，例如 `/home/blue/anaconda3/envs/tendermind/bin/python`）：

```bash
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/monitor_retrieval_quality.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --trace evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl \
  --report evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a.json \
  --window-id pilot_v0_scheme_a_all \
  --owner "P2 offline monitoring"
```

默认按 trace 文件名在 `evaluation/retrieval/reports/` 写出：

- `retrieval_pilot_v0_p2_06_scheme_a_monitoring.json`
- `retrieval_pilot_v0_p2_06_scheme_a_monitoring.md`

CIT-1 候选定位回查读取本地冻结解析块缓存 `data/tmp/retrieval/<dataset_id>/blocks/`（不入 Git）。若本地缓存缺失，先按 [`evaluation/retrieval/README.md`](../../evaluation/retrieval/README.md) 执行 `export_parser_blocks.py`；缓存缺失本身不会被静默当成“回查失败”，而是单列 `unverifiable_missing_parsed_document_count` 与覆盖率。

常用参数：

- `--blocks-dir PATH`：指定解析块缓存目录；
- `--variant-name NAME`：P3 等复合 trace 含多个 `variant_name` 时显式选择单一变体；
- `--data-source auto|pilot|offline_replay|production`：数据源标注；`auto` 在 `manifest.status=pilot` 或 `label_provenance=synthetic_generator` 时判为 `pilot`，否则 `offline_replay`；
- `--window-id`、`--window-start`、`--window-end`：写入窗口信息和每个指标上下文；离线 trace 无逐请求时间戳，未提供起止时明确写 `bounds_available=false`；
- `--min-reviewed-denominator`（默认 30）、`--min-projects-for-project-ratios`（默认 3）、`--min-reviewed-queries-per-project`（默认 30）、`--label-coverage-threshold`（默认 0.6）：阈值全部显式写入报告的 `policy`，不暗藏在计算代码中；
- `--bootstrap-samples`、`--seed`：复用现有项目级 bootstrap 的采样参数。

### 2. 输入文件与字段

必需输入（只读）：

| 输入 | 文件 | 使用字段/校验 |
|---|---|---|
| 数据集 manifest | `manifest.json` | `dataset_id`、`schema_version`、`status`、`source_revision`、`created_at`、`label_provenance`、`annotation_guide_version`；用于数据集版本与标签来源 |
| queries | `queries.jsonl` | `query_id`、`project_id`、`category`、`mandatory`、`expected_material_types`、`pool_status`、`pool_document_ids`、`pool_frozen_at`、`adjudicator_id`、`annotator_ids`、`reviewer_id`；不输出 `requirement_name/requirement_text/source_text` |
| documents | `documents.jsonl` | `document_id`、`project_id`、`document_role`（企业材料池来自 `enterprise_material`）；用于跨项目检查与无证据材料池完整性 |
| judgments | `judgments.jsonl` | `query_id`、`evidence_group_id`、`document_id`、`relevance_grade`、`decision_polarity`、`relation_type`、`joint_support`、`spans`、`judgment_status`、`label_source`；不输出 `quote` 或证据原文 |
| trace | `--trace` JSONL | `query_id`、`retriever_name`、`retrieval_config_hash`、`ranked_candidates`、`latency_ms`、`diagnostics`；重复 `query_id` 明确报错（或用 `--variant-name` 过滤） |
| 评测报告 JSON（可选） | `--report` | `retrieval_config` / 顶层字段：`config_version`、`retrieval_policy_hash`、`implementation_sha256`、`retrieval_config_hash`、`top_k`、`min_score`、`facts_summary`；仅用于补齐/校验 trace 中缺失或只有部分字段的配置身份 |
| 冻结解析块（可选但 CIT-1 需要） | `--blocks-dir` 或默认缓存 | 每个文档 JSON 的 `document_id`、`pages[].page_number`、`pages[].blocks[].block_id`；不读取 block 原文 |

配置 hash 明确区分两个名称，不混用：

- `retrieval_config_hash`：报告顶层/trace 顶层的组合配置 hash（含实现 sha 与 `top_k/min_score`）；
- `retrieval_policy_hash`：trace `diagnostics.config_hash`（策略字段 hash），对应报告 `retrieval_config.retrieval_policy_hash`；
- 两者都写入 `config`、每个指标 `context` 和 Markdown 头部。`implementation_sha256`/`facts_summary` 若 trace 没有，仅在 `--report` 的 `retrieval_config_hash` 与 trace 匹配时补齐，并记录 `field_sources`；否则记入 `missing_fields`，不猜测。

混合配置/缺字段处理：

- 按 `(retriever_name, config_version, retrieval_config_hash, retrieval_policy_hash, implementation_sha256, top_k, min_score, facts_summary)` 分组；多个配置组时 `mixed_config_groups=true`、`aggregate_merged_across_configs=false`，逐组输出指标，**不合并比例**；Markdown 明确提示按配置组查看。
- 同一配置组内 `top_k` 缺失时：仅当 `--report` 同 hash 匹配可补；否则必须显式 `--top-k`，否则报错退出；不会默认猜 6。
- trace 缺 `diagnostics` 或单个诊断字段：按字段统计 `missing_queries` / `partial`；全缺失时 `filter_totals` 为 `null` 而不是 0；单个缺失不静默补 0。
- 数据集未出现在 trace：状态 `missing_trace` 并列出 ID，不进入任何指标分母；trace 中未知 `query_id`：列入 `orphan_trace_rows`，不静默丢弃也不合并。
- 候选 `ranked_candidates` 缺失/非列表：列入 `candidate_data_missing_query_ids`，从候选类指标分母排除；候选缺 `document_id/page_number/block_ids`：分别计入 `candidate_field_issues`，在 CIT/DUP/ISO 中单列缺失定位/未映射，不当成有效定位或正常候选。

### 3. 标签资格与状态保留

只有合格标签进入正式质量分母：

- **judgment 合格条件**：`query_id/evidence_group_id/document_id/relevance_grade/judgment_status/label_source` 字段齐全且非空；`judgment_status=adjudicated`；`label_source ∈ {human_adjudicated, synthetic_generator}`；`relevance_grade ∈ {0,1,2,3}`；`grade>=2` 的 `spans` 合法（页号、非空 block_ids、quote、span_type 存在）。`synthetic_generator` 只用于 pilot/回归演练，报告会强制 `quality_conclusion_allowed=false` 并标注来源，不冒充人工业务复核。
- 不合格 judgment 保留状态并单列：`draft` / `uncertain` / 缺失字段 / 未知状态 / 未知 label source / 非法 grade / 正例缺 spans。同一 `evidence_group_id` 只要混入不合格项，整组排除并记 `group_contains_invalid_item`，不把残缺组当成完整组。未关联到数据集 query 的 judgment 记为 orphan。
- **query 状态**：
  - `confirmed_no_evidence`：`pool_status=no_relevant_evidence_in_pool`，且 `pool_document_ids` 非空并等于该项目 `enterprise_material` 文档池、`pool_frozen_at` 与 `adjudicator_id` 齐全、且不存在合格 grade≥2 证据组；
  - `confirmed_positive_evidence`：至少存在一个合格 grade≥2 证据组；
  - `pending_review` / `unreviewed_missing_pool_status` / `unknown_pool_status` / `labels_uncertain` / `draft_labels_pending_review` / `positive_claimed_no_qualified_group` / `no_evidence_incomplete_metadata` / `incomplete_or_invalid_labels` / `label_conflict` / `missing_trace` / `excluded_submission`：全部单独计数并保留 query ID，**不进入 Q_noev 或 Q_pos 分母，也不当作负例**；
  - `submission` 类别按设计走人工路由，单独计入 `excluded_submission_*` 并排除出检索质量分母；
  - `pool_status=no_relevant_evidence_in_pool` 但同时存在合格正证据组 -> `label_conflict`，不进入任一质量分母。
- 每项指标上下文都带标签来源（`label_source` / `label_sources`）；pilot 为 `synthetic_generator`，无标签的纯 trace 诊断为 `not_required_trace_only`。覆盖率单列：query 已确认覆盖率 `(Q_noev + Q_pos)/检索请求`、候选已裁决覆盖率、解析块缓存覆盖率，阈值 0.6 仅标记 `coverage_sufficient`，覆盖率本身不当作质量比例结论。

### 4. 支持的指标、公式与分母

| 指标 | 状态 | 实现公式 | 分母口径 | 依赖 |
|---|---|---|---|---|
| **NE-1** 无证据候选返回比例 | 支持（需确认无证据标签） | `count(R(q)>0)/count(Q_noev)`；同时报 A 类返回 query 数、B 类 0 候选数及 ID | 已确认无证据 query `Q_noev` | trace 候选/`returned` + pool 标签 |
| **NE-2** 无证据候选数与无关候选率 | 支持（需标签） | 平均候选数 `ΣR(q)/count(Q_noev)`（小样本抑制）；候选分布桶 `0/1/2–5/≥6`；无关候选率 `judged_grade0/judged_candidates`（候选级），同时报 `judged_coverage` | 平均候选数分母 `Q_noev`；无关率分母是无证据 query 中已裁决候选数；覆盖率分母是返回候选数 | trace + grade0/证据组标签；复用 `evaluate_query.no_evidence` 的逐 query judged 计数后汇总 |
| **PE-1** 决定性证据 Top-K 命中率 | 支持（需决定性标签） | 组级 `count(g∈G_dec: rank(g)<=k)/count(G_dec)`；query 级 `count(q∈Q_dec: min rank(g)<=k)/count(Q_dec)`，两者分开 | `G_dec`（grade=3 组）与 `Q_dec`（含 grade=3 组的已确认正证据 query）分别报告 | `build_evidence_groups` + `group_hit_rank` |
| **PE-2** 决定性证据排名分布 | 支持（需标签） | query 级/组级桶：`1`、`2–3`、`4–k`、`>k/未命中`；Top-1 命中率、低排名 query 数（2..k）、近阈值 `rank=k` 案例；中位排名仅在分母≥30 时给值 | query 桶分母 `Q_dec`；组桶分母 `G_dec` | 同上；按 trace 候选列表顺序（1-based）与现有 `retrieval_metrics` 一致 |
| **PE-3** 有证据未召回/仅错块 | 支持（需正证据标签） | `Q_pos 未命中率 = count(q∈Q_pos: 无 grade≥2 组 rank<=k)/count(Q_pos)`；`wrong_block_only_gold_doc_queries`、`document_hit_without_evidence_block` 计数/比例；文档级 recall/success 仅用现有 `evaluate_query` 结果作解释 | `Q_pos`（与 NE 的无证据分母严格分开） | `evaluate_query` by_k 字段 + 金标 spans |
| **DUP-1** 同一文档重复候选 | 支持（纯 trace） | 主口径候选加权 `Σ(R-U)/ΣR`（仅有效 `document_id`，覆盖单列）；逐 query 宏平均/最大值（样本不足抑制为 null）；重复数分布桶；同页重叠窗口 `overlap_candidates/C_ret`（同 query/doc/page 内 `block_ids` 有交集的候选数，定义明确） | 候选加权分母=有效候选总数（无缺字段时等于 `C_ret`）；宏平均分母=返回候选数>0 的 query 数；重叠率分母=`C_ret` | trace `document_id`、`page_number`、`block_ids`、`diversity_backfilled` 诊断 |
| **JOINT-1** 跨文档联合证据完整率 | 支持（需联合标签） | 组级 `Joint Complete@k = count(g∈G_joint: completion_rank(g)<=k)/count(G_joint)`，`completion_rank=max` 所有必需 span 首次命中排名；另报 partial（部分 span 命中）、missing（无 span 命中）、缺失 span 的文档/页/块定位、query 级全组完成计数、按 `relation_type` 分片计数 | `G_joint`（`joint_support=true` 且 grade≥2 的已复核正证据组） | `group_hit_rank` + `candidate_hits_span` + spans |
| **CIT-1** 候选定位回查失败 | 支持（纯 trace + 解析块缓存） | 失败候选数 / `C_ret`；状态拆分：grounded、failed（页或 block 不在缓存解析文档）、unverifiable（缺解析块缓存）、missing_locator_fields；同时给兼容现有 evaluator 的 `citation_grounding_rate` 宏平均与 pooled grounded/returned | 返回候选总数 `C_ret`；分母为 0 时 N/A | trace 候选定位 + `data/tmp/.../blocks/*.json`；兼容计算复用 `citation_grounding_rate` |
| **ISO-1** 跨项目候选数 | 支持（纯 trace + 文档项目映射） | 绝对计数 `Σ_q count(c∈topK(q): project(doc)≠project(q))`；辅助跨项目率；unmapped 文档/缺 query project 单列；任何 >0 标 P0 隔离事件，不因比例小降级 | 绝对数不依赖分母；辅助比例分母 `C_ret` | trace 候选 `document_id` + `documents.jsonl` 项目映射 |
| 支撑性诊断 | 支持（纯 trace 计数） | 零候选 query 数与列表、候选数分布、`returned=top_k` 数、`truncated_by_top_k` 总量/query 列表、过滤漏斗/回退/结构化/多样性/上下文扩展/去重计数、请求特征（token 数、strong_terms 空/缺失、allowed_material_types 直方图、policy 取值）、延迟 p50/p95、诊断 returned 与候选长度不一致列表 | 全部为计数/直方图；缺失字段单列，不补 0 | trace `diagnostics`、`latency_ms`；过滤字段集合对齐 `evaluate_retriever_helpers.diagnostics_summary` |
| 项目切片 | 支持 | 每个项目独立输出查询/标签状态计数与关键指标；1 项目仅计数、2 项目描述性、≥3 且每项目已复核 query≥30 才探索性；bootstrap 复用现有 `bootstrap_project_ci` 并附 `assessment` | 项目内各自分母；不跨项目排名 | 项目映射 + 标签状态 |
| 其他切片 | 轻量计数 | `by_category`、`by_mandatory`、`by_expected_material_type` 只报计数（多 expected material type 会重复归入各类型，不能相加当总数）；不在此处给比例结论 | 保持透明 | queries 字段 |

支持/不支持的追踪：

- 不支持 `CIT-2`（模型引用回查失败）：离线 trace 无结构化引用拒绝事件字段（proposed/accepted/rejected/duplicate/reason codes），也没有 `MatchRow.evidence`；禁止解析 `reasoning` 中文文本凑正式统计。
- 不支持已接受引用中的跨项目数：离线 trace 无 `MatchRow`/模型引用记录，只支持候选级 ISO-1。
- 不接收/不统计 4.4 复核记录 JSONL（`student_triaged`、`business_review`、`attribution_primary/secondary` 等）：本工具只使用数据集 queries/judgments 的 `adjudicated/draft/uncertain` 与 `pool_status`；正式归因需业务复核记录，报告中只汇总自动触发/信号提示。
- 不支持按解析质量类别切片（ParsedDocument warning join）；解析块缓存只用于 CIT-1 定位回查。
- 不做 `top_k=50` 宽候选重建、不重跑检索、不改排序/阈值/过滤/默认配置。
- 不落库/不读取生产数据库、不调用远程 Provider。任务 H 已将部分生产分析诊断写入 `retrieval_diagnostics`，但本离线报告器当前不读取该表；生产数据适配、权限/生命周期决策和业务复核记录接入仍是后续工作。

### 5. 过滤、分母隔离与统计展示规则

- **分母隔离**：NE 使用 `Q_noev`；PE 使用 `Q_pos` / `Q_dec` / `G_dec`；JOINT 使用 `G_joint`；DUP/CIT/ISO 使用候选数 `C_ret`；`judged_candidates` 只用于无关候选率。无证据误召回与有证据未召回/排名低分别使用不同分母，不混算；空分母显示 `N/A`。
- **小样本统一阈值（默认 30，可由 CLI 调整并写入 `policy`）**：任何指标分母 `< 30` 时只输出分子/分母计数、排名桶、分布和案例，`ratio=null` / `value=null`，`status=insufficient_sample`，Markdown 显示“仅计数”；`denominator>=30` 时输出 `status=observed`、`ratio`/`value` 与分子/分母，并明确“观察比例，仅描述本样本，不自动声称统计显著或可泛化”。pilot 额外加“仅回归演练，不作线上质量结论”。
- 每个比例/均值对象都带 `context`：`dataset_id`、`dataset_version`、`window_id`、`retrieval_config_hash`、`retrieval_policy_hash`、`top_k`、`min_score`、`label_source`/`label_sources`；覆盖率对象也带同一上下文，但状态为 `descriptive_coverage`，不当作质量比例结论。
- **项目数门槛**：
  - 1 个项目：`single_project_counts_only`，项目切片强制仅计数/案例（即使单项分母≥30 也不在项目切片给比例），bootstrap `not_computable_fewer_than_two_projects`（`n_boot=0`）；
  - 2 个项目：`two_projects_descriptive_only`，可并列展示逐项目计数与描述性比例（仍需单项分母≥30）；bootstrap 复用现有函数可算出 `n_boot>0`，但 `assessment.status=computable_but_not_reliable`、`reliability=not_reliable`，不把可计算性描述为可靠性/稳定推断；
  - ≥3 个项目：仅当每个项目已复核检索请求数 ≥ `min_reviewed_queries_per_project`（默认 30）时 `three_or_more_exploratory`，展示探索性项目比例与 `assessment.status=exploratory_auxiliary` 的 bootstrap 辅助结果，同时列逐项目数据和每项目已复核数；否则 `three_or_more_insufficient_project_samples`，项目切片仅计数，bootstrap 区间不作为探索性可靠结果展示；
  - bootstrap 目标沿用 `retrieval_metrics.bootstrap_project_ci` 现有 headline 指标（MRR/Recall/Decisive Recall/Success/nDCG），不含 NE/DUP/CIT/ISO；属于该函数的既有能力边界，不在报告里扩展其含义。
- **混合配置/窗口**：不跨配置合并比例；不同配置组分别计算并输出。窗口起止缺失时报告明确说明离线 trace 无逐请求时间戳。

### 6. 与现有 evaluator/metrics 的复算对照（pilot）

- 复用的稳定函数：`_common.load_json/load_jsonl/load_dataset helpers`、`retrieval_metrics.build_evidence_groups`、`candidate_hits_span`、`group_hit_rank`、`evaluate_query`、`aggregate_query_metrics`、`citation_grounding_rate`、`bootstrap_project_ci`、`evaluate_retriever_helpers.percentile`。
- pilot 对照：现有 `retrieval_pilot_v0_p2_06_scheme_a.json` 的 `aggregate.by_k["6"].decisive_recall=1.0`（7/7 决定性组命中）与报告 `PE-1` 组级 7/7 一致；`citation_grounding_rate=1.0` 与 `CIT-1` grounded 47/47 一致；`acceptance_checks.cross_project_candidate_count=0` 与 `ISO-1=0` 一致；`joint_support_complete=1.0` 与 `JOINT-1` 1/1 一致。
- 口径差异说明：现有 evaluator `no_evidence.query_count=8` 含 `category=submission` 的 `rq_tender001_r21`；监控按设计把 `submission` 单独排除，因此 `Q_noev=7`（`rq_tender001_r03/r04/r06/r07/r12/r13/r18_iso45001`），这是显式过滤规则而非数值不一致。现有 evaluator 的 `false_retrieval_rate` 是逐 query 宏平均，监控 `NE-2` 按设计使用候选级 `judged_grade0/judged_candidates`，两者分母不同，报告中均明确标注。

### 7. 隐私与只读约束

- 脚本只读本地 JSON/JSONL 与 `data/tmp` 解析块缓存，只写 `--output-dir` 下的 JSON/Markdown；不发起网络请求，不读写数据库，不调用远程 Provider，不改变检索策略/阈值/过滤/默认配置，不改变输入文件。
- JSON/Markdown 只保留内部 ID、页/块定位、分数/score_components/channel_hits、诊断计数、标签状态与触发信号；**不输出** query 原文、requirement_name/text、source_text、候选 passage、judgment quote/spans 原文或 matched_terms 字符串。案例候选列表经过白名单字段清洗。

### 8. 定向测试

```bash
cd backend
/home/blue/anaconda3/envs/tendermind/bin/python -m pytest \
  tests/evaluation/test_retrieval_monitoring.py -q
```

覆盖：pilot 离线报告与现有 evaluator 数值对照、不泄露原文/quote、分母分离与标签状态（pending/draft/uncertain/conflict/不完整无证据池/缺字段/orphan）、零分母 N/A、缺候选字段与缺 trace 配置字段、29 vs 30 小样本阈值、1/2/3 项目门槛与 bootstrap 评估语义、≥3 项目样本不足降级、混合配置不合并、CLI 只读写出且输入文件 hash 不变、重复 trace query_id 显式报错。
