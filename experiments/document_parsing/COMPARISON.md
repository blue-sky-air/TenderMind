# EXP-03 文档解析工具对比：PyMuPDF 2.1 vs pdfplumber 0.11.11

日期：2026-12-20

> 重要边界：本轮没有取得 EXP-01 真实样本（执行时 `data/seed/raw/`、`synthetic/`、`excerpts/` 均为空）。以下“本地实测”**全部来自本目录自建的合成 PDF**（2 个文件，各 3 页，约 65 KB），不能直接外推为真实招标文件的准确率或性能结论；真实样本上的结果标记为“未验证”。

## 1. 环境与样本

- 环境：Linux x86_64（`Linux-7.3.8-zen1-1-zen-x86_64-with-glibc2.44`），Python 3.14.6，28 逻辑核；每次测量在独立子进程中执行。
- 工具实际版本：
  - PyMuPDF `2.1`（PyPI 包 `pymupdf==2.1`，`VersionBind=2.1`，内置 MuPDF `1.28.6`）；该版本安装时带入 `pymupdf4llm==2.1`、`pymupdf-layout==2.1`、`onnxruntime`、`numpy` 等依赖。
  - pdfplumber `0.11.11`（依赖 `pdfminer.six==20260107`，`pypdfium2==5.15.2` 等）。
- 合成样本：
  - `fixtures/synthetic_tender_clean.pdf`：3 页；第 1 页普通中文文本（含项目编号、预算、资格要求等）；第 2 页带划线网格的资格/评分表格（4 行 × 4 列）+ 正文；第 3 页技术要求文本。
  - `fixtures/synthetic_scanned_and_empty.pdf`：3 页；第 1 页为图像渲染的扫描模拟页（无文本层，有 1 张图）；第 2 页为完全空白页；第 3 页为正常中文文本页。
- 样本内容全部虚构，生成方式见 `scripts/generate_fixtures.py`。

## 2. 工具能力（API/文档口径）与本地验证状态

“工具能力”一栏描述两个库在其 2.1 / 0.11.11 版本 API 中提供的功能；“本地实测”一栏只写本轮合成样本上实际发生的结果。

| 维度 | PyMuPDF 2.1（API/文档能力） | pdfplumber 0.11.11（API/文档能力） | 本地实测与差异 |
|---|---|---|---|
| 中文文本提取 | `Page.get_text("text"/"dict", sort=...)` 提供文本、block、line、span 及 bbox | `Page.extract_text()` / `extract_text_lines()` 提供文本、单词/行及 bbox | 两工具都能提取普通中文文本页；第 2 页含表格时，PyMuPDF 文本在单元格行间插入较多空行并出现前导空格（文本长度 302 字符 vs pdfplumber 199 字符，含空白差异），pdfplumber 输出更紧凑。两者均保留了完整中文内容，测试抽查片段可回溯 |
| 版面块 | `get_text("dict")` 返回原文档块/lines/spans | 没有段落 block API；可用 `extract_text_lines()` / `extract_words()` | PyMuPDF 返回 11/8/7 个 blocks（clean 三页）；本实验的合成页每行单独写入，所以 block 与行基本一致。pdfplumber 用行级 blocks 适配同一契约，未虚构段落合并 |
| 表格提取 | `Page.find_tables()` 支持 lines/text 策略，返回 `Table.bbox`、`Table.extract()`；2.1 默认启用 layout analyzer，可传 `use_layout=False` | `Page.find_tables()` / `extract_tables()` 返回 `Table.bbox`、`extract()`，基于线/文本策略 | **关键差异**：pdfplumber 默认一次正确提取 4×4 表格及 bbox `[42.5,130.0,532.5,290.0]`。PyMuPDF 2.1 默认 layout analyzer 把表格误检为 3 行×3 列、bbox `[47.5,185.86,373.0,276.54]` 且单元格串字；即使 `use_layout=False`，2.1 的 `TEXT_ACCURATE_BBOXES` 路径仍丢失表头/末列字符。通过 `pymupdf4llm.use_layout(False)` 关闭 layout 后再 `find_tables(use_layout=False)`，PyMuPDF 恢复为正确 4×4 和相同 bbox。详见第 3.3 节 |
| bbox / 坐标系 | 页面空间左上角原点、y 向下、单位 point；表格与文本块可提供 bbox | 同样左上角原点、y 向下、单位 point；行、表提供 bbox | 两者坐标系一致并可写入同一契约；合成 fixture 上表格 bbox 完全一致。注意不同工具对字形上沿/下沿的计算略有差异（如第 2 页首行块 top：PyMuPDF 46.08 vs pdfplumber 51.456），只用 bbox 定位到块/行/单元格时不影响；逐字级精确 bbox 未验证 |
| 扫描页/空页检测 | 可读取文本与图片列表（`get_images`），文本为空可自行判定；本身不自动给出 OCR 标记 | 可读取文本与 `images` 列表，文本为空可自行判定 | 两者都把第 1 页（有图像、无文本）和第 2 页（空白）标记 `needs_ocr: true`，并给出 `needs_ocr` warning；第 3 页正常不误报。warning 文案区分了“含图像疑似扫描件”和“无图像可能空白页” |
| OCR | PyMuPDF 生态可结合 Tesseract 等做 OCR（需额外配置，非本轮 P0） | 不内置 OCR | **未执行 OCR，未验证**；本轮只做 `needs_ocr` 标记。系统虽装有 `tesseract` 命令，但未调用、未比较识别效果 |
| 异常输入 | 打开损坏/加密 PDF 会抛错 | 打开损坏 PDF 会抛错 | 测试用非 PDF 文本和损坏 PDF 验证：两个后端 CLI 均非 0 退出、stderr 有 `error:`、不生成输出 JSON；真实密码保护 PDF 未验证 |
| 速度/内存（合成小样本） | 见第 3.4 节 | 见第 3.4 节 | 3 页合成 PDF、7 次重复：pdfplumber 中位解析 6.4–21.2 ms、峰值 RSS 约 39.5–40.5 MB；PyMuPDF 中位解析 120.4–128.7 ms、峰值 RSS 约 78.2–87.8 MB。**不能外推到大型/复杂真实文件** |
| DOCX/XLSX | 不用于本轮 PDF spike | 不用于本轮 PDF spike | 未验证（非目标） |

