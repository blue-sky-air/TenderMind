# P2 轻依赖检索改进与实验报告

- 状态：已完成 P2 首轮实现与 `retrieval_pilot_v0` 回归
- 依据：`docs/PRODUCTION_IMPROVEMENT_PLAN.md`（P2）、`docs/retrieval/EVALUATION.md`（P0.4/P2）
- 数据集：`evaluation/retrieval/datasets/retrieval_pilot_v0`（1 个项目、15 条 query、9 份合成材料、135 条自动金标；`label_provenance=synthetic_generator`）
- 重要限制：以下均为合成受控 pilot 上的相对变化，不是生产/真实材料 Recall 结论，也不代表跨项目泛化。

## 1. 根因结论（P0-R1 对照）

完整逐案例 trace 复核见 [`evaluation/retrieval/reports/p0_r1_root_cause_review.md`](../../evaluation/retrieval/reports/p0_r1_root_cause_review.md)。P2 实验以其中的根因为输入，并再次用基线 trace 验证：

| Query | 基线现象 | 根因 | 对应实验/修复 |
|---|---|---|---|
| `rq_tender001_r17` 业绩评分 | `syn_004` 事实块排第 7，被 top-6 截断；3 份金标文档均进入 eligible | **排序近阈值截断 + block 粒度占位**：说明/页眉块与事实块争抢 top-k，长表格事实块 BM25 长度归一吃亏；强词/材料类型过滤未误伤金标 | 候选多样性（按 `(document, block_type)`）让 table 事实块进入候选；相邻 block 扩展补充上下文 |
| `rq_tender001_cross_subject` 主体一致性 | 联合证据组 `eg_cross_subject_conflict` 0 命中；`syn_001`/`syn_006` 的事实块排第 15/14 | **排序为主 + 单 block 粒度**：top-6 被说明/页眉 text block 占满，两个 table 事实块排在后面；过滤未误伤 | 多样性保留每份材料的 text 与 table 各一个候选；扩展同页相邻 block；结构化字段/数字通道小幅加分 |
| `rq_tender001_r07` 交货/完工时间 | 无证据 query 返回 6 个候选，judged_false=6 | **过滤规则缺失 + 排序/阈值过松**：无强词、无材料类型规则命中时回退全量材料；泛词“合同/包一/包二”即可通过 `min_score=0.05`（BM25Plus 基线分被常量抬高） | P2 未引入激进阈值；作为**保留失败案例**记录，见第 5 节 |
| `rq_tender001_r01/r02` | 首个相关候选 rank=2/5（文档已命中但先返回错误块） | 排序位置偏低 / 证据块未被优先选中 | 上下文扩展 + 多样性：`r02` 首个相关候选提升到 rank=1，`r01` 仍 rank=2（保留失败案例） |
| `rq_tender001_r12/r13/r18_iso45001/r21` | 无证据 query 返回 0 候选 | 强词硬门槛或材料类型硬过滤生效，未产生误召回 | 实验 1/2 证明**直接软化**会引入误召回；方案 A 采用带锚点/覆盖率的受控软化，pilot 上保持 0 候选 |

结论：**pilot 的正证据漏召回主因是排序/候选粒度，而不是强词或材料类型硬过滤误伤**。硬过滤的直接全量软化在 pilot 上带来 FPR 和无证据误召回上升、正例 Recall 没有提升，因此方案 A 保留受控回退而不是无条件放开。

## 2. 逐项实验（每次只改变一个主要因素）

所有实验使用相同数据集、相同 `top_k=6`、相同 `min_score=0.05`、相同评测器与相同自动金标；配置 hash 由 `retrieval_config_hash`（含策略字段 + 实现文件 SHA-256）和 `retrieval_policy_hash`（仅策略字段 SHA-256）共同记录在每份报告与 trace 中。

