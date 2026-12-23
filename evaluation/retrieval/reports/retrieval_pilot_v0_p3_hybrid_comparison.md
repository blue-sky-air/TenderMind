# P3 效果优先混合检索对照评测：retrieval_pilot_v0

- 生成时间：2026-12-23T04:36:10.769085+00:00
- 数据版本：`retrieval_pilot_v0`（status=`pilot`）
- 来源 revision：`25a59953965214f9e769f8139e0855ceaa8df26e`
- 范围：1 个项目、15 条 query、10 个文档；split=`all`；top_k=6
- 质量结论可用于真实语料判断：`False`

> **报告级别**：合成受控自动金标基线（tender_001 + 9 份合成材料；非人工双盲）

> **重要说明**：本报告使用合成生成器自动金标，且为单项目 pilot，仅用于功能回归和方案相对比较，**不能证明真实语料上的质量增益**；当前没有统计独立留出集，项目级置信区间不可用。

> **结论边界**：合成单项目 pilot：本报告只用于功能回归/方案相对比较，不能证明真实语料上的质量增益；当前不存在统计独立留出集，项目级置信区间不可用。

## 1. 对照指标

| Variant | Recall@K | decisive Recall@K | Success@K | Joint@K | MRR | nDCG@K | FPR@K | 无证据均候选 | 无证据误召回率 | P50/P95 ms | 引用回查 | 跨项目候选 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| `bm25_baseline` | 0.809524 | 0.75 | 0.857143 | 0.0 | 0.557143 | 0.619375 | 0.142857 | 0.75 | 1.0 | 0.805/4.479 | 1.0 | 0 |
| `bm25_scheme_a` | 1.0 | 1.0 | 1.0 | 1.0 | 0.714286 | 0.7884 | 0.125 | 0.75 | 1.0 | 1.204/4.867 | 1.0 | 0 |
| `p3_hybrid_rrf` | 1.0 | 1.0 | 1.0 | 1.0 | 0.714286 | 0.779259 | 0.1875 | 0.75 | 1.0 | 16.609/24.603 | 1.0 | 0 |
| `p3_hybrid_rrf_no_guard` | 1.0 | 1.0 | 1.0 | 1.0 | 0.714286 | 0.779259 | 0.527778 | 3.75 | 1.0 | 17.031/21.0 | 1.0 | 0 |
| `p3_hybrid_rrf_rerank` | 1.0 | 1.0 | 1.0 | 1.0 | 0.833333 | 0.883827 | 0.1875 | 0.75 | 1.0 | 35.407/93.235 | 1.0 | 0 |

### 1.1 P3 变体配置与延迟分项

| Variant | 配置 hash | 模型（revision/device/dtype） | 总延迟 P50/P95 ms | query embedding P50 ms | vector search P50 ms | rerank P50/P95 ms | 索引行数 | 索引构建 ms |
|---|---|---|---:|---:|---:|---|---:|---:|
| `bm25_baseline` | `d135fb879b44` | - | 0.805/4.479 | - | - | -/- | - | - |
| `bm25_scheme_a` | `624b123e3d5d` | - | 1.204/4.867 | - | - | -/- | - | - |
| `p3_hybrid_rrf` | `49d029cc2c3a` | emb=Qwen/Qwen3-Embedding-0.6B@97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3 (cuda/bfloat16) | 16.609/24.603 | 15.251 | 0.193 | 0.0/0.0 | 287 | 5.927 |
| `p3_hybrid_rrf_no_guard` | `9e7a65ca9bb4` | emb=Qwen/Qwen3-Embedding-0.6B@97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3 (cuda/bfloat16) | 17.031/21.0 | 15.185 | 0.189 | 0.0/0.0 | 287 | 5.421 |
| `p3_hybrid_rrf_rerank` | `8fa31703d381` | emb=Qwen/Qwen3-Embedding-0.6B@97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3 (cuda/bfloat16); rr=BAAI/bge-reranker-base@2cfc18c9415c912f9d8155881c133215df768a70 (cuda/float16) | 35.407/93.235 | 15.307 | 0.193 | 18.378/75.586 | 287 | 5.42 |

