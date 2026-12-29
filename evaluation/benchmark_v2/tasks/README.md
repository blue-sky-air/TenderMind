# benchmark_v2 四档任务分工总览

P0 四档拆给四人并行准备、串行执行（同一台 V100 时）。公共规范见 [COMMON.md](/home/blue/code/TenderMind/evaluation/benchmark_v2/tasks/COMMON.md:1)。

| 任务 | 文件夹 | 配置 | 负责人 | 机时估算 | 关键依赖 |
|---|---|---|---|---|---|
| T1 全本地 | [t1_local/TASK.md](/home/blue/code/TenderMind/evaluation/benchmark_v2/tasks/t1_local/TASK.md:1) | pdfplumber + BM25 + 本地 Qwen3-8B | A | 2.5–4h | 本地 8B 服务 |
| T2 本地增强 | [t2_local_enhanced/TASK.md](/home/blue/code/TenderMind/evaluation/benchmark_v2/tasks/t2_local_enhanced/TASK.md:1) | pdfplumber + 本地向量/reranker + 本地 8B | B | 3–4.5h | 本地 8B 服务 + ml-python |
| T3 混合性价比 | [t3_hybrid/TASK.md](/home/blue/code/TenderMind/evaluation/benchmark_v2/tasks/t3_hybrid/TASK.md:1) | pdfplumber + 本地向量/reranker + 远程 LLM | C | 1.5–2.5h | ml-python + 远程 LLM key |
| T4 全远程 | [t4_remote/TASK.md](/home/blue/code/TenderMind/evaluation/benchmark_v2/tasks/t4_remote/TASK.md:1) | MinerU + 远程 4B 向量/reranker + 远程 LLM | D | 3–4h（含 Stage A/B） | MinerU + SiliconFlow + 远程 LLM key |

## 执行顺序与依赖

1. **Stage A/B 由 T4 的负责人顺带完成**（MinerU 全量解析 + 检索三变体需要远程通道，
   结果落在 t4_remote/outputs/，其余档位直接引用其结论数字，不重复跑远程解析）。
   T4 先跑 Stage A/B，再跑自己的 Stage C。
2. 同一台云端 V100 上四档**串行**：T1/T2 需要本地 8B 服务（占约 29GB 显存），
   T3 需要本地 ML 组件，T4 主要耗远程通道等待。建议顺序：T4（远程通道以等待为主）
   → T3 → T1 → T2；有独立机器则可并行。
3. 每人完成后按 COMMON.md 的 PR 规范提 PR，建议合并顺序 t1 → t2 → t3 → t4。

## 共享只读输入（四人都不要改）

- `evaluation/benchmark_v2/dataset/`：3 项目合成数据集（646 页、213 条金标）。
- `evaluation/benchmark_v2/run_benchmark.py`：三阶段 runner。
- `evaluation/benchmark_v2/serve_local_llm.sh`：本地 vLLM 启动脚本。
- `evaluation/benchmark_v2/V100_INFERENCE_AGENT_BRIEF.md`：推理栈实测（vLLM 版本、显存、
  吞吐、14B 风险说明——T1/T2 的冒烟关卡依据它）。

## 每人交付物（统一）

- 自己文件夹 `outputs/reports/` 下的 runner 报告 JSON（全量 + 冒烟分目录）。
- 自己文件夹 `outputs/RESULT.md`（按 TASK.md 模板填：关键数字、命令、偏差）。
- 一条自己任务分支提交的 PR（直连本仓库），只含自己文件夹的文件（见 COMMON.md 第 2、3 节）。
- 长跑中断不丢结果：TASK.md 全量命令自带 `--resume`，原样重跑同一命令即从
  checkpoint 续跑（规则见 COMMON.md 第 8 节）；`work/` 缓存为续跑依据，不提交。
