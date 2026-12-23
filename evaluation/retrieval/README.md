# P0 检索评测集与离线评测（`evaluation/retrieval/`）

本文件是操作速查入口。**规范权威版本**见 [`docs/retrieval/EVALUATION.md`](../../docs/retrieval/EVALUATION.md)（标注规范、指标定义、数据与许可边界以该文为准）；P2 方案 A 实验结论见 [`docs/retrieval/P2_SCHEME_A.md`](../../docs/retrieval/P2_SCHEME_A.md)，质量监控口径见 [`docs/retrieval/QUALITY_MONITORING.md`](../../docs/retrieval/QUALITY_MONITORING.md)，P3 原型与远程门槛见 [`docs/retrieval/P3_REMOTE.md`](../../docs/retrieval/P3_REMOTE.md)。

## 当前状态

- 数据集 `datasets/retrieval_pilot_v0/`：**合成受控自动金标基线**（`label_provenance: synthetic_generator`，非人工双盲、非生产级基准）。1 个项目、15 条 query、9 份合成企业材料 + `tender_001` 元数据，135 条完整 query×材料 judgments（7 个有正证据 query、8 个无证据 query）。单项目全部 `pilot`，不构成统计独立留出集。
- 唯一基线报告：`reports/retrieval_pilot_v0_p2_00_baseline.{md,json}`；P2 方案 A 最终报告：`reports/retrieval_pilot_v0_p2_06_scheme_a.{md,json,_trace.jsonl}` 与汇总 `reports/retrieval_pilot_v0_p2_summary.json`。中间消融实验（p2_01–05）与大体积 JSON/trace 为可再生生成物，不入仓（见 `.gitignore`，用下方 preset 命令重跑）。
- 根因证据：`reports/p0_r1_root_cause_review.md`。
- 目标：先用自动金标验证工具链与检索改进方向；人工抽查为可选；需要主集时升级为 `retrieval_v1`（按 `docs/agent_tasks/NEXT_TASK_01_REAL_RETRIEVAL_CASES.md`）。

## 目录

```text
evaluation/retrieval/
├── README.md                  # 本文件（速查）
├── schema/                    # manifest/queries/judgments/splits JSON Schema
├── datasets/retrieval_pilot_v0/
├── tools/                     # validate / evaluate / monitor / p3 / worksheet 等（单目录入口）
├── worksheets/retrieval_pilot_v0/   # 仅 README 入仓；其余由 make_blind_worksheet.py 生成（已 gitignore）
├── annotation_app/            # 独立浏览器盲标小应用（评测工具，非产品功能）
└── reports/                   # 仅最终版结论报告入仓；其余可再生（已 gitignore）
```

数据边界摘要（全文以 EVALUATION.md 为准）：真实 PDF 与完整解析文本不入 Git，冻结解析块写入被忽略的 `data/tmp/retrieval/<dataset_id>/blocks/`；合成材料可入库，`tender_001` 仅复用已入库的原文定位片段；被排除样本记入 `exclusions.jsonl`，不得悄然消失。

## 工具用法

以下命令在仓库根目录运行，Python 用装有后端依赖的环境（如 `/home/blue/anaconda3/envs/tendermind/bin/python`，下称 `$PY`）。

```bash
# 1) 导出冻结解析块（本地缓存，不入 Git）
$PY evaluation/retrieval/tools/export_parser_blocks.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0

# 2) 校验数据集（正式验收须不带 --allow-missing-blocks）
$PY evaluation/retrieval/tools/validate_dataset.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0

# 3) 生成双人盲标工作表（worksheets/ 生成物不入仓，按需重跑）
$PY evaluation/retrieval/tools/make_blind_worksheet.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0

# 4) 标注一致性（双人填完后）
$PY evaluation/retrieval/tools/compute_agreement.py \
  --annotator-a <worksheet_A_filled.csv> \
  --annotator-b <worksheet_B_filled.csv> \
  --output <agreement.json>

# 5) 检索基线与 P2 preset 对照（preset 见下；结果写入 reports/）
$PY evaluation/retrieval/tools/evaluate_retriever.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0
# 可选 --retriever: bm25_baseline（P0 硬过滤基线）/ bm25_soft_strong /
# bm25_soft_material_type / bm25_context_expand / bm25_diversity /
# bm25_structured / bm25_scheme_a（P2 方案 A 组合，生产默认）

# 6) 刷新合成自动金标（改材料事实后）
$PY evaluation/retrieval/tools/build_synthetic_gold.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 --write
```

