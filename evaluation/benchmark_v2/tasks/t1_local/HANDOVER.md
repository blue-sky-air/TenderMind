# T1 全本地档交接手册（P002 → P003 接力）

> 适用：新机器（V100-SXM2-32GB）从全新环境接手 T1 全本地档，**不重跑 P001、不做 F2 冒烟**，直接续跑 P002 / P003。
> 本文档由前一位执行者维护并随 git 流转；每次交接后由完成者更新「第 8 节 交接状态表」。
> 公共规范见 [../COMMON.md](../COMMON.md)，档位任务说明见 [TASK.md](./TASK.md)，环境自举见 [../ENV_SETUP.md](../ENV_SETUP.md)。
>
> **本交接方案的特殊约定（经仓库负责人确认，覆盖 COMMON 第 3/8 节关于 work/ 不提交的规定，仅限 T1 交接期间）**：
> `evaluation/benchmark_v2/tasks/t1_local/work/`（解析缓存、LLM 缓存、checkpoint）**随 git 提交/拉取流转**，不再另发压缩包；
> 本文件夹 `.gitignore` 中的 `work/` 已注释掉以允许入库。除 `work/` 外仍遵守 COMMON：不提交模型/venv/密钥/日志，不改共享只读文件（dataset/generator/runner/prompt 等）。

---

## 0. 当前进度一览（2027-01-02 交接起点）

| 项目 | 状态 | 说明 |
|---|---|---|
| p001（F2 冒烟） | **completed**（已完成，勿重跑） | 报告 `outputs/reports/smoke/benchmark_v2_20270102T082840.json`；checkpoint 已入库 `work/stage_c_checkpoints/t1_local__p001.json` |
| p002 | **待执行（本次接手者负责）** | 金标 70 条需求；预计约 4.5–5.5h |
| p003 | 待执行（下一位接手者负责） | 金标 71 条需求；预计约 4.5–5.5h |

已落盘缓存（`work/` 当前约 8.7 MB，750 个文件）：

- `work/llm_cache/local8b-Qwen3-8B-t0-0-m4096/`：738 个 JSON，p001 全部成功调用（selection 83 + requirements 90 + material 102 + match 463）
- `work/parsed_cache/local/`：11 个 JSON（p001 tender + 10 份企业材料）
- `work/stage_c_checkpoints/t1_local__p001.json`：p001 完成记录（指纹 `a3d426700fef8a60a127b221ece0dde745fb058f1f7f35e8f85b9ae35c1fe32f`）

p001 关键结果（供 RESULT.md / 汇总引用，勿改）：

- `requirements_extracted=585`，`extraction_recall=0.9444`（68/72），
  `status_accuracy_on_matched=0.4706`（19/39），`status_accuracy_overall=0.4444`，
  `seconds=14266.656`，`token_usage_run={prompt:1504659, completion:278253, total:1782912}`
- 本次最长阻塞已由 PR #9 修复（`engine.py` 对 LLM 返回的重复 `block_ids` 去重），详见 `outputs/FIX_NOTES.md`。

---

## 1. 接手者硬性纪律（先通读）

1. **不要重跑 p001 / 不要重新做 F2 冒烟**：p001 的 checkpoint 与缓存已在仓库里，P002 只跑 `--projects p002`。
2. **跑完自己的项目就停手交给下一位**：
   - P002 接手者只跑 p002，**不要**跑 p003，也不要跑不带 `--projects` 的全量三项目命令（那会一口气跑 p002+p003）。
   - P003 接手者先只跑 p003，最后再跑一次全量三项目（全走 checkpoint，秒级出合并报告）。
