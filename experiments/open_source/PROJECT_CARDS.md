# EXP-02 深度候选卡片

核验日期：2026-12-20。以下 3 个深度候选的实际核验深度不同：PyMuPDF 与 Docling 做了最小安装/样例复现（见 [REPRODUCTION.md](REPRODUCTION.md)）；MinerU 仅做源码/文档/模型卡核验，未安装运行。所有源码行号均对应克隆到 `/tmp` 的说明性副本（未提交第三方源码），版本/commit 见每张卡片顶部。

---

## 卡片 1：PyMuPDF

### 1.1 基本事实

- 仓库：https://github.com/pymupdf/PyMuPDF
- 类别：PDF 解析、渲染、编辑、文本/图形/表格提取；2.x 宣称增加 ML 版面分析（本次未验证 ML 部分）。
- 版本/commit：PyPI 2.3（2026-12-18）；tag `2.3` = `09f4ff9e0666e071c71676780d444d9d0e55cbed`；本地克隆 HEAD `565b5d4e8fdeb1661449dd341746544a2f118c1a`（2026-12-18）；GitHub API 约 11,355 stars，pushed 2026-12-19，未归档。
- 许可证：`COPYING` 为 GNU AGPL-3.0；README 第 788-789 行明确“Open source — GNU AGPL v3 ... Commercial — separate commercial licences available from Artifex”。PyPI 元数据为 “Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License”。
- 维护状态：近期仍有提交；本次安装的 PyMuPDF 2.3 同时拉入 `pymupdf-layout`、`pymupdf4llm` 等同系列包（安装日志可见），说明发行包在向 RAG/版面方向扩展。

### 1.2 证据与能力边界

- 文本与坐标：`page.get_text("dict")` 可返回 block/line/span 及 bbox；`page.search_for("...")` 返回命中矩形。**本地实测通过**（见 REPRODUCTION 第 2 节）。
  - 合成页第 1 页 144 字符，block 文本与 bbox 正常；短语“独立承担民事责任”返回 bbox `[180.0, 144.0, 276.0, 158.4]`。
- 表格：`page.find_tables()` 无需外部依赖/AI（`docs/recipes-text.rst` 第 130 行），返回表格 bbox、行列数与单元格文本。**本地实测**在合成 3×3 有框线中文表格上完整提取出 3 行 3 列文本及表格 bbox `[72.0, 260.0, 512.0, 356.0]`。
- 扫描页/OCR：
  - PyMuPDF 自带 Tesseract 引擎支持，但需要语言数据文件；README 第 101-116 行对比 Tesseract 与 RapidOCR，并推荐 RapidOCR 作为整体准确率更高的 OCR 后端（文档宣称，未复现其基准）；`docs/installation.rst` 第 384-415 行说明 Tesseract 语言包与 `TESSDATA_PREFIX` 配置。
  - **本地实测**：无文字层的第 2 页（整页图片）`get_text()` 为 0 字符；直接调用 `get_textpage_ocr(language="chi_sim")` 失败：`FzErrorLibrary: code=3: Tesseract language initialisation failed`（系统 Tesseract 缺少 `chi_sim.traineddata`）。将 `tessdata_fast/chi_sim.traineddata`（2.4MB，Apache-2.0）放到本地目录并设置 `TESSDATA_PREFIX` 后 OCR 成功，约 0.72 秒得到 114 字符；但结果包含空格/换行噪声（如“1 0 0 万元”“1 .投标人”），且 OCR 不恢复表格结构。
- 页码：作为库，物理页顺序由调用方 `enumerate(doc, start=1)` 控制，实测对应 PDF 物理页 1、2；不自动识别印刷页码。
- 结构化 JSON：库本身不产出 TenderMind 需要的“要求 + 证据 + 状态”JSON，只提供文本/坐标/表格等底层数据；需要自建解析封装。
- ML 版面/grounding：README 第 27、39 行宣称 2.x 的 ML 版面分析可输出带页面来源的 Markdown；本次只验证传统 API，**未下载/验证布局模型**。

### 1.3 部署与成本

- 安装：`uv pip install pymupdf`，wheel 安装，本环境约几十秒完成（Python 3.12.16）。
- 运行：CPU 可运行；本合成样例（2 页）总耗时约 0.94 秒（含生成与提取，首次 OCR 另计）。未测大规模内存峰值。
- 外部依赖：基础文本/表格/渲染无外部服务；OCR 需 Tesseract + 语言包或 RapidOCR；AGPL 是最大合规成本。

