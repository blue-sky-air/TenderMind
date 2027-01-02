# T2 本地增强档任务说明（负责人 B）【已取消】

> **本档已整档取消（2027-01-02，机时不足）**：其唯一增量「本地向量检索」已在 Stage B 三变体中量测，
> 且 Stage B 的 `hybrid_local` 变体由 T3 负责人的 Stage B 顺带产出，无需 T2 端到端再跑一遍
> （T2 全量约 13–17h 机时，边际信息不足以支撑）。本文件夹为归档备查，**不要按本文执行**；
> 现行三档见 [../../README.md](../../README.md)（T1 全本地、T3 混合、T4 全远程）。

> 先读 [../../COMMON.md](../../COMMON.md)（分支/PR/禁止提交清单）。
> 本档验证「全本地 + 本地向量检索」相比 T1 的增量收益。产出只进 `tasks/t2_local_enhanced/`。

## 给执行 agent 的硬性注意事项（全量版，动手前通读）

**执行协议（不要跳步）**：① 拉最新 main（须为含 PR #9 的最新 main（`d48de53` 或更新，`git log --oneline -3` 确认））开个人分支 → ② 按 [../../ENV_SETUP.md](../../ENV_SETUP.md) 完成第 1 节（runner 解释器）、第 2 节（本地服务栈）、第 3 节（0.6B 预下载）、第 4 节（ml-python 探测，记下实际路径）→ ③ 第 2 步冒烟 → ④ 全量三项目 → ⑤ 回填 `outputs/RESULT.md` → ⑥ git 自查 → ⑦ 推分支提 PR。

**本档专属注意**：
1. 你有三套环境别混：runner 解释器（backend `.venv`，3.12）、ml-python（跑 torch 子进程，可用 3.11 系统环境）、vLLM venv（`_v100_probe/venv_vllm`）。命令里 `backend/.venv/bin/python` 与 `--ml-python <你探测到的路径>` 必须各用各的，不要互相代填。
2. **加载冒烟前先验本地 ML 真能加载**：除第 2 步 F2 冒烟外，建议先跑一次限时 Stage B 确认 `hybrid_local` 不是 skipped：
   `backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py --stages B --projects p001 --ml-python <ML_PYTHON> --report-dir evaluation/benchmark_v2/tasks/t2_local_enhanced/outputs/reports/stage_b_check --parse-cache-dir evaluation/benchmark_v2/tasks/t2_local_enhanced/work/parsed_cache`
   该报告里 `hybrid_local` 为 completed 数值（非 skipped）才进入第 2 步；若为 skipped，先按 ENV_SETUP 第 3 节查 HF 缓存 safetensors 是否齐备（`local_files_only` 下不会自动下载），再排查 ml-python——不要直接走兜底停工。
3. 本地 8B 服务与 T1 共用同一规则：官方 `generation_config.json`、127.0.0.1:8000、served name `Qwen3-8B`；`.env` 中不要设置 `LLM_TEMPERATURE`/`LLM_MAX_TOKENS`（runner 按档注入 temp=0、max_tokens=4096）。
4. 引擎拆分兜底对本档同样生效：个别长输出调用失败会被拆分/跳过继续推进（约 2 分钟的长调用属正常）；另注意最新 main 已含 block_ids 去重修复（PR #9，防 LLM 重复引用块整单崩溃），旧代码重跑同响应会复现崩溃——务必先拉到最新 main。`work/`（解析缓存+LLM 缓存+checkpoint）任务完成前不要删；缓存与 checkpoint 不进 git、只跟着本机走，换机只拉仓库等于从零重算（解析可分钟级重建，LLM 结果不带走）。
5. 与 T1 的可比性靠同参：不要改 chunk（runner 默认 6000）、temperature、max_tokens、超时；不要改服务端采样参数。
6. 时间预期：本地 LLM 仍是主耗时（单项目约 2.5–3h、三项目约 8–9h，另加首次向量索引）；与 T1/T3/T4 共用同一台 V100 时必须串行（8B 服务占约 29GB 显存），各自独立机器才可并行。

| 症状 | 判定与处置 |
|---|---|
| `skipped: local ML unavailable: OSError: We couldn't connect...` | 0.6B 未预下载到 HF 缓存：按 ENV_SETUP 第 3 节补 `snapshot_download` 后重跑；不要反复换 ml-python 路径 |
| `skipped: local ML unavailable: ModuleNotFoundError: torch` | `--ml-python` 指错了解释器：按第 4 节探测脚本重找并记录路径 |
| 冒烟/全量 `status=failed`（超时/非 JSON/枚举） | 先确认服务模型配置为官方原版、代码为最新修复版；仍失败保留原文停步回填 RESULT，不要调服务端参数硬凑 |
| 进程中断 | 恢复本地服务后原样重跑同一条全量命令（自带 `--resume`），已完成项目跳过；解析与 LLM 缓存都在 `work/` |

## 1. 档位定义

| 模块 | 配置 |
|---|---|
| 解析 | 本地 pdfplumber |
| 检索 | 本地混合检索（`local_enhanced_v1` 预设：Qwen3-Embedding-0.6B + Qwen3-Reranker-0.6B，本地运行） |
| LLM | 本地 Qwen3-8B（vLLM 服务，与 T1 同一服务配置） |
| 出网 | 无（向量与重排都在本地进程/子进程） |

对应 runner tier：`t2_local_enhanced`。金标：p001 72 / p002 70 / p003 71 条。

## 2. 前置条件

