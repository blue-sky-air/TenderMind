# P3 效果优先检索与远程 Provider 实验总记录

> 由原 `docs/retrieval/P3_REMOTE.md`、`P3_REMOTE.md`、`P3_REMOTE.md`、`P3_REMOTE.md` 四份文档于 2026-12-23 清理合并为本文件，章节顺序按「原型 → 远程试验 → 失败复核 → 成本/可靠性门槛」。正文结论保持原文；真实样本就绪门槛见 `REAL_EVAL_READINESS.md`，检索评测规范见 `EVALUATION.md`。P3 未接入生产默认分析路径，生产默认仍为 P2 方案 A（见 `P2_SCHEME_A.md`）。


## 1. 效果优先原型（本地 embedding / 向量索引 / reranker，未接入生产默认路径）

- 状态：P3 原型完成，**未接入生产默认分析路径**
- 依据：`docs/PRODUCTION_IMPROVEMENT_PLAN.md`（5.2 方案 B、P3 阶段）与 `docs/retrieval/EVALUATION.md`（P0/P3 接口）
- 交付物：方案 B 原型代码、组件延迟/资源基准、pilot 对照回归报告、回退与数据策略说明
- 重要边界：**当前只有单项目合成 `retrieval_pilot_v0`，下面所有质量数字都只是功能回归/相对变化，不能证明真实语料上的质量增益。**

### 1. 实现范围与文件

#### 1.1 方案 B 原型

| 组件 | 文件 | 说明 |
|---|---|---|
| 混合检索器 | `backend/app/services/retrieval/hybrid.py` | 项目隔离硬边界；可配置基础 `RetrievalConfig`（默认复用 P2 `scheme_a_v1` 的词面/结构化通道）+ 向量召回 + 可选独立结构化通道；加权 RRF 融合；同页上下文扩展；按文档/证据类型去重与多样性；可选 reranker；分阶段 trace |
| 本地 embedding | `backend/app/services/retrieval/embedding.py` | 延迟加载本地 Transformers/Qwen3-Embedding；`local_files_only=True`；query instruction 版本 hash；记录模型/设备/内存统计；无远程 Provider |
| 可选 reranker | `backend/app/services/retrieval/reranker.py` | 本地 cross-encoder（默认 `BAAI/bge-reranker-base`）；只重排有界候选池；异常时保留融合排序；记录模型与资源 |
| 向量索引 | `backend/app/services/retrieval/vector_index.py` | `InMemoryVectorIndex`（NumPy、项目过滤）与 `PgVectorIndex`（pgvector、project/document/sha/revision 元数据、级联清理接口）；不存原文 |
| 本地推理 worker | `evaluation/retrieval/tools/p3_ml_worker.py`、`p3_ml_client.py` | 主评测进程通过 JSON-lines 调用本机 ML worker，避免后端环境强依赖 torch；远程外发路径未实现 |
| 对照评测 | `evaluation/retrieval/tools/evaluate_p3_hybrid.py` | 同一数据集/split/top_k 下影子比较 P0 baseline、P2 Scheme A 与 P3 变体；输出配置 hash、指标、延迟分项与无原文 trace |
| 资源/延迟基准 | `evaluation/retrieval/tools/benchmark_p3_components.py` | 实测本地 embedding（GPU/CPU）、内存索引 vs pgvector（exact/HNSW）、可选 reranker（GPU/CPU）的加载时间、显存/RSS、吞吐与延迟 |

#### 1.2 方案 B 的组成与开关

当前 P3 默认变体 `p3_hybrid_rrf` 组成：

1. **词面 + 结构化基础通道**：复用 P2 `RetrievalConfig.scheme_a_v1()`（BM25Plus、强词/材料类型受控回退、结构化数字/字段加分、上下文/多样性）；P3 将其输出按真实分数排序后作为融合通道，避免把 P2 的 overflow 回填顺序误当排名。
2. **本地中文 embedding 向量通道**：`Qwen/Qwen3-Embedding-0.6B`（rev `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`，Apache-2.0，GPU bfloat16 / 1024 维，query instruction 单独 hash 记录）。
3. **可选独立结构化通道**：`structured_weight=0` 时为关闭（默认由 P2 基础通道保留结构化精确匹配）；`>0` 时参与 RRF，测试覆盖数字/字段词匹配。
4. **融合与后续阶段**：加权 RRF（默认 `bm25=3.0, vector=0.3, structured=0`，rrf_k=60）→ 同页相邻 1 block 上下文扩展 → 按 `(document, block_type)` 与文档上限去重/多样性 → 可选 reranker（默认关闭，开启时在 `rerank_pool_k=12` 的候选池重排）。
5. **语义召回护栏**：`vector_standalone_min_score=0.6`，仅没有基础通道支持的“向量单独候选”需要超过阈值；无护栏消融保留了失败证据（见第 3 节）。
6. **回退**：embedding/索引不可用或异常时跳过向量通道并记录 `vector_error`；reranker 异常时保留融合排名并记录 `rerank_error`；不改变项目隔离与引用回查契约。

配置 hash 覆盖策略字段、实现文件 SHA-256、embedding/reranker 模型 ID/revision/device/dtype/max_length 与 query instruction hash，见对照报告 JSON。

#### 1.3 数据策略与许可

- **外发策略**：P3 原型全部使用本地模型文件（`local_files_only=True`），requirement/material 文本仅在本机进程与本机 ML worker 之间通过 stdin/stdout 传输；不调用托管 embedding/reranker，不上传原文；评测 trace/报告不写入候选原文。
- **模型版本与许可**（核查日期 2026-12-23，来源 Hugging Face 模型元数据）：
  - embedding：`Qwen/Qwen3-Embedding-0.6B`，revision `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`，license `Apache-2.0`
  - reranker（可选）：`BAAI/bge-reranker-base`，revision `2cfc18c9415c912f9d8155881c133215df768a70`，license `MIT`
  - 生产使用前仍需法务/数据策略复核；模型 revision 固定，不随缓存自动漂移。
- **远程 Provider 边界**：远程 embedding/reranker 未实现；若后续启用，必须拥有独立 Provider 与许可闸门（不能把 LLM 许可自动视为 embedding/reranker 许可）、超时/重试、日志脱敏、模型版本记录、数据驻留说明和故障降级；pgvector 只是本地 PostgreSQL 扩展，不改变原文外发边界。
- **索引一致性**：pgvector 原型表记录 `project_id/document_id/document_sha256/parse_revision` 并提供 `delete_document`/`delete_project`/`drop`；向量搜索强制按 `project_id` 过滤，候选仍映射原始 document/page/block IDs，最终引用必须通过既有回查契约。生产化时需在文档替换/解析版本变化时重建或清理索引。
- **部署影响**：当前 `docker-compose.yml` 的 `postgres:16-alpine` **没有 pgvector 扩展**；pgvector 试验使用独立临时 `pgvector/pgvector:pg16` 容器（vector 1.0.0），生产切换需要镜像/迁移/运维审查。本原型未修改 compose 或生产数据库 schema。

### 2. 组件资源与延迟基准（实测）

完整机器可读数据：`evaluation/retrieval/reports/p3_components_benchmark.{json,md}`。

测量环境：Linux，Python 3.12.16，28 核 CPU，15.4 GB 内存，NVIDIA GeForce RTX 4060 Laptop GPU（8 GB 显存，测量时有其他进程共享 GPU），torch 2.15.0+cu132，transformers 5.24.1，CUDA 13.2；pilot 企业材料共 287 个 block（5,929 字符）、15 条 query。下表是本地单次原型测量，**不是生产 SLA/容量结论**。

#### 2.1 本地 embedding（Qwen3-Embedding-0.6B）

| 项 | 实测 | 备注 |
|---|---|---|
| 模型加载（GPU worker wall） | 2,225 ms | 首次本地加载 |
| GPU 显存峰值 / 进程 RSS 峰值 | 2.3 GB / 2.1 GB | bfloat16、max_length=512 |
| pilot token 分布 | p50=2，p95=35.7，max=285 | 块文本较短 |
| 单 query embedding（串行 N=60） | P50=12.8 ms，P95=13.2 ms | worker 内测量 |
| batch=8（287 blocks） | 1,584 ms，181 texts/s，2,614 tokens/s | 实测较快档位 |
| batch=1（前 32 blocks 抽样） | 404 ms，79 texts/s，12.6 ms/text | 顺序调用开销样本 |
| batch=16 / 32（287 blocks） | 2,736 / 5,511 ms | 单次运行受共享 GPU/批处理影响，未假定单调；生产需在专用目标硬件复测 |
| 10× 文本吞吐（2,870 texts） | 26,737 ms，107 texts/s，1,548 tokens/s | 仅文本重复测吞吐，不是质量数据 |
| CPU 对照（64 blocks，batch=8） | 6,772 ms，105.8 ms/text，9.45 texts/s；RSS 峰值 4.1 GB | CPU 可离线兜底但吞吐明显低 |

#### 2.2 向量索引：内存 NumPy vs PostgreSQL pgvector

pgvector 环境：服务端 PostgreSQL 16.16，`vector` 扩展 1.0.0。287 行为 pilot 真实 embedding；2,870/28,700 行为复制 287 条 embedding 构造的**合成规模行**，仅测索引成本，不用于质量评估。查询为 15 条 query × 5 次重复（75 样本，top_k=6），pgvector 延迟含本机 TCP/SQL 往返。

| backend | rows | 合成扩容 | build ms | 表/索引大小 | 查询 P50 ms | 查询 P95 ms | planner 用索引 |
|---|---:|---|---:|---|---:|---:|---|
| in_memory_numpy | 287 | 否 | 1.468 | 1.2 MB | 0.10 | 0.171 | n/a |
| in_memory_numpy | 2,870 | 是 | 7.322 | 11.6 MB | 0.99 | 2.203 | n/a |
| in_memory_numpy | 28,700 | 是 | 74.897 | 116.4 MB | 21.503 | 23.046 | n/a |
| pgvector_exact | 287 | 否 | 146.136 | 1.7 MB | 1.826 | 3.446 | 是（project 索引/Bitmap） |
| pgvector_hnsw | 287 | 否 | 192.212 | 3.6 MB（含 HNSW 1.9 MB） | 1.741 | 3.268 | 否（小表 Seq Scan） |
| pgvector_exact | 2,870 | 是 | 942.178 | 15.9 MB | 12.035 | 13.139 | 是（project 索引） |
| pgvector_hnsw | 2,870 | 是 | 1,099.132 | 18.2 MB（含 HNSW 2.2 MB） | 12.394 | 13.046 | 否（小表 Seq Scan） |
| pgvector_exact | 28,700 | 是 | 9,475.019 | 158.8 MB | 141.683 | 145.714 | 否（全表精确扫描） |
| pgvector_hnsw | 28,700 | 是 | 13,668.017 | 198.0 MB（含 HNSW 39.2 MB） | 1.803 | 2.206 | 是（Index Scan） |

结论与风险：

- pilot 规模（287 blocks）下，内存索引查询亚毫秒到毫秒级，且无新服务；pgvector exact 增加约 1.8 ms/SQL 往返，当前规模没有性能优势。
- 到约 2.87 万行时，内存精确搜索约 21.5–23.0 ms，pgvector exact 约 142–146 ms；启用 HNSW 后约 1.8–2.2 ms，但 HNSW 构建约 13.7 s、索引约 39.2 MB、总表/索引约 198 MB。小表上 PostgreSQL planner 仍倾向 Seq Scan，不能假设建了 HNSW 就自动生效。
- 因此：小项目可先用内存索引；若向量索引需要跨进程/持久化、项目过滤与文档级联清理，并达到万级以上 block，再评估 pgvector + HNSW 及对应镜像/迁移/备份运维。当前证据不支持引入独立向量服务。

#### 2.3 可选 cross-encoder reranker（bge-reranker-base）

| 项 | 实测 | 备注 |
|---|---|---|
| GPU 模型加载（worker wall） | 3,152 ms | float16，max_length=512 |
| GPU 显存峰值 / 进程 RSS 峰值 | 741.8 MB / 2.6 GB | 仅 reranker worker |
| GPU batch=1（64 pairs） | 239.9 ms，3.75 ms/pair，267 pairs/s | 含调用批次切分 |
| GPU batch=8（64 pairs） | 126.6 ms，1.98 ms/pair，506 pairs/s | 本次实测最佳批大小 |
| GPU batch=16 / 32（64 pairs） | 154.3 / 219.6 ms | 本次单运行观测，生产需按硬件复测 |
| GPU 单候选延迟（N=16） | P50=3.04 ms，P95=3.36 ms | worker 内串行 |
| GPU 单 query 重排 20 候选（N=15） | P50=50.3 ms，P95=75.4 ms | `--rerank-pool-k=20` 基准；评测实际 pool=12 时 P50=17.8/P95=74.6 ms |
| CPU 对照（8 pairs，batch=4） | 211.5 ms，26.4 ms/pair，37.8 pairs/s；单候选 P50=33.5 ms；RSS 峰值 1.7 GB | CPU 可运行但延迟明显高，需降池大小或关闭 |

Reranker 是可选组件，不是召回通道；开启时只对融合后的有界候选池重排，保留了关闭/异常回退路径。

#### 2.4 成本口径

- 无远程 API/Token 费用；成本体现在本地 GPU 显存/算力、CPU/RSS、磁盘模型与索引空间、以及新增模型版本/运维管理成本。
- 模型文件大小（本地缓存实测）：Qwen3-Embedding-0.6B 约 1.2 GB，bge-reranker-base 约 1.1 GB；向量维度 1024（float32 约 4 KB/block，另加索引/数据库开销）。
- 若未来使用托管 embedding/reranker，需要单独补充单价、数据驻留和许可审批；本原型未使用托管路径。

### 3. 合成 pilot 对照回归（不是真实语料质量结论）

完整报告：`evaluation/retrieval/reports/retrieval_pilot_v0_p3_hybrid_comparison.{json,md}` 与 `_trace.jsonl`。数据为 `retrieval_pilot_v0`：1 个项目、15 条 query（7 条正证据、8 条无证据）、9 份合成企业材料、135 条 `synthetic_generator` 自动金标；**单项目、合成、无统计独立留出集**，`quality_conclusion_allowed=false`。

| 变体 | Evidence Recall@6 | decisive Recall@6 | Success@6 | MRR | nDCG@6 | FPR@6 | 无证据均候选 | 延迟 P50/P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `bm25_baseline`（P0） | 0.809524 | 0.75 | 0.857143 | 0.557143 | 0.619375 | 0.142857 | 0.75 | 0.81 / 4.48 |
| `bm25_scheme_a`（P2 默认） | 1.0 | 1.0 | 1.0 | 0.714286 | 0.7884 | 0.125 | 0.75 | 1.20 / 4.87 |
| `p3_hybrid_rrf` | 1.0 | 1.0 | 1.0 | 0.714286 | 0.779259 | 0.1875 | 0.75 | 16.61 / 24.60 |
| `p3_hybrid_rrf_no_guard`（拒绝的消融） | 1.0 | 1.0 | 1.0 | 0.714286 | 0.779259 | 0.527778 | 3.75 | 17.03 / 21.00 |
| `p3_hybrid_rrf_rerank` | 1.0 | 1.0 | 1.0 | 0.833333 | 0.883827 | 0.1875 | 0.75 | 35.41 / 93.24 |

