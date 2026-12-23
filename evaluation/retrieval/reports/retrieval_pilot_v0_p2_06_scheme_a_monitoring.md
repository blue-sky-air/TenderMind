# P2 检索质量窗口报告：pilot_v0_scheme_a_all

- 数据来源：**pilot（单项目合成/自动金标）**（`pilot`）
- 数据集与版本：`retrieval_pilot_v0`；version=`retrieval_pilot_v0:schema=1.0.0:revision=25a59953965214f9e769f8139e0855ceaa8df26e`；status=`pilot`；label_provenance=`synthetic_generator`
- 窗口：`pilot_v0_scheme_a_all`；start=`None`；end=`None`；未提供窗口起止时间；离线 trace 无逐请求时间戳，仅使用窗口 ID 标识本次离线切片。
- 代码版本/提交：`25a59953965214f9e769f8139e0855ceaa8df26e`；报告生成时间：`2026-12-23T08:07:24.414424+00:00`；负责人：`P2 offline monitoring`
- 标签来源：`synthetic_generator`；manifest label_provenance=`synthetic_generator`
> **重要边界**：pilot/合成自动金标：只作脚本/字段回归演练，不代表线上发生率、真实检索质量或历史基线。
> 统计展示规则：具体指标已复核分母 < 30 时只报计数/排名桶/案例，不作比例或显著性结论；达到门槛也只报告观察比例，不自动声称统计显著或可泛化。
> 脱敏：输出只含内部 ID、页/块定位、分数与计数，不含 query 原文、候选原文、quote 或敏感信息；仅本地 P2 内部只读使用。

## 0. 配置与纳入/排除

- config_version=`scheme_a_v1`；retrieval_config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；retrieval_policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；implementation_sha256=`d0047b7da780d213f409b611fa76edd683106ba6d97423863d367b371c4887e6`
- retriever_name=`bm25_scheme_a`；top_k=`6`；min_score=`0.05`；facts_summary=`disabled_for_deterministic_offline_baseline`；missing_fields=`[]`

## 1. 数据集与复核覆盖（全局）

- 数据集 query 总数：15；非 submission 且含 trace：14；submission 排除：1；缺失 trace：0（-）；orphan trace rows：0（-）
- 配置分组数：1；混合配置=False；aggregate_merged_across_configs=False
- 标签来源：judgments=`{"synthetic_generator": 135}`，pool queries=`{"synthetic_generator": 7}`；合格 judgments=135；orphan=0
- query 标签状态计数：`{"confirmed_no_evidence": 7, "confirmed_positive_evidence": 7, "excluded_submission": 1}`
- judgment_status 计数：`{"adjudicated": 135}`；排除原因：`{}`
- 缺失字段：queries=`{}`，judgments=`{}`
- 未知取值：pool_status=`[]`，judgment_status=`[]`，label_source=`[]`

输入文件（只读）：

| 角色 | 路径 | 存在 | sha256 |
|---|---|---|---|
| manifest | `evaluation/retrieval/datasets/retrieval_pilot_v0/manifest.json` | True | `278b4c7b85ffdd7ac45aef702b1d3a00c245a35304a150caa080efa670e1d178` |
| queries | `evaluation/retrieval/datasets/retrieval_pilot_v0/queries.jsonl` | True | `3e1b966c48340032188d374f6ff30e14dcb69b882c9f7f78751a05c8c62c8a1f` |
| documents | `evaluation/retrieval/datasets/retrieval_pilot_v0/documents.jsonl` | True | `e91211a208d9bd8224ad2886cd9952726f4ffe4feeffcec74033197a9ace383c` |
| judgments | `evaluation/retrieval/datasets/retrieval_pilot_v0/judgments.jsonl` | True | `3121278677f73b8db65638f9411cbe60489c306d04fcd91edf5b1a6760d4edc6` |
| trace | `evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl` | True | `e2921a9d6763383cddf01cd52ec25e37ec660f98a14c3d4d8d02901a36a3c925` |
| report_config | `evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a.json` | True | `4d1094d2a62b86239d66ead4b31232ae3e081c5c0f0c247f91d6d04f13f93cb5` |

过滤/口径规则：

