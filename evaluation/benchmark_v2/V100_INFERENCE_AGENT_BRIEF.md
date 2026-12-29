# V100 本地推理栈对齐说明书（给云电脑 agent）

> 用途：我们在云端 V100（32GB）上跑 TenderMind benchmark 的本地 LLM 这一层。
> 你（云电脑 agent）不需要改业务代码，只需要实测并回填第 4 节的「最终结果文档」。
> 背景一句话：应用以 OpenAI 兼容接口调用本地 LLM（`POST /v1/chat/completions`，
> `temperature=0`，要求严格 JSON 输出），单次调用输入最长约 12k 字符的中文
> 文档块聚合文本，输出为结构化 JSON（数百 token 级）。需要一个能在 V100 上
> 稳定跑 Qwen3-8B / 14B 级模型、吞吐可测的推理栈。

> 回填状态：已于 2026-12-28 在本机 V100 实测完成，第 1~4 节均已回填，附加说明见第 6 节。
> 业务代码零改动；实测脚本/日志/模型/venv 位于 `evaluation/benchmark_v2/_v100_probe/`（约 73G，已在 `.gitignore` 中忽略，本地保留不删除）。

## 1. 必答环境事实（请逐项填写，不要估算）

| # | 问题 | 你的答案 |
|---|---|---|
| 1 | GPU 型号与显存（`nvidia-smi` 输出原文） | `Tesla V100-SXM2-32GB`，`0MiB / 32768MiB`；原文关键行：`\| 0  Tesla V100-SXM2-32GB  On  \| 00000000:00:09.0 Off \| 0 \|`、`N/A   33C   P0  23W / 300W \| 0MiB / 32768MiB \| 0%  Default \|` |
| 2 | 驱动版本 / CUDA 版本 | `NVIDIA-SMI 580.196.11  Driver Version: 580.196.11  CUDA Version: 13.0`；`torch.version.cuda=12.6`；`LD_LIBRARY_PATH=/usr/local/cuda-12.2/lib64` |
| 3 | 操作系统、Python 版本 | `Linux 6.6.119-49.36.tl4.x86_64 #1 SMP Tue Sep 15 11:35:06 CST 2026 x86_64 GNU/Linux`；`Python 3.11.1` |
| 4 | 是否可访问外网下载模型（HF / ModelScope 是否通） | 通。HF `https://huggingface.co/Qwen/Qwen3-8B/resolve/main/config.json` → `HTTP/2 307`（`x-repo-commit: b968826d9c46dd6066d109eabc6255188de91218`）；ModelScope `https://modelscope.cn/models/Qwen/Qwen3-8B` → `HTTP/1.1 200 OK` |
| 5 | 磁盘可用空间、内存大小 | 磁盘 `256G`，已用 `57G`，可用 `199G`（23%）；内存 `38Gi`，可用 `34Gi`，Swap `0B` |
| 6 | 已装推理相关包及版本：torch、transformers、vLLM、llama-cpp-python、accelerate 各自版本（如未装写「未装」） | 主环境：`torch 2.7.0+cu126`、`transformers 5.24.1`、`vLLM 未装`、`llama-cpp-python 未装`、`accelerate 1.6.0`。实测另建隔离 venv 安装 `vllm 0.8.5.post1` + `torch 2.6.0+cu124` + `transformers 4.51.3`（见第 6 节）。 |
| 7 | `torch.cuda.get_device_capability(0)` 的结果（V100 应为 (7,0)） | `(7, 0)`；`torch.cuda.get_device_name(0) = Tesla V100-SXM2-32GB`，`cuda_available = True` |

## 2. 栈选型冒烟测试（按优先级逐个试，记录成败，不要长时间卡在一步）

背景风险：新版 vLLM 已逐步放弃对老架构的支持，V100（Volta, sm_70）
是否能跑 vLLM 必须实测，不能假设。若 vLLM 不可用，顺序回退：
transformers 直接加载 > llama.cpp（GGUF 量化）。

对每个候选栈执行同一组冒烟（10 分钟上限/栈）：

1. 加载模型：`Qwen/Qwen3-8B`（关思考模式；若 FP16 显存不足，记录
   失败信息，不要自行无限调参）。
2. 用 `temperature=0` 做 3 次短对话冒烟：
   - 请求 A：输入约 200 字中文，要求只输出 JSON `{"ok": true}`；
   - 请求 B：输入约 12k 字符中文文本（随机抽一段），要求做摘要并输出 JSON；
   - 请求 C：同 B 输入重复一次，检查两次输出是否一致（确定性检查）。