- 所有变体引用定位回查率均为 1.0，跨项目候选数均为 0。
- P2 `bm25_scheme_a` 在该 pilot 的 Recall/Success 已达 1.0，存在天花板效应；P3 混合/重排无法在召回上显示增益，只能验证链路、排序变化和回归。
- `p3_hybrid_rrf` 相比 P2 的 MRR 持平、nDCG 略低（0.779 vs 0.788），说明 pilot 上没有可宣称的质量提升。
- `p3_hybrid_rrf_no_guard` 暴露语义召回风险：去掉向量单独候选阈值后，8 条无证据 query 中 4 条（r12/r13/r18_iso45001/r21）各返回 6 个误候选，无证据平均候选数 3.75、FPR 0.528；因此默认保留 `vector_standalone_min_score=0.6` 护栏，并在真实语料上重新校准阈值。
- 可选 reranker 在 pilot 上把 MRR 从 0.714 提到 0.833、nDCG 从 0.788 提到 0.884，但这是 15 条合成 query 的单次排序变化，同时显著增加延迟，**不能据此确认真实语料收益**。
- 延迟分项（实际评测，含 worker IPC）：`p3_hybrid_rrf` 的 query embedding P50 约 15.1 ms、内存向量检索约 0.20 ms；`p3_hybrid_rrf_rerank` 的 rerank P50 17.8 ms、P95 74.6 ms（pool=12），整体 P50/P95 37.6/92.6 ms。多次运行会因共享 GPU 有小幅波动，以报告 JSON 为准。原型目前远低于计划建议的 500 ms P95 参考线，但仍受本机 GPU 共享与进程通信影响，不是生产容量保证。

#### 留出集影子比较状态

- 当前 `retrieval_pilot_v0` 的 `splits.json` 只有一个 `pilot` 分组，没有验证/留出集，因此**尚未完成真实/人工留出集影子比较**。
- 评测脚本已支持 `--split holdout` 与固定配置 hash；等有多项目、人工确认或独立留出的评测集时，应使用同一 query/材料池、同一 top_k、同一评测器运行 `bm25_scheme_a` 与 P3 变体，并比较配对差值与项目级 bootstrap 置信区间。未经该验证不得将 P3 设为默认。

### 4. 回退说明

1. **默认路径不切换**：P3 模块只存在于 `backend/app/services/retrieval/` 与评测脚本，未接入 `AnalysisEngine` 或 API；生产默认仍是 P2 `PRODUCTION_RETRIEVAL_CONFIG = RetrievalConfig.scheme_a_v1()`（见 P2 报告）。不修改数据库 schema、不修改 compose 镜像、不新增独立服务。
2. **组件级降级**：
   - 向量索引构建失败或 embedding 不可用：`HybridEvidenceRetriever` 记录 `vector_error`，跳过向量通道，继续使用基础 BM25/结构化通道；
   - query embedding 超时/抛错：记录 `vector_error`，基础通道照常返回；
   - reranker 加载/推理失败或返回数量不匹配：记录 `rerank_error`，保持融合排序，不中断检索；
   - 彻底回退：设置 `vector_weight=0`、关闭 reranker 或直接使用现有 `EvidenceIndex`（P2 Scheme A），无需清理外部状态。
3. **索引与版本一致性**：PgVectorIndex 原型记录文档 SHA/解析 revision，文档替换/解析版本升级时应重建或调用 `delete_document`/`delete_project` 清理；向量候选必须回到原始 block 做引用回查，不能把 embedding 相似度当作证据正确性。若部署环境没有 pgvector 镜像或运维能力，保持内存索引或 P2 纯内存方案即可。
4. **数据策略回退**：若业务不允许本地 GPU/模型部署或未完成许可审查，关闭 embedding/reranker 特征开关即可回到 P2 方案 A；远程服务在具备独立许可闸门、超时重试、脱敏和数据驻留审查前不提供启用路径。

### 5. 验收状态与下一步

- 已完成：方案 B 原型、三通道融合与上下文/多样性/可选 rerank、local-only 数据策略、P3 单元/评测测试、组件资源与延迟基准、pilot 对照回归、回退说明。
- 进入生产默认路径前仍需：
  1. 多项目真实材料池与人工/领域复核的独立留出集，运行同一评测器完成影子比较并报告置信区间；
  2. 在目标生产硬件上复测 embedding/reranker 延迟与资源，确认 P95/容量/成本门槛；
  3. 数据外发与许可审查、pgvector 镜像/迁移/备份运维评估（若采用持久化向量索引）；
  4. 阈值（尤其 `vector_standalone_min_score`）、融合权重与 reranker 池大小在留出集上冻结后再灰度；若相对 P2 无稳定实质增益，保持 P2 方案 A 为默认。

### 6. 复现命令

```bash
cd /home/blue/code/TenderMind

## 1) 合成 pilot 对照回归（主环境需后端依赖；--ml-python 指向含 torch/transformers 的本地 ML 环境）
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/evaluate_p3_hybrid.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --ml-python /home/blue/anaconda3/envs/doc-hermes/bin/python \
  --report-prefix retrieval_pilot_v0_p3_hybrid_comparison

## 2) 组件资源/延迟基准（pgvector 需先启动临时扩展容器）
docker run -d --name tm-pgvector-bench \
  -e POSTGRES_USER=bench -e POSTGRES_PASSWORD=bench -e POSTGRES_DB=bench \
  -p 55432:5432 pgvector/pgvector:pg16
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/tools/benchmark_p3_components.py \
  --ml-python /home/blue/anaconda3/envs/doc-hermes/bin/python \
  --pg-dsn postgresql://bench:bench@127.0.0.1:55432/bench \
  --report-prefix p3_components_benchmark

## 3) P3 与既有检索/评测测试
cd backend
/home/blue/anaconda3/envs/tendermind/bin/python -m pytest \
  tests/analysis/test_p3_hybrid_retrieval.py \
  tests/evaluation/test_p3_evaluation.py \
  tests/analysis/test_retrieval.py tests/evaluation/test_retrieval_evaluation.py -q
```

说明：`--allow-download` 默认关闭（`local_files_only=True`）。组件基准中的 2,870/28,700 行索引规模是 embedding 复制构造的合成测量，不可用于质量结论；真实/人工留出集评测时只需替换 `--dataset` 并使用相同 `--split holdout`。


## 2. 远程试验计划与命令（SiliconFlow embedding / reranker 首轮试验）

- 状态：首轮远程 reranker 与 embedding 试验已完成；暂停当前 pilot 上的模型扩测和组合试验。P2 Scheme A 继续作为默认检索方案。
- 当前决策：两个远程方案均未显示相对 P2 的可靠质量收益。先完成 reranker 失败案例核查，并准备许可明确、可复核的真实评测样本；满足数据条件后再分别复测排序和召回贡献。
- 重要边界：现有 `retrieval_pilot_v0` 是单项目合成自动金标，且 manifest 中 10 个文档的 `external_provider_allowed` 全部为 `false`。它只适合功能回归和受控相对比较，**不能证明真实语料质量增益**。本次 CLI 覆盖记录不构成真实材料或生产处理的外发许可。

### 1. 环境字段（已写入 `.env.example` 与本地 `.env`）

本地 `.env` 是 Git 忽略文件，已预留以下字段（key 留空，手动填入；不要把真实 key 提交或贴到聊天/日志）：

```dotenv
## 共享 SiliconFlow key；也可在两个 Provider 专用字段单独覆盖
SILICONFLOW_API_KEY=
## 可留空，分别使用共享 key
REMOTE_EMBEDDING_API_KEY=
REMOTE_RERANKER_API_KEY=

REMOTE_EMBEDDING_ENABLED=false
REMOTE_EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1
REMOTE_EMBEDDING_MODEL=Qwen/Qwen3-Embedding-4B
REMOTE_EMBEDDING_DIMENSIONS=
REMOTE_EMBEDDING_TIMEOUT_SECONDS=30
REMOTE_EMBEDDING_MAX_RETRIES=2
REMOTE_EMBEDDING_BATCH_SIZE=16
REMOTE_EMBEDDING_QUERY_INSTRUCTION=

REMOTE_RERANKER_ENABLED=false
REMOTE_RERANKER_BASE_URL=https://api.siliconflow.cn/v1
REMOTE_RERANKER_MODEL=Qwen/Qwen3-Reranker-4B
REMOTE_RERANKER_INSTRUCTION=
REMOTE_RERANKER_TIMEOUT_SECONDS=30
REMOTE_RERANKER_MAX_RETRIES=2
REMOTE_RERANKER_MAX_DOCUMENTS_PER_REQUEST=64
```

说明：

- `*/_ENABLED` 默认 `false`，是防止误触发的显式开关；测试远程 reranker 时设 `REMOTE_RERANKER_ENABLED=true`，测试远程 embedding 时设 `REMOTE_EMBEDDING_ENABLED=true`。
- `REMOTE_EMBEDDING_DIMENSIONS` 留空时请求不传 `dimensions`，由服务端按模型默认维度返回；可填 Qwen3-Embedding-4B 支持的值（如 1024/2560）。同一实验必须固定维度与模型，不能混用不同维度的旧索引/query 向量。
- embedding 请求按 SiliconFlow `POST /v1/embeddings`（`model`、`input`、`encoding_format=float`，可选 `dimensions`）。
- reranker 请求按 SiliconFlow `POST /v1/rerank`（`model`、`query`、`documents`、`top_n`、`return_documents=false`，可选 `instruction`；`Qwen/Qwen3-Reranker-4B` 支持 instruction）。
- query instruction 默认与本地 Qwen3-Embedding 原型一致（`Instruct: ...\nQuery: ...`），可在 `REMOTE_EMBEDDING_QUERY_INSTRUCTION` 或 `--query-instruction` 覆盖；修改后属于配置变更，需记录并重算向量。
- API key 不进入 describe/报告/trace/错误信息；`RemoteProviderConfigurationError` 只提示缺 key 或未启用，不输出 key 内容。

### 2. 先运行不消耗远程额度的单元测试

```bash
cd /home/blue/code/TenderMind/backend
/home/blue/anaconda3/envs/tendermind/bin/python -m pytest \
  tests/analysis/test_p3_remote_providers.py \
  tests/analysis/test_p2_rerank.py \
  tests/evaluation/test_p3_evaluation.py \
  tests/contracts/test_policy_and_config.py -q
```

覆盖：SiliconFlow 请求/响应映射、batch/顺序、usage 统计、429/超时重试、401 安全错误、key 脱敏、独立外发闸门、P2 候选 + reranker 重排与异常回退。`tests/analysis/test_p3_remote_providers.py` 使用 `httpx.MockTransport`，不访问网络。

### 3. 首轮实验结论与当前停测点

首轮实验已按相同 pilot 对照 P2 Scheme A，报告及 trace 保留完整指标和调用记录。

| 试验 | 相对 P2 的观察 | 当前判断 |
|---|---|---|
| Qwen3-Reranker-4B | Recall@6 1.0→0.857，MRR 0.714→0.583，nDCG@6 0.788→0.652；`r17` 多个证据组跌出 top-6；P95 约 627 ms | 先查候选池、输入截断和分数排序。若无实现问题，停止在该 pilot 上扩测 reranker |
| Qwen3-Embedding-4B（2560 维） | Recall@6 1.0→0.857，Joint@6 1.0→0；MRR 没有提升，nDCG 仅有约 0.00045 的微小变化；P95 约 630 ms | 当前没有召回收益信号，不继续扫描模型/权重/维度 |

两项试验均完成 API 调用、用量记录和引用回查等功能验证，报告中的调用均成功。但 15 条 query 的单次运行不能证明服务稳定性或生产 SLA，价格未填时也没有可用的成本结论。

本阶段暂不运行组合组，也不把远程 Provider 接入生产默认路径。恢复质量试验须满足以下条件：

- 有许可明确的真实材料或可信复核标签，且按项目/文档留出评测样本；
- 样本覆盖当前关注的排序失败、语义改写漏召回、OCR/表格、跨文档联合证据和无证据 query；
- reranker 与 embedding 分开对比 P2，固定检索配置和指标口径；只有单项在可信留出集上有稳定收益，才考虑组合试验；
- 外发许可、数据驻留、日志与删除要求适用于对应 Provider。

### 4. 当前推进任务与并行边界

以下工作可并行开展，完成物应提交报告或数据清单，不要求继续调用远程模型。

| 任务 | 工作内容 | 交付物与完成标准 | 依赖 |
|---|---|---|---|
| A. reranker 失败案例核查 | 对 `r17`、`cross_subject` 回看 P2 top-12 候选、金标是否入池、远程原始分数与重排名次；核查 passage 截断、query 拼接和排序方向 | `P3_REMOTE.md`，逐例给出“候选缺失 / 候选在池但分数排序错误 / 输入或实现问题”；若发现实现问题，给出最小修复及仅针对失败例的复跑结果 | 可立即做，使用现有 trace/报告；无需新 API 调用 |
| B. 真实评测样本准备 | 盘点可用材料及逐份外发许可；列出候选 query 和证据定位，优先覆盖业绩、主体一致性、OCR/表格、语义改写、无证据 | 样本清单、许可字段和复核状态明确；未复核样本标为待审，不作为正式金标。先以小批案例形成可复核留出集 | 可与 A 并行；真实材料外发与否按单份许可决定 |
| C. 运行成本与稳定性门槛 | 按真实产品流程拆解索引调用、每 query 调用、超时/重试/限流、P95 和成本核算口径；区分冷启动与稳态 | 一页预算/验收表，填入产品可接受的延迟、失败率、月度调用量和成本上限；在没有预算值时标待定，不伪造结论 | 可并行；可先做静态分析，后续有预算再做合成数据压测 |
| D. P2 线上候选质量跟踪 | 结合 P2 已有错误案例，整理 `r07` 无证据误召回及低排名/错块现象的观测方案，定义可从 trace 统计的字段 | P2 监控/抽样复核建议，包含无证据候选率、决定性证据排名、引用回查失败及按文档类别切片 | 可并行；不依赖远程 API，也不改变 P2 默认策略 |

**建议顺序**：A 与 B、C、D 并行。A 完成后根据根因决定是否做最小代码修复；B 达到可信样本门槛后，再分别安排远程 reranker 和 embedding 对照。C 给出可接受预算后，才做目标明确的稳定性/容量测试。当前不把组合测试列为并行任务。

### 5. 首轮报告与复核入口

- 远程 reranker：`evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_rerank.md`、对应 JSON 与 `_trace.jsonl`。
- 远程 embedding：`evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_embedding.md`、对应 JSON 与 `_trace.jsonl`。
- P2 对照与方案背景：`docs/retrieval/P2_SCHEME_A.md`、`docs/retrieval/P3_REMOTE.md`。

指标只用于描述当前 pilot 的相对变化。Recall@6、MRR、nDCG 和 Joint@6 的变化不能外推为真实材料的质量结论。延迟 P95 基于 15 条 query，包含网络与冷启动影响，只作为后续容量测试的线索。

### 6. 报告字段与成本口径

- `provider_usage.embedding/reranker`：`requests`、`successful_requests`、`failures`、`retries`、`timeouts`、`rate_limit_errors`、`input_tokens`、`output_tokens`、`total_tokens`、`billed_units`、`last_latency_ms`、`last_trace_id`。
- `retrieval_build.embedding_usage`：建索引阶段单独统计（不同于每 query 的 embedding 调用），避免把首次材料索引成本漏掉。
- `estimated_cost_embedding/reranker/total`：仅当传入 `--*-price-per-1m-tokens` 时按响应 `total_tokens`（无则用 input/billed tokens）估算；API 实际计费以 SiliconFlow 账单为准。
- `vector_error_queries` / `rerank_error_queries`：检索时发生并已降级的 query 数；`license_policy.external_processing` 记录外发确认和覆盖文档。
- `quality_conclusion_allowed` 在合成 pilot 上恒为 `false`；远程 API 测试报告不会把 API/延迟测试包装成质量胜负结论。

