# T4 全远程档任务说明（负责人 D）

> 先读 [../COMMON.md](../COMMON.md)（分支/PR/禁止提交清单）。
> 本档是质量上限锚点：全部模块远程。你额外负责先行完成 Stage A/B（全员要用其结论）。
> 产出只进 `tasks/t4_remote/`。

## 1. 档位定义

| 模块 | 配置 |
|---|---|
| 解析 | MinerU 远程强制解析（`remote_quality_v1` 预设的 auto 通道在本 benchmark 中以强制远程执行全量） |
| 检索 | 远程混合（SiliconFlow Qwen3-Embedding-4B + Qwen3-Reranker-4B） |
| LLM | 远程默认（`.env` 的 `LLM_MODEL`，deepseek-v4.1-flash） |
| 出网 | 解析、向量、LLM 全出网（隐私最低档，质量对照上限） |

对应 runner tier：`t4_remote`。金标：p001 72 / p002 70 / p003 71 条。
本档 MinerU 解析量约 33 份文档（全项目），在个人账户单日 5000 份提交上限内、
约 650 页在一至两日高优额度内，**费用按 0 元记**（整合人口径与你一致，不要自创单价）。

## 2. 前置条件

- [ ] **runner 解释器**：先完成 [ENV_SETUP.md](../ENV_SETUP.md) 第 1 节
      （缺失时 `cd backend && uv sync --frozen` 自建；系统 3.11 python 不能直接跑 runner）。
- [ ] 远程 key 就位（只核对键存在）：`.env` 含 `MINERU_API_KEY`、`SILICONFLOW_API_KEY`
      （或 `REMOTE_EMBEDDING_API_KEY`/`REMOTE_RERANKER_API_KEY`）、`LLM_*`。
      任何文档/截图/PR 里不得出现 key 值。
      验证 SiliconFlow 时不要用 `GET /v1/models` 探活（会误报 401），以 Stage B 的真实
      embedding/rerank 调用结果为准（ENV_SETUP 第 5 节）。
- [ ] 不需要本地模型服务与 ml-python（Stage B 的本地混合变体会 skipped，属正常，
      在 RESULT.md 注明「本地混合变体由云端全量时补」或留待整合）。
- [ ] 先读 tasks/README.md 第 1 条：Stage A/B 由你先行完成，其余三人引用结论数字。

## 3. 执行步骤

### 第 1 步：Stage A+B 全量（本档先行任务，报告进本文件夹）

```bash
cd <仓库根目录>
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages A,B --parse-mineru --allow-external \
  --report-dir evaluation/benchmark_v2/tasks/t4_remote/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t4_remote/work/parsed_cache
```

- 本地解析分钟级；MinerU 逐文档顺序解析并按文档缓存到
  `work/parsed_cache/mineru/`（中断后同命令续跑不重复请求已缓存文档）。
  排期参考（实测）：单份 92 页 tender 约 50s，p001 全 11 份约 4 分钟；
  也可先用 `--projects p001` 分批推进本步再跑全量。
- Stage B 产出 BM25 / 远程混合两变体（本地混合变体无 ml-python 时 skipped，正常）。
- 检查 Stage A：本地通道扫描件证据应为 0/14 左右（p002/p003 人员证书为扫描件），
  MinerU 通道扫描件证据落地率是本阶段关键看点，记进 RESULT.md。

### 第 2 步：Stage C 全远程档（复用第 1 步的 MinerU 缓存）

```bash
backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py \
  --stages C --tiers t4_remote --allow-external --llm-runs 1 --resume \
  --report-dir evaluation/benchmark_v2/tasks/t4_remote/outputs/reports \
  --parse-cache-dir evaluation/benchmark_v2/tasks/t4_remote/work/parsed_cache
```

预计：第 1 步实测约 15 分钟（全量 33 份按单份约 50s 推算；含 MinerU 排队缓冲，排期仍预留 1–2h）
+ 第 2 步约 2h（远程端到端约 37min/项目量级）。
chunk 口径：runner 默认 `--max-prompt-block-chars=6000`（四档统一，源于本地档 12000 长输出失败实测），无需改命令。
**断点续跑**：第 1 步靠逐文档解析缓存续跑（原样重跑第 1 步命令即可）；
第 2 步命令自带 `--resume`（规则见 COMMON.md 第 8 节），已完成项目不重复消耗
远程 token，最多重跑当前一个项目；`work/` 缓存完成前不要删。
`--llm-runs` 保持 1。**若某项目 tender 的 MinerU 解析失败**，runner 会使该档
记录失败原因——原样记录进 RESULT.md 并停下联系整合人，不要改 runner 绕过。

## 4. 验收标准

- [ ] Stage A/B 的报告 JSON 在 `outputs/reports/`，含本地与 MinerU 两通道落地数、
      Stage B 的 `bm25_local` 与 `hybrid_remote` 指标。
- [ ] Stage C 的 JSON 中三项目均 completed（或如实标注失败项目），
      `per_requirement` 条数 72/70/71，含 token 用量（整合人据此算远程费用）。
- [ ] RESULT.md 写明：MinerU 实际解析文档数、失败文档（如有）、扫描件在 MinerU 通道的
      证据落地数、远程模型名与 SiliconFlow 配置是否启用。
- [ ] `git status` 只有 `tasks/t4_remote/`；MinerU 解析缓存 JSON 在 `work/` 下
      （已被 .gitignore 忽略），不提交；无任何 key 内容。

## 5. 阻塞与兜底

- MinerU 限流/排队（HTTP 429 或长时间 queued）：属额度内正常排队，等待后同命令续跑
  （已缓存文档不重复提交）；排队超过 2h 跑不动，在 RESULT.md 记现象并先行提交 Stage B 结果。
- SiliconFlow 未配置：Stage B 远程变体与 Stage C 检索会 skipped/失败，
  如实记录，不要改用本地模型冒充远程档。

## 6. RESULT.md 模板（复制到 outputs/RESULT.md 填写）

```markdown
# T4 全远程档结果（含 Stage A/B 先行）
- 执行机器：
- 远程配置确认：MinerU / SiliconFlow embedding+reranker / LLM 模型名（只写模型名不写 key）
- Stage A：本地通道 条款 x/213、证据 x/190、扫描件 x/14；
           MinerU 通道 条款 x/213、证据 x/190、扫描件 x/14；解析失败文档：
- Stage B：bm25_local 与 hybrid_remote 的 success@6 / evidence recall / MRR / p50 延迟
- Stage C 最终报告 JSON：
- 关键结果表：
  | 项目 | 抽取数 | 抽取召回 | 状态准确率(全量) | 耗时(s) | total_tokens |
  | p001 | | | | | |
  | p002 | | | | | |
  | p003 | | | | | |
- 阻塞与偏差（含 MinerU 排队/失败原文摘要）：
- 自查：git status 仅本文件夹；无密钥、无解析缓存、无模型文件
```