- [ ] 本地 8B 服务与 T1 相同：在 `evaluation/benchmark_v2/` 下执行 `./serve_local_llm.sh`
      （两档共用同一台机器时串行执行，
      先等 T1 的负责人释放服务，或本档全程独占机器）。若 `_v100_probe/` 缺失，
      先按 [ENV_SETUP.md](../../ENV_SETUP.md) 第 2 节重建 venv 与下载 Qwen3-8B，
      不要直接跑启动脚本。
- [ ] **runner 解释器**：同 T1，先完成 [ENV_SETUP.md](../../ENV_SETUP.md) 第 1 节
      （缺失时 `uv sync --frozen` 自建，3.11 的系统 python 不能直接跑 runner）。
- [ ] **ml-python**（关键依赖）：按 ENV_SETUP 第 4 节探测脚本确认并记下实际路径
      （不要照抄 `/opt/ml-env/bin/python`，实测该路径不存在；3.11 的 ML 环境可用，
      与 runner 的 3.12 `.venv` 分工不冲突）。
      **0.6B 模型不会自动下载**（worker 默认只读 HF 缓存，旧「首次运行自动下载」表述废止）：
      先按 ENV_SETUP 第 3 节预下载 `Qwen/Qwen3-Embedding-0.6B`、`Qwen/Qwen3-Reranker-0.6B`
      并确认缓存中有 safetensors（**缓存和模型不要提交**）。
      若冒烟报 `skipped: local ML unavailable: OSError: We couldn't connect...`，
      先查 HF 缓存是否预下载完整，再怀疑 ml-python 路径。
- [ ] 同机串行提醒：本档与 T1 不能同时在同一张 V100 上运行（8B 服务占约 29GB 显存）。

## 3. 执行步骤

### 第 1 步：起本地 8B 服务（终端 A）+ 验证 ml-python（终端 B）

```bash
cd evaluation/benchmark_v2 && ./serve_local_llm.sh
<ML_PYTHON> -c "import torch; print(torch.cuda.is_available())"   # 应为 True
```

### 第 2 步：F2 冒烟（含检索组件加载，必过）

```bash
cd <仓库根目录>
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t2_local_enhanced --projects p001 --allow-external \
  --ml-python <ML_PYTHON> \
  --report-dir evaluation/benchmark_v2/tasks/t2_local_enhanced/outputs/reports/smoke \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t2_local_enhanced/work/parsed_cache
```

通过标准：`t2_local_enhanced::p001` 为 `completed` 且抽取/判定正常。
若结果为 `skipped: local ML unavailable: ...`，先按报错原文分流：
`We couldn't connect to huggingface.co` 多半是 0.6B 模型未预下载（ENV_SETUP 第 3 节），
补预下载后重试；确认缓存完整仍失败再按第 2 节排查 ml-python 路径与依赖。
超过 2 次仍不通，执行第 5 节兜底并在 RESULT.md 注明，
不要自行改 runner。

### 第 3 步：全量三项目

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t2_local_enhanced --allow-external --llm-runs 1 --resume \
  --ml-python <ML_PYTHON> \
  --report-dir evaluation/benchmark_v2/tasks/t2_local_enhanced/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t2_local_enhanced/work/parsed_cache
```

预计 3–4.5h（含首次向量索引构建）。runner 按项目顺序执行。
chunk 口径：runner 默认 `--max-prompt-block-chars=6000`（四档统一，源于 T1 的 12000 长输出失败实测），
命令无需另加该参数；本地超时保持 600s。
**断点续跑**：中断后恢复本地服务、原样重跑同一条命令（自带 `--resume`，规则见
COMMON.md 第 8 节），已完成项目跳过、只丢当前一个项目；`work/` 缓存完成前不要删。
LLM 抽取调用与 T1 同模型同解析通道时**不会跨人共享缓存**
（缓存只在单次进程内），如机时紧可与 T1 负责人协调先后顺序。本档完成后的
14B 变体（`t2_local_14b`）不在你任务内，除非整合人另行指派。

## 4. 验收标准

- [ ] JSON 中三项目均 `completed`，`per_requirement` 条数 72/70/71，
      含召回、两种状态准确率、耗时、token。
- [ ] smoke 报告在 `outputs/reports/smoke/`。
- [ ] RESULT.md 已填：写明 ml-python 实际路径、本地模型/索引耗时中的异常（如有）、
      与 T1 的差异点（整合人会对比两档，数字必须可核）。
- [ ] `git status --short` 只有 `tasks/t2_local_enhanced/`；HF 缓存、模型、
      `work/` 均未提交。

## 5. 兜底

- ml-python 始终不可用：记录错误原文，用 `t2_local_enhanced` 命令改跑
  `--tiers t1_local` 不算你的档——直接在 RESULT.md 标注「本地 ML 不可用，未跑成，
  待整合人处置」并提交已有 smoke/失败证据，不要拿 BM25 结果冒充本地增强。

## 6. RESULT.md 模板（复制到 outputs/RESULT.md 填写）

```markdown
# T2 本地增强档结果
- 执行机器/GPU：
- 本地 LLM 服务：模型=/端口=
- ml-python 路径与 torch 版本：
- 冒烟结论（F2）：
- 最终报告 JSON：
- 关键结果表：
  | 项目 | 抽取数 | 抽取召回 | 状态准确率(matched子集) | 状态准确率(全量) | 耗时(s) |
  | p001 | | | | | |
  | p002 | | | | | |
  | p003 | | | | | |
- 观察要点（检索增强是否减少 missing/误判，与 T1 对比的初步印象）：
- 阻塞与偏差：
- 自查：git status 仅本文件夹；无模型/HF缓存/work/密钥文件
```
