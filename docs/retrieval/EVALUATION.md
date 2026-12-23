# 检索评测规范（P0）：评测集建设与标注执行

> 本文档是检索评测集的唯一规范来源（原 `docs/P0_RETRIEVAL_EVALUATION_PLAN.md`，2026-12-23 仓库清理合并；数据集与工具操作速查见 `evaluation/retrieval/README.md`）。人工双盲升级 v1 的未完成项由 `docs/agent_tasks/NEXT_TASK_01_REAL_RETRIEVAL_CASES.md` 承接，不在本规范内重复跟踪。

- 状态：执行稿，按 `retrieval_pilot_v0` 基线调整后的推进方案
- 适用范围：TenderMind 当前招投标分析产品中的“招标要求 → 企业材料证据”检索
- 目标读者：产品/业务标注负责人、评测集维护者、检索开发者和质量复核者
- 版本：v1.0

## 1. P0 目标

P0 的当前交付目标是建立可运行、可复现的检索诊断和回归基线，支持轻依赖检索与效果优先检索继续开发。完整人工双盲金标集作为按需补充的质量支线，不作为 P2/P3 的启动条件。评测材料要逐步帮助回答以下问题：

1. 对一条招标要求，正确证据是否进入检索候选集？
2. 正确证据在候选中的位置是否足够靠前？
3. 检索结果是否被错误材料、无关模板文字或重复片段挤占？
4. 检索是否正确处理缺失证据、材料类型误标、OCR 近似错误和跨文档冲突？
5. 检索改进是否减少错误 `missing`，同时保持引用可回查、项目隔离和成本可控？

当前已有 `retrieval_pilot_v0` 自动金标、检索 trace、评测工具和基线报告。该 pilot 作为受控合成回归集，不作为生产准确率证明。接下来的主线是复核 pilot 暴露的具体错误、改进检索并保持同集回归。人工评测支线只补关键错误案例、系统分歧或方案取舍所需的样本。P0 不以端到端 LLM 匹配状态作为检索金标。

### 当前决策

- **主线继续推进**：检索过滤、召回和排序诊断，方案 A 轻依赖改进，方案 B 效果优先原型对比，以及自动 pilot 回归。
- **人工标注转为支线**：暂不建设 6–8 个项目、80–120 query 的完整双人金标集。盲标工作表和标注应用保留，按触发条件小批使用。
- **结论范围**：pilot 可比较同一合成控制用例上的代码变更，不能据此宣布真实生产 Recall、跨项目泛化或上线达标。
- **恢复条件**：当 A/B 方案结果接近、错误原因无法由代码 trace 判断、真实样本与自动金标明显冲突，或关键强制项存在无法量化的漏检风险时，启动聚焦式人工复核。

## 2. 现有资产与缺口

### 2.1 可复用资产

- `data/seed/annotations/tender_001/requirements.json` 有 25 条要求与招标原文位置，可复用为检索 query 的起点。它目前是一名执行者整理的要求标注，尚未由第二位领域标注者独立复核。
- `data/seed/annotations/tender_004/requirements.json` 有 15 条要求，但相关真实文件许可、原文可用性和复核状态应逐条确认后再纳入对外或共享评测。
- `data/seed/materials/synthetic/` 有 9 份明确标记的合成材料，覆盖营业执照、认证、业绩、人员、财务和技术参数，并包含有效、过期、过时、名称冲突和参数不足等变体。可用于受控测试和规则型难负例。
- `data/seed/tenders/manifest.json` 有多个招标文件元数据。原始 PDF 在本地时可作为扩充候选；每份样本的 SHA-256 和外发许可需记录。
- `evaluation/parsing/` 已有解析输出和 25 条原文回查记录，可用于确认解析层证据定位是否成功，不能直接代表检索召回表现。
- `evaluation/ai_matching/` 的 `readiness.json` 和真实模型报告可提供历史分析基线。当前报告的 10 个匹配案例和单次运行不足以成为检索排序基准。

### 2.2 关键缺口

1. 现有要求标注没有覆盖完整企业材料池中的相关/不相关证据关系。
2. 现有材料较少，且多个合成文件是针对特定用例生成，不能代表生产材料分布。
3. 缺少 query 到多处支持证据的关系标注。招标要求可能由多份材料共同满足，单个证据片段未必完整。
4. 缺少明确的已判定无关文档、难负例和未判定文档区分，无法可靠计算精确率类指标。
5. 缺少按要求类别、材料类型、表格/文本、OCR 状态、跨文档关系分层的报告。
6. 真实原件的许可和数据外发限制使得“在共享环境运行评测”与“本地读取评测”必须区分。

## 3. P0 样本范围

采用两层数据集，主评测集与压力测试集分开报告。所有数量是 P0 建议目标，可在业务确认后收缩或扩充。样本不足时报告实际数量，不复制样本凑指标。