## 3. 本地实测记录

### 3.1 实际运行命令

```bash
cd experiments/document_parsing
PYTHONPATH=src .venv/bin/python -m document_parsing \
  fixtures/synthetic_tender_clean.pdf outputs --parser pymupdf \
  --document-id synthetic_tender_clean --output-name synthetic_tender_clean.pymupdf.json
PYTHONPATH=src .venv/bin/python -m document_parsing \
  fixtures/synthetic_tender_clean.pdf outputs --parser pdfplumber \
  --document-id synthetic_tender_clean --output-name synthetic_tender_clean.pdfplumber.json
# synthetic_scanned_and_empty.pdf 同样分别运行两个 parser
PYTHONPATH=src .venv/bin/python -m pytest -v tests
.venv/bin/python scripts/benchmark.py
```

生成样例位于 `outputs/*.pymupdf.json`、`outputs/*.pdfplumber.json`，基准明细位于 `outputs/benchmark_results.json`。

### 3.2 本地结果摘要

| 检查项 | PyMuPDF 2.1（关闭 layout 后） | pdfplumber 0.11.11 |
|---|---|---|
| clean PDF 页数 / 物理页码 | 3 页；`[1,2,3]` | 3 页；`[1,2,3]` |
| clean 第 2 页表格 | 1 个表，4×4，单元格文本正确，bbox 存在 | 1 个表，4×4，单元格文本正确，bbox 存在 |
| 第 1/3 页误检表格 | 0 个 | 0 个 |
| 抽查原文片段回溯（第 1/2/3 页） | 通过（见 pytest） | 通过（见 pytest） |
| 扫描模拟页（第 1 页） | `text=""`，`needs_ocr=true`，warning `needs_ocr`（含 image 提示） | 同左 |
| 空白页（第 2 页） | `text=""`，`needs_ocr=true`，warning `needs_ocr`（含 blank 提示） | 同左 |
| 正常页（第 3 页） | 正常文本，`needs_ocr=false`，无 warning | 同左 |
| 顶层汇总 warning | `pages_need_ocr`，列出 `1, 2` | 同左 |
| 损坏/非 PDF 输入 | 非 0 退出、stderr 报错、无 JSON | 非 0 退出、stderr 报错、无 JSON |
| 自动化测试 | 11 项 pytest 全部通过（两个后端共享同一批测试） | 同左 |

### 3.3 PyMuPDF 2.1 默认 layout 路径的失败日志摘要

在本环境直接运行 `Page.find_tables()`（默认 `use_layout=True`）时，PyMuPDF 2.1 对第 2 页合成表格返回：

```text
default find_tables tables: 1
bbox (47.5, 185.86, 373.0, 276.54) rows 3 cols 3
extract [['业\n营 执照', '人\n具有独立法 资格', '业 件\n营 执照副本复印'],
         ['一\n提供近 年财务报告', None, '件\n财务审计报告复印'],
         ['业\n同类 绩', '三 业\n近 年类似项目 绩', '件\n合同关键页复印']]
```

`find_tables(use_layout=False)` 可得到正确的 4×4 网格，但 2.1 的字符提取仍因 `TEXT_ACCURATE_BBOXES` 路径丢失了表头、末列和部分单元格字符：

```text
use_layout=False tables: 1
bbox (42.5, 130.0, 532.5, 290.0) rows 4 cols 4
extract [['', '', '', ''], ['营业执照', '具有独立法人资格', '营业执照副本复印件', ''],
         ['', '提供近一年财务报告', '财务审计报告复印件', ''],
         ['同类业绩', '近三年类似项目业绩', '合同关键页复印件', '']]
```

