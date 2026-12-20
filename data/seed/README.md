# TenderMind 种子数据集（EXP-01）

日期：2026-12-20
任务：EXP-01 公开数据集搜集与种子评测集
独占目录：`data/seed/`、`experiments/dataset/`

## 1. 目录结构

```text
data/seed/
├── .gitignore                      # 排除 raw/* 原始 PDF（许可待确认）
├── README.md                       # 本文件
├── manifest.json                   # 12 个文件的元数据、URL、SHA-256、特征与 policy
├── requirements_ground_truth.json  # 主样本 tender_001 的 25 条人工标注要求
├── matching_cases.json             # 10 个匹配/风险案例与预期状态
├── raw/                            # 3 份真实公开招标 PDF（本地存在，默认不入库）
│   └── .gitkeep
├── synthetic/                      # 9 份明确标记的合成企业演示材料（已入库）
│   ├── materials.json              # 合成材料清单、synthetic=true、哈希与测试目的
│   └── synthetic_*.pdf
└── excerpts/                       # 本轮无独立摘录文件（见其 README）
```

## 2. 真实公开招标文件（3 份）

三份均为中文、带文本层、可实际打开的公开政府采购招标文件，原始 PDF 于 2026-12-20 下载并保存在本地 `data/seed/raw/`。因发布页面未明示再分发许可，当前按“仅内部研究，入库/再分发待确认”处理：`committed_to_git=false`，`raw/*` 被局部 `.gitignore` 排除。**其他任务/新工作区需按第 6 节重新下载并用哈希校验。**

| document_id | 场景 | 标题 | 页数 | 大小(bytes) | SHA-256 | 公告/附件来源 |
|---|---|---|---|---:|---|---|
| `tender_001` | IT/软件（AIGC 与算力平台） | 河南广播电视台大象 AI 技术支撑平台项目招标文件 | 73 | 1,264,772 | `7e16b5137715f100a8bdc6affdf4ba0cb2ce4296dd566c0976e4e30d867f43b7` | 采购公告 `infoId=1824442`；附件位于同项目结果公告页 `infoId=1839291` |
| `tender_002` | 货物/系统集成（无人机海上察打一体系统） | 防城港市商务局集成式无人机海上察打一体系统项目招标文件（定稿）(11.10) | 82 | 665,229 | `1e587f70a4e847f2a069dab3a1fc5a3b919e64aa9e2d1a428fd0a3811ecc708d` | 中国政府采购网公开招标公告直接附 PDF 链接 |
| `tender_003` | 服务（产业园物业采购） | 克拉玛依人力资源服务产业园物业采购公开招标采购文件 | 57 | 507,807 | `1996934cc0c75c3dfac201efbd71a0dbe9c4505cf5388b2fa4582bc758c7b322` | 中国政府采购网公开招标公告直接附 PDF 链接 |

精确 URL、公告日期、文件特征见 `manifest.json`：

- `tender_001`
  - 采购公告：`https://zfcg.henan.gov.cn/henan/content?infoId=1824442&channelCode=H600101`
  - 附件来源页（结果公告）：`https://zfcg.henan.gov.cn/henan/content?infoId=1839291&channelCode=H600102&bz=1`
  - 文件直链：`https://zfcg.henan.gov.cn/cmsweb81e27e/henan/rootfiles/2025/08/29/12e6777fac844d5095afae7b52b32de2.pdf`
- `tender_002`
  - 公告/附件页：`http://www.ccgp.gov.cn/cggg/dfgg/gkzb/202611/t20261110_27656373.htm`
  - 文件直链：`https://obs.gcy.zfcg.gxzf.gov.cn/guangxi-xc-gov-open-doc/1024FPA/450302/10014175141/202611/3b74b893-1608-4231-bd9c-0b123217debf.pdf`
- `tender_003`
  - 公告/附件页：`http://www.ccgp.gov.cn/cggg/dfgg/gkzb/202612/t20261219_27913765.htm`
  - 文件直链：`https://zcy-gov-open-doc.oss-cn-north-2-gov-1.aliyuncs.com/1023FP/650299/10012238490/202612/615b06d8-ff3a-4174-806f-669e96ee86e7.pdf`

难点覆盖情况：