### 1.4 结论与复用边界

- **可直接复用**：PDF 文本、页级遍历、精确短语搜索与 bbox、简单表格、页面渲染；适合作为 TenderMind 证据提取的底层 PDF 库候选。
- **不可直接假设**：复杂合并单元格/跨页表/无线框表、旋转页坐标系、扫描件质量、ML 版面效果；OCR 输出必须清洗并进入 `pending_review`/规则校验。
- **许可风险**：AGPL-3.0 对网络服务/分发有源代码提供义务；若 TenderMind 后续闭源商用，需商业许可或更换底层库。该决策不在本任务范围内，需协调者确认。

---

## 卡片 2：Docling

### 2.1 基本事实

- 仓库：https://github.com/docling-project/docling
- 类别：多格式文档解析（PDF/DOCX/PPTX/XLSX/HTML/EPUB/图片/音频等）、版面分析、表格结构、OCR、统一文档模型与导出。
- 版本/commit：PyPI 2.159.1（2026-12-16）；tag `v2.159.1` = `75bbd034f05c967a1b38e63995f78b447acf34e2`；本地克隆 HEAD `f3fc4a6b0b9ee10b50decbf555454975cfb5cb8f`（2026-12-20，含 tag 后少量提交）；GitHub API 约 72,190 stars，pushed 2026-12-20，未归档。
- 许可证：代码仓库 `LICENSE` 为 MIT；README 第 154-155 行明确“The Docling codebase is under MIT license. For individual model usage, please refer to the model licenses found in the original packages.”
- 维护状态：非常活跃（LF AI & Data 项目，近期几乎每日提交；2.x 版本号迭代频繁）。

### 2.2 证据与能力边界（源码/文档）

- 结构化模型：`README.md` 第 38 行列出 Markdown、HTML、DocTags、lossless JSON 等导出；第 40-42 行宣称本地/离线执行与多 OCR 支持。`docling-core` 的 `DoclingDocument` 定义 `ProvenanceItem`（含 `page_no`、`bbox`、`charspan`），并在源码中校验 bbox 不得越出页面边界（`docling_core/types/doc/document.py` 中 `page_no`/`_clamp_bbox_to_page` 等）。
- 分块：`docs/concepts/chunking.md` 说明 `HybridChunker` 基于 `DoclingDocument` 直接分块并携带 metadata；`docling_core/transforms/chunker/hybrid_chunker.py` 已核验存在。具体 chunk 级 provenance 字段需接入时实测。
- OCR 引擎：`docs/usage/model_catalog.md` 列出 Tesseract、EasyOCR、RapidOCR、macOS Vision、SuryaOCR 等；`docs/reference/cli.md` 说明 `--ocr-engine rapidocr --ocr-lang ch` 对应简体中文 PP-OCR，支持 BCP-47 tag（如 `iso:zh-Hans`）。
- 表格结构：`TableFormer` 默认 accurate 模式（`pipeline_options.py` 中 `TableFormerMode.ACCURATE`）；文档同时列出 VLM 表格结构方案。未做中文表格准确率实测以外的对比。
- 模型许可：
  - 默认布局模型 `docling-project/docling-layout-heron` 的 Hugging Face 模型卡为 `apache-2.0`；
  - `docling-project/docling-models` 模型卡为 `cdla-permissive-2.0` 与 `apache-2.0`；
  - `ibm-granite/granite-docling-258M` 为 `apache-2.0`；
  - `docs/usage/model_catalog.md` 说明 `surya_ocr2_5` preset 的权重使用 modified OpenRAIL-M（研究/个人/低于 500 万美元融资或营收的组织免费，商用前须读模型卡）。
  - 结论：**代码 MIT ≠ 所有模型权重 MIT**，采用前需按实际 pipeline 选项列模型清单并逐个核对。

### 2.3 本地复现结果（截至 2026-12-20）

复现环境：`/tmp/opencode/exp02/venvs/docling`（Python 3.12.16），安装命令与完整记录见 [REPRODUCTION.md](REPRODUCTION.md) 第 3 节；结果文件 `repro/results/docling_result.json`。

