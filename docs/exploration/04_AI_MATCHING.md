# EXP-04：要求提取、证据匹配与规则判断最小验证

## 1. 任务目标

用一个小型垂直实验验证“招标要求提取 → 企业材料理解 → 证据召回 → 匹配状态 → 规则风险”是否可行，重点观察失败模式和证据可靠性。

建议分支：`explore/ai-matching`

独占目录：`experiments/ai_matching/`

本任务不是完整 AI Analysis Engine，不搭数据库、不引入重型 Agent 平台、不实现正式 API。

## 2. P0 范围

### 2.1 结构化要求提取

- 从一份招标文件的少量页面或解析 JSON 中提取 10–20 条要求。
- 区分 qualification、business、technical、scoring、submission。
- 复合要求拆成原子项，保留连续原文、物理页码和强制性。
- 建议性评分项不能误判为强制资格条件。
- 所有模型输出使用 Pydantic 或等价 Schema 校验；失败时记录，不静默接受任意 JSON。

### 2.2 企业材料与匹配

- 使用至少 5 份短合成材料或结构化片段。
- 采用最简单可行的召回方式，先用关键词/字段过滤或内存向量即可。
- 输出 `matched`、`missing`、`partially_matched`、`mismatch`、`expired`、`pending_review` 中的适当状态及证据引用。
- `missing` 只代表当前材料未找到证据。
- 每个非缺失结论引用 `document_id`、`page_number`、`source_text`；无法给出有效证据时转人工复核。

### 2.3 独立规则检查

至少实现两类确定性规则，建议优先：

1. 证书有效期与指定基准日期的比较。
2. 企业名称一致性，或项目金额/日期阈值比较。

规则输入、结果和原因单独保存。LLM 可辅助解释，但不得替代日期、金额等确定性计算。

### 2.4 小样本评测

建立一个人工确认的微型 golden set，至少包含：正常匹配、材料缺失、部分证据、明确冲突和证书过期。报告：

- 要求提取条数及人工抽查发现的问题。
- 引用页码/原文正确数与总数。
- 匹配状态正确数与总数。
- 无证据结论数量。
- 规则判断正确数与总数。

小样本结果只描述该样本，不外推成产品准确率。没有真实运行就写未评测。

## 3. 模型与 Mock 约定

- Prompt 独立存放并带版本标识，不散落在业务逻辑中。
- 通过环境变量读取模型配置，不提交或打印 API Key。
- 如果环境已有可用模型配置，可做小样本真实调用，记录模型名、调用次数和可获得的 token/成本数据。
- 没有模型配置时使用明确标记的录制 fixture/Mock Provider，以测试流程和 Schema；Mock 结果不得称为模型实测。
- 外部调用需有超时和有限重试，但不为本实验构建复杂通用框架。

## 4. 建议目录与输出

```text
experiments/ai_matching/
├── README.md
├── DELIVERY.md
├── EVALUATION.md
├── fixtures/
│   ├── parsed_tender.json
│   ├── company_materials.json
│   └── golden_cases.json
├── prompts/
├── src/
├── tests/
└── outputs/
    ├── requirements.json
    ├── matches.json
    └── risks.json
```

共享种子数据未就绪时，先使用本目录合成 fixture。若读取 EXP-03 输出，只读取，不修改对方目录；适配问题记录到交付文档。

## 5. 匹配输出最低结构

```json
{
  "requirement_id": "R001",
  "status": "matched",
  "reasoning": "仅基于所引证据的简短说明",
  "evidence": [
    {
      "document_id": "material_001",
      "page_number": 1,
      "source_text": "实际材料原文"
    }
  ],
  "rule_results": [],
  "requires_human_review": false,
  "provider": "mock"
}
```

输出可增加字段，但不能省略证据、人工复核标记和真实/Mock 来源。`reasoning` 不能包含输入材料中不存在的资质或事实。

## 6. 验收标准

1. 一个命令可以从 fixture 生成结构化要求、匹配和风险结果。
2. Schema 校验、空检索结果、无效模型输出和至少两类规则有实际测试。
3. 人工检查 golden set 的证据页码与原文，结果和失败案例写入 `EVALUATION.md`。
4. 对至少一个失败案例做原因归类：解析、提取、召回、语义判断、规则或标注问题。
5. Mock 与真实模型结果分开保存和报告，不混算指标。
6. `DELIVERY.md` 说明复现命令、模型/依赖版本、实际指标、成本、局限和建议的最小集成路径。

## 7. 非目标与可选 P1

本轮不做：完整 RAG 平台、PostgreSQL/pgvector、自主多步 Agent、完整风险库、报告生成和全量标注。

只有协调者追加时才做：真实 Embedding 对比、更多模型对照、扩大评测集、LangGraph 对比或接入 EXP-05。