### 3.1 主评测集目标

| 维度 | P0 建议目标 | 说明 |
|---|---:|---|
| 独立招标项目 | 6–8 个 | 至少覆盖货物、工程/服务、软件/技术、评分表格密集场景 |
| 检索 query | 80–120 条 | 每条 query 对应一个原子要求。多条件要求先按现有业务拆分原则判断是否拆成多个 query |
| 企业材料 | 30–50 份 | 合成材料与可合法本地使用的真实/公开材料混合；记录来源、版本和许可 |
| 正相关 query | 至少 50 条 | 有一处或多处有效证据；覆盖单文档与多文档支持 |
| 无相关证据 query | 20–30 条 | 需通过完整材料池检查确认。只凭“当前标签没找到”不能判为无证据 |
| 跨文档/多证据 query | 至少 15 条 | 至少需要 2 处证据或需要比较不同文件中的同一主体/事实 |
| 每类关键业务要求 | 至少 8 条 | 资格、商务/财务、税社保/信用、认证资质、业绩、人员、技术/参数；允许一条属于多个分析标签 |
| 表格主证据 | 至少 15 条 | 记录解析块类型及表格行完整性 |
| OCR/低质量解析样本 | 至少 10 条 | 主评测集若无许可合适样本则移入压力测试集，不伪装为常规文本 PDF 表现 |

初始种子可先以 `tender_001` 25 条要求和 9 份合成材料建立小型试标集。此批只用于流程演练、标注工具和指标脚本校验。达到主评测集目标前，报告标题必须标注“小样本开发基线”，不用于方案上线定论。

### 3.2 压力测试集

压力测试集用于暴露边界问题，单独出结果，不和主评测集混算：

- OCR 容错：`O/0`、`I/1`、全半角、空白、断行、连字符、中文数字与阿拉伯数字表达差异。
- 表格结构：跨行/跨列、缺单元格、表格标题与表格值分离、同页多个表格、相邻解释段落。
- 词面差异：同义表达、简称/全称、行业表达、跨章节引用和要求名与证据名称不一致。
- 难负例：过期证书、证书范围不匹配、相似但不同项目合同、同名不同信用代码、相同参数名称但值/单位不满足、模板声明无实际附件。
- 范围边界：其他项目材料、错误企业材料、材料类型错误标注、已删除或旧版本文档。
- 负例封闭性：同一项目材料池中经过审阅确实没有相关证据的要求。

合成变体应记录父样本及改动字段。由生成器按预期改动自动构成的样本，只能检验相应规则/检索行为，不能作为独立自然样本扩大总体准确率分母。

### 3.3 纳入和排除

纳入：属于 TenderMind 支持的 PDF 招投标材料；能够保存文档来源/许可元数据；可取得解析文本或明确标注 OCR 质量；证据可以落到物理页和稳定 block。

排除或隔离：无法确认使用权的真实文件；无法合法共享的个人/敏感信息；缺失原件且引用不可回查；无法确认项目/企业归属；只有模型输出、没有原文证据的样本。排除项保留排除原因统计，不应悄然从数据清单中消失。

### 3.4 数据集切分

- 以招标项目/项目材料包为单位切分，禁止同一项目、同一招标文件的要求分别进入开发集和留出集。
- 建议 v1 采用 60% 开发集、20% 验证集、20% 留出集。项目总数少时使用按项目分组的交叉验证，并把每折的项目 ID 写进版本清单。
- 合成材料的同一事实模板及其变体必须放在同一个 split，防止近重复泄漏。
- OCR 改写版和原始版必须同组。只允许检索开发者访问开发/验证标注；留出集标签由评测负责人保管，调参期间只发布汇总结果。
- 如果 P0 阶段不足 6 个独立项目，不将 split 称为统计独立的留出测试，只报告项目级交叉验证和定性错误分析。

## 4. 标注对象与单位

评测采用四类对象：

1. **Query**：一条可独立检索的招标要求，带原始要求文本和业务范围。
2. **Document**：项目材料池中的一个企业材料文档，带材料类型、来源和许可元数据。
3. **Evidence span**：一个或多个连续解析 block/表格行组成的原文证据，能回查 document、物理页和 block IDs。
4. **Query–evidence judgment**：该证据对于该要求的相关性与作用。不同证据可以分别判断，同一 query 可以关联多个证据组。

**检索主指标的候选单位是 evidence group**，但运行时保留原始 block 级来源。一个 evidence group 可以由同一页连续 block、同一表格中同一逻辑行，或多页/多文件共同构成。若多处原文各自独立支持要求，分别建立 evidence group。若必须组合才成立，应建立一个 group 并标记 `joint_support=true`。

## 5. 标注规范

### 5.1 Query 标注字段

每条 query 至少填写：

