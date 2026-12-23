# P3 效果优先混合检索对照评测：retrieval_pilot_v0

- 生成时间：2026-12-23T04:40:31.384152+00:00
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
| `bm25_scheme_a` | 1.0 | 1.0 | 1.0 | 1.0 | 0.714286 | 0.7884 | 0.125 | 0.75 | 1.0 | 1.225/6.637 | 1.0 | 0 |
| `p3_hybrid_rrf` | 0.857143 | 0.833333 | 0.857143 | 0.0 | 0.690476 | 0.788852 | 0.125 | 0.75 | 1.0 | 124.385/629.613 | 1.0 | 0 |

### 1.1 P3 变体配置与延迟分项

| Variant | 配置 hash | 模型（revision/device/dtype） | 总延迟 P50/P95 ms | query embedding P50 ms | vector search P50 ms | rerank P50/P95 ms | 索引行数 | 索引构建 ms |
|---|---|---|---:|---:|---:|---|---:|---:|
| `bm25_scheme_a` | `624b123e3d5d` | - | 1.225/6.637 | - | - | -/- | - | - |
| `p3_hybrid_rrf` | `38b65297f487` | emb=Qwen/Qwen3-Embedding-4B (https://api.siliconflow.cn/v1/embeddings) | 124.385/629.613 | 121.308 | 0.602 | 0.0/0.0 | 287 | 14.695 |

### 1.2 变体说明

- `bm25_scheme_a`：P2 Scheme A lightweight hybrid (production default after P2).
- `p3_hybrid_rrf`：Scheme B: P2 Scheme A lexical/structured channel + embedding vector recall (local or remote), weighted RRF, same-page context and document/block-type diversity.

### 1.3 远程调用用量与成本

- 材料建索引 embedding 用量：18/0/0/4139；估算成本：None

| Variant | embedding 请求/重试/失败/tokens | reranker 请求/重试/失败/tokens | 估算成本（embedding/reranker/total） |
|---|---|---|---|
| `bm25_scheme_a` | - | - | None/None/None |
| `p3_hybrid_rrf` | 15/0/0/1621 | - | None/None/None |
- 价格口径（每百万 token）：embedding=None，reranker=None；未提供单价时 estimated_cost 字段为 null；usage token 数来自 provider 响应。

## 2. 分片指标（@top_k）

### by_query_type

| 切片 | `bm25_scheme_a` Recall / MRR | `p3_hybrid_rrf` Recall / MRR |
|---|---|---|
| no_evidence | None / None | None / None |
| positive_evidence | 1.0 / 0.714286 | 0.857143 / 0.690476 |

### by_category

| 切片 | `bm25_scheme_a` Recall / MRR | `p3_hybrid_rrf` Recall / MRR |
|---|---|---|
| business | None / None | None / None |
| qualification | 1.0 / 0.555556 | 0.666667 / 0.5 |
| scoring | 1.0 / 0.777778 | 1.0 / 0.777778 |
| submission | None / None | None / None |
| technical | 1.0 / 1.0 | 1.0 / 1.0 |

### by_evidence_structure

| 切片 | `bm25_scheme_a` Recall / MRR | `p3_hybrid_rrf` Recall / MRR |
|---|---|---|
| multi_document | 1.0 / 0.166667 | 0.0 / 0.0 |
| single_document | 1.0 / 0.805555 | 1.0 / 0.805555 |

## 3. 诊断与错误案例

### `bm25_scheme_a`

- 平均返回候选：3.133；0 候选 query：7；跨项目候选：0；vector_error query=0；rerank_error query=0
- 诊断计数（所有 query 求和）：returned=47
- `low_rank` rq_tender001_r01: first relevant candidate rank=2
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6
- `low_rank` rq_tender001_r17: first relevant candidate rank=3
- `low_rank` rq_tender001_cross_subject: first relevant candidate rank=6

### `p3_hybrid_rrf`

- 平均返回候选：3.133；0 候选 query：7；跨项目候选：0；vector_error query=0；rerank_error query=0
- 诊断计数（所有 query 求和）：bm25_candidates=73, vector_candidates=60, vector_standalone_gated=180, fused_candidates=73, after_context_candidates=73, after_diversity_candidates=47, returned=47
- `low_rank` rq_tender001_r01: first relevant candidate rank=2
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6
- `low_rank` rq_tender001_r17: first relevant candidate rank=3
- `missed_evidence` rq_tender001_cross_subject: missed group eg_cross_subject_conflict (grade=3, docs=['syn_001', 'syn_006'], rank=None)

## 4. 数据策略、许可与回退

- 远程 Provider：embedding=siliconflow_remote，reranker=None；`external_provider_used=True`；外发确认：confirmed_by_cli=True，manifest 未授权但被确认覆盖的文档数=10。
- 数据策略：本次评测使用了远程 embedding/reranker（SiliconFlow）；文本发送仅限已确认许可的测试集，API key 不写入报告；远程服务用量、重试、失败与延迟见 provider_usage。
- 回退：P3 原型未接入默认分析路径；默认保持 P2 `bm25_scheme_a`。embedding/reranker 不可用或抛错时，检索优雅降级为剩余通道/融合排序；彻底回退时关闭 vector/reranker 配置，使用现有 `EvidenceIndex` 后端即可。

## 5. 已知限制

- 标注来源为 synthetic_generator 自动金标，不是人工双盲主集；不计算标注者一致性/kappa。
- 当前数据集只有 1 个项目、15 条 query（7 条正证据、8 条无证据），不构成统计独立留出集；项目级 bootstrap 置信区间不可用。
- P2 Scheme A 在 pilot 上 Evidence Recall@6 已达 1.0，存在明显天花板效应，无法用该 pilot 证明方案 B/远程模型在真实语料上的质量增益。
- 本次远程 API 试验会向 SiliconFlow 发送 query 和候选文本；当前 pilot 的 manifest 外发许可字段全部为 false，若通过 --confirm-external-processing 运行，仅代表操作者确认测试用途，不代表生产外发许可或数据驻留审查通过。
- 延迟为当前网络/本机原型测量（含远程 HTTP 往返或本地 ML worker IPC），不等同于生产容量/SLA 结论。