3. 记录：加载是否成功、峰值显存、每次耗时、输出 token 数、是否
   严格输出合法 JSON、有无报错原文。

冒烟通过标准：模型能加载、请求 B/C 在 12k 输入下不截断不报错、
JSON 输出合法。任一不达标即判定该栈/模型组合不可用，记录原因后回退。

### 冒烟结果（实测回填）

冒烟语料取自 `data/seed/` 下中文 md/json 拼接，请求 B/C 输入恰为 `12000` 字符（≈6199 input tokens）；关思考模式用 `chat_template_kwargs={"enable_thinking": False}`。

| 栈 | 加载 | 请求 A（约 200 字） | 请求 B（12k 字符） | 请求 C（同 B） | B/C 一致 | 判定 |
|---|---|---|---|---|---|---|
| **vLLM 0.8.5.post1**（V0 引擎，FP16） | 成功，53.67s，峰值 28295 MiB | 147→6 tok，0.245s，strict JSON `{"ok": true}` | 6199→134 tok，5.348s，25.06 tok/s，峰值 29859 MiB，strict JSON | 6199→134 tok，5.317s，25.20 tok/s，strict JSON | 是（逐字一致） | **通过（推荐）** |
| **transformers 5.24.1**（FP16，sdpa） | 成功，11.25s，峰值 15937 MiB | 147→5 tok，TTFT 3.029s，6.18 tok/s，strict JSON | 6199→133 tok，TTFT 6.179s，16.398s，13.02 tok/s，峰值 28793 MiB，strict JSON | 6199→133 tok，TTFT 6.185s，16.379s，13.05 tok/s，strict JSON | 是（逐字一致） | **通过（备选，慢约 3 倍）** |
| llama.cpp（GGUF） | 未测（`llama-cpp-python 未装`；vLLM 已通过，无需回退） | — | — | — | — | 未启用 |

关键日志原文：
- vLLM：`WARNING Compute Capability < 8.0 is not supported by the V1 Engine. Falling back to V0.`；V0 引擎下 CUDA graph 捕获正常（35/35 shapes，24s）。
- 版本冲突（已修复）：vLLM 0.8.5.post1 默认拉 `transformers 5.27.1`，报 `AttributeError: Qwen2Tokenizer has no attribute all_special_tokens_extended`；固定 `transformers==4.51.3` 后冒烟通过。伴生警告 `kernels 0.19.3 requires huggingface-hub>=1.32.0, but you have 0.36.2`（不影响推理）。

## 3. 吞吐与上限实测（只对冒烟通过的栈做）

| 指标 | 请求 B 实测值 |
|---|---|
| 输入 tokens 数 | 6199（vLLM OpenAI 端点含 system 消息为 6217）；对应 12000 中文字符 |
| 输出 tokens 数 | 134（vLLM 单次）/ 128（OpenAI 端点流式）；transformers 为 133 |
| 首 token 延迟（TTFT） | 1.568s（vLLM OpenAI 端点流式，12k 输入）；transformers 为 6.179s |
| 生成速度（tok/s） | 25.06 tok/s（vLLM 单次生成）；24.85 tok/s（HTTP 20 次连续端到端）；transformers 为 13.02 tok/s |
| 峰值显存 | 29859 MiB（vLLM，max_model_len=32768 下 28183 MiB）；transformers 为 28793 MiB |
| 可设置的 max_model_len 上限（实测能跑通的最大值） | **32768**（稳定通过；40960 加载成功但首次生成必现 `LLVM ERROR: Failed to compute parent layout for slice layout.`，复现 2 次） |
| 14B 级模型（Qwen3-14B 优先，其次同级量化版 AWQ/GPTQ/GGUF）能否加载 | **能（仅限极限配置，生产不建议）**：`Qwen/Qwen3-14B` FP16 在 `max_model_len=7168, gpu_memory_utilization=0.98` 下加载成功（模型权重 27.5185 GiB），跑通 B/C：6199→143 tok，10.39s，13.77 tok/s，峰值 32385 MiB，strict JSON，确定性一致；默认 `gpu_memory_utilization=0.9, max_model_len=16384` 报 `ValueError: No available memory for the cache blocks.`。官方 `Qwen/Qwen3-14B-AWQ` 不可用：`ValueError: The quantization method awq is not supported for the current GPU. Minimum capability: 75. Current capability: 70.` |
| 是否支持 FP16 之外的量化；V100 上量化内核是否可用 | vLLM `get_min_capability` 枚举（cap=70）：**可用** `gptq(60)`、`gguf(60)`、`aqlm(60)`、`deepspeedfp(60)`、`bitsandbytes(70)`、`compressed-tensors(70)`、`moe_wna16(70)`、`quark(70)`；**不可用** `awq(75)`、`torchao(75)`、`fp8(80)`、`marlin(80)`、`gptq_marlin(80)`、`awq_marlin(80)`、`hqq(80)`、`qqq(80)`。故 V100 上可用 GPTQ/GGUF 等 4-bit 量化，AWQ/FP8/Marlin 内核缺失。 |

