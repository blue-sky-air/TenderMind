# P3 真实检索评测样本准备与许可就绪报告

- 日期：2026-12-23
- 对应任务书：[P3_TASK_B_REAL_EVAL_SAMPLE_READINESS.md](../archive/agent_tasks/P3_TASK_B_REAL_EVAL_SAMPLE_READINESS.md)
- 输入依据：[P2_SCHEME_A.md](P2_SCHEME_A.md)、[EVALUATION.md](EVALUATION.md)、[P3_REMOTE.md](P3_REMOTE.md)、[DIAGNOSTICS_REPORT.md](../../evaluation/parsing/DIAGNOSTICS_REPORT.md)
- 状态：**许可与样本就绪度盘点完成；当前不满足正式真实语料质量比较条件。P2 本地评测与 P3 远程 Provider 评测分别按第 6.4 节的独立门槛判断**
- 本任务边界：未调用远程 API、未上传真实材料、未修改 Provider 配置、未写正式标注；本报告只记录项目/文档内部标识、元数据、测试性占位字段与流程，不复制原文、真实企业名称、个人信息或凭据。

## 0. 结论摘要

| 项目 | 当前结果 |
|---|---|
| 已取得明确真实语料许可、完成领域复核且可用于正式 P2/P3 对照的样本 | **0 条 query / 0 份真实文档** |
| 许可来源可追溯、但仅被仓库标为“仅内部研究/展示评测”的真实候选文档 | **13 份**：8 份公开招标文件 + 5 份公开企业材料；本地文件大小与 SHA-256 均已核对 manifest 一致 |
| 真实候选文档中的扫描/OCR 样本 | **0 份**；13 份均有文本层、manifest 均标 `scanned=false`、`ocr_needed=false` |
| 可复用的真实要求种子（未复核） | **40 条**：`tender_001` 25 条 + `tender_004` 15 条；均为单整理者/执行代理标注，未经第二标注者与业务复核者确认 |
| 可复用的真实材料关联案例（未复核） | `tender_004` 的 **11 条** matching cases，使用 `material_real_001`～`material_real_004`；单标注者整理，且这 4 份材料是其他公开项目的公示材料，不能当作完整真实投标响应包 |
| 合成回归集 | `retrieval_pilot_v0`：1 个项目、15 条 query（7 条有正证据、8 条无证据）、9 份合成材料、135 条 `synthetic_generator` 自动判断；`documents.jsonl` 中 10 份文档 `external_provider_allowed` 全为 `false`；不是真实质量基准 |
| 运行时数据库上传/验收数据 | 本地 PostgreSQL 快照共 7 个项目、35 条文档、35 个上传 PDF 文件、12 个唯一哈希（10 个种子原件副本 + 2 个节选副本）；全部 `external_processing_allowed=true`，但 note 仅为 2026-12-21 Phase 1 验收会话的“仅用于本地验收”授权，不是通用的 embedding/reranker 外发许可 |
| 关键覆盖缺口 | 真实扫描/OCR、已复核表格行证据、真实跨文档主体一致性联合证据、真实语义改写、有完整冻结材料池并经双人复核的无证据 query、许可明确的多项目留出集均缺失 |
| 是否可启动正式真实质量比较 | **目前否**。P2 本地评测不受 P3 远程 Provider 许可门槛阻塞，但须先确认真实材料的内部评测范围并满足标签、材料池和切分要求；P3 还须逐 Provider 满足外发许可与合规门槛。合成 pilot 可继续用于功能回归与错误诊断 |

> 本报告区分三种状态：**初标/draft**（学生或单标注者/自动生成，仅用于筛选）、**待审/pending_review**（缺第二标注、业务复核、冻结材料池、定位校验或授权确认之一）、**已复核/adjudicated**（双人独立标注 + 有业务理解的复核/仲裁者确认并冻结）。当前没有真实语料的“已复核”正式样本；学生标注不得直接称为 gold 或 ground truth。

## 1. 可用语料、解析结果与许可状态盘点

### 1.1 盘点口径与可追溯来源

本次只核对元数据、manifest 字段、数据库元数据、页面/解析特征和许可状态，不提取原文进入报告。盘点依据：

- `data/seed/tenders/manifest.json`：8 份真实招标文件；`redistribution_note` 明示“平台页面未明示再分发许可，仅内部研究，入库/再分发待确认”，`committed_to_git=false`。
- `data/seed/materials/real/manifest.json`：5 份真实企业材料；`redistribution_note` 明示“公开可获取但未明示开放许可/再分发授权，仅内部研究与展示评测，不提交 Git、不对外再分发”，`compliance_note` 要求外发前重新评估个人信息/公开主体信息合规。
- `data/seed/materials/synthetic/manifest.json`：9 份合成企业材料；`synthetic=true`、`committed_to_git=true`，由生成器确定性生成，明确无真实证照效力。
- `evaluation/retrieval/datasets/retrieval_pilot_v0/documents.jsonl`：pilot 的 10 份文档（`tender_001` + `syn_001`～`syn_009`）逐文档许可字段；其中 `external_provider_allowed` 全为 `false`，`can_local_view_by_named_reviewers=true`，`annotation_text_commit_allowed=true`；`license_note` 对 `tender_001` 仅允许复用 `data/seed/annotations` 已入库的 `source_text` 定位片段，不构成完整解析文本或远程处理许可。
- 本地 PostgreSQL 运行时 `projects` / `documents` 快照（2026-12-23 读取，非 Git 数据；表 `documents` 的 `data_origin`、`external_processing_allowed`、`external_processing_note`）。
- 外发闸门实现：`backend/app/core/policy.py` 按目标 `mineru` / `llm` / `embedding` / `reranker` 默认拒绝；`backend/app/services/retrieval/remote_policy.py` 对远程检索实验检查文档许可，缺失字段按 false 处理，不能用 CLI 测试覆盖推导为正式许可。

### 1.2 真实招标文件（8 份）

全部原始 PDF 位于本地被忽略目录，均未入库；均属于 `public_real`，来源可追溯但**无明示开放许可/再分发或外部 Provider 处理授权**。本次校验：文件存在、大小与 SHA-256 均匹配 manifest。

