# P0 检索基线报告：retrieval_pilot_v0

- 生成时间：2026-12-23T03:13:52.364463+00:00
- 数据版本：`retrieval_pilot_v0`（status=`pilot`）
- 来源 revision：`25a59953965214f9e769f8139e0855ceaa8df26e`
- 检索器：`bm25_scheme_a`
- 配置 hash：`624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5`
- top_k：6；报告的 K：[1, 3, 5, 6]
- 跨项目候选数：0

> **报告级别**：合成受控自动金标基线（tender_001 + 9 份合成材料；非人工双盲）

> **重要说明**：本报告使用 **合成生成器自动金标（synthetic_generator）**，不是人工双盲盲标，也没有标注者间一致性/kappa；仅用于受控回归测试和检索方案之间的相对比较，不能作为真实材料上的生产级准确率证明。

## 1. 数据集与金标状态

| 项 | 数值 |
|---|---:|
| 参与评测 query | 15 |
| 数据集文档 | 10 |
| 标注来源 | synthetic_generator |
| 评审基准日 | 2025-08-28 |
| judgment 总行数 | 135 |
| 可用金标 judgments | 135 |
| draft judgments | 0 |
| uncertain judgments | 0 |
| adjudicated evidence groups | 134 |
| 排除项 | 0 |
| 未解决分歧 | 0 |

query 标注状态：{"generated": 15}

材料池状态：{"has_positive_evidence": 7, "no_relevant_evidence_in_pool": 8}

## 2. 冻结检索配置

| 配置项 | 值 |
|---|---|
| retriever_name | `bm25_scheme_a` |
| config_version | `scheme_a_v1` |
| algorithm | `EvidenceIndex.search_with_trace (BM25Plus)` |
| top_k | `6` |
| min_score | `0.05` |
| allowed_types_policy | `requirement_material_type_rules` |
| strong_term_gate | `False` |
| strong_term_policy | `soft_coverage` |
| strong_term_fallback_coverage | `0.5` |
| strong_term_boost | `0.05` |
| facts_summary | `disabled_for_deterministic_offline_baseline` |
| material_type_filter | `hard_filter_with_soft_fallback` |
| material_type_policy | `soft_fallback` |
| material_type_boost | `0.35` |
| structured_boost | `0.15` |
| table_field_boost | `0.15` |
| max_span_expansion_blocks | `1` |
| expand_adjacent_blocks | `1` |
| diversity_policy | `document_block_type` |
| diversity_max_per_group | `1` |
| diversity_backfill | `True` |
| retrieval_policy_hash | `89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c` |
| implementation_sha256 | `d0047b7da780d213f409b611fa76edd683106ba6d97423863d367b371c4887e6` |
| config_hash | `624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5` |

## 3. 质量指标

- MRR（有正证据 query，N=7）：0.714286
- 平均返回候选数：3.133333；引用定位成功率：1.0

| K | Evidence Recall | decisive Recall | Success | Joint Complete | nDCG | judged coverage | FPR |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.571429 | 0.5 | 0.571429 | 0.0 | 0.571429 | 0.625 | 0.2 |
| 3 | 0.761905 | 0.75 | 0.857143 | 0.0 | 0.749799 | 0.416666 | 0.125 |
| 5 | 0.857143 | 0.833333 | 0.857143 | 0.0 | 0.791308 | 0.35 | 0.125 |
| 6 | 1.0 | 1.0 | 1.0 | 1.0 | 0.7884 | 0.316667 | 0.125 |

- 无证据 query（N=8）：平均候选数 0.75，误召回率 1.0

### 3.1 正确文档命中 vs 正确证据块命中

文档级命中看 top-K 是否召回正确文档；证据块命中看是否正确落到标注的 page/block span。两者分开报告，避免把“文档召回”误当成“证据召回”。

| K | 文档 Recall | 文档 Success | 证据块 Recall | 证据块 Success | 仅错块金标文档的 query 数 | 平均仅错块金标文档数 | 文档命中但证据块未命中 query 数 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.833333 | 1.0 | 0.571429 | 0.571429 | 3 | 0.428571 | 3 |
| 3 | 0.952381 | 1.0 | 0.761905 | 0.857143 | 2 | 0.285714 | 1 |
| 5 | 1.0 | 1.0 | 0.857143 | 0.857143 | 1 | 0.142857 | 1 |
| 6 | 1.0 | 1.0 | 1.0 | 1.0 | 0 | 0.0 | 0 |

### 3.2 分片指标

#### by_category

| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |
|---|---:|---:|---:|---:|---:|
| business | 1 | 0 | None | None | None |
| qualification | 6 | 3 | 0.555556 | 1.0 | 0.6379 |
| scoring | 4 | 3 | 0.777778 | 1.0 | 0.868367 |
| submission | 1 | 0 | None | None | None |
| technical | 3 | 1 | 1.0 | 1.0 | 1.0 |

#### by_mandatory

| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |
|---|---:|---:|---:|---:|---:|
| mandatory | 9 | 3 | 0.555556 | 1.0 | 0.6379 |
| non_mandatory | 6 | 4 | 0.833333 | 1.0 | 0.901275 |

#### by_query_type

| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |
|---|---:|---:|---:|---:|---:|
| no_evidence | 8 | 0 | None | None | None |
| positive_evidence | 7 | 7 | 0.714286 | 1.0 | 0.7884 |

#### by_expected_material_type

| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |
|---|---:|---:|---:|---:|---:|
| business_license | 2 | 2 | 0.333334 | 1.0 | 0.45685 |
| certification | 5 | 3 | 0.722222 | 1.0 | 0.760923 |
| credit_record | 2 | 1 | 0.166667 | 1.0 | 0.28277 |
| financial_document | 2 | 2 | 0.583333 | 1.0 | 0.641385 |
| other | 3 | 1 | 0.166667 | 1.0 | 0.28277 |
| personnel_certificate | 1 | 1 | 0.166667 | 1.0 | 0.28277 |
| project_experience | 2 | 2 | 0.25 | 1.0 | 0.443936 |
| qualification_certificate | 4 | 3 | 0.722222 | 1.0 | 0.760923 |
| tax_social_security | 3 | 1 | 0.166667 | 1.0 | 0.28277 |
| technical_document | 4 | 2 | 0.583333 | 1.0 | 0.641385 |

#### by_evidence_structure

| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |
|---|---:|---:|---:|---:|---:|
| multi_document | 1 | 1 | 0.166667 | 1.0 | 0.28277 |
| single_document | 14 | 6 | 0.805555 | 1.0 | 0.872672 |

#### by_table_or_ocr

| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |
|---|---:|---:|---:|---:|---:|
| plain_text | 14 | 6 | 0.666667 | 1.0 | 0.753134 |
| table_or_ocr | 1 | 1 | 1.0 | 1.0 | 1.0 |

#### by_decision_polarity

| 切片 | N query | Positive N | MRR | Recall@top_k | nDCG@top_k |
|---|---:|---:|---:|---:|---:|
| contains_contradicts_or_mixed | 3 | 3 | 0.777778 | 1.0 | 0.868367 |
| supports_only | 12 | 4 | 0.666667 | 1.0 | 0.728425 |

### 3.3 项目级 bootstrap 置信区间

- fewer than two projects; project-level CI not informative（项目数=1）

## 4. 候选与过滤诊断

| 指标 | 值 |
|---|---:|
| 平均返回候选数 | 3.133 |
| 0 候选 query 数 | 7 |
| 延迟 P50 (ms) | 1.218 |
| 延迟 P95 (ms) | 4.957 |

过滤原因汇总（所有 query 求和）：

| 诊断项 | 合计 |
|---|---:|
| total_blocks | 4305 |
| excluded_project | 0 |
| excluded_material_type | 2924 |
| excluded_strong_term_document | 623 |
| eligible_blocks | 758 |
| excluded_below_min_score | 0 |
| excluded_no_matched_terms | 661 |
| excluded_strong_term_block | 0 |
| truncated_by_top_k | 39 |
| returned | 47 |
| strong_term_fallback_candidates | 0 |
| material_type_fallback_candidates | 0 |
| structured_boosted_candidates | 53 |
| diversity_suppressed | 30 |
| diversity_backfilled | 19 |
| context_expanded_candidates | 47 |
| deduplicated_candidates | 0 |

逐 query 候选概览：

| query_id | 返回 | top docs | strong-term doc 过滤 | 材料类型过滤 | below min_score | 延迟 ms |
|---|---:|---|---:|---:|---:|---:|
| rq_tender001_r01 | 6 | syn_001 | 0 | 258 | 0 | 1.86 |
| rq_tender001_r02 | 6 | syn_008 | 0 | 258 | 0 | 1.526 |
| rq_tender001_r03 | 0 | - | 0 | 287 | 0 | 0.329 |
| rq_tender001_r04 | 0 | - | 0 | 287 | 0 | 0.332 |
| rq_tender001_r06 | 0 | - | 0 | 287 | 0 | 0.34 |
| rq_tender001_r07 | 6 | syn_009, syn_005, syn_004 | 0 | 0 | 0 | 4.664 |
| rq_tender001_r11 | 6 | syn_009 | 0 | 246 | 0 | 1.47 |
| rq_tender001_r12 | 0 | - | 72 | 215 | 0 | 0.76 |
| rq_tender001_r13 | 0 | - | 64 | 223 | 0 | 0.67 |
| rq_tender001_r17 | 6 | syn_004, syn_005 | 0 | 194 | 0 | 2.183 |
| rq_tender001_r18_iso9001 | 6 | syn_002 | 32 | 223 | 0 | 1.218 |
| rq_tender001_r18_iso27001 | 5 | syn_003 | 32 | 223 | 0 | 1.193 |
| rq_tender001_r18_iso45001 | 0 | - | 64 | 223 | 0 | 0.687 |
| rq_tender001_r21 | 0 | - | 287 | 0 | 0 | 2.454 |
| rq_tender001_cross_subject | 6 | syn_001, syn_006 | 72 | 0 | 0 | 5.64 |

## 5. 错误案例与下一步

- `low_rank` rq_tender001_r01: first relevant candidate rank=2
- `low_rank` rq_tender001_r17: first relevant candidate rank=3
- `low_rank` rq_tender001_cross_subject: first relevant candidate rank=6
- `no_evidence_false_retrieval` rq_tender001_r07: returned 6 candidates, judged_false=6

## 6. 已知限制

- 标注来源为 synthetic_generator（生成器自动金标），不是人工双盲标注；不包含标注者间一致性/kappa，只能用于受控回归与相对比较，不能当作真实材料上的生产级检索基准或总体准确率证明。
- P0 离线基线只评估检索候选，不包含 LLM 匹配状态或端到端结论。
- 当前基线使用空 facts_summary，不包含 LLM 提取材料事实对检索的增强。
- 单项目合成材料试标集不代表真实材料分布；报告不得用于生产上线结论。
- 完整解析文本只保存在本地 data/tmp 缓存，不提交 Git。
