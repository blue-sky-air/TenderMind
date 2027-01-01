# T1 长输出修复验证报告

> 结论：**代码修复与后端单测已完成；F2 冒烟与全量（T1/T2）按执行者指示中途停止，均未测完**。
> 本报告如实记录已完成部分与未完成项，不宣称通过验收清单。

- 执行分支/机器：`fix/t1-long-output-codebuddy`（从 `main` `f1f23ab` 切出，未提交、未推送、未提 PR）；云端 Tesla V100-SXM2-32GB，Python 3.12.3，`vllm==0.8.5.post1` + `transformers==4.51.3`；本地服务 `Qwen/Qwen3-8B` 官方 revision `b968826d9c46dd6066d109eabc6255188de91218`（FP16）、`127.0.0.1:8000`、`served name=Qwen3-8B`、`max_model_len=32768`。
- 代码改动清单（文件+要点；commit hash）：**无 commit hash（仅工作区改动，HEAD 仍为 `f1f23ab`）**。
  | 文件 | 要点 |
  |---|---|
  | `backend/app/core/config.py` | 新增 `llm_temperature: float = 0.0`、`llm_max_tokens: int \| None = None`；把 `llm_max_tokens` 加入空字符串 env → None 的兼容校验 |
  | `backend/app/providers/llm/provider.py` | 请求体 `temperature` 由硬编码 `0.6` 改为 `self._settings.llm_temperature`；仅当 `llm_max_tokens` 非空时追加 `max_tokens` |
  | `backend/app/services/analysis/engine.py` | `AnalysisDiagnostics` 新增 `chunk_split_count`、`chunk_skipped`；新增 `_chunk_digest` 与 `_run_chunks_with_split`（仅捕获 `LLMRequestError`、保留失败 run meta、对半递归、单块跳过），把 tender 选择循环、tender 抽取循环、材料抽取循环改为「单 chunk 处理闭包 + 拆分执行」；`material_chunks` 仍按底层实际调用计数；匹配循环未改 |
  | `evaluation/benchmark_v2/run_benchmark.py` | `local8b` 超时 1800.0→600.0、加 `temperature=0.0`/`max_tokens=4096`；`local14b` 加同两项；`remote` 仅加 `temperature=0.0`；`_stage_c_fingerprint` 每 tag 端点组件加 `temperature`/`max_tokens`；缓存 namespace 改为 `f"{tag}-{model}-t{temperature}-m{max_tokens}"` |
  | `backend/tests/analysis/test_provider.py` | 新增 3 项：默认 `temperature==0` 且无 `max_tokens`、`0.7/123` 如实携带、空值 env 保持 unset |
  | `backend/tests/analysis/test_extraction_chunk_split.py`（新文件） | 新增 4 项：抽取拆分、单块跳过、材料抽取拆分、非 `LLMRequestError` 不被吞 |
- 服务侧：`_v100_probe/models/Qwen3-8B/generation_config.json` 已备份并按官方 revision 还原（仅 `bos/eos/pad_token_id`、`do_sample`、`temperature=0.6`、`top_k=20`、`top_p=0.95`、`transformers_version`；无 `max_new_tokens`/重复惩罚等自定义键）。未改 prompt、dataset、chunk 默认值、worker 层。

## 根因定性（计划第 1 节）

引擎对 tender 抽取分两趟调用：先按 chunk 做【选择】调用（短输出，返回 block id），再对选中块做【抽取】调用（长结构化列表，单次可达 20+ 条）。6000 chunk 下 tender 共 83 个 chunk；历史三轮均精确为「83 次选择调用成功、第 84 次（第一次抽取调用）失败」。本地 8B 在长结构化列表输出上 greedy 解码陷入重复循环，输出远超合理长度，直到超时/截断，表现为超时、非 JSON 或尾部枚举违规；provider 无 `max_tokens` 时 runaway 无界，且引擎抽取循环无失败隔离，单点失败拖垮整单。修复三层：`max_tokens` 限长止损 → 引擎拆分绕开长输出 → 单块跳过保底完成。

## 单测结果（命令与通过数）

```bash
backend/.venv/bin/python -m pytest backend/tests/analysis/test_provider.py -q          # 14 passed
backend/.venv/bin/python -m pytest backend/tests/analysis/test_extraction_chunk_split.py -q  # 4 passed
backend/.venv/bin/python -m pytest backend/tests/analysis/ -q                        # 177 passed, 1 skipped
backend/.venv/bin/python -m pytest backend/tests/analysis/ -q -k "engine or extract or provider"  # 98 passed, 73 deselected（新增测试文件落盘前执行）
```
`AnalysisDiagnostics` 序列化/兼容无回归测试报错；跳过的 1 项为 `P3_TEST_PG_DSN` 未设置的 pgvector 可选集成测试。另有 runner 设置核验：`local8b`/`local14b` = `temp=0.0, max_tokens=4096, timeout=600.0, retries=1`，`remote` = `temp=0.0, max_tokens=None, timeout=180.0, retries=1`；磁盘缓存命名空间实测 `local8b-Qwen3-8B-t0-0-m4096`（点被目录名安全化替换），旧 0.6 采样缓存不会被复用。