| document_id | 项目/评测 ID 状态 | 类型/场景（脱敏） | 页数 | 扫描/OCR 特征 | 内部评测状态 | 发送到 embedding / reranker Provider | 许可来源是否清楚 | 脱敏/进一步确认 | 现有标注资产 | 追溯 |
|---|---|---|---:|---|---|---|---|---|---|---|
| `tender_001` | `proj_tender_001`（pilot 项目） | 货物/软件平台类招标 | 73 | 有文本层；非扫描；`ocr_needed=false`；仅本地解析诊断：1062 blocks、40 表格块/32 页、18 页/19 条 `missing_cells` info warning、无 `needs_ocr` 页 | 仅内部研究/展示；pilot `external_provider_allowed=false` | **否/未授权**；pilot 显式 false，默认 fail-closed | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认；公开招标文本合规复核 | 25 条单标注要求；10 条 synthetic matching cases；pilot 15 条 query 使用合成材料自动判断 | `data/seed/tenders/manifest.json`；SHA-256 前缀 `7e16b5137715` |
| `tender_002` | 未建立评测项目 ID | 货物/系统集成类招标 | 82 | 有文本层；非扫描；`ocr_needed=false` | 仅内部研究/展示 | **否/未设置**；未设置外部字段，按 false 处理 | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认；公开主体信息复核 | 无要求标注、无材料池、无案例 | `data/seed/tenders/manifest.json`；SHA-256 前缀 `1e587f70a4e8` |
| `tender_003` | 未建立评测项目 ID | 服务/物业采购类招标 | 57 | 有文本层；非扫描；`ocr_needed=false` | 仅内部研究/展示 | **否/未设置**；按 false 处理 | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认 | 无要求标注、无材料池、无案例 | 同上；SHA-256 前缀 `1996934cc0c7` |
| `tender_004` | 未建立评测项目 ID；候选项目包 `tender_004` | 工程/EPC 类招标 | 152 | 有文本层；非扫描；`ocr_needed=false`；manifest 记录可提取文本约 105,675 字符 | 仅内部研究/展示 | **否/未设置**；按 false 处理 | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认；公开主体信息/项目信息复核 | 15 条单标注要求；11 条使用 4 份真实公示材料的 matching cases（未复核） | 同上；SHA-256 前缀 `07e00ca629f8` |
| `tender_006` | 未建立评测项目 ID | 货物+装修/指挥中心建设类招标 | 141 | 有文本层；非扫描；`ocr_needed=false`；manifest 记录约 99,170 字符 | 仅内部研究/展示 | **否/未设置**；按 false 处理 | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认 | 无要求标注、无材料池、无案例 | 同上；SHA-256 前缀 `ad7c15e4d36a` |
| `tender_007` | 未建立评测项目 ID | 货物/AIGC 教学平台类招标 | 104 | 有文本层；非扫描；`ocr_needed=false`；manifest 记录约 72,969 字符 | 仅内部研究/展示 | **否/未设置**；按 false 处理 | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认 | 无要求标注、无材料池、无案例 | 同上；SHA-256 前缀 `ee013b0d186b` |
| `tender_008` | 未建立评测项目 ID | 货物/医疗设备类招标 | 68 | 有文本层；非扫描；`ocr_needed=false`；manifest 记录约 36,607 字符 | 仅内部研究/展示 | **否/未设置**；按 false 处理 | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认 | 无要求标注、无材料池、无案例 | 同上；SHA-256 前缀 `750818368544` |
| `tender_010` | 未建立评测项目 ID | 货物/评分细则密集类招标 | 31 | 有文本层；非扫描；`ocr_needed=false`；manifest 记录约 22,673 字符 | 仅内部研究/展示 | **否/未设置**；按 false 处理 | 否；公开网页可下载，无明示再分发/外发许可 | 需逐份确认 | 无要求标注、无材料池、无案例 | 同上；SHA-256 前缀 `ae9b200554c2` |

说明：

- 8 份真实招标文件均未设置 `embedding`/`reranker` 目标级外发字段；现有 `redistribution_note` 只支持本地内部研究/展示，不构成任何外部 Provider 许可。
- `tender_001` 解析诊断详见 `evaluation/parsing/DIAGNOSTICS_REPORT.md`；真实 MinerU 对照（73 页、616 blocks、42 表格块）也只覆盖 `tender_001`，且本地/MinerU 均无 `needs_ocr` 页。表格 warning 是结构复核提示，不等同于解析错误；`tender_001` 有低文本页和混合图文页启发式信号，但无真实扫描/OCR GT。
- `tender_004` 的 11 条 matching cases 是真实材料候选池上的单标注者案例，材料池并不等同于 `tender_004` 实际投标人的完整响应材料；详见 1.3 与 1.6。

### 1.3 真实企业材料（5 份）

全部 `public_real`、本地存在且大小/SHA-256 匹配 manifest；均 `committed_to_git=false`，无 `external_provider_allowed` 字段，按 fail-closed 视为未授权。5 份均有文本层、`scanned=false`、`ocr_needed=false`；均含公开主体/企业信息，外发前必须做合规评估、必要脱敏与逐份确认。

| document_id | 类型/场景（脱敏） | 页数 | 可提取文本量（manifest） | 内部评测状态 | embedding / reranker 外发 | 许可来源是否清楚 | 脱敏/确认 | 与项目/案例的关联 | 追溯 |
|---|---|---:|---:|---|---|---|---|---|---|
| `material_real_001` | 中标候选人公示信息表 | 2 | 约 1,382 字符 | 仅内部研究/展示 | **否/未设置**；按 false | 否；公开网页附件无明示再分发/外发许可 | 需公开主体信息复核与脱敏确认 | 被 `tender_004` matching cases 作为候选材料池使用（单标注、未复核） | `data/seed/materials/real/manifest.json`；SHA-256 前缀 `9a38015c8d4a` |
| `material_real_002` | 中标候选人公示附件 | 7 | 约 3,931 字符 | 仅内部研究/展示 | **否/未设置**；按 false | 否；公开网页附件无明示再分发/外发许可 | 同上 | 被 `tender_004` cases 使用（未复核） | 同上；SHA-256 前缀 `a61168fb4f1b` |
| `material_real_003` | 中标候选人公示附件 | 7 | 约 4,024 字符 | 仅内部研究/展示 | **否/未设置**；按 false | 否；公开网页附件无明示再分发/外发许可 | 同上 | 被 `tender_004` cases 使用（未复核） | 同上；SHA-256 前缀 `8c992604d575` |
| `material_real_004` | 中标候选人公示信息表 | 3 | 约 2,151 字符 | 仅内部研究/展示 | **否/未设置**；按 false | 否；公开网页附件无明示再分发/外发许可 | 同上 | 被 `tender_004` cases 使用（未复核） | 同上；SHA-256 前缀 `fb8490f8e0b3` |
| `material_real_005` | 真实上市公司年度报告（含审计报告） | 444 | 约 446,970 字符；约 39.6 MB | 仅内部研究/展示 | **否/未设置**；按 false | 否；公开披露文件无明示开放许可/外发授权 | 需公开主体信息复核与脱敏确认；大文件需另行确认解析/存储范围 | 未被任何现有 matching cases 使用；不可当作已标注证据 | 同上；SHA-256 前缀 `29bfa3e8fc0a` |

> 项目归属说明：`material_real_001`～`004` 是公开中标候选人公示材料，来自其他公开项目，不是 `tender_004` 投标人的完整响应材料；现有 `matching_cases.json` 仅把它们当作候选材料池用于测试跨项目/主体边界，不能据此宣称已建立真实项目级材料池。`material_real_005` 也没有项目关联和标注。

### 1.4 合成企业材料（9 份，不属于真实语料）

全部在 `data/seed/materials/synthetic/` 并已入库；`synthetic=true`、`committed_to_git=true`，来源与生成器明确、无真实个人/企业信息；均 1 页、有文本层、非扫描。它们的“许可清楚”只适用于合成内容本身，不能计入真实语料覆盖，也不自动获得当前远程 Provider 许可。

| document_id | 文档类型（manifest） | 页数 | 扫描/OCR 特征 | 内部评测/仓库共享 | 当前外部 Provider 字段 | 用途/设计边界 |
|---|---|---:|---|---|---|---|
| `syn_001` | 营业执照 | 1 | 文本层；非扫描 | 可用（合成） | pilot `external_provider_allowed=false` | 主体身份/信用代码基准 |
| `syn_002` | ISO9001 证书（有效变体） | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 资格证正向样例 |
| `syn_003` | ISO27001 证书（过期变体） | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 过期/反向证据样例 |
| `syn_004` | 项目业绩证明（2024） | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 业绩正向样例 |
| `syn_005` | 项目业绩证明（2021，早于门槛） | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 日期不匹配样例 |
| `syn_006` | 项目业绩证明（主体名称/代码冲突变体） | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 跨文档冲突/待审样例 |
| `syn_007` | 人员资质证明 | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 人员材料类型覆盖 |
| `syn_008` | 财务审计报告摘要（部分材料） | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 部分匹配样例 |
| `syn_009` | 技术参数响应表（不满足变体） | 1 | 文本层；非扫描 | 可用（合成） | 同上 | 技术参数反向证据样例 |

### 1.5 运行时上传与数据库验收数据（不能作为独立新样本）

对本地 PostgreSQL `projects` / `documents` 的只读快照（2026-12-23）核对结果：