在解析器中调用 `pymupdf4llm.use_layout(False)`（其实现会关闭 PyMuPDF 全局 layout 标志）后，`find_tables(use_layout=False)` 返回完整正确的 4×4 表格，与 pdfplumber 一致。解析器 JSON 的 `parser.options.layout_analyzer` 记录了 `"disabled"`。这是本环境/本版本上的实测现象，不声称所有 PDF 都会触发；若升级 PyMuPDF 需重新验证。

### 3.4 速度与内存（真实测量，仅限本环境与合成小样本）

测量方式：`scripts/benchmark.py` 每次在全新 Python 子进程中执行，先 warm-up 一次不计入统计，再重复 7 次；`parse_seconds` 为子进程内 `parse_pdf()` 加原子写 JSON 的耗时（不含解释器启动和 import 时间），`process_wall_seconds` 为父进程看到的完整子进程墙钟时间，`peak_rss_mb` 为子进程 `ru_maxrss`（Linux 单位 KB 换算）。样本规模：每个 PDF 3 页、约 65 KB。

| 解析器 | fixture | 解析耗时中位数 (min–max) | 子进程墙钟中位数 | 峰值 RSS 中位数 (min–max) |
|---|---|---|---|---|
| pymupdf 2.1 | synthetic_tender_clean.pdf | 120.4 ms (101.3–168.4) | 246.6 ms | 78.2 MB (77.5–78.6) |
| pymupdf 2.1 | synthetic_scanned_and_empty.pdf | 128.7 ms (98.8–158.4) | 243.5 ms | 87.8 MB (87.5–88.2) |
| pdfplumber 0.11.11 | synthetic_tender_clean.pdf | 21.2 ms (20.8–21.8) | 113.7 ms | 40.5 MB (40.2–40.8) |
| pdfplumber 0.11.11 | synthetic_scanned_and_empty.pdf | 6.4 ms (6.3–6.5) | 97.5 ms | 39.5 MB (38.4–39.6) |

观察与限制：

- PyMuPDF 2.1 的峰值内存明显更高，与其安装包带入 `pymupdf4llm` / `pymupdf-layout` / `onnxruntime` / `numpy` 等依赖一致；这不等同于 PyMuPDF 在其他版本或未安装 layout 组件时的内存。
- 样本太小，耗时差异主要反映启动/库行为与固定开销，**不得据此预测真实 100+ 页招标文件的吞吐**；真实样本基准未执行。

## 4. 推荐

1. **本轮最保守的 P0 选型**：以 **pdfplumber** 作为文本 + 简单线框表格的主解析后端进入下一轮接口适配。理由：在本合成样本上默认配置即正确提取 4×4 表格（含 bbox、无串字），中文文本和行级 bbox 满足证据定位，且在本次小样本测量中耗时与内存更低。其输出已经满足 EXP-04 需要的页码 + 原文片段 + 可选 bbox 契约。
2. **保留 PyMuPDF 作为并行基线/后续扩展路径**：它提供更完整的文本 dict（block/line/span）、图片列表和潜在 OCR 生态接入能力；但本环境 2.1 上必须显式关闭 layout analyzer 才能正确表格提取，若后续选型升级版本需重测。若团队决定采用 PyMuPDF，建议固定当前已验证的 workaround（`pymupdf4llm.use_layout(False)` + `find_tables(use_layout=False)`）并记录在集成契约中。
3. **不建议现在就基于合成样本锁定复杂表格方案**：本轮只验证了带明确划线网格的 4×4 单表；真实招标文件中常见的合并单元格、跨页表、无框线表、旋转页、页眉页脚干扰都未验证。若真实样本表格提取失败率高，再评估 P1 的 Docling/MinerU 或 OCR 表格方案，不在 P0 提前引入重依赖。
4. **OCR 决策应等真实样本**：当前仅做到“空文本页标记 `needs_ocr`”，没有比较任何 OCR 准确率；不把 tesseract 存在误当成 OCR 能力已验证。

## 5. 不适用场景与未验证事项

- **不适用**：DOCX/XLSX/图片文件（非目标，仅 PDF）；加密/需密码 PDF（仅验证了会报错，未实现解密流程）；需要完整版面阅读顺序、多栏复杂排版、公式/印章识别的场景（本轮未验证）；要求 AGPL 不兼容的商用闭源场景（PyMuPDF 采用 AGPL-3.0 或 Artifex 商业许可，选型前需法务确认）。
- **未验证**：真实中文招标文件（任何指标）；扫描件 OCR 文本质量；复杂/合并/跨页表格；无框线表格；旋转页面；超大文件和并发/批量性能；印刷页码（`printed_page_number` 恒为 `null`）；DOCX/XLSX；MinerU/Docling 等其他工具（本轮未安装、未比较）。
