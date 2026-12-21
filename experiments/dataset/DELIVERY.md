# EXP-01 交付说明（DELIVERY）

任务：公开数据集搜集与种子评测集（EXP-01）
日期：2026-12-20
分支：`explore/dataset`
独占目录：`data/seed/`、`experiments/dataset/`

## 1. 任务与结论

已完成 P0 范围内的种子数据集与最小 Ground Truth：

- 搜集并下载了 **3 份真实、公开可访问的中文招标文件 PDF**，覆盖 IT/软件、货物/系统集成、物业服务三个场景，来源、公告页、附件页、日期、大小、页数和 SHA-256 均已记录在 `data/seed/tenders/manifest.json`。
- 生成并提交了 **9 份明确标记 `synthetic: true` 的小型合成企业材料 PDF**（营业执照、ISO9001 有效证书、ISO27001 过期变体、3 份不同用途的业绩证明、人员资质、2024 财务审计报告摘要、含负偏离的技术参数响应表），支持正向、缺失、不匹配、过期、冲突、部分匹配测试。
- 以 `tender_001`（河南广播电视台大象 AI 技术支撑平台项目招标文件）为主样本，完成 **25 条**人工阅读式原子要求标注，覆盖 `qualification`(6)、`business`(4)、`technical`(6)、`scoring`(4)、`submission`(5)，每条含物理页码、连续原文、`mandatory` 及拆分/强制性/不确定项说明。
- 设计并写入 **10 个**匹配/风险案例，覆盖六类状态：`matched` 3、`missing` 2、`mismatch` 2、`expired` 1、`pending_review` 1（跨文档名称/信用代码冲突）、`partially_matched` 1，所有缺失案例均明确“missing 仅表示当前材料集中未找到证据，不代表企业实际不具备资格”。

最重要的三条结论：

1. **可以建立可复现的真实招标文件种子集**：3 份完整公开招标 PDF（73/82/57 页）均带文本层，URL+哈希可复核；`tender_001` 同时包含资格表、符合性审查表、双包评分表和 ★ 参数，且有跨章节口径差异（交货期、故障响应时限、平台域名），适合做解析/匹配主样本。
2. **单靠公开平台 HTML 直取不稳定，但中国政府采购网静态公告页 + 省级平台附件 URL 可稳定复现**：汇总页/搜索页存在 403/频控，实际公告文章页和附件对象存储可访问；关键是把公告页、实际发现附件页面、直链分开记录（`tender_001` 三者不同）。
3. **合成材料足以支撑六类状态的最小匹配闭环**：9 份材料已覆盖过期证书、日期早于门槛的业绩、名称/信用代码冲突、摘要不完整、技术参数负偏离与缺失证据，可直接供 EXP-04 验证规则；但真实招标 PDF 许可待确认暂未入库，且未取得纯扫描样本。

## 2. 变更清单

### 数据（`data/seed/`，由 EXP-01 独占）

- `data/seed/tenders/manifest.json`：8 份真实招标文件元数据（原始 3 份 + 扩充 5 份），含 URL、SHA-256、大小、页数、特征、来源说明、再分发说明与数据政策；真实企业材料与合成材料分别见 `data/seed/materials/real/manifest.json` 与 `data/seed/materials/synthetic/manifest.json`。
- `data/seed/annotations/tender_001/requirements.json`：主样本 `tender_001` 25 条人工标注要求（含 `requirement_id`、类别、描述、`mandatory`、`document_id`、`page_number`、`printed_page_number`、`source_text`、`package_scope`、`annotation_notes`）。
- `data/seed/annotations/tender_001/matching_cases.json`：10 个匹配/风险案例，参考日期 `2025-08-28`，覆盖六类状态。
- `data/seed/README.md`：目录结构、真实/合成边界、Schema、重新获取命令、校验方法、已知限制与集成提示。
- `data/seed/.gitignore`：排除 `tenders/raw/*.pdf` 与 `materials/real/*.pdf` 真实 PDF（保留各自 `.gitkeep`）。
- `data/seed/tenders/raw/`：3 份真实公开 PDF 的本地副本（**被 `.gitignore` 排除，不提交进 Git**；可用 README 第 6 节命令重新下载）。
- `data/seed/materials/synthetic/`：9 份合成 PDF + `materials/synthetic/manifest.json`（含 `synthetic: true`、虚构事实字段、哈希、测试目的）。
- 原 `data/seed/excerpts/` 仅为说明性占位，已在 2026-12-21 结构整理时移除。

