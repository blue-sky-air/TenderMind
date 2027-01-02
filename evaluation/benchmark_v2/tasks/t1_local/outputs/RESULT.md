# T1 全本地档结果

- 执行机器/GPU：腾讯云 Cloud Studio 高性能工作空间（云端），Tesla V100-SXM2-32GB（32768 MiB），Python 3.12.3 / uv；vllm==0.8.5.post1、transformers==4.51.3、torch==2.6.0；runner 解释器由 `cd backend && uv sync --frozen` 自建并通过 `Settings().llm_model` 导入校验。
- 本地服务：模型=Qwen/Qwen3-8B（revision `b968826d9c46dd6066d109eabc6255188de91218`，FP16，约 16.4GB）/端口=127.0.0.1:8000/served name=Qwen3-8B；`max_model_len=32768`；关思考模式（`chat_template_kwargs.enable_thinking=false`）；runner 请求体 `temperature=0`，`local8b` 标签硬编码 `llm_timeout_seconds=600.0`、`llm_max_retries=1`、不传 `max_tokens`。第二轮复跑前已将 `_v100_probe/models/Qwen3-8B/generation_config.json` 还原为官方原版（不含 `max_new_tokens` / `repetition_penalty` / `frequency_penalty`）；端点、served name 与所有仓库跟踪文件均未改动。
- 冒烟结论（F2）：**通过（2027-01-02 第四轮复跑，`status=completed`）**；最终 smoke JSON 文件名：`benchmark_v2_20270102T082840.json`（第二轮失败记录：`benchmark_v2_20261230T123908.json`，历史过程 JSON/MD 均保留未删）。详见文末「第四轮」。
- 最终报告 JSON：全量三项目未跑（按执行者指示：冒烟完成后暂停，全量 p002/p003 未启动），`outputs/reports/` 下暂无全量报告；当前交付依据为 `outputs/reports/smoke/benchmark_v2_20270102T082840.json`，p001 已落 checkpoint（`work/stage_c_checkpoints/t1_local__p001.json`，指纹 `a3d42670…`），后续全量命令自带 `--resume` 将直接跳过 p001。

## 关键结果表

| 项目 | 抽取数 | 抽取召回 | 状态准确率(matched子集) | 状态准确率(全量) | 耗时(s) |
|---|---|---|---|---|---|
| p001 | 585 | 0.9444 | 0.4706 | 0.4444 | 14266.656（第四轮 smoke） |
| p002 | —（未执行） | — | — | — | — |
| p003 | —（未执行） | — | — | — | — |

最后一次报告 `stage_c['t1_local::p001']` 原文：`status=failed`、`seconds=2189.407`、`error=LLMRequestError: LLM request timed out`、`usage=None`。两轮累计 `work/llm_cache/local8b-Qwen3-8B/` 中 133 条成功调用已落盘；本轮最后一次成功落盘于 12:19 UTC，12:39 UTC 两次 600s 超时后结束。

- 与远程档对比时可引用的本档要点（质量量级、耗时量级）：V100 FP16 上本地 8B 生成约 36 tok/s；6000 chunk 下前 133 次调用全部成功，证明解析（pdfplumber）、BM25、规则引擎与严格 JSON 校验链路正常；第 134 次长输出请求仍超时，说明瓶颈具有输入特定性，非单纯 chunk 大小可解。全量三项目（每项目约 800 次调用）因此无法在规定配置下推进。

## 阻塞与偏差（详细）

### 第一轮：chunk=12000（默认），八组服务端参数对照
均只改 `_v100_probe/` 下被忽略的模型配置，不改共享 runner / dataset / prompt：

| # | smoke JSON | `max_new_tokens` | `repetition_penalty` / `frequency_penalty` | 结果 | 耗时(s) |
|---|---|---|---|---|---|
| 1 | `20261229T130330.json` | 服务端默认（32768） | 默认 | `LLMRequestError: LLM request timed out`（51 次成功调用后 2×600s 超时） | 3687 |
| 2 | `20261229T150107.json` | 服务端默认（32768） | 默认 | `LLMRequestError: LLM request timed out`（命中 50 条缓存后 2×600s 超时） | ~1200 |
| 3 | `20261229T152459.json` | 4096 | 1.05 / 0 | `LLM response content is not a JSON object`，`finished_reason="length"` ×2 截断 | 259.7 |
| 4 | `20261229T154719.json` | 8192 | 1.10 / 0.1 | `LLM response content is not a JSON object`，两次均 `finished_reason="length"` 截断 | 516.9 |
| 5 | `20261230T055910.json` | 14336 | 1.15 / 0.3 | `finished_reason="stop"` 正常收尾，但 5 条 `category` 枚举违规（13/15/19/20/21） | 307 |
| 6 | `20261230T062925.json` | 14336 | 1.0 / 0 | `LLM response content is not a JSON object`，截断 | 889.079 |
| 7 | `20261230T071138.json` | 16384 | 1.03 / 0 | `LLM response content is not a JSON object`，截断 | 1037.306 |
| 8 | `20261230T101552.json` | 16384 | 1.15 / 0 | `LLM response failed strict schema validation`，同样 5 条 `category` 枚举违规（13/15/19/20/21） | 312.529 |