| # | 实验 | retriever | 配置 hash (`retrieval_config_hash`) | Evidence Recall@6 | decisive Recall@6 | Success@6 | MRR | nDCG@6 | FPR@6 | 无证据均候选数 | 错误案例数 | 结论 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | 基线复现 | `bm25_baseline` | `d135fb879b448de82d1d5835e7253b8b6dd5a9b4a8dc6c64c006491f3efd8444` | 0.809524 | 0.75 | 0.857143 | 0.557143 | 0.619375 | 0.142857 | 0.75 | 6 | 指标与旧基线一致；旧报告 hash `e349...` 因实现文件/config 字段变化而变为新 hash |
| 1 | 软化强词（`strong_term_policy=soft`，完全去掉文档门槛） | `bm25_soft_strong` | `e17472a101bd3dd725f0757e3a141bcc4b257fc68acbbca1dd4b2c5cd9a1d80e` | 0.809524 | **0.833333** | 0.857143 | 0.557143 | 0.62801 | **0.560606** | **3.375** | 10 | 正例 Recall 不变；`r12/r13/iso45001/r21` 新增无证据误召回，FPR 大增。**拒绝全量软化**；仅保留 `soft_coverage` 受控回退（见方案 A） |
| 2 | 软化材料类型（`material_type_policy=soft_prior`，全部类型参与、仅做先验加权） | `bm25_soft_material_type` | `c753dbae52c5047c403493d4ecc3825e07f277e80b8f5cf0586542453a797358` | 0.809524 | 0.75 | 0.857143 | 0.557143 | 0.619375 | **0.333333** | **2.25** | 8 | 正例 Recall 不变；`r03/r04` 新增无证据误召回，FPR 上升。**拒绝无约束先验**；方案 A 用 `soft_fallback`（仅主类型不足且命中 topic 锚点时回退） |
| 3 | 扩展相邻 block（同页 radius=1） | `bm25_context_expand` | `5f179c17253a6fdaa4619db396b667276460b6a49436095d90513284ee7bab82` | 0.809524 | 0.75 | 0.857143 | **0.671429** | **0.706967** | 0.142857 | 0.75 | 5 | `r02` 首个相关排名 5→1，`r01` 近邻命中改善；未单独修复 r17/cross 的 table 块排名。**保留** |
| 4 | 候选多样性（`document_block_type`，每组 1 个，允许 backfill） | `bm25_diversity` | `8ac3b5826cade855d9573cef740444406a44ba531a5e73550cfcf267ff7d0a5e` | **1.0** | **1.0** | **1.0** | 0.642857 | 0.725472 | **0.125** | 0.75 | 5 | 修复 r17 与 cross_subject 的 block 漏召回；joint complete 0→1.0；仅错块金标文档 2→0。**核心修复** |
| 5 | 结构化匹配（数字/字段短语 + table 字段线性加分） | `bm25_structured` | `568b653d58e3b425424c35d370c927864f5d1196c04ba97494939af43b9fc37b` | 0.809524 | 0.75 | 0.857143 | 0.564286 | 0.625635 | 0.142857 | 0.75 | 6 | `r02` 首个相关排名 5→4，MRR/nDCG 小幅提升；**保留小权重** |
| 6 | 方案 A 组合（受控强词软化 + 受控类型回退 + 相邻上下文 + 多样性 + 结构化） | `bm25_scheme_a` | `624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5` | **1.0** | **1.0** | **1.0** | **0.714286** | **0.7884** | 0.125 | 0.75 | 4 | **采用为 P2 方案 A 默认配置**；证据块 Recall/Success 达到 pilot 上限，仅错块金标文档 0；无额外无证据误召回 |

补充指标（方案 A vs 基线）：