| project_id | 文档数 | 组成 | 许可/外发字段现状 | 可否计入候选真实样本 |
|---|---:|---|---|---|
| `proj_ef0df170671f43d19264807640b72977` | 0 | 空项目 | 无文档 | 否 |
| `proj_a8fefe356a964daea613b328bf52b62d` | 10 | 1 份 `tender_001` 副本 + 9 份 `syn_*` 副本 | 10/10 `external_processing_allowed=true`，note 为 2026-12-21 验收会话本地验收授权 | 否；重复副本，授权仅会话级 |
| `proj_e235f349ff2944328d8944c101628d30` | 10 | 同上 | 同上 | 否 |
| `proj_305ae724006b4a13aa6b0045f78a921b` | 10 | 同上 | 同上 | 否 |
| `proj_ce5b1f5c18e247a98a0cbd9904677f61` | 0 | 空项目 | 无文档 | 否 |
| `proj_989fe76c6d1c4a7185a7851cc076ee4e` | 1 | `public_real` 单页节选副本（SHA-256 前缀 `064cacc68123`） | 1/1 `external_processing_allowed=true`，note 为 Phase 1 验收会话本地验收授权 | 否；`tender_001` 派生节选，无独立许可 |
| `proj_1f761f17f5784c20a44827d84a8378e7` | 4 | `public_real` 两页节选副本（SHA-256 前缀 `8dcb2038bc2d`）+ 3 份 `syn_*` 副本 | 4/4 `external_processing_allowed=true`，note 为 Phase 1 验收会话本地验收授权 | 否；派生节选与合成副本 |

- 35 个上传 PDF 文件共 **12 个唯一哈希**：10 个是种子原件（`tender_001` + 9 份合成材料）的完全一致副本，另 2 个是 `tender_001` 页段的节选副本；这是验收运行产物，不是新增独立真实材料/项目。
- 数据库 35 条文档 `parse_status` 均为 `parsed`；但该字段与 `external_processing_allowed=true` 均不能替代逐文档、逐目标（embedding/reranker）许可确认。验收 note 明确限定为本地验收，不得复用于远程检索实验。

### 1.6 现有标注、解析结果与项目 ID 现状

| 资产 | 现有内容 | 数量/状态 | 关键限制 |
|---|---|---|---|
| `tender_001` 要求标注 | `data/seed/annotations/tender_001/requirements.json` | 25 条；类别：qualification 6、business 4、technical 6、scoring 4、submission 5；16 条 mandatory | 单整理者/执行代理；25 条已做原文定位校验但未经人类领域复核；无第二标注者独立性 |
| `tender_001` matching cases | `.../matching_cases.json` | 10 条；状态：matched 3、missing 2、mismatch 2、expired 1、pending_review 1、partially_matched 1；材料为 9 份合成材料 | 合成池，不是真实企业材料；标签是单整理者草案 |
| `tender_004` 要求标注 | `data/seed/annotations/tender_004/requirements.json` | 15 条；类别：qualification 7、business 2、scoring 2、submission 3、technical 1；13 条 mandatory | 单整理者/执行代理；参考日期 2025-05-16；未复核 |
| `tender_004` matching cases | `.../matching_cases.json` | 11 条；状态：matched 2、partially_matched 1、mismatch 3、missing 2、pending_review 3；使用 `material_real_001`～`004` | 真实公示材料池不完整且跨越其他项目；单标注者未复核；不是完整真实响应包 |
| `retrieval_pilot_v0` | `evaluation/retrieval/datasets/retrieval_pilot_v0/` | 1 项目（`proj_tender_001`）、15 query（7 正证据/8 无证据）、10 documents（1 真实招标 + 9 合成材料）、135 条 `synthetic_generator` judgments | `label_provenance=synthetic_generator`；单项目且全部 `external_provider_allowed=false`；只能功能回归/相对诊断，不能证明真实质量 |
| 真实招标 002/003/006/007/008/010 | 仅在 `data/seed/tenders/` | 6 份 PDF 元数据/文本层存在 | 无要求标注、无材料池、无项目评测 ID；不能直接变成 query 或正/负样本 |
| 解析结果 | `evaluation/parsing/`、`data/tmp/evaluation/`、`data/tmp/retrieval/` | 仅 `tender_001` 有本地 pdfplumber 与 MinerU 对照；pilot 冻结块在本地忽略目录 | 真实扫描/OCR GT 为 0；表格 warning 仅 `tender_001` 有诊断；原始全文和 raw 输出不入 Git；不得把解析结果当作许可或标注 |

当前没有真实语料的“双人独立标注 + 业务复核者仲裁 + 冻结材料池”记录，也没有第二个独立项目的真实 retrieval 标签；因此第 3 节的 20–30 条是**待建立的计划目标**，不是已有样本数量。

## 2. 许可清单字段定义与待确认项

### 2.1 逐文档许可清单字段（建议落地为独立侧车清单）

每份文档（含招标文件与企业材料）必须单独一行；项目级汇总不能替代逐份确认。建议字段如下（现有 `data/seed` 与 `documents.jsonl` 字段可映射则沿用；新增目标级字段作为评测数据侧车，不改共享生产 Schema 前先离线维护）：

| 字段组 | 字段 | 取值/类型 | 定义与证据要求 |
|---|---|---|---|
| 身份与定位 | `document_id` | string | 稳定文档 ID；与 manifest / 冻结块一致 |
| 身份与定位 | `project_id` | string/null | 评测项目分组 ID；缺失时明确标 `unassigned`，不得假定归属 |
| 身份与定位 | `document_role` | `tender` / `enterprise_material` | 文档角色 |
| 身份与定位 | `document_type` | 类型或 `material_type` | 如招标文件、营业执照、认证证书、业绩证明、人员资质、财务材料、技术响应表；无则 `unknown` |
| 身份与定位 | `sha256` | 64 hex | 原始 PDF 哈希；与原件校验一致 |
| 身份与定位 | `page_count` | integer | 原始 PDF 页数 |
| 身份与定位 | `source_url` / `retrieved_at` | string/date | 公开来源 URL 与获取日期；不得只写“网上找到” |
| 来源与许可 | `data_origin` | `public_real` / `synthetic` / `user_upload` | 数据来源分类 |
| 来源与许可 | `synthetic` | boolean | 是否合成；合成也不能自动获得远程 Provider 许可 |
| 来源与许可 | `license_source_status` | `explicit_open_license` / `public_web_no_explicit_license` / `synthetic_generated_clear` / `unknown` | 许可来源是否清楚；公开可下载不等于可再分发/可外发 |
| 来源与许可 | `license_source_ref` | string | 许可条款/公告页面/授权文件/owner 确认记录路径；未知时必须写 `unknown` |
| 来源与许可 | `internal_eval_allowed` | `allowed` / `internal_only_unconfirmed` / `denied` / `unknown` | 是否允许内部评测；本仓库真实材料目前只能写“仅本地内部研究”，不能写正式许可已确认 |
| 来源与许可 | `external_embedding_allowed` | `allowed` / `denied` / `unknown` / `session_only` | **单独**的 embedding 外发许可；默认 `unknown`→按拒绝 |
| 来源与许可 | `external_reranker_allowed` | `allowed` / `denied` / `unknown` / `session_only` | **单独**的 reranker 外发许可；LLM 许可不能自动推导到本字段 |
| 来源与许可 | `external_llm_allowed` / `external_mineru_allowed` | 同上 | 其他外部处理目标的独立许可；与 embedding/reranker 不互相替代 |
| 来源与许可 | `external_processing_note` / `authorization_ref` | string/null | 授权依据、授权人/角色、时间、范围（本地验收/单次试验/正式评测）；`session_only` 必须说明仅限某次会话，不得复用 |
| 来源与许可 | `authorization_scope` | `local_only` / `single_session` / `sandbox_eval` / `production` / `unknown` | 授权适用范围，明确会话级授权不等于数据集级许可 |
| 合规与脱敏 | `contains_public_subject_info` / `contains_personal_info` | `yes` / `no` / `unknown` | 是否包含公开主体、个人信息或敏感商业字段；未知按需复核 |
| 合规与脱敏 | `redaction_required` / `redaction_status` | `yes/no/unknown`、`not_started/partial/done/not_applicable` | 外发或共享前是否必须脱敏及完成状态 |
| 合规与脱敏 | `data_residency_requirement` / `retention_delete_requirement` | string/null | Provider 驻留、日志保留、删除要求；未确认则远程测试不得启动 |
| 共享范围 | `can_local_view_by_named_reviewers` | boolean | 是否允许指定标注/复核者在本地受控查看 |
| 共享范围 | `annotation_text_commit_allowed` | boolean | 是否允许将标注片段提交到仓库/评测数据；不自动允许完整原文或远程处理 |
| 解析质量 | `has_text_layer` / `scanned` / `ocr_needed` / `quality_flags` | boolean/数组 | 页面文本层、扫描/OCR 需求与 parser warning；来自解析器或 manifest，不伪装为已确认 OCR 质量 |
| 解析质量 | `parser_profile` / `frozen_block_ref` | string | 解析器版本、配置 hash、冻结 block 目录；只放本地忽略路径或 hash，不入库全文 |
| 审核状态 | `license_review_status` / `reviewer_id` / `reviewed_at` | `unreviewed/pending/confirmed/rejected` 等 | 许可确认状态；未确认的文档不能进入远程留出集 |

