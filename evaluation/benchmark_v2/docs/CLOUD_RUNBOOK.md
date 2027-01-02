# benchmark_v2 云端运行手册（V100 32GB）

> 目标：在云端跑完三档端到端对比（原四档，T2 本地增强已于 2027-01-02 取消），把报告 JSON 带回本地汇总成单份报告。
> 数据集已随仓库同步：`evaluation/benchmark_v2/dataset/`（3 项目 / 646 页 / 213 条需求金标）。

## 0. 前置检查与环境自举（先做，约 10–20 分钟）

> 详细自举步骤见 [tasks/ENV_SETUP.md](../tasks/ENV_SETUP.md)（依据 2026-12-29 云端实测修订，
> 本节只列检查命令）。关键坑：`backend/.venv` 与 `_v100_probe/` 默认**不存在**，
> 0.6B 本地模型**不会自动下载**（worker 只读 HF 缓存）。

```bash
nvidia-smi                                     # 应为 Tesla V100-SXM2-32GB
# runner 解释器缺失时自建（需 Python 3.12 + uv）：
[ -x backend/.venv/bin/python ] || (cd backend && uv sync --frozen)
backend/.venv/bin/python -c "from app.core.config import Settings; print(Settings().llm_model)"
# 本地服务栈缺失时按 ENV_SETUP 第 2 节重建 venv_vllm 与下载 Qwen3-8B：
ls evaluation/benchmark_v2/_v100_probe/venv_vllm/bin/python evaluation/benchmark_v2/_v100_probe/models/
grep -E "^LLM_MODEL=|^MINERU_API_KEY=" .env | sed 's/=.*/=***/'  # 远程 key 就位（只看键名）
```

本地向量/重排的 `--ml-python`：按 ENV_SETUP 第 4 节探测脚本确认（不要写死
`/opt/ml-env/bin/python`，实测不存在）；运行前先按第 3 节预下载
Qwen3-Embedding-0.6B / Qwen3-Reranker-0.6B 到 HF 缓存（约 1.5GB），否则本地混合变体会 skipped。

## 1. 启动本地 LLM（终端 A，tmux 前台运行保持不关闭）

```bash
cd evaluation/benchmark_v2
./serve_local_llm.sh        # 默认 Qwen3-8B FP16，127.0.0.1:8000，max-model-len 32768（无执行位时用 bash 调用）
```

另开终端验证 thinking 已关、JSON 合法：

```bash
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"Qwen3-8B","temperature":0,
       "chat_template_kwargs":{"enable_thinking":false},
       "messages":[{"role":"user","content":"只输出JSON: {\"ok\": true}"}]}'
```

## 2. F2 冒烟关卡（必过，不可跳）

用生产应用对本地端点跑 1 个项目的全本地档，确认 thinking 关闭与 JSON 解析正常：

```bash
cd <repo>   # 仓库根目录
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --projects p001 --allow-external \
  --ml-python <ML_PYTHON>
```

通过标准：结果 `status=completed`，`requirements_extracted` 明显大于 0
（p001 金标 72 条，抽取数通常数十条），状态不是大面积 `pending_review`。
若抽取为 0 或全 pending，多半是 thinking 没关或模型名不对，停下排查，不要全量跑。

## 3. Stage A+B（解析两通道 + 检索三变体）

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages A,B --parse-mineru --allow-external --ml-python <ML_PYTHON>
```

- 本地解析 646 页约数分钟；MinerU 全量 33 份文档顺序解析（免费额度：约 36 份
  远低于单日 5000 份上限，约 650 页在一至两日高优额度内），结果按文档缓存到
  `data/tmp/benchmark_v2/parsed_cache/mineru/`，中断重跑不重复解析。
- Stage B 产出 BM25 / 本地混合 / 远程混合三变体的 success@6、evidence recall、MRR。

## 4. Stage C P0：三档全量（T2 本地增强已取消，机时按各档 TASK 估算）

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local,t3_hybrid,t4_remote \
  --allow-external --ml-python <ML_PYTHON> --llm-runs 1 --resume
```

> 注：`t2_local_enhanced` / `t2_local_14b` tier 在 runner 中保留（兼容旧 checkpoint），
> 但现行任务不跑；T4 已完成（PR #8），T1 的 p001 已 completed，实际待跑为 T1 的 p002/p003 与 T3 全量。

时间依据（本地冒烟实测，p001 远程混合档）：单项目单档 **37 分钟、806 次 LLM
调用、221 万 tokens**（生产管线从 92 页招标文件实际抽取 886 条需求，远超金标
72 条，匹配调用量按抽取量走）。本地 8B 在约 30 tok/s 下，单项目估算 4–5.5h（T1 p001 实测 3.96h）。
runner 按项目外层循环（p001 三档 → p002 → p003），
超时时已完成的项目结果仍完整可用。