3. **不要改任何影响缓存/指纹的参数或代码**：模型名/端口/served name、temperature/max_tokens（runner 硬编码）、chunk 默认 6000、`--parse-cache-dir` 路径、`--llm-runs 1`、`--ml-python` 不传。指纹组成：dataset 哈希 + `tiers` + `llm_runs` + `max_prompt_block_chars` + `ml_python` + LLM 端点参数；任一变化 → checkpoint 自动失效、从头重算（例如改 chunk 或模型名会重跑已完成的 p001/p002）。
4. **不要删 `work/`**（解析缓存 + LLM 缓存 + checkpoint 是接力命脉），也不要改其中的 JSON 内容。
5. **不要改共享只读文件**：`dataset/`、`generator/`、`run_benchmark.py`、prompt、`serve_local_llm.sh`、`tasks/COMMON.md` 等。发现 bug 只记录进 `outputs/RESULT.md`。
6. **模型目录 `_v100_probe` 不进 git、不可拷贝**：新机器必须按第 2 节重建 venv 并下载模型（约 24GB 磁盘）。
7. 交接用的 `work/` 现在是 git 跟踪内容：提交前 `git status --short` 应只出现 `tasks/t1_local/` 下文件（含 `work/` 新增/变更），以及无模型/venv/密钥/日志。

---

## 2. 新机器环境准备（全程约 20–30 分钟 + 模型下载时间）

> 依据 [../ENV_SETUP.md](../ENV_SETUP.md) 与已完成实测。假设：Linux、有 GPU（V100 32GB 或 ≥32GB 显存）、已装 `uv` 与 `/usr/bin/python3.12`、能访问 HuggingFace。

### 2.1 拉代码并切分支

```bash
git clone https://github.com/blue-sky-air/TenderMind.git
cd TenderMind
git checkout main && git pull
git log --oneline -5    # 须含 PR #9（d48de53，block_ids 去重修复）及其后最新提交；不得回退到 d48de53 之前
git checkout -b bench/t1_local-p002-<你的名字>   # P002 接手者；P003 换成 p003
```

### 2.2 确认 work 缓存已随仓库到位（P002 接手者）

```bash
ls evaluation/benchmark_v2/tasks/t1_local/work/stage_c_checkpoints/   # 应见 t1_local__p001.json
ls evaluation/benchmark_v2/tasks/t1_local/work/llm_cache/local8b-Qwen3-8B-t0-0-m4096 | wc -l  # p001 起点应为 738
ls evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache/local | wc -l                      # 起点应为 11
```

> 之后 P003 接手者：`stage_c_checkpoints/` 应同时有 `t1_local__p001.json` 与 `t1_local__p002.json`，`llm_cache` 文件数会增加（约 700+ 条/项目不等），`parsed_cache/local/` 会新增 p002 的 11 个文件（约 22 个）。

### 2.3 建 runner 解释器（可能已存在，缺了才建）

```bash
cd backend && uv sync --frozen && cd ..
backend/.venv/bin/python -c "from app.core.config import Settings; print(Settings().llm_model)"
```

> 能打印出值（无 `.env` 时打印 `None`）且无 `ModuleNotFoundError` 即通过；**不要**只跑 `import app`。

### 2.4 重建本地推理栈 `_v100_probe/`（新机器必做）

```bash
mkdir -p evaluation/benchmark_v2/_v100_probe && cd evaluation/benchmark_v2/_v100_probe
uv venv --python /usr/bin/python3.12 venv_vllm
uv pip install --python venv_vllm/bin/python 'vllm==0.8.5.post1' 'transformers==4.51.3'

cd /path/to/TenderMind   # 回仓库根目录
python3 -c "
from huggingface_hub import snapshot_download
snapshot_download('Qwen/Qwen3-8B',
    revision='b968826d9c46dd6066d109eabc6255188de91218',
    local_dir='evaluation/benchmark_v2/_v100_probe/models/Qwen3-8B')"
```

- 模型约 16.4GB；`transformers==4.51.3` 必须固版（5.x 与 vLLM 0.8.5 冲突）。
- 若下载慢/受限，可设置 `HF_ENDPOINT=https://hf-mirror.com` 后再执行 `snapshot_download`。
- **校验 `generation_config.json` 为官方原版**（不得带 `max_new_tokens` / 重复惩罚字段），sha256 应为：