### 2.2 现有字段映射与缺口

- 现有 `documents.jsonl` 已有：`data_origin`、`synthetic`、`public_source_url`、`original_license`、`can_local_view_by_named_reviewers`、`external_provider_allowed`、`annotation_text_commit_allowed`、`license_note`、`template_group_id`、`ocr_variant_group_id`。其中 `external_provider_allowed` 是**单一布尔值**，不能区分 embedding/reranker/LLM/MinerU；本任务要求把分目标许可作为待确认侧车字段补齐，并在正式 Schema 变更前按“缺失即拒绝”执行。
- 现有 seed manifest 的 `redistribution_note` / `compliance_note` 只是内部研究说明，不是开放许可；真实企业材料 manifest 无 `external_provider_allowed` 字段，必须按未知/false 处理。
- 数据库 `documents.external_processing_allowed=true` 对 35 条验收文档均成立，但 note 限定 2026-12-21 验收会话本地使用；它不是 embedding/reranker 外发许可，也不能通过 `--confirm-external-processing` 在后续质量试验中自动沿用。
- P2 本地评测与 P3 远程评测是两套独立许可门槛。P2 只核验指定人员在受控环境中的本地查看、分析和标注用途；P3 还必须对实际调用的 embedding 或 reranker Provider 逐文档取得对应授权，并确认驻留、日志保留、删除和脱敏要求。P3 许可未通过不阻塞已获准范围内的 P2 本地工作。
- `annotation_text_commit_allowed=true` 在 pilot 只覆盖已入库的 `source_text` 片段，不能解释为完整解析文本、原文摘录或外部 Provider 发送许可。
- 真实文档普遍包含公开主体/企业/联系人信息；即使后续获得内部评测许可，也必须逐份复核脱敏、日志与驻留要求。

### 2.3 待确认项与获取/确认路径

1. **既有 13 份真实文档的授权确认**：由数据管理员/合规负责人按文档逐份确认（先处理 `tender_001`、`tender_004` 与 `material_real_001`～`004`）：记录原页面/条款或授权文件、允许的本地用途、是否允许外部 embedding/reranker、是否允许提交标注文本、日志/驻留/删除要求；补充 `external_embedding_allowed`、`external_reranker_allowed` 等目标级字段并附 `authorization_ref`。未确认前一律保持 `unknown`/拒绝。
2. **缺失的真实企业材料池**：当前真实材料是其他公开项目的公示附件/年报，不是任一招标项目的完整响应材料包。需获取与目标招标项目对应的、许可明确的企业材料（营业执照、证书、业绩、人员、财务、技术响应等）并冻结材料清单、hash、页数、扫描特征和许可；否则只能用合成材料做功能回归，不能填真实类别分母。
3. **OCR/表格样本补充**：按 `evaluation/parsing/DIAGNOSTICS_REPORT.md` 的建议，获取 3–5 份许可明确的真实低质量扫描/倾斜/低 DPI/混合文本图像/复杂跨页表格 PDF，并建立页级/字段级/表格行 GT；在此之前保持“真实 OCR 样本=0”，不能推断 OCR 或表格召回质量。
4. **语义改写与主体一致性样本**：在不泄露答案、不改变原要求语义的前提下，从经批准的要求种子生成/人工整理改写 query；标注改写规则、来源和批准状态。跨文档主体一致性需要真实同一企业多份材料成对样本；当前无经复核配对。
5. **人工复核与仲裁资源**：至少一名有招投标/材料审核经验的领域复核者（或明确业务负责人）负责关键证据关系、无证据判定、主体/范围/数值/日期冲突仲裁；学生可协助初筛和定位，但不能单独把标签升级为正式金标。
6. **Provider 侧合规**：即使文档获准，仍需确认目标 Provider 的数据驻留、日志保留、删除机制、脱敏和费用/延迟门槛（见 `docs/retrieval/P3_REMOTE.md` 与任务 C）；本任务不执行任何远程调用。

## 3. Query 类别覆盖框架、首轮建议数量与当前缺口

### 3.1 覆盖类别与首轮 20–30 条工作目标

下表是**首轮样本规划目标**，不是统计充分性承诺，也不表示现有语料已经满足。每类选例都必须从冻结材料池全量浏览与预先定义的分层规则抽取，禁止只选词面容易命中的正例。

