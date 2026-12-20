# EXP-04 要求提取、证据匹配与规则判断最小验证

本目录验证一条最小垂直链路：**合成招标页 → 结构化原子要求 → 企业材料证据召回 → 匹配状态 → 确定性规则风险**。

> **数据真实性声明**：全部输入均为本目录自建的合成 fixture（`fixtures/` 中 `is_synthetic: true`）。企业名称、证书编号、金额、人员均为虚构，不冒充真实材料。当前没有可用的真实模型配置，所有输出由确定性 `MockProvider` 生成（`provider: "mock"`，`provider_detail: "deterministic_heuristic_mock"`），**不是 LLM 实测结果**。

## 目录

```text
experiments/ai_matching/
├── README.md
├── DELIVERY.md          # 交付说明（10 项统一要求）
├── EVALUATION.md        # 小样本评测结果、失败案例与原因归类
├── requirements.txt
├── fixtures/
│   ├── parsed_tender.json     # 4 页合成招标文件（16 个编号条款）
│   ├── company_materials.json # 7 份合成长/短企业材料（10 个页面片段）
│   └── golden_cases.json      # 人工确认的 17 条微型 golden set
├── prompts/
│   ├── extract_requirements_v1.txt
│   └── match_evidence_v1.txt
├── src/
│   ├── schemas.py       # Pydantic 严格 Schema
│   ├── extract.py       # Mock 离线启发式提取（复合条款拆原子）
│   ├── retrieve.py      # 关键词/领域词表内存召回
│   ├── rules.py         # 确定性规则：证书有效期、企业名称、金额阈值
│   ├── match.py         # Mock 匹配、状态推导、证据落地校验
│   ├── providers.py     # MockProvider + 可选 OpenAI 兼容 Provider（未实测）
│   ├── pipeline.py      # 一键生成 requirements/matches/risks
│   └── evaluate.py      # 对比 golden set 计算小样本指标
├── tests/               # pytest（43 个测试）
└── outputs/
    ├── requirements.json
    ├── matches.json
    ├── risks.json
    ├── run_metadata.json
    └── evaluation.json
```

## 快速运行

环境：Python 3.14.6、pydantic 2.13.4、pytest 9.0.3（仅这些直接依赖，无向量库/数据库/外部服务）。

```bash
cd experiments/ai_matching
python3 -m src.pipeline --evaluate
python3 -m pytest -q
```

`python3 -m src.pipeline --evaluate` 会从 `fixtures/` 重新生成 `outputs/requirements.json`、`matches.json`、`risks.json`、`run_metadata.json` 和 `evaluation.json`，并打印评测摘要。

### 可选真实模型调用（本轮未配置、未验证）

通过环境变量读取配置，不提交、不打印 Key：

```bash
export AI_MATCHING_PROVIDER=openai_compatible
export AI_MATCHING_API_KEY="..."
export AI_MATCHING_MODEL="..."
export AI_MATCHING_BASE_URL="https://api.openai.com/v1"   # 可选
export AI_MATCHING_TIMEOUT=30                              # 可选
export AI_MATCHING_MAX_RETRIES=2                           # 可选，首次之外的有限重试次数
python3 -m src.pipeline --provider openai_compatible --out-dir outputs/real
```

真实模型输出保存到独立目录（默认 `outputs/real/`），不与 Mock 输出混存；未通过 JSON/Schema 校验的输出不会静默接受，失败会重试有限次数并写入 `extraction_errors.json`。本轮环境没有模型配置，**未执行真实模型调用，相关指标为“未验证”**。

## 关键约束

- 所有要求/匹配/规则输出均经过 `src/schemas.py` 的 Pydantic 校验；非 `missing`/`pending_review` 结论必须带证据，冲突/过期/部分匹配/待复核必须 `requires_human_review=true`。
- `missing` 仅表示当前材料集中没有找到证据，不表示企业实际不具备资格。
- 证据引用必须逐字出现在被引页面中；`match.enforce_evidence_grounding` 会二次校验，无法定位的引用被丢弃并将结论转 `pending_review`。
- 日期、金额、企业名称由 `src/rules.py` 确定性计算，不交给模型。
