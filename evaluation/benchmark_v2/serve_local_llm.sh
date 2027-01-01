#!/usr/bin/env bash
# 在云端 V100 上启动本地 LLM 的 OpenAI 兼容服务（vLLM 0.8.5.post1 / V0 引擎）。
# 参数依据 docs/V100_INFERENCE_AGENT_BRIEF.md 实测结论：--dtype half、max-model-len 32768。
#
# 用法（在 tmux 或独立终端内前台运行，Ctrl-C 停止）：
#   ./serve_local_llm.sh                      # 默认 Qwen3-8B（FP16）
#   MODEL_PATH=.../Qwen3-14B-GPTQ SERVED_NAME=Qwen3-14B-GPTQ PORT=8001 ./serve_local_llm.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PROBE_DIR="${PROBE_DIR:-$HERE/_v100_probe}"
PYTHON="${VLLM_PYTHON:-$PROBE_DIR/venv_vllm/bin/python}"
MODEL_PATH="${MODEL_PATH:-$PROBE_DIR/models/Qwen3-8B}"
SERVED_NAME="${SERVED_NAME:-Qwen3-8B}"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"
MAX_MODEL_LEN="${MAX_MODEL_LEN:-32768}"
GPU_MEM_UTIL="${GPU_MEM_UTIL:-}"   # 一般留空（用 vLLM 默认 0.9）；14B 极限配置才设 0.98

if [ ! -x "$PYTHON" ]; then
  echo "找不到 vLLM venv 的 python: $PYTHON" >&2
  echo "按 docs/V100_INFERENCE_AGENT_BRIEF.md 第 6.2 节在 _v100_probe/ 下重建隔离 venv。" >&2
  exit 1
fi
if [ ! -d "$MODEL_PATH" ]; then
  echo "找不到模型目录: $MODEL_PATH" >&2
  exit 1
fi

nvidia-smi --query-gpu=name,memory.total --format=csv || true
echo "启动 vLLM: model=$MODEL_PATH served=$SERVED_NAME port=$PORT max_len=$MAX_MODEL_LEN"

ARGS=(
  -m vllm.entrypoints.openai.api_server
  --host "$HOST"
  --model "$MODEL_PATH"
  --dtype half
  --max-model-len "$MAX_MODEL_LEN"
  --port "$PORT"
  --served-model-name "$SERVED_NAME"
  --disable-log-requests
)
if [ -n "$GPU_MEM_UTIL" ]; then
  ARGS+=(--gpu-memory-utilization "$GPU_MEM_UTIL")
fi

exec "$PYTHON" "${ARGS[@]}"