- **实际安装**：`uv pip install --python <venv>/bin/python --torch-backend cpu docling` 成功，安装 `docling 2.159.1`、`docling-core 2.110.0`、`docling-parse 7.29.1`、`pypdfium2 5.15.2`、`rapidocr 3.10.1`、`torch 2.16.0+cpu`、`transformers 5.27.1`，虚拟环境约 1.6GB。**默认安装（未加 `--torch-backend cpu`）**解析到 PyTorch CUDA 依赖，在 `/tmp` 7.7GB tmpfs 上复制 `triton` 时因 `Disk quota exceeded (os error 122)` 失败；这是实际发生的部署成本证据（若目标机器有足够磁盘且要 GPU 可另行评估）。
- **首次转换（缺少 OCR 运行时）**：`docling convert synthetic_zh.pdf --to json --ocr --ocr-engine rapidocr --ocr-lang ch --device cpu --pipeline standard` 退出码 0，但日志显示 `Stage ocr failed for run 1: onnxruntime is not installed.`，并警告 `Document ... was only partially converted.`；输出的 JSON 仅有第 1 页文本与表格（第 1 页 5 个 text item、1 个 table 9 个单元格），第 2 页无 OCR 结果。**重要风险**：安装 `docling` 不会自动安装 `onnxruntime`；CLI 在部分阶段失败时可能仍返回 0，集成层必须检查告警/文档完整性。
- **安装 `onnxruntime==1.32.0` 后重跑**：转换成功（脚本耗时 11.654s，转换日志 7.32s），`DoclingDocument` schema `1.13.0`；共 2 页：
  - 第 1 页（文本层 PDF）：5 个文本项（标题、章节标题、3 条要求）文本正确，带 `prov.page_no=1` 与 bbox；表格识别 1 个、9 个单元格，中文单元格文本全部正确（评审因素/资格条件/分值/营业执照/有效期内/10/项目经理证书/高级职称/5）。
  - 第 2 页（整页图片，无文本层）：RapidOCR 中文（`--ocr-lang ch`）恢复出同样 5 个文本项（中文文本正确、无 PyMuPDF+Tesseract 中的“1 0 0”空格）；表格结构也恢复出 1 个表、9 个单元格且中文文本正确。这是从清晰矢量渲染图生成的“简单合成扫描页”，**不能等同于真实低质量/倾斜/盖章扫描件准确率**。
  - 坐标：文本项/表格 provenance 的 `bbox` 为 `coord_origin: "BOTTOMLEFT"`（实测例如第 1 页标题 bbox `l=72, t=768, r=392, b=748.8`）；但同一个 JSON 中表格单元格 `bbox` 为 `coord_origin: "TOPLEFT"`（例如“评审因素” `l=78, t=270, r=122, b=283.2`）。**同一文档内不同层级原点不同，接入共享契约前必须显式转换并核对。**
- 复现脚本：`repro/docling_repro.py`（先运行 `repro/pymupdf_repro.py` 生成合成 PDF）；完整结果见 `repro/results/docling_result.json`。

### 2.4 部署与成本

- 安装：`pip install docling` 会解析大量科学计算/深度学习依赖；在 Linux 上本次默认安装拉入 PyTorch 及 CUDA 运行时相关 wheel，uv 缓存下载量超过 10GB、安装耗时数分钟（见 REPRODUCTION 的安装记录）。即使只做 CPU 推理，依赖体积也显著高于 PyMuPDF。
- 模型：首次使用需要下载布局/表格/OCR 等模型；离线/内网部署需预置模型与字体/cMap 等资源。
- CLI/Python API 均可；可作为库单模块使用（`DocumentConverter`），不强制引入整套服务，但依赖链较重。

### 2.5 结论与复用边界

- **值得作为主解析器候选和数据模型参考**：`DoclingDocument` 的 provenance（page_no + bbox）与 lossless JSON 很契合 TenderMind 的共享证据契约；MIT 代码许可比 PyMuPDF AGPL 更宽松。
- **需要 EXP-03 实测后再决定**：中文复杂表格/扫描件准确率、模型下载与运行资源、输出 JSON 到共享契约的坐标/单位映射、与 PyMuPDF 的速度/内存对比。
- **不建议在本轮直接集成进 TenderMind**：先由 EXP-03 产出对比结论；同时模型许可按需核查。

---

## 卡片 3：MinerU

### 3.1 基本事实

