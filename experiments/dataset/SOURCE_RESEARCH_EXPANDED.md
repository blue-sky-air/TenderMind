# EXP-01 扩充真实数据集来源调研（SOURCE_RESEARCH_EXPANDED）

调研与下载日期：2026-12-21
范围：在原有 3 份真实招标文件（`data/seed/tenders/manifest.json`）基础上，继续搜集**公开可获取的真实招标文件**与**真实企业材料**，用于界面展示与符合性测评。
方法：普通 HTTP(S) 请求访问公开公告页与公开附件；不编写爬虫、不登录、不绕过验证码/反爬/访问控制；所有下载文件均做 PDF 有效性、`pdfinfo` 页数、`pdftotext` 文本层与 SHA-256 校验。

---

## 1. 本轮新增并已校验的真实文件（10 份）

原始 PDF 分别保存在 `data/seed/tenders/raw/` 与 `data/seed/materials/real/`，被 `data/seed/.gitignore` 的 `tenders/raw/*.pdf`、`materials/real/*.pdf` 排除，不提交 Git。机器可读元数据见 `data/seed/tenders/manifest.json` 与 `data/seed/materials/real/manifest.json`。

### 1.1 新增真实招标文件（5 份，补齐工程/医疗/AIGC 教学/评分密集等场景）

| document_id | 场景 | 来源 | 公告/附件 URL | 页数 | 大小(bytes) | SHA-256 |
|---|---|---|---|---:|---:|---|
| `tender_004` | 工程 / 设计施工总承包（EPC），辽宁大连 | 中国政府采购网附件 | `http://download.ccgp.gov.cn/oss/download?uuid=6279AF10341F3F1E7FC66C749B1042` | 152 | 1,727,062 | `07e00ca629f8fe8c4db243068d7e06e7b27826913ceb24c972bb9019f7b7a6fc` |
| `tender_006` | 货物+装修 / 检察院公益诉讼指挥中心，河南三门峡 | 河南省政府采购网分站附件 | `https://huangchuan.zfcg.henan.gov.cn/cmsweb81e27e/henan/rootfiles/2025/03/25/0f8c000a3c18429b847b6089110b799a.pdf` | 141 | 2,517,315 | `ad7c15e4d36acd35bb98c2c67634149cb39d156206680dcb14eb6fb9d3f9129e` |
| `tender_007` | 货物 / AIGC 内容创作教学平台，中南大学 | 中南大学采购中心附件 | `https://czzx.csu.edu.cn/cms/contentwh/download.htm?attachmentid=27448224f9c949c79fd792379924deea` | 104 | 986,331 | `ee013b0d186b7db87c568da66f229c96578ba12682682bbe98ae8698d8fc3abb` |
| `tender_008` | 货物 / 便携心脏超声仪，安徽医科大学第一附属医院 | 安徽省政府采购云附件 | `https://anhui-gov-open-doc.oss-cn-hangzhou.aliyuncs.com/1171DL/open/7321213664/1a31b0a3-0f49-4160-b653-417ac775b526.pdf` | 68 | 581,009 | `75081836854463cbec1297628d48e03f8ff31bbf939fc44de9a9ce01a248eb11` |
| `tender_010` | 货物 / 评分细则密集（▲参数、类似业绩、服务人员社保） | 上海市政府采购云附件 | `https://sh-gov-open-doc.oss-cn-shanghai.aliyuncs.com/1014AN/open/5a1748d0-f07b-4d28-abdb-85ff55d5763d.pdf` | 31 | 1,072,365 | `ae9b200554c2a9788f87ef1effca5a4f12b4cbf90a169abdc55a3dd816e75afb` |

补充场景覆盖说明：

