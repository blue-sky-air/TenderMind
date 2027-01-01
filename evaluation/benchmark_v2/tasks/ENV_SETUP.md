# benchmark_v2 环境自举说明（四人开工前必做）

> 来源：`../docs/archive/TEST_FINDINGS.md`（2026-12-29 云端 V100 全流程实测）中 P0/P1 问题的整合版。
> 原则：**照 TASK.md 原样执行之前先完成本页**。所有自举产物（`.venv`、`_v100_probe/`、
> 模型缓存）均被 .gitignore 忽略，不提交（见 [COMMON.md](./COMMON.md) 第 3 节）。

## 1. Runner 解释器：`backend/.venv` 缺失时自建

云端机器**默认没有** `backend/.venv/bin/python`（四份 TASK.md 的命令都以它开头）。
缺失时在仓库根目录执行：

```bash
cd backend && uv sync --frozen        # 需要 Python 3.12（backend/pyproject.toml 约束 >=3.12,<3.13）
cd ..                                  # 回仓库根目录
```

校验（**不要**只跑 `import app`——`app/__init__.py` 是空包，跑通了也不代表依赖齐全）：

```bash
backend/.venv/bin/python -c "from app.core.config import Settings; print(Settings().llm_model)"
```

能打印出远程模型名（或 `None`）且不报 `ModuleNotFoundError` 才算过。
注意：`uv sync` 若提示找不到 Python 3.12，先确认 `command -v uv` 与
`/usr/bin/python3.12` 是否存在（云端实测均存在），不要用系统 3.11 解释器凑合跑 runner。

## 2. 本地推理栈 `_v100_probe/` 缺失时重建（仅 T1/T2 需要）

`evaluation/benchmark_v2/_v100_probe/` 是之前实测机器的本地产物，**未进仓库、不随仓库分发**。
缺失时按 `../docs/V100_INFERENCE_AGENT_BRIEF.md` 第 6.2 节重建（版本已在 V100 上实测）：

```bash
cd evaluation/benchmark_v2/_v100_probe
uv venv --python /usr/bin/python3.12 venv_vllm
uv pip install --python venv_vllm/bin/python 'vllm==0.8.5.post1' 'transformers==4.51.3'

# 下载 8B 模型（官方 revision，约 16GB）
python3 -c "
from huggingface_hub import snapshot_download
snapshot_download('Qwen/Qwen3-8B',
    revision='b968826d9c46dd6066d109eabc6255188de91218',
    local_dir='<仓库根目录>/evaluation/benchmark_v2/_v100_probe/models/Qwen3-8B')"
cd ../../..   # 回仓库根目录
```

`transformers==4.51.3` 必须固版（5.x 与 vLLM 0.8.5 冲突，brief 已实测）。
14B-GPTQ 变体需要时按 `../docs/CLOUD_RUNBOOK.md` 第 5 节另行下载，不在此预置。

启动服务（脚本已带可执行位；无执行位环境可用 `bash` 调用，效果一致）：

```bash
cd evaluation/benchmark_v2 && ./serve_local_llm.sh   # 或 bash ./serve_local_llm.sh
# 约 1.5–2.5 分钟后 curl http://127.0.0.1:8000/v1/models 应返回 Qwen3-8B、max_model_len=32768
```

脚本监听回环地址 `127.0.0.1`（`HOST` 环境变量可改），不要对外暴露。

## 3. 本地 0.6B 向量/重排模型必须预下载（T2/T3 关键，旧文档表述有误）

本地 ML worker 默认 `local_files_only=True`，**首次运行不会自动下载模型**。
不预下载时 Stage B 的 `hybrid_local`、Stage C 的 `t2_local_enhanced`/`t3_hybrid`
会以 `skipped: local ML unavailable: OSError: We couldn't connect...` 被跳过——
这不是 ml-python 路径的问题，**先查 HF 缓存再换路径**（旧 TASK.md「首次运行会下载」的表述废止）。

用你将要传给 `--ml-python` 的那个解释器（或任何能联网的系统 python，
注意 HF 缓存按当前用户 HOME 共享）执行：

```bash
python3 -c "
from huggingface_hub import snapshot_download
for m in ['Qwen/Qwen3-Embedding-0.6B', 'Qwen/Qwen3-Reranker-0.6B']:
    print(snapshot_download(m))"
# 再确认缓存里有权重文件（各约 1GB）：
ls ~/.cache/huggingface/hub/models--Qwen--Qwen3-Embedding-0.6B/snapshots/*/model.safetensors
ls ~/.cache/huggingface/hub/models--Qwen--Qwen3-Reranker-0.6B/snapshots/*/model.safetensors
```

## 4. 确定 ml-python（不写死路径）

`<ML_PYTHON>` 是能 import torch+transformers 并能用 GPU 的解释器，
**不一定是 runner 的 3.12 `.venv`**（worker 兼容 3.11 的 ML 环境，与 runner 分工）。
用探测脚本找本机可用值，并把结果记进 RESULT.md：

```bash
for cand in "$(command -v python3)" /opt/ml-env/bin/python "$HOME/.pyenv/shims/python3"; do
  [ -n "$cand" ] && "$cand" -c "import torch, transformers; print('$cand OK', torch.__version__, torch.cuda.is_available())" 2>/dev/null
done
```

实测云端可用例：`/root/.pyenv/shims/python3`（3.11.1，torch 2.10.0+cu128）。
`/opt/ml-env/bin/python` 在该机器上不存在，不要照抄。`LOCAL_ML_PYTHON` 为空不影响
`--ml-python` 显式传参。若 transformers 打印 max_length 的 UserWarning，可忽略。

## 5. 远程通道自检注意（T3/T4）

- **不要裸调远程 LLM 端点探活**：当前网关要求 `x-opencode-session` 头与
  `reasoning_effort=none`，裸 POST 会 400 或空内容。远程 LLM 一律经 runner/生产 Provider 调用
  （runner 已自动注入），照 TASK.md 命令跑即可。
- **不要用 GET 探活 SiliconFlow**：`GET /v1/models` 会误报 401，但真实 `POST /embeddings`
  与 `/rerank` 正常。验证远程检索就看 Stage B 的 `hybrid_remote` 结果。
- 判断长跑是否真在推进：用 `timeout ... | tail` 时进程被杀后管道退出码仍是 0，
  应看自己 `work/` 下 `llm_cache/`、`stage_c_checkpoints/` 是否新增、stderr 有无异常。

## 6. 自举完成清单（开工前逐项勾）

- [ ] `backend/.venv/bin/python` 存在且 Settings 导入校验通过（第 1 节）
- [ ] T1/T2：`_v100_probe/venv_vllm` 与 `models/Qwen3-8B` 就位，服务能起（第 2 节）
- [ ] T2/T3：0.6B 两模型已预下载且缓存中有 safetensors（第 3 节）
- [ ] T2/T3：`<ML_PYTHON>` 已用探测脚本确认并记录（第 4 节）
- [ ] T3/T4：`.env` 中 `LLM_*` / `MINERU_*` / `SILICONFLOW_*` 键存在（只看键名，不打印值）