### 代码与文档（`experiments/dataset/`，由 EXP-01 独占）

- `experiments/dataset/generate_synthetic.py`：可复现生成 9 份合成 PDF 与 `materials/synthetic/manifest.json`（使用 reportlab，固定元数据/invariant，重复生成哈希一致）。
- `experiments/dataset/validate.py`：标准库优先的校验脚本，校验 JSON/路径/哈希/大小/页数/source_text 连续匹配/合成标记/案例语义。
- `experiments/dataset/SOURCE_RESEARCH.md`：平台调研记录、候选与淘汰原因、扫描件调研结论、许可记录。
- `experiments/dataset/DELIVERY.md`：本文件。
- `experiments/dataset/.gitignore`：排除缓存/虚拟环境/日志。

### 未修改 / 未提交

- 未修改根目录 `README.md`、`docs/exploration/*`、其他任务目录、根级 `.gitignore`、依赖、Docker、CI。
- 未将 3 份原始公开招标 PDF 提交进 Git（仅存于当前工作区 `data/seed/tenders/raw/`，由局部 `.gitignore` 排除）。
- 未创建任何 PR、未 push、未 merge/rebase。

## 3. 运行/复现方法

环境版本（实际验证）：

- Python `3.14.6`
- reportlab `5.1.2`（仅生成合成 PDF 时需要；合成 PDF 已提交）
- poppler-utils：`pdftotext version 26.12.0`（校验脚本可选增强，用于页数和原文匹配）
- git `2.56.1`

依赖安装：本轮无需新增依赖；如环境缺少 reportlab，安装 `pip install reportlab` 仅用于重新生成合成 PDF；运行已提交数据校验只需 Python 标准库，poppler-utils 可选。

运行/校验命令：

```bash
# 1) 重新生成合成材料（可选；会写出 9 个 PDF 和 materials/synthetic/manifest.json）
python3 experiments/dataset/generate_synthetic.py

# 2) 完整校验（需先按 data/seed/README.md 下载真实 PDF 到 tenders/raw/ 与 materials/real/）
python3 experiments/dataset/validate.py

# 3) 未下载真实 PDF 时仅校验 JSON/合成材料
python3 experiments/dataset/validate.py --allow-missing-raw

# 4) 数据一致性（提交前）
git diff --check
```

输入：`data/seed/tenders/manifest.json`、`data/seed/materials/real/manifest.json`、`data/seed/materials/synthetic/manifest.json`、`data/seed/annotations/` 及本地真实 PDF / 合成 PDF。
预期输出：`validate.py` 打印实际检查数并输出 `ALL CHECKS PASSED`，退出码 0；重新生成合成材料后 9 个 PDF 的 SHA-256 与 `materials/synthetic/manifest.json` 保持一致。

## 4. 实际验证记录

均于 2026-12-20 在本工作区实际执行：

1. **真实 PDF 下载与打开检查**
   - `pdfinfo` / `pdftotext`（poppler 26.12.0）与 `sha256sum` 已实际运行：
     - `tender_001` 73 页，1,264,772 bytes，约 44,939 文本字符，5 图像对象，SHA-256 `7e16b513...f43b7`。
     - `tender_002` 82 页，665,229 bytes，约 60,798 文本字符，6 图像对象，SHA-256 `1e587f70...cc708d`。
     - `tender_003` 57 页，507,807 bytes，约 34,585 文本字符，0 图像对象，SHA-256 `1996934c...c7b322`。
   - 结果：3 份均可打开且文本可提取；未发现纯扫描件。
