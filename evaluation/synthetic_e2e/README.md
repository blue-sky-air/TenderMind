# synthetic_e2e：合成端到端评测（pilot v1）

- 数据集：`datasets/synthetic_e2e_v1/`（11 个合成项目：001 复用既有种子合成材料，002–006 由 `generator/expand_facts.py` 生成干净版式短文档，007–009 由 `generator/expand_long_facts.py` 生成长文档版（招标文件 44 页、企业材料 10–20 页、证据埋深＋干扰页），010–011 由 `generator/expand_hard_facts.py` 生成 hard 版（跨页表格证据、OCR 噪声文本层、错误主体近似件、同名低金额干扰件，另含倾斜/模糊噪声扫描件）；合计 114 份文档、137 条原子要求、1281 条判断，参考日期 2025-08-28；按项目切分 dev=001–004＋007–008＋010、holdout=005–006＋009＋011。每个新项目含扫描孪生件，不进检索池，解析期望记录在 `expected.jsonl`）。
- 性质：**合成受控自动金标**（`label_provenance=synthetic_generator`，`quality_conclusion_allowed=false`）。只用于三档流水线（本地隐私/本地增强/远程质量）的相对比较与回归，不作真实材料准确率结论。
- 设计依据：[MODULAR_PROFILES_AND_SYNTHETIC_E2E.md](../../docs/architecture/MODULAR_PROFILES_AND_SYNTHETIC_E2E.md)。

## 目录

```text
evaluation/synthetic_e2e/
├── generator/
│   ├── facts.v1.json        # 事实与金标定义（单一事实源）
│   ├── expand_facts.py      # 程序化生成 002–006 号短项目（公司/变体/同义改写轮换）
│   ├── expand_long_facts.py # 程序化生成 007–009 号长项目（44 页招标＋10–20 页材料＋干扰页）
│   ├── expand_hard_facts.py # 程序化生成 010–011 号 hard 项目（跨页表格/OCR 噪声/错误主体）
│   ├── make_noisy_scanned.py# 倾斜+模糊+噪点扫描孪生件（仅生成器环境需 PyMuPDF/Pillow）
│   ├── render_tender.py     # 渲染合成招标文件、材料与扫描孪生件（仅生成器环境需 reportlab/PyMuPDF）
│   ├── build_gold.py        # 后端环境：冻结解析→定位引用→生成数据集文件
│   └── requirements.txt
├── datasets/synthetic_e2e_v1/   # retrieval schema 数据集 + expected.jsonl
├── run_benchmark.py         # Stage A 解析 / Stage B 检索组件 / Stage C 真实 LLM 端到端
└── tune_retrieval.py        # dev 集检索参数调优（rerank 池/向量权重/guard/材料策略）
```

## 再生成

```bash
# 0) （可选）把扩充项目写回 facts.v1.json，幂等
python3 evaluation/synthetic_e2e/generator/expand_facts.py
python3 evaluation/synthetic_e2e/generator/expand_long_facts.py
python3 evaluation/synthetic_e2e/generator/expand_hard_facts.py

# 1) 渲染招标文件、材料与扫描孪生件（生成器环境，如系统 python3）
python3 evaluation/synthetic_e2e/generator/render_tender.py
python3 evaluation/synthetic_e2e/generator/make_noisy_scanned.py

# 2) 构建金标（后端环境）
backend/.venv/bin/python evaluation/synthetic_e2e/generator/build_gold.py --write

# 3) 校验并冻结解析块
backend/.venv/bin/python evaluation/retrieval/tools/validate_dataset.py \
  --dataset evaluation/synthetic_e2e/datasets/synthetic_e2e_v1
backend/.venv/bin/python evaluation/retrieval/tools/export_parser_blocks.py \
  --dataset evaluation/synthetic_e2e/datasets/synthetic_e2e_v1
```

## 跑 benchmark

```bash
# Stage A+B（离线；本地增强需 ML 环境，远程质量需 --allow-external；--split dev|holdout）
backend/.venv/bin/python evaluation/synthetic_e2e/run_benchmark.py --stages A,B --split dev \
  --ml-python /path/to/ml-env/bin/python

# Stage A 远程 MinerU 解析小样本（招标文件＋2 材料＋1 扫描件）
backend/.venv/bin/python evaluation/synthetic_e2e/run_benchmark.py --stages A \
  --mineru --allow-external --mineru-max-docs 4

# dev 集检索调参（冻结参数后用 --split holdout 验证）
backend/.venv/bin/python evaluation/synthetic_e2e/tune_retrieval.py --split dev

# Stage A+B+C（真实 LLM 端到端；合成文档四目标已授权；可用 --e2e-projects 限定项目）
backend/.venv/bin/python evaluation/synthetic_e2e/run_benchmark.py --stages A,B,C \
  --allow-external --ml-python /path/to/ml-env/bin/python \
  --e2e-projects proj_synthetic_e2e_005
```

报告默认写入 `data/tmp/synthetic_e2e/reports/`（JSON＋MD）。

## 首轮实测（2026-12-26，合成集内对照）

Stage B 检索组件（金标 query，top_k=6）。单项目 pilot（001）上 BM25 已达召回天花板；扩至 6 项目后同义改写与数值陷阱使三档差异显现：

