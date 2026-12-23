# TenderMind 种子数据集（EXP-01）

日期：2026-12-20（初始）/ 2026-12-21（扩充与结构整理）
任务：EXP-01 公开数据集搜集与种子评测集
目录：`data/seed/`、`experiments/dataset/`

## 1. 目录结构

```text
data/seed/
├── .gitignore                      # 排除真实 PDF 原始文件（许可/合规待确认）
├── README.md                       # 本文件
├── tenders/                        # 招标文件（按真实/合成分类，文件名带 real_/synthetic_ 前缀）
│   ├── manifest.json               # 10 份真实招标文件的元数据、URL、SHA-256、policy
│   ├── real/                       # 真实招标 PDF（本地存在，默认不入库），命名 real_tender-<编号>_<日期>_<简称>.pdf
│   └── synthetic/                  # 合成招标文件（当前无样本，预留）
├── materials/                      # 企业材料（按真实/合成分类；真实材料一家企业一个文件夹）
│   ├── real/                       # 8 份真实企业材料，命名 real_material-<编号>_*.pdf
│   │   ├── manifest.json           # 元数据、URL、合规说明
│   │   ├── .gitkeep
│   │   ├── guangzhou-no3-municipal/          # 广州市第三市政工程有限公司（material_real_001）
│   │   ├── beijing-daxing-prequalifying-list/ # 北京大兴公示附件·多家申请人名单（002）
│   │   ├── beijing-ggzy-prequalifying-list/   # 北京 ggzy 公示附件·多家申请人名单（003）
│   │   ├── linqiao-construction/     # 立乔建设集团有限公司（004）
│   │   ├── spdb/                     # 浦发银行 2024 年报（005）
│   │   ├── shanghai-zhiji/           # 上海之几信息科技有限公司（006 中标通知书 + 007 小微声明函）
│   │   └── suzhou-z01-candidates/    # 苏地Z01评标公示·3家候选人（008）
│   └── synthetic/                  # 9 份明确标记的合成企业演示材料（已入库，同一家虚拟企业）
│       ├── manifest.json           # synthetic=true、虚构事实、哈希与测试目的
│       └── xinglan-zhisuan-demo/   # 星澜智算科技（演示）有限公司 synthetic_*.pdf
└── annotations/                    # 评测标注
    ├── tender_001/
    │   ├── requirements.json       # tender_001 的 25 条人工标注要求
    │   └── matching_cases.json     # 10 个匹配/风险案例（合成材料）
    └── tender_004/
        ├── requirements.json       # tender_004 的 15 条整理要求
        └── matching_cases.json     # 11 个匹配/风险案例（真实材料）
```

约定：

- 三个 `manifest.json` 的 `local_path` 均相对 `data/seed/`。
- 真实原始 PDF（`tenders/real/**/*.pdf`、`materials/real/**/*.pdf`）因为再分发许可未明示或含公开主体信息，**只保存在本地并由 `data/seed/.gitignore` 排除，不提交 Git**；其他工作区可按 manifest 的 URL 重新下载并校验 SHA-256（manifest 的 `local_path` 已更新为新路径/文件名）。
- 合成 PDF、三个 manifest 和 `annotations/` 下的标注文件提交入库。
- 原 `excerpts/` 只有说明性占位文件、没有实际摘录，已移除；标注原文片段统一保存在 `annotations/*/requirements.json` 的 `source_text` 中。

## 2. 真实公开招标文件（10 份）

全部位于 `data/seed/tenders/real/`（本地忽略，文件名以 `real_` 开头标明真实性；合成招标文件预留 `tenders/synthetic/`，当前无样本）。其中 `tender_001`~`tender_003` 为初始 3 份，`tender_004`/`006`/`007`/`008`/`010` 为 2026-12-21 扩充的 5 份，`tender_011`/`012` 为 2026-12-23 配对调研新增。精确 URL、公告日期、文件特征与再分发说明见 `tenders/manifest.json`。