```bash
sha256sum evaluation/benchmark_v2/_v100_probe/models/Qwen3-8B/generation_config.json
# 应为 2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2
# 若不一致，从官方 revision 重新下载该单文件，勿手改
```

### 2.5 `.env` 检查（T1 不需要任何远程 key）

```bash
# 可选：T1 档不需要 .env；若仓库根目录已有 .env，必须确认没有下面两行：
grep -E "^LLM_(TEMPERATURE|MAX_TOKENS)=" .env || echo "OK: 无冲突设置"
```

> T1 使用 runner 硬编码的 `local8b` 设置：`base_url=http://127.0.0.1:8000/v1`、`model=Qwen3-8B`、`temperature=0.0`、`max_tokens=4096`、`timeout=600s`、`enable_thinking=false`。

---

## 3. 启动本地 LLM 服务（每个接手者必做，保持开启）

开一个终端（或 tmux 会话），在仓库根目录执行：

```bash
nvidia-smi --query-gpu=name,memory.total --format=csv   # 确认 V100 32GB 且空闲
cd evaluation/benchmark_v2 && bash ./serve_local_llm.sh
```

- 默认：模型 `_v100_probe/models/Qwen3-8B`、端口 `8000`、served name `Qwen3-8B`、`max_model_len=32768`、监听 `127.0.0.1`。
- 等待约 1.5–2.5 分钟，另开终端确认：

```bash
curl -s http://127.0.0.1:8000/v1/models
# 返回中须有 "id": "Qwen3-8B" 与 "max_model_len": 32768
```

> 服务会占约 28–29GB 显存；同一台 V100 上**不要**同时跑其他档位任务。启动脚本日志可重定向到 `/tmp/vllm_serve.log`（勿放仓库内）。

---

## 4. P002 接手者：执行命令（只跑 p002）

在**仓库根目录**原样执行（保留 `--resume`、`--llm-runs 1`、不传 `--ml-python`、不改 chunk 默认值）：

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --projects p002 --allow-external --llm-runs 1 --resume \
  --report-dir evaluation/benchmark_v2/tasks/t1_local/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache
```

- 预期耗时约 4.5–5.5h（p001 实测约 3.96h，单项目约 800 次 LLM 调用；8B 生成约 30–40 tok/s）。
- 解析缓存：p002 的 11 份文档会重新解析并写入 `work/parsed_cache/local/`（pdfplumber，分钟级，本地完成）。
- 长输出调用（约 2 分钟、4096 截断后自动拆分）属正常形态，不要因单次慢就杀进程；**整单超过约 3.5 小时无新增 `work/llm_cache` 文件**再怀疑异常，按第 6 节处理。
- 进程 stdout 有缓冲，日志空不代表没在跑；查看进度用：

```bash
ls evaluation/benchmark_v2/tasks/t1_local/work/llm_cache/local8b-Qwen3-8B-t0-0-m4096 | wc -l
tail -2 /tmp/vllm_serve.log
grep -c "chat/completions" /tmp/vllm_serve.log
nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader
```

- 成功结束标准：`outputs/reports/` 下生成新时间戳 JSON，`stage_c["t1_local::p002"]["status"] == "completed"`，`per_requirement` 条数 = 70；`work/stage_c_checkpoints/t1_local__p002.json` 出现。

**P002 跑完后必做（交接前）**：

1. 回填 `outputs/RESULT.md`：更新 p002 行（抽取数、抽取召回、状态准确率两列、耗时）与说明（如使用 `--projects p002` 单独执行，p001 来自 checkpoint、p003 未跑）；
2. 更新本文档第 8 节「交接状态表」，登记 p002 报告文件名、耗时、token 用量与 `llm_cache`/`parsed_cache`/`stage_c_checkpoints` 文件数；
3. 自查并提交/推送（见第 7 节），通知 P003 接手者。

> **不要**在 P002 阶段跑 `--projects p003` 或不带 `--projects` 的全量命令；否则会把 p003 也跑掉。

---

## 5. P003 接手者：执行命令（先 p003，再收口合并报告）

### 5.1 接手检查

- 拉取含 P002 结果的提交（见第 7 节流程）：`work/stage_c_checkpoints/` 应有 `t1_local__p001.json` 和 `t1_local__p002.json`；`outputs/reports/` 有 p002 报告；
- 按第 2.3、2.4、2.5 节建好 venv 与 `_v100_probe`（如果这台也是新机器），按第 3 节起 vLLM 并确认 `/v1/models`。

### 5.2 跑 p003

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --projects p003 --allow-external --llm-runs 1 --resume \
  --report-dir evaluation/benchmark_v2/tasks/t1_local/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache
```

