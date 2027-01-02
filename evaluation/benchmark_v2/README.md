# benchmark_v2 — 三档配置对比 benchmark（比赛版，原四档 T2 已取消）

定位：面向比赛的简化评测。论证主线是 **企业材料外发接受度与成本预算决定配置档位**：
同一套 TenderMind 管线，按模块开关拼出四种配置，在同一把尺子（质量 / 成本 / 耗时 /
隐私）下对比，给不同类型的企业一个可选择的决策依据。

## 配置档位（原四档，T2 已取消）

| 档 | 解析 | 检索 | LLM | 隐私（出网模块） | 目标企业 |
|---|---|---|---|---|---|
| t1_local 全本地 | pdfplumber | BM25 Scheme A | 本地 Qwen3-8B | 0（全不出网） | 涉密/保守型 |
| ~~t2_local_enhanced 本地增强~~ | pdfplumber | 本地向量+reranker | 本地 Qwen3-8B | 0（已取消：机时不足，检索增量由 Stage B 量测） | —— |
| ~~t2_local_14b（P1 变体）~~ | pdfplumber | 本地向量+reranker | 本地 Qwen3-14B-GPTQ | 0（已取消，同上） | —— |
| t3_hybrid 混合性价比 | pdfplumber | 本地向量+reranker | 远程 deepseek | 仅 LLM | 成本敏感型中小企业 |
| t4_remote 全远程 | MinerU | 远程 4B 向量+reranker | 远程 deepseek | 解析/向量/LLM 全出网 | 质量优先、预算充足 |

兜底档 `t3_hybrid_bm25`（BM25+远程 LLM）：本地 ML 组件不可用时替代 t3，报告注明。

## 数据集（dataset/）

新生成，与真实招投标文件规模对齐：

| 项目 | 招标文件 | 企业材料 | 需求条目 |
|---|---|---|---|
| p001 政务云运维服务 | 92 页 | 10 份汇编共 106 页 | 72 |
| p002 轨道交通机电安装 | 128 页 | 10 份 106 页（含 1 份扫描件人员证书） | 70 |
| p003 银行灾备系统建设 | 108 页 | 10 份 106 页（含扫描件、近名错误实体） | 71 |

全集 646 页、213 条原子需求。金标方法：先定义结构化事实（公司、证书、合同、
人员、财务、技术参数），需求条目与预期状态由事实确定性推导，证据为
「文档+页码+原文片段」，渲染与金标共用同一 snippet 函数。
状态分布：matched 112 / missing 29 / mismatch 25 / partial 18 / expired 17 /
pending_review 12（matched 占多数但不过半太多；难例由扫描件、过期证书、
错误实体、联合证据缺失、窗口外业绩等切片构成）。
基准日 2026-08-28（证书有效期判定）。

生成与校验：

```bash
python3 generator/build_dataset.py    # 系统 python，需 reportlab + PyMuPDF + Pillow
```

生成器需要 glyf 轮廓的 CJK 字体（Noto CJK 的 TTC 为 CFF 轮廓不可用）：
字体文件已放入 `generator/fonts/wqy-microhei.ttc`，也可用环境变量 `BENCH_FONT` 指定。

## 评测 runner（run_benchmark.py）

- Stage A 解析保真：本地/MinerU 两通道的条款与证据引文落地率（含扫描件单列）。
- Stage B 检索：BM25 / 本地混合 / 远程混合的 success@6、evidence recall@6、MRR、
  无证据误检（金标需求为查询，本地解析通道）。
- Stage C 端到端：生产 `AnalysisEngine` 按档运行，抽取召回、最终状态准确率
  （matched 子集与全量两种口径）、耗时、token 用量逐条落盘。
- chunk 口径：现行三档统一 `--max-prompt-block-chars=6000`（runner 默认并纳入 checkpoint 指纹）；
  12000 时本地 8B 抽取长输出尾部超时/枚举违规已在 T1 冒烟实测（tasks/t1_local/outputs/RESULT.md）。
- 断点续跑：解析逐文档缓存（原子写、按 PDF 哈希命名）；Stage C 每完成一个
  「档×项目」即落一条 checkpoint，LLM 调用另有磁盘缓存；命令加 `--resume`
  后重跑同命令跳过已完成条目（指纹不一致自动失效），长跑中断不丢已完成结果。

本地跑（远程两档 + Stage A/B + BM25 档 Stage C 冒烟）：

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages A,B --projects p001
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t3_hybrid_bm25 --projects p001 --allow-external
```

云端 V100 全量运行步骤见 [CLOUD_RUNBOOK.md](./docs/CLOUD_RUNBOOK.md)，
本地推理栈实测结论见 [V100_INFERENCE_AGENT_BRIEF.md](./docs/V100_INFERENCE_AGENT_BRIEF.md)。

## 成本口径

- 本地模型：计 **0 元**（默认企业已有本地算力），单列设备门槛（需 32GB GPU）与耗时。
- MinerU 解析：计 **0 元**（个人账户单日提交上限 5000 份、页数高优额度 1000–2000 页/日，
  本数据集约 36 份/650 页，在额度内；超额官方为降优先级不限解析，政策以当日官方为准）。
- 远程 LLM / SiliconFlow 向量与重排：按实际 token 用量 × 服务商公开单价估算（汇总报告时计算）。

## 三人任务分工（P0，原四人 T2 已取消）

云端全量按档拆给三人（原四档，T2 已取消）：[tasks/README.md](./tasks/README.md)
为分工总览，开工前先完成 [tasks/ENV_SETUP.md](./tasks/ENV_SETUP.md)（runner 解释器自举、
模型预下载、ml-python 探测，依据云端实测修订），[tasks/COMMON.md](./tasks/COMMON.md)
为公共规范（分支/PR 命名、禁止提交模型/缓存/密钥的清单）。每档一个独立文件夹
（`tasks/t1_local/`、`t3_hybrid/`、`t4_remote/`，T2 已移入 `tasks/archive/`），含各自的
TASK.md 详细任务说明、outputs/ 产出目录与 .gitignore；dataset/generator/runner 为
共享只读输入，任务产出不写到自己文件夹之外，便于逐人开 PR、按 t1→t3→t4 顺序合并。

## 目录

- `tasks/` — 三人分工任务区（含已取消 T2 的 archive/）（每档 TASK.md + outputs/，公共规范 COMMON.md）
- `dataset/` — 生成的 PDF、documents.jsonl、requirements.jsonl、manifest.json
- `generator/` — 数据集生成器（facts.py 事实源 + textlib.py 版式引擎 + build_dataset.py）
- `run_benchmark.py` — 三阶段 runner（解析缓存避免重复 MinerU 解析）
- `serve_local_llm.sh` — 云端 vLLM 启动脚本
- `docs/` — 参考文档区：`CLOUD_RUNBOOK.md`（云端运行手册）、
  `V100_INFERENCE_AGENT_BRIEF.md`（推理栈实测回填）、`archive/`（已完成的测试发现、
  修复计划与验证报告，见 archive/README.md 索引，非现行任务）