- `query_id`：稳定、不可复用 ID，例如 `rq_tender001_001`。
- `project_id`、`tender_document_id`、`tender_sha256`。
- `requirement_id`：已有要求 ID 可沿用，但要新增独立 query ID 避免修改旧 ID。
- `requirement_text`：完整原子化业务要求，不允许标注者改写成答案线索。
- `source_text`、`source_page_number`、`source_block_ids`：招标要求的原文证据定位。
- `category`、`mandatory`、`package_scope`、`condition`：来自已有 Schema 的字段或其明确映射。
- `expected_material_types[]`：可能包含的材料类型。可以多选，不能作为唯一检索范围。
- `search_aliases[]`：仅记录明确的缩写、同义词和单位等价形式。别名应标来源和批准状态，不把标注者猜测直接当规则。
- `query_group_id`：同一个原始要求拆出的子要求用共同组 ID 连接，用于防止 split 泄漏和汇总。
- `annotation_status`：`draft`、`adjudicated`、`excluded`。
- `annotator_ids`、`reviewer_id`、`annotation_version`。

Query 文本只包含分析时实际可用的信息。若生产检索输入包括要求名、描述和招标原文，则离线 query 也按相同字段构造。不得加入后验已知的公司名、证书编号或答案词，除非这些信息在招标要求中确实出现。

### 5.2 证据相关性等级

每个 query–evidence group 标一个等级：

| 等级 | 标签 | 定义 | Recall 计分 |
|---:|---|---|---|
| 3 | `decisive` | 直接提供该要求判断所需的核心事实/响应，来源主体与范围相符。可能是满足证据，也可能是明确不满足/过期/冲突证据 | 计为相关，关键证据 Recall 单独统计 |
| 2 | `supporting` | 提供必要上下文或联合证据，但单独不足以完成判断 | 计为相关 |
| 1 | `contextual` | 主题相关，可帮助定位/解释，但不支持结论所需事实 | 主指标不计相关，单独统计噪声 |
| 0 | `irrelevant` | 与要求无实质关系，或只包含词面重合/通用模板 | 不相关 |

另设 `decision_polarity`，不混入相关性等级：

- `supports`：支持满足/符合方向。
- `contradicts`：支持不满足、过期或数值冲突方向。
- `mixed`：同一 evidence group 内同时存在支持与冲突信息，需要保留全部片段。
- `unknown`：证据存在但不足以判断方向。

检索任务的目标是找出与要求判断相关的证据，故等级 3 的反向证据仍是相关证据。不得因其会导致 `mismatch` 或 `expired` 而标成负例。

### 5.3 “无证据”与负例

- `no_relevant_evidence_in_pool` 只在当前项目材料池已冻结并完整检查后使用，表示池内没有等级 2/3 的证据。
- 此状态表达“当前评测材料池未发现”，不能解释为企业不具备资格。
- 该 query 需两位标注者完成材料池审阅，第三人或领域负责人仲裁后才能成为可靠负例。
- 对一个有正证据的 query，经过审阅确认无关的文档可标为 `irrelevant`；未审阅文档标 `unjudged`，不可按负例处理。
- 检索运行中的未标注文档/片段仍按 `unjudged` 处理。计算 nDCG 或 precision 时需使用 judged pool 标记并报告覆盖率，避免把未标注候选当作错误候选。
- 建立难负例时写明具体不匹配原因：`wrong_entity`、`wrong_scope`、`expired` 若对该条件不构成相关、`wrong_time_period`、`wrong_value_or_unit`、`wrong_certificate_scope`、`similar_project`、`template_only`、`keyword_overlap_only` 等。若难负例本身能决定要求不满足，则它属于等级 3 证据，不是负例。

### 5.4 Evidence 定位与范围

每个 evidence group 至少包括：

- `evidence_id`、`group_id`、`document_id`、`document_sha256`。
- `page_numbers[]`、`block_ids[]`，块 ID 按阅读顺序排列。
- `quote`：取自解析原文的连续文本。多段不连续文本使用多个 `spans`，不可用省略号伪装连续引用。
- `span_type`：`text`、`table_row`、`table_cells`、`multi_block`、`cross_page`、`cross_document`。
- `table_coordinates`：若是表格，记录页面、表格 block、行号及相关列/单元格定位；字段按当前 parser 能力允许为空。
- `quality_flags[]`：如 `ocr_suspected`、`table_warning`、`split_line`、`bbox_missing`、`low_text_quality`。
- `joint_support`：是否需要同 group 中多片段联合才能成立。
- `annotation_note`：说明如何支持或反驳要求，避免只记录关键词相同。

引用定位以系统当前解析版本为准，并同时保存原 PDF 的 SHA-256。解析版本改变导致 block ID 变化时，由新证据映射版本建立对应关系，不覆盖旧标注。

### 5.5 多文档和跨文档标注

