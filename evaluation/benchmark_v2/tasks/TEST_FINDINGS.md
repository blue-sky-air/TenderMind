# benchmark_v2 四档任务实测踩坑与排错说明

> 用途：记录对 `tasks/t1_local` / `t2_local_enhanced` / `t3_hybrid` / `t4_remote` 四份 TASK.md
> 的全流程实测过程、环境差异、错误原文、试错路径与文档优化建议，供整合人修订任务文档时对照。
> 测试日期：2026-12-29；机器：Tesla V100-SXM2-32GB；仓库根目录：`/workspace`（文档内旧路径为 `/home/blue/code/TenderMind`）。

---

## 1. 总体结论

四档任务的 **runner 命令语法、参数、预设（`local_privacy_v1` / `local_enhanced_v1` / `remote_quality_v1`）、管线代码本身都能跑通**，
补齐环境后逐档端到端冒烟均正常推进、无报错。但**交付环境存在多处硬阻塞，照 TASK.md 原样执行会在第一步就失败**；
另有一处「文档承诺自动下载、实际不下载」的隐蔽陷阱，很容易让负责人误判为 ml-python 不可用而走错兜底档。

| 任务 | 原样执行 | 补环境后 | 关键验证点（实测） |
|---|---|---|---|
| T1 `t1_local` | 失败 | 可跑通 | 本地 pdfplumber 解析、BM25、本地 8B vLLM（思考关闭、严格 JSON）、Stage C 落盘 6 条 `local8b` 调用缓存 |
| T2 `t2_local_enhanced` | 失败 | 可跑通 | 本地 0.6B Embedding/Reranker 加载成功、Stage B `hybrid_local` 跑通、Stage C 落盘 3 条 `local8b` 缓存 |
| T3 `t3_hybrid` | 失败 | 可跑通 | 远程 `deepseek-v4.1-flash` 严格 JSON 通过、Stage B `hybrid_remote` 跑通、Stage C 落盘 27 条 `remote` 缓存 |
| T4 `t4_remote` | 失败 | 可跑通 | MinerU 单文档 + p001 全 11 份解析成功、SiliconFlow 4B 向量/重排 200 OK、Stage C 落盘 12 条 `remote` 缓存 |

Stage A（本地解析）、Stage B 三变体均实跑成功，`bm25_local` / `hybrid_local` / `hybrid_remote` 无 skipped：

```
bm25_local    success_any@6=0.9138  evidence_recall@6=0.7857  mrr=0.8448  wall=8.95s
hybrid_local  success_any@6=0.9138  evidence_recall@6=0.8000  mrr=0.8491  wall=70.62s
hybrid_remote success_any@6=0.9138  evidence_recall@6=0.8571  mrr=0.8253  wall=118.41s
```

> 说明：四档全量（每档 1.5–4.5h，合计 >10h机时）未跑完；验证方式为「组件逐一实测 + Stage C 限时冒烟
> 观察缓存增长与零报错」。所有测试产物落在 `/tmp/bench_probe/`，未污染任务目录，`git status` 干净。

---

## 2. 测试环境基线（实测值 vs 文档预期）

| 项 | 文档预期 | 实测现状 | 影响 |
|---|---|---|---|
| runner 解释器 | `backend/.venv/bin/python` 已存在 | **不存在** | 四份 TASK.md 首条命令即失败 |
| 系统 Python | 主环境 python3、torch 2.7.0+cu126、transformers 5.24.1 | pyenv `3.11.1`（`/root/.pyenv/shims/python3`），torch `2.10.0+cu128`，transformers `5.1.0`，huggingface_hub `1.4.0`；**无 `pydantic_settings`、无 `vllm`** | 系统 python3 不能直接跑 runner；但可作为 ml-python |
| Python 3.12 | — | `/usr/bin/python3.12`（3.12.3），`uv` 可用，有缓存 | 可 `uv sync` 重建 `backend/.venv` |
| `_v100_probe/` | `venv_vllm/` 与 `models/Qwen3-8B` 应已存在 | **整个目录不存在** | `serve_local_llm.sh` 起不来，T1/T2 阻塞 |
| `serve_local_llm.sh` 权限 | `./serve_local_llm.sh` 直接执行 | git 模式 `100644`，无执行位 | `Permission denied` |
| HF 缓存 | 首次运行自动下载 0.6B 模型 | `/root/.cache/huggingface` 为空 | T2/T3 本地 ML 组件跳过（详见 P0-4） |
| `/opt/ml-env/bin/python` | ml-python 候选 | **不存在** | 候选路径失效 |
| `.env` 远程 key | 齐全 | `LLM_*`、`MINERU_*`、`SILICONFLOW_*` / `REMOTE_*` 齐全，`mineru_configured / remote_embedding_configured / remote_reranker_configured` 均为 `True` | 远程通道可用 |
| `.env` 中 `LOCAL_ML_PYTHON` | — | 空值 | 无默认 ml-python |
| GPU | V100 32GB | `Tesla V100-SXM2-32GB`，`cuda_available=True` | 正常 |

