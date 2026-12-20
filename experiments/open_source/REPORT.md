# EXP-02 同类项目与可复用开源技术调研报告

- 核验日期：2026-12-20（所有版本、链接、许可证均以当日实际访问结果为准）
- 研究范围：招投标审查同类项目、中文 PDF/版面/表格/OCR、RAG 知识库、LLM 工作流、前端证据交互
- 独占目录：`experiments/open_source/`
- 复现环境与真实命令见 [REPRODUCTION.md](REPRODUCTION.md)；深度证据见 [PROJECT_CARDS.md](PROJECT_CARDS.md)

## 1. 结论摘要

1. **没有发现成熟到可以直接整体复用的招投标“要求→证据→规则→风险”开源产品。** 存在几个方向高度接近的小型项目（`rag-tender`、`tender-review-kit` 等），但均处于早期/单人维护阶段，且明确标注真实模型链路或准确率未完成验收。它们适合作为**数据模型、原文校验和人工复核的参考实现**，不适合直接搬进 TenderMind。
2. **PyMuPDF 适合作为 PDF 页码、文本、bbox 和表格提取的直接复用底座，但必须正视 AGPL-3.0。** 本地实测（合成中文 PDF）一次通过文本、1-based 页码、`search_for` 短语 bbox 和 3×3 表格提取；扫描页需另配 Tesseract 中文语言包或 RapidOCR，OCR 结果需要后处理（实测出现“1 0 0”这类空格噪声）。
3. **Docling 的代码许可证宽松（MIT）、结构化 provenance（页码+bbox）设计完整，但部署和模型许可比 PyMuPDF 重。** 本地合成样例上，配置 `onnxruntime` 后中文文本与表格（含简单合成扫描页 OCR）均正确；未配置 `onnxruntime` 时 RapidOCR 阶段失败但 CLI 仍退出 0，且同一 JSON 内文本/表格 provenance 为 `BOTTOMLEFT`、单元格 bbox 为 `TOPLEFT`，集成时需显式校验。代码 MIT 不代表全部模型权重同许可；默认模型、VLM/OCR preset 需逐个核查。
4. **MinerU 的中文复杂文档能力与输出契约最贴近 TenderMind，但当前许可已不是纯 AGPL/Apache。** 代码采用 Apache-2.0 加附加条款（超大规模商用门槛、在线服务必须标注 MinerU）；模型权重许可因版本而异（例如 `MinerU2.5-Pro-2605-1.2B` 为 Apache-2.0，`MinerU2.5-2509-1.2B` 为 AGPL-3.0，ONNX 资源包声明原模型保留各自许可）。其 0-based `page_idx`、归一化 bbox 的中间格式值得借鉴，但完整链路较重，本次未实测。
5. **PaddleOCR 是中文 OCR/版面/表格的强候选，RAGFlow 是重平台而非单模块。** PaddleOCR 文档宣称 PP-StructureV3 可给出文本与表格单元格坐标；RAGFlow 宣称引用可追溯和分块可视化，但 Docker 栈要求约 4 核/16GB 内存/50GB 磁盘，作为 Hackathon MVP 的证据库过重。
6. **LLM 工作流不需要 LangGraph。** TenderMind 当前核心链路是有限状态、可人工复核的确定性流程；简单状态机 + Function Calling + 确定性规则/原文校验就够。LangGraph 的持久化、流式、human-in-the-loop 能力有价值，但 P0 引入只会增加概念和依赖成本。
7. **前端证据交互优先选 PDF.js 文本层/高亮能力。** React 19 项目可用 MIT 的 `react-pdf` 11.1.0（`Page` 提供 `pageNumber`、`renderTextLayer`、`customTextRenderer`、`onGetTextSuccess`）；若 React 版本或构建链受限，直接用 Apache-2.0 的 PDF.js 6.5.438 更可控。两者都只负责“渲染/定位/高亮”，符合性矩阵和审核状态仍需自建。

## 2. 方法、证据等级与边界