当要求需要多个材料共同支持，或要求检查材料之间一致性时：

- 给每个 document span 单独建立 evidence item，并通过 `evidence_group_id` 组合。
- 记录 `relation_type`：`joint_support`、`same_entity_check`、`cross_document_conflict`、`corroboration`、`temporal_update` 或 `none`。
- 对主体字段分别标原始值和标准化值，并记录信用代码/名称等匹配依据。名称相似不能单独证明同一主体。
- 冲突双方都标证据，不能只标“冲突结论”。记录冲突字段、值、单位/期间、主体和适用日期。
- 对跨项目文件明确标 `wrong_project` 或 `wrong_scope`。跨项目材料可作为难负例，只有招标要求允许引用该类历史业绩时才可能成为相关证据。

### 5.6 OCR、表格和归一化

- `quote` 保留解析文本原样，包括 OCR 错字和全半角差异。另可记录 `normalized_for_search`，只用于检索匹配，不替代原文。
- 标注 OCR 变体类型并注明解析器、版本、模式。原始 PDF/图像若不允许共享，数据集只保存 hash 和受控本地路径。
- 数字、证书编号、统一社会信用代码、单位、日期范围不做自动纠错。标注者可记录人工确认的规范值，但必须保留原文并写入变换理由。
- 表格行需要足够列标题上下文才能解释时，将列头与行一同放入 evidence group。不能只标单个数值单元格而丢失其含义。
- bbox 缺失或 table warning 不影响文本相关性标签，但必须保留质量 flag，并在可定位性指标中单列。

## 6. 标注流程和人员复核

### 6.1 角色

以下标注角色与流程仅在人工评测支线启动时使用，不构成检索开发的固定前置依赖。

- **数据管理员**：维护 manifest、hash、许可、项目切分和访问边界。
- **标注员 A/B**：独立查看同一批 query 和材料池，互不可见对方标签与检索系统排名。
- **仲裁员**：招投标/材料审核熟悉者，处理相关性等级、证据范围、无证据结论的分歧。
- **检索负责人**：提供冻结版本的候选输出并处理技术定位问题，不修改金标。

### 6.2 标注步骤

1. **登记样本**：为项目、招标 PDF、材料 PDF 记录来源、SHA-256、页数、语言、数据来源、合成标志、可共享范围和外发策略。
2. **解析冻结**：运行指定 parser/provider/version，保存解析版本摘要。变更解析器时创建新评测版本或明确兼容映射。
3. **建立 query 清单**：从已人工确认的招标要求中选取原子要求，校验 query 字段确实会在生产分析中可用。
4. **材料池冻结**：明确每个 query 可检索的项目材料列表，列出全部 document ID。禁止标注完成后临时添加材料而不改数据集版本。
5. **盲标候选证据**：A/B 在不查看当前检索排名的条件下浏览材料池，标注所有潜在证据、相关性等级、极性、定位和无证据状态。
6. **自动校验**：检查每个 quote 与原始解析 block 连续匹配、block/page/document/hash 对齐、引用无越界和必填字段完整。
7. **一致性计算**：对相关性等级计算加权 Cohen’s kappa（两人）或 Krippendorff’s alpha（缺失/多人情况）。对是否存在任何等级 2/3 证据和证据定位分别算一致率。
8. **仲裁**：等级 3 vs 0/1、正证据 vs 无证据、主体/项目范围、表格数值/单位、跨文档冲突均必须仲裁。其余等级分歧按仲裁规则处理或保留 `uncertain`，不可强行压成确定标签。
9. **封存金标**：仲裁后的标签以只读版本发布；记录未解决争议、排除项和标签变更历史。
10. **运行系统评测**：固定 parser、retrieval config 和候选深度，生成带版本和参数的结果。评测报告同时包含统计指标、判断覆盖率、质量 flags 和错误案例。

### 6.3 P0 一致性门槛

- 关键证据存在性（是否至少一组等级 2/3）两人原始一致率建议达到 90%。
- 相关性等级加权 Cohen’s kappa 建议不低于 0.70。低频类别同时报告原始一致率和分歧样例，不单凭 kappa 通过。
- evidence span 的 document/page 定位一致率建议不低于 95%。
- 未达到门槛时先修订定义并重标争议类别，不通过增加第三人多数票掩盖规范歧义。

这些是一轮标注质控建议值；业务可调整，但应在查看方案 A/B 结果前冻结。

## 7. 数据格式和目录建议

新数据放在 `evaluation/retrieval/`，不修改只读的 `data/seed/` 标注。原始真实 PDF 与敏感原文仍遵守既有 `.gitignore` 和许可限制。