- 含资格/评分表格：三份均有，其中 `tender_001` 有资格审查、符合性审查、包一/包二评分标准表；`tender_003` 有资格要求、评分标准、无效投标条款及 `★` 实质性要求。
- 要求分散多个章节：三份均为完整招标文件（公告/须知/采购需求/评审或评分/合同/格式等），同一要求常跨章节呼应（例如 `tender_001` p43 与 p55 的交货期、p43 与 p57 的故障响应时限）。
- 扫描件或复杂版面：**未取得/未选用纯扫描招标文件**，三份均为数字生成、带文本层的 PDF；`tender_001`/`tender_003` 的表格提取存在单元格标签插入文本行的问题，属于复杂表格版面，但不等同于扫描件。扫描/OCR 对照样本留待 P1 或后续协调者决定。

## 3. 合成企业材料（9 份，`synthetic: true`）

全部位于 `data/seed/synthetic/`，已提交入库。每份 PDF 同时具有：

- 文件名以 `synthetic_` 开头；
- PDF 内可见水印 `合成演示材料 | SYNTHETIC`、顶部红字 `SYNTHETIC | 合成演示材料 | 非真实文件`、页脚 `synthetic: true`；
- `synthetic/materials.json` 与根 `manifest.json` 中 `synthetic: true`、`origin: "synthetic"`；
- 虚构公司 `星澜智算科技（演示）有限公司`、虚构信用代码 `SYNTHETIC-DEMO-910001`、虚构人物 `演示人员甲/乙`、虚构证书编号与虚构金额；不含真实个人、企业或敏感信息。

| material_id | 文件 | 类型 | 关键设定 | 对应测试目的 |
|---|---|---|---|---|
| `syn_001` | `synthetic_01_business_license.pdf` | 营业执照 | 名称/信用代码/法人/地址均虚构，营业期限长期 | 匹配营业执照资格要求；跨文档名称/代码基准 |
| `syn_002` | `synthetic_02_iso9001_certificate_valid.pdf` | ISO9001 证书 | 2024-06-01 至 2027-05-31，范围含系统集成与技术服务 | 企业实力评分正向匹配（参考日有效） |
| `syn_003` | `synthetic_03_iso27001_certificate_expired.pdf` | ISO27001 证书（过期变体） | 2022-07-01 至 2025-06-30 | `expired` 案例（相对参考日 2025-08-28 已过期） |
| `syn_004` | `synthetic_04_project_performance_2024.pdf` | 项目业绩证明 | 合同签订 2024-08-15，AIGC/算力调度相关 | 类似业绩正向匹配 |
| `syn_005` | `synthetic_05_project_performance_2021_outdated.pdf` | 项目业绩证明（日期不符） | 合同签订 2021-11-20（验收 2022-06-10） | `mismatch` 案例（以合同签订日为准早于 2022-01-01） |
| `syn_006` | `synthetic_06_project_performance_name_conflict.pdf` | 项目业绩证明（名称冲突变体） | 供应商写成 `星澜智算（演示）科技有限公司`，信用代码 `...910099` | 跨文档冲突 → `pending_review` |
| `syn_007` | `synthetic_07_personnel_qualification.pdf` | 人员资质证明 | 演示人员乙，信息系统项目管理师（虚构证书） | 覆盖“人员资质”材料类型 |
| `syn_008` | `synthetic_08_financial_audit_report_2024_summary.pdf` | 财务审计报告摘要 | 2024 年度、标准无保留意见（虚构），仅摘要页 | `partially_matched` 案例（缺完整报表与签章页） |
| `syn_009` | `synthetic_09_technical_parameter_response.pdf` | 技术参数响应表 | 显存带宽 1600<4800 GB/s，互联 400<900 GB/s 等 | 技术参数 `mismatch` 案例 |

未包含的材料（因此可形成缺失案例）：ISO45001/ISO14001 证书、信用查询截图、纳税与社保证明等。**注意：案例中的 `missing` 只表示当前提供材料集中未找到证据，不代表企业实际不具备资格。**

合成材料由 `experiments/dataset/generate_synthetic.py` 使用 reportlab 生成，生成过程确定性（固定元数据与 invariant 参数），重复运行得到相同 SHA-256。生成脚本不采集任何真实数据。

## 4. JSON 数据结构

### 4.1 `manifest.json`

顶层含 `schema_version`、`files`（12 项：3 份真实 + 9 份合成）、`counts`、`data_policy`。`files` 每项最低包含：

```json
{
  "document_id": "tender_001",
  "file_name": "...pdf",
  "local_path": "raw/...pdf",
  "origin": "public_real",
  "announcement_url": "实际公告页",
  "download_url": "实际文件地址",
  "retrieved_at": "2026-12-20",
  "sha256": "实际哈希",
  "size_bytes": 1264772,
  "page_count": 73,
  "language": "zh-CN",
  "content_features": ["text_layer", "tables", "..."],
  "redistribution_note": "公开可下载；平台页面未明示再分发许可，标注为仅内部研究，入库/再分发待确认（committed_to_git=false）",
  "committed_to_git": false
}
```