2. **合成材料生成与确定性**
   - `python3 experiments/dataset/generate_synthetic.py` 连续运行两次并对比 9 个 PDF 的 `sha256sum`：`diff` 无差异，输出 `DETERMINISTIC_OK`；每次生成 9 份单页 PDF（约 4.2–4.5 KB），`pdftotext` 每份可提取约 640–768 字符。
   - 抽样用 `pdftoppm -png -r 80 -singlefile` 渲染 `synthetic_01` 与 `synthetic_09` 人工目视检查：水印 `合成演示材料 | SYNTHETIC`、顶部红字、表格与页脚均可见；初次渲染发现 `·` 在 CID 字体缺字形，已替换为 `|` 并重新生成校验，无缺字框。
3. **数据校验脚本**
   - 首次运行 `python3 experiments/dataset/validate.py`：`checks passed: 1087/1090`，发现 2 条案例证据引文与 PDF 文本不一致（`case_002` 有效期格式、`case_009` 完整性说明文本）以及缺少 `DELIVERY.md`；已修正引文并补齐文档。
   - 最终运行 `python3 experiments/dataset/validate.py`：**`checks passed: 1090/1090` → `ALL CHECKS PASSED`，退出码 0**。其中包含：
     - manifest 12 项（真实 3、合成 9）必填字段、路径、大小、SHA-256、PDF 页数；
     - 合成材料 9 份的 `synthetic=true`、文件名/元数据/PDF 文本标记及与 `materials/synthetic/manifest.json` 哈希一致；
     - Ground Truth 25 条：类别齐全、字段完整、`source_text` 在对应物理页连续匹配（空白不敏感，默认与 `-layout` 任一提取结果）；
     - 匹配案例 10 个：状态合法、引用存在、2 missing/2 mismatch/1 expired/1 跨文档冲突、缺失声明齐全、证据引文在合成 PDF 中匹配。
   - 另实际运行 `python3 experiments/dataset/validate.py --allow-missing-raw`：**`checks passed: 1090/1090` → `ALL CHECKS PASSED`，退出码 0**（本地 raw 文件仍存在，因此同样完成文件校验）。
4. **Git 检查**：提交前运行 `git diff --check` 与 `git status --short`，无空白错误；结果见第 10 节。
5. **失败/受限记录**：动态采购站点页面无法直接静态解析；中国政府采购网首页/列表 403 与搜索频控；未取得纯扫描件；首次校验失败项已修复。以上均记录在 `SOURCE_RESEARCH.md` 与 `README.md`。

## 5. 数据与依赖来源

### 5.1 数据来源

- `tender_001`：河南省政府采购网公开招标文件，采购公告 `https://zfcg.henan.gov.cn/henan/content?infoId=1824442&channelCode=H600101`（2025-08-07），附件链接实际出现在同项目结果公告页 `https://zfcg.henan.gov.cn/henan/content?infoId=1839291&channelCode=H600102&bz=1`，直链 `https://zfcg.henan.gov.cn/cmsweb81e27e/henan/rootfiles/2025/08/29/12e6777fac844d5095afae7b52b32de2.pdf`。
- `tender_002`：中国政府采购网公告 `http://www.ccgp.gov.cn/cggg/dfgg/gkzb/202611/t20261110_27656373.htm`（2026-11-10），附件直链 `https://obs.gcy.zfcg.gxzf.gov.cn/guangxi-xc-gov-open-doc/1024FPA/450302/10014175141/202611/3b74b893-1608-4231-bd9c-0b123217debf.pdf`。
- `tender_003`：中国政府采购网公告 `http://www.ccgp.gov.cn/cggg/dfgg/gkzb/202612/t20261219_27913765.htm`（2026-12-19），附件直链 `https://zcy-gov-open-doc.oss-cn-north-2-gov-1.aliyuncs.com/1023FP/650299/10012238490/202612/615b06d8-ff3a-4174-806f-669e96ee86e7.pdf`。
- 搜索与候选来源、备选文件/URL、平台访问限制详见 `experiments/dataset/SOURCE_RESEARCH.md`。
- 合成材料来源：`experiments/dataset/generate_synthetic.py` 自行生成，无第三方数据、图片、Logo 或真实企业/个人信息。