```text
evaluation/retrieval/
├── README.md
├── schema/
│   ├── manifest.schema.json
│   ├── queries.schema.json
│   ├── judgments.schema.json
│   └── splits.schema.json
├── datasets/
│   └── retrieval_v1/
│       ├── manifest.json
│       ├── queries.jsonl
│       ├── documents.jsonl
│       ├── judgments.jsonl
│       ├── splits.json
│       ├── disagreements.jsonl
│       └── exclusions.jsonl
├── tools/
│   ├── validate_dataset.py
│   ├── export_parser_blocks.py
│   └── evaluate_retriever.py
└── reports/
    └── retrieval_v1_baseline.md
```

### 7.1 manifest 示例

```json
{
  "dataset_id": "retrieval_v1",
  "schema_version": "1.0.0",
  "created_at": "YYYY-MM-DD",
  "purpose": "offline_evidence_retrieval_evaluation",
  "source_revision": "<git commit SHA>",
  "annotation_guide_version": "1.0.0",
  "parser_profiles": [
    {"provider": "pdfplumber", "version": "<version>", "config_hash": "<sha256>"}
  ],
  "license_policy": "per_document_manifest",
  "split_method": "group_by_tender_project",
  "counts": {
    "projects": 0,
    "queries": 0,
    "documents": 0,
    "evidence_groups": 0,
    "judgments": 0
  }
}
```

`created_at` 和实际版本在建集时填写，不得将占位值提交为正式数据。

### 7.2 query JSONL 示例

```json
{
  "query_id": "rq_demo_001",
  "query_group_id": "req_demo_001",
  "project_id": "proj_demo_001",
  "tender_document_id": "tender_demo_001",
  "tender_sha256": "<sha256>",
  "requirement_id": "req_demo_001",
  "requirement_text": "投标人须提供在有效期内的质量管理体系认证证书。",
  "source_text": "招标要求原文摘录",
  "source_page_number": 12,
  "source_block_ids": ["block_0012_0004"],
  "category": "qualification",
  "mandatory": true,
  "expected_material_types": ["certification", "qualification_certificate"],
  "search_aliases": ["ISO 9001", "质量体系认证"],
  "annotation_status": "adjudicated"
}
```

### 7.3 judgment JSONL 示例

```json
{
  "query_id": "rq_demo_001",
  "evidence_group_id": "eg_demo_001",
  "document_id": "doc_demo_002",
  "document_sha256": "<sha256>",
  "relevance_grade": 3,
  "decision_polarity": "supports",
  "relation_type": "none",
  "joint_support": false,
  "spans": [
    {
      "page_number": 2,
      "block_ids": ["block_0002_0003"],
      "quote": "质量管理体系认证，证书有效期至……",
      "span_type": "text",
      "table_coordinates": null,
      "quality_flags": []
    }
  ],
  "judgment_status": "adjudicated",
  "annotation_note": "证书类型匹配且证书有效期覆盖评审基准日期。"
}
```

无证据状态建议放在 query 层，避免把“没有任何证据”伪造为一条文档判断：

```json
{
  "query_id": "rq_demo_002",
  "pool_status": "no_relevant_evidence_in_pool",
  "pool_document_ids": ["doc_demo_002", "doc_demo_003"],
  "pool_frozen_at": "YYYY-MM-DD",
  "annotator_ids": ["ann_a", "ann_b"],
  "adjudicator_id": "reviewer_1",
  "adjudication_note": "材料池已逐份检查，未找到要求所需的纳税证明。"
}
```

## 8. 指标定义

所有检索指标按 query 先计算，再给宏平均和按业务类别/材料类型/解析质量分层结果。每个报告标明候选深度 K、被标注候选覆盖率和未判定候选比例。

### 8.1 主要指标

- **Evidence Recall@K**：`top-K` 中命中的不同等级 2/3 evidence group 数 ÷ 该 query 全部已标注等级 2/3 group 数。按 query 宏平均。并报告 `decisive Recall@K`，即只统计等级 3。
- **Requirement Success@K**：存在至少一个等级 2/3 证据的 query 中，top-K 是否至少命中一个等级 2/3 group 的比例。对多证据联合场景另报告 `joint support complete@K`，要求同一 joint group 所有必需片段/文档均被召回。
- **MRR**：每条正 query 的第一个等级 2/3 命中排名倒数的宏平均。无证据 query 单独报告，不放入 MRR 分母。
- **nDCG@K**：使用等级 3/2/1/0 分别作为增益等级，但未判定候选不能自动当 0。报告 judged coverage。
- **Pool-level false positive rate**：明确已判定的 top-K 中等级 0 占比。只在 judged 候选覆盖充分的 query 子集上报告。
- **No-evidence false retrieval rate**：已仲裁无证据 query 的 top-K 产生候选数量及其中被判定为误召回的比例。召回系统可以返回候选，但产品结论必须表达“当前材料池未确认到证据”。

### 8.2 诊断指标

