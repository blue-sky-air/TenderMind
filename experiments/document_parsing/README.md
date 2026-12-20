# EXP-03 文档解析技术验证（最小 CLI）

本目录是 TenderMind 探索阶段的文档解析 spike，用于验证中文 PDF 的文本、表格、扫描页与物理页码证据定位。它不是正式后端模块，不包含上传 API、数据库、任务系统或 OCR 平台。

> 当前所有 PDF 均为 `fixtures/` 下的**合成样本**，已明确标注虚构；真实招标文件样本尚未取得（执行时 `data/seed/` 为空）。详见 [DELIVERY.md](DELIVERY.md) 与 [COMPARISON.md](COMPARISON.md)。

## 目录

```text
experiments/document_parsing/
├── README.md
├── DELIVERY.md            # 交付说明、复现记录、已知限制与集成建议
├── COMPARISON.md          # PyMuPDF 与 pdfplumber 的文档能力/本地实测对比
├── requirements.txt       # 固定依赖版本
├── fixtures/              # 两个小型合成 PDF（约 65 KB/个）
│   ├── synthetic_tender_clean.pdf
│   └── synthetic_scanned_and_empty.pdf
├── outputs/               # 两个解析器的 JSON 样例与 benchmark_results.json
├── scripts/
│   ├── generate_fixtures.py
│   └── benchmark.py
├── src/document_parsing/  # 解析 CLI 与两个 parser 后端
└── tests/                 # pytest 自动化测试
```

## 安装

验证环境：Linux x86_64，Python 3.14.6。

```bash
cd experiments/document_parsing
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## 运行 CLI

```bash
PYTHONPATH=src .venv/bin/python -m document_parsing \
  fixtures/synthetic_tender_clean.pdf outputs \
  --parser pymupdf \
  --document-id synthetic_tender_clean \
  --output-name synthetic_tender_clean.pymupdf.json
```

参数：

- `input_pdf`：本地 PDF 路径。
- `output_dir`：输出 JSON 目录（自动创建）。
- `--parser`：`pymupdf`（默认）或 `pdfplumber`。
- `--document-id`：可选，默认取输入文件名 stem。
- `--document-type`：可选，默认 `tender_document`。
- `--output-name`：可选，默认 `<input stem>.json`。

解析成功退出码为 0，打印页数与 warning 数量；无效 PDF、不存在的文件或写输出失败退出码非 0，错误写到 stderr，不留下半成品 JSON。

输出契约（`schema_version: "0.1"`）要点：

- `pages[]` 使用从 1 开始的 **PDF 物理页码** `page_number`，不静默丢页。
- 每页包含 `text`、`blocks`、`tables`、`warnings`、`needs_ocr`、`printed_page_number`（本 spike 固定为 `null`，未实现印刷页码识别）、`width`/`height`。
- `blocks[]` 含 `bbox`、`text`、`lines`；pdfplumber 以 `extract_text_lines()` 的单行作为 block 粒度，不伪造段落结构。
- `tables[]` 含 `page_number`、`table_index`、`row_count`、`column_count`、`rows`、`bbox`、`warnings`，不输出失结构的 Markdown 表格。
- 所有 `bbox` 均为 `[x0, y0, x1, y1]`，坐标系为左上角原点、y 轴向下、单位为 point（1/72 英寸）；记录在 `parser.coordinate_system`。
- 无文本层的页面设置 `needs_ocr: true`，并给出 `warnings[].code == "needs_ocr"`；顶层警告 `pages_need_ocr` 汇总物理页码。

## 测试

```bash
PYTHONPATH=src .venv/bin/python -m pytest -v tests
```

## 重新生成合成 fixtures

fixtures 已提交，一般无需重跑。需要重新生成时：

```bash
.venv/bin/python scripts/generate_fixtures.py
```

生成脚本只读取本机 CJK 字体（默认 `/usr/share/fonts/adobe-source-han-sans/SourceHanSansCN-Regular.otf`），通过 fontTools 预子集化后嵌入 PDF，因此仓库中的 PDF 很小且解析时不依赖本机字体。

## 本地基准（仅合成小样本）

```bash
.venv/bin/python scripts/benchmark.py
```

结果写入 `outputs/benchmark_results.json`，并汇总在 [COMPARISON.md](COMPARISON.md)。