- 预期耗时约 4.5–5.5h；成功标准：新报告 JSON 中 `t1_local::p003 status=completed`、`per_requirement` 条数 = 71；`work/stage_c_checkpoints/t1_local__p003.json` 出现。
- 若中断/失败，按第 6 节原样重跑同一条命令（checkpoint 只认 completed，失败项目重试）。

### 5.3 收口：生成包含三项目的最终报告（秒级，全走 checkpoint）

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --allow-external --llm-runs 1 --resume \
  --report-dir evaluation/benchmark_v2/tasks/t1_local/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache
```

- 确认日志/报告：`stage_c` 中 `t1_local::p001`/`p002`/`p003` 三条均为 `completed`，`per_requirement` 条数分别 72/70/71；
- 以 `outputs/reports/` 下最后一份完整 JSON 为**最终报告 JSON**（在 `RESULT.md` 中注明文件名；`smoke/` 下是历史冒烟记录不删）；
- 回填 `RESULT.md` 的 p003 行与最终报告 JSON 名、更新 `HANDOVER.md` 第 8 节；
- 提交推送提 PR（第 7 节），任务完成。

> 注：最终合并命令只读 checkpoint 不调 LLM（服务保持/不保持运行均可），但它仍会打印 `_resume` 的 `skipped_completed_keys`，three 条 key 均在列即为正确。

---

## 6. 断点续跑与常见故障处理

| 场景 | 处理 |
|---|---|
| 进程被杀 / 断网 / 机器重启 / 手动停 | 重启 vLLM 服务后**原样重跑当前阶段同一条命令**（已带 `--resume`）。已完成项目按 checkpoint 跳过，最多损失当前正在跑项目里尚未落盘的调用（LLM 磁盘缓存已逐条落盘） |
| 报告里 `_resume.skipped_completed_keys` 没出现预期条目 | 检查是否改了参数（模型名/端口/chunk/`--llm-runs`/`--ml-python`）或 dataset 有变动导致指纹失效；指纹保护会从头重算，属正常保护，**不要**删缓存强凑 |
| `LLM transport error` 秒级失败 | 服务没起/端口或 served name 不对：先 `curl http://127.0.0.1:8000/v1/models`，必要时重启 `bash ./serve_local_llm.sh`；不要反复重跑命令 |
| `status=failed` 且 error 为超时/非 JSON/枚举违规/校验错误 | 保留错误原文与报告 JSON，记入 `RESULT.md` 并汇报；**不要**调服务端 `generation_config.json` 或改 runner/prompt 硬凑；若已修复重跑同命令会命中已有缓存 |
| 长调用很慢（单次约 2 分钟、4096 截断） | 正常形态（引擎会自动对半拆分并跳过坏块），不要杀进程；超过约 3.5h 无新增 `llm_cache` 文件再排查 |
| 显存不足/其他任务占卡 | 确认只有本档 vLLM 在跑；`nvidia-smi` 查看；同一 V100 必须串行排期 |

---

## 7. 交接提交/合并流程（P002 → P003 的 git 操作）

