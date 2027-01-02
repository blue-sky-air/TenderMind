# T3 混合性价比档任务说明（负责人 C）

> 先读 [../COMMON.md](../COMMON.md)（分支/PR/禁止提交清单）。
> 本档是比赛主推档：材料检索留本地、LLM 用远程便宜档——验证「只花远程 LLM 的钱能买回多少质量」。产出只进 `tasks/t3_hybrid/`。

## 给执行 agent 的硬性注意事项（全量版，动手前通读）

**执行协议（不要跳步）**：① 拉最新 main（须为含 PR #9 的最新 main（`d48de53` 或更新，`git log --oneline -3` 确认），尤其 temperature 已回滚为设置驱动默认 0、且含 PR #9 的 block_ids 去重修复）开个人分支 → ② 按 [../ENV_SETUP.md](../ENV_SETUP.md) 第 1 节自举 runner + 第 3 节预下载 0.6B + 第 4 节探测 ml-python → ③ 第 2 步先验本地 ML 加载（见下）再冒烟 → ④ 全量三项目 → ⑤ 回填 `outputs/RESULT.md`（token 数必填）→ ⑥ git 自查 → ⑦ 推分支提 PR。

**本档专属注意**：
1. 本档不需要起本地 8B 服务（省机时）；但本地向量/重排子进程仍需 GPU 与 ml-python，机器上若有他人 8B 服务在跑（占约 29GB），先协调串行，不要硬挤显存。
2. **先 Stage B 验加载再冒烟**（避免把缓存缺失误判成 ml 不可用而切兜底）：
   `backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py --stages B --projects p001 --ml-python <ML_PYTHON> --report-dir evaluation/benchmark_v2/tasks/t3_hybrid/outputs/reports/stage_b_check --parse-cache-dir evaluation/benchmark_v2/tasks/t3_hybrid/work/parsed_cache`
   `hybrid_local` 显示数值指标（非 skipped）才进入冒烟；报 `We couldn't connect...` 先补 0.6B 预下载（ENV_SETUP 第 3 节）。**该 Stage B 的 `hybrid_local` 数同时是已取消 T2 的唯一检索增量证据**，请把三变体数值如实抄进 RESULT.md（整合人写报告时引用，不用你额外测）。
3. 远程 LLM 一律走 runner 命令，**禁止自己裸调端点探活**（网关缺会话头/推理参数会 400 或空内容）；也不要在 `.env` 里设置 `LLM_TEMPERATURE`/`LLM_MAX_TOKENS`（runner 已按档注入 temp=0、远程不传 max_tokens；若 `.env` 有这两项先删行——远程档已显式隔离为不传上限，但 temperature 以 runner 注入为准仍不要自设）。
4. 引擎拆分兜底对远程档同样生效但正常路径不应触发；若报告里出现大面积 pending，优先怀疑网络/限流中断，恢复后带 `--resume` 重跑（已完成项目不重复消耗 token）。
5. token 用量是本档交付核心：每条结果的 `token_usage_run` 必须保留进 RESULT.md 汇总表（价格由整合人统一折算，你不要自行估算费用口径）。
6. 时间预期：远程端到端约 37 分钟/项目量级（6000 chunk 下调用数更多、略长），三项目约 2–3h；本地索引构建只在首个项目发生一次。

| 症状 | 判定与处置 |
|---|---|
| `skipped: local ML unavailable` | 先查 0.6B HF 缓存是否齐备（ENV_SETUP 第 3 节），再查 ml-python；确认缓存无误仍失败才用第 5 节兜底 `t3_hybrid_bm25` 并在 RESULT/PR 注明 |
| 远程调用 400/空内容 | 多半是绕过了 runner 自己裸调：停用裸调用方式，改走 TASK.md 命令 |
| 进程中断/网络断 | 原样重跑同一条全量命令（自带 `--resume`）；checkpoint 只认 completed 条目，失败项目重跑，已完成项目不重复花 token |
| 大面积 pending_review | 看是否本地服务/网络中途掉线（匹配失败会记 pending 不整单失败）；恢复后对该项目带 `--resume` 重跑整项目（该条目未 completed 不会被跳过） |

## 1. 档位定义

| 模块 | 配置 |
|---|---|
| 解析 | 本地 pdfplumber |
| 检索 | 本地混合检索（`local_enhanced_v1`：本地 Embedding-0.6B + Reranker-0.6B） |
| LLM | 远程默认（`.env` 的 `LLM_MODEL`，当前为 deepseek-v4.1-flash，temperature=0） |
| 出网 | 仅 LLM 调用（材料候选文本送远程 LLM；解析与向量不出网） |

对应 runner tier：`t3_hybrid`；兜底档 `t3_hybrid_bm25`（见第 5 节）。
金标：p001 72 / p002 70 / p003 71 条。远程费用按本档 `token_usage_run` 折算，
你只需把 token 数如实带回（价格由整合人按公开单价统一口径计算，三人不要各算各的）。

## 2. 前置条件

- [ ] **runner 解释器**：先完成 [ENV_SETUP.md](../ENV_SETUP.md) 第 1 节
      （缺失时 `uv sync --frozen` 自建）。