| document_id | 场景 | 标题 | 页数 | 大小(bytes) | SHA-256 |
|---|---|---|---:|---:|---|
| `tender_001` | IT/软件（AIGC 与算力平台） | 河南广播电视台大象 AI 技术支撑平台项目招标文件 | 73 | 1,264,772 | `7e16b5137715f100a8bdc6affdf4ba0cb2ce4296dd566c0976e4e30d867f43b7` |
| `tender_002` | 货物/系统集成（无人机海上察打一体系统） | 防城港市商务局集成式无人机海上察打一体系统项目招标文件（定稿）(11.10) | 82 | 665,229 | `1e587f70a4e847f2a069dab3a1fc5a3b919e64aa9e2d1a428fd0a3811ecc708d` |
| `tender_003` | 服务（产业园物业采购） | 克拉玛依人力资源服务产业园物业采购公开招标采购文件 | 57 | 507,807 | `1996934cc0c75c3dfac201efbd71a0dbe9c4505cf5388b2fa4582bc758c7b322` |
| `tender_004` | 工程 / 设计施工总承包（EPC） | 大连海事大学屋面防水维修工程设计施工总承包项目招标文件（JHCG2025-0426） | 152 | 1,727,062 | `07e00ca629f8fe8c4db243068d7e06e7b27826913ceb24c972bb9019f7b7a6fc` |
| `tender_006` | 货物+装修 / 指挥中心建设 | 三门峡检察院指挥中心建设项目招标文件 | 141 | 2,517,315 | `ad7c15e4d36acd35bb98c2c67634149cb39d156206680dcb14eb6fb9d3f9129e` |
| `tender_007` | 货物 / AIGC 教学平台 | 中南大学 AIGC 教学平台项目招标文件 | 104 | 986,331 | `ee013b0d186b7db87c568da66f229c96578ba12682682bbe98ae8698d8fc3abb` |
| `tender_008` | 货物 / 医疗设备（示范文本） | 安徽医科大超声仪采购项目招标文件 | 68 | 581,009 | `75081836854463cbec1297628d48e03f8ff31bbf939fc44de9a9ce01a248eb11` |
| `tender_010` | 货物 / 评分细则密集 | 上海市评分细则密集样本招标文件 | 31 | 1,072,365 | `ae9b200554c2a9788f87ef1effca5a4f12b4cbf90a169abdc55a3dd816e75afb` |
| `tender_011` | 服务 / 医疗信息化系统 | 常州市第一人民医院教育教学管理系统项目招标文件（JSZC-320400-JZCG-G2026-0333，废标后以 0408 重招，与 material_real_006/007 配对） | 80 | 2,711,859 | `55816c43b63b44515a2431277b402d7661a2e4d7f78e2fda5508a479989adc0d` |
| `tender_012` | 工程 / 设计服务 | 数智科创城G区方案设计、初步设计、施工图设计及后续服务招标文件（A3300000090010871001001） | 138 | 1,207,630 | `199c5152f93d806814b32531d9b7794ada7f02642837db18271f1e717fa1252c` |

主要来源与获取说明：

- `tender_001`：采购公告 `infoId=1824442`；附件位于同项目结果公告页 `infoId=1839291`（URL 见 `tenders/manifest.json`）。
- `tender_002`：中国政府采购网公开招标公告直接链接广西政府采购云平台对象存储 PDF。
- `tender_003`：中国政府采购网公开招标公告直接链接新疆政府采购云平台对象存储 PDF。
- `tender_004`/`006`/`007`/`008`/`010`：公开招标公告/政府采购平台附件；来源站点、下载 URL、日期与哈希见 `tenders/manifest.json` 和 `experiments/dataset/SOURCE_RESEARCH_EXPANDED.md`。

难点覆盖情况：

- 三份初始样本均有资格/评分表格，其中 `tender_001` 有资格审查、符合性审查、包一/包二评分标准表；`tender_003` 有资格要求、评分标准、无效投标条款及 `★` 实质性要求。
- 要求分散多个章节：完整招标文件覆盖公告/须知/采购需求/评审或评分/合同/格式等，同一要求常跨章节呼应。
- 扩充样本覆盖工程 EPC、指挥中心建设、教学平台、医疗设备、评分细则密集等更多版面与条款形态；**未取得/未选用纯扫描招标文件**，均为带文本层的 PDF。扫描/OCR 对照样本留待后续追加。

## 3. 企业材料

### 3.1 真实企业材料（8 份，`committed_to_git=false`）

全部位于 `data/seed/materials/real/<企业或来源-slug>/`（本地忽略，一家企业一个文件夹，文件名以 `real_` 开头），精确 URL、哈希、合规说明见 `materials/real/manifest.json`：

| document_id | 企业文件夹 | 类型 | 说明 | 页数 | 大小(bytes) |
|---|---|---|---|---:|---:|
| `material_real_001` | `guangzhou-no3-municipal/`（广州市第三市政工程有限公司） | 中标候选人公示信息表 | 东莞公共资源交易中心附件 | 2 | 78,607 |
| `material_real_002` | `beijing-daxing-prequalifying-list/`（多家申请人名单） | 中标候选人公示附件 | 北京市大兴区政府网站附件 | 7 | 150,571 |
| `material_real_003` | `beijing-ggzy-prequalifying-list/`（多家申请人名单） | 中标候选人公示附件 | 北京市公共资源交易平台附件 | 7 | 159,200 |
| `material_real_004` | `linqiao-construction/`（立乔建设集团有限公司） | 中标候选人公示信息表 | 公共资源交易公示附件（百度智能云 CDN） | 3 | 107,753 |
| `material_real_005` | `spdb/`（浦发银行） | 上市公司年度报告（含审计报告） | 上海证券交易所浦发银行 2024 年报 | 444 | 39,565,794 |
| `material_real_006` | `shanghai-zhiji/`（上海之几信息科技有限公司） | 中标通知书 | 江苏政采云附件，¥168.5万，与 tender_011 同项目配对 | 1 | 94,083 |
| `material_real_007` | `shanghai-zhiji/`（上海之几信息科技有限公司） | 小微企业声明函 | 随中标公告公示的投标文件附件，与 tender_011 配对 | 1 | 136,457 |
| `material_real_008` | `suzhou-z01-candidates/`（鸿灌环境/江苏成章/中天建设 3家） | 评标结果公示 | 苏州公共资源交易平台附件 | 4 | 176,903 |