> 本档 work 已纳入 git 跟踪（见文首特别约定）。每次交接必须把 `work/` 的新增/变更、`outputs/reports/`、`RESULT.md`、`HANDOVER.md` 一起提交。

### 7.1 每个接手者完成后（P002 同理 P003）

```bash
# 1) 确认只动了本文件夹（work/ 现已跟踪，会显示修改与新增）
git status --short
# 2) 确认无模型/venv/密钥/日志大文件；日志/模型目录不应出现
git ls-files --cached | grep -Ei '\.(safetensors|gguf|pt|pth|bin|onnx)$' || true
# 3) 提交
git add evaluation/benchmark_v2/tasks/t1_local/
git commit -m "bench(t1_local): p002 完成并提交缓存交接（work 随 git 流转）"
# 4) 推送并开 PR（分支名见第 2.1 节）
git push -u origin bench/t1_local-p002-<你的名字>
```

PR 标题示例：`bench(t1_local): p002 完成并交接 p003`；描述按 [../COMMON.md](../COMMON.md) 第 5 节模板，但注明「本 PR 含 work/ 缓存（交接例外，经负责人确认）」并列出 p002 报告 JSON 路径、关键数字、`_resume` 是否命中 p001/p002 等。

### 7.2 下一位接手者如何拿到 work

优先：让上一位的 PR 尽快合并到 `main`，下一位 `git checkout main && git pull` 后开自己的分支。
备选（来不及等合并）：直接 `git fetch origin bench/t1_local-p002-<名字>` 并 `git checkout -b bench/t1_local-p003-<名字> FETCH_HEAD`（确保基线含 PR #9 修复）。

> 每次交接前，上一位务必确认 `git status` 中 `work/` 的修改与新增**已提交且已推送**（`git log --stat` 能看到新增缓存/checkpoint），否则下一位拉不到缓存等于从零重算。

---

## 8. 交接状态表（由每阶段完成者填写/更新）

| 阶段 | 执行人/机器 | 项目 | status | 报告 JSON（`outputs/reports/`） | 耗时(s) | token(prompt/completion/total) | `llm_cache` 文件数 | `parsed_cache` 文件数 | checkpoint 文件 |
|---|---|---|---|---|---|---|---|---|---|
| 阶段一（起点） | 前执行者 / V100 32GB | p001（冒烟） | completed | `smoke/benchmark_v2_20270102T082840.json` | 14266.656 | 1504659 / 278253 / 1782912 | 738 | 11 | `t1_local__p001.json` |
| 阶段二 | （待填）/ V100 32GB | p002 | | | | | | | `t1_local__p002.json` |
| 阶段三 | （待填）/ V100 32GB | p003 | | | | | | | `t1_local__p003.json` |
| 收口 | 阶段三执行人 | p001+p002+p003 | | 最终合并 JSON： | — | — | | | |

**交接备注（阶段一 → 阶段二，2027-01-02）**：

- 代码基线：`main` 含 PR #9（`d48de53`，`engine.py` block_ids 去重修复，见 `outputs/FIX_NOTES.md`）；测试 178 passed/1 skipped。
- `work/` 起点 8.7MB / 750 文件（见第 0 节），p001 已 completed；p002/p003 未开始。
- `.gitignore` 中 `work/` 已放开（交接例外）；`_v100_probe` 仍在根 `.gitignore` 忽略范围内，新机器须重建。
- 环境实测版本：`vllm==0.8.5.post1`、`transformers==4.51.3`、Python 3.12.3、`Qwen/Qwen3-8B` revision `b968826d9c46dd6066d109eabc6255188de91218`（FP16）、`generation_config.json` sha256 `2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2`。

**交接备注（阶段二 → 阶段三，待 P002 完成者填写）**：

- p002 报告 JSON 文件名 / 耗时 / token：
- `work/` 新增文件规模（`llm_cache` / `parsed_cache` 文件数、checkpoint）：
- 异常、偏差与注意事项：