| 切分 | 本地隐私档（BM25） | 本地增强档（Qwen3 0.6B 本地对） | 远程质量档（Qwen3 4B 远程对） |
|---|---|---|---|
| dev（001–004，调参后） | R@6 0.886 / MRR 0.634 | R@6 0.971 / MRR 0.871 | —（调参只用本地对验证参数） |
| holdout（005–006，冻结参数验证） | R@6 0.833 / MRR 0.639 | R@6 1.000 / MRR 0.807 | R@6 1.000 / MRR 0.764 |

本地档 dev 调参结论（`tune_retrieval.py`）：reranker 对 Hybrid 是正贡献（无 rerank 0.914→当前 0.971）；向量权重 1.0 优于 0.3（MRR 0.871 vs 0.852）；guard 0.5→0.6 必须保留（0.5 使无证据平均候选 0.2→1.47）；rerank 池 20 反而低于 12；材料策略 soft_prior 无增益。冻结参数：向量权重 1.0、池 12、guard 0.6、hard_filter。

远程档 dev 单独调参结论（`tune_remote.py`）：向量权重 0.6/1.0 无差异、guard 0.7 更差；纯重排池 20 小幅优于池 12；改用显式点名反向决定性证据的 instruction（alt）是最大增益。短 dev 集上 alt＋纯重排池 20 最优（decisive 0.970），但扩到含长/hard 项目的 dev 集后，**alt＋RRF blend（alpha=0.7）** 最优（R@6 0.906、decisive 0.924、MRR 0.740），优于 alt 纯重排（0.884/0.898/0.693）。远程档已冻结为 alt instruction＋池 20＋RRF blend 0.7（生产 Hybrid 已实现 `rrf_blend` 模式）。全 holdout（005/006/009/011）验证：本地隐私 0.736、本地增强 0.875、远程质量 0.861（MRR 0.557/0.709/0.695），远程与本地接近且无证据候选为 0；hard holdout 011 单项目上本地增强仍略领先（0.611 vs 0.556），说明 blend 主要修复融合排序被单点重排推翻的问题，但小样本下排名仍会波动。

Stage A 远程解析（MinerU forced，4 文档小样本）：招标文件引用 14/14、营业执照 4/5、技术响应表 3/3、扫描孪生件 OCR 后 3/3，单篇约 11–22 秒。长文档版招标文件（44 页）实测 17 秒解析完成、302 blocks、13/13 条要求引用回查。

长项目（007–009）Stage B 组件结果（top_k=6，冻结参数）：本地隐私档 Recall@6 0.741 / MRR 0.593，本地增强档 0.889 / 0.623，远程质量档 0.833 / 0.660。长文档下三档差距明显拉开：BM25 受长文档长度归一与同义改写影响最大；本地增强在召回上领先，远程档在排序（MRR）上领先。长项目 007 的 Stage C 端到端：要求提取召回 1.0（生成 46 条，含填充页误提），状态准确率三档 0.538/0.538/0.615，耗时约 205/107/153 秒（提取跨档缓存）。

hard 项目（010–011）Stage B 组件结果（top_k=6，冻结参数）：本地隐私档 Recall@6 0.556 / MRR 0.378，本地增强档 0.611 / 0.556，远程质量档 0.611 / 0.411；联合完成率三档均为 0.5。跨页表格、OCR 噪声文本层与错误主体干扰使三档召回降至 0.56–0.61，BM25 受创最重，本地增强在排序上领先。hard 项目 010 的 Stage C 端到端：要求提取召回 1.0（生成 118 条，含填充页误提），状态准确率三档 0.583/0.500/0.500，耗时约 384/271/384 秒（提取跨档缓存）；营业执照/人员资格/金额与两类体系认证多为 `pending_review`（主体一致性规则与表格 warning 联动），本地增强另有 1 条业绩评分要求漏检为 `missing`。噪声扫描件（-2° 倾斜＋高斯模糊＋噪点＋降采样）经 MinerU forced 解析后金标引用仍 3/3 回查，本地文本层解析则必然 `needs_ocr` 无文本——该切片上远程解析是唯一可检出路径。

Stage C 端到端（真实 LLM，冻结 `deepseek-v4.1-flash`/`reasoning_effort=none`，跨档提取缓存）：项目 001 三档状态准确率 0.714/0.714/0.643；holdout 项目 005 三档 0.500/0.583/0.583。两项目共同失配集中在体系认证与业绩评分（多为 `pending_review`，与表格来源 warning/规则联动有关）及技术参数的数值比较（LLM 把负偏离判为满足），属于引擎与匹配层共性问题而非档位差异；详细逐条对照见当次 benchmark JSON 报告（`data/tmp/synthetic_e2e/reports/`）。

## 已知局限与扩充路径

- 数据仍是合成分布：新项目材料为干净程序化版式，能测同义改写与数值换算（万元↔元），但版式复杂度低于真实证照扫描件；种子材料（项目 001）的斜向水印形近字干扰仍保留在首项目中。
- Stage C 目前只对项目 001、005、长项目 007 与 hard 项目 010 跑过全量端到端；其余项目以 Stage B 组件指标覆盖，正式选型报告应补齐全部项目并做项目级 bootstrap。
- MinerU 远程解析只跑了 4 文档小样本；全量 60 文档跑批受耗时与费用约束，按需扩大 `--mineru-max-docs` 并限定项目范围。