> 合规提示：真实企业公示信息/上市公司年报含公开主体信息；仅用于内部研究与展示评测，外发或再分发前须重新评估合规要求；真实分析仍需逐份勾选“允许外部处理”。其中 `material_real_005` 约 38MB，仍只保存在本地，不入 Git。

### 3.2 合成企业材料（9 份，`synthetic: true`）

全部位于 `data/seed/materials/synthetic/xinglan-zhisuan-demo/`（同一家虚拟企业一个文件夹，文件名以 `synthetic_` 开头），已提交入库。每份 PDF 同时具有：

- 文件名以 `synthetic_` 开头；
- PDF 内可见水印 `合成演示材料 | SYNTHETIC`、顶部红字 `SYNTHETIC | 合成演示材料 | 非真实文件`、页脚 `synthetic: true`；
- `materials/synthetic/manifest.json` 中 `synthetic: true`、`origin: "synthetic"`；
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

## 4. 标注与评测样本（`annotations/`）

### 4.1 `annotations/tender_001/`

- `requirements.json`：主样本 `tender_001` 的 **25 条**人工标注要求，类别分布 `qualification` 6、`business` 4、`technical` 6、`scoring` 4、`submission` 5。
  - 标注者：EXP-01 执行代理逐页阅读并手工录入（非自动批量抽取）；**未经人类领域专家或第二标注者独立复核**。
  - 每条字段：`requirement_id`、`category`、`description`、`mandatory`、`document_id`、`page_number`、`printed_page_number`、`source_text`、`package_scope`、`annotation_notes.{atomicity,mandatory,uncertainty}`。
  - `source_text` 为对应页面的连续原文片段，**不含省略号或模型补写**；`validate.py` 对 `source_text` 和页面文本统一去除空白后做连续子串匹配（接受 `pdftotext` 默认与 `-layout` 任一输出模式）。
- `matching_cases.json`：**10 个案例**，参考日期 `2025-08-28`，覆盖六类状态：`matched` 3、`missing` 2、`mismatch` 2、`expired` 1、`pending_review` 1、`partially_matched` 1；材料来源为 `materials/synthetic/manifest.json` 的 9 份合成材料。

### 4.2 `annotations/tender_004/`

- `requirements.json`：扩充样本 `tender_004` 的 **15 条**人工整理要求，覆盖 `qualification` 7、`submission` 3、`business` 2、`scoring` 2、`technical` 1；参考日期 `2025-05-16`。
- `matching_cases.json`：**11 个案例**，参考日期 `2025-05-16`，状态分布 `matched` 2、`partially_matched` 1、`mismatch` 3、`missing` 2、`pending_review` 3；材料来源为 `materials/real/manifest.json` 中 4 份真实中标候选人公示材料（`material_real_001`~`004`）。
- 跨项目材料仅作为候选证据用于测试检索与判定边界：数值/条款等价（如投标有效期 90 日）可正向匹配；其它项目的工期、保证金、资质类别不得当作对 `tender_004` 的响应。

### 4.3 匹配状态口径

六类状态：`matched`、`missing`、`partially_matched`、`mismatch`、`expired`、`pending_review`。

- `missing`：当前材料集中未找到证据；不得表述为企业实际不具备资格。
- `expired`：证据存在但有效期截至参考日期已过期。
- `pending_review`：存在跨文档冲突/信息不足，不能自动下结论，需人工复核。
- `partially_matched`：部分要素匹配但完整性/形式仍不足。
- `missing` 案例的 `evidence` 必须为空；`material_ids` 可列出检索过的候选材料（也可为空），仅表示检索范围而非证据。

## 5. JSON 数据结构

三个 manifest 顶层均含 `schema_version`、`dataset`、`generated_at`、`paths_are_relative_to: "data/seed/"`、`files`、`counts`，并附各自的数据政策/合规说明：

