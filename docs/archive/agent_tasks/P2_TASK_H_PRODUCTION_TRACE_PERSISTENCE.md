# Agent 任务书 H：生产检索诊断 trace 持久化

## 可直接派发的任务

请为 P2 Scheme A 设计并实现最小只读生产检索诊断持久化，让后续监控可以关联每个项目、分析任务和 requirement 的检索候选与配置身份。优先复用当前 `RetrievalTrace` 和 `AnalysisDiagnostics`，避免改变检索行为。设计必须不保存完整 query 原文、候选 passage、招投标材料摘录或凭据。

本任务针对线上监控工程能力。它不阻塞基于现有离线 trace 的 P2 评测与案例复核。若仓库缺少数据保留、访问权限或敏感字段的明确决策，应先写清依赖与最小设计，不自行引入原文存储或长期保留规则。

## 背景与输入

- 监控指标和字段缺口见 `docs/retrieval/QUALITY_MONITORING.md` 第 1、5、7 节。
- 检索 trace 生成位于 `backend/app/services/analysis/retrieval.py`。
- 分析调用路径位于 `backend/app/services/analysis/matching.py`、`backend/app/services/analysis/engine.py` 及相关 worker/API。
- 当前 `analyze()` 丢弃部分进程内诊断，生产路径没有持久化逐 requirement `RetrievalTrace`。
- P2 本地诊断与 P3 远程 Provider 外发授权分离。记录 trace 不得改变或扩张任何数据外发许可。

## 工作步骤

1. 画清现有一次分析的调用链和事务边界，确认 trace/diagnostics 当前在哪里产生、丢弃、重试或重复执行。
2. 提出并落实最小持久化结构，至少关联 `project_id`、`job_id`/analysis ID、`requirement_id`、时间、检索配置身份和逐 requirement trace。
3. 保存可支持监控的候选定位与有限诊断字段，例如 `document_id`、页/块 ID、rank、分数摘要、过滤/回退/截断计数和候选数。禁止保存 query 原文、passage 原文、OCR 全文、完整证据摘录或 API 凭据。
4. 记录清楚且可区分的 `retrieval_policy_hash`、`retrieval_config_hash`、`implementation_sha256`/发布版本、`top_k`、`min_score`、`facts_summary` 开关及事实版本。若某字段在当前代码无法可靠取得，标记缺失原因，不填假值。
5. 为引用回查诊断保存结构化计数和稳定原因码，包括 proposed/dropped 数及受影响 match 的关联。不要把中文 `reasoning` 文本作为机器统计接口。
6. 保障事务失败不会改变检索或分析结果；按现有架构选取失败策略并记录。诊断写入失败时不得伪装成成功持久化，也不得无界重试影响主链路。
7. 增加迁移、模型、存取接口和最小权限/生命周期说明。只实现仓库已有基础设施能支持的访问控制；保留期或授权范围没有依据时，明确列为部署前决策，不擅自长期保存。
8. 编写定向测试或 mock 验证关联正确、重复任务幂等/可识别、诊断写入失败隔离、字段不含原文，以及配置变化能正确分 cohort。
9. 以 `docs/retrieval/QUALITY_MONITORING.md` 的指标为依据，更新生产字段映射和剩余缺口。不要在本任务中实现自动调阈值或自动改排序。

## 不在本任务范围内

- 不修改检索排序、阈值、过滤、候选选择或 P2 默认配置。
- 不调用远程 Provider，不增加数据外发行为。
- 不保存完整 query、材料原文、OCR 文本或长文本证据引用。
- 不构建完整监控 dashboard、自动周报服务或自动阈值调节系统。
- 不把 trace 落库完成等同于真实评测标签、许可或统计充分性已满足。

## 交付物

- 生产检索诊断持久化的实现及必要数据库迁移；
- 字段/schema 说明、事务/失败处理和数据生命周期说明；
- 定向测试及其运行结果；
- 更新 `docs/retrieval/QUALITY_MONITORING.md`，标明已落地字段、尚缺字段和指标可用性；
- 如权限/留存/失败策略缺少仓库依据，附具体待决项及其影响，不写入未经确认的产品政策。

## 验收标准

- trace 能关联到准确的项目、分析任务和 requirement，配置身份可以区分。
- 持久化诊断不包含 query/passages 原文、API key 或完整证据摘录。
- 写入失败或重复执行不会静默污染分析结果或混淆 trace。
- 引用拒绝原因可结构化统计，且能关联到受影响 match。
- 无排序/阈值/Provider 默认行为变化，无远程调用。
- 字段映射能支持离线监控方案需要的统计，未支持项有明确说明。

## 完成后汇报

回复迁移和实现文件、字段列表、失败与重试语义、定向测试结果、尚待产品/运维确认的保留或访问决策。