`.env` 中关键非敏感配置（不涉 key 值）：
`LLM_BASE_URL=https://opencode.ai/inference/go/openai/v1`、`LLM_MODEL=deepseek-v4.1-flash`、
`LLM_REASONING_EFFORT=`（空）、`LLM_ENABLE_THINKING=`（空）、`LLM_TIMEOUT_SECONDS=60`、`LLM_MAX_RETRIES=2`、
`MINERU_API_URL=https://mineru.net/api/v4`、SiliconFlow `https://api.siliconflow.cn/v1` 配
`Qwen/Qwen3-Embedding-4B` + `Qwen/Qwen3-Reranker-4B`。

---

## 3. 我实际执行的「环境自举」步骤（可作为文档前置章节素材）

以下命令均不改动任何仓库跟踪文件；`backend/.venv`、`_v100_probe/` 已被根 `.gitignore` 忽略。

```bash
# 1) 重建 runner 解释器（backend 依赖由 pyproject.toml + uv.lock 管理，要求 Python 3.12）
cd backend && uv sync --frozen
# 结果：创建 .venv/bin/python -> /usr/bin/python3(3.12.3)，装 pydantic-settings 2.16.4 等

# 2) 按 V100_INFERENCE_AGENT_BRIEF.md 6.2 节重建 vLLM 隔离 venv
cd evaluation/benchmark_v2/_v100_probe
uv venv --python /usr/bin/python3.12 venv_vllm
uv pip install --python venv_vllm/bin/python 'vllm==0.8.5.post1' 'transformers==4.51.3'

# 3) 下载本地 8B 模型（HF 官方，revision 与 brief 一致，约 16GB / 2分19秒）
python3 -c "
from huggingface_hub import snapshot_download
snapshot_download('Qwen/Qwen3-8B',
    revision='b968826d9c46dd6066d109eabc6255188de91218',
    local_dir='/workspace/evaluation/benchmark_v2/_v100_probe/models/Qwen3-8B')"

# 4) 预下载本地 0.6B 向量/重排模型（关键！worker 默认 local_files_only=True，见 P0-4）
python3 -c "
from huggingface_hub import snapshot_download
for m in ['Qwen/Qwen3-Embedding-0.6B', 'Qwen/Qwen3-Reranker-0.6B']:
    print(snapshot_download(m))"

# 5) 启动本地服务（注意脚本无执行位，必须 bash 调用，见 P0-3）
cd evaluation/benchmark_v2 && nohup bash ./serve_local_llm.sh > /tmp/vllm_serve.log 2>&1 &
# 约 88s（重跑 140s）后 /v1/models 返回 id=Qwen3-8B，max_model_len=32768

# 6) ml-python 用系统 pyenv python3（有 torch+transformers）
/root/.pyenv/shims/python3 -c "import torch, transformers; print(torch.__version__, torch.cuda.is_available())"
# 2.10.0+cu128 True
```

---

## 4. 踩坑清单

### P0-1：`backend/.venv/bin/python` 不存在，且 `import app` 具有迷惑性