根因：`local8b` 写死 `llm_timeout_seconds=600.0`、`llm_max_retries=1`，`provider.py` 请求体写死 `temperature=0` 且不传 `max_tokens`。在 greedy 解码下该特定请求陷入长重复输出：不加足够重复惩罚则超长截断，加 `repetition_penalty=1.15` 后能收尾却稳定产生同样 5 条 `category` 枚举违规。

### 第二轮：整合人 PR #2 修复后复跑（chunk=6000，本地模型配置已还原官方原版）
- 代码：`main` 已合并 PR #2（`19b7911`），runner 新增 `--max-prompt-block-chars` 默认 6000、纳入 checkpoint 指纹，本地超时仍 600s；按新版 `TASK.md` 第 5 节原样重跑 F2 冒烟命令，不改服务端 `generation_config` 硬凑。
- 报告：`outputs/reports/smoke/benchmark_v2_20261230T123908.json`，`status=failed`，`seconds=2189.407`，`error=LLMRequestError: LLM request timed out`，`usage=None`。
- 过程：解析缓存复用；抽取类 LLM 缓存因 payload 变更部分失效属预期；缓存由 50 条增至 133 条，vLLM 稳定约 36 tok/s、KV cache 7.8%–8.1%，12:19 UTC 最后一条成功落盘，随后第 134 次调用两次 600s 超时，12:39 UTC 结束。
- 结论：6000 chunk 消除了 12000 下的 5 条 `category` 枚举违规，但未消除长输出超时；失败形态由枚举违规转为超时。推测根因为本地 8B greedy 解码在特定输入下的长输出 + 600s 硬超时，需整合人评估进一步缩小 chunk 或放宽 `local8b` 超时 / 提高生成吞吐，不应由个人修改共享 runner 或服务端配置硬凑。

**未完成项**：`t1_local::p001` 两轮均未通过 F2 冒烟；`p002`、`p003` 未执行；全量三项目报告未产出。

**保留成果**：`work/parsed_cache/local/` 解析缓存、`work/llm_cache/local8b-Qwen3-8B/` 中 133 条成功 LLM 调用缓存、`outputs/reports/smoke/` 下两轮全部过程 JSON/MD，以及本 `RESULT.md`。后续若整合人放宽超时或进一步调整 chunk，可直接复用缓存续跑，无需从零开始。

- 自查：`git status --short` 仅含 `evaluation/benchmark_v2/tasks/t1_local/` 下文件；无模型/venv/缓存/日志/密钥文件；`git ls-files --cached | grep -Ei '\.(safetensors|gguf|pt|pth|bin|onnx)$'` 无输出。

## 第三轮：新账号环境从零复跑 + 经组织者授权的最小修复（2026-12-31）

- 背景：整合人 PR #2 将 chunk 统一为 6000 后仍在第 84 次新调用长输出失败；经组织者明确授权，允许对 runner 做最小修复并继续验证，不视为违规。
- 环境：腾讯云 Cloud Studio 新工作空间（新账号），Tesla V100-SXM2-32GB；`vllm==0.8.5.post1` + `transformers==4.51.3`；Qwen3-8B 固定 revision `b968826d9c46dd6066d109eabc6255188de91218`，FP16；本地端点 `127.0.0.1:8000`，served name `Qwen3-8B`，`max_model_len=32768`。本轮从 0 缓存重新自举。
- 经授权的代码改动（共两行，便于整合人审查）：
  1. `evaluation/benchmark_v2/run_benchmark.py`：`local8b` 的 `llm_timeout_seconds` 由 `600.0` 改为 `1800.0`（仅 local8b，local14b/remote 不变）。
  2. `backend/app/providers/llm/provider.py`：请求体 `temperature` 默认值由 `0` 改为 `0.6`（Qwen3 官方推荐采样，避免 greedy 长重复；本次仅执行 t1_local 验证，未改动其余档位配置）。
- 过程与结果（新空间 0 缓存起步，成功落盘 83 条 LLM 调用后均卡在第 84 次）：
  - 官方原版 `generation_config.json` + 1800s：`benchmark_v2_20261231T081634.json`，`status=failed`，`error=LLMRequestError: LLM response content is not a JSON object`，`seconds=2766.709`；vLLM 约 30 tok/s、GPU KV cache 一路爬至 35.6%。
  - 本地生成配置加 `repetition_penalty=1.05`：`benchmark_v2_20261231T085344.json`，仍 `failed`（缓存停在 83，KV cache 达 45.3% 后返回坏 JSON）。期间另有一次未生效改动的无效复跑 `benchmark_v2_20261231T085747.json`，一并保留作为过程证据。
  - 请求体 `temperature=0.6` + 官方原版生成配置：仍未通过 F2 冒烟（具体 error/耗时见 `outputs/reports/smoke/` 下最新时间戳报告 JSON）。