### 7. 后续质量试验门槛

1. 以项目或文档为单位留出测试样本，避免同一材料同时进入调参集和留出集。
2. 学生初标可用于筛选与提出候选证据；关键证据关系由熟悉业务的复核者确认。没有复核的标签不作为正式质量金标。
3. reranker 与 embedding 分别对比 P2。评估证据 Recall@K、决定性证据召回、MRR/nDCG、无证据误召回、联合证据完成率、引用回查和跨项目隔离。
4. 只有在可信留出样本上出现稳定质量改善，且无证据误召回、引用和隔离不退化时，才进入生产候选评审。
5. 生产候选评审还需通过产品延迟/费用预算，以及 Provider 对应的数据许可、驻留、日志保留和删除要求。
6. 若暂时没有可信标签，可继续做合成数据的功能、稳定性和成本测试，但报告必须标明质量收益未验证。

### 8. 当前代码位置

- 配置：`backend/app/core/config.py`、`.env.example`
- 远程 Provider：`backend/app/services/retrieval/remote_providers.py`
- 外发闸门：`backend/app/services/retrieval/remote_policy.py`、`backend/app/core/policy.py`
- P2 候选 + reranker：`backend/app/services/retrieval/p2_rerank.py`
- 对照评测：`evaluation/retrieval/tools/evaluate_p3_hybrid.py`
- 单元测试：`backend/tests/analysis/test_p3_remote_providers.py`、`backend/tests/analysis/test_p2_rerank.py`、`backend/tests/evaluation/test_p3_evaluation.py`

### 9. 本轮远程 Pilot 实测记录（2026-12-23）

数据：`retrieval_pilot_v0`（1 项目 / 15 query / 9 份合成材料；所有文档 manifest 外发许可为 false，本次通过 `--confirm-external-processing` 由操作者确认测试用途）。全部远程调用均由 SiliconFlow 成功返回：0 次重试、0 次失败、0 次超时、0 次限流。

| 实验 | 变体 | Evidence Recall@6 | decisive Recall@6 | Success@6 | Joint@6 | MRR | nDCG@6 | 无证据均候选 | 延迟 P50/P95 ms | 远程请求 | tokens |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| 对照组 | `bm25_scheme_a` | 1.0 | 1.0 | 1.0 | 1.0 | 0.714286 | 0.7884 | 0.75 | 1.23 / 4.83 | 0 | 0 |
| 远程 reranker | `p2_rerank`（P2 候选池=12 + Qwen/Qwen3-Reranker-4B） | 0.857143 | 0.833333 | 0.857143 | 1.0 | 0.583333 | 0.651525 | 0.75 | 200.81 / 627.26 | 8 | 18,298 |
| 对照组 | `bm25_scheme_a` | 1.0 | 1.0 | 1.0 | 1.0 | 0.714286 | 0.7884 | 0.75 | 1.23 / 6.64 | 0 | 0 |
| 远程 embedding | `p3_hybrid_rrf`（Qwen/Qwen3-Embedding-4B，2560 维，无 rerank） | 0.857143 | 0.833333 | 0.857143 | 0.0 | 0.690476 | 0.788852 | 0.75 | 124.39 / 629.61 | 建索引 18 + query 15 | 4,139 + 1,621 |

- 远程 reranker：`r17` 的多个证据组在重排后跌出 top-6，`iso9001` 相关块从 rank1 降到 rank2；pilot 上 Recall/MRR/nDCG 下降，且 P95 超过 500 ms 参考线。API 链路、usage token、引用回查（1.0）、跨项目隔离（0 候选）正常。
- 远程 embedding：材料建索引 18 个请求耗时约 7.07 s（4139 tokens）；query embedding P50 约 121 ms，首条 query 含建连冷启动约 1.3 s，P95 约 627 ms；跨项目隔离与引用回查正常，但 pilot 上 `cross_subject` 联合证据组未命中，Recall 下降、MRR/nDCG 无实质提升。embedding 模型实际返回 2560 维。
- 结论：当前两个远程方案在合成 pilot 上均未显示相对 P2 的质量改善；按试验规则**未继续运行组合组**，也不进入生产默认路径。需在许可明确、人工/可信标签的真实留出集上复测后再判断；本轮只证明 API 适配、成本/用量记录、超时重试与回退链路可用。
- 报告文件：
  - `evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_rerank.{json,md}` + `_trace.jsonl`
  - `evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_embedding.{json,md}` + `_trace.jsonl`


## 3. 远程 reranker 失败案例复核

- 核查日期：2026-12-23
- 任务：`docs/agent_tasks/P3_TASK_A_RERANK_FAILURE_REVIEW.md`
- 核查范围：`evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_rerank.{md,json,_trace.jsonl}` 与同数据集 P2 `bm25_scheme_a` 对照；重点 `rq_tender001_r17`，补充 `rq_tender001_cross_subject`、`rq_tender001_r18_iso9001`
- 结论边界：仅针对 1 个项目、15 条 query、9 份合成企业材料的合成 pilot 自动金标。**不代表真实语料质量结论**；本次核查未调用任何远程 API，未修改检索实现、配置或生产默认行为。

### 1. 版本、配置与复核方法

#### 1.1 检查对象与版本

| 项 | 值 |
|---|---|
| 数据版本 | `retrieval_pilot_v0`（`status=pilot`，`label_provenance=synthetic_generator`，`quality_conclusion_allowed=false`） |
| 数据规模 | 1 个项目、15 条 query（7 正证据 / 8 无证据）、10 个文档（含 9 份合成企业材料）、135 条自动判断 |
| 报告来源 revision | `25a59953965214f9e769f8139e0855ceaa8df26e` |
| P2 `bm25_scheme_a` 报告配置 hash | `624b123e3d5da85062506191d4cd921da81e0e37a2bf6cad3f5bb74fa244d5a5` |
| P2 策略 hash（`RetrievalConfig.scheme_a_v1()`） | `89d757eb6ae3b753fb6dc360f9ef9b650ce40246ced6911e9cfe77af6535e09c` |
| `p2_rerank` 报告配置 hash | `04d932b8501fda533ccb09903805b5431da3640f47bb1e3e1bf7b89cc662717f` |
| Reranker | `Qwen/Qwen3-Reranker-4B`（provider=`siliconflow_remote`，`external_provider_used=true`，无 instruction，`instruction_sha256` 为空串 hash） |
| 检索设置 | P2 Scheme A、`candidate_pool_k=12`、`top_k=6`、`min_score=0.05`、`max_passage_chars=1200`（代码默认） |
| 远程用量（报告） | 8 次请求 / 8 成功 / 0 失败 / 0 重试，18298 input tokens（仅 8 条有候选的 query 调用 reranker） |

当前工作区实现文件 SHA-256 与报告 `implementation_sha256` 一致，故离线重建与报告行为可对齐：

| 文件 | SHA-256 |
|---|---|
| `backend/app/services/analysis/retrieval.py` | `d0047b7da780d213f409b611fa76edd683106ba6d97423863d367b371c4887e6` |
| `backend/app/services/retrieval/p2_rerank.py` | `735a6453b1ebdc17f32418695d6160d3b10ca680371862e73be8259f537a57a9` |
| `backend/app/services/retrieval/remote_providers.py` | `cbce3550fbba50aa70784fa937a3a2d541f80cf0a1d181c857285e8bde542295` |
| `backend/app/services/retrieval/reranker.py` | `e1402aeee693b9e30662cb74411e8d8638342c5c141e915f1c318d94b5bfff29` |

#### 1.2 复核方法（全部离线）

1. **读取已有报告与 trace**：解析 `p2_rerank_trace.jsonl` 的 30 行记录（2 变体 × 15 query），核对候选计数、`rerank_applied`/`rerank_error`、最终分数降序与 `score_components.rerank` 一致性。`p2_rerank` 对 8 条有候选 query 全部 `rerank_applied=true`、`rerank_error=null`；7 条无候选 query 候选数为 0，按设计不触发 rerank。
2. **离线重建 P2 top-12**：trace 只保留最终 top-6，未保存重排前完整 12 候选与落选候选原始分数。因此使用当前 `EvidenceIndex` + `RetrievalConfig.scheme_a_v1()`，加载缓存冻结块 `data/tmp/retrieval/retrieval_pilot_v0/blocks/*.json` 重建 P2 `top_k=12`；重建策略 hash `89d757eb...` 与报告一致，并用只记录输入、返回常量的本地假 reranker 验证 `P2RerankerRetriever` 实际传入 reranker 的 query 与 passage 集合/顺序；**无任何网络请求**。
3. **金标候选映射**：按 `judgments.jsonl` 中每个正证据组 `spans[].block_ids` 与候选 `block_ids` 求交集，判断“金标证据块是否进入 P2 候选池”及“是否进入最终 top-6”；同时核对 `relevance_grade`、`decision_polarity`、`joint_support`。
4. **实现检查与测试**：检查 `p2_rerank.py` 的 query 拼接、passage 截断、分数方向、稳定排序、截断前是否有后处理；检查 `remote_providers.py` 的响应 index 映射；运行本地 mock 单元测试（不访问网络）。

### 2. 逐 Query 复核结果

#### 2.1 `rq_tender001_r17`（业绩评分：2022-01-01 以来类似业绩案例，以合同签订日为准）

##### 2.1.1 query 输入构造

- `requirement.name`、`requirement.description`、`requirement.source.source_text` 按此顺序拼接，结果长度 131 字符；
- `requirement_name` 与 `requirement_text` 内容相同，因此时间门槛与“以合同签订日为准”重复出现两次；
- `source_text` 为“1 份合同得 2 分，最多得 4 分。”；
- 拼接口径与生产 `Requirement` 检索输入映射一致，未缺关键字段。"2022-01-01"、“以合同签订日为准”均在 query 中；没有 query 截断或字段错位。

##### 2.1.2 金标证据组与候选池

三个正证据组均指向各文档的 `block_0001_0030`：

| 证据组 | 文档 | grade | polarity | 金标 span block | 是否进入 P2 top-12（p2 rank） | 最终 rerank rank | 归类 |
|---|---|---:|---|---|---|---|---|
| `eg_rq_tender001_r17_syn_004` | `syn_004` | 3 | supports | `block_0001_0030` | 是（p2 rank 4、11） | 无（跌出 top-6） | 进入候选池但排序/截断失败 |
| `eg_rq_tender001_r17_syn_005` | `syn_005` | 3 | contradicts | `block_0001_0030` | 是（p2 rank 3、12） | 无（跌出 top-6） | 进入候选池但排序/截断失败 |
| `eg_rq_tender001_r17_syn_006` | `syn_006` | 2 | unknown | `block_0001_0030` | 是（p2 rank 5） | 无（跌出 top-6） | 进入候选池但排序/截断失败 |

离线重建的 P2 top-12 候选顺序（p2 rank 即 `P2RerankerRetriever` 传给 reranker 的候选顺序；分数来自 P2 离线重建，含多样性回填顺序）与最终结果。下表 block ID 省略公共前缀 `block_0001_`；P2 候选顺序沿用 `EvidenceIndex` 多样性选择后回填的顺序，并非纯分数降序，`P2RerankerRetriever` 以该顺序作为 `p2_rank` 与同分稳定 tie-break 顺序：

| P2 rank | 文档 | block_ids | P2 分数 | 含金标 span | 最终 rerank rank / 分数 |
|---:|---|---|---:|---|---|
| 1 | `syn_004` | `0010-0012` | 1.504167 | 否 | 1 / 0.997378 |
| 2 | `syn_005` | `0009-0011` | 1.474643 | 否 | 4 / 0.995238 |
| 3 | `syn_005` | `0029-0030` | 0.817791 | 是 (`syn_005`) | 落选（低于第 6 名阈值 0.84187） |
| 4 | `syn_004` | `0029-0030` | 0.662654 | 是 (`syn_004`) | 落选（低于第 6 名阈值 0.84187） |
| 5 | `syn_006` | `0029-0030` | 0.655188 | 是 (`syn_006`) | 落选（低于第 6 名阈值 0.84187） |
| 6 | `syn_006` | `0000-0002` | 0.552408 | 否 | 落选 |
| 7 | `syn_004` | `0001-0003` | 1.080027 | 否 | 2 / 0.996855 |
| 8 | `syn_005` | `0001-0003` | 0.913243 | 否 | 6 / 0.841870 |
| 9 | `syn_004` | `0000-0002` | 0.560741 | 否 | 3 / 0.996437 |
| 10 | `syn_005` | `0000-0002` | 0.560741 | 否 | 5 / 0.925839 |
| 11 | `syn_004` | `0028-0030` | 0.505377 | 是 (`syn_004`) | 落选 |
| 12 | `syn_005` | `0028-0030` | 0.494908 | 是 (`syn_005`) | 落选 |

关键事实：

- 三个证据块对应的候选**全部进入了 P2 top-12**（分别有 2 个、2 个、1 个候选包含 `block_0001_0030`），不属于候选召回漏证据。
- 最终 top-6 的 6 个候选**均不含 `block_0001_0030`**；被金标命中的 5 个候选全部跌出 top-6。按 P2 顺序稳定排序，p2 rank 3/4/5 的原始 reranker 分数严格低于第 6 名 `0.841870`，rank 11/12 不高于该阈值；trace 未保存落选候选的精确原始分数。
- 基线 P2 Scheme A 在 r17 的 top-6 包含 rank 3/4/5 三个证据块（Recall@6=1.0，first relevant rank=3）；`p2_rerank` 把该 query 的 evidence Recall@6 降为 0。

##### 2.1.3 输入、分数方向、稳定性与后处理核查

- **Passage 截断**：r17 的 12 个候选 `source_text` 长度为 37–441 字符，全部远低于 `max_passage_chars=1200`；记录型假 reranker 收到的 passage 与 `source_text[:1200]` 一致，**无截断**。决定性证据块（`block_0001_0030`）虽含 OCR/纵向散字噪声，但完整位于 390–441 字符的候选文本内；`1200` 截断不是本案例原因。
- **分数与排序方向**：最终候选严格按 rerank 分数降序；trace 中 `score` 与 `score_components.rerank` 一致。代码排序键为 `(-score, p2_index)`，即分数降序、同分保持 P2 原顺序（稳定排序）。r17 无同分导致的反转，方向正确。
- **分组/多样性后处理**：`P2RerankerRetriever` 只在 rerank 前承接 P2 候选池；rerank 后直接按分数稳定排序并 `[:final_top_k]` 截断，**没有再执行分组或多样性后处理**。P2 的多样性已在原检索阶段产生（r17 `diversity_suppressed=7`、`diversity_backfilled=6`），已体现在 P2 rank 顺序中，不是 rerank 后二次排序问题。
- **观察到的排序偏好（证据级，不作因果外推）**：最终 top-6 的高分候选主要是较短的页眉/说明/标签块，文本含合成固定标签式表述（例如“正向匹配样本”“日期不匹配样本”或“说明：用于测试……”等短块）；含真实表格字段（合同签订日期、项目名称、供应商等）且包含金标 span 的长块被排到 0.84 以下。即使是标注为“日期不匹配样本”的负向变体短块也获得了约 0.995 的高分，说明失败不区分 supports/contradicts 极性，而是 reranker 在该合成文本上对“短摘要/标签块”与“含 OCR 噪声的表格证据块”的打分偏好。该现象很可能与合成材料的人为标签/噪声分布有关，不能外推为真实语料上的模型能力判断。