- **现象**：四份 TASK.md 与 CLOUD_RUNBOOK.md 的命令统一以 `backend/.venv/bin/python ...` 开头，报错
  `No such file or directory: ./.venv/bin/python`。
- **试错**：在 `backend/` 下执行 `python3 -c "import app; print('app ok')"` 返回 `app ok`，
  一度误以为系统 python3 可直接跑 runner；但随后 `from app.core.config import Settings` 报
  `ModuleNotFoundError: No module named 'pydantic_settings'` —— 原来 `app/__init__.py` 是空包，
  `import app` 根本没加载任何依赖。
- **根因**：`backend/pyproject.toml` 要求 `requires-python = ">=3.12,<3.13"`，依赖含
  `pydantic-settings>=2.6`、`rank-bm25`、`pdfplumber` 等；当前 pyenv 3.11 系统环境缺 `pydantic_settings`，
  且预置 `.venv` 未随环境交付。
- **处置**：`cd backend && uv sync --frozen`（需 Python 3.12，本机 `/usr/bin/python3.12` + `uv`）。
- **文档建议**：前置条件增加「runner 解释器自举」小节，给出 `uv sync` 命令与校验
  `backend/.venv/bin/python -c "from app.core.config import Settings; print(Settings().llm_model)"`
  （而不是只校验 `import app`）。

### P0-2：`_v100_probe/` 整体缺失，T1/T2 本地服务无法启动

- **现象**：`serve_local_llm.sh` 第 19–27 行检查 `venv_vllm/bin/python` 与 `models/Qwen3-8B`，
  缺失时打印「找不到 vLLM venv 的 python」「找不到模型目录」并 `exit 1`。实测 `_v100_probe/` 目录不存在，
  系统 python3 也无 `vllm`（`ModuleNotFoundError: No module named 'vllm'`）。
- **根因**：`V100_INFERENCE_AGENT_BRIEF.md` 说该目录约 73G「已在 gitignore 忽略，本地保留不删除」，
  属云主机本地产物，未纳入仓库，换机/重建环境后需要按 6.2 节重建。
- **处置**：见第 3 节步骤 2–3；实测 vLLM 0.8.5.post1 在本机 V100 正常加载（CUDA graph 35/35、24s，
  峰值约 29.8GB，`max_model_len=32768` 稳定），与 brief 结论一致。
- **文档建议**：T1/T2 前置条件不要假设 `_v100_probe/` 必存在，应显式写明
  「若缺失，按 brief 6.2 节重建」并给出完整命令（含 `transformers==4.51.3` 固版与模型 revision）。

### P0-3：`serve_local_llm.sh` 没有可执行位

- **现象**：按 TASK.md `./serve_local_llm.sh` 执行报
  `nohup: failed to run command './serve_local_llm.sh': Permission denied`。
- **核实**：`ls -la` 为 `-rw-r--r--`，`git ls-files -s` 显示模式 `100644`。
- **处置**：`bash ./serve_local_llm.sh` 可正常启动；或把脚本 git 模式改为 `100755`。
- **文档建议**：最干净的做法是把脚本设为可执行并随 PR 提交 mode 变更；若暂不改脚本，
  则所有 TASK.md / RUNBOOK / brief 中的启动命令改为 `bash ./serve_local_llm.sh`。

### P0-4（最隐蔽）：本地 0.6B 模型不会自动下载，导致 T2/T3 误判 skipped

- **现象**：首次以
  `--ml-python /root/.pyenv/shims/python3` 运行 Stage B / T2 / T3，本地 ML 加载失败，报错原文：
  ```
  OSError: We couldn't connect to 'https://huggingface.co' to load the files,
  and couldn't find them in the cached files.
  ```
  预下载了 `config.json` 后又报：
  ```
  OSError: Qwen/Qwen3-Embedding-0.6B does not appear to have a file named
  pytorch_model.bin or model.safetensors.
  ```
  此时 runner 会把 `hybrid_local` 记为 `{"status":"skipped","reason":"local ML unavailable: ..."}`，
  Stage C 的 `t2_local_enhanced::*` / `t3_hybrid::*` 也全部 skipped。