- `Evidence Recall@1/3/5/6`：基线 `0.428571 / 0.571429 / 0.761905 / 0.809524` → 方案 A `0.571429 / 0.761905 / 0.857143 / 1.0`。
- `Joint Complete@6`：基线 `0.0` → 方案 A `1.0`（`cross_subject` 双文档联合证据完成）。
- `wrong_block_only_gold_document_queries`：基线 `2` → 方案 A `0`；`document_hit_without_evidence_block_queries`：基线 `1` → 方案 A `0`。
- 引用回查成功率：所有实验均为 `1.0`；跨项目候选数：所有实验均为 `0`。
- 延迟（单机 pilot，15 query）：基线 P50/P95 `0.807/4.667 ms`；方案 A `1.218/4.957 ms`，增量主要来自融合归一、多样性与上下文扩展，pilot 规模下仍远低于 500 ms 建议门槛（非生产容量结论）。
- 方案 A 可观测诊断：`strong_term_fallback_candidates=0`、`material_type_fallback_candidates=0`（pilot 无对应漏例，策略作为潜在漏例保护而存在，已由单元测试覆盖）；`structured_boosted_candidates=53`、`diversity_suppressed=30`、`diversity_backfilled=19`、`context_expanded_candidates=47`。

## 3. 方案 A 实现要点

代码位置：

- `backend/app/services/analysis/retrieval.py`
  - 新增带版本 `RetrievalConfig`（字段序列化、`config_hash`、`baseline()`、`scheme_a_v1()`），并导出生产默认 `PRODUCTION_RETRIEVAL_CONFIG = RetrievalConfig.scheme_a_v1()`。
  - `RetrievalTrace` 增加配置 hash/版本、策略字段、强词回退数、材料类型回退数、结构化命中数、多样性抑制/回填数、上下文扩展数、去重数；原有过滤计数字段保持兼容。
  - `RetrievedCandidate` 增加 `channel_hits` / `score_components` / `anchor_block_id` / `anchor_block_type` / `context_expanded`；`to_prompt_dict()` 与引用回查契约保持原有字段。
  - 策略：
    1. **强词受控软化** `soft_coverage`：文档命中强词照常通过；未命中时允许用块级 query token 覆盖率回退（默认阈值 0.5），避免 OCR/改写漏召回，同时阻止低覆盖无关材料进入。
    2. **材料类型受控回退** `soft_fallback`：`hard` 仍是基线；`soft_prior` 实验表明会增噪；方案 A 仅当主类型通过强词门槛的候选不足 `top_k` 时，才考虑命中 topic 锚点的其他类型块，并记录 `material_type_fallback_candidates`。
    3. **结构化通道**：确定性提取 query 中数字/编号词项和领域字段短语，与 block 紧凑文本匹配，结合 table 字段短语形成线性小权重加分；不调用 LLM/外部服务。
    4. **相邻上下文**：命中 anchor 后扩展同页相邻 1 个 block（保持连续 block_ids 与原始顺序，不跨页），`matching.filter_candidate_evidence` 兼容候选扩展后的 block 子集引用，原文回查仍通过 `verify_evidence_ref`。
    5. **候选多样性**：按 `(document_id, anchor_block_type)` 每组最多 1 个候选，先保证文档/证据类型分布；不足 `top_k` 时允许 overflow backfill（记录 `diversity_suppressed` / `diversity_backfilled`），避免单文档项目候选过少。
  - 项目隔离始终为第一道硬过滤，不受任何策略开关影响。
- `backend/app/services/analysis/engine.py`：生产分析路径创建 `EvidenceIndex` 时显式使用 `PRODUCTION_RETRIEVAL_CONFIG`（其余调用方如离线 P3 原型仍可显式选择配置）。
- `evaluation/retrieval/tools/baseline_adapter.py`：新增 `RETRIEVER_PRESETS`（baseline、soft_strong、soft_material_type、context_expand、diversity、structured、scheme_a），所有 preset 共用输出契约并写入 `channel_hits`/`score_components`/`filter_trace` 等字段。
- `evaluation/retrieval/tools/evaluate_retriever.py`：支持 `--retriever <preset>`、记录配置 hash/策略版本、增加跨项目候选数检查，并保留 P0-R1 新增的文档级 vs 证据块级指标。
- `backend/tests/analysis/test_retrieval.py`、`backend/tests/analysis/test_matching.py`、`backend/tests/evaluation/test_retrieval_evaluation.py`：覆盖受控强词回退、受控材料类型回退、同页上下文扩展、文档+证据类型多样性、扩展候选引用子集回查、方案 A preset 配置 hash 与回归。