#### 2.2 `rq_tender001_cross_subject`（同一投标主体名称与统一社会信用代码一致性）

- 正证据组为联合组 `eg_cross_subject_conflict`（`joint_support=true`，需要 `syn_001` 的 `block_0001_0028` 与 `syn_006` 的 `block_0001_0030` 同时命中）。两个证据候选均进入 P2 top-12：p2 rank 6（`syn_001`, `0027-0028`）与 p2 rank 3（`syn_006`, `0029-0030`）。
- 最终 top-6 中两者都保留：`syn_001` 由 p2 rank 6 升至最终 rank 2（rerank 0.964298）；`syn_006` 由 p2 rank 3 降至最终 rank 4（rerank 0.583575）。联合证据组在 rank 4 完整命中；基线 P2 为 rank 6。该 query 的错误案例 `low_rank first relevant candidate rank=4` 是相对基线的排序改善，**无漏召回、无候选缺失**。
- input 拼接 84 字符，包含主体名称/统一社会信用代码/营业执照等字段；候选 passage 长度 13–456 字符，均未触发 1200 截断。Reranker 把 grade 1 上下文候选中的部分降出 top-6，但主正证据联合组完整保留，不构成本次漏证据问题。

#### 2.3 `rq_tender001_r18_iso9001`（ISO9001 质量管理体系认证）

- 正证据组 `eg_rq_tender001_r18_iso9001_syn_002`（grade 3，spans `block_0001_0001` 与 `block_0001_0031`）在 P2 池中有 4 个候选命中：p2 rank 1、2、4、5。P2 池只有 7 个候选（小于 `candidate_pool_k=12`，无更多合格块）。
- 最终 top-6：p2 rank 4 的 `syn_002` `0001-0003`（含 `block_0001_0001`）升至最终 rank 2（0.941838）；p2 rank 2 的 `0030-0031`（含 `block_0001_0031`）降至最终 rank 5（0.798283）。正证据仍在 top-6 内，**无漏召回**；但首个相关候选由基线 rank 1 降为 rank 2（`low_rank`，MRR 1.0→0.5），属于轻度排序退化：p2 rank 3 的短块 `0007-0009` 获最高 rerank 分数 0.996158。
- query 拼接 69 字符，候选 passage 长度 32–364 字符，全部未截断。无实现层排序错误。
- `cross_subject` 与 `r18_iso9001` 同样按 `name → description → source_text` 拼接。

### 3. 根因分类汇总

| Query | 金标候选是否进入 P2 top-12 | 最终 top-6 | 根因分类 |
|---|---|---|---|
| `rq_tender001_r17`（3 个正组） | 是（p2 rank 3/4/5，另有 11/12） | 3 组全部未命中 | **进入候选池但排序/截断失败**：reranker 将全部含金标 `block_0001_0030` 的候选排在 6 个非证据候选之后，最终截断导致丢失；非候选召回缺失，非 passage 截断，非排序实现错误 |
| `rq_tender001_cross_subject` | 是（联合组两个文档 p2 rank 3/6） | 两文档均在 top-6（rank 4 联合完成） | 无漏证据；排序由基线 rank 6 改善为 rank 4 |
| `rq_tender001_r18_iso9001` | 是（p2 rank 1/2/4/5） | 命中 rank 2（以及 rank 5） | 无漏证据；首个相关候选由 rank 1 降至 rank 2，轻度排序退化 |

**核心根因**：本轮 pilot 的 Recall 下降不是候选池漏证据，也不是 query/passage 截断或 Provider 映射/排序 bug。`r17` 的所有金标证据候选都已进入 P2 top-12，但远程 `Qwen3-Reranker-4B` 在合成材料文本上给短标签/摘要/说明块（不含决定性表格 span）打了约 0.84–0.997 的高分，而给包含真实合同表格证据（`block_0001_0030`）的候选打分低于 `0.84187`，使全部 `r17` 金标候选在最终截断时跌出 top-6。`cross_subject` 保持联合命中，`r18_iso9001` 只是首位排序轻度下调。合成材料中的人为标签词和表格 OCR 噪声很可能是该排序偏好的重要来源，但无法据此推断真实语料或模型整体能力。

### 4. 实现缺陷检查结论

**未发现可复现的实现缺陷；不需要最小代码修复。**依据：

1. **输入构造**：`p2_rerank.py` 使用 `requirement.name`、`requirement.description`、`requirement.source.source_text` 拼接 query，字段齐全；`r17` 中 name/description 重复属于数据本身，无字段错位。
2. **截断**：三例目标 query 的所有 P2 候选 passage 长度均 ≤456 字符，远低于 1200，无截断。
3. **稳定排序与截断**：`p2_rerank.py` 对每个候选保留原始索引，排序键 `(-score, index)` 正确实现降序 + 同分稳定；排序后直接 `[:top_k]`，无隐藏的分组/多样性二次重排。trace 中最终 top-6 顺序全部符合分数降序，分数与 `score_components.rerank` 一致。
4. **Provider 响应映射**：`remote_providers.py` 的 `SiliconFlowReranker._score_chunk` 按响应 `index` 将 `relevance_score` 映射回原始 passage 顺序，拒绝越界、重复和缺失 index；`score_pairs` 分块按原文顺序拼接，`score_pairs_batch` 也按原输入下标放回分数。响应中结果顺序与输入不同也不会错配。
5. **测试**：在 `backend/` 下运行 `pytest tests/analysis/test_p2_rerank.py tests/analysis/test_p3_remote_providers.py -q`，8 passed；覆盖乱序响应 index 映射、rerank 排序方向、失败回退与原项目隔离，全部使用本地假 Provider / `httpx.MockTransport`，无远程请求。
6. **未变更行为**：本次核查没有修改任何代码、配置、报告默认或生产默认 Provider；P2 `bm25_scheme_a` 仍是生产默认。

### 5. 局限与仍无法判定的部分

- 现有 trace/JSON **不保存重排前完整候选池及落选候选的原始 remote 分数**，只保留最终 top-6 及其分数。因此落选候选的精确原始分数无法从现有产物取得；报告仅能给出“低于/不高于第 6 名阈值 `0.84187`”的证据边界。为遵守任务约束，本次未重放远程 API 获取该数值。
- Reranker 的内部注意力/归因不可见；“偏好短标签/摘要块、忽略表格证据”是基于保留的 top-6 分数、P2 池构成和离线输入文本的观察性结论，不能证明唯一因果机制，也不能区分是合成标签短路、表格 OCR 噪声还是模型本身对表格的排序弱点。
- 本 pilot 只有 1 个项目、15 条 query、合成自动金标，且 10 个文档 `external_provider_allowed` 均为 `false`（原远程试验依赖 CLI 确认覆盖）；不能据此得出真实材料上的质量、许可或成本结论，延迟仅作原型观测。
- 无法判定真实语料上远程 reranker 是否会有类似退化，也无法仅凭本轮 pilot 判断 reranker 是否值得继续投入；`r18_iso9001` 的轻度排序下降和 `cross_subject` 的联合组保持命中只说明本 pilot 存在混合案例，不构成统计收益结论。

### 6. 后续建议

1. **停止在当前合成 pilot 上继续调 reranker**：不要新增模型、扫描候选池大小、调 instruction 或权重网格；当前 pilot 的 `r17` 失败由合成文本上的模型排序偏好解释，继续在该样本上调参无法得到可泛化结论。
2. **保持 P2 Scheme A 默认不变**：生产默认继续 `bm25_scheme_a`，远程 reranker 不接入默认路径。
3. **优先补齐可信真实/复核数据**：按许可逐份确认可外发材料，建立按项目/文档留出的真实评测样本（覆盖业绩、主体一致性、表格/OCR、改写与无证据 query），再用固定配置分别复测 reranker；只有真实留出集上看到稳定收益且通过延迟/成本/数据驻留门槛，才考虑后续方案。
4. **可选的后续可观测性改进（非本次修复）**：未来评测 trace 可额外保留重排前候选快照和全部 reranker 原始分数；这不改变检索行为，但能避免下次核查只能靠离线重建和阈值反推。本次未实施该改动。


## 4. 成本与可靠性门槛

- 任务：Agent 任务 C（远程检索 Provider 成本与稳定性门槛）；Agent 任务 G（2026-12-23，零额度 mock/单元测试可靠性补齐）
- 状态：任务 C 静态代码与首轮报告分析完成；任务 G 已补齐本地 mock/单测覆盖并修复下述响应校验/统计并发缺陷；**全程未调用任何远程 API，未发送任何真实/合成材料，未变更默认 Provider 开关、模型选择或默认配置**
- 适用模型：`Qwen/Qwen3-Embedding-4B`（embedding）、`Qwen/Qwen3-Reranker-4B`（reranker），默认 endpoint 为 `https://api.siliconflow.cn/v1`
- 数据基线：`evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_rerank.{json,md}` 与 `retrieval_pilot_v0_p3_remote_embedding.{json,md}`（生成于 2026-12-23，`retrieval_pilot_v0`，单项目、15 条 query、合成自动金标）
- 重要边界：首轮 pilot 的延迟、零错误、token 数只用于**口径校准与测试设计**，不能当作生产 SLA、稳定性结论、质量结论或产品预算。

### 1. 当前代码调用路径与请求计数口径

#### 1.1 当前产品默认路径：0 次远程调用

- `AnalysisEngine.analyze_with_diagnostics` / `match_requirements`（`backend/app/services/analysis/engine.py`）只构造 `EvidenceIndex`，使用 `PRODUCTION_RETRIEVAL_CONFIG = RetrievalConfig.scheme_a_v1()` 做 BM25Plus + 结构化特征检索。
- `_match_requirements` 对每个要求调用 `index.search(...)`；`RequirementCategory.submission` 在检索前直接走确定性路由，不触发检索。
- **当前 `backend/app` 生产路径没有创建或调用 `remote_providers.py` 中的远程 embedding/reranker，也没有接入 `HybridEvidenceRetriever` / `P2RerankerRetriever`**。远程 Provider 只在 `evaluation/retrieval/tools/evaluate_p3_hybrid.py` 与测试中使用。
- 安全开关（`backend/app/core/config.py`）：
  - `REMOTE_EMBEDDING_ENABLED=false`、`REMOTE_RERANKER_ENABLED=false` 默认关闭；未启用或缺少 key 时 `create_remote_embedding_provider` / `create_remote_reranker` 在发网络请求前抛 `RemoteProviderConfigurationError`。
  - key 支持 `SILICONFLOW_API_KEY` 共享，或 `REMOTE_EMBEDDING_API_KEY` / `REMOTE_RERANKER_API_KEY` 覆盖；不写入 describe/报告/trace/错误信息。
  - 外发闸门 `ensure_remote_processing_gate`（`backend/app/services/retrieval/remote_policy.py`）在评测工具中按“每个涉及文档的外发许可” fail-closed；仅当显式传入 CLI 确认时才覆盖 manifest 的 false。该闸门目前属于**评测路径**，不是生产接入完成证明。

#### 1.2 P3 原型/评测路径的调用链（若未来接入产品）

| 阶段 | 代码位置与行为 | 远程请求/批处理口径 |
|---|---|---|
| 材料建索引（建向量） | `HybridEvidenceRetriever.__init__` → `_build_vector_index` → `embedder.embed_documents([block.text for block in missing])`；`collect_material_blocks` 只收集企业材料（非 tender 文档）的非空 block | `SiliconFlowEmbeddingProvider._embed_raw` 按 `batch_size`（默认 16）顺序切批，**每批 1 次 `POST /v1/embeddings`**；总逻辑请求 `ceil(B / batch_size)`，B 为本次缺失/待重建 block 数。无批间并发，失败会中断整次 build（此前批次 token 不退还） |
| 评测工具的一次性建索引 | `evaluate_p3_hybrid.py` 在 variant 循环前对全部材料 block 调 `embed_documents` 一次，记录到 `retrieval_build.embedding_usage` / `block_embedding_seconds`；随后把 `precomputed_embeddings` 传给 `HybridEvidenceRetriever`，因此常规 `index_stats.embedding_seconds` 可为 0.0，不应误读为没有远程索引成本 | 与 query embedding 分开统计；本次 embedding pilot 为 18 次请求 / 4,139 tokens（287 blocks，batch=16） |
| query embedding | `HybridEvidenceRetriever.search_with_trace` 对每个通过空 token 检查的 requirement 调 `embedder.embed_query(query)`；query 由 `requirement.name + description + source.source_text` 拼接，远程 Provider 在非空 `query_instruction` 时加 `Instruct: ...\nQuery: ...` 前缀 | `embed_query` 每次都走 `_embed_raw([formatted_query])`，**每条 retrieval query 恰好 1 次逻辑请求**；`batch_size` 不适用于 query，query 之间串行。没有跨 query 合批 |
| reranker | `P2RerankerRetriever.search_with_trace` 在 P2 候选非空时调 `reranker.score_pairs(query, passages)`；`HybridEvidenceRetriever` 在融合/上下文/多样性后 `selected` 非空且配置了 reranker 时同样调用。passage 按 `max_passage_chars`（两处默认 1200 字符）截断，query 不截断 | `SiliconFlowReranker.score_pairs` 按 `max_documents_per_request`（默认 64）切块，每块 1 次 `POST /v1/rerank`。默认候选池 `rerank_pool_k`/`candidate_pool_k` ≤ 20（评测 variant 实测 pool=12），均 ≤ 64，因此**每个有候选的 query 恰好 1 次逻辑请求；无候选 query 为 0 次**。`score_pairs_batch` 存在但两个检索器都未调用 |
| 本地/稳态后处理 | 向量检索（`InMemoryVectorIndex` 或注入的 `PgVectorIndex`）、RRF、上下文扩展、多样性、引用回查均在本地完成 | 不产生远程调用；当前 `PgVectorIndex` 不是默认产品存储，仅原型/基准使用 |
| 异常回退 | embedding 建索引或 query embedding 抛错：`HybridEvidenceRetriever` 捕获并记录 `vector_error`，跳过向量通道，保留 BM25/结构化通道；reranker 抛错：捕获并记录 `rerank_error`，保留融合/P2 排序 | 回退发生前已经发生的请求/重试 token 仍需计费；回退本身不产生额外远程请求（除已配置的重试外） |

#### 1.3 统计字段与“请求数”口径（重要）

`_ProviderStats`（`remote_providers.py`）与报告字段定义：

| 字段 | 代码口径 |
|---|---|
| `requests` | **实际 HTTP 尝试次数**，包含重试；一次逻辑请求重试 2 次即可能计 3。pilot 重试为 0，因此本次 `requests` 恰好等于逻辑请求数 |
| `successful_requests` | `_post_json` 取得 HTTP 200 且解析为 JSON object 后加 1；**在调用方检查 embedding 条数/维度/零向量或 rerank 结果完整性之前**，因此畸形响应可能已计入 successful，同时检索器记录 `vector_error` / `rerank_error` |
| `failures` | 失败 HTTP 尝试累计：超时、传输错误、429、5xx、其他 4xx、无效 JSON/非对象；**调用方后置校验失败（条数不符、缺 index、零向量、维度变化等）不会回填到 provider failures** |
| `retries` | 发起的重试次数（`max_retries` 默认 2，总尝试最多 3）；重试对象为超时、传输错误、429、5xx；除 429 外的 4xx 不重试 |
| `timeouts` / `rate_limit_errors` | 按**失败尝试**累计的超时次数 / 429 次数，不是按逻辑请求计数 |
| `input_tokens` / `output_tokens` / `total_tokens` / `billed_units` | 从成功响应 `usage`（优先）或 `meta.tokens/billed_units` 提取并累计；代码把 extract 得到的第三值（total 或 billed 输入）记入 `billed_units`；pilot output 均为 0 |
| `last_latency_ms` | **最后一次 HTTP 尝试**的墙钟耗时（`finally` 中记录），不包含重试退避 sleep，也不是整次逻辑调用耗时 |
| `last_trace_id` | 响应头 `x-siliconcloud-trace-id`（若有），用于向 Provider 核对；不包含 key 或原文 |
| 报告估算成本 | 仅当 CLI 传入 `--embedding-price-per-1m-tokens` / `--reranker-price-per-1m-tokens` 时计算；token 取值优先级 `total_tokens → billed_units → input_tokens`；pilot 未传单价，报告中 `pricing` 与全部 `estimated_cost_*` 为 `null` |

