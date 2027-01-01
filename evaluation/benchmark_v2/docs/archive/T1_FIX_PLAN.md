# T1 长输出阻塞修复计划（云端 agent 执行版）

> 交付对象：在云端 V100（32GB）上执行并实测本计划的 agent。
> 背景证据：`tasks/t1_local/outputs/RESULT.md` 三轮试错记录（12000 chunk、6000 chunk、
> 超时 1800s、temperature 0.6、重复惩罚均已试过，全部卡在同一类调用）。
> 本计划已由整合人拍板四项决策，agent 按步骤执行、无需再决策；遇到与计划不符的现象
> 按第 10 节记录并停步，不要临场改方案（尤其不要改 prompt、数据集、chunk 默认值）。

## 0. 已拍板决策（不可更改）

| # | 决策 | 说明 |
|---|---|---|
| D1 | 四档统一 `temperature=0` | 禁止采样：可复现 + 横向可比。禁止把 0.6 之类采样值设为生产 provider 默认 |
| D2 | chunk 保持统一 6000 | 不再改 `--max-prompt-block-chars` 默认值，不做本地档特殊化 |
| D3 | 引擎拆分兜底 + 单块跳过 | 抽取类调用失败时对半拆分递归；拆到单块仍失败则记录诊断跳过该块、继续整单（不得整单失败） |
| D4 | 输出上限只给本地档 | 新增 `max_tokens` 设置项，仅 local8b/local14b 设 4096；远程不传（保持现状） |
| D5 | 不碰服务端魔法参数 | `_v100_probe/models/Qwen3-8B/generation_config.json` 恢复官方原版（去掉自加的 max_new_tokens/repetition_penalty/frequency_penalty），禁止再调参绕过 |

## 1. 根因定性（执行前须理解，写进验证报告）

- 引擎抽取分两趟对 tender 调用 LLM：先对每个 chunk 做【选择】调用（短输出，返回 block id），
  再对选中块做【抽取】调用（长输出，返回需求草稿列表，单次可达 20+ 条）。
- 6000 chunk 下 tender 共 83 个 chunk：三轮实测都精确在 **83 次选择调用全部成功、第 84 次（第一次抽取调用）失败**。
- 机理：本地 8B 在该长结构化列表输出上 greedy 解码陷入重复循环，输出远超合理长度，
  直到上下文/超时/截断，表现为超时、非 JSON、或尾部条目枚举违规；提供商无 `max_tokens`
  上限时 runaway 无界。远程 deepseek 未触发该问题；引擎抽取循环无失败隔离，单点失败拖垮整单。
- 修复思路对应三层：`max_tokens` 限长（止损）→ 引擎拆分（绕开长输出）→ 单块跳过（保底完成）。

## 2. 当前代码状态（执行前核对，任一不符先停下报告）

| 位置 | 现状（已合入 main 的第三轮改动） | 本计划处置 |
|---|---|---|
| `backend/app/providers/llm/provider.py:202` | `"temperature": 0.6` 硬编码（全局生效） | 改为读设置，默认 0（第 4 步） |
| `run_benchmark.py` `_settings_for_tag("local8b")` | `llm_timeout_seconds=1800.0` | 改回 600.0（第 5 步） |
| `run_benchmark.py` `_settings_for_tag("local14b")` | `llm_timeout_seconds=600.0` | 不变 |
| `run_benchmark.py` `_settings_for_tag("remote")` | timeout 180s、retries 1 | 不变 |
| `run_benchmark.py` chunk 默认 | `--max-prompt-block-chars=6000` | 不变 |
| 本地模型 `generation_config.json` | 曾被改过（各轮试错） | 恢复官方原版（第 3 步） |

## 3. 第 0 步：环境与工作区

