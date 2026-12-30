# T1 全本地档结果

- 执行机器/GPU：腾讯云 Cloud Studio 高性能工作空间（云端），Tesla V100-SXM2-32GB（32768 MiB），Python 3.12.3 / uv；vllm==0.8.5.post1、transformers==4.51.3、torch==2.6.0；runner 解释器由 `cd backend && uv sync --frozen` 自建并通过 `Settings().llm_model` 导入校验。
- 本地服务：模型=Qwen/Qwen3-8B（revision `b968826d9c46dd6066d109eabc6255188de91218`，FP16，约 16.4GB）/端口=127.0.0.1:8000/served name=Qwen3-8B；`max_model_len=32768`；关思考模式（`chat_template_kwargs.enable_thinking=false`）；runner 请求体 `temperature=0`，`local8b` 标签硬编码 `llm_timeout_seconds=600.0`、`llm_max_retries=1`、不传 `max_tokens`。为使服务端有默认输出上限，仅调整了被根 `.gitignore` 忽略的本地模型配置 `_v100_probe/models/Qwen3-8B/generation_config.json`（服务器级 `max_new_tokens` / `repetition_penalty` 等），**端点、served name 与所有仓库跟踪文件均未改动**。
- 冒烟结论（F2）：**不通过（阻塞未完成）**；最后一次 smoke JSON 文件名：`benchmark_v2_20261230T101552.json`（`outputs/reports/smoke/` 下全部历史过程 JSON/MD 均保留未删，作为排查证据）。
- 最终报告 JSON：无。F2 冒烟未达到通过标准，按 TASK.md 第 2 步与 COMMON.md 第 7 节未启动全量三项目；`outputs/reports/` 下无全量报告。

## 关键结果表

| 项目 | 抽取数 | 抽取召回 | 状态准确率(matched子集) | 状态准确率(全量) | 耗时(s) |
|---|---|---|---|---|---|
| p001 | —（失败，未产出） | — | — | — | 312.529 |
| p002 | —（未执行） | — | — | — | — |
| p003 | —（未执行） | — | — | — | — |

最后一次报告 `stage_c['t1_local::p001']` 原文：`status=failed`，`error=LLMRequestError: LLM response failed strict schema validation (requirements.13.category:enum; requirements.15.category:enum; requirements.19.category:enum; requirements.20.category:enum; requirements.21.category:enum)`，`usage={'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0, 'cache_hits': 50, 'disk_cache_hits': 50, 'cache_misses': 1}`（usage 计数为 0 系失败路径未累计成功调用用量；50 次成功调用已逐条落盘至 `work/llm_cache/`）。

- 与远程档对比时可引用的本档要点（质量量级、耗时量级）：V100 上本地 8B 生成约 31 tok/s，前 50 次 LLM 调用全部成功并通过严格 schema 校验，证明解析（pdfplumber）、BM25 检索、规则引擎与 JSON 校验整条链路正常；p001 第 51 次长结构化输出请求为结构性瓶颈，在 600s 单次超时下最多约 1.89 万 tokens，正常调用平均约 1600 tokens。全量三项目（每项目约 800 次调用）因此无法在规定配置下推进。

## 阻塞与偏差（详细）

**错误定位与已尝试步骤**（按时间顺序，均只改 `_v100_probe/` 下被忽略的模型配置，不改共享 runner / dataset / prompt）：

| # | smoke JSON | `max_new_tokens` | `repetition_penalty` / `frequency_penalty` | 结果 | 耗时(s) |
|---|---|---|---|---|---|
| 1 | `20261229T130330.json` | 服务端默认（32768） | 默认 | `LLMRequestError: LLM request timed out`（51 次成功调用后 2×600s 超时） | 3687 |
| 2 | `20261229T150107.json` | 服务端默认（32768） | 默认 | `LLMRequestError: LLM request timed out`（命中 50 条缓存后 2×600s 超时） | ~1200 |
| 3 | `20261229T152459.json` | 4096 | 1.05 / 0 | `LLM response content is not a JSON object`，`finished_reason="length"` ×2 截断 | 259.7 |
| 4 | `20261229T154719.json` | 8192 | 1.10 / 0.1 | `LLM response content is not a JSON object`，两次均 `finished_reason="length"` 截断 | 516.9 |
| 5 | `20261230T055910.json` | 14336 | 1.15 / 0.3 | `finished_reason="stop"` 正常收尾，但 5 条 `category` 枚举违规（13/15/19/20/21） | 307 |
| 6 | `20261230T062925.json` | 14336 | 1.0 / 0 | `LLM response content is not a JSON object`，截断 | 889.079 |
| 7 | `20261230T071138.json` | 16384 | 1.03 / 0 | `LLM response content is not a JSON object`，截断 | 1037.306 |
| 8（最终） | `20261230T101552.json` | 16384 | 1.15 / 0 | `LLM response failed strict schema validation`，同样 5 条 `category` 枚举违规（13/15/19/20/21） | 312.529 |

**根因分析**：`run_benchmark.py` 的 `local8b` 标签写死 `llm_timeout_seconds=600.0`、`llm_max_retries=1`，`provider.py` 请求体写死 `temperature=0` 且不传 `max_tokens`。在 V100 FP16 约 31 tok/s 下，该特定请求于 greedy 解码时陷入长重复输出：不加足够重复惩罚则生成超过上限被截断（组 3/4/6/7），加 `repetition_penalty=1.15` 后能在约 310 秒内完整收尾，却稳定产生同样 5 条 `category` 枚举违规（组 5/8，与 `frequency_penalty` 取值无关）。此为「全本地 8B + 600s 超时」的结构性两难，非代码 bug；`temperature=0` 为保证跨档位可比性亦不应修改。按 COMMON.md 第 1、7 节，个人不得改共享 runner / prompt / dataset，故如实记录并停跑。

**未完成项**：`t1_local::p001` 未通过 F2 冒烟；`p002`、`p003` 未执行；全量三项目报告未产出。

**保留成果**：`work/parsed_cache/local/` 解析缓存、`work/llm_cache/` 中 50 条成功 LLM 调用缓存、`outputs/reports/smoke/` 下全部过程 JSON/MD，以及本 `RESULT.md`。后续若整合人放宽 `local8b` 超时阈值或服务端默认输出上限，可直接复用缓存续跑，无需从零开始。

- 自查：`git status --short` 仅含 `evaluation/benchmark_v2/tasks/t1_local/` 下文件；无模型/venv/缓存/日志/密钥文件；`git ls-files --cached | grep -Ei '\.(safetensors|gguf|pt|pth|bin|onnx)$'` 无输出。