- `local_path` 均相对 `data/seed/`。
- 合成材料 `origin` 为 `synthetic`，URL 为 `null`，额外包含 `synthetic: true`、`generation_method`、`test_purpose`、`valid_from`、`valid_until`、`facts`。
- 真实材料的 `download_page_url` 记录实际发现附件链接的页面（`tender_001` 与公告页不同）。

### 4.2 `requirements_ground_truth.json`

主样本：`tender_001`（河南广播电视台大象 AI 技术支撑平台项目招标文件）。

- 标注者：EXP-01 执行代理逐页阅读并手工录入（AI 执行代理，非自动批量抽取）；**未经人类领域专家或第二标注者独立复核**，验收要求人工抽查时应以此为前提。方法是用 `pdftotext` 辅助定位页面文本，再由执行代理阅读、拆分、撰写描述与说明；不是自动标注后冒充人工 Ground Truth。
- 共 **25 条**（P0 要求 ≥15，未扩展到 P1 的 30–50），类别分布：
  - `qualification` 6 条（营业执照、财务报告、纳税、社保、无重大违法声明、信用截图）
  - `business` 4 条（交货完工期、质保/故障响应、培训、履约保函）
  - `technical` 6 条（★GPU 带宽/互联、CPU 主频核数、批量复制 OS 及检测报告、★国产 GPU 厂商支持、★管理授权 70 节点、★AIGC 用量配额）
  - `scoring` 4 条（类似业绩计分、ISO 认证计分、★负偏离扣分、一般项负偏离扣分）
  - `submission` 5 条（加密上传、单一方案、上传/解密失败拒收、90 日历日有效期、盖章齐全）
- 每条字段：`requirement_id`、`category`、`description`、`mandatory`、`document_id`、`page_number`、`printed_page_number`、`source_text`、`package_scope`、`annotation_notes.{atomicity,mandatory,uncertainty}`。
- `page_number` 为从 1 开始的 PDF 物理页码；该文件页脚印刷页码与物理页码一致，`printed_page_number` 同值保存。
- `source_text` 为对应页面的连续原文片段，**不含省略号或模型补写**。PDF 表格提取可能把行标签插进单元格中间，遇到这种情况只引用该单元格中连续可验证的片段，并在 `annotation_notes.atomicity/uncertainty` 说明上下文。`validate.py` 对 `source_text` 和页面文本统一去除空白后做连续子串匹配（接受 `pdftotext` 默认与 `-layout` 任一输出模式）。
- `mandatory` 解释：`true` 表示明确要求必须满足/提供（资格审查、符合性审查、必须提交的证明等）；`false` 表示评分项、可扣分项或评分型技术参数。每条均有简短 `mandatory` 说明与不确定项说明（如“★负偏离按评分扣分而非明确废标”“p43 与 p57 响应时限口径差异”“≥约 18.5 小时”边界模糊等）。

### 4.3 `matching_cases.json`

- 参考日期：`2025-08-28`（`tender_001` p4 投标截止/开标时间，p7 投标有效期起算依据）。
- 共 **10 个案例**，覆盖六类状态：`matched` 3、`missing` 2、`mismatch` 2、`expired` 1、`pending_review` 1（跨文档冲突）、`partially_matched` 1。
- 每条含 `case_id`、`title`、`case_type`、`requirement_id`、`target_scope`、`material_ids`、`evidence`、`expected_status`、`expected_score_note`、`reason`；缺失案例另含 `missing_disclaimer`。
- 所有 `requirement_id` 均链接到 `requirements_ground_truth.json`，所有 `material_id` 均链接到合成材料；缺失案例不附任何材料证据，并明确写明 missing 的语义边界。

### 4.4 匹配状态口径

沿用探索 README 的六类：`matched`、`missing`、`partially_matched`、`mismatch`、`expired`、`pending_review`。

- `missing`：当前材料集中未找到证据；不得表述为企业实际不具备资格。
- `expired`：证据存在但有效期截至参考日期已过期。
- `pending_review`：存在跨文档冲突/信息不足，不能自动下结论，需人工复核。
- `partially_matched`：部分要素匹配但完整性/形式仍不足。

## 5. 真实与合成边界