```bash
git checkout main && git pull        # 确认在含 PR #3/#4 的最新 main
# runner 解释器缺失时按 ../tasks/ENV_SETUP.md 第 1 节 uv sync 自建并用 Settings 导入校验
# 恢复官方 generation_config（被忽略的本地文件，不进 git；先备份现文件再还原）：
cp _v100_probe/models/Qwen3-8B/generation_config.json /tmp/generation_config.bak 2>/dev/null || true
python3 -c "
from huggingface_hub import hf_hub_download
hf_hub_download('Qwen/Qwen3-8B', 'generation_config.json',
                revision='b968826d9c46dd6066d109eabc6255188de91218',
                local_dir='_v100_probe/models/Qwen3-8B')"
git checkout -b fix/t1-long-output-<你的名字>   # 分支规范见 COMMON.md 第 2 节
```

保留 `evaluation/benchmark_v2/tasks/t1_local/work/` 已有解析缓存（第 7 步续跑要用）；
其中的 `llm_cache/` 将因第 5 步命名空间变更自动失效（预期内，不要删去硬凑命中）。

## 4. 第 1 步：Provider 设置化 temperature 与 max_tokens（生产代码）

文件：`backend/app/core/config.py`、`backend/app/providers/llm/provider.py`

1. `config.py` 在 LLM 设置区（`llm_timeout_seconds` 附近，约第 52 行）新增：
   ```python
   llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
   # Optional output cap sent as max_tokens; unset keeps provider/server default.
   llm_max_tokens: int | None = Field(default=None, gt=0)
   ```
   注意现有 env 解析：空字符串 env 应保持兼容（参考 `llm_enable_thinking` 的空值处理，
   若该文件对可选数值字段 void 默认行为无碍则不必改；以不破坏既有 `.env` 为准，跑第 6 步测试确认）。
2. `provider.py` 请求体（约第 199–210 行）：
   - `"temperature": 0.6` 改为 `"temperature": self._settings.llm_temperature`；
   - 在 `enable_thinking` 扩展块旁加：
     ```python
     if self._settings.llm_max_tokens is not None:
         request_body["max_tokens"] = self._settings.llm_max_tokens
     ```
3. 行为等价性要求：默认配置（不设新字段）时请求体与改动前**除 temperature 回到 0 外**无其他差异；
   temperature=0 时不传 max_tokens（远程档零影响）。

## 5. 第 2 步：Runner 本地档设置（仅 benchmark runner）

文件：`evaluation/benchmark_v2/run_benchmark.py`

1. `_settings_for_tag`：
   - `local8b`：`llm_timeout_seconds` 1800.0 → **600.0**；新增
     `"llm_temperature": 0.0, "llm_max_tokens": 4096`。
   - `local14b`：timeout 保持 600.0；新增同上 temperature/max_tokens 两项。
   - `remote`：新增 `"llm_temperature": 0.0`（max_tokens 不设，保持不传）。
2. 指纹与缓存命名空间（防 0.6 时期缓存污染复用）：在 `_stage_c_fingerprint` 的
   每 tag endpoint 组件中加入 `temperature` 与 `max_tokens` 两项；
   `TaggingCachingProvider` 的 namespace 改为
   `f"{tag}-{model}-t{temperature}-m{max_tokens}"`（现拼装处在 `stage_c` 的 providers 构造循环）。
   结果：旧 `llm_cache/local8b-Qwen3-8B/` 的 0.6 采样条目不会被新运行误命中；无需手动删缓存。

## 6. 第 3 步：引擎抽取失败拆分兜底（生产代码，核心改动）

文件：`backend/app/services/analysis/engine.py`

适用范围（按此顺序改，每天只动这三处循环）：
1. tender 选择循环（约第 642 行 `for chunk in _chunk_entries(entries, ...)`，select 调用）；
2. tender 抽取循环（约第 681 行，extract_requirements 调用）；
3. 材料抽取循环（约第 892 行，extract_materials 调用）。

> 匹配循环不改：单需求匹配失败已有 `matching_call_failures` 计数与 pending 兜底（约第 1159 行），
> 属既有容错，不在本次范围。

