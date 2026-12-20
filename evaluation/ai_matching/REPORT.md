# P1-02 模型评测报告（真实 LLM 同题评测）

- 日期：2026-12-20
- 评测脚本：`evaluation/ai_matching/run_evaluation.py`
- 离线就绪记录：`evaluation/ai_matching/readiness.json`
- 参考日期：`2025-08-28`
- 同题输入：`tender_001`（本地公开真实 PDF，经评测临时适配器转为 `ParsedDocument`）+ 9 份 `data/seed/synthetic/` 合成企业材料
- Golden：`requirements_ground_truth.json` 25 条抽样要求；`matching_cases.json` 10 个匹配案例
- Prompt 版本：`select_requirement_candidates_v1`、`extract_requirements_v1`、`extract_material_facts_v1`、`match_evidence_v1`

## 1. 结论先行

| 项目 | 结果 |
|---|---|
| 环境已配置真实模型 | **否**（`LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` 均未配置，亦未提供其他模型 profile） |
| 真实模型调用次数 | **0** |
| 真实模型指标 | **全部未验证**；不得据此宣称真实模型链路已验收 |
| 推荐主模型 | **暂无法推荐**（没有真实同题结果，不凭宣传参数选型） |
| 备用模型 | **暂无法推荐**（同上） |
| 离线代码/测试/契约/闸门验证 | 通过（见第 4 节；仅证明实现与离线测试，不代表模型准确率） |

本次未产生任何 Mock 或 fixture 冒充的“模型评测指标”。`outputs/` 目录未生成真实模型结果；Mock/假 transport 只存在于 `backend/tests/analysis/` 自动化测试中，且不会写入本报告指标。

## 2. 离线就绪检查（实际执行）

执行命令：

```bash
cd /home/blue/code/TenderMind-ai-matching
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/ai_matching/run_evaluation.py --check \
  --write-check evaluation/ai_matching/readiness.json
```

实际结果摘要（完整 JSON 见 `readiness.json`）：

- 4 个 Prompt 文件存在且版本唯一。
- 25 条 Ground Truth 的 `source_text` 全部能在 `tender_001` 对应物理页的解析块中连续回查（`ground_truth_grounded=25/25`）。
- 类别分布：qualification 6、business 4、technical 6、scoring 4、submission 5。
- 10 个匹配案例要求 ID / 材料 ID 均有效；状态分布 matched 3、missing 2、mismatch 2、expired 1、pending_review 1、partially_matched 1；2 个 missing 案例未指定材料范围。
- 9 份合成材料全部带 `synthetic: true` 标记。
- 模型 profile `default` 不可用，缺失 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`；`ready_for_real_eval=false`；本次检查网络调用 0 次。

拒绝路径也已实际验证：

| 命令 | 退出码 | 网络调用 | 结果 |
|---|---:|---:|---|
| `python evaluation/ai_matching/run_evaluation.py --run` | 2 | 0 | 拒绝：未显式传入 `--allow-external` |
| `python evaluation/ai_matching/run_evaluation.py --run --allow-external` | 2 | 0 | 拒绝：未配置任何可用真实模型 |

## 3. 真实模型同题评测方法（待配置模型后执行）

1. 配置候选模型环境变量（不要把密钥写入仓库或模型文件）。默认单模型读取 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`；多候选使用 `--models-file`，格式参考 `models.example.json`（只写环境变量名，不写密钥）。
2. 显式确认种子样本外发许可后传入 `--allow-external`。脚本会为本次评测构造 `external_processing_allowed=true` 的 `Document`，授权说明记录为“evaluation CLI --allow-external 显式授权本次评测外发”；生产/真实接口默认仍为 `false`。
3. 运行：

```bash
export CANDIDATE_A_BASE_URL="https://.../v1"
export CANDIDATE_A_API_KEY="..."
export CANDIDATE_A_MODEL="..."
# candidate-b 同理
python evaluation/ai_matching/run_evaluation.py \
  --run --allow-external \
  --models-file evaluation/ai_matching/models.example.json \
  --runs 3
```

每个候选模型使用完全相同的输入、Prompt 版本、共享 Schema 和 golden；默认运行 1 次，`--runs 3` 记录重复运行均值/极值/标准差，避免以单次运行宣称稳定。

真实输出按模型与重复轮次隔离写入（已由 `evaluation/ai_matching/.gitignore` 忽略，不提交原始种子文档全文）：

- `outputs/real/<model-slug>/run_01/requirements.json`
- `outputs/real/<model-slug>/run_01/matches.json`
- `outputs/real/<model-slug>/run_01/provider_runs.json`
- `outputs/real/<model-slug>/run_01/diagnostics.json`
- `outputs/real/<model-slug>/run_01/metrics.json`
- `outputs/real/<model-slug>/summary.json`
- `outputs/summary.json`

### 指标定义（脚本已实现）

