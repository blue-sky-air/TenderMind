# 在 OpenI 启智云脑内测试本地 LLM 路由

结论:可以。平台积分能开云脑 GPU 任务,在容器内以 vLLM 部署一个 OpenAI 兼容模型服务,
再让 TenderMind 的完整流水线(AnalysisEngine)在同一容器内调用 `127.0.0.1` 端点测试。
这验证的是「本地部署形态的模型质量与严格 JSON 遵循度」;生产本地部署时同一套 vLLM 脚本
搬到自有硬件运行(见文末)。

## 平台约束(先读)

- 两种任务形态二选一:**调试任务**服务仅可在环境内测试、无法对外部提供 API;
  **在线推理任务**才通过 `OPENI_SELF_PORT`/`OPENI_SELF_URL` 对外暴露。本实验使用调试任务,
  全程不出容器,不需要也不应做内网穿透——平台明确禁止内网穿透工具,违规会扣积分甚至封号。
- 计费按卡时、每 6 分钟一档:参考价 V100(32GB)约 6 分/卡时、A100(40GB)约 9 分/卡时、
  T4(16GB)约 2 分/卡时(以任务创建页显示为准)。半小时测试约 3~5 分。调试任务默认上限 4 小时。
- **关掉浏览器不停止计费**。测完立刻在任务详情页手动停止。
- 模型选型:TenderMind 靠 `temperature=0` + 无 `response_format` 强制解析严格 JSON,
  所以首选非思考(Instruct)模型或必须关闭思考模式;Qwen3/Qwen3.5 思考模型若先输出
  `<think>` 内容会必然解析失败。V100 32GB 可跑 Qwen3.5-9B(官方模板已验证)或
  Qwen2.5-14B-Instruct(fp16 约 28GB,紧);A100 40GB 可跑 14B 更稳。T4 16GB 只适合
  4B 级模型(fp16)。

## 操作步骤

### 1. 创建调试任务

在启智社区项目下「新建云脑任务 → 调试任务」:

| 项 | 选择 |
|---|---|
| 计算资源 | 英伟达 GPU(V100 或 A100) |
| 访问 Internet | 是(便于装 vLLM/拉模型镜像;选否则只能用挂载模型) |
| 资源规格 | 1 卡 |
| 镜像 | 平台 PyTorch/vLLM 镜像(搜 `vllm`);不确定时参考官方模板 |
| 预训练模型 | 勾选目标模型(挂载到 `/tmp/pretrainmodel`) |

也可直接用官方模板「V100 + Qwen3.5-9B」一键运行:
`https://openi.pcl.ac.cn/ai_task_tmpl/detail/8dbd6a04-efc3-49cf-bfd0-9956565c8bce`
其脚本为 `model_study/model/qwen3-5-9b-v100.py`。本实验脚本与之等价但更贴合本项目。

### 2. 准备本项目代码

任务的项目仓库代码在 `/tmp/code` 下(或在 JupyterLab 终端 clone 本仓库的 OpenI 镜像):

```bash
cd /tmp/code/<本仓库目录>          # 或 git clone <OpenI 仓库地址>
python3 -m venv .venv-openi && .venv-openi/bin/pip install -e backend
```

> 后端依赖不需要 PostgreSQL/前端:探针直接用 `AnalysisEngine` 跑流水线。

### 3. 启动 vLLM(终端 1)

```bash
bash experiments/openi_local_llm/serve_vllm.sh
#  Qwen2.5 等非思考模型: THINKING_OFF=0 bash experiments/openi_local_llm/serve_vllm.sh
#  显存不足: MAX_MODEL_LEN=8192 bash experiments/openi_local_llm/serve_vllm.sh
curl http://127.0.0.1:8000/health     # 返回 {} 即就绪
```

### 4. 跑探针(终端 2)

```bash
LLM_LOCAL_BASE_URL=http://127.0.0.1:8000/v1 \
LLM_LOCAL_MODEL=tendermind-local \
LLM_LOCAL_API_KEY=local-test \
.venv-openi/bin/python experiments/openi_local_llm/probe_local_llm.py \
  --reps 3 --full-pipeline --project proj_synthetic_e2e_005
```

输出四部分:`[health]` 端点存活;`[resolver]` 未测试拦截/已测试放行语义;
`[smoke]` 严格 JSON 重复通过数;`[full-pipeline]` 合成项目端到端提取召回、状态准确率、
各阶段失败计数(llm_invalid_json / llm_schema_invalid / llm_http_*)。

### 5. 判定与收尾

- 冒烟全过 + 全流水线成功完成:记录模型名、卡型、召回/状态准确率与延迟,这就是
  「本地 LLM 路由已验证」的证据。回本机后可把 `.env` 的 `LLM_LOCAL_TESTED=true`,
  本地路由(`local_default`)才会从「预留未测试」变为可运行,`local_privacy_v1`/
  `local_enhanced_v1` 预设选择本地 LLM 时不再被拦截。
- `llm_invalid_json` 且内容带 `<think>`:思考未关成功,换非思考模型或开
  `THINKING_OFF=1` 重启 vLLM;`llm_schema_invalid`:模型遵循度不足,优先换更大
  Instruct 模型而不是改代码放宽 schema。
- **立刻在任务页停止任务**,不要只关浏览器。

## 与产品语义的关系(比赛叙事请注意)

本实验是「在云容器内以本地形态评测候选模型」,不是把云端端点当成本地服务上线:
若把 `LLM_LOCAL_BASE_URL` 指向公网云端点,代码会因本地路由跳过外发授权
(`gate_external_processing=False`),任务快照也会把出站目标标为不含 llm——那是
误标隐私。正确的产品叙事是:用平台算力完成选型评测,选定模型后以 `serve_vllm.sh`
同款方式部署到自有硬件(本机 RTX 4060 8GB 用 Ollama 跑 7~8B Q4 量化,或工作站 vLLM
跑 14B AWQ),届时 `LLM_LOCAL_*` 指向 `127.0.0.1`/宿主机端点才是真本地。
本地 Docker 栈已补 `LLM_LOCAL_*` 透传与 `host.docker.internal`,容器内可直达宿主机模型服务。

## 参考

- 平台资源与计费:https://openi.pcl.ac.cn/docs/index.html#/quickstart/resources
- 调试任务内服务边界:https://openi.pcl.ac.cn/OpenIOSSG/OpenI_LLM_Example
- V100 + Qwen3.5-9B vLLM 模板:https://openi.pcl.ac.cn/wutianhh/model_study
