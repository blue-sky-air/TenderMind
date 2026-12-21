# P1-02 模型评测报告（真实 LLM 同题评测）

- 初始日期：2026-12-20；真实评测更新：2026-12-21
- 评测脚本：`evaluation/ai_matching/run_evaluation.py`
- 离线就绪记录：`evaluation/ai_matching/readiness.json`
- 真实评测脱敏汇总：`evaluation/ai_matching/real_eval_summary.json`
- 参考日期：`2025-08-28`
- 同题输入：`tender_001`（本地公开真实 PDF，经评测适配器转为 `ParsedDocument`）+ 9 份 `data/seed/materials/synthetic/` 合成企业材料
- Golden：`data/seed/annotations/tender_001/requirements.json` 25 条抽样要求；`data/seed/annotations/tender_001/matching_cases.json` 10 个匹配案例
- Prompt 版本：`select_requirement_candidates_v1`、`extract_requirements_v1`、`extract_material_facts_v2`、`match_evidence_v1`
- 模型配置：OpenCode Go 订阅 OpenAI 兼容端点 `https://opencode.ai/inference/go/openai/v1`，主模型 `deepseek-v4.1-flash`（显示名 DeepSeek V4.1 Flash 1214），备用模型预留 `hy4-flash`（未评测/不自动切换）；请求携带 `User-Agent: TenderMind/0.1`、稳定 `x-opencode-session`，`LLM_REASONING_EFFORT=none`，验收运行 `LLM_TIMEOUT_SECONDS=180`、`LLM_MAX_RETRIES=1`

## 1. 结论先行

| 项目 | 结果 |
|---|---|
| 环境已配置真实模型 | **是**（OpenCode Go 订阅，`deepseek-v4.1-flash`；API Key 仅在本地未入库 `.env`） |
| 真实模型运行次数 | **1 次**（`--runs 1`；本次只验证主模型链路，不宣称稳定性/重复方差） |
| 真实模型调用次数 | 51 次 HTTP 调用全部成功（`provider=openai_compatible`，无 Mock/Stub 回退） |
| Schema 通过率 | **1.0**（51/51 attempts；0 JSON 失败 / 0 Schema 失败 / 0 HTTP 失败 / 0 Transport 失败） |
| 真实 token / 延迟 | 总计 356,578 tokens（prompt 228,612 / completion 127,966）；累计 latency 523,005 ms（平均约 10.3 s/调用） |
| 要求提取 Recall | **0.92**（23/25 条 Ground Truth 命中） |
| 要求字段正确率 | **0.913**（84/92 字段检查；category 21/23、mandatory 17/23、page_number 23/23、source_text 23/23） |
| 引用回查 | **655/655 条提取要求通过共享 `verify_evidence_ref`**（`citation_grounding_rate=1.0`） |
| 额外提取要求 | 655 条提取结果中 632 条不在 25 条抽样 GT 内，均已标记 `pending_manual_review`，**不直接计为 hallucination**（GT 为抽样标注） |
| 匹配状态准确率 | **1.0**（10/10 案例状态完全匹配，覆盖全部 6 类状态：matched 3、missing 2、mismatch 2、expired 1、pending_review 1、partially_matched 1） |
| 规则一致性 | **1.0**（10/10 案例通过；规则失败不展示为 matched，expired 有失败有效期规则） |
| 无证据结论 | **0**（非 missing/pending_review 结论证据回查 20/20 全部通过） |
| 推荐主模型 | **`deepseek-v4.1-flash`（OpenCode Go）**，依据本次同题真实单次运行结果 |
| 备用模型 | **预留 `hy4-flash`（OpenCode Go）**：按协调者要求预留 ID，本阶段未评测、不自动切换 |
| 成本 | 平台响应显示 Go 订阅用量与 `cost: 0`（订阅额度内）；未折算人民币/美元金额 |

真实输出保存在忽略目录 `evaluation/ai_matching/outputs/real/deepseek-v4.1-flash/run_01/`（含原始要求、匹配、ProviderRun 与 diagnostics），不提交原始文档全文；入库的 `real_eval_summary.json` 仅保留脱敏聚合指标与案例状态。

## 2. 本次真实评测发现并修复的集成问题