## F2 冒烟结果

- 报告 JSON 文件名：**无（本轮未产出新报告）**。冒烟进程在写报告前按执行者指示被停止；`outputs/reports/smoke/` 下现存文件均为历史轮次（如 `benchmark_v2_20261230T123908.json`），不属于本轮产物。
- `t1_local::p001` status：**未完成（中断）**；抽取数 / 抽取召回 / 状态准确率 / 耗时：**未产出**（runner 只在整单结束后写报告）。
- `chunk_split_count`、`chunk_skipped` 明细：runner 未持久化 `AnalysisDiagnostics`，报告 JSON 无该字段，无法直接读取；间接观测（vLLM 日志 + 磁盘缓存）如下：
  - 83 次选择调用全部成功后，第 84 次（第一次抽取调用）**成功落盘**（缓存 83→84，结果约 9.6KB），整单继续推进，未出现整单失败。
  - 其后约 5 次 POST 返回 200 但无新缓存落盘（每次长输出约 2 分钟、KV cache 反复涨至 11% 后重置），符合「失败被 `LLMRequestError` 捕获 → 对半拆分 → 子 chunk 重试」的形态。
  - 随后子 chunk 陆续成功：恢复后续跑新增 10 条 6.6–17KB 的合法抽取结果，缓存 84→94；截至停止共 94 条 LLM 缓存、11 份解析缓存、重启后 17 次 POST。
  - 未观测到非 `LLMRequestError` 异常导致的整单失败；`chunk_skipped` 是否 >20（停步规则）因诊断未持久化**无法确认**。

## 全量结果（三项目表）

| 档位 | 项目 | status | error 原文 |
|---|---|---|---|
| T1 `t1_local` | p001 / p002 / p003 | 未执行 | 无（按执行者指示在冒烟阶段停止，未启动全量命令） |
| T2 `t2_local_enhanced` | p001 / p002 / p003 | 未执行 | 无（同上；T2 前置已核对：ml-python `/root/.pyenv/shims/python3`、torch 2.10.0+cu128、CUDA 可用，0.6B 双模型 safetensors 缓存齐备，但未实际加载验证） |

## 与改动前对比（第 84 次调用处行为变化；远程回归抽查结果如有）

- 改动前：`tasks/t1_local/outputs/RESULT.md` 三轮实测（12000/6000 chunk、600s/1800s 超时、temperature 0.6、重复惩罚）均卡在第 84 次抽取调用，表现为 `LLMRequestError: LLM request timed out`（两次 600s）、`LLM response content is not a JSON object` 或尾部 `category` 枚举违规，整单 `failed`，无法进入全量。
- 改动后：`temperature=0` + `max_tokens=4096`（仅本地档）使长输出在约 2 分钟内被限长止损；第 84 次抽取调用成功落盘，整单未失败；后续个别失败由拆分兜底吸收，子 chunk 继续产出合法草稿（缓存推进至 94）。即「第 84 次调用处整体失败」这一历史阻塞现象在本轮观测范围内已消除，但**尚未取得 `completed` 报告作为完整验收**。
- 远程回归（`--stages C --tiers t3_hybrid_bm25 --projects p001 --allow-external`）：未执行。

## 偏差与未完成项

- 按执行者指示「停下冒烟测试、直接写最终报告」终止：**F2 冒烟未测完、T1 全量三项目未跑、T2 全量三项目未跑**；验收清单中「F2 p001 `completed` 且报告落 `smoke/`」「全量三项目 completed」「远程回归」「分支推送与 PR」均未达成。
- 计划第 3 步假定 `tasks/t1_local/work/` 已有解析缓存可复用；本工作空间为全新环境、`work/` 初始不存在，冒烟从头解析（生成 11 份 `parsed_cache/local/`）。`generation_config.json` 原本已是官方原版，仍按要求备份并重新下载还原。
- runner 的 `stage_c` 结果不写入 engine diagnostics，故 `chunk_split_count` / `chunk_skipped` 明细无法按模板逐条贴出；未为凑数据改动 runner 输出或 prompt/dataset/chunk 默认值。
- 计划第 10 节停步规则未触发（未见整单失败、拆分未呈失控形态），本次为执行者主动终止而非异常停步。
- `git status --short` 仅含上述 6 个代码/测试文件；未提交任何模型、`work/` 缓存、密钥或日志；`/tmp/t1_smoke.log`、`/tmp/vllm_serve.log`、`/tmp/generation_config.bak` 为仓库外证据文件。
- 续跑方式：在 `evaluation/benchmark_v2` 下 `bash ./serve_local_llm.sh` 起服务后，原样重跑 `TASK.md` 冒烟命令（缓存命名空间与指纹不变即命中 94 条已落盘调用），再按 `TASK.md` 串行跑 T1/T2 全量（自带 `--resume`）；`work/` 下缓存已保留，GPU 已释放（0 MiB）。