### 5.2 依赖与许可

- 本轮交付运行不引入任何第三方代码仓库或运行时服务依赖；未使用 API Key、Cookie 或令牌。
- 生成合成 PDF 使用已安装的 Python 标准库 + reportlab 5.1.2（开源库，未复制进仓库；合成 PDF 已入库，消费方无需安装）。
- 校验使用 Python 标准库，可选调用系统 poppler-utils（未复制进仓库）。
- 三份真实 PDF 的页面未明示 CC 等开放许可，按任务约定标记为“仅内部研究，入库/再分发待确认”，暂不提交 Git。
- 合成材料为项目自产虚构样本，可提交仓库。

## 6. Mock 与真实边界

- **真实处理/真实数据**：`tender_001/002/003` 是实际下载的公开政府采购招标文件 PDF；`annotations/tender_001/requirements.json` 的 `source_text` 是逐条在对应 PDF 页面上匹配校验过的连续原文片段；`annotations/tender_001/matching_cases.json` 的预期状态是基于 `tender_001` 明示规则与参考日期整理，不是模型预测输出。
- **合成/演示数据**：`data/seed/materials/synthetic/` 下 9 份 PDF 全部是虚构合成材料；文件名 `synthetic_*`、PDF 可见水印与页脚、`materials/synthetic/manifest.json` 均明确 `synthetic: true`。虚构公司为“星澜智算科技（演示）有限公司”，信用代码 `SYNTHETIC-DEMO-910001`，人物 `演示人员甲/乙`，所有编号、金额、项目、地址均为虚构。
- **没有 Mock 模型输出**：本任务未调用 LLM/Mock provider 生成标注或匹配结果；25 条要求和 10 个案例由执行代理阅读原文后手工整理（非自动批量抽取，亦未调用真实模型分析接口）。
- **未伪造证据**：未生成伪造扫描件；未在 JSON 中保存伪造的 `bbox`（poppler 文本提取未提供可靠坐标，故未提供该字段）。
- 合成材料不可用于真实投标、资质申报或商业证明；`missing` 状态不表示企业实际不具备资格。

## 7. 已知问题与风险

- **真实文件许可风险**：三份公开招标 PDF 未明示再分发许可，当前未提交进 Git；其他工作区/CI 需要联网重新下载（提供 URL + SHA-256）。若 URL 失效或站点更新导致哈希变化，需要重新定位并记录。
- **标注者单一**：Ground Truth 由 AI 执行代理逐页阅读手工整理，未经人类领域专家或第二标注者复核，可能遗漏隐含要求或判断偏差；P0 未做一致性检查（属 P1）。
- **无纯扫描样本**：三份 PDF 均有文本层；`tender_001`/`tender_003` 表格复杂、列布局导致 `pdftotext` 将行标签插入文本行，故个别 `source_text` 只取单元格中连续可引用片段，上下文写入 `annotation_notes`。OCR/扫描对照尚未验证。
- **合成材料规模与形式**：9 份均为单页、文本型 PDF，不是复杂扫描件；`syn_003`/`syn_006` 是故意设置的过期/冲突变体，需按 `materials/synthetic/manifest.json` 的测试目的使用，不能脱离场景当成一致性材料集。
- **规则不确定项**：`tender_001` 中“★”参数是评分扣分项还是废标项、故障响应 24 小时 vs 12/72 小时、`≥约 18.5 小时` 边界、平台域名不一致等已标注在 `annotation_notes.uncertainty`，自动规则实现前需协调者/评审口径。
- **性能/环境**：数据很小（真实 PDF 共约 2.4 MB），无性能压力；校验脚本依赖 `pdftotext` 时需安装 poppler-utils；无 poppler 时会跳过原文匹配并 warning，不会崩溃。

## 8. 集成建议