重试与退避（代码事实，非 SLA）：`_post_json` 在 `max_retries=2` 时最多尝试 3 次；`retry_backoff_seconds=0.5`，退避 `0.5s, 1.0s`；**当前不读取/不遵循 `Retry-After`**，429 与 5xx 使用同一固定指数退避；每次尝试独立受 `timeout_seconds=30` 约束。因此默认配置下单逻辑请求全超时理论耗时上界约 `3 × 30s + 1.5s ≈ 91.5s`，在等待重试期间不会提前降级。是否接受此上界必须由产品/运维确认。

#### 1.4 首次建索引、重建与每次分析增量成本的分界

| 成本类别 | 触发时机 | 请求/计费口径 | 当前实现的限制 |
|---|---|---|---|
| 首次建索引 | 项目材料首次建立向量索引 | 每个项目 `ceil(B / 16)` 次逻辑请求、`B × L_b` tokens；一次性（可跨多次分析摊销） | `HybridEvidenceRetriever` 构造时只有在传入完整 `precomputed_embeddings` 时才不重复远程调用；生产需外层持久化向量 |
| 全量重建 | 文档内容/文件替换（`document_sha256` 变化）、解析版本变化（`parse_revision`）、embedding 模型/维度/query instruction 变化、索引丢失或损坏、重建策略触发 | 对当前项目全部 B blocks 重新 embedding：`ceil(B / 16)` 次请求、`B × L_b` tokens | `PgVectorIndex` 有 `document_sha256`/`parse_revision` 字段和 `delete_document`/`delete_project` 钩子，但没有产品级重建调度；模型/维度/instruction 变化必须清空旧向量（维度不同不能混用） |
| 增量更新 | 仅新增/替换少量材料且索引支持局部写入 | 若只 embedding 变化/新增的 `B_inc` 个 block：`ceil(B_inc / 16)` 次请求、`B_inc × L_b` tokens | **当前代码没有自动增量 upsert 流程**；`HybridEvidenceRetriever` 可复用调用方传入的 `precomputed_embeddings` 跳过未变化 block，`InMemoryVectorIndex`/`PgVectorIndex` 需重建或外部维护；产品接入前必须明确 |
| 后续每次分析增量 | 索引版本可复用时，每个项目一次分析中的检索 | `Q` 次 query embedding 请求 + 每个非空 rerank 候选池 `ceil(p_j / 64)` 次请求；无索引重建 | 若每次分析都新建 retriever 且不含缓存/precomputed embeddings，则每次分析还会重复全量建索引（成本按 `A` 倍增），必须避免 |

**评审时必须同时核对报告口径**：`retrieval_build.embedding_usage` 是建索引，`variants.*.provider_usage.embedding` 是 query embedding，`variants.*.provider_usage.reranker` 是 reranker；三者不能合并成一个“embedding 请求数”。

---

### 2. 首轮实测值与数据质量限制

#### 2.1 首轮实测值（2026-12-23，`retrieval_pilot_v0`）

数据范围：1 个合成项目、15 条 query（7 条正证据、8 条无证据）、10 个文档（`tender_001` + 9 份合成企业材料），材料共 287 个 block；所有 10 个文档 manifest 的 `external_provider_allowed` 均为 `false`，本次通过 CLI `--confirm-external-processing` 覆盖用于受控合成测试。该覆盖**不是**生产外发许可。

| 指标 | 远程 reranker 试验（`p2_rerank`） | 远程 embedding 试验（`p3_hybrid_rrf`） | 来源/核对 |
|---|---:|---:|---|
| 远程逻辑请求（无重试时 = attempts） | reranker：**8**（15 条 query 中 8 条有 P2 候选池；7 条候选为空不调用） | 建索引：**18**（`ceil(287/16)`；计为 `retrieval_build`）<br>query embedding：**15**（15 条 query 各 1 次）<br>合计：33 | 报告 JSON `provider_usage.reranker.requests=8`；`retrieval_build.embedding_usage.requests=18`；`provider_usage.embedding.requests=15`；与 Markdown 表格一致 |
| 重试 / 失败 / 超时 / 429 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0（建索引与 query 均同） | 两报告 JSON |
| tokens（input=total=billed） | **18,298**（output 0） | 建索引 **4,139** + query **1,621** = **5,760**（output 0） | 报告 JSON；与 Markdown 一致 |
| 平均 token 强度（派生） | 2,287.25 tokens/请求；候选池合计 64（6,7,9,6,12,7,5,12），均值 8 候选/请求；约 285.9 tokens/候选（含重复 query 开销） | 索引约 14.42 tokens/block、约 229.9 tokens/索引请求（均值）；query 约 108.07 tokens/query | 由 JSON/trace 与总量派生，非报告独立字段 |
| 延迟 P50 / P95（报告主表口径） | 总延迟 **200.81 / 627.257 ms**；rerank 阶段 **198.45 / 617.484 ms**（15 条 query 均计入，其中 7 条无候选的 rerank_ms=0） | 总延迟 **124.385 / 629.613 ms**；query embedding **121.308 / 627.403 ms**；向量检索 **0.602 / 3.414 ms** | 报告 JSON `latency_breakdown` 与 Markdown；`percentile` 为线性插值 |
| 延迟细分（trace 派生，供识别冷启动/样本偏差） | 8 次实际 rerank 调用：P50 **276.292 ms** / P95 **766.838 ms**；范围 198.45–916.19 ms | 首条 query（`r01`）**1,292.2 ms**；其余 14 条 query embedding P50 **120.16 ms** / P95 **238.14 ms**，最大 342.49 ms | 由 `*_trace.jsonl` 逐 query `query_embedding_ms` / `rerank_ms` 计算 |
| 建索引耗时/请求 | 不适用（该变体无 embedding） | `retrieval_build.block_embedding_seconds=7.0747 s`；`last_latency_ms=1,654.048`；18 次请求平均约 393 ms/请求（派生），无逐请求 trace | 报告 JSON；`variants.p3_hybrid_rrf.index_stats.embedding_seconds=0.0` 是因为使用了 precomputed embeddings |
| 记录维度/用量特征 | 模型 `Qwen/Qwen3-Reranker-4B`；`batch_size=64`；`timeout=30s`；`max_retries=2` | 模型 `Qwen/Qwen3-Embedding-4B`；实测维度 **2560**；`batch_size=16`；`timeout=30s`；`max_retries=2` | 报告 `retrieval_config` / `index_stats`；无维度参数传入时服务端返回 2560 维 |

**报告核对结论**：Markdown 表格与 JSON 的请求数、token 数、重试/失败计数、延迟主值一致（Markdown 四舍五入到 2–3 位小数）。但以下口径差异必须在复核时保留：

1. `p2_rerank` 的 P50/P95 统计了全部 15 条 query（7 条无候选、耗时约 0.8–5.9 ms），不是“实际发生 rerank 的 8 次调用”的延迟；按 8 次非空调用重算为 P50 276.292 ms / P95 766.838 ms（线性插值）。
2. embedding 的 P95 **627.403 ms 受首条 query 1,292.2 ms 影响很大**：从 trace 可见另有一条 342.49 ms 偏大值，其余多在 89–182 ms；报告/计划把这归因为首条 query 建连/冷启动，但现有记录没有逐请求连接状态和请求日志，无法严格区分建连、Provider 排队/预热与网络抖动。索引构建只有 18 次请求总耗时 7.0747 s 与最后尝试延迟，**没有逐批次延迟**，无法把索引建连冷启动和稳态拆开。
3. reranker 没有独立的冷启动标记；trace 只有每个 query 的 `rerank_ms`，第 1 次非空调用（r01）为 365 ms，但无法从现有聚合统计确认连接复用状态。
4. Provider 仅在成功响应后记录 token；`last_latency_ms` 只反映最后一次尝试，且 `successful_requests` 早于响应语义校验（见 1.3），因此不能把 `failures=0` 等同于“所有响应都通过语义校验”（pilot 中 `vector_error`/`rerank_error` 确实为 0，但这是独立字段）。
5. 报告 `provider_usage` 没有逐请求 token 明细，reranker 的 tokens/候选（约 285.9）是总量除以候选池总数得到的**推算均值**，不是逐请求实测。
6. 样本仅 1 个项目、15 条 query、8 次 rerank 实际调用；P50/P95 抽样波动大，且为单次串行运行；不能作为容量/稳定性/生产延迟依据。
7. 首轮只使用短小的合成块（报告材料块合计 5,929 字符 / 287 block，平均约 20.7 字符/块，若按空 block 剔除后略有差别）；未覆盖长材料、长 query、超长候选池、并发、429 风暴、5xx、部分批次失败等边界。
8. 原始报告未传单价，故所有 `estimated_cost_*` 为 `null`；本文第 3–4 节补充单价参数与公式，属于**基于公开标价的分析计算**，不是 Provider 实际账单。

---

### 3. 参数化成本模型（可复算）

#### 3.1 参数定义

下表区分“pilot 观测锚点”与“产品/运维待填参数”；pilot 锚点仅用于验证公式，不应直接当作预算规模。

| 符号 | 含义 | 单位 | 来源/当前值 |
|---|---|---|---|
| `P_active` | 活跃项目数（一个月内发生分析/检索） | 项目 | **待产品/运维确认** |
| `P_new` | 当月首次建索引的新项目数 | 项目 | **待产品/运维确认** |
| `M` | 每项目企业材料数 | 份/项目 | **待产品/运维确认** |
| `B_doc` | 每份材料平均非空 block 数 | blocks/份 | **待产品/运维确认** |
| `B = M × B_doc` | 每项目平均待索引 block 数 | blocks/项目 | **待产品/运维确认**；pilot 合计 287（9 份材料） |
| `Q` | 每个项目一次分析触发检索的 requirement/query 数（排除 submission 确定性路由和空 token early return） | query/分析 | **待产品确认**；pilot 15 |
| `A` | 每项目每月分析次数 | 次/项目/月 | **待产品/运维确认** |
| `f_rb` | 每项目每月全量重建次数（若按年给 `f_year`，换算 `f_rb=f_year/12`；若按分析比例 `r`，换算 `f_rb=r×A`） | 次/项目/月 | **待运维确认** |
| `B_inc_month` | 全平台每月因新增/替换材料产生的增量 blocks（有增量索引时） | blocks/月 | **待产品/运维确认**；当前实现无自动增量路径 |
| `L_b` | 每个 block 的平均 embedding 输入 tokens（按 Provider 响应 usage，含模型 tokenizer 差异） | tokens/block | pilot 观测均值 `4,139/287 ≈ 14.42`；真实材料**待测** |
| `L_q` | 每条 query embedding 请求平均输入 tokens（含 instruction 前缀） | tokens/query | pilot 观测均值 `1,621/15 ≈ 108.07`；真实 query **待测** |
| `Q_rr` | 一次分析中进入 reranker 且候选池非空的 query 数 | query/分析 | **待报表/压测**；pilot 8/15 |
| `p_j` | 第 j 条进入 reranker 的 query 的候选数（受 `rerank_pool_k` 上限约束；`HybridRetrievalConfig` 默认 20，评测 variant/P2 默认 12） | 候选/请求 | pilot `p=[6,7,9,6,12,7,5,12]`，合计 64，均值 8 |
| `K_pool` | 每次 rerank 请求平均候选数 | 候选/请求 | `= (Σ p_j)/Q_rr`；pilot 8 |
| `L_rq` / `L_rp` | rerank query 平均 tokens / 每个候选 passage 平均 tokens | tokens | 报告无拆分；可用 `L_rr = L_rq + K_pool × L_rp` 合并测量 |
| `L_rr` | 每次 rerank 请求平均总输入 tokens | tokens/请求 | pilot 观测均值 `18,298/8 = 2,287.25`（含重复 query 开销；真实长度**待测**） |
| `b_emb` | embedding 批大小 | 文本/请求 | 代码/配置默认 16（`RemoteEmbeddingBatchSize`，可配 1–256） |
| `b_rr` | rerank 单请求最大文档数 | 候选/请求 | 代码/配置默认 64（`remote_reranker_max_documents_per_request`，可配 1–512） |
| `C` | 并发量（同时在途远程请求数） | 并发请求 | 当前代码为同步串行，`C=1`；产品目标并发 **待运维确认** |
| `p_retry_emb(C)`, `p_retry_rr(C)` | 在并发 C 下单次 HTTP 尝试失败概率（超时/429/5xx/传输错误） | 概率 | **待压测/运维确认**；pilot 为 0 但无统计意义 |
| `α_emb(C)`, `α_rr(C)` | 计费尝试放大系数；默认取 1.0（只按成功响应 tokens 计），保守预算可取 `1 + p + p²`（`max_retries=2` 时最多 3 次尝试） | 倍率 | **待 Provider 账单/合同确认失败重试是否计费**；pilot 为 1.0 |
| `price_emb`, `price_rr` | 每百万输入 tokens 单价 | CNY / M tokens | 2026-12-23 官方页面核验：均为 **0.14 CNY / M tokens**；见第 4 节，可参数覆盖 |
| `N_life` | 同一向量索引版本在其生命周期内服务的分析次数 | 次/index version | **待产品/运维确认**（决定索引摊销） |
| `C_other` | 其他成本（pgvector/数据库、计算、监控、日志存储、出网等） | CNY/月 | **待运维核算**，不含在 token 公式内 |

#### 3.2 请求数与 token 数公式

```text
B = M × B_doc

## 逻辑请求数（未计重试 attempts）
R_idx_full     = ceil(B / b_emb)                              # 每项目一次全量建索引/重建
R_idx_inc      = ceil(B_inc / b_emb)                          # 增量新 block（若实现增量 upsert）
R_q_analysis   = Q                                            # 每条 retrieval query 1 次，无跨 query 合批
R_rr_analysis  = Σ_{j=1..Q} [p_j > 0] × ceil(p_j / b_rr)      # 默认 p_j ≤ 12/20 ≤ 64，通常 = Q_rr
R_analysis     = R_q_analysis + R_rr_analysis                 # 不含已摊销/复用的建索引

## 原始 token 数（基于 Provider 成功响应 usage 的平均值）
T_idx_full     = B × L_b
T_idx_inc      = B_inc × L_b
T_q_analysis   = Q × L_q
T_rr_analysis  = Σ_{j: p_j>0} (L_rq_j + p_j × L_rp_j) ≈ Q_rr × L_rr
T_analysis     = T_q_analysis + T_rr_analysis

## 若考虑重试/失败尝试的预算上界（p 为单次尝试失败概率，最多尝试 max_retries+1 次）
E_attempts(p)  = 1 + p + p^2                                  # max_retries=2 时；一般 = Σ_{k=0..max_retries} p^k
α(C)           = 1.0（仅成功响应计费时）
                 ≈ E_attempts(p(C))（保守上界；失败尝试也计费时）
```