### 1.2 变体说明

- `bm25_baseline`：Frozen P0 BM25 baseline (hard material type + strong-term gate).
- `bm25_scheme_a`：P2 Scheme A lightweight hybrid (production default after P2).
- `p3_hybrid_rrf`：Scheme B: P2 Scheme A lexical/structured channel + embedding vector recall (local or remote), weighted RRF, same-page context and document/block-type diversity.
- `p3_hybrid_rrf_no_guard`：Rejected ablation: identical to p3_hybrid_rrf but without standalone vector score guard, showing no-evidence false-retrieval cost.
- `p3_hybrid_rrf_rerank`：Scheme B + configured reranker over the bounded fused pool (pool size = config.rerank_pool_k).

### 1.3 远程调用用量与成本

- 未使用远程 Provider 或 Provider 未返回 usage 统计。
- 价格口径（每百万 token）：embedding=None，reranker=None；未提供单价时 estimated_cost 字段为 null；usage token 数来自 provider 响应。

## 2. 分片指标（@top_k）

### by_query_type

| 切片 | `bm25_baseline` Recall / MRR | `bm25_scheme_a` Recall / MRR | `p3_hybrid_rrf` Recall / MRR | `p3_hybrid_rrf_no_guard` Recall / MRR | `p3_hybrid_rrf_rerank` Recall / MRR |
|---|---|---|---|---|---|
| no_evidence | None / None | None / None | None / None | None / None | None / None |
| positive_evidence | 0.809524 / 0.557143 | 1.0 / 0.714286 | 1.0 / 0.714286 | 1.0 / 0.714286 | 1.0 / 0.833333 |

### by_category

| 切片 | `bm25_baseline` Recall / MRR | `bm25_scheme_a` Recall / MRR | `p3_hybrid_rrf` Recall / MRR | `p3_hybrid_rrf_no_guard` Recall / MRR | `p3_hybrid_rrf_rerank` Recall / MRR |
|---|---|---|---|---|---|
| business | None / None | None / None | None / None | None / None | None / None |
| qualification | 0.666667 / 0.233333 | 1.0 / 0.555556 | 1.0 / 0.555556 | 1.0 / 0.555556 | 1.0 / 0.777778 |
| scoring | 0.888889 / 0.733333 | 1.0 / 0.777778 | 1.0 / 0.777778 | 1.0 / 0.777778 | 1.0 / 1.0 |
| submission | None / None | None / None | None / None | None / None | None / None |
| technical | 1.0 / 1.0 | 1.0 / 1.0 | 1.0 / 1.0 | 1.0 / 1.0 | 1.0 / 0.5 |

### by_evidence_structure

| 切片 | `bm25_baseline` Recall / MRR | `bm25_scheme_a` Recall / MRR | `p3_hybrid_rrf` Recall / MRR | `p3_hybrid_rrf_no_guard` Recall / MRR | `p3_hybrid_rrf_rerank` Recall / MRR |
|---|---|---|---|---|---|
| multi_document | 0.0 / 0.0 | 1.0 / 0.166667 | 1.0 / 0.166667 | 1.0 / 0.166667 | 1.0 / 0.333333 |
| single_document | 0.944445 / 0.65 | 1.0 / 0.805555 | 1.0 / 0.805555 | 1.0 / 0.805555 | 1.0 / 0.916667 |

## 3. 诊断与错误案例

### `bm25_baseline`

- 平均返回候选：3.133；0 候选 query：7；跨项目候选：0；vector_error query=0；rerank_error query=0
- 诊断计数（所有 query 求和）：returned=47
- `low_rank` rq_tender001_r01: first relevant candidate rank=2
- `low_rank` rq_tender001_r02: first relevant candidate rank=5
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6
- `missed_evidence` rq_tender001_r17: missed group eg_rq_tender001_r17_syn_004 (grade=3, docs=['syn_004'], rank=None)
- `low_rank` rq_tender001_r17: first relevant candidate rank=5
- `missed_evidence` rq_tender001_cross_subject: missed group eg_cross_subject_conflict (grade=3, docs=['syn_001', 'syn_006'], rank=None)