- `confirmed_no_evidence`：pool_status=no_relevant_evidence_in_pool 且材料池/冻结时间/复核人字段齐全且无 qualified positive group
- `confirmed_positive_evidence`：至少一个 adjudicated、label_source 受控、spans 合法的 grade>=2 证据组
- `excluded_from_formal_denominator`：submission、missing_trace、pending_review、draft、uncertain、invalid/missing fields、label_conflict、unknown pool status
- 策略参数：min_reviewed_denominator=30；min_projects_for_project_ratios=3；min_reviewed_queries_per_project=30；label_coverage_threshold=0.6

## 配置组 0：`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`

- 检索器/配置版本：`bm25_scheme_a` / `scheme_a_v1`
- retrieval_config_hash：`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；retrieval_policy_hash：`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；implementation_sha256：`d0047b7da780d213f409b611fa76edd683106ba6d97423863d367b371c4887e6`
- top_k：`6`；min_score：`0.05`；facts_summary：`disabled_for_deterministic_offline_baseline`
- 配置字段来源：`{"retriever_name": "trace", "config_version": "trace", "retrieval_config_hash": "trace", "retrieval_policy_hash": "trace", "implementation_sha256": "report_config", "top_k": "trace", "min_score": "trace", "facts_summary": "report_config"}`；缺失字段：`[]`；与 --report 配置匹配：`True`

### 1. 数据量与复核覆盖

- 检索请求（非 submission，含 trace）：14；submission 排除：1（rq_tender001_r21）
- 缺失候选字段的 query：0（-）
- query 标签状态计数：`confirmed_no_evidence`=7；`confirmed_positive_evidence`=7
- 正式分母：Q_noev=7；Q_pos=7；Q_dec=6；G_dec=7；G_joint=1；候选数 C_ret=47
- 标签覆盖率：query `14/14`（1.0，阈值 0.6，足够=True）；候选 `15/47`（0.319149）

| 分类 | 返回≥1 候选 | 0 候选 | 说明 |
|---|---:|---:|---|
| 已确认无相关证据（Q_noev） | 1 | 6 | A 类误召回 vs B 类空结果，分开计数 |
| 已确认有正证据（Q_pos） | 7 | 0 | C 类进入 Top-K vs D 类漏召回 |
| 未复核/其他 | 0 | 0 | 待审，仅计数/案例 |

### 2. 核心指标

#### 2.1 无证据 query：NE-1 / NE-2

- **NE-1 无证据候选返回比例（query 级）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`1/7`（已确认无证据检索请求 Q_noev（已排除 submission/未复核/缺 trace/冲突标签））
  - 展示：仅计数 `1/7`（denominator_below_30；不作比例/均值结论）
  - A 类（返回≥1 候选）：1；B 类（0 候选）：6；返回候选 query IDs：rq_tender001_r07

NE-2 无证据候选数与候选分布：

- **NE-2-average 无证据 query 平均候选数**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`6/7`（已确认无证据检索请求 Q_noev）
  - 展示：仅计数 `6/7`（denominator_below_30；不作比例/均值结论）

无证据 query 候选数分布（0/1/2–5/≥6）：

| 候选数桶 | 计数 | query IDs |
|---|---:|---|
| 0 | 6 | rq_tender001_r03, rq_tender001_r04, rq_tender001_r06, rq_tender001_r12, rq_tender001_r13, rq_tender001_r18_iso45001 |
| 1 | 0 | - |
| 2-5 | 0 | - |
| >=6 | 1 | rq_tender001_r07 |

- **NE-2-unrelated-rate 无证据 query 无关候选率（候选级）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`6/6`（无证据 query 中已裁决的候选数 judged_candidates（非 Q_noev，非所有候选））
  - 展示：仅计数 `6/6`（denominator_below_30；不作比例/均值结论）
  - judged coverage：`6/6`（1.0）；judged_false=6，judged_candidates=6，无证据返回总数=6

#### 2.2 正证据：PE-1 / PE-2 / PE-3

- **PE-1-group 决定性证据组 Top-K 命中率（组级 Decisive Recall@k）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`7/7`（已复核决定性证据组 G_dec（grade=3））
  - 展示：仅计数 `7/7`（denominator_below_30；不作比例/均值结论）
  - 组级命中：7/7