pilot 代入校验：

- `R_idx_full = ceil(287 / 16) = 18`；`T_idx_full = 287 × 14.42 ≈ 4,139 tokens`（与报告一致）。
- `R_q_analysis = 15`；`T_q_analysis = 15 × 108.07 ≈ 1,621 tokens`（与报告一致）。
- `p_j > 0` 共 8 条，`p_j` 均 ≤ 12 ≤ 64：`R_rr_analysis = 8`；`T_rr_analysis = 18,298 tokens ≈ 8 × 2,287.25`（与报告一致）。
- **远程 embedding 的索引请求与 query 请求分开统计**：18（索引）与 15（查询）；reranker 8 次单独统计，不并入任一 embedding 计数。

#### 3.3 单位成本公式

```text
C_idx_full       = T_idx_full × α_emb(C) × price_emb / 1_000_000
C_idx_inc        = T_idx_inc  × α_emb(C) × price_emb / 1_000_000
C_q_analysis     = T_q_analysis × α_emb(C) × price_emb / 1_000_000
C_rr_analysis    = T_rr_analysis × α_rr(C) × price_rr / 1_000_000

## 索引摊销（同一索引版本、不因每次分析重建时）
C_idx_amortized_per_analysis = C_idx_full / N_life
C_idx_amortized_per_query    = C_idx_full / (N_life × Q)

## 单次分析增量成本（索引摊销后）
C_analysis = C_idx_amortized_per_analysis + C_q_analysis + C_rr_analysis

## 单条 query 的平均增量成本（不含/含摊销）
C_per_query_inc   = (C_q_analysis + C_rr_analysis) / Q
C_per_query_total = (C_idx_amortized_per_analysis + C_q_analysis + C_rr_analysis) / Q
```

**索引成本如何摊销**：首次/重建 `C_idx_full` 是按项目级的固定成本，除以该索引版本有效期内复用的分析次数 `N_life`（或总 query 数 `N_life × Q`）得到每次分析/每条 query 的摊销额。`N_life` 越大，建索引对单次分析成本影响越小；但以下任一变化会使旧向量失效并要求全量重建（`N_life` 从头计算）：文档内容 SHA 变化、`parse_revision` 变化、embedding 模型变化、输出版本/维度变化、query instruction hash 变化、索引损坏。若当前原型每次分析都重新构造 retriever 且未传缓存向量，则实际每次分析都支付一次 `C_idx_full`（等价 `N_life=1`），必须在产品设计里避免或计入成本。

用第 4 节核验单价 `0.14 CNY/M tokens` 和 pilot 建索引/query tokens 做摊销算术（**只是样本算术，不是生产报价**）：

| 同一索引版本复用分析次数 `N_life` | 索引摊销 `C_idx_full/N_life`（CNY/分析） | query embedding 样本成本（CNY/分析，15 query） | 索引摊销 / query embedding 比 |
|---:|---:|---:|---:|
| 1 | 0.00057946 | 0.00022694 | 2.55× |
| 5 | 0.00011589 | 0.00022694 | 0.51× |
| 20 | 0.00002897 | 0.00022694 | 0.13× |
| 100 | 0.00000579 | 0.00022694 | 0.03× |

#### 3.4 月度规模公式

设：

- `P_active` = 当月活跃项目数；`P_new` = 当月新首次建索引的项目数；
- `A` = 每项目每月分析次数；`f_rb` = 每项目每月全量重建次数；
- `B_inc_month` = 全平台当月新增/替换材料产生的增量 blocks（若未实现增量 upsert，可将其合并为对应全量重建，或置 0）；
- `T_idx_month` = 当月全部嵌入索引输入 tokens：
  `T_idx_month = (P_new × B + f_rb × P_active × B + B_inc_month) × L_b`
- `T_q_month` = 当月查询 embedding 输入 tokens：
  `T_q_month = P_active × A × Q × L_q`
- `T_rr_month` = 当月 reranker 输入 tokens：
  `T_rr_month = P_active × A × Q_rr × L_rr(C)`
- 月度 token 成本（+ 其他固定/运维成本）：
  `Cost_month = [ (T_idx_month + T_q_month) × α_emb(C) × price_emb + T_rr_month × α_rr(C) × price_rr ] / 1_000_000 + C_other`
- 月度逻辑请求数：
  `R_month = P_new × ceil(B/b_emb) + f_rb × P_active × ceil(B/b_emb) + Σ_incremental ceil(B_inc/b_emb) + P_active × A × (Q + Σ_{j: p_j>0} ceil(p_j/b_rr))`
- 并发/时延视角：目前代码 `C=1`、同步串行，单请求延迟为 `L_req` 时粗略墙钟下界为 `R_month × L_req / C`（实际受网络/Provider 排队/退避影响）；提高 `C` 可能缩短排队墙钟，但会改变 `p_retry(C)`（429/5xx）、重试放大 `α(C)` 与尾延迟，**不能在不压测的情况下假设吞吐线性提升**。

> 若当前原型以“每次分析新建 `HybridEvidenceRetriever` 且无缓存向量”的方式接入，则把月度公式中的索引项替换为 `P_active × A × B × L_b`（再乘重试/计费系数），即每次分析都重建索引；**这是接入前必须明确的成本放大风险**。评测脚本只在一次评测运行前建一次索引并传给各 variant，因此 pilot 报告不会暴露这个按分析重复建索引的最坏情况。

#### 3.5 复算示例（占位规模参数，仅验证公式，不是预算）

以下数字**故意取自行假设**，用于让他人按公式复算；真实预算必须替换为产品/运维确认值：

```text
假设（占位）：P_active=10, P_new=10, B=300 (M=10 × B_doc=30), Q=20, A=20,
             f_rb=1, B_inc_month=0, Q_rr=16, K_pool=8,
             L_b=14.42, L_q=108.07, L_rr=2287.25, C=1, α=1.0,
             price_emb=price_rr=0.14 CNY/M tokens, C_other=0
```

- `T_idx_month = (10×300 + 1×10×300) × 14.42 = 86,520 tokens`
- `T_q_month = 10×20×20 × 108.07 = 432,280 tokens`
- `T_rr_month = 10×20×16 × 2287.25 = 7,319,200 tokens`
- 月度总 tokens `= 86,520 + 432,280 + 7,319,200 = 7,838,000 tokens`
- 成本 `= (86,520 + 432,280) × 0.14 / 1e6 + 7,319,200 × 0.14 / 1e6`
  `= 0.0121128 + 0.0605192 + 1.024688 = 1.09732 CNY/月`（在该占位算例与 pilot 平均 token 长度下，reranker 占约 93.4%）
- 请求 `= 10×ceil(300/16) + 1×10×ceil(300/16) + 10×20×20 + 10×20×16`
  `= 190 + 190 + 4,000 + 3,200 = 7,580 逻辑请求/月`（重试 attempts 另按 `E_attempts` 放大）

> 再次强调：上述 `P/M/A/Q_rr/K_pool` 等均为占位假设，不代表 TenderMind 的真实业务规模、产品预算或月度支出预测；`L_*` 来自一次合成 pilot，真实语料长度下会变化。正式预算必须先把第 5 节门槛表和产品规模参数填实。

---

### 4. 官方单价核验（2026-12-23）

核验方式：仅访问 SiliconFlow 官方模型详情页（公开网页，不调用 API，不发送任何文本）。下表为页面当次显示的在线推理价格；页面价格可能调整，实际以调用时官方页面/账单为准。

| 模型 | Model ID / Endpoint | 计费项 | 官方单价 | 币种 | 来源 URL | 核验日期 |
|---|---|---|---:|---|---|---|
| Qwen3-Embedding-4B | `Qwen/Qwen3-Embedding-4B`；`POST https://api.siliconflow.cn/v1/embeddings` | 输入 tokens（计费单位 `/ M Tokens`） | **0.14 CNY / M Tokens** | CNY（人民币） | <https://www.siliconflow.cn/models/Qwen%2FQwen3-Embedding-4B> | 2026-12-23 |
| Qwen3-Reranker-4B | `Qwen/Qwen3-Reranker-4B`；`POST https://api.siliconflow.cn/v1/rerank` | 输入 tokens（计费单位 `/ M Tokens`） | **0.14 CNY / M Tokens** | CNY（人民币） | <https://www.siliconflow.cn/models/Qwen%2FQwen3-Reranker-4B> | 2026-12-23 |

口径说明：

- 两个模型详情页都标注“计费币种：人民币”，价格表仅列“输入 tokens：¥0.14 / M Tokens”；pilot 响应中 output tokens 均为 0，因此本文只对输入 tokens 建模。
- 该价格只适用于中国站 `api.siliconflow.cn` + 上述两个 Model ID；若切换站点/base_url、模型、地域或商务合同，必须重新核验并更新参数 `price_emb` / `price_rr`。
- 本次未拿到发票或控制台账单，无法确认免费额度、折扣、失败/重试请求计费规则、最小计费粒度或四舍五入规则；这些均保留为参数/待运维确认项。

使用该公开单价对首轮 pilot 做的**样本算术**（不是实际账单；原报告 `pricing` 为空、`estimated_cost_*` 为 `null`）：

| 项目 | tokens | 按 0.14 CNY/M tokens 计算 | 说明 |
|---|---:|---:|---|
| embedding 建索引（18 请求） | 4,139 | 0.00057946 CNY | `retrieval_build.embedding_usage`，一次性/可摊销 |
| embedding query（15 请求） | 1,621 | 0.00022694 CNY | `provider_usage.embedding`，每次分析增量 |
| embedding 合计（33 请求） | 5,760 | 0.00080640 CNY | 与 reranker 是两次独立试验，不可当作一次分析 |
| reranker（8 请求） | 18,298 | 0.00256172 CNY | `provider_usage.reranker`，8 次非空候选池调用 |
| 两次 pilot 试验合计（41 请求，仅作算术核对） | 24,058 | 0.00336812 CNY | 仅说明公式可复算，不是月度成本或 SLA 依据 |

**当前可确认的成本结论**：截至 2026-12-23，两个模型官方中国站标价均为 0.14 CNY/M input tokens；在 pilot 平均长度下，reranker 单次调用的 token 量（均值约 2,287 tokens/次）远高于单条 query embedding（约 108 tokens/次），是每次分析增量的主要成本项；但真实规模、真实文本长度、缓存/重建频率和重试率未定，不能给出真实月度成本或预算结论。

---

### 5. 稳定性评测方法与测试矩阵

#### 5.1 原则

1. **先 mock/单测，后受控远程**：任何真实远程请求都必须先有产品/运维批准的范围与停止条件，仅使用合成数据，不得发送真实招投标材料；默认远程开关保持 `false`。
2. **冷启动与稳态分开统计**：新进程/新连接/首次调用与复用连接后的稳态调用分别记录；当前报告只有混合样本的 P50/P95，不能把 pilot 的 P95 当生产稳态。
3. **逐请求观测**：后续试验需记录每次 HTTP 尝试的延迟、状态码、重试次数、token/usage、候选池大小、阶段耗时（索引/query embedding/rerank/总耗时）与错误回退字段；不能只依赖 `last_latency_ms`。
4. **功能断言 vs 性能门槛分开**：功能断言（重试次数、脱敏、回退顺序、项目隔离等）以确定性测试验证；性能/错误率/费用等通过线必须等第 6 节产品/运维/数据治理确认，**本文不代填数值门槛**。

#### 5.2 测试矩阵

| 场景 | 现有覆盖/可复用 | 建议方法（优先 mock/合成） | 观测字段 | 功能断言（可先验证）与门槛状态 |
|---|---|---|---|---|
| 冷启动 | 首轮 embedding trace 首条 query 1,292.2 ms；无逐请求索引延迟；现有单测不测真实冷启动 | mock 不适用于网络冷启动；获准后用合成语料做“全新进程/新 client 首次建索引 + 首次 query/rerank”，再与同进程复用连接的稳态轮次对比；分别至少重复 3 个新进程（不并行） | 冷启动首次耗时、稳态 P50/P95、各阶段耗时、连接/trace | 功能：冷启动失败可回退；性能门槛：**待产品/运维确认**（至少分冷启动和稳态两列） |
| 稳态延迟 | 首轮 pilot 单次 15 query，非稳态/非并发；报告 P50/P95 已受样本偏差影响 | 合成固定语料，预热后重复多次；按候选池大小（小/中/大）、block/query 长度、启用/关闭 reranker 分层；记录端到端与分阶段延迟 | p50/p95/p99、分阶段耗时、候选数、token 数、错误/重试 | 功能：结果与引用回查不退化；性能门槛：**待产品/运维确认** |
| 429 限流 | `test_remote_embedding_retries_429_and_timeouts` 覆盖 429→成功；无并发限流、无 `Retry-After` 测试 | mock 验证 429 重试耗尽/成功、统计口径与错误脱敏；如获准做低速率 ramp 的合成真实调用，记录 429 与重试；**当前代码不读取 `Retry-After`**，需专门用例确认该行为 | `rate_limit_errors`、`retries`、`requests`、总等待时间、是否最终失败/回退 | 功能：按配置重试、最终抛安全错误或回退；限流策略/可接受 429 率/退避规则：**待运维确认** |
| 超时 | `test_remote_embedding_retries_429_and_timeouts` 覆盖 ReadTimeout 重试耗尽与统计；默认 timeout=30s、3 次尝试 | mock `httpx.TimeoutException` 每次尝试/混合成功；检查总墙钟与回退；评估默认 30s×3+退避≈91.5s 是否符合产品可接受上限，必要时由产品/运维决定调整配置（本任务不改实现） | `timeouts`、`requests`、逻辑耗时、回退结果 | 功能：超时重试计数正确，耗尽后回退；超时预算/重试次数：**待产品/运维确认** |
| 5xx | 代码逻辑支持 5xx 重试，但当前单测未专门覆盖 500/502/503/504 | mock 5xx（持续失败、重试后成功、与超时混合），覆盖 embedding 与 reranker 两条路径及建索引/查询两类调用 | `failures`、`retries`、`successful_requests`、错误消息脱敏、回退 | 功能：5xx 重试、正确计数、不泄露文本/key；可接受失败率/重试预算：**待运维/产品确认** |
| 其它 4xx / 畸形响应 / 故障回退 | `test_remote_reranker_chunks_large_pools_and_handles_errors_safely`（401 脱敏）、`test_p2_reranker_failure_keeps_p2_order_and_isolates_projects`、`test_reranker_failure_falls_back_and_success_reorders`、`test_embedding_outage_and_vector_standalone_guard_fall_back_safely`；畸形响应语义校验缺单测 | mock 400/401/403（不重试、立即安全失败）、无效 JSON/非 object、embedding 条数不符/缺 index/重复 index/零向量/维度变化、rerank 缺 index/重复/缺 score；验证检索器回退且项目隔离、引用回查正常 | `vector_error`、`rerank_error`、`failures`、`successful_requests`（注意后置校验差异）、回退前后候选顺序 | 功能：非 429 的 4xx 不重试；任何响应异常不泄漏原文/key；回退到 BM25/P2 排序；错误率/回退可接受门槛：**待产品或运维确认** |
| 批量建索引 | `test_remote_embedding_batches_reorders_normalizes_and_records_usage`（batch=2、乱序 index、归一化、usage）；未覆盖中途批次失败与大批量 | mock batch_size=1/2/16/256，验证请求数 `ceil(B/b)`、向量顺序映射、维度一致、usage 累计、单批失败是否终止整次 build；核对失败前已发批次 token 是否已计/不可恢复 | 批次请求数、每批 token/延迟（需新增记录）、`embedding_seconds`、`vector_error` | 功能：条数/顺序/维度正确，失败 fail-closed 回退；批大小/最大重建时长/失败重试策略：**待产品/运维确认** |
| 长文本边界 | 现有远程测试未覆盖真实 token 上限；pilot 短文本 | mock 与（获准后）极小量合成边界请求：超长 block、长 query、含 instruction、rerank passage 超 1200 字符截断；核对 embedding 不客户端截断（发送完整 block.text）、rerank 只对 passage 按 1200 字符截断而 query 不截断、32K 上下文约束、400/超时行为、token 成本 | 请求字符/token 数、HTTP 状态、耗时、usage、回退与 trace | 功能：不静默丢弃/混淆文本（截断规则有明确记录）；长度上限/超长处理/成本上限：**待产品/数据治理/运维确认** |
| 并发与限流扩容 | 当前代码同步串行（`C=1`），无并发控制；pilot 无并发 | 先做 mock 并发语义与 stats 竞争检查；获准后仅用合成数据从 `C=1` 到约定小并发档位逐级 ramp（第一轮最小试验不做 ramp），每个档位固定请求上限与停止条件 | 各档位 p50/p95/p99、429、重试放大、失败率、token/请求 | 功能：并发下统计不丢失、不串项目/不泄漏；目标并发/吞吐/限流阈值：**待运维确认** |
| 外发策略/脱敏/治理 | `test_remote_policy_gate_fails_closed_unless_explicitly_confirmed`、`test_remote_reranker_provider_requires_confirmation_before_network`、`test_remote_config_factory_respects_enabled_and_key_without_leaking`、`test_remote_reranker_provider_end_to_end_usage_and_cost`；pilot 通过 CLI 覆盖全 false 文档 | mock 及受控合成测试验证：默认开关关闭、缺许可/未确认在发请求前拒绝、key 不进 describe/报告/trace/错误、报告不写原文、删除/清理（如适用）可追踪 | `license_policy`、`external_processing`、日志/trace 字段、请求计数为 0（拒绝时） | 功能：所有外发前 fail-closed、脱敏/隔离可复核；数据驻留/日志保留/真实材料许可：**待数据治理确认** |

