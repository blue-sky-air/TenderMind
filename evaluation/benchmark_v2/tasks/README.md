# benchmark_v2 三档任务分工总览（原四档，T2 已取消）

> **T2 本地增强档已整档取消（2027-01-02，机时不足）**：其唯一增量「本地向量检索」
> 已由 Stage B 三变体量测（`hybrid_local` 由 T3 负责人的 Stage B 顺带产出，见 T3 的 TASK.md），
> T2 端到端无边际信息，不再跑。归档见 [archive/t2_local_enhanced/TASK.md](./archive/t2_local_enhanced/TASK.md)。

P0 三档由三位负责人并行准备、串行执行（同一台 V100 时）。公共规范见 [COMMON.md](./COMMON.md)。

| 任务 | 文件夹 | 配置 | 状态 | 机时估算* | 关键依赖 |
|---|---|---|---|---|---|
| T1 全本地 | [t1_local/TASK.md](./t1_local/TASK.md) | pdfplumber + BM25 + 本地 Qwen3-8B | 进行中（p001 冒烟已 completed，续跑 p002/p003） | 每项目约 4–5.5h | 本地 8B 服务 |
| ~~T2 本地增强~~ | [archive/t2_local_enhanced/TASK.md](./archive/t2_local_enhanced/TASK.md) | pdfplumber + 本地向量/reranker + 本地 8B | **已取消** | — | — |
| T3 混合性价比 | [t3_hybrid/TASK.md](./t3_hybrid/TASK.md) | pdfplumber + 本地向量/reranker + 远程 LLM | 待跑 | 约 2–3h（含 Stage B 先验） | ml-python + 远程 LLM key |
| T4 全远程 | [t4_remote/TASK.md](./t4_remote/TASK.md) | MinerU + 远程 4B 向量/reranker + 远程 LLM | **已完成**（PR #8，三项目全量） | — | MinerU + SiliconFlow + 远程 LLM key |

\* 机时为单项目/单档的墙钟估算（依据已落盘实测：T4 三项目共约 2.8h、T1 p001 约 3.96h）。

## 执行顺序与依赖

1. **Stage A/B 由 T4 的负责人顺带完成**（MinerU 全量解析 + 检索三变体需要远程通道，
   结果落在 t4_remote/outputs/，其余档位直接引用其结论数字，不重复跑远程解析）。
   T4 先跑 Stage A/B，再跑自己的 Stage C。
2. 同一台云端 V100 上三档**串行**：T1 需要本地 8B 服务（占约 29GB 显存），
   T3 需要本地 ML 组件，T4 主要耗远程通道等待。建议顺序：T4（已完成）
   → T3 → T1；有独立机器则可并行。
3. 每人完成后按 COMMON.md 的 PR 规范提 PR，建议合并顺序 t1 → t2 → t3 → t4。
4. 代码基线：四人须拉到含 PR #9（`d48de53`）的最新 main 再开跑——该合并含引擎 block_ids 去重修复（防 LLM 重复引用整单崩溃）与长输出拆分兜底；T4 已在含 PR #6 的版本上跑完并合并（`df6b5ba`），其结果不受后续去重改动影响（恒等变换），无需重跑。注意：`work/` 缓存与 checkpoint 不进 git、只跟机器走，换机只拉仓库等于从零重算（解析缓存可分钟级重建，LLM 结果不带走）。

## 共享只读输入（三人都不要改；T2 已取消见 archive/）

- `evaluation/benchmark_v2/dataset/`：3 项目合成数据集（646 页、213 条金标）。
- `evaluation/benchmark_v2/run_benchmark.py`：三阶段 runner。
- `evaluation/benchmark_v2/serve_local_llm.sh`：本地 vLLM 启动脚本。
- `evaluation/benchmark_v2/docs/V100_INFERENCE_AGENT_BRIEF.md`：推理栈实测（vLLM 版本、显存、
  吞吐、14B 风险说明——T1/T2 的冒烟关卡依据它）。

## 每人交付物（统一）

- 自己文件夹 `outputs/reports/` 下的 runner 报告 JSON（全量 + 冒烟分目录）。
- 自己文件夹 `outputs/RESULT.md`（按 TASK.md 模板填：关键数字、命令、偏差）。
- 一条自己任务分支提交的 PR（直连本仓库），只含自己文件夹的文件（见 COMMON.md 第 2、3 节）。
- 长跑中断不丢结果：TASK.md 全量命令自带 `--resume`，原样重跑同一命令即从
  checkpoint 续跑（规则见 COMMON.md 第 8 节）；`work/` 缓存为续跑依据，不提交。