- `t3_hybrid` 依赖本地混合检索组件；若 ml-python 不可用，它会记录 skipped，
  改用 `--tiers t3_hybrid_bm25`（BM25+远程 LLM）补跑，并在报告中注明替代关系。
- 抽取调用按 (LLM 档, prompt, payload) 跨档缓存：同解析通道同模型的抽取不重跑；
  匹配调用因候选集不同按档重跑，这是本地档主要耗时项。
- `--llm-runs` 必须保持 1（temp=0 且 vLLM 已实测逐字确定性，重复轮成本翻倍）。
- 三档统一 `--max-prompt-block-chars` 默认 6000（runner 已内置，TASK.md 命令不需另加）：
  T1 实测 12000 时本地 8B 长输出尾部超时/枚举崩坏（见 t1_local/outputs/RESULT.md），
  缩小 chunk 后单次输出减半；指纹含该参数，改值会使旧 checkpoint 失效重跑（正常保护）。
- 每档结果含 token 用量（远程档据此算钱）与逐条需求判定明细。
- **断点续跑**：全量命令均带 `--resume`。任何中断后恢复服务并原样重跑同一命令即可：
  已完成的「档×项目」条目从 checkpoint 跳过、只有当前正在跑的一个条目可能重跑；
  解析缓存与 LLM 磁盘缓存同样复用。换数据集/模型/ml-python 时指纹自动失效从头跑（正常保护）。

## 5. P1（已取消）：14B-GPTQ 变体

> 随 T2 本地增强档一并取消（2027-01-02，机时不足），保留本节作历史记录，**不要执行**。

先停 8B 服务（同一张卡不能并行两个大模型），下载 GPTQ 量化版后：

```bash
# 终端 A：
MODEL_PATH=<...>/Qwen3-14B-GPTQ SERVED_NAME=Qwen3-14B-GPTQ GPU_MEM_UTIL=0.95 \
  ./evaluation/benchmark_v2/serve_local_llm.sh

# 终端 B（只跑 p001，14B 生成速度约 13.8 tok/s，单项目估 4–6h）：
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t2_local_14b --projects p001 \
  --allow-external --ml-python <ML_PYTHON> --resume
```

GPTQ 模型选择参考：Qwen 官方或社区的 `Qwen3-14B-GPTQ-Int4` 类仓库
（**不要** 用 AWQ 版，V100 算力 7.0 不支持 AWQ 内核，已在说明书实测）。
若下载/加载失败超过 2 次，放弃 P1，在带回的结论中注明即可，不影响 P0 完整性。

## 6. 重复运行（不推荐）

`--llm-runs 2` 会让每档-项目独立重跑两轮（不走缓存），成本直接翻倍。
temp=0 且 vLLM 已实测逐字确定性，**保持 `--llm-runs 1`**；稳定性在报告中引
说明书的确定性实测（B/C 两次输出逐字一致）即可。

## 7. 带回什么

把自己任务文件夹 `outputs/reports/benchmark_v2_*.json`（Stage A/B 与各轮 C 的
JSON）拷回本地即可汇总写报告。`work/` 不必带：parsed_cache 可由 dataset PDF
分钟级重解析；但 LLM 缓存与 checkpoint 不可再生——换机续跑等于从零重算已用机时
（如 T1 p001 单项目约 4h），只拉仓库无法把进度带到新机，须在本机续跑或接受重算。

## 8. 时间预算对账（25h）

| 步骤 | 预计 | 依据 |
|---|---|---|
| 前置 + 冒烟 | 0.5–2h | F2 冒烟含本地端到端 1 项目（本地调用慢） |
| Stage A（本地+MinerU） | 1–2h | 646 页本地解析分钟级；MinerU 33 份顺序解析 |
| Stage B | 0.5h | 远程混合变体网络往返为主 |
| Stage C P0 三档 | 按各 TASK 估算 | T4 三项目实测共约 2.8h；T1 p001 实测 3.96h、p002/p003 各约 4.5–5.5h；T3 约 2–3h |
| P1 14B-GPTQ | 已取消 | 随 T2 整档取消，不排机时 |
| 缓冲/失败重试 | 靠上表低端与上限的差额 | 按项目外层顺序完成，超时可保留已完项目 |

若机时吃紧，保底交付顺序：Stage A/B 全量 → Stage C 完成 p001 三档 →
p002 三档 → p003 三档；任何时刻中断，已写入的报告 JSON（每档每项目一条记录）
仍可汇总成报告。