#### 5.3 本次复核运行的现有自动化测试

2026-12-23 复核运行（全部 mock/本地，不含网络调用）：

```bash
cd backend
/home/blue/anaconda3/envs/tendermind/bin/python -m pytest \
  tests/analysis/test_p3_remote_providers.py \
  tests/analysis/test_p2_rerank.py \
  tests/analysis/test_p3_hybrid_retrieval.py \
  tests/evaluation/test_p3_evaluation.py -q
## 结果：20 passed, 1 skipped（P3_TEST_PG_DSN 未设置的 pgvector 可选集成测试）
```

现有覆盖的缺口（建议后续任务补单测，不要求远程额度）：5xx 重试成功/耗尽、`Retry-After` 行为记录、畸形 embedding 响应语义校验、部分批次失败后的统计/token、长文本边界、并发下 `_ProviderStats` 与 client 线程安全、并发 429 ramp。

> 上述离线 mock 缺口已在任务 G 补齐并修复实现缺陷，见 5.4；5.3 保留为任务 G 之前的基线记录。真实远程 429 ramp 与容量试验不在任务 G 范围内，仍未执行。

#### 5.4 任务 G：零额度 mock/单元测试补齐与缺陷修复（2026-12-23）

- **边界**：全部测试使用 `httpx.MockTransport` 或注入假 Provider，未发起任何真实网络请求、未使用 Provider 账号/额度、未发送真实或合成材料；远程开关仍默认 `false`。
- **生产默认路径**：`REMOTE_EMBEDDING_ENABLED=false`、`REMOTE_RERANKER_ENABLED=false`、`PRODUCTION_RETRIEVAL_CONFIG.scheme_a_v1()`、P2 fallback 均未修改；远程 Provider 仍只供评测工具与测试使用。

##### 5.4.1 原有测试盘点与重复关系

| 文件 | 任务 G 前覆盖 | 缺口与重复观察 |
|---|---|---|
| `backend/tests/analysis/test_p3_remote_providers.py` | 6 个用例：embedding 批量乱序映射/归一化/usage/trace；embedding 429→成功与超时耗尽；reranker index 映射/instruction/meta usage；reranker 大批量分块/401 脱敏/batch 接口；工厂开关与缺 key；外发策略闸门 | 无 5xx、无 429 耗尽、无 reranker 重试/超时/非重试 4xx、无 `Retry-After` 行为记录、无畸形响应语义校验、无部分批次统计、无长文本/超长候选池、无并发统计；`score_pairs_batch` 只断言长度与首个 query，任务 G 已补充精确顺序断言 |
| `backend/tests/analysis/test_p2_rerank.py` | 2 个用例：假 reranker 重排与 trace；假 reranker 异常保留 P2 顺序与项目隔离 | 未接真实 `SiliconFlowReranker`；未测 passage 截断、远程部分分块失败统计、错误脱敏与 trace 序列化 |
| `backend/tests/analysis/test_p3_hybrid_retrieval.py` | 7 个有效用例 + 1 个可选 pgvector skip：向量通道补召回/隔离、RRF、上下文多样性、假 reranker 回退与重排、假 embedding 故障与 standalone 门限、内存索引过滤/删除、本地 Provider 无 ML 依赖可导入 | 未用真实远程 Provider 验证建索引部分批次失败/查询前回退、长 passage 截断、畸形 score 回退与脱敏 |
| `backend/tests/evaluation/test_p3_evaluation.py` | 5 个用例：假 Provider 影子变体、远程门控确认、远程 reranker 成功端到端 usage/成本、未确认时零网络调用、未知变体 | 未测远程 reranker 失败时评估报告的 P2 回退、错误统计与脱敏 |

重复关系说明：外发闸门/开关 fail-closed 在 Provider 策略、工厂与评测层分别有覆盖，属于分层回归而非可删重复；项目隔离在 P2、Hybrid、内存索引测试中均有覆盖，任务 G 保留并补充了真实远程 Provider 失败时的隔离断言；reranker fallback 原先只有假 Provider 覆盖，任务 G 将其扩展到远程 Provider；429 成功/超时耗尽原仅 embedding，任务 G 保留原用例并扩展到两种 Provider 与 reranker。

##### 5.4.2 新增覆盖项

`tests/analysis/test_p3_remote_providers.py`（6 → 73 个收集节点，新增参数化覆盖）：

- **默认开关**：默认 Settings/模型字段确认 `remote_embedding_enabled`、`remote_reranker_enabled` 为 `False`；未启用时工厂在发请求前抛 `RemoteProviderConfigurationError`，mock client 调用数 0。
- **5xx**：embedding/reranker 两路径覆盖 500/502/503/504 重试后成功与 503 重试耗尽；断言 `requests/successful_requests/failures/retries/tokens/rate_limit_errors/timeouts`，耗尽错误仅含 `after N attempt(s)` 与 `http_5xx`，错误响应体和 `str/repr/traceback/caplog` 不含 key/query/passage。
- **429 与 `Retry-After`**：两路径覆盖 429 重试成功与耗尽；带 `Retry-After: 120` 的响应仍只按 `retry_backoff_seconds` 指数退避（实测 sleep `[0.5]` / `[0.5, 1.0]`），固定当前“忽略 `Retry-After`”行为。
- **超时**：两路径覆盖 `ReadTimeout` 重试后成功与 `ConnectTimeout` 重试耗尽，超时尝试计入 `timeouts`/`failures`。
- **非重试 4xx**：两路径覆盖 400/401/403；只尝试 1 次、不 sleep、不重试，直接安全失败；脱敏断言覆盖响应体回显 key/query/passage 的情况。
- **无效 HTTP/JSON 形态**：两路径覆盖 200 无效 JSON（非 JSON HTML 文本）、200 非 object JSON、**302 + JSON object**；均只尝试 1 次并安全失败，302 不再被当作成功响应解析。
- **embedding 畸形响应**：条数不符、缺 `data`、`data` 非列表、item 非对象、缺/越界/布尔/重复 index、空向量、零向量、非数值/布尔/NaN 向量元素、批内维度变化、响应间维度变化、非法 usage 类型；全部抛脱敏 `RemoteProviderRequestError`，并断言“HTTP/JSON 成功计数先于语义校验、语义失败不回填 failures、失败批次不计 token”等现有统计口径。
- **reranker 畸形响应**：缺 `results`/非列表、result 非对象、缺/越界/布尔/重复 index、缺/None score、未覆盖全部候选、非数值/布尔/NaN score、非法 usage 类型；全部脱敏；补强 `score_pairs_batch` 按原输入顺序返回 `[1.0, 1.0, 2.0]` 且按 query 分组（2 次请求）。
- **缺失 usage 的兼容语义**：两路径在内容合法但缺少 usage/meta 时仍返回结果，token 记 0（固定现有兼容行为，与“usage 类型非法则安全失败”区分）。
- **部分批次失败统计**：embedding 首批（batch=2）成功计 7 tokens 后，第二批重试耗尽；统计为 requests=3 / successful=1 / failures=2 / retries=1 / tokens=7，并保留最后 trace id。reranker 首个分块成功计 11 tokens 后第二分块重试耗尽；统计同样逐项断言。
- **长文本/候选池边界**：embedding 长材料（约 2 万字符）与长 query（约 1.2 万字符 + instruction 前缀）原样进入请求，无客户端截断；reranker 130 个候选按默认 64 精确切为 `[64, 64, 2]`，含 1.5 万字符 passage 原样发送，空候选不发请求。
- **并发统计（仅本地 mock）**：两路径使用同一 Provider/mock client，8 线程屏障 + 32 次调用（24 成功 / 8 个 503），最终 `requests=32 / successful=24 / failures=8 / input_tokens=72` 精确一致。

`tests/analysis/test_p2_rerank.py`（2 → 4）：

- 真实 `SiliconFlowReranker` mock 成功路径：`max_passage_chars=6` 时请求只发送截断后的 passage，query 不截断；候选返回后仍保留完整 `source_text`，按 index 正确映射分数并记录 usage。
- 真实远程 reranker 部分分块失败：首个分块成功、第二分块 503 重试耗尽，检索保留 P2 顺序、`rerank_applied=False`、`rerank_error` 脱敏、统计 tokens/requests/retries 正确；foreign 项目仍为空且不触发额外请求；trace 序列化不含 key 或 passage 原文。

`tests/analysis/test_p3_hybrid_retrieval.py`（7 有效 + 1 skip → 10 有效 + 1 skip）：

- 真实远程 embedding 建索引第二批失败回退：vector 通道未就绪并禁用，仍有检索结果（BM25 回退），项目隔离不变；`vector_error`/`index_stats.vector_error` 脱敏，统计保留首批成功 tokens 与失败尝试计数。
- 真实远程 reranker 成功路径：`max_passage_chars=8` 请求截断 passage、query 完整，返回候选保留完整原文。
- 真实远程 reranker 非法 score 回退：`relevance_score` 为含 key/query/passage 的字符串时安全失败，保留融合顺序，错误与 caplog 不含敏感文本，并固定“响应语义失败前已计 successful_requests、token 为 0”的统计口径。

`tests/evaluation/test_p3_evaluation.py`（5 → 6）：

- 真实 `SiliconFlowReranker` mock 503 时评测 `p2_rerank` 仍输出 P2 回退结果，`rerank_error_queries=1`，report/traces 无 key、无 `source_text`，`rerank_error` 不含 query/passage 原文；usage 统计为 1 次失败尝试。

##### 5.4.3 发现并修复的实现缺陷（仅最小修复，远程 Provider 配置/默认行为不变）

| # | 缺陷与根因 | 最小修复 | 兼容性/覆盖 |
|---|---|---|---|
| 1 | **数值字段未校验类型/有限性**：embedding 向量元素与 reranker score 直接 `float(value)`，字符串会抛带原值的 `ValueError`（可能把回显的 query/passage/key 带入错误），`bool` 被当作 1/0，NaN/Inf 进入向量/排序 | 新增 `_finite_number`：仅接受非 bool 的 JSON 数值且必须有限，否则抛脱敏 `RemoteProviderRequestError`；embedding 用 `math.hypot` 并检查范数有限 | 合法数值（含任意有限的负 reranker score）行为不变；畸形数值安全失败并回退；测试覆盖非数值/布尔/NaN/非法 usage |
| 2 | **usage 元数据转换可泄漏原始值**：`_extract_usage` 直接 `int(...)`，畸形字符串/列表可抛出包含原始值的异常 | 新增 `_usage_for_response`，捕获 `TypeError/ValueError/OverflowError` 并转为脱敏 `invalid usage metadata`；缺失 usage 仍按 0 tokens 兼容 | 合法 usage 解析不变；畸形 usage 不再泄漏；对应 embedding/reranker 用例 |
| 3 | **布尔 index 被当作合法整数**：`isinstance(True, int)` 为真，允许 `true/false` 映射到候选 1/0 | index 校验显式排除 `bool` | 合法整数 index 映射不变；布尔/越界/缺失 index 统一脱敏失败 |
| 4 | **3xx 响应可被当成成功**：`_post_json` 只检查 `>=400`，302 携带 JSON object 时会继续解析并计入成功，与文档“2xx/200 成功”不符 | 增加 `200 <= status < 300` 守卫；3xx 单次失败、不跟随重定向、不重试，抛脱敏 HTTP 状态错误 | 未启用重定向跟随，原有 2xx/4xx/5xx 行为不变；新增 302 mock 测试 |
| 5 | **统计与维度状态并发不安全**：`_ProviderStats` 多字段 `+=` 与 `stats()` 快照无锁，多个线程共享 Provider 时存在丢失更新/撕裂快照；embedding `_observed_dimension` 先到先写的检查-更新也未同步，失败批次可能先写入维度 | 在 Provider 基类加进程内 `threading.Lock`，串行化统计更新、快照、最后延迟/trace 与 observed_dimension 提交；整批校验（维度/usage）通过后再提交 observed_dimension | 统计字段定义与计数语义不变，仅新增锁开销；mock 并发精确计数测试覆盖；不宣称真实 Provider 并发吞吐 |

**未改动且由测试固定的现状（非本次擅自变更项）**：

- `Retry-After` 仍不读取，429/5xx 统一使用配置的指数退避 `retry_backoff_seconds * 2^(attempt-1)`；是否需要支持须由产品/运维定义后另行修改。
- 语义校验失败仍发生在 `_post_json` 计入 `successful_requests` 之后，不回填 `failures`，也不计入失败批次的 tokens；这已在 1.3 与报告口径中说明，任务 G 只固定断言，不改变报告统计定义。
- `last_latency_ms` 仍只表示最后一次 HTTP 尝试耗时；`last_trace_id` 记录最后一次响应带出的 trace id（包括失败响应）。
- `_post_json` 对缺失 `data`/`results`/usage 的响应分别走既有错误或 0 token 路径；embedding 最终“missing an index”守卫在当前长度与唯一性校验下通常先由 invalid/duplicate index 或条数不符拦截，缺失 index 的失败均脱敏。

##### 5.4.4 定向测试运行结果（无任何网络请求）

