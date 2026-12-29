# T1 全本地档任务说明（负责人 A）

> 先读 [../COMMON.md](/home/blue/code/TenderMind/evaluation/benchmark_v2/tasks/COMMON.md:1)（分支/PR/禁止提交清单）。
> 本档是隐私上限档：全部模块不出网。产出只进 `tasks/t1_local/`。

## 1. 你的档位定义

| 模块 | 配置 |
|---|---|
| 解析 | 本地 pdfplumber（local 通道） |
| 检索 | BM25 Scheme A（`local_privacy_v1` 预设，无向量、无 reranker） |
| LLM | 本地 Qwen3-8B（FP16，vLLM 服务，关思考模式） |
| 出网 | 无（本地端点 127.0.0.1，本档验证「材料零外发」下限质量） |

对应 runner tier：`t1_local`。金标期望：p001 72 条 / p002 70 条 / p003 71 条需求。

## 2. 前置条件（动手前逐项确认，打勾的写进 RESULT.md）

- [ ] 云端 V100 32GB 可用；`evaluation/benchmark_v2/_v100_probe/venv_vllm/` 与
      `models/Qwen3-8B` 存在（缺失时按 `V100_INFERENCE_AGENT_BRIEF.md` 第 6.2 节重建，
      模型只从 HF 官方 `Qwen/Qwen3-8B` 下载，**模型文件不要提交进仓库**）。
- [ ] backend 侧运行环境可用：`backend/.venv/bin/python -c "import app"`（在 `backend/` 下）
      或按 CLOUD_RUNBOOK 第 0 节确认的 runner 解释器。
- [ ] 无需任何远程 key（本档不调用远程服务；命令仍带 `--allow-external` 仅作流程确认）。

## 3. 执行步骤

### 第 1 步：起本地 LLM 服务（终端 A，保持开启）

```bash
cd evaluation/benchmark_v2
./serve_local_llm.sh        # 默认 Qwen3-8B / 8000 端口 / max-model-len 32768
```

### 第 2 步：F2 冒烟关卡（必过，报告进 smoke 子目录）

```bash
cd <仓库根目录>
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --projects p001 --allow-external \
  --report-dir evaluation/benchmark_v2/tasks/t1_local/outputs/reports/smoke \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache
```

通过标准（对照 `stage_c` 结果 `t1_local::p001`）：
`status=completed`、`requirements_extracted` 数十条以上（几百条属正常，生产管线抽取量大）、
不是大面积 `pending_review`。若抽取为 0 或全 pending，多半 thinking 未关或模型名不符
（默认 served name `Qwen3-8B`），**停下来排查，不要全量跑**，把现象写进 RESULT.md。

### 第 3 步：全量三项目（轮次锁死 1）

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --allow-external --llm-runs 1 --resume \
  --report-dir evaluation/benchmark_v2/tasks/t1_local/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache
```

说明：本地解析缓存落在 `work/parsed_cache/local/`，重跑同命令自动复用；
耗时主要在 LLM 匹配（生产管线每项目约 800 次调用），8B 生成约 25 tok/s，
全量预计 2.5–4h。runner 按项目顺序执行（p001→p002→p003）。
**断点续跑**：中断后重启本地服务并原样重跑同一条命令即可（命令自带 `--resume`，
规则见 COMMON.md 第 8 节）；已完成项目会跳过，只丢当前正在跑的一个项目。
`work/` 下的解析/LLM 缓存是续跑的依据，任务完成前不要删。

## 4. 验收标准（提交前自查）

- [ ] 报告 JSON 中 `t1_local::p001/p002/p003` 三条均为 `completed`，
      `per_requirement` 条数与金标一致（72/70/71），含
      `extraction_recall`、`status_accuracy_on_matched`、`status_accuracy_overall`、
      `seconds`、`token_usage_run`（本地 token 只记不用计费）。
- [ ] `outputs/reports/smoke/` 下有冒烟那一次的 JSON。
- [ ] 已填 `outputs/RESULT.md`（模板见第 6 节），数字与 JSON 对得上。
- [ ] `git status --short` 只含 `tasks/t1_local/` 下文件；模型目录在 `_v100_probe/`
      （已被根 .gitignore 忽略，不要强制添加）；`work/` 已被本文件夹 .gitignore 忽略。

## 5. 阻塞与兜底

- vLLM 起不来：按说明书结论固定版本（vllm 0.8.5.post1 + transformers 4.51.3），不要升级试错。
- 单项目耗时远超预期（>3h/项目）：先完成已跑项目，在 RESULT.md 注明实际进度后提交部分结果。
- 任何 runner 报错：记录错误原文与命令进 RESULT.md，不要改 `run_benchmark.py`。

## 6. RESULT.md 模板（复制到 outputs/RESULT.md 填写）

```markdown
# T1 全本地档结果
- 执行机器/GPU：
- 本地服务：模型=/端口=/served name=
- 冒烟结论（F2）：通过/不通过；smoke JSON 文件名：
- 最终报告 JSON：
- 关键结果表：
  | 项目 | 抽取数 | 抽取召回 | 状态准确率(matched子集) | 状态准确率(全量) | 耗时(s) |
  | p001 | | | | | |
  | p002 | | | | | |
  | p003 | | | | | |
- 与远程档对比时可引用的本档要点（质量量级、耗时量级）：
- 阻塞与偏差：（无 / 如实写；含未完成项目与原因）
- 自查：git status 仅本文件夹；无模型/venv/缓存/密钥文件
```