另测一个「连续调用」：对 8B 模型连续发起 20 次和生产形态一致的
请求（12k 输入、数百输出、temp=0），记录总耗时、失败次数、
平均 tok/s，用于估算全量 benchmark 耗时——这是我们定数据集规模的依据。

**连续调用实测回填（经 OpenAI 兼容端点 `POST /v1/chat/completions`，temperature=0）：**

| 栈 | 次数 | 总耗时 | 失败次数 | 平均 tok/s（端到端） | 平均延迟 |
|---|---|---|---|---|---|
| vLLM 0.8.5.post1（推荐） | 20 | 103.04s | 0 | 24.85 | 5.15s/次 |
| transformers 5.24.1（对照） | 20 | 331.98s | 0 | 8.01 | 16.60s/次 |

按推荐栈推算：单条 12k 输入约 5.2s，1000 条约 1.4 小时。

## 4. 最终结果文档模板（请按此结构回复）

```text
【结论】推荐栈：vLLM 0.8.5.post1（V0 引擎）+ torch 2.6.0+cu124 + transformers==4.51.3
        备选：transformers 5.24.1 + torch 2.7.0+cu126（FP16，可用但慢约 3 倍）
        llama.cpp 未测（vLLM 已通过，无需回退）
【结论】推荐本地模型：8B 级 Qwen/Qwen3-8B（FP16，revision b968826d9c46dd6066d109eabc6255188de91218，
        config 原为 bfloat16，V100 上 cast 为 float16；5 个 safetensors 分片）
        14B 级 Qwen/Qwen3-14B（FP16，revision 40c069824f4251a91eefaf281ebe4c544efd3e18）
        仅 max_model_len=7168 + gpu_memory_utilization=0.98 极限配置可跑通，峰值 32385/32768 MiB，
        生产不建议；官方 Qwen3-14B-AWQ（revision 31c69efc29464b6bb0aee1398b5a7b50a99340c3）不可用
【结论】服务方式：OpenAI 兼容端点 http://127.0.0.1:8000/v1/chat/completions
        启动命令（隔离 venv 中）：
          ./venv_vllm/bin/python -m vllm.entrypoints.openai.api_server \
            --model ./models/Qwen3-8B --dtype half --max-model-len 32768 \
            --port 8000 --served-model-name Qwen3-8B --disable-log-requests
        支持 temperature=0；关思考模式用 chat_template_kwargs={"enable_thinking": False}；
        A/B/C 全部严格合法 JSON（无 markdown 围栏），B/C 输出逐字一致
【结论】上下文上限：实测 max_model_len=32768 稳定，12k 中文字符（≈6199 input tokens）安全；
        40960 加载成功但首次生成必现 Triton LLVM ERROR（复现 2 次），故上限取 32768
【结论】吞吐：8B TTFT 1.568s / 生成 25.06 tok/s（HTTP 连续 24.85 tok/s）/ 峰值 28183~29859 MiB；
        14B FP16（极限配置）13.77 tok/s / 峰值 32385 MiB
【结论】20 次连续调用总耗时与失败数：103.04s，失败 0（平均 24.85 tok/s，5.15s/次）
【环境回填】第 1 节表格逐项答案见上
【风险】见第 6 节风险原文清单
```

## 5. 约束

- 不要为了跑通而修改应用的 prompt 或放宽 JSON 输出要求；栈不兼容就如实上报。
- 模型下载只用官方渠道（HF `Qwen/Qwen3-8B` 等或其官方量化仓库），注明模型
  revision/量化文件全名，方便我们复现。