1. **OpenCode Go 端点要求会话与客户端标识**：初次请求返回 `MissingSessionID` 400；Provider 现固定发送 `User-Agent: TenderMind/0.1` 和每个 Provider 实例稳定的 `x-opencode-session`，验证可正常调用。
2. **模型 ID 与显示名不同**：OpenCode Go `/v1/models` 列表中主模型显示名为 `DeepSeek V4.1 Flash 1214`，实际 API ID 为 `deepseek-v4.1-flash`；备用显示名 `Hy4 flash` 对应 `hy4-flash`。已按模型列表修正 `.env`。
3. **思考模式导致抽取耗时高**：默认思考模式下单个要求抽取 chunk 约 80-105 秒、消耗 1.2-1.4 万 reasoning tokens；增加可选 `LLM_REASONING_EFFORT` 并在 OpenCode Go 配置 `none` 后，同一 chunk 约 30 秒且通过严格 Schema。
4. **材料事实提取 Prompt 字段名与严格 Schema 不一致**：真实运行发现模型会返回 `notes`/`supplier`/`contract_signing_date`/`position` 等未定义键，被 `MaterialExtractionResponse` 严格拒绝；已新增 `extract_material_facts_v2.txt`，用完整 JSON Schema 明确所有嵌套字段、禁止额外键，并验证 9 份合成材料全部提取成功（`dropped=0`、`evidence_dropped=0`）。
5. **相同原文不同 block 区间产生重复稳定 requirement ID**：完整闭环分析末尾触发 `AnalysisResult` 重复 ID 校验失败；已在抽取阶段按稳定 requirement ID 去重并新增回归测试。
6. **Schema 校验错误可安全定位**：ProviderRun 的错误消息包含 Pydantic 错误字段路径/错误类型摘要（不含原始值、密钥或完整响应文本）。
7. **评测聚合键名修复**：修正 `run_evaluation.py::aggregate_runs` 单键路径被按字符拆分的 bug，`schema_pass_rate`/`llm_http_calls`/`latency_ms_total` 现可正常聚合。

## 3. 离线就绪检查（2026-12-21 复查）

执行命令：

```bash
cd /home/blue/code/TenderMind
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/ai_matching/run_evaluation.py --check \
  --write-check evaluation/ai_matching/readiness.json
```

实际结果摘要（完整 JSON 见 `readiness.json`）：

- 4 个 Prompt 文件存在且版本唯一（材料提取为 `extract_material_facts_v2`）。
- 25 条 Ground Truth 的 `source_text` 全部能在 `tender_001` 对应物理页解析块中连续回查（`ground_truth_grounded=25/25`）。
- 类别分布：qualification 6、business 4、technical 6、scoring 4、submission 5。
- 10 个匹配案例要求 ID / 材料 ID 均有效；状态分布 matched 3、missing 2、mismatch 2、expired 1、pending_review 1、partially_matched 1。
- 9 份合成材料全部带 `synthetic: true` 标记。
- profile `default` 可用（模型 `deepseek-v4.1-flash`）；`real_model_configured=true`、`real_model_status=configured`、`ready_for_real_eval=true`、`network_calls_made=0`。

拒绝路径（无外发授权/无模型配置）保持：

| 命令 | 退出码 | 网络调用 | 结果 |
|---|---:|---:|---|
| `python evaluation/ai_matching/run_evaluation.py --run` | 2 | 0 | 未显式传入 `--allow-external`，拒绝外发 |
| 未配置模型时 `--run --allow-external` | 2 | 0 | 返回 `no_real_model_configured`，不退回 Mock |

## 4. 真实同题评测执行方式与结果

实际执行命令：

```bash
cd /home/blue/code/TenderMind
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/ai_matching/run_evaluation.py --run --allow-external --runs 1
```

说明：

- 仅在本地 `.env` 写入凭据，未写入仓库、交付文档或评测输出；`--allow-external` 为协调者在验收会话中显式授权的本次种子评测外发开关。
- 真实输出写入 `outputs/real/<model>/run_01/`，与 Mock/fixture 隔离。
- 本次运行 1 次已完成全链路（要求提取 → 材料事实提取 → 10 个案例匹配），`error=null`。

### 4.1 要求提取（25 条抽样 Ground Truth）

| 指标 | 结果 |
|---|---|
| GT 命中数 / Recall | 23 / 25（0.92） |
| 字段检查通过 / 总数 | 84 / 92（0.913） |
| category 正确 | 21 / 23 |
| mandatory 正确 | 17 / 23 |
| page_number 正确 | 23 / 23 |
| source_text 包含/一致 | 23 / 23 |
| 模型提取要求总数 | 655 |
| 有效引用回查 | 655 / 655（1.0） |
| 无效引用 | 0 |
| 额外提取（GT 外） | 632（列为待人工复核，不直接判 hallucination） |

### 4.2 匹配评测（10 个案例，基准日期 2025-08-28）

| 案例 | 预期状态 | 实际状态 | 正确 | 人工复核 | 规则结果 |
|---|---|---|---|---|---|
| case_001 | matched | matched | 是 | 否 | company_name_consistency pass |
| case_002 | matched | matched | 是 | 否 | certificate_validity pass |
| case_003 | missing | missing | 是 | 否 | 无 |
| case_004 | missing | missing | 是 | 否 | 无 |
| case_005 | mismatch | mismatch | 是 | 是 | project_date_threshold fail |
| case_006 | mismatch | mismatch | 是 | 是 | 无（模型判断参数冲突） |
| case_007 | expired | expired | 是 | 是 | certificate_validity fail |
| case_008 | pending_review | pending_review | 是 | 是 | company_name_consistency fail |
| case_009 | partially_matched | partially_matched | 是 | 是 | 无 |
| case_010 | matched | matched | 是 | 否 | project_date_threshold pass |