| 指标 | 计算方式 |
|---|---|
| 要求字段 | 将提取要求与 25 条抽样 Ground Truth 按同页且原文包含关系匹配；字段正确率统计 category / mandatory / page_number / source_text 四项；额外提取项只列为“待人工复核”，不直接计为 hallucination |
| 引用回查 | 每条提取要求的 `source_text` 用共享 `verify_evidence_ref` 对照解析块；同时统计提取项使用有效原文的比例 |
| 匹配状态 | 10 个匹配案例按各自 `target_scope` 作用域化要求、按 `material_ids` 限定材料（missing 案例用全部 9 份材料），调用同一匹配 Prompt/Schema/规则链路后与 `expected_status` 比较 |
| 规则一致性 | 检查规则失败时状态不得为 matched 且必须人工复核；expired 必须有失败的有效期规则；matched 的规则必须全部 pass；无规则时不得声称 expired |
| 无证据结论 | 非 missing / pending_review 结论没有有效证据的数量（应为 0） |
| Schema 通过率 | Provider 尝试次数中通过 JSON/Schema 校验的比例，来自独立 provider 统计，不混入 Mock |
| 延迟 / token usage | 汇总真实 `ProviderRunMeta` 中 `openai_compatible` 运行的 `latency_ms` 与 prompt/completion/total tokens |
| 成本 | 无价格表时为 `unknown`，不编造金额 |
| 重复运行 | `--runs N` 输出每轮及汇总 mean/min/max/stdev/values |

## 4. 当前实际完成的验证

| 验证 | 结果 |
|---|---|
| 离线就绪检查 + 25 条原文回查 | 通过，25/25 |
| `ruff check .` / `ruff format --check .`（backend） | 通过 |
| `pytest tests/contracts tests/analysis -q` | `63 passed`（contracts 18 + analysis 45） |
| 假 transport 测试（不访问网络） | 通过：Provider 超时/有限重试/非法 JSON/非法 Schema/密钥不泄漏、未授权文档 0 次 transport 调用、Engine 预检在任意未授权或缺失 policy 文档时 0 次调用 |
| R008/R013 否定语境回归（假 transport） | 通过：模型误报 matched 时被确定性降级为 partially_matched + 人工复核 |
| 确定性规则（假 transport） | 通过：证书有效期、企业名称/信用代码一致性、项目合同签订日期门槛、金额累计阈值 |
| 真实模型调用 | **未执行**（环境无模型配置） |
| 真实模型精度/延迟/token/成本 | **未验证** |
| 独立第二标注者复核 golden | **未执行**（Ground Truth 与案例来自 EXP-01 单标注者/人工整理） |

## 5. 未验证项与已知限制

1. **真实模型全部指标未验证**：包括要求提取字段准确率、真实召回/引用行为、匹配状态准确率、复杂否定语境泛化、Schema 遵循率、延迟、token usage 与成本。当前不得写“推荐 DeepSeek/Qwen”或任何真实模型胜出结论。
2. **样本与标注限制**：25 条要求是抽样 Ground Truth，不是全量合理要求；模型额外合理要求不直接记为 hallucination，需人工复核。10 个匹配案例为按 `target_scope` 与指定材料范围评测的案例，不等价于对完整 9 份材料的最终整包结论；`tender_001_r18` 同时对应多个证书案例，因此评测时用 golden `target_scope` 隔离。
3. **评测解析适配器**：`run_evaluation.py` 为评测在本地用 pdfplumber 生成简单 `ParsedDocument`（行级块、无 bbox），不是 P1-01 正式解析器；集成时应改由 P1-01 输出接入同一 `AnalysisInput`。PDF 文本中的水印/页眉噪声会进入真实模型输入，指标可能反映该噪声。
4. **跨页要求限制**：共享 `EvidenceRef` 只能指向同一物理页的连续块；跨页拼接的模型输出会被引用校验拒绝（测试覆盖），不会静默拼接成有效要求。真实解析器/后续版本需要拆分为同页原子项或转人工复核。
5. **表格 warning**：带表格 warning 的来源要求会保留 `table_block_requires_manual_review` / `block_warning:*`，匹配若被模型判为 matched 会被确定性降级为 pending_review；但表格单元格语义完整性仍依赖 P1-01 解析质量。
6. **确定性规则范围**：当前实现证书有效期、企业名称/信用代码一致性、项目合同签订日期门槛、合同金额累计阈值；技术参数数值比较仍由模型判断（案例 case_006 依赖模型输出 mismatch），可由后续结构化参数规则增强。
7. **Prompt 与模型兼容性**：只做 OpenAI 兼容 Chat Completions 纯 JSON 输出校验，未使用工具调用/流式；不同模型是否稳定输出严格 JSON 字段需真实调用验证（失败会在有限重试后记录安全错误，不退回 Mock）。
8. **成本**：无价格表，真实运行仅记录 token usage，成本记为 unknown。
9. **Ground Truth 复核**：单一标注者材料，尚无独立第二标注者复核。

## 6. 推荐（基于当前证据）

- **推荐主模型**：无。必须先在候选模型上完成 `--runs 3` 的同题真实评测并人工审查额外要求/失败案例后再选型。
- **备用模型**：无。未真实运行前不作备用模型结论。
- **下一步**：协调者提供至少两个候选模型的 `base_url`/`api_key`/`model`（DeepSeek、Qwen 等均可），确认 `tender_001` 外发许可后按第 3 节命令执行，并把真实 `summary.json` 与人工复核结论补入本报告。