- **文档/源码核验**：实际访问 GitHub 仓库、raw 源码/README/LICENSE、`git ls-remote` 标签、PyPI/npm registry 和 Hugging Face 模型卡。版本与 commit 均写明来源（详见第 9 节）。
- **本地实测**：只对 PyMuPDF 与 Docling 做了最小安装/样例复现；其余候选只做源码/文档核验，没有声称“已运行”。
- **数据真实性**：复现使用脚本生成的**合成中文 PDF**（无真实企业、证书或项目数据），不是真实招标文件，也不代表生产准确率。
- **未验证项**：未运行 PaddleOCR、MinerU、RAGFlow、LangGraph、PDF.js/react-pdf 的实际业务样例；未对模型准确率、吞吐、内存峰值做系统基准。
- **许可证边界**：只做技术调研中的许可证文本核对，不构成法律意见；正式采用前由协调者/法务确认。

## 3. 同类产品与项目扫描

### 3.1 搜索结论

以“招投标智能审查 / 投标资格匹配 / 合同与文档合规审查 / 企业知识库 / 证据追溯”等关键词搜索并核验 GitHub 项目后：

- **未发现成熟、可直接整体复用的同类开源实现**。没有找到同时具备“中文招标解析 + 企业证据匹配 + 规则判定 + 可追溯页码证据 + 可维护社区/版本发布”的完整项目。
- 发现若干方向相近的早期项目，主要作为设计参考：