- `tenders/manifest.json`：8 份真实招标文件。每项含 `document_id`、`title`、`file_name`、`local_path`、`origin: "public_real"`、`synthetic: false`、`download_url`、来源页面/公告 URL、`retrieved_at`、`sha256`、`size_bytes`、`page_count`、`language`、`redistribution_note`、`committed_to_git: false` 等。
- `materials/real/manifest.json`：5 份真实企业材料，字段同上，并含 `compliance_note`。
- `materials/synthetic/manifest.json`：9 份合成材料。顶层额外含 `synthetic: true`、`notice`、`company_name`、`company_credit_code`、`generator`；每项含 `document_id`/`material_id`、`origin: "synthetic"`、`synthetic: true`、`committed_to_git: true`、`generation_method`、`test_purpose`/`purpose`、`document_type`、`valid_from`、`valid_until`、`facts` 等。

标注文件通过 `document_id` 关联招标文件、通过 `material_id(s)` 关联材料清单；`validate.py` 会检查清单、哈希、PDF 页数、原文引文与案例元数据一致性。

## 6. 真实与合成边界

- `public_real` 的真实招标文件/企业材料仅作为解析/匹配/演示样本；未宣称其允许再分发，真实 PDF 均不入库。
- `synthetic` 的 9 份文件全部为虚构演示材料，不能作为真实证照、资质或业绩证明，不得用于真实投标或商业活动。
- 合成材料文件名、PDF 页面水印/页脚、`materials/synthetic/manifest.json` 均有明确标记。
- 未收集真实员工身份证、联系方式、银行信息、私有投标文件或企业敏感材料；合成证件中的身份证标识、联系人、金额等均为虚构占位。
- 本任务没有 Mock 模型输出；`annotations/` 下文件是人工/规则整理结果，未调用模型生成。

## 7. 重新获取真实原始文件（新工作区/CI）

真实 PDF 的路径、URL、SHA-256 均保存在 `tenders/manifest.json` 与 `materials/real/manifest.json`。在仓库根目录可按 manifest 批量下载并校验：

```bash
python3 - <<'PY'
import hashlib, json, shutil, urllib.request
from pathlib import Path

seed = Path("data/seed")
for rel in ("tenders/manifest.json", "materials/real/manifest.json"):
    data = json.loads((seed / rel).read_text(encoding="utf-8"))
    for entry in data["files"]:
        path = seed / entry["local_path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            print("downloading", entry["document_id"], "->", path)
            req = urllib.request.Request(
                entry["download_url"], headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=60) as resp, path.open("wb") as fh:
                shutil.copyfileobj(resp, fh)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digest == entry["sha256"], f"sha256 mismatch: {entry['document_id']}"
        print("OK", entry["document_id"])
PY
```

若某 URL 返回 403/过期，以清单中的 `announcement_url` / `source_page_or_site` 为准重新定位附件；若站点更新导致哈希变化，不要静默替换，需记录到 `experiments/dataset/SOURCE_RESEARCH*.md` 和对应 manifest。

## 8. 校验方法

```bash
# 完整校验（本地真实 PDF 已存在；安装 poppler-utils 时还会校验页数、哈希与原文引文）
python3 experiments/dataset/validate.py

# 仅校验 JSON/合成材料（未下载真实 PDF 时使用）
python3 experiments/dataset/validate.py --allow-missing-raw
```

`validate.py` 主要使用 Python 标准库；`pdftotext`/`pdfinfo` 存在时自动加强校验，不存在时给出 warning 而不崩溃。校验内容包括：

- 三个 manifest 的路径、必填字段、origin/synthetic/committed_to_git 约束、文件大小/SHA-256、PDF 页数、合成材料 PDF 文本标记；
- `tender_001` 25 条与 `tender_004` 15 条要求标注的字段、类别覆盖、页码与 `source_text` 原文连续匹配；
- 两个 `matching_cases.json` 的案例数量/状态汇总一致性、`requirement_id`/`material_id` 引用、`missing` 语义声明，以及所有 evidence quote 在对应 PDF 页/全文中的连续匹配。

## 9. 已知限制与集成提示

- 真实 PDF 不入库，依赖网络重新获取；当前本地工作区已有真实 PDF（被忽略）可用于运行解析/评测实验。
- Ground Truth 为单标注者（AI 执行代理）整理，建议协调者抽查，第二标注者复核属于后续工作。
- 没有纯扫描样本；扫描/OCR 评估需另找样本或后续追加。
- 合成材料为小型单页 PDF，不是复杂扫描件；覆盖了资质/认证/业绩/人员/财务/技术响应及过期、日期不符、名称冲突变体。
- 集成方可读取：
  - 招标文件/真实材料：`tenders/manifest.json`、`materials/real/manifest.json`（本地 PDF 需自行重新下载）；
  - 合成材料：`materials/synthetic/*.pdf` + `materials/synthetic/manifest.json`（已入库）；
  - 标注：`annotations/tender_001/` 与 `annotations/tender_004/`。
- 本目录由 EXP-01 维护；其他任务可读取但不要修改。