基线口径：`retriever_name=bm25_baseline` 复用生产 `EvidenceIndex.search_with_trace` 的 P0 行为（硬过滤+强词门槛，top_k=6、min_score=0.05）；配置 hash 覆盖实现文件 SHA-256，代码变化即变。报告显著标注「合成受控自动金标，非人工双盲」，不计算一致性/kappa，不得宣传为真实材料准确率证明。

指标口径（Evidence Recall@K、decisive Recall@K、MRR、nDCG@K、joint complete@K、无证据误召回率、文档级 vs 证据块级命中、citation grounding、bootstrap CI 等）以 EVALUATION.md §8 为唯一权威版本；评测器对未判定候选不按 0 计并报告 judged coverage。

### P3 方案 B 与远程试验（可选）

```bash
# 本地 ML 子进程对照（--ml-python 指向含 torch/transformers 的环境）
$PY evaluation/retrieval/tools/evaluate_p3_hybrid.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --ml-python /home/blue/anaconda3/envs/doc-hermes/bin/python \
  --report-prefix retrieval_pilot_v0_p3_hybrid_comparison

# 组件资源/延迟基准（pgvector 可选，需 --pg-dsn；未提供自动跳过）
$PY evaluation/retrieval/tools/benchmark_p3_components.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --ml-python /home/blue/anaconda3/envs/doc-hermes/bin/python
```

远程 SiliconFlow embedding/reranker 须先在 `.env` 配置开关（见 `.env.example`）并由评测工具逐文档校验外发许可后才发请求；分步命令、成本字段与停测条件见 `docs/retrieval/P3_REMOTE.md`。所有报告均给 `quality_conclusion_allowed=false`（单项目合成 pilot 无留出集），仅作回归与相对比较。变体：`p2_rerank` = P2 候选 + reranker；`p3_hybrid_rrf` = P2 + embedding RRF；`p3_hybrid_rrf_rerank` = 组合。

### P2 离线只读质量监控

```bash
$PY evaluation/retrieval/tools/monitor_retrieval_quality.py \
  --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
  --trace evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_trace.jsonl \
  --report evaluation/retrieval/reports/retrieval_pilot_v0_p2_06_scheme_a_monitoring.json \
  --window-id pilot_v0_scheme_a_all \
  --owner "P2 offline monitoring"
```

口径、分母隔离、小样本规则与「不支持指标」清单见 QUALITY_MONITORING.md 实现附录；样例输出为 `reports/retrieval_pilot_v0_p2_06_scheme_a_monitoring.md`（JSON 可再生，不入仓）。

## 浏览器盲标小应用（可选）

```bash
$PY evaluation/retrieval/annotation_app/server.py --host 0.0.0.0 --port 8090
```

需先跑第 3 步生成工作表/冻结块。终端打印标注员 A、标注员 B、仲裁者三个链接（互不可见、无检索分数）；数据存 `data/tmp/annotation_app/annotations.db`（不入 Git）；完成后用 `annotation_app/export_annotations.py` 写回数据集。说明见 [`annotation_app/README.md`](annotation_app/README.md)。

## 测试

```bash
cd backend && $PY -m pytest tests/evaluation -q
```

覆盖：数据集合法/非法校验、指标与 bootstrap、kappa 一致性、`search_with_trace` 不改变 `search` 结果、离线监控分母/小样本门槛/只读 CLI。P3 测试另见 `backend/tests/analysis/test_p3_hybrid_retrieval.py`、`test_p3_remote_providers.py`、`test_p2_rerank.py`、`test_p3_evaluation.py`（pgvector 集成测试需 `P3_TEST_PG_DSN`）。