实现要求（结构不限，但必须满足语义）：

1. 把每个循环中「对一个 chunk 发一次 `complete_json` + 后续验证/合并」的整段抽成一个
   以 `chunk: list[_BlockEntry]` 为入参的内部处理函数（闭包即可），循环体改为调用它。
2. 外层包一层拆分执行：
   ```python
   def run_chunk(chunk):
       try:
           process(chunk)
       except LLMRequestError as exc:
           if getattr(exc, "run", None) is not None:
               provider_runs.append(exc.run)      # 失败尝试的 run meta 保留可观测
           if len(chunk) <= 1:
               diagnostics.<失败记录>.append(f"chunk_skipped:<阶段>:<pages/block_ids 摘要>")
               return
           mid = len(chunk) // 2
           run_chunk(chunk[:mid]); run_chunk(chunk[mid:])
   ```
   - 选择循环的单块跳过 = 该块不进 `selected_entries`（后续抽取自然不含它）；
     抽取循环的单块跳过 = 该块需求不产出；材料循环的单块跳过 = 该块事实不合并。
     三者都必须在诊断里可追溯（见第 3 点）。
   - 只捕获 `LLMRequestError`（含 timeout/schema/JSON/length 等一切提供商失败）；
     其他异常（如代码 bug、EvidenceValidationError）**不要**被吞，按现状上抛。
   - `_progress(...)` 调用保留在每次底层调用前（拆分后每个子 chunk 各报一次进度即可）。
   - `diagnostics.material_chunks` 等既有计数保持按「底层实际调用」语义：原代码每 chunk
     调用前 +1；拆分后每个子 chunk 调用计一次（总数可大于初始 chunk 数，如实反映）。
3. 诊断记录：在 `AnalysisDiagnostics`（约第 120 行 dataclass）增加两个字段（带默认值、向后兼容）：
   ```python
   chunk_split_count: int = 0        # 发生拆分的次数
   chunk_skipped: list[str] = field(default_factory=list)  # 单块失败被跳过的摘要
   ```
   拆分时 `chunk_split_count += 1`；单块跳过时 append 摘要（含阶段名与 block_id/页码）。
   注意：`AnalysisDiagnostics` 若有序列化/兼容测试需一并跑通（第 7 步）。
4. 深度保护天然成立：每次对半到单块为止；provider 内部重试（`llm_max_retries=1`）保持不变，
   单毒 chunk 最坏成本 ≈ (140s 上限截断 × 2 次尝试) 再拆分，本地档可接受。
5. 不改：prompt 文件、归一化/验证规则（`_validate_requirement_draft` 等）、
   `_chunk_entries` 切分逻辑、worker 层。

## 7. 第 4 步：测试（云端可直接跑，先单元后冒烟）

### 7.1 后端单测（必过）
```bash
backend/.venv/bin/python -m pytest backend/tests/analysis/test_provider.py -q
backend/.venv/bin/python -m pytest backend/tests/analysis/ -q -k "engine or extract or provider"
```
在 `backend/tests/analysis/` 既有引擎测试模式下**新增**测试（找现有的 fake/mock provider 写法沿用）：
1. 抽取拆分：mock provider 在 chunk 块数 >2 时抛 `LLMRequestError`（带 run meta），
   ≤2 时返回合法草稿；断言整单完成、需求来自拆分后的子 chunk、`chunk_split_count>=1`。
2. 单块跳过：mock 对某个特定 block_id 恒失败；断言整单仍完成（其他块需求正常）、
   `chunk_skipped` 有记录、被跳过块的草稿不存在。
3. 材料抽取拆分：同上逻辑覆盖材料循环（可用更小规模的用例）。
4. provider 设置：默认请求体 `temperature==0` 且无 `max_tokens` 键；
   设 `llm_temperature=0.7`/`llm_max_tokens=123` 时请求体如实携带（扩展现有
   `test_optional_enable_thinking_flag_is_forwarded_only_when_configured` 风格）。