- **PE-1-query 决定性证据 query Top-K 命中率（query 级）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`6/6`（含决定性组的已复核 query Q_dec）
  - 展示：仅计数 `6/6`（denominator_below_30；不作比例/均值结论）
  - query 级命中：6/6

PE-2 排名桶（query 级 min rank(g)）：

| 排名桶 | 计数 | query IDs |
|---|---:|---|
| 1 | 3 | rq_tender001_r11, rq_tender001_r18_iso9001, rq_tender001_r18_iso27001 |
| 2-3 | 2 | rq_tender001_r01, rq_tender001_r17 |
| 4-6 | 1 | rq_tender001_cross_subject |
| >k_or_missed | 0 | - |

PE-2 排名桶（组级决定性组）：

| 排名桶 | 计数 | query IDs |
|---|---:|---|
| 1 | 3 | rq_tender001_r11, rq_tender001_r18_iso9001, rq_tender001_r18_iso27001 |
| 2-3 | 2 | rq_tender001_r01, rq_tender001_r17 |
| 4-6 | 2 | rq_tender001_r17, rq_tender001_cross_subject |
| >k_or_missed | 0 | - |

- **PE-2-top1 决定性证据 Top-1 命中率**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`3/6`（含决定性组的已复核 query Q_dec（min rank(g)=1））
  - 展示：仅计数 `3/6`（denominator_below_30；不作比例/均值结论）
  - 低排名 query 数（rank 2..k）：3（rq_tender001_cross_subject, rq_tender001_r01, rq_tender001_r17）；近阈值 rank=k query：1（rq_tender001_cross_subject）
  - 中位排名：value=`None`（分母 Q_dec=6，命中 query=6，状态=insufficient_sample）

- **PE-3-missed 有证据未进入 Top-K 比例（Q_pos 未命中率）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`0/7`（已确认有正证据 query Q_pos（与无证据分母严格分开））
  - 展示：仅计数 `0/7`（denominator_below_30；不作比例/均值结论）
  - 未命中 query：-

- **PE-3-wrong-block 仅错块金标文档 query 比例**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`0/7`（已确认有正证据 query Q_pos）
  - 展示：仅计数 `0/7`（denominator_below_30；不作比例/均值结论）
  - 仅错块 query：-

- **PE-3-doc-hit-no-block 文档命中但证据块未命中 query 比例**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`0/7`（已确认有正证据 query Q_pos）
  - 展示：仅计数 `0/7`（denominator_below_30；不作比例/均值结论）
  - 文档命中但证据块未命中 query：-
  - 文档级解释（文档级 Recall/Success 仅作解释，不作为证据块命中成功口径。）：document_recall=1.0，document_success=1.0，evidence_recall=1.0

#### 2.3 重复候选 DUP-1

- **DUP-1 同一文档重复候选占比（候选加权）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`not_required_trace_only`
  - 分子/分母：`31/47`（返回候选总数 ΣR（仅含有效 document_id；本样本有效候选分母与 C_ret 的差异见 coverage））
  - 展示：`31/47 = 0.659574 (65.96%)`；pilot/合成数据仅用于脚本回归与字段演练，本数值不是线上发生率或真实质量结论；观察比例，仅描述本样本，不自动声称统计显著或可泛化。
  - 覆盖率：`47/47`（1.0；document_id 字段覆盖）
  - 逐 query 宏平均：value=`None`（query_count=8，状态=insufficient_sample）；最大值 query_id=`rq_tender001_r01`，value=`None`
  - 逐 query 重复候选数分布（0/1/2–5/≥6）：`0`=0；`1`=0；`2-5`=8；`>=6`=0
- **DUP-1-overlap-window 同页重叠 block 窗口候选占比**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`not_required_trace_only`
  - 分子/分母：`20/47`（返回候选总数 C_ret（同一 query/document/page 内 block_ids 与其他候选有交集的候选数））
  - 展示：`20/47 = 0.425532 (42.55%)`；pilot/合成数据仅用于脚本回归与字段演练，本数值不是线上发生率或真实质量结论；观察比例，仅描述本样本，不自动声称统计显著或可泛化。
  - 覆盖率：`47/47`（1.0；候选含可用 block_ids 覆盖率）

#### 2.4 联合证据 JOINT-1

