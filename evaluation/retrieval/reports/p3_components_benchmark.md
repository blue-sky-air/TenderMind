# P3 组件资源与延迟基准：retrieval_pilot_v0

- 生成时间：2026-12-23T03:25:32.124724+00:00
- 语料：287 个 block（5929 字符），15 条 query，1 个项目
- 环境：Linux-7.3.9-zen1-1-zen-x86_64-with-glibc2.44，Python 3.12.16，CPU 28 核，内存 15.4 GB
- GPU/库：NVIDIA GeForce RTX 4060 Laptop GPU；torch 2.15.0+cu132；transformers 5.24.1；CUDA 13.2
- 总耗时：95.713 s

> 本报告只测量本地组件资源与延迟；index scale 的更大行数为合成复制向量，不是质量评测数据。

## 1. 本地 embedding

- 模型：`Qwen/Qwen3-Embedding-0.6B` @ `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`，device=cuda，dtype=bfloat16，max_length=512
- 模型加载：2225.011 ms（worker wall）；GPU 显存峰值 2.3 GB；进程 RSS 峰值 2.1 GB
- pilot 文本 token：p50=2，p95=35.7，max=285，total=4139

| batch_size | texts | tokens | latency ms | per text ms | texts/s | tokens/s |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 32 | 511 | 403.98 | 12.624 | 79.21 | 1264.9 |
| 8 | 287 | 4139 | 1583.681 | 5.518 | 181.22 | 2613.5 |
| 16 | 287 | 4139 | 2735.517 | 9.531 | 104.92 | 1513.1 |
| 32 | 287 | 4139 | 5511.224 | 19.203 | 52.08 | 751.0 |

规模吞吐（2870 texts，pilot block texts repeated 10x for throughput only）：26737.321 ms，107.34 texts/s，1548.0 tokens/s

单 query embedding 延迟（worker 内串行样本 N=60）：P50=12.821 ms，P95=13.197 ms

- CPU embedding 对照（device=cpu，sample=64 块）：加载 2469.082 ms，6771.535 ms，105.805 ms/text，9.45 texts/s；RSS 峰值 4.1 GB

## 2. 向量索引：内存 NumPy vs PostgreSQL pgvector

- pgvector：PostgreSQL `PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit`，vector 扩展 `1.0.0`

| backend | rows | synthetic tiling | dimension | build ms | table/index size | query P50 ms | query P95 ms | planner index used |
|---|---:|---|---:|---:|---|---:|---:|---|
| in_memory_numpy | 287 | False | 1024 | 1.468 | 1.2 MB | 0.1 | 0.171 | n/a |
| in_memory_numpy | 2870 | True | 1024 | 7.322 | 11.6 MB | 0.99 | 2.203 | n/a |
| in_memory_numpy | 28700 | True | 1024 | 74.897 | 116.4 MB | 21.503 | 23.046 | n/a |
| pgvector_exact | 287 | False | 1024 | 146.136 | 1.7 MB | 1.826 | 3.446 | True |
| pgvector_hnsw | 287 | False | 1024 | 192.212 | 3.6 MB (incl HNSW 1.9 MB) | 1.741 | 3.268 | False |
| pgvector_exact | 2870 | True | 1024 | 942.178 | 15.9 MB | 12.035 | 13.139 | True |
| pgvector_hnsw | 2870 | True | 1024 | 1099.132 | 18.2 MB (incl HNSW 2.2 MB) | 12.394 | 13.046 | False |
| pgvector_exact | 28700 | True | 1024 | 9475.019 | 158.8 MB | 141.683 | 145.714 | False |
| pgvector_hnsw | 28700 | True | 1024 | 13668.017 | 198.0 MB (incl HNSW 39.2 MB) | 1.803 | 2.206 | True |

注：pgvector 查询延迟包含本机 TCP/SQL 往返；build 时间包含批量插入（HNSW 另含索引构建）。来自 `EXPLAIN (FORMAT JSON)` 的 planner 节点见 JSON 报告。

## 3. 可选 cross-encoder reranker

- 模型：`BAAI/bge-reranker-base` @ `2cfc18c9415c912f9d8155881c133215df768a70`，device=cuda，dtype=float16，max_length=512
- 模型加载：3152.076 ms；GPU 显存峰值 741.8 MB；进程 RSS 峰值 2.6 GB

| batch_size | pairs | latency ms | per pair ms | pairs/s |
|---:|---:|---:|---:|---:|
| 1 | 64 | 239.883 | 3.748 | 266.8 |
| 8 | 64 | 126.589 | 1.978 | 505.57 |
| 16 | 64 | 154.327 | 2.411 | 414.7 |
| 32 | 64 | 219.603 | 3.431 | 291.43 |

- GPU 单候选延迟（N=16）：P50=3.039 ms，P95=3.355 ms
- GPU 单 query 重排 20 候选（N=15）：P50=50.257 ms，P95=75.404 ms
- CPU reranker 对照（sample=8 pairs，batch=4）：加载 2998.891 ms，211.54 ms，26.442 ms/pair，37.82 pairs/s；单候选 P50=33.498 ms；RSS 峰值 1.7 GB

## 4. 模型版本、许可与成本口径

| 组件 | 模型 | revision | license | 本地部署成本 |
|---|---|---|---|---|
| embedding | `Qwen/Qwen3-Embedding-0.6B` | `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3` | Apache-2.0 | 仅本机 GPU/CPU 资源，无 API 调用费 |
| reranker | `BAAI/bge-reranker-base` | `2cfc18c9415c912f9d8155881c133215df768a70` | MIT | 仅本机 GPU/CPU 资源，无 API 调用费（可选启用） |

模型许可来自 Hugging Face 元数据快照（2026-12-23），生产使用仍需法务/数据策略确认；本基准所有推理均为本地进程，未使用远程 Provider。

## 5. 限制

- 本机开发环境测量（单 GPU/单进程），不是生产容量或 SLA 结论。
- pilot 仅 287 个 block 文本；index scale 行由 embedding 复制构造，仅用于索引构建/查询成本测量。
- embedding/reranker 延迟为本地 worker 进程内测量；端到端检索另含进程通信与业务逻辑开销。
- 模型许可来自 Hugging Face 元数据快照，生产部署前仍需法务/数据策略复核。