- 每 query 返回候选数、去重前后数量、同一文档候选占比、文档覆盖率。
- 候选排名分层：BM25、结构化、向量、RRF/融合、reranker 各通道贡献。
- 各类别和困难切片的 Recall@K、MRR、nDCG、no-evidence false retrieval。
- 引用定位成功率：命中证据的 document/page/block 映射可通过契约回查的比例。目标为 100%。
- 排除诊断：按强词门槛、材料类型、项目过滤、空块、阈值、去重等记录候选被过滤的原因和数量。
- 性能诊断：P50/P95 检索时延、索引构建时间、内存/磁盘、embedding/reranker token 或推理成本。

### 8.3 统计报告

- 对项目级 bootstrap 计算主要指标的 95% 置信区间，重采样单位为项目而不是单条 query。
- 同一批 query 对比 A/B 时报告配对差值及置信区间，并报告每个类别方向。
- 明确 `N_queries`、正 query 数、无证据 query 数、judged coverage、未解决争议数和 excluded 数。
- 同时给汇总与错误案例。只报一个总体 Recall@K 不足以决定检索方案。

## 9. 调整后的落地步骤

### 主线

主线承接已完成的 `retrieval_pilot_v0`，无需等待人工标注：

1. 复核 `retrieval_pilot_v0_baseline.md` 中的漏召回和误召回案例，尤其是业绩证据、跨主体证据及 `r07` 无证据 query。
2. 对漏召回逐条查看 trace，确定原因属于材料类型过滤、强词文档过滤、词项/排序、候选 block 粒度或金标/证据定位问题。
3. 先实现低依赖检索实验，每次只改变一个主要因素，并记录配置 hash、候选 trace、指标差异和错误案例变化。
4. 对 pilot 中实际覆盖的证据类型运行自动回归。报告明确标注合成控制数据，使用“该样本集上的相对变化”描述结果。
5. 在统一接口上推进 embedding/reranker 效果优先实验。若 pilot 缺少对应切片，只记为功能或性能试验，不推导质量结论。
6. 收集真实项目中的错误反馈和复核标签，先作为待审案例池；只有经过人工确认的标签才能进入人工评测集。

### 人工评测支线

人工标注采用“由问题触发、按需抽样、先校准再扩量”的方式：

1. **规范演练**：可选 3–5 条不同 query，由学生独立试标，检查材料定位和规范可读性。该批用于发现规范歧义，不用于发布准确率。
2. **优先抽查高价值样本**：从检索漏召回、跨文档冲突、表格/OCR、关键强制要求以及 A/B 系统结论不一致中抽样。建议先抽 10–20 个 query，而不是完整 query×材料池标注。
3. **分工**：学生负责候选证据定位和初始标签；有招投标材料审核经验的负责人仲裁等级 3 与无证据、主体冲突、单位/日期等高影响分歧。
4. **质控**：检查原文、页码、block 回查和两人一致性。若一致性低于本文件建议门槛，暂停扩量，先改规范或缩小标签任务。
5. **纳入范围**：人工确认的标签另存为独立版本或 provenance，不覆盖 `synthetic_generator` 标签。每条标签记录标注人、复核人、材料池和文档 hash。
6. **扩大条件**：只有当小批人工结果影响检索方案选择、发现自动金标系统性偏差，或业务要求真实质量证据时，再扩展为多项目主评测集。

人工支线不阻塞检索主线。若没有合适仲裁人，学生标签保持 `draft` 或 `uncertain`，用于发现案例，不能转为正式金标。

### 9.1 已完成基线与下一工作包

- **已完成**：schema、validator、冻结解析块导出、合成自动金标、BM25 trace 和 `retrieval_pilot_v0` 基线报告。
- **当前基线判断**：15 条 query、单项目、9 份合成材料；有正证据 query 的 Success@6 为 0.857，Evidence Recall@6 为 0.810；两组证据未召回；项目级置信区间不可用。这些数据只支撑受控回归和问题定位。
- **P0-R1**：核对报告两组漏召回的过滤和候选 block 轨迹，区分正确文档命中与正确证据 block 命中；核对 `r07` 的无证据候选现象，形成逐案例根因记录。
- **P0-R2 / P2**：以当前 BM25 为基线，开展硬过滤软化、上下文扩展和候选多样性实验；每次改动都跑 pilot 回归，具体改动由 P0-R1 证据驱动。
- **P3 原型**：评估本地 embedding/向量索引和可选 reranker 的工程成本。缺少对应真实/人工标签时，质量结论标为待验证。
- **可选人工支线**：只有在案例无法自动解释或方案比较需要相关性判断时，启动 10–20 query 定向复核。

### P0.1 规范冻结与目录建立