- **优先复用文件**：
  - 主样本：`tender_001`（PDF 本地 `data/seed/tenders/raw/henan_ai_support_platform_tender_2025.pdf`，元数据 `tenders/manifest.json`，标注 `annotations/tender_001/requirements.json`）。
  - 合成材料：`data/seed/materials/synthetic/*.pdf` + `materials/synthetic/manifest.json`，可直接给 EXP-04/EXP-05 做匹配正反例与演示数据。
  - 匹配验证：`data/seed/annotations/tender_001/matching_cases.json`（含期望状态与理由），建议作为 EXP-04 回归测试基线。
- **建议共享的最小 Schema**：
  - 要求证据字段沿用 README 5.1：`document_id`、`page_number`、`source_text`（另存 `printed_page_number`）。解析器输出应保留物理页码和连续原文；如无可靠 bbox 不要填伪造坐标。
  - 匹配结果枚举统一六类；`missing` 必须带语义说明“当前材料集中未找到证据，不代表企业实际不具备资格”。
  - 合成文件元数据必须带 `synthetic: true`；真实文件 `origin: public_real`。
- **匹配实现提示**：
  - `source_text` 校验/匹配建议使用去空白后连续子串匹配；表格类原文可能只是单元格的连续片段，最好同时关联同一评审因素/表格上下文或人工复核。
  - 案例参考日期固定为 `2025-08-28`；过期判定需以该参考日（或实际评审基准日）计算，不要用当前系统日期替代历史招标项目的投标截止日。
  - 评分项 `mandatory=false`，勿把★参数负偏离自动等同于资格废标（`tender_001` p64 明确为扣分）。
- **不兼容/注意事项**：
  - 原始真实 PDF 未提交到 Git，其他工作区直接运行解析前需按 `data/seed/README.md` 下载；不要在未授权情况下把 `tenders/raw/*.pdf`、`materials/real/*.pdf` 加入提交。
  - 当前 Ground Truth 仅覆盖 `tender_001`，且 25 条是 P0 小样本，不是全量招标文件要求抽取；不要把它当作 `tender_002/003` 的标注。
  - `tender_001` 的结构化表格字段划分（包一/包二）需注意 `package_scope`；合成 `syn_009` 是故意负偏离的响应表，不是有效投标模板。
  - 若后续采用全量/OCR 扫描样本，需新增文本层/OCR 对照与页码证据验证，本轮 `validate.py` 不支持 OCR。
- **可用命令**：`python3 experiments/dataset/validate.py`；重新生成合成材料 `python3 experiments/dataset/generate_synthetic.py`（应保持哈希一致）。

## 9. 需要协调者决定的问题

1. **真实原始 PDF 是否允许提交入库**：当前因平台未明示再分发许可，3 份公开 PDF `committed_to_git=false`、仅本地存在；请确认是否允许入库，或维持“仅记录 URL/哈希、各工作区按 README 重新下载”的策略。
2. **主样本是否确认选择 `tender_001`**：其 IT/软件场景、双包评分表、跨章节差异适合做“要求→证据→规则”主演示；若协调者更希望服务类主样本，可切换到 `tender_003`（需另做人工标注或复用方法）。
3. **是否追加 P1 扫描/OCR 对照组与第二标注者复核**：本轮未取得真实纯扫描招标文件，且 Ground Truth 为单标注者（AI 执行代理）整理；是否需要追加扫描样本或人工专家抽查，将影响 EXP-03/04 的 OCR 与标注一致性范围。
4. **是否允许后续扩充到 10–15 份企业材料 / 30–50 条要求**：本轮严格限制在 P0（9 份合成材料、25 条要求、10 个案例）；如需扩充由协调者按 P1 授权。

## 10. Git 信息

- 基线 commit：`70f26b3`（`docs: add parallel exploration tasks`）
- 最终分支：`explore/dataset`
- 交付 commit（包含全部代码、数据、文档与合成材料）：`01650b791f3946d218fc27fc88c27bd78020e3e9`（提交信息 `explore(dataset): add verified tender seed corpus and synthetic materials`）
- 其上仅追加一次回填本 DELIVERY Git 字段的文档提交；最终分支 HEAD 准确 hash 见交付回报与 `git rev-parse HEAD`（回填提交不改变程序/数据文件内容）。
- 提交约定：仅本地 commit，未 push、未 merge/rebase main、未创建 PR。