| 类别 | 首轮目标条数 | 选例规则（避免容易正例偏差） | 当前候选资产（均未达到正式已复核） | 当前缺口 | 更适合检验 |
|---|---:|---|---|---|---|
| 业绩/项目经历 | 3–4 | 同时纳入满足业绩、合同日期/金额/范围不满足、相似项目名称等反向或难负例；必须绑定合同/验收/金额等原始定位；不把“没搜到”当不满足 | `tender_001_r17` 的合成 pilot/matching cases（`syn_004`/`syn_005`/`syn_006`）；`tender_004` 有业绩类要求种子但未复核且缺完整真实材料池 | 0 条真实已复核业绩 query/材料 | reranker 排序与 embedding 语义改写均可；需先有真实证据池 |
| 主体一致性/跨文档联合证据 | 3–4 | 至少 1 条需要两份文档/两个 span 联合成立，至少 1 条主体名称/代码/范围冲突；保留双方证据，冲突双方都标证据，不把冲突结论当唯一证据；禁止把相似名称当同一主体 | pilot `rq_tender001_cross_subject` 与 `syn_001`/`syn_006` 仅是合成设计参考；`material_real_001`～`004` 含公开企业信息但无经复核的同一主体配对 | 无真实、完整、已复核的跨文档联合证据组 | reranker（联合证据均在候选池时检查排序完整性）；embedding 用于语义对齐但需主体字段约束 |
| 资格证书 | 2–3 | 覆盖有效、过期/失效、证书范围不匹配、证书类别不同；按参考日期和主体确认有效性；过期/不满足也可作为决定性反向证据，不混为普通负例 | `tender_001_r18_iso9001`/`iso27001`/`iso45001` 的合成资产（`syn_002`/`syn_003`）；真实材料未见已复核证书证据 | 0 条真实已复核证书 query；`material_real_005` 未标注 | reranker 可检查有效期/范围排序；embedding 可补全称/简称改写 |
| 技术参数 | 2–3 | 覆盖数值阈值、单位换算、正/负偏差、参数表行与列头上下文；必须保留表格表头与行上下文，不能用关键词重合代替数值比较 | `tender_001_r11` + `syn_009` 合成 pilot；`tender_004` 的技术要求种子未复核、无对应案例 | 0 条真实已复核技术参数 query/证据 | reranker 排序与 embedding 改写；表格定位需解析质量先行 |
| 表格证据 | 2–3 | 优先选评分表/参数表/公示信息表中的表格行或跨列表格；记录 `table_row`/`table_cells` 与表头上下文；`quality_flags` 保留 warning；不把整页文本命中当表格行命中 | `tender_001` 解析诊断有 40 个表格块/32 页、18 页 warning；真实公示材料多为表格版式；`retrieval_pilot_v0` 中仅有合成单页材料 | 无经复核的真实表格行证据 query/表格 GT；warning 页尚无单元格 GT | 先验证解析/定位，再比较 reranker/embedding；表格行缺失时不能归因于检索 |
| 扫描/OCR | 1–2 | 只选许可明确、可定位的真实扫描或混合 OCR 页面，记录 OCR 错误类型（`O/0`、断行、全半角、低质量）与页码/块定位；合成扫描夹具只作解析器压力测试，不能计入真实类别 | **真实扫描/OCR 文档 0 份**；仅有 `evaluation/parsing` 的合成夹具 `synthetic_scanned_and_empty.pdf` 用于测试 `page_no_text_layer`/`page_blank` | 缺真实低质量扫描、混合图文、跨页表格样本及页级 GT；该类别真实数量无法达到目标 | 优先检验 embedding 对 OCR/近似词容错及修复后的解析链路；当前不能做真实质量结论 |
| 表达改写 | 2–3 | 从经批准的要求构建不使用相同关键词的改写 query（同义/简称/行业表达），保存派生规则与 `derivation_note`，禁止把证书号、公司名等答案线索回填 query；同时保留原始要求作为对照 | 当前没有经复核的真实改写 query；`search_aliases` 只在 schema 中预留，暂无已批准真实词表 | 0 条已复核真实改写 query | **embedding 补召回主检**；reranker 只能在候选已入池时改善排序 |
| 无证据问题 | 5–8 | 必须来自完整冻结材料池的逐份审阅：至少两名标注者独立确认，第三人/领域复核者仲裁；不得只凭“当前模型没找到”或标签缺失；保留材料池 ID 清单与冻结时间；可与有证据要求配对做难负例 | pilot 8 条无证据 query 全是合成自动生成；`tender_004` 有 2 条 missing cases 但单标注且材料池不完整/跨项目 | 0 条完成真实完整材料池双人复核+仲裁的无证据 query；缺真实难负例（过期、错主体、错范围、模板声明） | 同时检验 embedding/reranker 的无证据误召回护栏；不参与正例 MRR 分母 |
| **合计** | **20–30** | 可按 `query_group_id` 拆分同一系统要求的变体，但同组变体必须同 split；类别允许叠加二级标签 | 当前可确定作为真实正式样本：**0 条** | 上述各类别均需先补许可、完整材料池与复核 | 20–30 仅为首轮工作目标，不是置信区间或统计充分性承诺 |

横向业务切片：`商务/财务`、`税社保/信用`、`人员`、`提交形式` 等 P0 类别可作为二级标签叠加在以上条目（例如无证据中的纳税/社保缺失、人员资格正向/反向、财务部分匹配），首轮不重复计算条数；第二阶段再按需扩展独立分层。所有类别都应包含反向/不满足证据或难负例，**等级 3 的反向证据仍是相关证据**，不能因为会造成 `mismatch`/`expired` 而标成负例。

### 3.2 分阶段规模与当前限制

| 阶段 | 建议规模 | 当前状态/限制 |
|---|---|---|
| 阶段 0：规范演练/诊断支线 | 3–5 条聚焦高影响案例；不作为质量基准 | 可用已确认允许内部查看的材料校准定位、归因与标注说明；主要用于发现明显失败并判断是否值得扩展，不发布总体准确率或方案优劣结论。若内部查看范围未确认，只能使用合成数据 |
| 阶段 1：首轮质量对照集 | 20–30 条已复核 query；尽量覆盖 ≥2–3 个独立项目、正证据 + 无证据 + 关键难例 | **当前不能填满**：仅 2 份招标文件有单标注要求种子（40 条），仅 1 个项目有完整合成材料池；真实已复核无证据/OCR/表格/跨文档为 0；不能把合成 pilot 当作真实类别补足。20–30 条可支持限定范围的描述性对照；按 D 报告统计门槛，已复核分母未达到 30 条时只报计数、排名桶和案例，不作比例结论或显著性判断 |
| 阶段 2：扩展主集 | 40–60 条后再视条件向 P0 的 80–120 条/6–8 项目推进 | 仅在阶段 1 证明有业务价值、获得多项目许可、补齐材料池/OCR/复核资源后再扩展；当前不承诺 |

限制：如果最终只有 1 个独立项目，只能报告“单项目案例研究/开发回归”，**不能**作为生产 Recall/MRR/nDCG 或跨项目泛化证明；2 个项目可做受限的留一项目描述性验证，项目级 bootstrap 即使能计算也不稳定；不得用合成材料补足真实类别分母。3–5 条诊断样本与 20–30 条首轮质量对照集用途不同，前者可先行，不能替代后者；两者都不承诺统计充分性。

## 4. 候选 Query 字段规划与空白样本模板

### 4.1 每条候选 query 与证据判断要规划的字段

**Query 层（建议沿用 `evaluation/retrieval/schema/queries.schema.json`）**：

- 身份/定位：`query_id`、`query_group_id`、`project_id`、`tender_document_id`、`tender_sha256`、`requirement_id`。
- 输入与范围：`requirement_name`、`requirement_text`、`source_text`（仅本地冻结数据，报告不复制）、`source_page_number`、`source_block_ids`、`category`、`mandatory`、`package_scope`、`condition`、`expected_material_types`、`search_aliases`（对象数组，每项含 `term`、`source`、`approval_status`）。
- 覆盖与版本：`query_category_tags`（计划字段，用于业绩/主体一致性/证书/技术/表格/OCR/改写/无证据分层）、`atomicity_note`、`derivation_note`。
- 标注与冻结：`pool_status`、`pool_document_ids`、`pool_frozen_at`、`annotation_status`、`annotator_ids`、`reviewer_id`、`annotation_version`、`adjudicator_id`、`adjudication_note`。

**证据/判断层（建议沿用 `evaluation/retrieval/schema/judgments.schema.json`）**：

- 身份与分组：`query_id`、`evidence_group_id`、`document_id`、`document_sha256`、`relation_type`（`none`/`joint_support`/`same_entity_check`/`cross_document_conflict`/`corroboration`/`temporal_update`）、`joint_support`。
- 定位与质量：`spans[]`，每项包含 `page_number`、`block_ids[]`、`quote`（必须来自冻结解析块连续文本，多段不连续文本用多个 span，不用省略号拼接）、`span_type`（`text`/`table_row`/`table_cells`/`multi_block`/`cross_page`/`cross_document`）、`table_coordinates`、`quality_flags[]`、`normalized_for_search`。
- 判定：`relevance_grade`（3 decisive / 2 supporting / 1 contextual / 0 irrelevant）、`is_decisive`（计划别名，等级 3 为 true，其余 false；反向证据同样可为 true）、`decision_polarity`（`supports`/`contradicts`/`mixed`/`unknown`）、`negative_reason`（等级 0 必填）。
- 标注与复核：`label_source`（现有 schema：`human_adjudicated`/`synthetic_generator`；过程台账可细分 `student_draft`）、`annotator_ids`、`reviewer_id`、`judgment_status`（`draft`/`adjudicated`/`uncertain`）、`annotation_version`、`annotation_note`。
- 计划侧车字段：`sample_id`、`review_status`（`draft_initial`/`pending_review`/`adjudicated`/`uncertain`）、`split`、`split_group`、`license_snapshot`（逐文档内部/embedding/reranker 许可与依据）；正式写入 `judgments.jsonl` 前以现有 schema 必填字段为准，侧车不替代原文定位和复核记录。

**无证据 query**：不要伪造一条文档 judgment；在 query 层填写 `pool_status=no_relevant_evidence_in_pool`、`pool_document_ids`（必须等于该项目冻结材料池全部企业材料 ID）、`pool_frozen_at`、至少两名 `annotator_ids`、`adjudicator_id` 与 `adjudication_note`；未满足双人全池检查或没有完整材料池时只能是 `pending_review`，不能作为无证据金标。