```bash
cd backend
/home/blue/anaconda3/envs/tendermind/bin/python -m ruff check \
  app/services/retrieval/remote_providers.py \
  tests/analysis/test_p3_remote_providers.py \
  tests/analysis/test_p2_rerank.py \
  tests/analysis/test_p3_hybrid_retrieval.py \
  tests/evaluation/test_p3_evaluation.py
/home/blue/anaconda3/envs/tendermind/bin/python -m pytest \
  tests/analysis/test_p3_remote_providers.py \
  tests/analysis/test_p2_rerank.py \
  tests/analysis/test_p3_hybrid_retrieval.py \
  tests/evaluation/test_p3_evaluation.py -q
## 结果：93 passed, 1 skipped（P3_TEST_PG_DSN 未设置的 pgvector 可选集成测试跳过）
```

全部远程调用均经 `httpx.MockTransport`（无真实 socket/DNS/凭据）；P2/Hybrid 评测用例使用注入假 Provider 或 mock transport；未发送任何真实材料。

##### 5.4.5 mock 能证明 / 不能证明的结论与剩余缺口

**mock/单测能证明**：

- 在注入响应下，重试/退避/耗尽、非重试 4xx、3xx/无效 JSON/非 object/畸形字段的状态机与统计计数符合当前实现；
- 失败与耗尽错误、`str/repr`/traceback/caplog/evaluation report/trace 不包含注入的 API key、query 或 passage 文本；
- 部分批次/分块失败后保留已成功批次 token，vector/rerank 失败安全回退到 BM25/P2 且项目隔离不变；
- embedding/reranker 的 index 映射、分块边界、passage 截断规则、长输入不客户端截断、缺失 usage 兼容与并发统计锁行为是确定性可复现的；
- 远程开关默认关闭，未启用时工厂零调用；P2 默认顺序未被远程失败改变。

**mock/单测不能证明**：

- 真实 SiliconFlow 的可用性、错误率、延迟分布、限流触发条件、`Retry-After` 实际下发形式、真实 token 计数/维度或计费；
- 真实网络下的 TLS/DNS/连接池耗尽、连接重置、keep-alive 冷启动、代理/重定向行为、服务端 5xx/429 风暴与超时上界；
- 真实并发/吞吐容量、连接队列或 Provider 侧限流；本次并发测试只证明本地统计锁在 mock 调用下不丢计数；
- 真实长文本/超长候选池在 Provider tokenizer、上下文上限、服务端 400 或内存/账单上的影响；
- 数据驻留/许可合规、语义检索质量、生产 SLA 或真实月度成本。

**剩余缺口（需后续批准/实现）**：

- 受控合成远程试验仍未执行（需第 6 节门槛批准与第 7.2 停止条件，且禁止真实材料）；真实 embedding/reranker 的延迟、错误、429、5xx、超时、维度/token 与成本仍无实测结论；
- 是否支持 `Retry-After`、最大等待上限、熔断/降级触发条件、逐请求日志与监控仍待产品/运维决策；本次未改默认退避与配置；
- 语义校验失败是否应计入 failures/扣减 successful_requests、usage 缺失是否应视为错误、失败尝试是否计费口径均属报告/成本定义决策，本次保持现状并固定测试；
- 未新增逐 HTTP 尝试的延迟/状态/重试明细，未做进程外/多进程并发或真实 Http Client 连接池测试；
- 生产路径仍未接入远程 Provider，未新增向量持久化/增量重建；`PgVectorIndex` 集成测试仍需显式 `P3_TEST_PG_DSN` 环境变量。

---

### 6. 需产品 / 运维 / 数据治理确认的门槛表

> **所有数值通过线和预算上限均为“待确认”**：当前没有产品预算依据、真实容量数据或 SLA 草案，本文不预填通过线。旧计划/原型文档中出现的 500 ms P95 仅是对比参考线，未经产品批准，不能当作验收门槛。下表列出必须由对应负责人确认的项目、口径和当前证据；确认后才能把数值写入测试报告或上线门禁。

| 责任方 | 门槛项 | 建议口径/度量（供确认定义） | 当前证据/状态 | 数值门槛 |
|---|---|---|---|---|
| 产品 | 端到端检索 P95（区分单 query 检索 vs 单项目全分析） | 需明确计时边界（是否含 LLM 匹配、前端、排队）；分别定义冷启动与稳态 P95；按是否启用 reranker 分层 | 仅 pilot 单次 15 query：embedding 总 P95 629.6 ms（受首条 1.29 s 影响）、rerank 总 P95 627.3 ms；**不可作为 SLA** | **待产品确认** |
| 产品 | 可接受错误率 / 失败回退比例 / 重试体验 | 按逻辑请求统计最终失败率、`vector_error_queries`、`rerank_error_queries`、降级时是否提示/是否允许静默回退 | 首轮 0 错误单次运行，无并发/故障注入；mock 仅验证功能回退；无法证明错误率 | **待产品确认**（含是否允许静默降级） |
| 产品 | 月度费用上限与单次分析成本上限 | 用第 3 节公式按月填 `P/M/A/Q` 与 `price`，包含重试上界；费用币种 CNY、含税/不含税、是否含 infra 需定义 | 仅有 2026-12-23 官方单价 0.14 CNY/M input tokens 与 pilot 样本算术；无预算 | **待产品确认** |
| 产品 | 是否允许远程处理及功能启用策略 | 哪些项目/材料类型可使用远程 embedding/reranker；是否按项目灰度；降级时功能承诺变化 | 默认开关 false；仅合成 pilot 通过 CLI 覆盖；未接入默认产品路径 | **待产品确认** |
| 运维 | 并发量 / 吞吐 / 限流与 429 策略 | 目标并发 `C`、每项目同时分析数、429 退避/是否遵循 `Retry-After`、最大重试次数与总超时上限（注意默认 30s×3≈91.5s） | 代码 `C=1` 串行；默认 retry=2/backoff=0.5s/不读 Retry-After；无并发压测 | **待运维确认**（可能需调整默认配置） |
| 运维 | 超时、5xx/传输失败与回退要求 | 每阶段 timeout、最大尝试次数、退避上限、熔断/降级触发条件、Provider 长时间不可用时是否切回 P2/仅 BM25 | 现有回退在异常抛出后保留 BM25/P2 排序；重试期间会等待；无熔断实现 | **待运维确认** |
| 运维 | 监控、告警与审计字段 | 采集 `requests/successful_requests/failures/retries/timeouts/rate_limit_errors/tokens/last_trace_id`、阶段延迟、错误率、token 成本和重建次数；告警阈值与保留期 | 报告/trace 有静态字段；无生产监控/告警与逐请求指标 | **待运维确认** |
| 运维 | 索引持久化、重建与失效策略 | 向量持久化方案（内存/pgvector/缓存）、文档 SHA/parse_revision/模型/维度/instruction 变化时的重建/删除流程、`N_life` 与重建频率 `f_rb` | 原型有内存与 pgvector 索引接口，但未接入产品；无自动增量/重建调度 | **待运维确认** |
| 运维 | 密钥管理、Provider 切换与容量余量 | key 轮换与最小权限、key 不落日志、配额/账单告警、多 key/供应商切换流程、容量余量 | 工厂要求显式开关+key，错误/describe 脱敏；无生产轮换/配额流程 | **待运维确认** |
| 数据治理 | 数据驻留与跨境/处理地点 | 确认企业材料和需求文本发送至 SiliconFlow（境内 endpoint）是否符合项目/客户合同、数据驻留与分包要求；是否允许境外访问/存储 | 本文只核验到公开价格页和官方 endpoint，未做 DPA/驻留审查 | **待数据治理确认** |
| 数据治理 | 外发许可与 CLI 覆盖边界 | 以文档级 `external_provider_allowed`/说明为准；任何 CLI 覆盖只用于受控测试，不得用于真实生产材料；谁有权授权、如何审计 | `remote_policy` fail-closed；pilot 10 个文档全部 false 被 CLI 覆盖，**不构成生产许可** | **待数据治理确认** |
| 数据治理 | 日志、trace、报告与原始文本保留/删除 | 确认平台侧请求/日志保留期、删除请求 SLA；确认本地报告/trace 只存 token/元数据、不存原文和 key；保留期/审计访问权限 | 报告/trace 不写 key/原文（由测试断言）；平台侧保留与删除政策未核实 | **待数据治理确认** |
| 数据治理 | 真实材料与合成材料试验边界 | 真实材料外发前必须逐份确认许可和驻留；在许可完成前仅允许合成数据、受控 quota 和停止条件内测试；禁止上传真实招投标文件 | 当前 pilot 仅合成；本文未发起任何远程调用 | **待数据治理确认** |

---

### 7. 下一次容量试验的最小范围与停止条件（建议）

> 前提：下表是**测试设计**而非预算或 SLA 承诺。任何真实远程调用都必须先满足：产品/运维/数据治理填实第 6 节门槛、明确本次额度与联系人、确认仅合成数据/不发送真实材料；否则只做 mock 测试。当前默认 `REMOTE_*_ENABLED=false` 保持不变。

#### 7.1 最小范围（待批准后执行）

1. **离线 mock 回归（零远程额度；任务 G 已完成，见 5.4）**
   - 已复用并扩展 `test_p3_remote_providers.py` / `test_p2_rerank.py` / `test_p3_hybrid_retrieval.py` / `test_p3_evaluation.py`：补齐 5xx、429 耗尽、畸形响应（含数值/布尔/NaN/usage/3xx）、部分批次失败、`Retry-After` 当前行为、长文本/超长候选池、并发统计测试，并修复 5.4.3 列出的响应校验与统计锁缺陷。
   - 产出：全部确定性的功能结果与失败回退证据（定向运行 93 passed, 1 skipped）；不消耗 API 额度。**下一项真实远程试验仍未执行，仍需按下文批准前提与第 6 节门槛另行批准**。
2. **极小规模受控合成远程试验（仅在书面批准预算/额度后）**
   - 数据：仅 `retrieval_pilot_v0` 合成语料（1 项目、9 份合成材料、287 blocks、15 条合成 query；不加入真实材料）。固定模型 `Qwen/Qwen3-Embedding-4B` 与 `Qwen/Qwen3-Reranker-4B`、固定维度（embedding 不传 dimensions，记录实际 2560 维）、固定 query instruction 并记录 hash；在隔离测试进程中显式开启远程开关，项目完成后关闭。
   - 顺序执行、`C=1`（当前 Provider 同步客户端的自然形态，不引入并发突增）：
     - **embedding 臂**：1 次索引构建（18 逻辑请求）+ 15 条合成 query × 3 轮（45 逻辑请求，逐轮记录）。记录索引构建的首/末请求与逐轮 query 的差异；若保持不改 Provider 实现，则用测试 harness 外部计时并注明只能近似观察首请求冷启动。
     - **reranker 臂**：固定 P2 `candidate_pool_k=12`，同一 15 条合成 query × 3 轮 ≈ 24 逻辑请求（取决于候选非空数，以 p2 pilot 的 8/15 为估计）。
   - 推荐额度上限（可被批准的更低预算覆盖）：**≤ 90 次逻辑请求**（上述 18+45+24=87 次，留 3 次余量）；按 `max_retries=2` 最坏 3 倍尝试 **≤ 270 次 HTTP attempts**；按 pilot 平均 token 约 **≤ 70,000 input tokens**（估算 63,896 tokens；按现价约 ¥0.009，实际以批准的金额上限为准）。若批准更小的次数，按比例缩减重复轮次（例如 reranker 1–2 轮），但必须保留至少 1 次首次调用观测与 1 次预热后稳态观测。
   - 长文本/429/超时/5xx 在最小试验中**先用 mock 验证**；真实长文本/边界请求因可能触发 400 或消耗远高于 pilot 的 token，不纳入本轮 90 请求 / 70,000 tokens 额度，需单独给出 token 估算、获得运维和产品批准后再做；不得为了触发真实 429 而主动刷请求。
   - **本轮不做**：多新进程重复冷启动（避免重复建索引额度）、并发 ramp（先拿到串行基准与限流/预算授权）、模型/供应商对比、组合质量试验、真实材料外发、生产默认链路切换。

#### 7.2 停止条件（任一触发立即停止，保留证据并汇报）

1. 缺少产品/运维/数据治理批准、额度/费用上限未填、或无法确认仅合成数据 → **不启动**。
2. 出现 401/403 或非预期的其它 4xx、或响应/报告中出现 API key 或原始材料文本 → 立即停止。
3. 出现任何 429（`rate_limit_errors > 0`）→ 停止后续请求；不得继续 ramp 或重复刷请求，汇报速率、重试与 trace id 后由运维决定后续。
4. 某个逻辑请求在 `max_retries` 内耗尽超时，或出现 5xx 最终失败/连续同类失败 → 停止并确认回退证据；不得持续累积失败请求。
5. 累计逻辑请求 > 90 次，或估算/实际 HTTP attempts > 270 次，或累计 input tokens > 70,000（或达到更低的已批准预算/金额上限）→ 停止。
6. 任何单请求延迟或累计墙钟超过已批准的产品/运维等待上限（未填则先按批准的试验窗口停止），或观察到 Provider 延迟持续劣化 → 停止并记录。
7. 发现候选池/请求体/模型/维度/instruction 与配置记录不一致、或数据源被替换为非合成材料 → 停止。
8. 试验结束或触发停止后，关闭隔离进程中的远程开关，复核 `provider_usage`（embedding 建索引 / query / reranker 分别列出）、token、成本、错误/重试与 trace id，并把实测值更新回本文参数表与门槛表；**在门槛表填实前不将结果转化为生产 SLA 或预算承诺**。

#### 7.3 后续进入下一阶段的准入条件（不在本次范围）

- 第 6 节全部必填门槛已有明确负责人和批准值；
- 最小合成试验完成并满足已批准门槛，且回退/脱敏/数据治理验证通过；
- 索引持久化/重建/失效与成本摊销方案明确（避免每次分析重复建索引）；
- 并发容量试验另行批准后进行，且模型质量仍需在许可明确、可信留出的真实/复核样本集上单独验证；本任务不对模型质量或生产接入作结论。

---

### 8. 参考文件

- 代码：`backend/app/core/config.py`、`backend/app/core/policy.py`、`backend/app/services/analysis/engine.py`、`backend/app/services/analysis/retrieval.py`、`backend/app/services/retrieval/remote_providers.py`、`backend/app/services/retrieval/remote_policy.py`、`backend/app/services/retrieval/hybrid.py`、`backend/app/services/retrieval/p2_rerank.py`、`backend/app/services/retrieval/vector_index.py`、`evaluation/retrieval/tools/evaluate_p3_hybrid.py`
- 首轮报告与 trace：`evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_rerank.{json,md}`、`retrieval_pilot_v0_p3_remote_rerank_trace.jsonl`、`retrieval_pilot_v0_p3_remote_embedding.{json,md}`、`retrieval_pilot_v0_p3_remote_embedding_trace.jsonl`
- 计划与前置原型：`docs/retrieval/P3_REMOTE.md`、`docs/retrieval/P3_REMOTE.md`、`docs/retrieval/P2_SCHEME_A.md`
- 官方价格页（核验日期 2026-12-23）：<https://www.siliconflow.cn/models/Qwen%2FQwen3-Embedding-4B>、<https://www.siliconflow.cn/models/Qwen%2FQwen3-Reranker-4B>
- 自动化测试：`backend/tests/analysis/test_p3_remote_providers.py`、`backend/tests/analysis/test_p2_rerank.py`、`backend/tests/analysis/test_p3_hybrid_retrieval.py`、`backend/tests/evaluation/test_p3_evaluation.py`（任务 C/复核前基线 20 passed, 1 optional pgvector skipped；任务 G 补齐后同命令见 5.4.4：93 passed, 1 skipped）