可选 PostgreSQL FTS / `pg_trgm` 候选：本轮**暂不接入**。当前 pilot 为 15 条 query、9 份合成材料的内存索引，根因 trace 未显示数据库检索瓶颈；按计划“避免先验引入新服务”，先以同接口的 BM25 + 结构化 + 上下文/多样性实现方案 A，待真实项目规模与延迟基准证明需要后再加 DB 文本召回通道。

## 4. 调试数据与复现命令

每份实验报告包含：`retrieval_config_hash`、完整策略配置、指标、分片指标、过滤诊断、逐 query 结果与错误案例（失败案例）；对应 trace 记录逐 query 候选、分数分项、命中通道和配置 hash。

```bash
cd /home/blue/code/TenderMind

/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/evaluate_retriever.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --retriever bm25_baseline \
  --report-prefix retrieval_pilot_v0_p2_00_baseline

/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/evaluate_retriever.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --retriever bm25_scheme_a \
  --report-prefix retrieval_pilot_v0_p2_06_scheme_a
```

可用 preset：`bm25_baseline`、`bm25_soft_strong`、`bm25_soft_material_type`、`bm25_context_expand`、`bm25_diversity`、`bm25_structured`、`bm25_scheme_a`。

报告文件（`evaluation/retrieval/reports/`）：

- `retrieval_pilot_v0_p2_00_baseline.{json,md}` + `_trace.jsonl`
- `retrieval_pilot_v0_p2_01_soft_strong.{json,md}` + `_trace.jsonl`
- `retrieval_pilot_v0_p2_02_soft_material_type.{json,md}` + `_trace.jsonl`
- `retrieval_pilot_v0_p2_03_context_expand.{json,md}` + `_trace.jsonl`
- `retrieval_pilot_v0_p2_04_diversity.{json,md}` + `_trace.jsonl`
- `retrieval_pilot_v0_p2_05_structured.{json,md}` + `_trace.jsonl`
- `retrieval_pilot_v0_p2_06_scheme_a.{json,md}` + `_trace.jsonl`
- `retrieval_pilot_v0_p2_summary.json`：全部实验的机器可读汇总（配置 hash、指标、诊断总数、错误案例）

## 5. 保留的失败案例与未决项

方案 A 在 pilot 上仍保留以下错误/未决项（见 `retrieval_pilot_v0_p2_06_scheme_a.md` 第 5 节与 summary JSON）：

1. `rq_tender001_r01`：首个相关候选仍为 rank=2（错误说明块 rank=1，table 事实块经扩展窗口 rank=2 命中）。属于排序层面的低排名，不是漏召回；后续可评估模板/水印噪声降权。
2. `rq_tender001_r17`：首个相关候选 rank=3（三个金标组均命中@6）；排序仍受说明/页眉文本影响，后续可考虑模板块降权或表格行 chunk。
3. `rq_tender001_cross_subject`：联合组在 rank=6 才完成（两处 table 事实块均命中）；MRR 偏低，后续可加强字段/主体结构化候选或表格行 chunk。
4. `rq_tender001_r07`：无证据 query 仍返回 6 个 judged_false 候选（平均无证据候选数 0.75，未恶化）。原因是强词和材料类型规则均未命中时回退全量 + 低信息量词项可越过阈值；建议后续单独实验 query term coverage / 信息量门槛 / 无强词时的低置信标记，而非在 P2 中硬改阈值，以免影响正例召回。
5. 软强词/软材料类型若直接全量启用会引入误召回（实验 1、2 的失败案例已保留在对应报告）；方案 A 的受控回退只在真实漏例触发，pilot 上未增加无证据候选，单元测试覆盖了 OCR 改写与类型规则误路由场景。
6. 当前只有单项目合成 pilot，项目级 bootstrap 置信区间不可用；P2 验收中的 Recall 门槛、生产 P95 延迟和真实分布结论仍需业务确认与更大评测集验证。方案 B（embedding/reranker）由独立 P3 原型继续评估。