1. 确认本文件的相关性等级、无证据定义、数据许可边界、分层和 split 原则。
2. 建立 `evaluation/retrieval/` 目录、JSON Schema 与最小 validator。
3. 写清楚 query 构造与生产检索输入字段完全一致的映射。
4. 每个真实文件登记 `data_origin`、公开来源、原件许可、是否可由指定人员本地查看、是否允许外部 Provider 处理和是否允许提交标注文本。

状态：schema、validator 和目录已完成基础建设。后续只在发现结构性缺口时增补，不重启完整标注工程。

### P0.2 自动基线 pilot

该阶段已通过 `retrieval_pilot_v0` 完成。数据由合成事实和冻结解析块生成自动判断，共 15 条 query、9 份合成材料和 135 条 query×材料 judgment。它用于验证工具链和受控回归，不是人类金标。

验收结果：自动基线可运行，完整 trace 可导出，引用定位成功率为 1.0。单项目不具统计独立性，漏召回案例进入 P0-R1 根因复核。

### P0.3 按需扩展人工评测支线

该阶段仅在触发人工评测条件后执行。优先标注具体争议样本或高风险切片，不要求先达到 80–120 条才能继续研发。

若需要形成真实材料上的质量结论，再按许可情况扩展到多个项目，执行双人标注、仲裁、项目级切分和留出集管理。学生标注未经领域复核只能作为初标。

### P0.4 自动基线运行与错误分析

1. 冻结当前检索代码 commit、parser 配置、top-K、强词/材料类型策略和数据集版本。
2. 实现统一 CLI，输入 dataset/split/retriever config，输出 JSONL 检索 trace 和 Markdown/JSON 汇总报告。
3. 对当前 EvidenceIndex 及实验配置运行 pilot，报告整体和已有切片指标，并突出单项目/合成数据限制。
4. 对漏召回、错误排序和无证据候选做根因分类。优先分析少量关键案例，无需等待人工复标。
5. 建立错误样例回归表。每个后续改动报告修复、回归和未解决数量。只有缺少相关性判断时才把案例送人工仲裁。

### P0.5 评测冻结与交接

主线交付以下可复现内容：

- pilot 数据、自动标签来源说明、样本 hash、许可元数据和 parser profile。
- validator、评测器、BM25 基线、完整 trace 和错误案例报告。
- 数据缺口与排除项清单，以及方案 A/B 的固定配置接口。
- 人工标注规范和工具保留为支线资源，按触发条件启用。

**当前 P0 主线验收**：自动评测工具可复现运行；基线、trace 和已知限制清晰；检索关键错误有根因记录或明确列为未决；变更可在 pilot 上回归；数据许可边界得到遵守。满足这些条件即可推进 P2/P3，不要求人工主集完成。

**人工支线验收**：按需复核的案例有独立人工 provenance、原文定位和仲裁记录。样本不足或没有合适仲裁者时，保留为非正式反馈，不影响 P0 主线状态。

任何情况下，单项目合成 pilot 都不能作为生产级检索基准。生产质量结论需要后续多项目、真实分布和适当人工复核支持。

## 10. 验收清单

### 数据质量

- [ ] 所有 query 是可独立检索的原子要求，含原文位置。
- [ ] 所有文档有稳定 ID、SHA-256、来源、split、材料类型和许可字段。
- [ ] 所有等级 2/3 evidence group 至少有一个可回查 span。
- [ ] joint evidence 和跨文档冲突双方完整关联。
- [ ] pilot 无证据 query 明确标注自动生成来源和冻结材料池，不宣称人工确认。
- [ ] 被排除样本保留原因；未知/未审文档不混作负例。
- [ ] 同项目、同合成模板及 OCR 变体未跨 split。

### 标注质量

- [ ] 若启动人工支线，先进行双人独立试标并计算一致性；未启动时明确注明没有人工一致性结论。
- [ ] 纳入人工评测集的关键分歧均已仲裁或明确保留不确定状态。
- [ ] 关键信息原文不被检索输出/LLM 预判泄漏给标注者。
- [ ] 词典/别名来源已记录，标注没有回填系统答案。

### 评测质量

- [ ] 既有检索基线可通过固定配置重复运行。
- [ ] 同时报告 Evidence Recall@K、decisive Recall@K、Requirement Success@K、MRR、nDCG 和判断覆盖率。
- [ ] 按类别、解析质量、表格/OCR、单文档/跨文档、正/无证据切片。
- [ ] 报告项目级置信区间和配对差值。
- [ ] 每条系统引用的证据映射回查通过率为 100%。
- [ ] 留出集标签和运行结果有访问控制/版本记录。

## 11. 风险、限制与处置