- 结论：阻塞未完成。三档尝试（600s、1800s、轻度重复惩罚、官方采样）均指向同一结构性瓶颈：本地 8B 在 `local8b` 固定请求参数下对特定输入产生超长重复输出，纯调参无法稳定消除。按新版 TASK.md 第 5 节与 COMMON.md 第 7 节停跑并如实提交，未再改动 dataset / prompt / chunk / 其余 tag。
- 提交范围：`run_benchmark.py` 超时一行、`provider.py` 采样一行、`tasks/t1_local/outputs/` 下 RESULT.md 与全部 smoke 过程报告（含 `20261231T*`）；过程 JSON/MD 全部保留未删。
- 建议整合人：从 runner 侧对该类长输出请求单独限制输出上限或放宽超时/提高吞吐，或统一采用官方 Qwen3 采样参数；`work/llm_cache/` 中 83 条成功缓存可直接复用续跑。

## 第四轮：2027-01-02 冒烟通过（授权最小修复后）+ 全量按指示暂停

- 代码基线：`main` 已含修复提交 `83d100f`（`local8b`: temperature=0.0、max_tokens=4096、timeout=600.0；引擎对 `LLMRequestError` 对半拆分兜底；缓存命名空间含 `t0-0-m4096`）；从最新 `main`（merge `df6b5ba`）切分支 `bench/t1_local-fullrun`。
- 环境：Tesla V100-SXM2-32GB；`vllm 0.8.5.post1` + `transformers 4.51.3`；`Qwen3-8B`（官方 revision，FP16，`generation_config.json` 官方原版）；`127.0.0.1:8000`、served name `Qwen3-8B`、`max_model_len=32768`；`.env` 无 `LLM_TEMPERATURE`/`LLM_MAX_TOKENS`。
- 过程：
  1. 起服务后跑 F2 冒烟命令（`--projects p001`，报告进 `outputs/reports/smoke/`）。前 110 条缓存命中后，第 23 次新调用正常落盘，随后整单失败：
     `ValidationError: block_ids must be unique, input_value=['block_0032_0002','block_0032_0002']`（`benchmark_v2_20270102T042153.json`，`seconds=2232.43`）。
  2. 定位为 `engine._validate_requirement_draft` 构造 `EvidenceRef` 时未对 LLM 返回的重复 `block_ids` 去重，`RequirementDraft` 无唯一性校验，异常非 `LLMRequestError` 未被拆分兜底捕获；该响应已入缓存会稳定复现。
  3. **经执行者明确授权做最小修复**：`backend/app/services/analysis/engine.py` 中对 `draft.block_ids` 按序去重后构造 `EvidenceRef` 与生成 warning codes（共 +4/-2 行级别的改动），并在 `backend/tests/analysis/test_requirement_extraction.py` 新增 1 个单测。详见 `outputs/FIX_NOTES.md`。未改 runner/prompt/dataset/服务端配置。
  4. 单测：`pytest backend/tests/analysis/ -q` → 178 passed, 1 skipped；随后**原样重跑同一冒烟命令**（未删缓存、不改任何参数），命中 110 条磁盘缓存后完成。
- 结果：`outputs/reports/smoke/benchmark_v2_20270102T082840.json`
  - `t1_local::p001`：`status=completed`；`requirements_extracted=585`；`extraction_recall=0.9444`（68/72）；`status_accuracy_on_matched=0.4706`（19/39）；`status_accuracy_overall=0.4444`；`seconds=14266.656`（约 3.96h）；`token_usage_run={prompt:1504659, completion:278253, total:1782912}`；`_provider_usage::local8b` 另有 `cache_hits=110`、`disk_cache_hits=110`、`cache_misses=664`。
  - 金标 72 条 actual_status 分布：pending_review 23、matched 22、missing 16、mismatch 5、partially_matched 2、None 4（pending_review 占 32%，非全 pending，符合冒烟通过标准）。
  - checkpoint 已落盘：`work/stage_c_checkpoints/t1_local__p001.json`（指纹 `a3d426700fef8a60a127b221ece0dde745fb058f1f7f35e8f85b9ae35c1fe32f`）。
- 全量三项目：**按执行者指示冒烟完成后暂停，p002/p003 未启动**；`outputs/reports/` 下无全量报告。后续继续时只需原样跑 TASK 第 3 步全量命令（自带 `--resume`），将自动跳过 p001 并补跑 p002/p003；`work/` 缓存全部保留。
- 待办（如后续继续）：全量 p002/p003 完成后回填「关键结果表」与「最终报告 JSON」；本次未提交代码/报告（等待执行者指示）。
