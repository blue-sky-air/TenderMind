# Agent 任务书 G：P3 远程 Provider mock 可靠性补齐

## 可直接派发的任务

请检查并补齐远程 embedding 和 reranker Provider 的零额度 mock/单元测试覆盖，重点验证响应异常、重试、回退和统计行为。只允许用 mock transport、假响应或本地 fixture，不得发起任何远程请求。本任务目的是在考虑下一次合成远程试验前发现实现缺陷，不代表 Provider 生产 SLA。

## 背景与输入

- 远程 Provider 实现在 `backend/app/services/retrieval/remote_providers.py`。
- 检索器和回退逻辑见 `backend/app/services/retrieval/`、`backend/app/services/analysis/retrieval.py`。
- 现有测试包括 `backend/tests/analysis/test_p3_remote_providers.py`、`test_p2_rerank.py`、`test_p3_hybrid_retrieval.py`。
- 缺口和测试矩阵见 `docs/retrieval/P3_REMOTE.md` 第 5、7 节。
- 远程开关默认关闭。不要改为默认开启。

## 工作步骤

1. 盘点现有测试，列出 embedding 与 reranker 两条路径的覆盖情况和重复用例。
2. 用 mock 验证 5xx 的重试成功和耗尽、429 的重试成功和耗尽、超时、非重试 4xx、无效 JSON/类型和缺字段响应。
3. 覆盖 embedding 返回条数不匹配、缺失/重复 index、零向量或维度不一致；覆盖 reranker 缺失/重复 index、缺失或非法 score、响应映射错位等异常。
4. 覆盖部分批次失败时的成功/失败/token/request 统计语义，确认统计口径与报告一致。
5. 验证 Provider 失败时检索安全回退到 P2 结果，项目隔离不变，错误信息不含 API key、query 原文或 passage 原文。
6. 检查 `Retry-After` 当前行为。若当前未支持，测试应固定并记录现状，不能仅为“通过测试”擅自改变退避策略；如需实现修复，先证明它是已定义需求并做最小修改。
7. 检查长文本/超长候选池边界和 provider stats 的并发访问。并发覆盖只用本地 mock，不以此宣称真实 provider 吞吐能力。
8. 修复仅限清晰、可复现的实现缺陷。保持生产开关、模型选择、默认配置和 P2 fallback 行为不变。

## 不在本任务范围内

- 不调用任何远程 Provider，包括合成数据远程试验。
- 不新增模型或供应商，不比较模型质量，不调 reranker instruction/权重。
- 不修改 P2 Scheme A 的默认行为或打开远程开关。
- 不将 mock 延迟、错误率或并发结果称为 Provider SLA。
- 不发送真实材料或访问生产凭据。

## 交付物

- 对应的 mock/单元测试更新；
- 若发现缺陷，提供最小代码修复和根因说明；无缺陷时保持实现不变；
- 更新 `docs/retrieval/P3_REMOTE.md`，列明覆盖新增项、剩余缺口和 mock 能证明/不能证明的结论；
- 定向测试运行结果，明确没有任何网络请求。

## 验收标准

- 关键异常路径至少覆盖成功重试、重试耗尽、安全失败和检索回退。
- 测试结果稳定，不依赖真实网络、Provider 账号或外部额度。
- 错误响应和日志断言确认不泄露密钥或材料原文。
- partial batch 与 usage/statistics 口径有明确断言。
- 远程开关仍默认关闭，P2 默认检索路径没有变化。
- 任何代码修复都由定向测试覆盖，并说明兼容性影响。

## 完成后汇报

回复改动文件、覆盖场景、定向测试结果、发现的实现缺陷和遗留风险，并确认全程无网络调用。