- **试错与排查**：
  - 误以为是网络不通 → 实测 `httpx.get('https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/resolve/main/config.json')`
    返回 200，`hf_hub_download(...)` 成功，`snapshot_download` 8–10 秒拉完两个模型。网络是通的。
  - 真因在 `backend/app/services/retrieval/local_ml_worker.py:83`：
    `"local_files_only": bool(request.get("local_files_only", True))` —— **默认 `local_files_only=True`**，
    worker 只读 HF 缓存、不联网下载；而 `run_benchmark.py` 的 `_local_ml_providers` 未覆写该参数。
  - T2/T3 的 TASK.md 却写「首次运行会下载 Qwen3-Embedding-0.6B、Qwen3-Reranker-0.6B 到 HF 缓存」，
    **与实现矛盾**；负责人按文档跑第一次必失败，容易误以为「ml-python 路径不对」，
    反复换路径后错误走 T3 的 `t3_hybrid_bm25` 兜底（而 T2 按兜底说明甚至会直接放弃本档）。
- **处置**：运行前先 `snapshot_download` 两个 0.6B 模型填充 HF 缓存，再验证：
  ```
  LOAD_EMB OK: dimension=1024, load_wall_ms=6821.7
  LOAD_RERANK OK: load_wall_ms=2183.6
  ```
- **文档建议**（二选一，推荐前者）：
  1. 在 T2/T3 前置条件明确加「预下载 0.6B 模型」命令与本地加载自检；改掉「首次运行会自动下载」的表述；
  2. 或修改 `run_benchmark.py` `_local_ml_providers`，首次加载前显式 `snapshot_download`（但这违反
     COMMON 第 1 节「不改共享 runner」的约束，需整合人统一决定）。

### P1-1：`<ML_PYTHON>` 占位符缺可用默认值

- **现象**：T2/T3 要求在命令里填 `<ML_PYTHON>`，候选写「云端主环境 python3、`/opt/ml-env/bin/python`」；
  实测 `/opt/ml-env/bin/python` 不存在，`.env` 的 `LOCAL_ML_PYTHON=` 为空。
- **可用值**：`/root/.pyenv/shims/python3`（pyenv 3.11.1，torch 2.10.0+cu128 / transformers 5.1.0）。
  注意 worker 注释明确说明它兼容 Python 3.11 ML 环境，因此 ml-python 用 3.11 系统 python 没问题，
  与 runner 用 3.12 `.venv` 不冲突。
- **附带告警**：transformers 5.1.0 会打印
  `UserWarning: max_length is ignored when padding=True and there is no truncation strategy`，不影响结果。
- **文档建议**：给出基于 `python -c "import torch, transformers"` 的自动探测命令，避免写死不存在的路径。

### P1-2：`serve_local_llm.sh` 监听 `0.0.0.0`，与回环约束不符

- **现象**：vLLM 日志 `Starting vLLM API server on http://0.0.0.0:8000`，脚本未传 `--host`。
- **对照**：`COMMON.md` 第 6 节要求「本地服务只监听本机回环地址，不要改端口对外暴露」。
- **文档建议**：脚本增加 `--host 127.0.0.1`，或在文档中说明此偏差由整合人统一处理。

### P1-3：文档内链接写死旧绝对路径

- **现象**：`tasks/README.md` 与四份 TASK.md 的 Markdown 链接均指向
  `/home/blue/code/TenderMind/evaluation/benchmark_v2/tasks/...`，当前仓库在 `/workspace`，链接失效。
- **文档建议**：改为相对路径（如 `../COMMON.md`、`./t1_local/TASK.md`），便携且不易失效。

---

## 5. 其他试错记录（供参考，非任务缺陷）