- `public_real` 的 3 份文件是真实政府采购公开文件，仅作为解析/匹配/演示样本；未宣称其允许再分发。
- `synthetic` 的 9 份文件全部为虚构演示材料，不能作为真实证照、资质或业绩证明，不得用于真实投标或商业活动。
- 合成材料文件名、PDF 页面水印/页脚、`materials.json`、根 `manifest.json` 均有明确标记。
- 未收集真实员工身份证、联系方式、银行信息、私有投标文件或企业敏感材料；合成证件中的身份证标识、联系人、金额等均为虚构占位。
- 本任务没有 Mock 模型输出；`requirements_ground_truth.json` 与 `matching_cases.json` 是人工/规则整理结果，未调用模型生成。

## 6. 重新获取真实原始文件（新工作区/CI）

在仓库根目录执行（建议逐条执行；目标目录 `data/seed/raw/`）：

```bash
mkdir -p data/seed/raw
curl -L --fail -o data/seed/raw/henan_ai_support_platform_tender_2025.pdf \
  'https://zfcg.henan.gov.cn/cmsweb81e27e/henan/rootfiles/2025/08/29/12e6777fac844d5095afae7b52b32de2.pdf'
curl -L --fail -o data/seed/raw/guangxi_drone_system_tender_2026.pdf \
  'https://obs.gcy.zfcg.gxzf.gov.cn/guangxi-xc-gov-open-doc/1024FPA/450302/10014175141/202611/3b74b893-1608-4231-bd9c-0b123217debf.pdf'
curl -L --fail -o data/seed/raw/karamay_property_service_tender_2026.pdf \
  'https://zcy-gov-open-doc.oss-cn-north-2-gov-1.aliyuncs.com/1023FP/650299/10012238490/202612/615b06d8-ff3a-4174-806f-669e96ee86e7.pdf'
sha256sum data/seed/raw/*.pdf
```

期望 SHA-256：

```text
7e16b5137715f100a8bdc6affdf4ba0cb2ce4296dd566c0976e4e30d867f43b7  data/seed/raw/henan_ai_support_platform_tender_2025.pdf
1e587f70a4e847f2a069dab3a1fc5a3b919e64aa9e2d1a428fd0a3811ecc708d  data/seed/raw/guangxi_drone_system_tender_2026.pdf
1996934cc0c75c3dfac201efbd71a0dbe9c4505cf5388b2fa4582bc758c7b322  data/seed/raw/karamay_property_service_tender_2026.pdf
```

若某 URL 返回 403/过期，以 `manifest.json` 中的 `announcement_url`/`download_page_url` 为准重新定位附件；若站点更新导致哈希变化，不要静默替换，需记录到 `experiments/dataset/SOURCE_RESEARCH.md` 和 `manifest.json`。

## 7. 校验方法

```bash
# 完整校验（需本地 raw/*.pdf 已存在；安装 poppler-utils 时还会校验页数与 source_text 原文）
python3 experiments/dataset/validate.py

# 仅校验 JSON/合成材料（未下载真实 PDF 时使用）
python3 experiments/dataset/validate.py --allow-missing-raw
```

`validate.py` 主要使用 Python 标准库；`pdftotext`/`pdfinfo` 存在时自动加强校验，不存在时给出 warning 而不崩溃。校验内容包括：JSON 可解析、manifest 必填字段与路径有效、文件大小/SHA-256、PDF 页数、合成材料标记（文件名/元数据/PDF 文本）、Ground Truth 至少 15 条且覆盖五类且 `source_text` 在对应页连续匹配、案例至少 6 个且包含 2 missing/2 mismatch/1 expired/1 跨文档冲突、案例引用与证据引文存在。

## 8. 已知限制与集成提示

- 真实 PDF 未入库，依赖网络重新获取；当前本地工作区已有 `raw/*.pdf` 被忽略但仍可用于运行解析实验。
- 只有单标注者（AI 执行代理）完成 Ground Truth；建议协调者抽查，第二标注者复核属于 P1。
- 没有纯扫描样本；扫描/OCR 评估需另找样本或后续追加。
- 合成材料为小型单页 PDF，不是复杂扫描件；覆盖了资质/认证/业绩/人员/财务/技术响应及过期、日期不符、名称冲突变体。
- 其他任务（EXP-03/04/05）可读取：
  - `data/seed/synthetic/*.pdf` + `synthetic/materials.json`（已入库、可直接用于匹配实验）；
  - `data/seed/requirements_ground_truth.json`（25 条要求及原文证据）；
  - `data/seed/matching_cases.json`（期望状态与理由）；
  - `data/seed/raw/*.pdf`（本地真实文件；跨工作区需先重新下载）。
- 本目录只由 EXP-01 维护；其他任务可读取但不要修改。根级 README、依赖、CI、`.gitignore` 均未改动。