- **JOINT-1 跨文档联合证据完整率（组级 Joint Complete@k）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`synthetic_generator`
  - 分子/分母：`1/1`（已复核联合正证据组 G_joint（joint_support=true, grade>=2））
  - 展示：仅计数 `1/1`（denominator_below_30；不作比例/均值结论）
  - 完整=1；部分=0（-）；缺失=0（-）；query 级全组完整=1
  - relation_type=`cross_document_conflict`：total=1，complete=1，partial=0，missing=0

#### 2.5 引用回查 CIT-1 / CIT-2

- **CIT-1 候选定位回查失败率**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`not_required_trace_only`
  - 分子/分母：`0/47`（返回候选总数 C_ret（失败候选数/C_ret；分母为 0 时 N/A））
  - 展示：`0/47 = 0.0 (0.00%)`；pilot/合成数据仅用于脚本回归与字段演练，本数值不是线上发生率或真实质量结论；观察比例，仅描述本样本，不自动声称统计显著或可泛化。
  - 覆盖率：`47/47`（1.0；可判定定位（grounded+failed）/C_ret；unverifiable/missing_locator 单列）
  - 绝对失败数=0；grounded=47；unverifiable（缺解析块缓存）=0；缺定位字段=0
  - 兼容现有 evaluator citation_grounding_rate（逐 query 宏平均）：`1.0`；pooled grounded/returned=`47/47`
  - 解析文档缓存覆盖率：8/8；缺失文档：-
- **CIT-2 模型引用回查失败**：不支持（当前离线 trace 无结构化引用拒绝事件字段，见未支持指标）。

#### 2.6 跨项目候选 ISO-1

- **ISO-1 跨项目候选数（0 容忍）**：`0`（事件状态：`ok_zero_violations`）；unmapped 候选=0；缺 query project=0；可判定项目归属覆盖=47/47
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`not_required_trace_only`
- **ISO-1-rate 跨项目候选率（辅助）**
  - 上下文：dataset=`retrieval_pilot_v0`；window=`pilot_v0_scheme_a_all`；config_hash=`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`；policy_hash=`89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c`；label_source=`not_required_trace_only`
  - 分子/分母：`0/47`（返回候选总数 C_ret（辅助比例；绝对计数优先））
  - 展示：`0/47 = 0.0 (0.00%)`；pilot/合成数据仅用于脚本回归与字段演练，本数值不是线上发生率或真实质量结论；观察比例，仅描述本样本，不自动声称统计显著或可泛化。
- 已接受引用中的跨项目数：不支持（离线 trace 无 MatchRow/引用记录）。

#### 2.7 支撑性诊断（计数）

- 平均/零候选：C_ret=47；0 候选 query=6（rq_tender001_r03, rq_tender001_r04, rq_tender001_r06, rq_tender001_r12, rq_tender001_r13, rq_tender001_r18_iso45001）
- 候选数分布（0/1/2–5/≥6）：`0`=6；`1`=0；`2-5`=1；`>=6`=7
- returned=top_k query 数=7；truncated_by_top_k>0 query 数=3（rq_tender001_cross_subject, rq_tender001_r07, rq_tender001_r17）
- 延迟 ms：p50=1.206，p95=5.006，缺失=0；request features=strong_terms 空=1，缺失=0

过滤漏斗与策略触发量（缺失字段不静默补 0）：

| 诊断字段 | 合计 | 有值 query 数 | 缺失 query 数 | 说明 |
|---|---:|---:|---:|---|
| total_blocks | 4018 | 14 | 0 |  |
| excluded_project | 0 | 14 | 0 |  |
| excluded_material_type | 2924 | 14 | 0 |  |
| excluded_strong_term_document | 336 | 14 | 0 |  |
| eligible_blocks | 758 | 14 | 0 |  |
| excluded_below_min_score | 0 | 14 | 0 |  |
| excluded_no_matched_terms | 661 | 14 | 0 |  |
| excluded_strong_term_block | 0 | 14 | 0 |  |
| truncated_by_top_k | 39 | 14 | 0 |  |
| returned | 47 | 14 | 0 |  |
| strong_term_fallback_candidates | 0 | 14 | 0 |  |
| material_type_fallback_candidates | 0 | 14 | 0 |  |
| structured_boosted_candidates | 53 | 14 | 0 |  |
| diversity_suppressed | 30 | 14 | 0 |  |
| diversity_backfilled | 19 | 14 | 0 |  |
| context_expanded_candidates | 47 | 14 | 0 |  |
| deduplicated_candidates | 0 | 14 | 0 |  |