| 风险 | 处置 |
|---|---|
| 要求标注本身遗漏 | 评测集应标明招标文件/要求 GT 是完整还是抽样；检索评测只对已审 query 作结论，不将未标要求当假阳性 |
| 判为无证据但材料池不完整 | 人工金标的无证据状态必须绑定完整冻结材料 ID 清单并双人审阅；自动 pilot 只按生成器事实声明其合成材料池范围 |
| 未标候选被计成错误 | 维护 `unjudged` 状态与 judged coverage；高频未判候选先进入补标队列 |
| 合成样本过度简单 | 合成集只报告独立压力结果；主结论基于多项目材料，保留自然难例 |
| 真实文件许可不明确 | 本地隔离评测、hash/元数据入库；不提交原文或派生全文，外发前逐文件审批 |
| 标注者看到检索排名后偏置 | 盲标阶段隐藏检索分数/模型结果；仲裁阶段可查看差异但不覆盖来源证据 |
| 样本规模太小 | 使用项目级交叉验证和案例分析，明确“小样本”状态，不发布过度精确的总体数字 |
| 解析器升级改变 block ID | 每个标注版本绑定 parser profile；提供旧新块对齐和迁移审核，无法映射时重新确认 span |

## 12. 与后续方案 A/B 的接口

评测器应通过统一 retriever API 运行所有候选方案，至少返回：

```json
{
  "query_id": "rq_demo_001",
  "retriever_name": "bm25_baseline",
  "retrieval_config_hash": "<sha256>",
  "ranked_candidates": [
    {
      "rank": 1,
      "document_id": "doc_demo_002",
      "page_number": 2,
      "block_ids": ["block_0002_0003"],
      "evidence_group_id": null,
      "channel_hits": ["bm25", "structured"],
      "score_components": {"bm25": 1.2, "structured": 1.0},
      "filter_trace": []
    }
  ],
  "latency_ms": 12
}
```

评测器按 document/page/block 映射到标注 span，计算指标。系统候选可跨多个 block 或扩窗时，将命中的原 block 集合映射到 evidence group，满足证据组所需片段才计为联合证据命中。任何候选范围过滤与分数处理都要可复现。

方案 A/B 保持相同的解析版本、query 输入、项目范围、材料池、候选上限和下游评估方法。若方案 B 加入 embedding/reranker，另记录模型、版本、推理设备、外发许可、向量索引构建时间和成本。

## 13. 与当前仓库的实施映射

| 任务 | 现有位置/基础 | P0 新增/调整 |
|---|---|---|
| query 起点 | `data/seed/annotations/*/requirements.json` | 迁移或引用到 retrieval dataset，并追加材料证据关系，不改写原始 GT |
| 材料登记 | `data/seed/materials/*/manifest.json`、`data/seed/tenders/manifest.json` | 统一生成评测文档清单和许可状态快照 |
| 解析 | `backend/app/services/parsing/`、`evaluation/parsing/` | 导出冻结 block/span 及 parser profile |
| 检索基线 | `backend/app/services/analysis/retrieval.py` | adapter/trace 输出，不破坏现有证据回查契约 |
| 分析报告 | `evaluation/ai_matching/` | 新增独立 `evaluation/retrieval/`，避免把端到端 LLM 指标混为检索指标 |
| 数据验证 | `experiments/dataset/validate.py` | 新增面向 retrieval query/judgment/split 的独立 validator |
| 文档入口 | `docs/README.md` | 已存在 P0 总计划入口；本文件作为 P0 细化文档增加索引 |

## 14. 后续需要确认的业务选择

1. 一条 query 对应一个原子要求的拆分口径，特别是同时包含多个阈值/证明材料时如何拆分。
2. `supporting` 与 `decisive` 的边界，以及等级 2 是否计入主 Recall@K。本文建议计入整体召回，并单列等级 3 关键召回。
3. 哪些要求类别属于关键强制要求，是否适用更高的 Recall 门槛。
4. 启动人工支线时，由谁确认材料池完整，是否安排领域熟悉者承担仲裁。
5. 真实公开材料是否允许在受控环境中本地解析、由哪些人员查看、标注文本/摘要是否允许提交 Git。
6. 只有触发人工主集扩建条件后，再确认扩建规模和标注排期；当前不要求先确定 80–120 query 的完整标注计划。

以上不影响主线继续做自动回归和检索实验。涉及真实文件外发或共享的工作仍需逐份遵循许可边界。

## 15. 依据

- `data/seed/README.md`：种子数据、许可边界、已有要求与匹配标注、数据集限制。
- `experiments/dataset/DELIVERY.md`：现有人工标注方式、单标注者限制和可复现校验结果。
- `evaluation/parsing/REPORT.md`：本地 pdfplumber/MinerU 对照、关键原文回查结果和 OCR 差异。
- `evaluation/ai_matching/REPORT.md`：单次模型运行、25 条要求 GT、10 个匹配案例及其限制。
- `backend/app/services/analysis/retrieval.py`：当前材料类型过滤、强词筛选和 BM25Plus 候选排序实现。
- `backend/app/schemas/validation.py`：证据引用回查约束。