汇总：`status_accuracy=1.0`，`rule_consistency_rate=1.0`，`no_evidence_conclusions=0`，匹配证据引用 20/20 全部通过回查。

### 4.3 Provider 运行与安全边界

- 51 个成功 `ProviderRunMeta`、0 失败 run、0 重试耗尽；`schema_pass_rate=1.0`。
- Token usage：prompt 228,612 + completion 127,966 = 356,578；平均调用延迟约 10.3 秒，累计 523.0 秒（包含全部要求提取、材料提取与案例匹配）。
- ProviderRun 仅保存哈希、次数、token、延迟和安全错误；不含 API Key 或完整 Prompt/Response 原文。
- 断言过：未授权文档在 Provider/Engine 调用前被 `ExternalProcessingDenied` 拒绝且 transport 调用为 0（离线测试持续覆盖）。
- `x-opencode-session` 为每个 Provider 实例稳定 UUID，仅在请求头携带，不写入日志。

## 5. 当前验证记录（2026-12-21）

| 验证 | 结果 |
|---|---|
| `run_evaluation.py --run --allow-external --runs 1`（真实模型） | 通过，`error=null`，51 HTTP 调用，schema 1.0 |
| 离线就绪检查 + 25 条原文回查 | 通过，25/25 |
| `ruff check .` / `ruff format --check .`（backend） | 通过 |
| `python -m pytest tests -q` | 130 passed（最新一次全量后端测试） |
| 假 transport 测试（不访问网络） | 通过：超时/有限重试/非法 JSON/Schema 失败、密钥不泄漏、未授权 0 调用、会话头稳定 |
| 9 份合成材料真实事实提取（v2 Prompt，关闭思考） | 全部通过严格 Schema，证据丢弃 0 |
| 真实模型精度/延迟/token | 已记录（单次运行）；未测重复方差 |
| 备用模型 `hy4-flash` 评测 | **未执行**（仅预留 ID） |
| 独立第二标注者复核 golden | **未执行**（Ground Truth 与案例来自 EXP-01） |

## 6. 未验证项与已知限制

1. **仅 1 次运行**：本报告不宣称模型稳定；`--runs 3` 重复方差与跨次一致性尚未执行。正式上线前应按同一命令补跑重复评测。
2. **备用模型未评测**：`hy4-flash` 仅作为预留备用 ID，未参与同题评测，不构成跨模型对比结论。
3. **模型额外提取较多**：655 条提取结果中 632 条在 25 条抽样 GT 之外；GT 是抽样标注，这些额外要求不直接等同幻觉，但会导致完整项目分析时人工复核负担较大，后续可优化 Prompt 精简要求抽取。
4. **评测解析适配器**：`run_evaluation.py` 仍使用本地 pdfplumber 行级适配器（非 P1-01 正式解析器），真实模型输入含行级碎片与水印噪声；集成后完整链路在 P1-03 Worker 中使用 P1-01 输出。
5. **跨页要求限制**：共享 `EvidenceRef` 仍只允许同一物理页连续块；跨页拼接被拒绝，不静默拼接。
6. **确定性规则范围**：证书有效期、企业名称/信用代码一致性、合同签订日期门槛、金额累计阈值已实现；技术参数数值比较仍由模型判断（case_006 依赖模型判断）。
7. **成本**：Go 订阅响应 `cost: 0`（额度内），未折算实际金额；仅记录真实 token usage。
8. **表格 warning 对分析的影响**：上游 warning 保留并会触发人工复核降级；表格单元格完整语义仍依赖解析质量。

## 7. 推荐

- **推荐主模型**：`deepseek-v4.1-flash`（OpenCode Go 订阅，`https://opencode.ai/inference/go/openai/v1` + `LLM_REASONING_EFFORT=none`）。在本次单次真实同题评测中 Schema 1.0、引用回查 655/655、匹配状态 10/10、规则一致性 1.0；但是单次结果，需在生产化前补重复运行。
- **备用模型**：`hy4-flash`（OpenCode Go，已预留 `LLM_BACKUP_MODEL`，不自动切换；未评测）。现有 Provider 由 `LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`/`LLM_BACKUP_MODEL` 配置驱动，后续更换模型需替换 `LLM_MODEL` 或手动启用备用模型并重跑同一评测。
- **下一步**：若后续完善评测，补 `--runs 3` 重复稳定性与备用模型对比，并人工抽查 632 条额外提取要求。