- allowed_material_types 直方图：`{"business_license": 1, "business_license,certification,credit_record,financial_document,other,personnel_certificate,project_experience,qualification_certificate,tax_social_security,technical_document": 2, "certification,qualification_certificate": 4, "credit_record,tax_social_security": 1, "financial_document": 1, "personnel_certificate,technical_document": 1, "project_experience": 1, "tax_social_security": 2, "technical_document": 1}`
- policy/request 取值：`{"config_version": {"scheme_a_v1": 14}, "strong_term_policy": {"soft_coverage": 14}, "material_type_policy": {"soft_fallback": 14}, "diversity_policy": {"document_block_type": 14}, "expand_adjacent_blocks": {"1": 14}, "top_k": {"6": 14}, "min_score": {"0.05": 14}}`

#### 2.8 未支持指标

| 指标 | 状态 | 原因 |
|---|---|---|
| CIT-2 模型引用回查失败（proposed/rejected/reason codes） | `unsupported_missing_fields` | 离线 trace 只有占位字段 evidence_group_id/filter_trace，不含结构化引用拒绝事件（proposed/accepted/rejected/duplicate_ignored 与原因码），也没有 MatchRow 引用；不能从 reasoning 中文文本解析出正式口径。 |
| ISO-1-accepted-citations 已接受引用中的跨项目数 | `unsupported_missing_fields` | 离线 trace 不包含 MatchRow.evidence 或模型引用记录；只支持候选级跨项目检查。 |
| REVIEW-STATE 学生初筛/业务复核状态流转与归因 | `unsupported_missing_fields` | 本版本只读取数据集 queries/judgments 中的 adjudicated/draft/uncertain 与 pool_status，不接受复核记录 JSONL；student_triaged、pending_business_review 等状态与业务归因码不可统计。 |
| PARSE-QUALITY-SLICE 按解析质量类别切片 | `unsupported_not_implemented` | 解析块缓存只用于候选定位回查 CIT-1；未按 ParsedDocument warning 派生解析质量类别切片。 |
| WIDE-TOP-K-REPLAY top_k=50 离线宽候选重建与近阈值比较 | `unsupported_out_of_scope` | 本工具只读现有 trace，不重跑检索、不改变 top_k 或任何排序/过滤配置。 |

### 3. 归因分布

- 正式业务归因需复核记录 `attribution_primary/secondary`；当前未提供复核记录，以下仅汇总自动触发/信号计数，不替代业务归因。
- 触发项计数：`DECISIVE_LOW_RANK`=3；`DECISIVE_NEAR_THRESHOLD`=1；`NO_EVIDENCE_RETURNED`=1；`TRUNCATED_BY_TOP_K`=3
- 诊断信号提示计数：`POOL_TRUNCATION`=3；`RANKING_LOW`=3；`STRONG_TERM_LEXICAL_MISS`=1

### 4. 分片

#### 4.1 项目切片

- 项目数：1；项目门槛状态：`single_project_counts_only`；项目比例范围：`counts_only`；每项目已复核 query 数：`{"proj_tender_001": 14}`
- 规则：只有 1 个项目：只报项目内计数/案例，不作跨项目比较；bootstrap 少于 2 项目不可计算。

| 项目 | query | Q_noev | Q_pos | 候选 | 0 候选 | NE-1 返回 | PE-3 未命中 | DUP-1 计数/分母 | CIT-1 失败/分母 | ISO-1 跨项目 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| proj_tender_001 | 14 | 7 | 7 | 47 | 6 | 1/7 | 0/7 | 31/47 | 0/47 | 0 |

- 项目 `proj_tender_001` 逐项指标展示：
  - NE-1 `1`/`7` 状态=`suppressed` 展示=`仅计数 1/7`
  - PE-3 `0`/`7` 状态=`suppressed` 展示=`仅计数 0/7`
  - DUP-1 `31`/`47` 状态=`suppressed` 展示=`仅计数 31/47`
  - CIT-1 `0`/`47` 状态=`suppressed` 展示=`仅计数 0/47`
  - ISO-1 跨项目候选数=`0`（绝对数；ok_zero_violations）