### 4.2 一行一例的空白样本模板

> 一行代表一条 `query_id × evidence_group × document` 判断；同一证据组跨文档/多 span 时重复行并共享 `evidence_group_id`。`quote` 只在本地冻结数据中填写，不得写进报告或公开日志；报告仅保留定位引用。

| sample_id | query_id / query_group_id | project_id | category / query_category_tags | document_id / document_sha256 | evidence_group_id | page_numbers / block_ids / span_type | quote 本地定位 | grade / is_decisive / polarity | relation_type / joint_support | label_source / annotator_ids | reviewer_id / review_status | pool_status / negative_reason | split / split_group | 外发许可（internal / embedding / reranker） | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `<sample_id>` | `<rq_...>` / `<query_group_id>` | `<project_id>` | `<category>` / `<tags>` | `<document_id>` / `<sha256>` | `<evidence_group_id>` | `<pages>` / `<block_ids>` / `<span_type>` | 本地冻结块：`<ref>`（报告留空） | `<0-3>` / `<true/false>` / `<supports/contradicts/mixed/unknown>` | `<relation_type>` / `<true/false>` | `<student_draft/human_adjudicated/...>` / `<annotator_ids>` | `<reviewer_id>` / `<draft_initial/pending_review/adjudicated/uncertain>` | `<has_positive_evidence/no_relevant_evidence_in_pool/...>` / `<negative_reason>` | `<dev/val/holdout/pilot>` / `<project_id/template_group_id/ocr_variant_group_id>` | `<internal_allowed>` / `<embedding_allowed/unknown/denied>` / `<reranker_allowed/unknown/denied>` | `<定位/复核说明；不含原文>` |

无证据 query 行模板（单独一种一行一例的记录）：

| sample_id | query_id / query_group_id | project_id | category / query_category_tags | document_id | evidence_group_id | grade / is_decisive | annotator_ids | adjudicator_id | pool_status | pool_document_ids / pool_frozen_at | review_status | split | 外发许可（internal / embedding / reranker） | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `<sample_id>` | `<rq_...>` / `<query_group_id>` | `<project_id>` | `<no_evidence_tag>` | `null` | `null` | `null` / `false` | `<annotator_A>,<annotator_B>` | `<reviewer_id>` | `no_relevant_evidence_in_pool` | `<all_pool_document_ids>` / `<YYYY-MM-DD>` | `<pending_review/adjudicated>` | `<split>` | `<internal>` / `<embedding>` / `<reranker>` | `<全池审阅与仲裁说明；不含原文>` |

JSONL 字段骨架（占位符，不含真实内容；本地冻结时再填入定位与原文）：

```json
{
  "sample_id": "<sample_id>",
  "query_id": "<rq_...>",
  "query_group_id": "<query_group_id>",
  "project_id": "<project_id>",
  "requirement_id": "<requirement_id>",
  "category": "<qualification|business|technical|scoring|submission>",
  "query_category_tags": ["<业绩|主体一致性|资格证书|技术参数|表格|OCR|表达改写|无证据>"],
  "document_id": "<document_id>",
  "document_sha256": "<sha256>",
  "evidence_group_id": "<eg_...>",
  "spans": [
    {
      "page_number": "<page_number: integer >= 1>",
      "block_ids": ["<block_id>"],
      "quote": "<仅本地冻结；报告中留空>",
      "span_type": "<text|table_row|table_cells|multi_block|cross_page|cross_document>",
      "table_coordinates": null,
      "quality_flags": ["<ocr_suspected|table_warning|split_line|bbox_missing|low_text_quality>"],
      "normalized_for_search": null
    }
  ],
  "relevance_grade": "<0-3>",
  "is_decisive": "<true|false>",
  "decision_polarity": "<supports|contradicts|mixed|unknown>",
  "relation_type": "<none|joint_support|same_entity_check|cross_document_conflict|corroboration|temporal_update>",
  "joint_support": "<true|false>",
  "negative_reason": null,
  "annotation_note": "<说明如何支持/反驳要求；不含原文摘录>",
  "label_source": "<student_draft|human_adjudicated|synthetic_generator>",
  "annotator_ids": ["<annotator_id>"],
  "reviewer_id": null,
  "judgment_status": "draft",
  "review_status": "pending_review",
  "annotation_version": "<version>",
  "pool_status": "<has_positive_evidence|no_relevant_evidence_in_pool|pending_review>",
  "pool_document_ids": ["<document_id>"],
  "pool_frozen_at": "<YYYY-MM-DD>",
  "split": "<dev|val|holdout|pilot>",
  "split_group": "<project_id|template_group_id|ocr_variant_group_id>",
  "license_snapshot": {
    "document_id": "<document_id>",
    "internal_eval_allowed": "<allowed|internal_only_unconfirmed|denied|unknown>",
    "external_embedding_allowed": "<allowed|denied|unknown|session_only>",
    "external_reranker_allowed": "<allowed|denied|unknown|session_only>",
    "license_source_status": "<explicit_open_license|public_web_no_explicit_license|synthetic_generated_clear|unknown>",
    "license_source_ref": "<manifest/授权记录路径>",
    "redaction_required": "<yes|no|unknown>",
    "authorization_scope": "<local_only|single_session|sandbox_eval|production|unknown>"
  }
}
```

模板校验规则：`relevance_grade` 为 2/3 时必须至少有一个可回查 span；等级 0 必须填写 `negative_reason`；无证据 query 必须有两名标注者与 `adjudicator_id`；`label_source=human_adjudicated` 必须有 `reviewer_id` 且关键关系已确认；缺少 page/block/quote、quote 无法在冻结块连续匹配、材料池未冻结、缺第二标注/复核或许可未知的样本一律标为 `pending_review` 或 `draft`，不得标为已复核/可用正式金标。

## 5. 人工复核最小流程、分歧处理与“待审”规则

### 5.1 角色

| 角色 | 职责 | 约束 |
|---|---|---|
| 数据管理员 | 维护 manifest、hash、许可清单、冻结 parser profile/材料池、split 和访问控制 | 不修改标签；未知许可必须标 unknown 并按拒绝处理 |
| 学生/初筛标注者 | 阅读材料、提出候选 query/证据定位、填写初标 | 只能产生 `draft_initial`/`pending_review`；不可单独确认关键证据关系或正式金标 |
| 第二标注者（可学生/助理） | 独立盲标，不查看第一标注、检索排名或模型输出 | 与第一标注分别记录原始标签和定位 |
| 业务复核/仲裁者 | 熟悉招投标/材料审核，确认决定性证据、无证据、主体/范围/日期/数值/跨文档冲突 | 必须有业务理解；负责升级为 `adjudicated` 或保留 `uncertain` |
| 检索负责人 | 运行评测脚本、保存配置 hash/trace、汇总结果 | 不修改标签；不向标注者泄露排名；留出集标签只由评测负责人保管 |

### 5.2 最小流程（先做 3–5 条聚焦诊断，再决定是否扩展到正式评测集）