若现存测试因 temperature 默认值断言失败，属预期内更新断言（0.6 为本次回滚对象）。

### 7.2 本地服务与 F2 冒烟（核心验收，约 30–90 分钟）
```bash
cd evaluation/benchmark_v2 && bash ./serve_local_llm.sh &   # 或 tmux 前台；127.0.0.1:8000
cd <仓库根>
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --projects p001 --allow-external \
  --report-dir evaluation/benchmark_v2/tasks/t1_local/outputs/reports/smoke \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache
```
预期：`t1_local::p001` 为 `completed`（不再在第 84 次调用处整体失败）；
`requirements_extracted>0`；失败被拆分吸收时日志/诊断可见 `chunk_split_count>0`。
冒烟通过标准（沿用 TASK.md 第 2 节）：completed 且抽取数数十条以上、非大面积 pending。

### 7.3 冒烟通过后全量（T1 三项目；同一机器串行再做 T2）
```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t1_local --allow-external --llm-runs 1 --resume \
  --report-dir evaluation/benchmark_v2/tasks/t1_local/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t1_local/work/parsed_cache
```
T2 同理换 tier 与自己文件夹路径（命令见各自 TASK.md，另注意 worker 需 ml-python 与 0.6B 预下载，
见 ENV_SETUP）。`--resume` 保留：命中匹配指纹的旧 checkpoint 才跳过；本次指纹已变，旧失败条目不存在 checkpoint，可放心从头跑。

### 7.4 远程回归（可选，时间富余时）
`--stages C --tiers t3_hybrid_bm25 --projects p001 --allow-external` 一次（约 37 分钟量级）
确认远程路径行为无回归（temperature 回 0 后结果与既有远程冒烟同量级即可，不要求逐条一致）。

## 8. 验收清单（全部满足才算完成）

- [ ] `git diff` 只含：第 4/5/6 步列出的 3 个代码文件 + 对应测试文件；无 prompt/dataset/chunk 默认值改动
- [ ] provider 默认请求：temperature=0、无 max_tokens；本地档请求：max_tokens=4096
- [ ] 新增/更新的后端测试全过，既有 analysis 测试无回归
- [ ] F2 冒烟 p001 `completed`，报告 JSON 已落 `outputs/reports/smoke/`（新文件，不覆盖历史）
- [ ] 全量三项目 completed（或如实标注仍失败的项目与 `chunk_skipped` 记录）
- [ ] `tasks/FIX_VERIFICATION.md` 已回填（第 9 节模板）
- [ ] 分支推远程并已向 main 提 PR（规则见 COMMON.md 第 2 节）；未提交任何模型/缓存/密钥/日志

## 9. 验证报告模板（写到 `evaluation/benchmark_v2/tasks/FIX_VERIFICATION.md`）

```markdown
# T1 长输出修复验证报告
- 执行分支/机器：
- 代码改动清单（文件+要点；commit hash）：
- 单测结果（命令与通过数）：
- F2 冒烟结果：报告 JSON 文件名、status、抽取数/召回/状态准确率/耗时、chunk_split_count、chunk_skipped 明细（有则贴）
- 全量结果（三项目表；失败如实写 error 原文）：
- 与改动前对比（第 84 次调用处行为变化；远程回归抽查结果如有）：
- 偏差与未完成项：
```

## 10. 停步规则（遇到即停、记录，不要做方案外操作）

- 第 2 节状态核对与计划不符（如 temperature 已不是 0.6）→ 先在验证报告写明现状，不要猜改。
- 拆分后仍整单失败（非 LLMRequestError 的异常上抛）→ 贴错误原文停步，保留报告 JSON。
- 单块跳过数量异常多（>20 个 chunk）→ 说明拆分未解决本质，长输出在更小粒度仍复现：
  停在冒烟阶段报告，不要直接全量烧机时。
- 服务端 generation_config 已按第 3 步还原；若发现本机仍有自定义键残留，先还原再测。
