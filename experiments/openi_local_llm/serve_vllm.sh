#!/usr/bin/env bash
# 在 OpenI 云脑调试任务的 JupyterLab 终端内启动 vLLM(仅监听 127.0.0.1)。
#
# 平台规则:调试任务服务仅可在环境内测试、无法对外部提供 API,且不允许内网穿透。
# 本脚本因此只绑 localhost,供同容器内的 TenderMind 探针/流水线调用,不对外暴露。
#
# 用法:
#   bash serve_vllm.sh [模型目录]
#   MODEL_PATH=/tmp/pretrainmodel/Qwen3.5-9B bash serve_vllm.sh
#   MAX_MODEL_LEN=8192 bash serve_vllm.sh        # 显存紧张时下调
#   THINKING_OFF=0 bash serve_vllm.sh            # Qwen2.5 等非思考模型关掉该参数
set -euo pipefail

PORT="${PORT:-8000}"
SERVED_MODEL_NAME="${SERVED_MODEL_NAME:-tendermind-local}"
MAX_MODEL_LEN="${MAX_MODEL_LEN:-16384}"
MAX_NUM_SEQS="${MAX_NUM_SEQS:-32}"
THINKING_OFF="${THINKING_OFF:-auto}"

MODEL_PATH="${1:-${MODEL_PATH:-}}"
if [ -z "$MODEL_PATH" ] && [ -d /tmp/pretrainmodel ]; then
  # 优先选聊天 LLM 目录,避免误选同目录挂载的生信/视觉类模型(如 evo2、stable-diffusion)。
  MODEL_PATH="$(find /tmp/pretrainmodel -mindepth 1 -maxdepth 1 -type d \
    | grep -iE 'qwen|llama|glm|deepseek|yi-|chat|instruct' | sort | head -n 1)"
  if [ -z "$MODEL_PATH" ]; then
    MODEL_PATH="$(find /tmp/pretrainmodel -mindepth 1 -maxdepth 1 -type d | sort | head -n 1)"
  fi
fi
case "$(basename "${MODEL_PATH:-}")" in
  *evo*|*diffus*|*stable*|*bert*|*clip*|*whisper*|*vit*|*resnet*)
    echo "挂载的第一个模型不是聊天 LLM: ${MODEL_PATH}" >&2
    echo "已挂载模型清单:" >&2
    ls -1 /tmp/pretrainmodel >&2 2>/dev/null || true
    echo "请在新建任务时勾选 Qwen/Llama 等 LLM 预训练模型,或指定目录重跑:" >&2
    echo "  bash serve_vllm.sh /tmp/pretrainmodel/<LLM目录名>" >&2
    exit 1
    ;;
esac
if [ -z "$MODEL_PATH" ] || [ ! -d "$MODEL_PATH" ]; then
  echo "未找到模型目录。请在创建调试任务时勾选预训练模型(挂载到 /tmp/pretrainmodel)," >&2
  echo "或手动指定: bash serve_vllm.sh /tmp/pretrainmodel/<模型名>" >&2
  ls -la /tmp/pretrainmodel 2>/dev/null || echo "(/tmp/pretrainmodel 不存在)" >&2
  exit 1
fi

if ! python3 -c "import vllm" >/dev/null 2>&1; then
  echo "未检测到 vLLM,正在安装..." >&2
  python3 -m pip install -U vllm
fi

# 与平台 V100+Qwen3.5-9B 模板一致的稳定性参数。
export VLLM_RPC_TIMEOUT="${VLLM_RPC_TIMEOUT:-50000}"
export VLLM_ENFORCE_CUDA_GRAPH="${VLLM_ENFORCE_CUDA_GRAPH:-1}"
export VLLM_KV_DISABLE_CROSS_GROUP_SHARE="${VLLM_KV_DISABLE_CROSS_GROUP_SHARE:-1}"

ARGS=(
  serve "$MODEL_PATH"
  --host 127.0.0.1
  --port "$PORT"
  --served-model-name "$SERVED_MODEL_NAME"
  --gpu-memory-utilization 0.90
  --max-model-len "$MAX_MODEL_LEN"
  --max-num-seqs "$MAX_NUM_SEQS"
  --enable-chunked-prefill
  --trust-remote-code
)
# 结构化 JSON 抽取不能让模型先输出 <think> 内容,否则严格解析必然失败。
# 旧版 vLLM 不支持 --chat-template-kwargs,auto 时按 --help 实际能力决定。
if [ "$THINKING_OFF" = "1" ] \
  || { [ "$THINKING_OFF" = "auto" ] && vllm serve --help 2>/dev/null | grep -q -- "--chat-template-kwargs"; }; then
  ARGS+=(--chat-template-kwargs '{"enable_thinking": false}')
fi

echo "模型目录: $MODEL_PATH"
echo "服务地址: http://127.0.0.1:${PORT}/v1  (served-model-name=${SERVED_MODEL_NAME})"
echo "健康检查(另开终端): curl http://127.0.0.1:${PORT}/health"
exec vllm "${ARGS[@]}"