- `tender_004` 是本轮最有价值的工程类样本：含资质等级、防水防腐保温专业承包、安全生产许可证、建筑工程注册建造师+B证、中小企业声明函、信用查询、★条款、初步评审表、评分表，且同一要求在 p5/p9/p32/p116/p128/p142 多处呼应，适合做跨章节要求聚合与冲突检测。
- `tender_007` 与原有 `tender_001` 同为 AIGC 场景，但一个是高校教学平台、一个是媒体算力平台，可用于同题异文的对比评测。
- `tender_008` 是安徽省"公开招标文件示范文本"，符合性审查表、★/■/●三级参数、质保延伸评分、业绩时间门槛非常规整，适合做原子要求拆分评测。
- `tender_010` 只有 31 页但评分表极密集（▲参数、环境标志认证、驻场工程师社保、类似业绩），适合做评分项抽取与证据匹配评测。

### 1.2 新增真实企业材料（5 份）

项目原先只有 9 份**合成**企业材料（避免采集真实企业/个人信息）。本轮按用户要求补充公开渠道可获取的真实企业材料。真实材料含公开主体信息，**仅用于内部展示与测评，外发前须重新评估合规**。

| document_id | 材料类型 | 来源 | URL | 页数 | 大小(bytes) | SHA-256 |
|---|---|---|---|---:|---:|---|
| `material_real_001` | 中标候选人公示信息表（东莞市公共资源交易中心） | 政府网站附件 | `http://dgsx.dg.gov.cn/attachment/0/279/279421/4253305.pdf` | 2 | 78,607 | `9a38015c8d4a34cc2271290687c6d0472cb6ebf91ebab52531ced4e77ff71a99` |
| `material_real_002` | 中标候选人公示附件（北京大兴，含资格能力条件/B证） | 区政府网站附件 | `https://www.bjdx.gov.cn/bjsdxqrmzf/zwfw/zdly/zdjsxmpzhss/2289326/2025122916052063442.pdf` | 7 | 150,571 | `a61168fb4f1b52b385d5f6f456ee99c6cc315e4e3abc47f71ed552feab7f7506` |
| `material_real_003` | 中标候选人公示附件（北京市公共资源交易平台） | 政府平台附件 | `https://ggzyfw.beijing.gov.cn/cmsbj/u/cms/cn.gov.bjggzyfw.www/202603/7776845476479.pdf` | 7 | 159,200 | `8c992604d5750675e6c72479bb32c6fa8a6f9e07aa1b9afcbc99757d8cde4b1c` |
| `material_real_004` | 中标候选人公示信息表（立乔建设集团） | 公共资源交易公示 CDN | `https://zhengxin-pub.cdn.bcebos.com/tender/d1dffc1dea3b5e0664799bcb9f59f2fa/立乔建设集团有限公司_中标候选人的公示信息表.pdf` | 3 | 107,753 | `fb8490f8e0b30962e3afcb9fa4d753690d52dbbcff588d1744ade86fe104093b` |
| `material_real_005` | 上市公司 2024 年年度报告（浦发银行 600000，含审计报告） | 上海证券交易所 | `https://big5.sse.com.cn/site/cht/www.sse.com.cn/disclosure/listedinfo/announcement/c/new/2025-03-29/600000_20250329_1OTF.pdf` | 444 | 39,565,794 | `29bfa3e8fc0a55e1df8da991a6edbe3f460ba5d8f5f00e2e81fc9078cd22d94e` |

为什么选择"中标候选人公示信息表"作为真实企业材料：

- 它是官方平台依法公开的评标公示附件，包含**企业名称、注册地址、统一社会信用代码、注册资金、法定代表人、经营范围、资质等级、项目经理证书编号、投标有效期、工期、投标保证金、类似业绩**等结构化事实——正好覆盖系统要核验的营业执照主体一致性、资质、人员证书、业绩时间、保证金等要点。
- 文本层完整、页数少（2–7 页），适合单份上传演示与快速评测。
- `material_real_003` p6 出现"工程设计综合资质甲级""建筑工程专业壹级注册建造师""安全生产考核合格证书（B本）"，可与 `tender_004` 形成真实正向匹配案例。

为什么选择上市公司年报：

- 上交所官方披露、带审计意见的**真实财务报告**，可作为"财务审计报告"材料类型的真实样本（`syn_008` 的合成摘要对应的真实版本）。
- 444 页、表格与脚注密集，适合测试长文档解析与检索召回。
- 注意：上市公司年报不等同于投标文件里的财务报表，只能作为真实财务材料演示，不能假定满足某个具体招标项目的格式要求。