1. **登记与许可闸门**：按第 2 节逐文档填许可清单；检查 `internal_eval_allowed`、`external_embedding_allowed`、`external_reranker_allowed`、脱敏/驻留状态；未知或许可未确认的真实文档不得进入远程实验，最多留在本地初筛。
2. **冻结证据基础**：固定 parser/provider/version/config hash、原始 PDF SHA-256、页数与 blob/block 快照；冻结项目材料池文档 ID 清单和参考日期；真实/合成/解析源版本分别记录。
3. **选 query 与定 split**：以现有要求种子为起点（不得回填答案线索），按第 3 节类别分层；先确定项目/模板组/OCR 变体组归属和 split，再开始标注；记录拆分口径、`query_group_id`、别名来源和批准状态。
4. **小规模诊断/校准**：选 3–5 条高影响案例，先核验本地查看许可；标注者独立定位原文、试填等级/极性/定位，讨论规范歧义并修订说明。此批用于根因诊断与扩展决策，不形成总体质量分数；可在业务复核资源有限时作为支线优先完成。
5. **双人盲标**：对关键子集（至少包含所有等级 3 vs 0/1、正证据 vs 无证据、主体一致/冲突、日期/数值/单位、跨文档关系）由 A/B 独立完成全池浏览；不得查看对方结果和检索分数；无证据 query 需完成全池检查后再填 `pool_status`。
6. **自动校验**：检查 quote 与冻结解析块连续匹配、document/page/block 对齐、必填字段、等级 0 `negative_reason`、证据组/联合关系、无证据池 ID 完整性、split 无泄漏、许可字段存在；失败/缺定位的样本标 `pending_review`，不能进入正式标签。
7. **一致性与仲裁**：按 P0 建议计算关键证据存在性原始一致率（目标 ≥90%）、加权 Cohen's kappa（目标 ≥0.70）、证据文档/页定位一致率（目标 ≥95%）；未达门槛先修订规范/重校准，不扩量、不以第三人多数票掩盖歧义。业务复核/仲裁者逐条确认关键关系，记录最终标签、理由和版本。
8. **冻结发布**：只有已仲裁样本写入 `judgment_status=adjudicated`/`label_source=human_adjudicated`（对应 `annotation_status=adjudicated`），生成版本快照；留出集标签由评测负责人单独保管并冻结，检索开发者只拿开发/验证集及留出集汇总结果。

### 5.3 标注状态、“待审”标签与分歧处理

| 状态 | 判定条件 | 能否用于正式 P2/P3 比较 | 落库/记录方式 |
|---|---|---|---|
| `draft_initial`（初标） | 学生/单标注者初筛，可能仅单人或未完成定位/全池检查 | **否** | `annotation_status=draft` / `judgment_status=draft`，`review_status=draft_initial`；仅作候选池/校准 |
| `pending_review`（待审） | 有下列任一：缺第二独立标注；关键关系未经业务复核/仲裁；材料池未冻结或不完整；quote 无连续 block 定位/校验失败；存在未解决分歧；许可/脱敏待确认 | **否** | 保存在过程台账/`disagreements.jsonl`；现有 schema 仍用 `draft`，不得写成 `human_adjudicated`；远程场景按拒绝 |
| `adjudicated`（已复核） | 双人独立标注完成；关键分歧经业务复核/仲裁者确认；材料池/解析版本/定位校验通过；标签已冻结且记录版本 | **是（仅对应 split；许可仍需满足）** | `annotation_status=adjudicated`、`judgment_status=adjudicated`、`label_source=human_adjudicated`、`reviewer_id`/`adjudicator_id` 完整 |
| `uncertain`（不确定） | 合理分歧无法由业务规范或证据裁决 | **否** | 保留在 `disagreements.jsonl`/过程记录；不从正式金标删除，但不计入主指标，报告样本数与原因 |
| `excluded`（排除） | 许可/脱敏不可接受、材料池无法冻结、原文不可定位、记录失效等 | 否 | 写入 `exclusions.jsonl` 保留 `item_type/item_id/reason/recorded_at/recorded_by`，不得悄然消失 |

分歧处理规则：

- 分歧类型至少区分：证据等级（3 vs 2/1/0）、正证据 vs 无证据、证据定位（document/page/block/span）、主体/项目/范围归属、日期有效期、数值/单位/四舍五入、跨文档冲突/联合支持、许可/脱敏范围。
- 记录双方原始标签、双方定位、分歧类型、讨论依据、仲裁结论、仲裁者、日期；**保留原始初标，不覆盖历史**；增加 `annotation_version`。
- 等级 3 vs 0/1、无证据、主体/项目冲突、表格数值/单位等必须由业务复核/仲裁者处理；如仍无法确定则标 `uncertain` 或 `excluded` 并写入原因，不强行压成确定标签。
- 任何一致性低于第 5.2 节建议门槛的批次暂停扩展真实样本，先做规范澄清和重校准；不得用增加第三人多数票代替规范修订。
- 若没有合适的业务复核者，所有学生/单标注结果保持 `draft`/`pending_review`，只能用于发现候选案例与设计题项，不能作为正式金标或启动远程质量对照。

## 6. 项目级留出、P2/P3 对照建议与禁用数据边界

### 6.1 切分/留出原则与当前可行方案

- **切分单位是项目材料包**（招标文件 + 项目企业材料池 + 该项目的全部 query/判断），同一项目的需求、文档、证据、近重复 query 不得跨 `dev`/`val`/`holdout`；同一 `template_group_id` 的合成变体和同一 `ocr_variant_group_id` 的 OCR/原始版本必须同组同 split。
- 真实材料当前没有可靠 `project_id`/`template_group_id`/`ocr_variant_group_id`；正式切分前必须补齐材料归属和组标识，否则不能安全留出。
- 现行 `retrieval_pilot_v0/splits.json` 只有 `pilot`（单项目，`split_status=pilot_single_project_not_statistically_independent`），不是留出集，不能用于声称跨项目泛化。

| 可用项目情况 | 建议分配 | 可支持的结论 |
|---|---|---|
| 现状：只有 `proj_tender_001`（合成材料池） | 全部标 `pilot`；只做功能回归、错误根因、指标脚本校验 | **不可**做正式真实质量对照；不报告总体准确率、不报告项目级 bootstrap CI |
| 仅 `tender_001` + `tender_004` 两个项目可用（且许可、完整材料池、双人复核均满足） | 建议 `tender_001` 作开发/回归，`tender_004` 整包留出（含 15 条要求与全部关联案例/材料）；如只能做有限比较，可报告两折留一项目验证的案例结果 | 仅作受限案例研究；项目数 2 的区间估计不稳定，不能称独立大样本或生产泛化结论 |
| 新增 ≥3 个许可明确且材料池完整的项目 | 至少留 1 个完整项目作 `holdout`；其余做 `dev`/`val`；≥5 个项目再考虑约 60/20/20 项目分组；不足 6–8 个项目不宣称统计独立主集 | 可做初步项目级分组验证；仍报告项目数和样本限制，按项目重采样 bootstrap CI |
| 只有一个真实项目（其他仅合成或未授权） | 不设正式留出集；该项目只作开发/定性错误分析；合成项目只作回归 | 不得启动“真实留出集质量结论”；必须补许可项目/材料或明确承认仅功能验证 |

留出集操作要求：阈值、融合权重、reranker 池大小和 query/材料选择规则在 `dev`/`val` 上冻结；留出集标签只由评测负责人保管，检索开发者不能查看留出标签；留出集只发布汇总指标和脱敏错误类型，不回调参数。当前 `tender_004` 只是**候选留出项目**，在未完成许可确认、完整真实材料池和双人/业务复核前不得写成正式 holdout。

### 6.2 哪些案例适合 reranker 排序检查、哪些适合 embedding 补召回

| 案例类型 | 适合检查 | 选例条件/判定方式 | 当前可用性 |
|---|---|---|---|
| P2 候选池已含证据但排名低/被模板词挤出的 query | **reranker 排序检查** | 固定 P2 top-K/top-N 候选池，确保目标证据组已在池中（否则无法归因 reranker）；比较重排后的 Evidence Recall@K、decisive Recall、MRR、nDCG、joint complete，并检查无证据 query 不被错误提升；例如 pilot 的 `r01`/`r17`/`cross_subject` 仅作设计参考 | 真实已复核案例：0；合成 pilot 只可功能回归 |
| 近义表达/简称全称/行业表达/OCR 近似词导致词面检索漏召回的 query | **embedding 补召回** | P2 词面通道在 baseline 未召回或排名低，但经复核存在等级 2/3 证据；包含部分 OCR/表格行改写；同时纳入无证据 query 校准 `vector_standalone_min_score` 并报告无证据误召回/FPR | 真实已复核案例：0；合成 pilot 的语义/无证据 query 仅作原型链路参考，不能证明真实召回收益 |
| 跨文档主体一致性/联合支持组 | **两者均需，先检查 reranker 联合完整** | 证据组需包含多文档/多 span，双方证据都在候选池；分别检查召回完成率与排序；冲突双方必须都标证据，不能只留冲突结论 | 仅合成 `cross_subject` 设计；真实材料无复核配对 |
| 表格行/OCR/混合页证据 | **先解析定位，再检查两种方法** | 必须保留表头上下文、`table_row`/`table_cells`、warning/quality flags；若解析块缺失/定位失败，先归因解析而非检索；OCR 还需真实样本和页级 GT | 真实 OCR=0；表格无复核 GT；暂不能下结论 |
| 简单单文档词面高度重合的容易正例 | **不作为主比较集** | 只能做 smoke test/回归，不能作为 reranker 或 embedding 有收益的证据；避免只选容易命中的正例造成偏置 | 合成 pilot 有天花板效应，不能替代真实样本 |