#### 4.2 其他切片（轻量计数）

- `by_category`：
  - `business`：queries=1，Q_noev=1，Q_pos=0，C_ret=6，NE-1 返回=1，PE-1 决定性组命中=0/0，PE-3 未命中=0
  - `qualification`：queries=6，Q_noev=3，Q_pos=3，C_ret=18，NE-1 返回=0，PE-1 决定性组命中=2/2，PE-3 未命中=0
  - `scoring`：queries=4，Q_noev=1，Q_pos=3，C_ret=17，NE-1 返回=0，PE-1 决定性组命中=4/4，PE-3 未命中=0
  - `technical`：queries=3，Q_noev=2，Q_pos=1，C_ret=6，NE-1 返回=0，PE-1 决定性组命中=1/1，PE-3 未命中=0
- `by_mandatory`：
  - `mandatory`：queries=8，Q_noev=5，Q_pos=3，C_ret=24，NE-1 返回=1，PE-1 决定性组命中=2/2，PE-3 未命中=0
  - `non_mandatory`：queries=6，Q_noev=2，Q_pos=4，C_ret=23，NE-1 返回=0，PE-1 决定性组命中=5/5，PE-3 未命中=0
- `by_expected_material_type`：
  - `business_license`：queries=2，Q_noev=0，Q_pos=2，C_ret=12，NE-1 返回=0，PE-1 决定性组命中=2/2，PE-3 未命中=0
  - `certification`：queries=5，Q_noev=2，Q_pos=3，C_ret=17，NE-1 返回=0，PE-1 决定性组命中=3/3，PE-3 未命中=0
  - `credit_record`：queries=2，Q_noev=1，Q_pos=1，C_ret=6，NE-1 返回=0，PE-1 决定性组命中=1/1，PE-3 未命中=0
  - `financial_document`：queries=2，Q_noev=0，Q_pos=2，C_ret=12，NE-1 返回=0，PE-1 决定性组命中=1/1，PE-3 未命中=0
  - `other`：queries=2，Q_noev=1，Q_pos=1，C_ret=12，NE-1 返回=1，PE-1 决定性组命中=1/1，PE-3 未命中=0
  - `personnel_certificate`：queries=1，Q_noev=0，Q_pos=1，C_ret=6，NE-1 返回=0，PE-1 决定性组命中=1/1，PE-3 未命中=0
  - `project_experience`：queries=2，Q_noev=0，Q_pos=2，C_ret=12，NE-1 返回=0，PE-1 决定性组命中=3/3，PE-3 未命中=0
  - `qualification_certificate`：queries=4，Q_noev=1，Q_pos=3，C_ret=17，NE-1 返回=0，PE-1 决定性组命中=3/3，PE-3 未命中=0
  - `tax_social_security`：queries=3，Q_noev=2，Q_pos=1，C_ret=6，NE-1 返回=0，PE-1 决定性组命中=1/1，PE-3 未命中=0
  - `technical_document`：queries=4，Q_noev=2，Q_pos=2，C_ret=12，NE-1 返回=0，PE-1 决定性组命中=2/2，PE-3 未命中=0
- 按解析质量类别切片：未支持（见未支持指标）。

#### 4.3 项目级 Bootstrap 辅助结果

- 状态=`not_computable_fewer_than_two_projects`；可靠性=`not_applicable`；exploratory_only=`False`；n_projects=1；n_boot=0
- 说明：项目数<2：bootstrap 不可计算，不能给出项目级区间。
- 不展示可供推断的区间（不可计算/样本不足/非探索性门槛）。

### 5. 高影响案例清单（不含原文）