### 1.3 已校验但本轮未下载的候选（保留 URL 供后续扩充）

| 候选 | URL / 来源 | 实测特征 | 未纳入原因 |
|---|---|---|---|
| 黑龙江中储粮公共卫生驿站建设工程（二次） | `http://download.ccgp.gov.cn/oss/download?uuid=5bb468fe-b747-42e5-a1f4-edccb6` | ccgp 下载接口本轮返回失败 | 接口限流/失效；可从黑龙江省政府采购网重新定位 |
| 衡东县体育健身器材购置 HDZC2026-A009 | `http://download.ccgp.gov.cn/oss/download?uuid=2f6e1a3b-6234-4439-ad15-b4c75a` | ccgp 下载接口本轮失败；搜索结果显示 43 页、含检测报告/保险/业绩评分 | 同上；可作为货物类评测补充 |
| 福海县 2027 年教育系统政府采购服务 | `https://zcy-gov-open-doc.oss-cn-north-2-gov-1.aliyuncs.com/1024FPA/654301/10009069069/202612/ecd8f71f-eed8-4dc9-9aa2-cd5c18549d87.pdf` | 67 页、约 37k 字符文本层 | 与 `tender_003` 同属服务类，优先级低 |
| 上海市青浦区财务监理服务框架协议征集文件 | `https://jpg.zfcg.sh.gov.cn/sh-gov-open-doc/1023FP/319900/2100000000081154/202612/9eb4df85-3789-431a-9e29-07b1d09b81eb.pdf` | 83 页、约 48k 字符 | 框架协议征集文件，与已选服务类重复 |
| 疏勒县教育系统保安人员补助项目 | `https://zcy-gov-open-doc.oss-cn-north-2-gov-1.aliyuncs.com/1023FP/653101/10008001919/202612/90cfd432-9988-4ce9-a44b-cd301fb1a3b3.pdf` | 79 页、约 52k 字符、8 图像对象 | 服务类备选 |
| 2025 年黄埔区桥梁健康监测系统建设工程 | CCGP 公告 `https://www.ccgp.gov.cn/cggg/dfgg/gkzb/202508/t20250826_25242278.htm`，附件为 `.zip` | 公告页列出招标文件 ZIP、施工图、委托协议、实质性响应一览表 | 附件为 ZIP，需解压且可能含 DOCX，超出 Phase 1 仅 PDF 的边界 |
| 沪渝蓉高铁上水管道废管、改排工程 | `https://bid.shggzy.com/TPFrame/shdownAttach4WebAction.action?AttachGuid=52b367b9-ca08-47de-93c8-46dc50d1f26b&ClientGuid=5d1f2a49-e840-439a-a648-94fd15f92614&FileCode=gonggaofile&cmd=download` | 完整施工招标文件，含市政三级资质、安全员、B证等 | 上海公共资源交易平台动态下载链接，本轮未实际下载 |
| 中国药科大学江宁校区大学生活动中心施工总承包 | `http://njggzy.nanjing.gov.cn/njxm-prod/api/attach/preview?attachId=1f2d4d76-937a-475a-bf17-ef4c006b8dc7` | 191 页、资格/业绩/社保材料清单完整 | 本轮工程类已选 `tender_004`，作为备选 |
| 贵安新区学府人居工程施工招标 | `http://ztb.guizhou.gov.cn/api/upload/preview/8a8bb7d5-9528-5de1-0195-cc9575763ca0` | 贵州标准施工招标文件 | 备选 |
| 天柱重晶石商品交易服务平台设备采购 | `http://ztb.guizhou.gov.cn/api/upload/preview/8a8bb746-95d7-3512-0195-eb392725243a` | 标准设备采购招标文件；含营业执照/资质/财务审计报告/纳税社保等资格审查资料格式 | 备选，适合设备类资格审查材料研究 |

### 1.4 扫描件 / OCR 样本