1. **远程 LLM 裸调用失败**：直接 `httpx.post(LLM_BASE_URL + '/chat/completions')` 返回
   `400 {"type":"error","error":{"type":"MissingSessionID","message":"Request is missing x-opencode-session ..."}}`。
   补上 `User-Agent: TenderMind/0.1` 与 `x-opencode-session: <uuid>` 后返回 200，但若不带
   `reasoning_effort="none"`，模型把 token 花在 `reasoning_content` 上，`content` 为空、触发
   `LLMRequestError: LLM response failed strict schema validation (ok:missing)`。
   **结论**：必须走生产 `OpenAICompatibleProvider` 与 runner 的 `_settings_for_tag('remote')`
   （已自动注入会话头与 `reasoning_effort="none"`）。用真实 Provider 验证成功：
   `PROVIDER OK: {'ok': True} tokens={'prompt_tokens':29,'completion_tokens':6,'total_tokens':35}`。
   T3/T4 的命令调用的是 runner，不受此问题影响。
2. **SiliconFlow 用 GET 探活会误报**：`GET /v1/models` 返回 `401 Token is invalid`，
   但 `POST /embeddings` 与 `POST /rerank` 均 200。核对远程组件要用真实 POST 而非 GET 探活。
3. **限时冒烟的退出码陷阱**：用 `timeout N ... | tail` 观察长跑时，timeout 杀掉进程但管道退出码仍为 0，
   不能只看退出码判断成功，应检查 `llm_cache` / `stage_c_checkpoints` 是否有新增文件、有无异常 stderr。
4. **本地 8B 严格 JSON 验证通过**：`_settings_for_tag('local8b')` 下
   `LOCAL8B OK: {'ok': True} tokens=46`，确认 thinking 已关、模型名 `Qwen3-8B` 正确，
   与 T1 冒烟关卡的通过标准一致。
5. **MinerU 通道实测**：`parse_mineru_all([p001_tender])` 耗时 50.74s、`provider=mineru`；
   T4 冒烟 240s 内解析完 p001 全部 11 份文档并进入远程 LLM 调用，无 429 / queued 卡死。

---

## 6. 给任务文档的优化建议清单（按文件）

**共享前置（建议新增 `tasks/ENV_SETUP.md` 或补进 `COMMON.md` 第 2 节前）**
- runner 解释器自举：`cd backend && uv sync --frozen`，校验 `from app.core.config import Settings`；
  明确 Python 3.12 要求。
- `_v100_probe/` 重建命令（vLLM venv + `Qwen3-8B` revision + `transformers==4.51.3`）。
- 0.6B 模型预下载命令 + `serve_local_llm.sh` 执行位与 `--host 127.0.0.1` 修正说明。
- ml-python 探测命令（不写死 `/opt/ml-env`）。
- 所有文档链接改相对路径。

**`t1_local/TASK.md`**
- 第 2 节前置条件补充 `_v100_probe/` 缺失时的重建路径；启动命令改 `bash ./serve_local_llm.sh`（或修执行位）。
- 校验命令由 `import app` 改为能真正加载依赖的导入。

**`t2_local_enhanced/TASK.md`**
- 第 2 节「首次运行会下载 0.6B 到 HF 缓存」改为「先预下载 0.6B 模型」，给出命令与加载自检；
  否则第 2 步冒烟 `skipped: local ML unavailable` 的排障说明需指向「先查 HF 缓存是否完整」。
- `<ML_PYTHON>` 给出可自动探测的依据与实际可用路径示例。

**`t3_hybrid/TASK.md`**
- 同 T2：补充 0.6B 预下载；明确区分「HF 缓存没预 download」与「ml-python 依赖缺失」两类
  `skipped: local ML unavailable`，避免误走 `t3_hybrid_bm25` 兜底。
- 说明远程 LLM 必须经 runner（自动带 OpenCode 会话头与 `reasoning_effort=none`），勿裸调端点。

**`t4_remote/TASK.md`**
- 前置条件确认远程 key 之外，可补一句「MinerU 单文档约 50s，p001 全 11 份约 9 分钟，
  逐文档缓存，可按 `--projects` 分批推进」便于排期。
- 其余命令与预设实测无问题。

**`serve_local_llm.sh`（共享脚本，由整合人决定）**
- 加执行位（`chmod +x`，git 模式改 `100755`）或文档统一改 `bash` 调用。
- 增加 `--host 127.0.0.1` 以满足回环约束（注意 vLLM 0.8.5 默认 host 为 `0.0.0.0`）。