| case_id | 优先级 | 触发项 | 项目 | query_status | 返回数 | 候选定位/排名摘要 | 归因 | 下一步 |
|---|---|---|---|---|---:|---|---|---|
| pilot_v0_scheme_a_all:624b123e3d5d:rq_tender001_cross_subject | P1 | DECISIVE_LOW_RANK, DECISIVE_NEAR_THRESHOLD, TRUNCATED_BY_TOP_K | proj_tender_001 | confirmed_positive_evidence | 6 | #1:syn_001@p1[block_0001_0011,block_0001_0012,block_0001_0013] ; #2:syn_006@p1[block_0001_0001,block_0001_0002,block_0001_0003] ; #3:syn_006@p1[block_0001_0029,block_0001_0030] ; #4:syn_004@p1[block_0001_0000,block_0001_0001,block_0001_0002] | 待业务复核（信号：POOL_TRUNCATION, RANKING_LOW） | 按复核流程人工确认；本报告不自动修改检索配置。 |
| pilot_v0_scheme_a_all:624b123e3d5d:rq_tender001_r01 | P1 | DECISIVE_LOW_RANK | proj_tender_001 | confirmed_positive_evidence | 6 | #1:syn_001@p1[block_0001_0011,block_0001_0012,block_0001_0013] ; #2:syn_001@p1[block_0001_0027,block_0001_0028] ; #3:syn_001@p1[block_0001_0000,block_0001_0001,block_0001_0002] ; #4:syn_001@p1[block_0001_0026,block_0001_0027,block_0001_0028] | 待业务复核（信号：RANKING_LOW） | 按复核流程人工确认；本报告不自动修改检索配置。 |
| pilot_v0_scheme_a_all:624b123e3d5d:rq_tender001_r07 | P1 | NO_EVIDENCE_RETURNED, TRUNCATED_BY_TOP_K | proj_tender_001 | confirmed_no_evidence | 6 | #1:syn_009@p1[block_0001_0007,block_0001_0008,block_0001_0009] ; #2:syn_005@p1[block_0001_0001,block_0001_0002,block_0001_0003] ; #3:syn_004@p1[block_0001_0001,block_0001_0002,block_0001_0003] ; #4:syn_004@p1[block_0001_0029,block_0001_0030] | 待业务复核（信号：POOL_TRUNCATION, STRONG_TERM_LEXICAL_MISS） | 按复核流程人工确认；本报告不自动修改检索配置。 |
| pilot_v0_scheme_a_all:624b123e3d5d:rq_tender001_r17 | P1 | DECISIVE_LOW_RANK, TRUNCATED_BY_TOP_K | proj_tender_001 | confirmed_positive_evidence | 6 | #1:syn_004@p1[block_0001_0010,block_0001_0011,block_0001_0012] ; #2:syn_005@p1[block_0001_0009,block_0001_0010,block_0001_0011] ; #3:syn_005@p1[block_0001_0029,block_0001_0030] ; #4:syn_004@p1[block_0001_0029,block_0001_0030] | 待业务复核（信号：POOL_TRUNCATION, RANKING_LOW） | 按复核流程人工确认；本报告不自动修改检索配置。 |

### 6. 结论边界与后续动作

- quality_conclusion_allowed=`False`：本报告不自动修改排序/阈值/过滤/默认配置，也不发起网络请求或访问数据库。
- 样本不足指标（分母<阈值）只保留计数、排名桶和案例；达到阈值也只展示观察比例，不自动声称显著或可泛化。
- 待补字段/待复核：CIT-2 结构化引用拒绝事件、已接受引用跨项目核对、复核状态与业务归因记录、解析质量切片。
- 项目/材料类型/解析质量等小样本切片仅作计数与案例，不跨切片排名。

### 7. 数据质量与输入

- trace 缺失字段计数：`{}`
- 候选字段问题计数：`{}`
- trace 缺失 query（数据集内无 trace）：-；orphan trace rows：-
- 解析块缓存：exists=True，已加载=10，缺失=-，加载错误=[]

## 已知限制与后续

- 当前数据来自 pilot/合成自动金标：仅验证脚本、字段与回归案例，不能生成线上发生率或真实质量结论。
- 不调用远程 Provider、不读取/写入生产数据库、不落库生产 trace、不改变检索排序/阈值/过滤/默认配置。
- 聚合输出只包含内部 ID、页/块定位、分数与计数；不输出 query 原文、候选 passage、quote 或敏感信息。
- CIT-2、已接受引用跨项目、复核状态流转与业务归因当前离线 trace/数据集字段不支持，单列在 unsupported_metrics。
- 项目级 bootstrap 复用的是 retrieval_metrics.bootstrap_project_ci 的现有 headline 指标目标（MRR/recall/ndcg 等），不含 NE/DUP 等全部监控指标；2 项目仅为程序可计算，不是稳定推断。

> 再次声明：pilot/合成自动金标仅作脚本与回归案例演练，不能生成线上发生率或真实质量结论。