与上一轮结论一致：本轮命中的"扫描"多为招标文件中要求投标人提供扫描件的条款，或数字生成的 PDF，**未取得可确认的纯扫描招标文件**。不以数字 PDF 伪造扫描件；扫描/OCR 对照样本仍需后续单独寻找。

---

## 2. 严格意义上的公开"数据集"（不下载原文，供扩展与对照）

这些不是单份招标文件，而是已整理好的数据集/语料，适合做批量抽取、分类和对照评测。本轮只做网页调研，未下载入库。

| 数据集 | 规模 / 许可 | 内容 | 与 TenderMind 的关系 |
|---|---|---|---|
| [tlyyxjz/BidAgent](https://github.com/tlyyxjz/BidAgent) | 620 篇金标（92 人工测试 + 506 预标注开发 + 22 仲裁），Apache-2.0 | 中国政府采购公告字段抽取；每个字段带字符偏移证据；招标公告/中标公告/更正公告；10+ 省级来源 | **最贴近本项目的证据可回查理念**；其"字段无证据即丢弃"与本项目"结论必须回到原文"一致。可借鉴金标构建方式与 unjustified_rate 指标 |
| [Qiaowenshu/bid-announcement-zh-v1.0](https://huggingface.co/datasets/Qiaowenshu/bid-announcement-zh-v1.0) | 2,000 条，MIT | Alpaca 格式招标公告，抽取项目名称/公告类型/行业/预算/采购人/截止时间/开标地址 | 可做公告级信息抽取的批量对照集；但只到公告，不到完整招标文件的条款级要求 |
| [ted-z/bid-report](https://huggingface.co/datasets/ted-z/bid-report) 与 [bid-report2-subset*](https://huggingface.co/datasets/ted-z/bid-report2-subset5) | 未标注许可，需核对 | 招标/中标/废标公告字段抽取（含中标人） | 中标人字段可用于"业绩证明/主体一致性"对照 |
| [DanrunFR/ccgp_trade_detection_data](https://github.com/DanrunFR/ccgp_trade_detection_data) | 15,994 条（8,477 有品目标注），开源 | CCGP 公告标题与货物/工程/服务三级品目分类，含原始 URL | 可做项目类型/行业分类的弱监督对照；为招标样本分层抽样提供依据 |
| [DungLe13/bidding-dataset](https://github.com/DungLe13/bidding-dataset) | MIT | CinBidding 论文用招投标文档信息抽取数据集 | 领域信息抽取对照；语种/场景可能与中文政府采购不同，需核对 |
| [Urwashanza/europrocure-10-public-procurement](https://huggingface.co/datasets/Urwashanza/europrocure-10-public-procurement) | 1,500,356 条，原始 TED 数据 CC BY 4.0 | 欧盟 TED 采购公告，含资格要求/技术 requirements/中标人/金额/CPV 等 | 规模大、许可明确；但语种为多语，作为"字段体系与风险标签"参考，不直接用于中文展示 |
| [MetaGLM/FinGLM reports_list.csv](https://raw.githubusercontent.com/MetaGLM/FinGLM/main/data/reports/reports_list.csv) | 开源清单，PDF 需按链接获取 | A 股上市公司年报 PDF 清单（公司、代码、年度、文件名） | 可批量补充真实财务材料；本轮已取浦发银行年报作为样本 |
| [CnOpenData A股上市公司公告](https://www.cnopendata.com/data/m/financial-news/listed-co-announcement.html) / [丘知年报 TXT](https://www.qqrdata.com/datasets/6db5c9b1-d3ee-58d6-886c-8f084ee1198a) / [年鉴数据网](http://www.nianjiandata.com/index.php/books-agu-shangshigongsi-nianbao.html) | 商业/会员制，许可各异 | 数万份年报 PDF/TXT 与结构化字段 | 需要时再采购；公开上交所链接已足够做小规模演示 |

---

## 3. 许可与合规

- 新增 5 份真实招标 PDF 与 5 份真实企业材料均为公开可获取文件，但页面未明示开放许可或再分发授权。统一标记 `committed_to_git: false`，原始文件只保存在本地 `data/seed/tenders/raw/` 与 `data/seed/materials/real/`（被 `.gitignore` 排除），不对外再分发。
- 真实企业公示材料含真实企业名称、统一社会信用代码、项目负责人姓名与证书编号，属于依法公开的招标评标信息；仍应按个人信息与数据合规要求处理，演示界面展示前确认是否需要脱敏。
- 上市公司年报来自上交所官方披露，可公开查阅；本轮仅取 1 份作为财务材料样本，不做批量抓取。
- 所有真实文件在真实分析模式下仍需逐份勾选"允许外部处理"并填写授权依据；`public_real` 来源不会自动获得外发授权（与根 README 的安全边界一致）。

---

## 4. 复现 / 重新下载

```bash
mkdir -p data/seed/tenders/raw data/seed/materials/real
# 5 份新增招标文件（完整 URL 见 data/seed/tenders/manifest.json 的 download_url）
curl -L --fail -A 'Mozilla/5.0' -o data/seed/tenders/raw/tender_004_dalian_roof_waterproof_epc_2025.pdf \
  'http://download.ccgp.gov.cn/oss/download?uuid=6279AF10341F3F1E7FC66C749B1042'
curl -L --fail -A 'Mozilla/5.0' -o data/seed/tenders/raw/tender_006_sanmenxia_procuratorate_command_2025.pdf \
  'https://huangchuan.zfcg.henan.gov.cn/cmsweb81e27e/henan/rootfiles/2025/03/25/0f8c000a3c18429b847b6089110b799a.pdf'
curl -L --fail -A 'Mozilla/5.0' -o data/seed/tenders/raw/tender_007_csu_aigc_teaching_platform_2026.pdf \
  'https://czzx.csu.edu.cn/cms/contentwh/download.htm?attachmentid=27448224f9c949c79fd792379924deea'
curl -L --fail -A 'Mozilla/5.0' -o data/seed/tenders/raw/tender_008_anhui_medical_ultrasound_2025.pdf \
  'https://anhui-gov-open-doc.oss-cn-hangzhou.aliyuncs.com/1171DL/open/7321213664/1a31b0a3-0f49-4160-b653-417ac775b526.pdf'
curl -L --fail -A 'Mozilla/5.0' -o data/seed/tenders/raw/tender_010_shanghai_scoring_rubric.pdf \
  'https://sh-gov-open-doc.oss-cn-shanghai.aliyuncs.com/1014AN/open/5a1748d0-f07b-4d28-abdb-85ff55d5763d.pdf'
sha256sum data/seed/tenders/raw/*.pdf
```

企业材料与年报 URL 见 `data/seed/materials/real/manifest.json`。若 URL 失效，以"公告/来源页"重新定位附件；若哈希变化，不要静默替换，应记录到本文件与对应 manifest。

---

## 5. 评测用法建议

1. **展示**：在前端创建"大连海事大学屋面防水"项目，上传 `tender_004` 作为招标文件、`material_real_003`/`material_real_004` 作为企业材料，基准日期填 `2025-05-16`，观察资质/建造师/有效期/缺失证书的判定与证据抽屉。
2. **要求抽取评测**：用 `data/seed/annotations/tender_004/requirements.json`（tender_004 的 15 条人工整理要求，覆盖 qualification 7 / submission 3 / business 2 / scoring 2 / technical 1，每条带物理页码与连续原文引文）计算召回率与页码准确率。
3. **匹配判定评测**：用 `data/seed/annotations/tender_004/matching_cases.json`（11 个案例，matched 2 / partially_matched 1 / mismatch 3 / missing 2 / pending_review 3）检查六类状态判定；所有证据引文已按"去空白后连续子串"校验通过。
4. **跨项目证据边界**：案例中特意包含"其它项目的工期/保证金/资质类别"作为候选证据，期望判为 `mismatch`，用于验证系统不会把跨项目数值误判为满足。
5. **长文档压力测试**：`material_real_005`（444 页年报）用于测试检索召回与分块质量。