### `bm25_scheme_a`

- 平均返回候选：3.133；0 候选 query：7；跨项目候选：0；vector_error query=0；rerank_error query=0
- 诊断计数（所有 query 求和）：returned=47
- `low_rank` rq_tender001_r01: first relevant candidate rank=2
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6
- `low_rank` rq_tender001_r17: first relevant candidate rank=3
- `low_rank` rq_tender001_cross_subject: first relevant candidate rank=6

### `p3_hybrid_rrf`

- 平均返回候选：3.2；0 候选 query：7；跨项目候选：0；vector_error query=0；rerank_error query=0
- 诊断计数（所有 query 求和）：bm25_candidates=73, vector_candidates=57, vector_standalone_gated=183, fused_candidates=74, after_context_candidates=74, after_diversity_candidates=48, returned=48
- `low_rank` rq_tender001_r01: first relevant candidate rank=2
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6
- `low_rank` rq_tender001_r17: first relevant candidate rank=3
- `low_rank` rq_tender001_cross_subject: first relevant candidate rank=6

### `p3_hybrid_rrf_no_guard`

- 平均返回候选：4.8；0 候选 query：3；跨项目候选：0；vector_error query=0；rerank_error query=0
- 诊断计数（所有 query 求和）：bm25_candidates=73, vector_candidates=240, fused_candidates=257, after_context_candidates=257, after_diversity_candidates=72, returned=72
- `low_rank` rq_tender001_r01: first relevant candidate rank=2
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6
- `no_evidence_false_retrieval` rq_tender001_r12: returned 6 candidates, judged_false=6
- `no_evidence_false_retrieval` rq_tender001_r13: returned 6 candidates, judged_false=6
- `low_rank` rq_tender001_r17: first relevant candidate rank=3
- `no_evidence_false_retrieval` rq_tender001_r18_iso45001: returned 6 candidates, judged_false=6
- `no_evidence_false_retrieval` rq_tender001_r21: returned 6 candidates, judged_false=6
- `low_rank` rq_tender001_cross_subject: first relevant candidate rank=6

### `p3_hybrid_rrf_rerank`

- 平均返回候选：3.2；0 候选 query：7；跨项目候选：0；vector_error query=0；rerank_error query=0
- 诊断计数（所有 query 求和）：bm25_candidates=73, vector_candidates=57, vector_standalone_gated=183, fused_candidates=74, after_context_candidates=74, after_diversity_candidates=65, returned=48
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6
- `low_rank` rq_tender001_r11: first relevant candidate rank=2
- `low_rank` rq_tender001_cross_subject: first relevant candidate rank=3

## 4. 数据策略、许可与回退

- embedding/reranker：local-only，`local_files_only=True`；未调用外部 Provider。
- 回退：P3 原型未接入默认分析路径；默认保持 P2 `bm25_scheme_a`。embedding/reranker 不可用或抛错时，检索优雅降级为剩余通道/融合排序；彻底回退时关闭 vector/reranker 配置，使用现有 `EvidenceIndex` 后端即可。

## 5. 已知限制

- 标注来源为 synthetic_generator 自动金标，不是人工双盲主集；不计算标注者一致性/kappa。
- 当前数据集只有 1 个项目、15 条 query（7 条正证据、8 条无证据），不构成统计独立留出集；项目级 bootstrap 置信区间不可用。
- P2 Scheme A 在 pilot 上 Evidence Recall@6 已达 1.0，存在明显天花板效应，无法用该 pilot 证明方案 B/远程模型在真实语料上的质量增益。
- P3 embedding/reranker 只使用本地模型；远程服务路径未实现，也未做外发许可验证。
- 延迟为当前网络/本机原型测量（含远程 HTTP 往返或本地 ML worker IPC），不等同于生产容量/SLA 结论。
