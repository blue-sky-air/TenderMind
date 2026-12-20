# EXP-01：公开数据集搜集与种子评测集

## 1. 任务目标

建立一个小而可信、可重新获取、可直接用于解析和匹配实验的种子数据集。重点是来源、证据标注和正反例设计，**不是开发爬虫或追求数据量**。

建议分支：`explore/dataset`

独占目录：

- `data/seed/`：共享样本、清单和标注。
- `experiments/dataset/`：校验脚本、调研记录和 `DELIVERY.md`。

开始前阅读 `docs/PROJECT_PLAN.md` 第十章及 `docs/exploration/README.md` 的共享约定。

## 2. P0 范围

### 2.1 真实招标文件

1. 从计划书列出的公开平台或其他可公开访问的采购平台收集候选文件。
2. 最终选取 3 份中文招标文件，优先覆盖 IT/软件、服务或工程中的不同场景。
3. 尽量包含以下难点，但无法获得时如实记录，不阻塞交付：
   - 至少一份含资格或评分表格。
   - 至少一份要求分散在多个章节。
   - 一份扫描件或复杂版面文件。
4. 保存原始下载 URL、公告页 URL、下载日期、文件名、文件大小、SHA-256、页数和文档特征。
5. 记录文件是否允许再分发；公开可下载不等于可自由再分发。许可证未明示时标为“仅内部研究，入库/再分发待确认”。

### 2.2 合成企业材料

先制作至少 6 份小型材料，覆盖：

- 营业执照。
- ISO 或其他体系认证。
- 项目业绩证明。
- 人员资质。
- 财务或商务材料。
- 一份用于过期或信息冲突案例的变体。

可使用 Markdown、HTML 后导出的 PDF、简单 DOCX 或图片，不要求一开始制作复杂扫描件。每份材料必须有 `synthetic: true`，企业名和编号明显虚构，不引用真实个人或企业敏感信息。

### 2.3 最小 Ground Truth

从其中一份主样本开始，完成：

- 至少 15 条人工阅读并标注的原子要求。
- 覆盖 qualification、business、technical、scoring、submission 中实际出现的类别；不存在的类别不为凑数编造。
- 每条包含 `requirement_id`、类别、描述、`mandatory`、`document_id`、物理页码和连续原文。
- 对复合要求的拆分、强制性和不确定项写简短标注说明。
- 设计至少 6 个匹配/风险案例，建议包括 2 个缺失、2 个不匹配、1 个过期、1 个跨文档冲突；每个案例写明预期状态及理由。

本轮先不做原计划的 30–50 条全量标注，也不为了数量自动标注后冒充人工 Ground Truth。

## 3. 建议目录

```text
data/seed/
├── manifest.json
├── requirements_ground_truth.json
├── matching_cases.json
├── README.md
├── raw/                 # 原始公开文件；是否入库按许可和体积决定
├── synthetic/           # 明确标记的合成企业材料
└── excerpts/            # 可选：便于测试的短摘录，保留来源页码
experiments/dataset/
├── DELIVERY.md
├── SOURCE_RESEARCH.md
└── validate.py          # 可选，优先简单标准库校验
```

如原始文件不入库，在 `data/seed/.gitignore` 中排除对应文件，并在 `README.md` 和 manifest 提供准确的重新获取方式及校验哈希。不要用失效的虚构路径代替文件。

## 4. manifest 最低字段

每个文件至少记录：

```json
{
  "document_id": "tender_001",
  "file_name": "example.pdf",
  "local_path": "raw/example.pdf",
  "origin": "public_real",
  "announcement_url": "实际公告页",
  "download_url": "实际文件地址",
  "retrieved_at": "YYYY-MM-DD",
  "sha256": "实际哈希",
  "size_bytes": 0,
  "page_count": 0,
  "language": "zh-CN",
  "content_features": ["table"],
  "redistribution_note": "实际许可情况或待确认",
  "committed_to_git": false
}
```

合成材料的 `origin` 使用 `synthetic`，URL 可为 `null`，但需写明生成方式和对应测试目的。数值字段填实际值，不用示例中的零值交付。

## 5. 执行边界

- 不编写全站爬虫，不绕过验证码、登录、访问控制或反爬机制。
- 不批量下载无关文件；遇到访问失败就记录并换公开可获得的候选。
- 不收集真实员工身份证、联系方式、银行信息或私有投标文件。
- 不擅自把体积很大的 PDF、模型或数据集提交进 Git。
- 其他 Agent 可以读取本目录，但只有 EXP-01 可以修改它。

## 6. 验收标准

1. 3 份真实招标文件均可实际打开，来源、日期和 SHA-256 完整。
2. 至少 6 份合成材料均有明确合成标记，且能支撑预设测试案例。
3. 至少 15 条要求标注的页码与原文经抽查一致。
4. 至少 6 个匹配/风险案例有明确预期结果，不把 `missing` 解释成企业实际不合格。
5. JSON 文件可解析，路径有效；若提供校验脚本，需实际运行并记录结果。
6. `data/seed/README.md` 说明数据结构、真实/合成边界和重新获取方法。
7. `experiments/dataset/DELIVERY.md` 按统一模板记录实际结果、许可风险及推荐主样本。

## 7. 可选 P1

- 增加扫描页 OCR 对照样本。
- 增加第二名标注者对部分要求的一致性检查。
- 提供一键重新下载与哈希校验脚本。
- 扩充到计划书原始的 10–15 份企业材料和 30–50 条要求。

P1 只有在本轮被协调者明确追加时才执行。