| 项目 | 核验结果（2026-12-20） | 与 TenderMind 的关系 | 建议 |
|---|---|---|---|
| [HunterLzap/rag-tender](https://github.com/HunterLzap/rag-tender) | MIT；HEAD `b5e0f8e`（2026-10-22）；GitHub API 显示约 85 stars；无 release tag | 最接近：企业资料库、招标/投标解析、要求→企业事实匹配、规则核验、原页证据、人工复核、导出 | **参考实现**，不整体搬用；借鉴 `SourceSpan`/原文校验/分级判定。项目自述真实模型与准确率未验收 |
| [matongAI-lab/tender-review-kit](https://github.com/matongAI-lab/tender-review-kit) | MIT；HEAD `360119b`（2026-09-30 push）；README 标注 v0.1.10，但最新可见 tag 为 v0.1.6；约 59 stars | 面向 AI agent 的招标文件审查 skill：关键词/判词库 + 大模型判断 + 程序护栏 + Excel；不是独立软件 | 借鉴“确定性扫描 + 模型判断 + 输出护栏”分层与判词库思路；不作为解析/证据引擎 |
| [Router0824/BidPilot-AI](https://github.com/Router0824/BidPilot-AI) | AGPL-3.0；tag `v1.2.0`；约 102 stars；2026-12-02 push | 投标 Agent 工作台，含要求矩阵、材料引用、审查与 Word 导出 | 观察即可；AGPL 与产品化程度使其不适合直接复用 |
| [zhiyuanvision-lang/tender-bid-checker-bidmatch](https://github.com/zhiyuanvision-lang/tender-bid-checker-bidmatch) | 搜索出现，但 GitHub API 返回 404，未能核验源码/许可证 | 无法确认存在性与许可 | **不列入候选**，不作为依据 |

> 结论：不要把“搜索到相似仓库”误判为“已有可复用方案”。同类项目的最大价值是验证业务链路可行，以及提供数据模型/交互参考。

### 3.2 从 `rag-tender` 可借鉴的具体设计

以下为阅读 `rag-tender` 源码/交接文档得到的证据（未运行其服务）：

- **证据模型**：`backend/app/domain/document_ir.py` 及 `backend/app/services/suggestions.py` 保存 `SourceSpan`、`page_id`、`bbox_json`、逐行 `word_spans`；来源定位能回到原文页与坐标。
- **原文约束**：`PROJECT_STATE.md` 记录模型返回必须带 `block_id + quote` 并回查原文，数值/日期/单位由程序核验；缺证据默认 `needs_review`。
- **分层判定**：`backend/tests/test_rules.py` 包含证书有效期、缺失数字、组合 any 条件、强制要求缺证据进入待复核、单位换算等测试（仓库共 71 个 `def test_`，本次未执行）。
- **明确边界**：其交接文档写明“已验证离线业务流程与模拟模型链路；真实服务的接口兼容性、提取准确率及扫描页转写质量尚未进行最终验收”，且主模型/Embedding 真实调用在开发阶段关闭。
- **许可**：根目录 `LICENSE` 为 MIT（Copyright (c) 2026 RAG-Tender Assistant contributors）。
- **不直接复用的原因**：它是完整前后端/DB 应用（FastAPI + SQLAlchemy + SQLite + React/MUI，要求 Python ≥3.13），并非可拆出的稳定库；且真实准确率未验收，直接搬用会把其未验证假设带入 TenderMind。

## 4. 统一候选矩阵

说明：
- “是否实测”仅指本任务是否实际安装并运行；`否` 表示只做源码/文档核验。
- “中文文档能力 / 证据定位”中未写“本地实测”的均为**文档或源码宣称**。
- 版本/commit 的完整来源与链接见第 9 节。

| 项目链接 | 类别 | 版本 / commit（核验日期） | 许可证 | 中文文档能力 | 证据定位 | 部署成本 | 是否实测 | 结论 |
|---|---|---|---|---|---|---|---|---|
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | PDF 解析/渲染 | 2.3（PyPI 2026-12-18）；tag `2.3` `09f4ff9`；HEAD `565b5d4` | AGPL-3.0 或商业许可 | **本地实测**：中文文本层、表格提取正常；扫描页需 Tesseract 中文语言包/RapidOCR，OCR 文本有空格噪声 | **本地实测**：`get_text("dict")` 返回 block bbox；`search_for()` 返回短语 bbox；`find_tables()` 返回表格及单元格结构；页码由 page index 控制 | pip wheel，分钟级安装；CPU 可运行；AGPL/商业许可与后续 ML 版面依赖需评估 | 是（最小复现） | **直接复用候选（需先定许可策略）**：做文本/表格/bbox 基础层 |
| [Docling](https://github.com/docling-project/docling) | 版面/表格/OCR/结构化文档 | 2.159.1（PyPI 2026-12-16）；tag `v2.159.1` `75bbd03`；HEAD `f3fc4a6`（2026-12-20） | 代码 MIT；模型权重各自许可（见卡片；部分 preset 为 modified OpenRAIL-M） | 文档宣称多 OCR 引擎（Tesseract/EasyOCR/RapidOCR/Surya 等）；**本地实测**：配置 `onnxruntime` + RapidOCR `ch` 后，合成中文文本层页与简单合成扫描页文本/3×3 表格均正确 | `DoclingDocument` item 带 `prov.page_no` 与 `bbox`，lossless JSON；**实测发现 provenance 为 BOTTOMLEFT 而单元格 bbox 为 TOPLEFT，需转换** | 依赖重（默认安装拉入 torch/CUDA 依赖，本次 `/tmp` 7.7GB 配额失败；改 `--torch-backend cpu` 后 venv 约 1.6GB + 模型缓存约 1.7GB）；首次下载模型；CPU 转换 2 页合成 PDF 约 12s | 是（最小复现，详见 REPRODUCTION） | **结构化解析候选 + 数据模型参考**；与 PyMuPDF/MinerU 由 EXP-03 对比后再选主解析器；逐个模型核查许可；注意缺少 onnxruntime 时可能“部分成功”但退出码 0 |
| [MinerU](https://github.com/opendatalab/MinerU) | 中文复杂文档解析/OCR/表格/公式 | 4.4.6（PyPI 2026-12-13）；tag `mineru-4.4.6-released` peeled `6aeea47`；HEAD `b9dce50` | 代码 `LicenseRef-MinerU-Open-Source-License`（Apache-2.0 + 附加条款）；模型权重各自许可 | 文档/源码宣称 PP-DocLayoutV2 + PP-OCRv6（中文）+ PP-FormulaNet + SlanetPlus；支持 PDF/图片/Office/OFD 等；**未实测** | `middle_json` / `structured_content` 保留 0-based `page_idx`、`locator`、bbox（0-1000 归一化或 null）；`docs/zh/reference/output_files.md` | 基础包含 ONNX Runtime + llama.cpp，可 CPU；standard 需 VLM 权重；模型与依赖较大；有 GPU 更佳 | 否 | **中文复杂文档最强候选但最重**；P0 不必引入，先看 EXP-03 是否真的需要公式/扫描页；若采用须满足许可标注/门槛 |
| [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | 中文 OCR/版面/表格/文档解析 | 3.8.0（PyPI 2026-12-03）；tag `v3.8.0` `5cf9233` | 代码 Apache-2.0（模型单独核查） | 文档宣称 PP-OCRv6、PP-StructureV3、PaddleOCR-VL 1.8；中文强；**未实测** | PP-StructureV3 文档宣称提供文本坐标、表格单元格坐标，输出 JSON/Markdown；**未实测** | 依赖 PaddlePaddle/PaddleX；模型下载；PP-StructureV3/VL 需较多资源；CPU/GPU | 否 | **中文 OCR/表格专项候选**；只在 EXP-03 发现解析缺口时考虑，避免与 Docling/MinerU 同时引入 |
| [RAGFlow](https://github.com/infiniflow/ragflow) | RAG/文档知识库平台 | v1.1.0（tag `v1.1.0` `43ee1ef`；HEAD `99b7142`；2026-12-20） | Apache-2.0 | 文档宣称支持 PDF/扫描件/表格等；1.0 起 DeepDoc 用 CPU 做 layout/OCR/table；**未实测** | 文档宣称 grounded citations / traceable citations 与 chunk 可视化；**未核实页码/bbox 级证据契约** | 重：Docker Compose 依赖 ES/MySQL/MinIO/Kvrocks/NATS/ClickHouse 等；README 建议 4C/16GB RAM/50GB disk；源码启动需 Go 1.27/Clang 等 | 否 | **不采用完整平台**；借鉴分块可视化/引用展示；未来知识库需求再评估 |
| [LangGraph](https://github.com/langchain-ai/langgraph) | LLM 工作流/Agent 编排 | 1.3.5（PyPI 2026-12-18）；tag `1.3.5` `452cf7c`；HEAD `88bcebd` | MIT | 不适用（编排框架，不做文档解析） | 提供状态/checkpoint/人工介入原语；证据定位和规则需自建 | pip 安装；引入图/状态/checkpoint 概念与依赖；支持 durable execution、streaming、human-in-the-loop | 否 | **P0 不采用**；简单状态机 + Function Calling 足够；仅在多步异步审批/恢复复杂化后再评估 |
| [PDF.js](https://github.com/mozilla/pdf.js) | 浏览器 PDF 渲染 | 6.5.438（npm 2026-11-01）；tag `v6.5.438` `0a41533` | Apache-2.0 | 支持文本层、选区、cMaps 非拉丁字符渲染；**未实测** | `getTextContent()` 提供文本项；`TextLayerBuilder` 生成位置匹配文本层；`TextHighlighter` 对查找结果做高亮；页码由 viewer/page index 管理 | 纯前端；需提供匹配版本 worker；Node ≥22.22.3/24.15/26 | 否 | **直接复用底座**；适合自定义证据高亮/页码跳转 |
| [react-pdf](https://github.com/wojtekmaj/react-pdf) | React PDF 查看器 | 11.1.0（npm 2026-11-14）；tag `v11.1.0` `aa36493`；HEAD `d0d632d` | MIT | 依赖 PDF.js；README 说明需配置 cMaps 以正确渲染非拉丁字符；**未实测** | `<Page>` props：`pageNumber`/`pageIndex`、`renderTextLayer`、`customTextRenderer`、`onGetTextSuccess`；可结合 bbox 做高亮 | React 19+、Node ≥22.13；必须锁定与 `pdfjs-dist` 6.5.438 一致的 worker | 否 | **React 19 下的直接复用候选**；否则直接用 PDF.js 或核对可用版本 |
| [rag-tender](https://github.com/HunterLzap/rag-tender) | 同类：招投标复核 | HEAD `b5e0f8e`（2026-10-22）；无 tag | MIT | PDF 文本/表格用 pdfplumber/pypdfium2；扫描页依赖视觉模型/人工；**未实测** | `SourceSpan` 保存 page、bbox、原文；模型引用需回查原文；有 `needs_review` 兜底 | FastAPI + SQLAlchemy + SQLite FTS5/向量缓存 + React/MUI；Python ≥3.13 | 否（源码/文档核验） | **参考实现，不整体搬用**；借鉴证据模型、确定性规则与人工复核 |
| [tender-review-kit](https://github.com/matongAI-lab/tender-review-kit) | 同类：招标审查 skill | HEAD `360119b`；README 标 v0.1.10，最新 tag v0.1.6 | MIT | 面向 AI agent 的 PDF/Word 关键词扫描 + 模型复核；中文场景；**未实测** | README 称每条输出带行号出处（非页码/bbox 级）；**未实测** | 轻量 Python 脚本，但依赖外部 AI agent，不是独立软件 | 否 | **借鉴判词库与护栏**；不作为解析/证据底座 |

### 4.1 不建议引入的复杂平台/过度设计

- **RAGFlow 整套平台**：为 MVP 引入 ES/MySQL/MinIO/NATS 等多服务、4C/16GB/50GB 起步，且其引用是否达到 TenderMind 需要的页码+bbox+原文校验契约未经证实。TenderMind 需要的是结构化证据，不是通用聊天知识库。
- **LangGraph / 多 Agent 平台**：当前链路步骤固定、需要人工确认和确定性规则；引入图编排、checkpoint、Agent 协议会增加调试面，不直接产生证据准确性。
- **同时安装多个重解析器**：Docling/MinerU/PaddleOCR 的模型、依赖和许可成本会叠加；应由 EXP-03 用一份统一中文样本做对比后选 1 个主解析器（+ 可选 OCR 后端）。
- **为“支持扫描件”默认上大 VLM**：先验证扫描页在样本中的比例和 Tesseract/RapidOCR 是否足够；视觉模型会引入权重许可、显存/成本与稳定性问题。

## 5. 选型影响判断（按验收关注点）

### 5.1 页码证据

- **必须自己定义契约**：外部项目的“页码”不一定从 1 开始。MinerU 的 `page_idx` 从 0 开始，需显式转成 1-based `page_number`；PDF.js/react-pdf 使用 0-based index 或 `pageNumber`，前端跳转时不要混用。
- **bbox 单位/原点**：PyMuPDF 使用 PDF 页面坐标系（默认左上为原点、单位 point，具体随页面变换矩阵；本任务未做旋转页/裁切框测试）；MinerU 输出 0-1000 归一化 bbox；Docling 实测文本/表格 provenance 为 `BOTTOMLEFT`、表格单元格 bbox 为 `TOPLEFT`（同一文档内即不统一）。共享契约必须记录来源坐标系与归一化方式，不能把不同解析器的 bbox 直接混存。
- **推荐**：无论选哪个解析器，统一输出 `{document_id, page_number(1-based), source_text, bbox?}`；`source_text` 必须回查原文；bbox 缺失写 `null`，不伪造。

### 5.2 中文表格

- 本次 PyMuPDF 合成 3×3 有框线中文表格提取正确，但它是规则/图形线检测，不等同于复杂合并单元格、跨页表或无线框表。
- MinerU/PaddleOCR/Docling 都宣称具备表格结构识别模型，但本任务未实测中文表格准确率；不能用宣传指标直接判定。
- **交给 EXP-03 的最小对照**：同一份真实中文招标文件中的合并单元格/跨页表/无线框表，比较单元格文本、行列结构、bbox 是否可用；若只需要“表格文本进入要求抽取”，PyMuPDF + 人工校对可能已足够。

### 5.3 扫描件

- PyMuPDF 实测：无文字层页面 `char_count=0`；安装/配置中文语言包后 OCR 成功但产生空格噪声（如“1 0 0 万元”），直接用于规则匹配会误判数值。
- Docling 支持多 OCR 引擎（本次最小复现见 REPRODUCTION）；MinerU/PaddleOCR 面向中文扫描件更强但更重。
- **推荐**：先实现“检测无文字层页面 → 显式标记需 OCR/人工复核”的 fail-closed 流程；不要把 OCR 文本直接当成确定证据，数值/日期应经过清洗与规则校验。

### 5.4 规则引擎

- 调研中没有发现可直接复用的中文招投标规则引擎；`rag-tender` 和 `tender-review-kit` 都是自建确定性规则/护栏。
- 结论：规则判断应保持为**代码 + 可测试的函数**（货币/单位/日期/证书有效期/主体一致性），LLM 只负责抽取与候选匹配；这与计划书的六类状态和 `missing` 保守语义一致。
- `rag-tender` 的 `test_rules.py` 与 `tender-review-kit` 的“判词库 + 护栏”可作为测试用例来源参考（不是代码复用）。

### 5.5 部署复杂度

- **低**：PyMuPDF（单 wheel，AGPL/商业许可）、PDF.js/react-pdf（前端库）。
- **中**：Docling（Python 依赖+模型下载，代码 MIT，模型许可逐项核查）、PaddleOCR（Paddle 生态+模型）。
- **高**：MinerU 完整档（ONNX/llama.cpp + VLM/公式/表格权重）、RAGFlow（多容器基础设施）、LangGraph（非部署重，但架构复杂度高）。

## 6. 按优先级的建议

### P0：可直接复用及复用边界

1. **PyMuPDF（或经许可确认的替代 PDF 库）作为 MVP PDF 证据基础层候选**：
   - 复用：逐页文本/block bbox、`search_for` 精确短语定位、简单表格提取、页面渲染；
   - 边界：不要把 AGPL 代码复制进闭源分发而不处理许可；ML 版面能力本次未验证；OCR 结果必须后处理与复核；复杂表格/扫描页交给 EXP-03 决策。
   - **许可决策需协调者确认**：若 TenderMind 以开源方式发布/内部演示，可评估 AGPL 合规；若未来闭源商用，需预算商业许可或采用宽松许可的替代组合。
2. **PDF.js 文本层 + 高亮（React 19 项目可用 react-pdf 11.1.0）作为前端证据定位基础**：
   - 复用：PDF 渲染、页码跳转、文本层、选区/高亮、candidate bbox 叠加；
   - 边界：符合性矩阵、六类状态、人工审核流、证据链面板需自建；锁定 `pdfjs-dist` 与 worker 版本；中文 cMap 资源需配置。
3. **最小规则与证据校验层自建**：
   - 统一共享契约（1-based 物理页码、原文回查、bbox 可空）；确定性数值/日期规则 + `needs_review` 兜底；不要用向量相似度直接下结论。

### P1：仅借鉴的数据结构或交互

- **rag-tender**：`SourceSpan`/`EvidenceFact`/`Decision` 分离、模型引用回查、企业材料与项目解耦、原页标注/人工复核与导出流程。
- **MinerU**：`structured_content` 的页/item/span/locator/bbox 结构、`page_idx` 与 `page_number` 的显式区分、页码命名与图片资产命名规则。
- **tender-review-kit**：关键词/判词库扫描 + 模型判断 + 程序护栏的分层，以及“列事实带出处、不下最终结论”的输出约束。
- **RAGFlow**：chunk 可视化/引用展示的交互思路；不引入其多服务部署。

### 暂不采用 / 待实测再定

- **RAGFlow、LangGraph**：P0 明确不引入。
- **MinerU / PaddleOCR / Docling 作为主解析器**：等待 EXP-03 统一中文样本对比（中文表格、扫描页、页码+bbox、部署成本）后再决定；本次只确认 Docling/PyMuPDF 的最小球级可运行性。
- **任何未核验真实模型准确率的“相似项目”**：不整库引入。

## 7. 仍需 EXP-03 / EXP-04 实测的问题

1. 真实中文招标 PDF 中：文本层缺失比例、扫描页比例、复杂表格（合并单元格/跨页/无线框）比例。
2. PyMuPDF、Docling（及可选 MinerU/PaddleOCR）在相同样本上的：表头/合并单元格结构正确率、bbox 与原文可回查率、中文 OCR 字符错误率、速度/内存。
3. OCR 噪声对数值/日期规则的影响，及需要的前处理/校验策略。
4. Docling/MinerU 输出转成共享证据 JSON 时的页码/坐标系/单位转换与保真度。
5. EXP-04 的模型抽取是否稳定返回可回查的 `source_text`；在证据不足时是否能保守落到 `needs_review`。
6. 前端在真实 PDF 上的 bbox 叠加/文本高亮对齐（旋转页、缩放、cMap 中文显示）。

## 8. 交付物对应关系

- [PROJECT_CARDS.md](PROJECT_CARDS.md)：PyMuPDF、Docling、MinerU 三个深度候选的证据与源码位置。
- [REPRODUCTION.md](REPRODUCTION.md)：实际安装/运行命令、结果、日志摘要与失败记录。
- [DELIVERY.md](DELIVERY.md)：统一模板交付说明、边界、风险、待决策事项与 Git 信息。
- `repro/`：本次自写的最小复现脚本与结果 JSON（第三方源码/模型/虚拟环境均未入库）。
- `references/`：核验来源与文本摘录笔记。

## 9. 来源与核验记录（2026-12-20）

### 9.1 版本、标签与仓库数据

| 项目 | 来源 URL | 核验结果 |
|---|---|---|
| PyMuPDF | https://github.com/pymupdf/PyMuPDF ；https://pypi.org/pypi/pymupdf/json | GitHub API：11,355 stars，AGPL-3.0，pushed 2026-12-19；PyPI 2.3（2026-12-18）；tag `2.3`=`09f4ff9e...`；HEAD `565b5d4e...`（2026-12-18）；`COPYING` 为 AGPL-3.0 |
| Docling | https://github.com/docling-project/docling ；https://pypi.org/pypi/docling/json | GitHub API：72,190 stars，MIT，pushed 2026-12-20；PyPI 2.159.1（2026-12-16）；tag `v2.159.1`=`75bbd034...`；HEAD `f3fc4a6b...`（2026-12-20） |
| MinerU | https://github.com/opendatalab/MinerU ；https://pypi.org/pypi/mineru/json | GitHub API：85,453 stars，GitHub 显示 NOASSERTION（自定义许可），pushed 2026-12-20；PyPI 4.4.6（2026-12-13）；tag `mineru-4.4.6-released` peeled `6aeea477...`；HEAD `b9dce50f...` |
| PaddleOCR | https://github.com/PaddlePaddle/PaddleOCR ；https://pypi.org/pypi/paddleocr/json | GitHub API：94,709 stars，Apache-2.0，pushed 2026-12-03；PyPI 3.8.0（2026-12-03）；tag `v3.8.0`=`5cf92330...` |
| RAGFlow | https://github.com/infiniflow/ragflow ；raw `v1.1.0/README.md`、`LICENSE` | GitHub API：95,709 stars，Apache-2.0，pushed 2026-12-19；tag `v1.1.0`=`43ee1ef6...`；HEAD `99b71423...`；README 注明 2026-11-06 发布 1.0.0，v1.1.0 为核验标签 |
| LangGraph | https://github.com/langchain-ai/langgraph ；https://pypi.org/pypi/langgraph/json | GitHub API：46,536 stars，MIT，pushed 2026-12-20；PyPI 1.3.5（2026-12-18）；tag `1.3.5`=`452cf7cd...`；HEAD `88bcebd3...` |
| PDF.js | https://github.com/mozilla/pdf.js ；npm registry `pdfjs-dist` | GitHub API：54,303 stars，Apache-2.0，pushed 2026-12-19；npm `pdfjs-dist` 6.5.438（2026-11-01）；tag `v6.5.438`=`0a415334...`；HEAD `c6f6fb2d...` |
| react-pdf | https://github.com/wojtekmaj/react-pdf ；npm registry `react-pdf` | GitHub API：11,207 stars，MIT，pushed 2026-12-16；npm `react-pdf` 11.1.0（2026-11-14）；tag `v11.1.0`=`aa36493d...`；HEAD `d0d632dd...` |
| rag-tender | https://github.com/HunterLzap/rag-tender | GitHub API：85 stars，MIT，pushed 2026-10-22；HEAD `b5e0f8e4...`（2026-10-22）；无 tag |
| tender-review-kit | https://github.com/matongAI-lab/tender-review-kit | GitHub API：59 stars，MIT，pushed 2026-09-30；HEAD `360119b5...`；README 标 v0.1.10，最新可见 tag v0.1.6 |
| BidPilot-AI | https://github.com/Router0824/BidPilot-AI | GitHub API：102 stars，AGPL-3.0，pushed 2026-12-02；tag v1.2.0（未深入核验） |

### 9.2 关键源码/文档证据

- PyMuPDF：`COPYING`（AGPL-3.0）；`README.md` 第 27、101、176、293、470-473、788-789 行（定位/表格/OCR/本地运行/许可）；`docs/recipes-text.rst` 第 130 行表格说明；`docs/installation.rst` 第 384-415 行（Tesseract 数据与 `TESSDATA_PREFIX`）。
- Docling：`LICENSE`（MIT）；`README.md` 第 38-42、154-155 行（导出、OCR、本地执行、模型许可提示）；`docs/usage/model_catalog.md`（OCR 引擎、TableFormer、VLM 许可提示）；`docs/concepts/chunking.md`（原生 chunker）；`docling-core` 的 `docling_core/types/doc/document.py`（`ProvenanceItem`/`page_no`/`bbox` 校验相关代码）。
- MinerU：`LICENSE.md`（Apache-2.0 + 附加条款）；`pyproject.toml` 第 8 行许可标识、第 12 行 Python `>=3.11,<3.15`；`docs/zh/reference/output_files.md`（0-based `page_idx`、bbox、structured content）；`docs/proposals/structured-content-schema.md`；`mineru/model/registry.py`（模型仓库映射）；Hugging Face 模型卡（见 9.3）。
- PaddleOCR：`README.md`（PP-OCRv6/PP-StructureV3/PaddleOCR-VL、坐标宣称）；`pyproject.toml`（Apache License 2.0、`paddlex[ocr-core]>=3.8.0`）；`LICENSE`。
- RAGFlow：`v1.1.0/README.md`（Grounded citations、Local Deployment 资源建议、DeepDoc CPU 说明）；`v1.1.0/LICENSE`（Apache-2.0）；`docker/README.md`（Go 服务、依赖服务）。
- LangGraph：`libs/langgraph/README.md`（durable execution/streaming/human-in-the-loop/persistence）；`LICENSE`（MIT）。
- PDF.js：`src/display/api.js`（`getTextContent` 等 API）；`web/text_layer_builder.js`（`TextLayerBuilder`、`TextHighlighter`）；`web/text_highlighter.js`（查找高亮）；`package.json`（Apache-2.0、Node engines）。
- react-pdf：`README.md`（React 19/Node 22.13、text layer/annotations、non-latin cMaps、`customTextRenderer`）；`packages/react-pdf/package.json`（`pdfjs-dist: 6.5.438`）；`packages/react-pdf/src/Page.tsx`（text layer props）。
- rag-tender：`backend/app/services/parser.py`（pdfplumber/pypdfium2、bbox/word_spans）；`backend/app/services/suggestions.py`、`retrieval.py`（SourceSpan/bbox）；`PROJECT_STATE.md`（架构、离线验证边界与未验收声明）；`backend/tests/test_rules.py`。
- tender-review-kit：`README.md`（WIP、程序护栏/判词库、行号出处、MIT）；`LICENSE`。

### 9.3 模型权重来源（仅核验元数据，不下载权重）

- Docling 默认布局模型 `docling-project/docling-layout-heron`：Hugging Face API 显示 Apache-2.0；`docling-project/docling-models` 显示 `cdla-permissive-2.0` 与 `apache-2.0`；`ibm-granite/granite-docling-258M` 显示 Apache-2.0。`docs/usage/model_catalog.md` 指出 `surya_ocr2_5` preset 的权重使用 modified OpenRAIL-M（有营收/融资门槛），说明**不能把代码 MIT 等同于所有模型权重许可**。
- MinerU：`opendatalab/MinerU-4_models_torch` 模型卡标 Apache-2.0；`opendatalab/MinerU-4_models_onnx` 模型卡未标注统一 license，并声明 original models retain their respective licenses；`opendatalab/MinerU2.5-Pro-2605-1.2B` 与 `MinerU2.5-Pro-2604-1.2B` 为 Apache-2.0；`opendatalab/MinerU2.5-2509-1.2B` 为 AGPL-3.0。
- PaddleOCR：本次仅核验代码仓 `LICENSE`/`pyproject.toml` 为 Apache-2.0；各模型权重卡未逐一核验，采用前需补查。
- PyMuPDF：开源版 AGPL-3.0，商业许可由 Artifex 提供（见 README 许可段）；安装的 wheel 自带 MuPDF，无单独模型权重。

> 说明：GitHub API 初次批量请求时出现若干 `SSL: UNEXPECTED_EOF_WHILE_READING` 瞬时错误，随后使用 `curl --retry`/`git ls-remote`/raw 文件补齐核验；未能核验的 `zhiyuanvision-lang/tender-bid-checker-bidmatch` 未列入推荐或实证结论。
