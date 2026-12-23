# Agent 任务书 A：P3 远程 reranker 失败案例核查

## 可直接派发的任务

请在 TenderMind 仓库中核查首轮远程 reranker 实验的排序退化原因。重点分析 `rq_tender001_r17`，并检查 `rq_tender001_cross_subject`、`rq_tender001_r18_iso9001` 作为补充案例。目标是区分候选池漏证据、reranker 排序错误、输入构造问题和实现问题。不要调用远程 API，不要把当前合成 pilot 结果解释成真实语料质量结论。

## 背景与输入

- P2 基线方案为 `bm25_scheme_a`，P2 报告见 `docs/retrieval/P2_SCHEME_A.md`。
- 远程试验报告为 `evaluation/retrieval/reports/retrieval_pilot_v0_p3_remote_rerank.md`、同名 JSON 和 `_trace.jsonl`。
- 当前 reranker 实现位于 `backend/app/services/retrieval/p2_rerank.py`，远程 Provider 位于 `backend/app/services/retrieval/remote_providers.py`。
- 当前配置使用 Qwen3-Reranker-4B，P2 候选池大小为 12，最终输出 top-6。
- Pilot 只有一个合成项目、15 条 query 和自动金标。结论只能针对这组回归样本。

## 工作步骤

1. 对照同一 query 的 P2 Scheme A 与 `p2_rerank` trace，列出 P2 候选顺序、最终 rerank 顺序及候选标识。若 trace 没有完整保留候选池，使用当前固定配置离线重建 P2 top-12，并注明重建方法和配置 hash。
2. 对 `r17` 的每个漏召回证据组核实金标对应候选是否进入 P2 top-12。若未入池，归类为候选召回问题，说明 reranker 无法修复该类失败。
3. 对进入候选池但跌出 top-6 的证据，核查原始 reranker 分数、分数方向、稳定排序、分组/多样性后处理以及最终截断顺序。
4. 核查 query 拼接字段和 passage 输入。确认 `requirement.name`、`description`、`source_text` 的实际内容与顺序，检查 `max_passage_chars=1200` 是否截断了决定性证据或表格上下文。
5. 检查 Provider 响应映射是否保持每个 score 与原候选顺序一一对应，确认 API 分数按预期降序排序。结合单元测试判断是否存在可复现的接口或排序错误。
6. 只在发现明确实现缺陷时提出最小修复。修复不得改变 P2 默认检索配置。若修复会改变排序行为，使用本地假 Provider 或已保存分数复跑现有 pilot，不得调用远程 API。

## 不在本任务范围内

- 不新增模型、不调模型 instruction、不扫描候选池大小或参数网格。
- 不执行新的远程请求，不使用真实材料。
- 不改 P2 检索策略或生产默认 Provider。
- 不因本 pilot 指标变化作生产质量结论。

## 交付物

新增 `docs/retrieval/P3_REMOTE.md`，包含：

- 检查范围、代码版本或配置 hash、复核方法；
- 每个指定 query 的 P2 候选是否包含金标、P2 rank、reranker rank 和最终 top-6 结果；
- 根因分类及证据；
- 是否发现实现缺陷。若有，列出最小修复、修改文件和本地复核结果；若没有，明确建议停止在当前 pilot 上继续调 reranker；
- 结论边界和仍无法判定的部分。

报告不得包含 API key、完整候选原文或其他敏感值。

## 验收标准

- `r17` 的每个漏召回证据组都能明确归类为“未进入候选池”或“进入候选池但排序/截断失败”。
- 结论能由报告/trace 或注明的离线重建复现，不以猜测代替证据。
- 说明是否有实现级问题，并给出支持该判断的具体代码路径或测试证据。
- 无远程 API 调用、无生产默认行为变更。

## 完成后汇报

回复报告路径、核心根因、是否需要最小修复，以及后续建议。若改了代码，列出文件和运行的定向测试。