- 仓库：https://github.com/opendatalab/MinerU
- 类别：面向复杂 PDF/图片/Office/OFD 等文档的结构化解析，包含版面、OCR、公式、表格识别与 Markdown/JSON 输出。
- 版本/commit：PyPI 4.4.6（2026-12-13）；tag `mineru-4.4.6-released` peeled commit `6aeea477fabe8fc294315d63810bb41d49049ea2`；本地克隆 HEAD `b9dce50fb3e5abd057003d83032cc7728e776df7`（2026-12-14）；GitHub API 约 85,453 stars，pushed 2026-12-20，未归档。GitHub 许可证识别为 NOASSERTION，因为使用的是自定义许可。
- 许可证（2026-12-20 实际读取 `LICENSE.md`）：
  - 基于 Apache License 2.0，附加条款：
    1. 商业使用无需单独许可，但若自身及关联方合并口径达到“月活跃用户 > 1 亿”或“月总收入 > 2000 万美元”，须先取得 MinerU Team 单独商业许可；
    2. 基于 MinerU 向第三方提供**在线服务**，须在产品界面或公开文档显著位置标明使用了 MinerU；
    3. 违反上述条款会导致许可及权利自动终止。
  - `pyproject.toml` 第 8 行 SPDX 标识为 `LicenseRef-MinerU-Open-Source-License`；要求 Python `>=3.11,<3.15`。
- 维护状态：活跃；4.x 已重构为 `mineru-kit`/`mineru` 等入口与分档（flash/basic/standard/advanced）。

### 3.2 能力与输出契约（文档/源码，未实测）

- 版式/OCR：`docs/next/model-assets.md` 说明 4.x 小模型资源包包含 PP-DocLayoutV2（版面）、PP-OCRv6 Tiny Det + Small Rec（普通文本 OCR，中文）、PP-OCRv4 mobile（印章文字检测）、PP-FormulaNet plus-M（公式）、SlanetPlus/UNet/PP-LCNet（表格分类与结构）。
- 输出格式：`docs/zh/reference/output_files.md`：
  - `middle_json` / `structured_content` / `markdown`；
  - 页号为 **0-based `page_idx`**，与 CLI 中 1-based PDF 页码不同（接入时必须转换）；
  - 图片资产按 `images/page_{page_idx}_...` 命名；
  - `structured_content` 设计保留 page/item/span/locator/bbox；bbox 在 `docs/proposals/structured-content-schema.md` 中为 0-1000 归一化四元组或 `null`。
- 模型仓库（`mineru/model/registry.py`）：
  - 小模型后端：`opendatalab/MinerU-4_models_onnx` 或 `opendatalab/MinerU-4_models_torch`；
  - VLM 引擎：`opendatalab/MinerU2.5-Pro-2605-1.2B`（vLLM/lmdeploy/MLX）及 GGUF 版本（llama.cpp）。
- 模型权重许可（Hugging Face 模型卡核验）：
  - `MinerU-4_models_torch`：模型卡标 `apache-2.0`；
  - `MinerU-4_models_onnx`：模型卡未标统一 license，正文声明 “The original models retain their respective licenses and attribution.”；
  - `MinerU2.5-Pro-2605-1.2B`、`MinerU2.5-Pro-2604-1.2B`：`apache-2.0`；
  - `MinerU2.5-2509-1.2B`：`agpl-3.0`（注意版本差异）。
- 页码、bbox、locator 的设计可作为 TenderMind 的参考；但实际解析质量本次未验证。

### 3.3 部署与成本

- README 说明推荐 `uv pip install -U "mineru>=4.0,<5"`，基础包自带 ONNX Runtime 与 llama.cpp，支持本地 CPU 推理；首次使用需下载模型；GPU 可选，`mineru[full]` 支持 vLLM 等。
- 4.x 提供 `flash/basic/standard/advanced` 档位；standard/advanced 需要 VLM 权重，模型体积与运行资源明显高于纯文本 PDF 库。
- `docs/next/model-assets.md` 当前仅配置 Hugging Face 来源（ModelScope 镜像发布需核对文件后加入）；离线内网需预先下载并校验模型。

### 3.4 结论与复用边界

- **能力最贴合中文复杂文档**：版面、OCR、公式、表格、扫描页、结构化定位一并覆盖；如果 EXP-03 证明真实样本中扫描页/复杂表格占比高且 PyMuPDF/Docling 不足，MinerU 应作为首要候选。
- **本轮不采用的原因**：Hackathon MVP 不需要一次引入完整重模型链路；代码附加条款（在线服务标注义务、超大规模商业许可门槛）与模型权重许可差异需要在产品化前确认；本次未实测，不能声称其准确率。
- **可借鉴**：`structured_content` 的 page/item/locator/bbox 契约、`page_idx` 与 `page_number` 的显式命名、模型按档位/后端分离的设计。