- 冒烟阶段总耗时控制在 2 小时内；卡住的栈写清报错原文后跳到下一个。

## 6. 附加说明（实测回填补充）

### 6.1 模型与复现信息（均为 HF 官方渠道）

| 模型 | revision (sha) | 量化/精度 | 本地路径 |
|---|---|---|---|
| `Qwen/Qwen3-8B` | `b968826d9c46dd6066d109eabc6255188de91218` | FP16（config 原 `bfloat16`，V100 上 `--dtype half` cast 为 float16）；`model-00001-of-00005.safetensors` ~ `model-00005-of-00005.safetensors` | `_v100_probe/models/Qwen3-8B` |
| `Qwen/Qwen3-14B` | `40c069824f4251a91eefaf281ebe4c544efd3e18` | FP16；8 个 `model-0000{1..8}-of-00008.safetensors` | `_v100_probe/models/Qwen3-14B` |
| `Qwen/Qwen3-14B-AWQ` | `31c69efc29464b6bb0aee1398b5a7b50a99340c3` | AWQ 4-bit / group_size=128（`quantization_config`）；V100 不可用 | `_v100_probe/models/Qwen3-14B-AWQ` |

### 6.2 vLLM 隔离 venv 搭建（不污染主环境）

主环境 `vllm` 未装、torch 为 2.7.0；为避免破坏主环境，在 `_v100_probe/venv_vllm/` 建独立 venv：

```bash
python3 -m venv venv_vllm
./venv_vllm/bin/pip install 'vllm==0.8.5.post1'
./venv_vllm/bin/pip install 'transformers==4.51.3'   # 必须：5.x tokenizer 与 vllm 0.8.5 不兼容
```

选版依据：vLLM 0.8.5.post1 是支持 Qwen3（>=0.8.5）且对 sm_70 有 V0 引擎回退的可用版本；更高版本（V1 引擎）要求 Compute Capability >= 8.0，不能用于 V100。

### 6.3 实测脚本与产物（本地保留，已 git 忽略）

- `smoke.py`：统一冒烟脚本，支持 `--backend transformers|vllm` / `--max-model-len` / `--gpu-mem-util` / `--repeat`，记录 input/output tokens、TTFT、tok/s、峰值显存、strict JSON 判定、B/C 确定性。
- `http_probe.py`：经 OpenAI 兼容端点实测 temperature=0、流式 TTFT、20 次连续调用。
- `results_*.json`：各配置的完整实测结果；`logs/`：安装、下载、冒烟、服务日志。
- 目录总大小约 73G，已在 `.gitignore` 中忽略（`evaluation/benchmark_v2/_v100_probe/`），按要求暂不删除，本地保留。

### 6.4 风险原文清单

1. `LLVM ERROR: Failed to compute parent layout for slice layout.` —— `max_model_len=40960` 时加载成功、首次生成必现（Triton 编译失败，两次复现）；`32768` 及以下稳定，服务务必加 `--max-model-len 32768`。
2. `ValueError: The quantization method awq is not supported for the current GPU. Minimum capability: 75. Current capability: 70.` —— AWQ/FP8/Marlin 量化在 V100 均不可用；若需 14B 只能 FP16 极限显存，或改走 GPTQ/GGUF 量化。
3. `ValueError: No available memory for the cache blocks. Try increasing gpu_memory_utilization when initializing the engine.` —— 14B FP16 在常规显存比例（0.9）下无 KV cache 空间；极限配置峰值 32385/32768 MiB，仅剩 383 MiB，任何更长输入或并发都会 OOM。
4. `AttributeError: Qwen2Tokenizer has no attribute all_special_tokens_extended` —— vLLM 0.8.5.post1 + transformers 5.27.1 版本冲突，固定 `transformers==4.51.3` 解决；伴生 `kernels 0.19.3 requires huggingface-hub>=1.32.0, but you have 0.36.2` 警告，不影响推理。
5. `WARNING Compute Capability < 8.0 is not supported by the V1 Engine. Falling back to V0.` —— 仅能跑 V0 引擎，V1 特性不可用。
6. 环境副作用：下载 14B 时 `safe-delete` 守卫拦截 HF 临时文件清理（`[SAFE_DELETE_BULK_GUARD_ERROR] state lock timeout`），已按 sha256 校验恢复 5 个分片，模型完整性已验证，不影响结果。