- [ ] **ml-python** 可用（本地向量/重排子进程；原 T2 已取消，本档是现行唯一需要本地向量组件的档位）：
      按 ENV_SETUP 第 4 节探测确认并记下实际路径。
      **0.6B 模型必须先预下载**（ENV_SETUP 第 3 节；worker 默认只读缓存、不会自动下载）。
      若冒烟 `skipped: local ML unavailable` 先查缓存是否完整，确认缓存无误后再怀疑依赖，
      **不要立刻切兜底档 `t3_hybrid_bm25`**。HF 缓存/模型不要提交。
- [ ] 远程 LLM key 就位：仓库根 `.env` 含 `LLM_BASE_URL/API_KEY/MODEL`
      （只核对键存在，不要把值写进任何文档）。本任务数据为合成数据，
      使用 `--allow-external` 确认远程调用范围。
      远程 LLM **一律经 runner 调用**（已注入会话头与 `reasoning_effort=none`），
      不要自己写裸 POST 探活（网关会 400 或空内容，详见 ENV_SETUP 第 5 节）。
- [ ] 不需要本地 8B 服务、不要起 vLLM（本档省机时：远程调用以网络等待为主，
      本地只跑 0.6B 向量组件）。与 T1、T4 同机时仍建议串行使用 GPU，
      避免本地 ML 子进程与他人 8B 服务抢显存。

## 3. 执行步骤

### 第 1 步：冒烟（p001，验证远程 LLM + 本地检索双通道）

```bash
cd <仓库根目录>
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t3_hybrid --projects p001 --allow-external \
  --ml-python <ML_PYTHON> \
  --report-dir evaluation/benchmark_v2/tasks/t3_hybrid/outputs/reports/smoke \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t3_hybrid/work/parsed_cache
```

通过标准：`t3_hybrid::p001` 为 `completed`，`requirements_extracted` 数百条属正常
（生产管线抽取量大，本地冒烟同配置单项目曾为 886 条/806 次调用/221 万 tokens，
约 37 分钟——你的混合档应与此量级相当），含非零 token 用量。
若为 `skipped: local ML unavailable`，先按 ENV_SETUP 第 3 节补预下载 0.6B 模型并确认
缓存完整；确认缓存无误仍失败再按第 2 节排查 ml-python，只有本地 ML 确实不可用才转第 5 节兜底流程。

### 第 2 步：全量三项目

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t3_hybrid --allow-external --llm-runs 1 --resume \
  --ml-python <ML_PYTHON> \
  --report-dir evaluation/benchmark_v2/tasks/t3_hybrid/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t3_hybrid/work/parsed_cache
```

预计 1.5–2.5h。本地解析缓存落在 `work/parsed_cache/local/`。
chunk 口径：runner 默认 `--max-prompt-block-chars=6000`（现行三档统一，源于 T1 的 12000 长输出失败实测），
本档远程 LLM 无需改命令；token 用量以实际运行记录为准。
**断点续跑**：中断后原样重跑同一条命令（自带 `--resume`，规则见 COMMON.md 第 8 节），
已完成项目跳过不重复消耗远程 token；只有当前正在跑的一个项目可能需要重跑。

## 4. 验收标准

- [ ] JSON 三项目均 `completed`，`per_requirement` 条数 72/70/71。
- [ ] 每条结果含 `token_usage_run`（prompt/completion/total）——整合人靠它算钱，
      缺失即不验收。
- [ ] RESULT.md 注明远程模型名（以 `.env` 的 `LLM_MODEL` 为准，如 deepseek-v4.1-flash）、
      ml-python 路径、实际使用的档位 id（`t3_hybrid` 或兜底的 `t3_hybrid_bm25`）。
- [ ] smoke 报告在 `outputs/reports/smoke/`；`git status` 只有 `tasks/t3_hybrid/`；
      无 key、无模型、无缓存文件提交。

## 5. 兜底（ml-python 始终不可用时）

改用 BM25 检索版混合档跑全量（远程 LLM 不变），并在 PR/RESULT 中显著注明
「实际运行 t3_hybrid_bm25，本地向量组件不可用」：

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t3_hybrid_bm25 --allow-external --llm-runs 1 --resume \
  --report-dir evaluation/benchmark_v2/tasks/t3_hybrid/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t3_hybrid/work/parsed_cache
```

不要为了跑通改 runner 或预设配置。

## 6. RESULT.md 模板（复制到 outputs/RESULT.md 填写）

```markdown
# T3 混合性价比档结果
- 执行机器/GPU：
- ml-python 路径与 torch 版本：
- 远程模型（.env LLM_MODEL）：
- 实际档位（t3_hybrid / t3_hybrid_bm25 兜底）：
- 冒烟结论：
- 最终报告 JSON：
- 关键结果表（token 总数必填，供整合人折算费用）：
  | 项目 | 抽取数 | 抽取召回 | 状态准确率(全量) | 耗时(s) | prompt_tokens | completion_tokens |
  | p001 | | | | | |
  | p002 | | | | | |
  | p003 | | | | | |
- 阻塞与偏差：
- 自查：git status 仅本文件夹；无密钥/模型/缓存文件
```