### 6.3 不能用于远程试验的数据

以下数据**不得**发送到远程 embedding/reranker（或任何外部 Provider）用于质量试验，除非后续按单文档、单目标补齐授权与合规确认：

1. **全部 8 份真实招标文件**（`tender_001`、`002`、`003`、`004`、`006`、`007`、`008`、`010`）：无明示再分发/外部处理许可；`tender_001` 在 pilot 中已显式 `external_provider_allowed=false`，其余无字段按 false 处理。`tender_001` 现有的 `annotation_text_commit_allowed=true` 只覆盖已入库定位片段，不等于完整原文可外发。
2. **全部 5 份真实企业材料**（`material_real_001`～`material_real_005`）：公开可下载但无开放许可/外发授权；含公开主体/企业信息，外发前需合规复核与脱敏；不得上传到远程 Provider。
3. **运行时 `data/uploads/` 与数据库中的 35 条验收文档**：`external_processing_allowed=true` 是 2026-12-21 Phase 1 验收会话的本地验收授权（且含重复副本和节选）；不是 embedding/reranker 目标级许可，不能复用；节选文件也不因哈希不同于原件而获得新许可。
4. **`retrieval_pilot_v0` 的 10 份文档**：manifest/documents 中 `external_provider_allowed` 全为 `false`；此前远程 pilot 使用的 `--confirm-external-processing` 是一次性操作者测试确认，不是可复用的数据集许可。合成材料仅可用于本地回归；如需远程受控试验必须另行逐文档确认并记录，且仍不能充当真实质量样本。
5. **一切本地派生数据与全文**：`data/tmp/retrieval/` 冻结块、`data/tmp/evaluation/` 和 `data/tmp/mineru/` 原始解析结果、`evaluation/ai_matching/outputs/` 的原始输出等均来自真实文档或受控验收，受限范围不因放入临时目录而改变；不提交 Git，不上传远程 Provider，不写入报告。
6. **任何 `license_source_status=unknown`、`external_*_allowed=unknown`、`authorization_scope=session_only` 或脱敏未完成的文档**：一律按拒绝处理；只有目标级许可明确为 `allowed` 且驻留/日志/删除/脱敏要求确认后，才可以进入对应 Provider 的受控试验。

### 6.4 P2 本地评测与 P3 远程 Provider 评测的独立启动门槛

两条路线共享样本质量、证据标签和项目切分要求，但许可门槛不同。P2 的正式本地比较可在不调用外部 Provider 的前提下推进；P3 只有在对应 Provider 外发许可和合规评审通过后才能启动。当前 0 条已复核真实 query，意味着两条路线都还不能给出真实质量结论。首轮 20–30 条可用于限定范围的描述性对照；当具体指标的已复核分母少于 30 时，按 D 报告只展示计数、排名桶和案例，不作比例或显著性结论。3–5 条小规模诊断可在确认本地查看范围后先行，不等同于正式质量比较。

#### P2：本地评测门槛

| 条件 | 当前状态 | 需要补齐 |
|---|---|---|
| 本地内部用途 | 13 份真实候选均仅标注为内部研究/展示；指定复核者查看范围和用途需确认 | 逐文档确认本地评测、标注、保存派生标签的允许范围；记录授权依据、指定人员和期限。该确认不含任何外发授权 |
| 完整冻结材料池 | 仅 `tender_001` 有 9 份合成材料池；真实材料为跨项目公示附件/年报，不是完整响应包 | 为纳入的真实项目准备完整企业材料池，冻结文档 ID、SHA、页数和解析版本，并核验项目归属 |
| 可靠真实标签与评测规模 | 0 条已复核真实标签；40 条单标注要求种子、11 条真实材料 matching cases 均未复核 | 先做 3–5 条高影响案例诊断；若结论值得扩展，再建立 20–30 条首轮质量对照集。关键关系需双人独立标注与业务复核，形成可回查定位记录 |
| 项目级切分与覆盖 | 仅 1 个 pilot 项目，所有 split=pilot；真实 OCR、已复核表格行、改写、跨文档、完整池无证据样本均为 0 | 正式跨项目结论需至少 2–3 个独立且材料池完整的真实项目并按项目切分；按第 3 节记录类别缺口，缺少类别时限制结论范围，不用合成数据补真实分母 |
| 数据版本与复核资源 | 尚无正式真实 dataset 版本；当前没有已复核真实样本 | 确认有业务复核者承担关键样本仲裁；冻结数据版本、hash、split 和许可快照；只报告已复核样本、项目数、覆盖率与限制 |

#### P3：远程 Provider 评测附加门槛

| 条件 | 当前状态 | 需要补齐 |
|---|---|---|
| 逐文档、逐目标 Provider 许可 | 当前真实文档均无 embedding/reranker 外发许可；单一 `external_provider_allowed` 不区分目标 | 对实际使用的 embedding 或 reranker Provider 分别确认并记录目标、用途、授权范围和依据；缺失/未知即不得发送 |
| 数据合规与 Provider 条款 | 驻留、日志保留、删除、脱敏要求未确认 | 完成对应 Provider 的驻留/日志/删除/脱敏评审；任何 CLI 单次覆盖不能替代可追溯授权 |
| 远程工程门槛 | 仅有原型功能验证 | 按任务 C 通过延迟、成本、稳定性和失败回退门槛；在许可范围内先用合成数据验证链路，再对获准真实样本开展受控比较 |

> 最终判断：当前可继续合成 `retrieval_pilot_v0` 功能回归、解析链路排查和许可/样本清单补齐。确认本地内部用途后，可先做 3–5 条聚焦案例诊断；这项工作不需要等待远程 Provider 许可。P2 正式质量评测仍缺已复核标签、完整材料池和合适项目切分。P3 还需额外满足逐 Provider 外发许可与工程门槛。两者均不得把尚未复核的真实案例或合成 pilot 作为真实质量结论。

## 7. 审计与复核入口

- 种子数据与许可字段：`data/seed/tenders/manifest.json`、`data/seed/materials/real/manifest.json`、`data/seed/materials/synthetic/manifest.json`、`data/seed/README.md`。
- 现有要求/案例：`data/seed/annotations/tender_001/{requirements,matching_cases}.json`、`data/seed/annotations/tender_004/{requirements,matching_cases}.json`。
- pilot 数据与校验：`evaluation/retrieval/datasets/retrieval_pilot_v0/{manifest.json,documents.jsonl,queries.jsonl,judgments.jsonl,splits.json}`、`evaluation/retrieval/README.md`、`evaluation/retrieval/tools/validate_dataset.py`。
- 解析诊断与未入库原文边界：`evaluation/parsing/DIAGNOSTICS_REPORT.md`、`evaluation/parsing/parsing_quality_diagnostics.json`、`data/seed/.gitignore`。
- 外发闸门与远程试验门槛：`backend/app/core/policy.py`、`backend/app/services/retrieval/remote_policy.py`、`docs/retrieval/P3_REMOTE.md`。
