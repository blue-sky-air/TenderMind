# 解析质量离线诊断报告（P1 任务 B）

- 生成时间：2026-12-23T03:09:16+00:00
- 范围：现有 `tender_001` 本地 pdfplumber / 真实 MinerU 结果、25 条 GT 引文回查、以及 2 个本地合成 PDF 夹具；**不修改生产解析逻辑与共享 schema**。
- 机器可读结果：`evaluation/parsing/parsing_quality_diagnostics.json`
- 现有 P1-01 基线报告：`evaluation/parsing/REPORT.md`、`local_tender_001_results.json`、`real_tender_001_results.json`

> **边界声明**：本报告只量化当前已有样本上的解析契约特征、warning 与 GT 引文回查情况。真实公开招标文件只有 1 份 `tender_001`，GT 仅 25 条引文、覆盖 11/73 页，不能从单份招标文件推导总体 OCR 准确率或总体解析准确率。

## 1. 证据分级与判定口径

| 证据级别 | 含义 |
|---|---|
| gt_verified | 已由现有 Ground Truth 原文引文回查验证：使用 requirements.json 的 source_text，检查物理页文本、连续 block 区间和 verify_evidence_ref 契约。只覆盖被标注的引文，不代表整页解析正确率或 OCR 准确率。 |
| parser_reported | 解析器按共享契约直接输出或判定的特征/warning，例如 needs_ocr、page_no_text_layer、page_blank、表格 warning。可重复但不等同于人工确认的内容错误。 |
| heuristic | 仅供排查的阈值或跨通道差异信号，未经 GT 验证；阈值变化会改变结果，不能单独作为缺陷结论。 |
| synthetic_fixture_expectation | 由合成夹具生成脚本和文件名声明的构造预期（不是真实业务 GT，未执行 OCR）。 |

- 低文本量启发式阈值：`0 < text_chars < 80`（`page.text.strip()` 字符数）。
- 表格空单元格启发式：表格总单元格数 ≥ 10，空字符串单元格比例 ≥ 0.5，且该页无 `missing_cells` warning。注意：输出行中的空字符串不等于解析器原始 `None` 单元格，不等同于 parser warning。
- 图像覆盖率启发式阈值：`image_coverage_ratio ≥ 0.5`；混合图文页信号：页面含图像且文本字符数 > 0。
- 跨通道文本差异启发式：两通道字符数最大值 ≥ 80 且相对差 ≥ 25%。

## 2. 文档级切片总览

| 文档 | 通道 | 页数 | block | 表格块/有表页 | needs_ocr页 | 空白候选 | 疑似扫描候选 | 混合图文 | 低文本页 | 表格warning | GT契约通过 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 合成夹具 synthetic_tender_clean.pdf | local_pdfplumber | 3 | 23 | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0 页 / 0 条 | — |
| 合成夹具 synthetic_scanned_and_empty.pdf | local_pdfplumber | 3 | 3 | 0 / 0 | 2 | 1 | 1 | 0 | 1 | 0 页 / 0 条 | — |
| 真实招标文件 tender_001 | local_pdfplumber | 73 | 1062 | 40 / 32 | 0 | 0 | 0 | 2 | 5 | 18 页 / 19 条 | 25/25 (11 页) |
| 真实招标文件 tender_001 | remote_mineru | 73 | 616 | 42 / 32 | 0 | 0 | 0 | 2 | 4 | 19 页 / 28 条 | 23/25 (11 页) |

逐页特征与异常清单（仅列有 signal、warning、GT 失败或合成夹具页面）：

### 合成夹具 synthetic_tender_clean.pdf（local_pdfplumber）

| 页 | 字符数 | 图像数/覆盖率 | block | 表块 | warning | signals | GT失败 | 合成夹具检查 |
|---|---|---|---|---|---|---|---|---|
| 1 | 240 | 0/0.0 | 11 | 0 | — | — | — | page_count=PASS needs_ocr_pages=PASS document_warning_codes=PASS page2_single_table_blocks=PASS page2_table_shape=PASS page2_table_warning_codes=PASS |
| 2 | 199 | 0/0.0 | 5 | 1 | — | — | — |  |
| 3 | 132 | 0/0.0 | 7 | 0 | — | — | — |  |

### 合成夹具 synthetic_scanned_and_empty.pdf（local_pdfplumber）

| 页 | 字符数 | 图像数/覆盖率 | block | 表块 | warning | signals | GT失败 | 合成夹具检查 |
|---|---|---|---|---|---|---|---|---|
| 1 | 0 | 1/0.9999 | 0 | 0 | page_no_text_layer×1 | suspected_scanned_page, high_image_coverage | — | page_count=PASS document_warning_codes=PASS page1_needs_ocr=PASS page1_warning_codes=PASS page1_has_image=PASS page1_text_chars=PASS page2_needs_ocr=PASS page2_warning_codes=PASS page2_has_no_image=PASS page2_text_chars=PASS page3_needs_ocr=PASS page3_has_text=PASS |
| 2 | 0 | 0/0.0 | 0 | 0 | page_blank×1 | blank_page | — |  |
| 3 | 64 | 0/0.0 | 3 | 0 | — | low_text_page | — |  |

### tender_001（本地 pdfplumber vs 真实 MinerU）异常/提示页

| 页 | 本地字符 | 本地表块 | 本地warning | 本地signals | MinerU字符 | MinerU表块 | MinerU warning | MinerU signals | GT失败 |
|---|---|---|---|---|---|---|---|---|---|
| 7 | 969 | 1 | — | — | 957 | 1 | missing_cells×1 | table_structure_warning | — |
| 8 | 958 | 1 | missing_cells×1 | table_structure_warning | 964 | 1 | irregular_table_rows×1, missing_cells×1 | table_structure_warning | MinerU:tender_001_r21 |
| 9 | 1025 | 1 | — | — | 985 | 1 | missing_cells×1 | table_structure_warning | — |
| 10 | 252 | 1 | — | — | 244 | 1 | missing_cells×1 | table_structure_warning | — |
| 19 | 65 | 0 | — | low_text_page | 59 | 0 | — | low_text_page | — |
| 20 | 305 | 1 | missing_cells×1 | table_structure_warning | 321 | 1 | irregular_table_rows×1, missing_cells×1 | table_structure_warning | — |
| 21 | 282 | 1 | missing_cells×1 | table_structure_warning | 204 | 1 | irregular_table_rows×1, missing_cells×1 | table_structure_warning | — |
| 22 | 333 | 1 | missing_cells×1 | table_structure_warning | 465 | 1 | irregular_table_rows×1, missing_cells×1 | table_structure_warning | — |
| 27 | 203 | 0 | — | mixed_text_and_image | 201 | 0 | — | mixed_text_and_image | — |
| 28 | 34 | 0 | — | low_text_page, mixed_text_and_image | 31 | 0 | — | low_text_page, mixed_text_and_image | — |
| 29 | 119 | 1 | — | high_empty_table_cell_ratio | 296 | 1 | missing_cells×1 | table_structure_warning | — |
| 38 | 72 | 1 | — | low_text_page, high_empty_table_cell_ratio | 115 | 1 | missing_cells×1 | table_structure_warning | — |
| 39 | 106 | 1 | — | high_empty_table_cell_ratio | 89 | 1 | — | — | — |
| 41 | 62 | 0 | — | low_text_page | 57 | 0 | — | low_text_page | — |
| 44 | 787 | 2 | missing_cells×1 | table_structure_warning | 767 | 2 | — | — | — |
| 45 | 812 | 2 | missing_cells×1 | table_structure_warning | 798 | 2 | — | — | — |
| 46 | 810 | 2 | missing_cells×1 | table_structure_warning | 807 | 2 | — | — | — |
| 47 | 729 | 2 | missing_cells×1 | table_structure_warning | 726 | 2 | irregular_table_rows×1, missing_cells×1 | table_structure_warning | — |
| 48 | 777 | 2 | missing_cells×1 | table_structure_warning | 776 | 2 | — | — | — |
| 49 | 829 | 2 | missing_cells×1 | table_structure_warning | 836 | 2 | — | — | — |
| 50 | 793 | 1 | missing_cells×1 | table_structure_warning | 724 | 2 | missing_cells×1 | table_structure_warning | — |
| 51 | 890 | 1 | missing_cells×1 | table_structure_warning | 889 | 2 | irregular_table_rows×2, missing_cells×1 | table_structure_warning | — |
| 52 | 766 | 1 | missing_cells×1 | table_structure_warning | 750 | 1 | — | — | — |
| 53 | 794 | 2 | missing_cells×1 | table_structure_warning | 789 | 2 | — | — | — |
| 54 | 1049 | 1 | — | — | 1001 | 1 | missing_cells×1 | table_structure_warning | — |
| 55 | 802 | 1 | — | — | 787 | 1 | missing_cells×1 | table_structure_warning | — |
| 59 | 833 | 1 | missing_cells×1 | table_structure_warning | 818 | 1 | irregular_table_rows×1 | table_structure_warning | — |
| 60 | 793 | 2 | missing_cells×2 | table_structure_warning | 781 | 2 | irregular_table_rows×2, missing_cells×1 | table_structure_warning | — |
| 64 | 902 | 1 | missing_cells×1 | table_structure_warning | 868 | 1 | irregular_table_rows×1 | table_structure_warning | MinerU:tender_001_r18 |
| 66 | 872 | 1 | missing_cells×1 | table_structure_warning | 845 | 1 | irregular_table_rows×1 | table_structure_warning | — |
| 70 | 38 | 0 | — | low_text_page | 35 | 0 | — | low_text_page | — |
| 71 | 690 | 1 | — | high_empty_table_cell_ratio | 703 | 1 | missing_cells×1 | table_structure_warning | — |

## 3. 空白页、疑似扫描页与混合文本/图像页

### 3.1 空白页候选

| 文档 | 通道 | 页 | 字符数 | image数/覆盖率 | signals/依据 |
|---|---|---|---|---|---|
| synthetic_scanned_empty_local | local_pdfplumber | 2 | 0 | 0/0.0 | blank_page[parser_reported] |

说明：合成夹具 `synthetic_scanned_and_empty.pdf` 第 2 页为构造性空白页，由 parser_reported `page_blank` warning 捕获；`tender_001` 两通道均未出现空白页。

### 3.2 疑似扫描页

| 文档 | 通道 | 页 | 字符数 | needs_ocr | image数/覆盖率 | signals/依据 |
|---|---|---|---|---|---|---|
| synthetic_scanned_empty_local | local_pdfplumber | 1 | 0 | True | 1/0.9999 | suspected_scanned_page[parser_reported] |

说明：只有合成夹具第 1 页触发 `page_no_text_layer`（图像覆盖约 100%，未执行 OCR）；`tender_001` 两通道 `needs_ocr_pages=[]`，当前 seed 没有真实扫描页，不能据此评估真实扫描路由或 OCR 质量。

### 3.3 混合文本/图像页（启发式，仅供排查）

| 文档 | 通道 | 页 | 字符数 | image数/覆盖率 | 证据级别 |
|---|---|---|---|---|---|
| tender_001_local | local_pdfplumber | 27 | 203 | 2/0.3511 | heuristic |
| tender_001_local | local_pdfplumber | 28 | 34 | 1/0.1755 | heuristic |
| tender_001_mineru | remote_mineru | 27 | 201 | 2/0.3511 | heuristic |
| tender_001_mineru | remote_mineru | 28 | 31 | 1/0.1755 | heuristic |

说明：这些页面在 `tender_001` 中仍有可提取文本，因此不会触发当前 `page_no_text_layer` 路由；图像可能是二维码、截图或签章，需真实混合扫描样本与人工 GT 才能判断是否应 OCR。

## 4. 表格 warning 切片

| 文档 | 通道 | 表格块 | 有表页 | 表格warning总数 | 按code计数 | warning页数 | warning页码 |
|---|---|---|---|---|---|---|---|
| 合成夹具 synthetic_tender_clean.pdf | local_pdfplumber | 1 | 1 | 0 | — | 0 | [] |
| 合成夹具 synthetic_scanned_and_empty.pdf | local_pdfplumber | 0 | 0 | 0 | — | 0 | [] |
| 真实招标文件 tender_001 | local_pdfplumber | 40 | 32 | 19 | missing_cells×19 | 18 | [8, 20, 21, 22, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 59, 60, 64, 66] |
| 真实招标文件 tender_001 | remote_mineru | 42 | 32 | 28 | irregular_table_rows×12, missing_cells×16 | 19 | [7, 8, 9, 10, 20, 21, 22, 29, 38, 47, 50, 51, 54, 55, 59, 60, 64, 66, 71] |

说明：`missing_cells` 为 info 级，来自底层单元格 `None`/未解析，不等同于表格内容有误；MinerU 的 `irregular_table_rows` 为适配器基于 HTML 行列检测的 warning 级结构提示。warning 是需复核信号，不是“每页一个解析错误”。

### 4.1 高空单元格比例但无 missing_cells warning 的页面（启发式）

| 文档 | 通道 | 页 | 空单元格/总单元格 | 比例 |
|---|---|---|---|---|
| tender_001_local | local_pdfplumber | 29 | 66/72 | 0.9167 |
| tender_001_local | local_pdfplumber | 38 | 20/25 | 0.8 |
| tender_001_local | local_pdfplumber | 39 | 10/20 | 0.5 |
| tender_001_local | local_pdfplumber | 71 | 5/10 | 0.5 |

### 4.2 tender_001 两通道表格 warning 页码对照

| 页 | 本地warning | MinerU warning | 本地空单元格比例 | MinerU空单元格比例 |
|---|---|---|---|---|
| 7 | — | missing_cells×1 | 2/27 | 2/27 |
| 8 | missing_cells×1 | irregular_table_rows×1, missing_cells×1 | 4/30 | 2/28 |
| 9 | — | missing_cells×1 | 1/9 | 1/9 |
| 10 | — | missing_cells×1 | 2/6 | 2/6 |
| 20 | missing_cells×1 | irregular_table_rows×1, missing_cells×1 | 4/22 | 3/21 |
| 21 | missing_cells×1 | irregular_table_rows×1, missing_cells×1 | 4/22 | 3/21 |
| 22 | missing_cells×1 | irregular_table_rows×1, missing_cells×1 | 83/112 | 65/94 |
| 29 | — | missing_cells×1 | 66/72 | 66/72 |
| 38 | — | missing_cells×1 | 20/25 | 20/25 |
| 44 | missing_cells×1 | — | 52/78 | 0/26 |
| 45 | missing_cells×1 | — | 16/40 | 0/26 |
| 46 | missing_cells×1 | — | 12/38 | 0/28 |
| 47 | missing_cells×1 | irregular_table_rows×1, missing_cells×1 | 20/44 | 1/27 |
| 48 | missing_cells×1 | — | 24/46 | 0/24 |
| 49 | missing_cells×1 | — | 44/72 | 0/30 |
| 50 | missing_cells×1 | missing_cells×1 | 44/66 | 1/24 |
| 51 | missing_cells×1 | irregular_table_rows×2, missing_cells×1 | 54/78 | 1/28 |
| 52 | missing_cells×1 | — | 28/42 | 0/14 |
| 53 | missing_cells×1 | — | 16/30 | 0/14 |
| 54 | — | missing_cells×1 | 1/8 | 1/8 |
| 55 | — | missing_cells×1 | 1/10 | 1/10 |
| 59 | missing_cells×1 | irregular_table_rows×1 | 7/20 | 0/13 |
| 60 | missing_cells×2 | irregular_table_rows×2, missing_cells×1 | 9/36 | 1/28 |
| 64 | missing_cells×1 | irregular_table_rows×1 | 2/24 | 0/22 |
| 66 | missing_cells×1 | irregular_table_rows×1 | 2/24 | 0/22 |
| 71 | — | missing_cells×1 | 5/10 | 5/10 |

本地 warning 页 18 页 / 19 条；真实 MinerU warning 页 19 页 / 28 条。两通道一致 warning 页与差异页详见 JSON；差异本身没有单元格 GT，不能据此判定哪边正确。

## 5. 文本量异常切片（启发式）

| 文档 | 通道 | 总字符 | 中位数 | 最小 | 最大 | 低文本页(<80) |
|---|---|---|---|---|---|---|
| 合成夹具 synthetic_tender_clean.pdf | local_pdfplumber | 571 | 199 | 132 | 240 | [] |
| 合成夹具 synthetic_scanned_and_empty.pdf | local_pdfplumber | 64 | 0 | 0 | 64 | [3] |
| 真实招标文件 tender_001 | local_pdfplumber | 43042 | 729 | 34 | 1201 | [19, 28, 38, 41, 70] |
| 真实招标文件 tender_001 | remote_mineru | 42238 | 724 | 31 | 1148 | [19, 28, 41, 70] |

说明：低文本页可能只是封面、章节过渡、签章/格式模板或试运行页，不是已确认缺陷；合成异常夹具第 3 页正常文本仅 64 字，也会触发同一阈值，说明该阈值只适合作为排查入口。

### 5.1 tender_001 跨通道文本量/表块显著差异页（启发式）

| 页 | 本地字符 | MinerU字符 | 相对差 | 本地表块 | MinerU表块 | flags |
|---|---|---|---|---|---|---|
| 2 | 403 | 262 | 0.3499 | 0 | 0 | text_chars_relative_delta_over_threshold |
| 21 | 282 | 204 | 0.2766 | 1 | 1 | warning_codes_diff, text_chars_relative_delta_over_threshold |
| 22 | 333 | 465 | 0.2839 | 1 | 1 | warning_codes_diff, text_chars_relative_delta_over_threshold |
| 29 | 119 | 296 | 0.598 | 1 | 1 | warning_codes_diff, text_chars_relative_delta_over_threshold |
| 38 | 72 | 115 | 0.3739 | 1 | 1 | warning_codes_diff, text_chars_relative_delta_over_threshold |
| 50 | 793 | 724 | 0.087 | 1 | 2 | table_block_count_diff |
| 51 | 890 | 889 | 0.0011 | 1 | 2 | table_block_count_diff, warning_codes_diff |

warning code 集合差异共 25 页（[7, 8, 9, 10, 20, 21, 22, 29, 38, 44, 45, 46, 47, 48, 49, 51, 52, 53, 54, 55, 59, 60, 64, 66, 71]，其中部分页也出现在上表或 JSON `pages`）；均无单元格/整页 GT 验证。

## 6. GT 引文回查切片（已由 GT 验证）

GT 样本：`data/seed/annotations/tender_001/requirements.json` 中 25 条 requirements，分布在 11 个物理页；单标注者、未双人复核。回查检查的是原文连续子串、连续 block 区间和 `verify_evidence_ref` 契约，不等于整页文本、表格单元格或 OCR 准确率。

| 文档 | 通道 | 页文本匹配 | 连续block匹配 | 契约通过 | GT总数 | 失败requirement | 从raw重算一致 |
|---|---|---|---|---|---|---|---|
| 真实招标文件 tender_001 | local_pdfplumber | 25 | 25 | 25 | 25 | — | True |
| 真实招标文件 tender_001 | remote_mineru | 23 | 23 | 23 | 25 | ['tender_001_r18', 'tender_001_r21'] | True |

### 6.1 GT 失败条目（失败本身已由 GT/契约验证；原因分类为启发式）

| 文档 | requirement | 页 | 类别 | 契约错误 | 启发式原因分类 | 宽度/标点归一后匹配 | 混淆字符归一后匹配 |
|---|---|---|---|---|---|---|---|
| 真实招标文件 tender_001 | tender_001_r18 | 64 | scoring | no contiguous block span matched | confusable_character | False | True |
| 真实招标文件 tender_001 | tender_001_r21 | 8 | submission | no contiguous block span matched | punctuation_width_or_whitespace_change | True | True |

### 6.2 GT 页与表格 warning 页交集

| 文档 | 与warning页交集 | 交集内GT条数 | 其中契约通过 |
|---|---|---|---|
| 真实招标文件 tender_001 | [8, 44, 52, 53, 60, 64] | 14 | 14 |
| 真实招标文件 tender_001 | [8, 54, 60, 64] | 10 | 8 |

说明：引文回查通过只证明该段引文在渲染文本中可定位；表格 warning 页上的引文通过并不证明表格单元格/行列完整。GT 页集合与低文本页、空白页、扫描样例均没有交集；这些切片只能依靠 parser 输出或启发式信号，合成扫描与空白页由夹具构造预期检查，而非真实 GT。

## 7. 通道差异（本地 pdfplumber vs 真实 MinerU，启发式）

| 指标 | 本地 pdfplumber | 真实 MinerU |
|---|---|---|
| 页数 | 73 | 73 |
| block 数 | 1062 | 616 |
| block 类型 | {"table": 40, "text": 1022} | {"heading": 113, "other": 3, "table": 42, "text": 458} |
| 表格块 / 有表页 | 40 / 32 | 42 / 32 |
| 表格 warning 页 / 条 | 18 / 19 | 19 / 28 |
| 总字符（去首尾空白） | 43042 | 42238 |
| 页面字符中位数 | 729 | 724 |
| GT 契约通过 | 25 | 23 |

- 文本量相对差超过阈值的页：[2, 21, 22, 29, 38]；表块数量差异页：[50, 51]；文本量或表块结构显著差异页合集：[2, 21, 22, 29, 38, 50, 51]；warning code 差异页数量：25。
- GT 引文回查仅本地通过的 requirement：['tender_001_r18', 'tender_001_r21']（已由 GT/契约验证的通道差异）。
- 两通道表格覆盖页完全相同

## 8. 结论：已由 GT 验证 vs 仅供排查的启发式信号

### 8.1 已由 GT / 契约验证

- 真实招标文件 tender_001（local_pdfplumber）：25/25 条 GT 引文通过 page_text + 连续 block + verify_evidence_ref 契约校验；GT 覆盖 11/73 页；失败条目 无。
- 真实招标文件 tender_001：GT 与表格 warning 页交集 [8, 44, 52, 53, 60, 64]，涉及 14 条 GT，其中 14 条引文仍通过契约；仅证明引文可回查，不验证表格结构。
- 真实招标文件 tender_001（remote_mineru）：23/25 条 GT 引文通过 page_text + 连续 block + verify_evidence_ref 契约校验；GT 覆盖 11/73 页；失败条目 ['tender_001_r18', 'tender_001_r21']。
- 真实招标文件 tender_001 GT 失败：tender_001_r18（p64，scoring），契约错误 `no contiguous block span matched`；启发式原因分类 `confusable_character`。
- 真实招标文件 tender_001 GT 失败：tender_001_r21（p8，submission），契约错误 `no contiguous block span matched`；启发式原因分类 `punctuation_width_or_whitespace_change`。
- 真实招标文件 tender_001：GT 与表格 warning 页交集 [8, 54, 60, 64]，涉及 10 条 GT，其中 8 条引文仍通过契约；仅证明引文可回查，不验证表格结构。
- tender_001 本地与 MinerU 的 GT 契约通过差异条目：['tender_001_r18', 'tender_001_r21']；这是同批 GT 引文的通道差异，不是总体 OCR 准确率。

### 8.2 解析器契约输出（可复现，但不等于内容正确）

- 合成夹具 synthetic_tender_clean.pdf（local_pdfplumber）：合成夹具构造预期检查 6/6 通过。
- 合成夹具 synthetic_scanned_and_empty.pdf（local_pdfplumber）：合成夹具构造预期检查 12/12 通过。
- 合成夹具 synthetic_scanned_and_empty.pdf（local_pdfplumber）：疑似扫描页 [1]（parser warning/契约输出）；未执行 OCR。
- 合成夹具 synthetic_scanned_and_empty.pdf（local_pdfplumber）：空白页候选 [2]（`page_blank`）。
- 真实招标文件 tender_001（local_pdfplumber）：40 个表格块/32 个有表页；表格 warning 19 条，分布在 18 页 [8, 20, 21, 22, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 59, 60, 64, 66]；按 code：{'missing_cells': 19}。
- 真实招标文件 tender_001（remote_mineru）：42 个表格块/32 个有表页；表格 warning 28 条，分布在 19 页 [7, 8, 9, 10, 20, 21, 22, 29, 38, 47, 50, 51, 54, 55, 59, 60, 64, 66, 71]；按 code：{'irregular_table_rows': 12, 'missing_cells': 16}。
- tender_001 两通道 `needs_ocr_pages`：本地 []，MinerU []；没有真实扫描页触发路由。

### 8.3 仅供排查的启发式信号（未由 GT 验证）

- 合成夹具 synthetic_scanned_and_empty.pdf（local_pdfplumber）：低文本量页 [3]（阈值 80 字，未 GT 验证）。
- 真实招标文件 tender_001（local_pdfplumber）：低文本量页 [19, 28, 38, 41, 70]（阈值 80 字，未 GT 验证）。
- 真实招标文件 tender_001（local_pdfplumber）：混合文本/图像页 [27, 28]（未触发当前 needs_ocr 路由）。
- 真实招标文件 tender_001（remote_mineru）：低文本量页 [19, 28, 41, 70]（阈值 80 字，未 GT 验证）。
- 真实招标文件 tender_001（remote_mineru）：混合文本/图像页 [27, 28]（未触发当前 needs_ocr 路由）。
- 高空单元格比例且无 missing_cells warning 的页面：tender_001_local p29(66/72)、tender_001_local p38(20/25)、tender_001_local p39(10/20)、tender_001_local p71(5/10)；空字符串单元格可能包含正常空单元格，需表格 GT 复核。
- tender_001 跨通道文本量/表块差异页：文本相对差超阈值或结构差异页 [2, 21, 22, 29, 38, 50, 51]，表块数量差异页 [50, 51]，warning code 差异页 25 页；无单元格/整页 GT，不判定哪通道正确。

## 9. 局限与不能外推的结论

- 真实公开招标文件只有 tender_001 一份进入解析诊断；不能据此推导总体 OCR 准确率、总体解析准确率或跨类型稳定性。
- GT 仅包含 25 条 source_text 引文，覆盖 tender_001 的 11/73 页，且为单标注者整理、未双人复核；验证的是引文连续子串/block 契约，不是整页全量文本、表格单元格或版面 GT。
- 真实 MinerU 结果是一次远程运行（mineru-pipeline-3.4.4）；23/25 是通过该批 GT 引文回查的条数，不是 OCR 准确率。
- 两个合成 PDF 仅用于验证解析器对干净文本/简单 4×4 表格/扫描模拟页/空白页的契约行为；合成扫描页没有执行 OCR，也没有 OCR 结果 GT。
- 表格 warning（missing_cells / irregular_table_rows）是结构不确定性提示，不是已确认的内容错误；当前没有表格行/列/合并单元格 GT，无法量化表格内容准确率。
- 低文本量、图像覆盖率、高空单元格比例、跨通道文本差异和 GT 失败原因分类均为启发式信号；阈值未经过业务样本校准。
- data/tmp/ 下 raw parsed JSON 与真实 MinerU raw 输出被 .gitignore 忽略；提交的诊断快照只包含逐页统计特征、warning 和布尔回查结果，不包含原始全文。

**不得据本报告给出总体 OCR 准确率数字。** 23/25 与 25/25 是同批 GT 引文回查通过条数，样本仅来自单份招标文件且只有引文级 GT。

## 10. 下一步需要补充的样本

| 优先级 | 样本类别 | 当前缺口 | 建议补充样本 | 主要诊断指标 |
|---|---|---|---|---|
| high | 低质量真实扫描页 | 当前 seed 没有真实纯扫描招标文件；合成扫描页仅含 1 页全页图像、无 OCR 结果，无法评估倾斜/模糊/低 DPI/噪点/印章遮挡/手写批注下的识别质量。 | 至少 3-5 份独立真实扫描 PDF（不同扫描仪/APP 导出、200/300 DPI、倾斜与模糊变体）；含关键资格条款、证书编号/日期、金额、评标表格的页面级 OCR GT；同一页的原图/OCR 文本/关键字段 GT 三元组，用于分别统计字符错误、关键字段错误和引用可回查性 | needs_ocr 路由召回/误报；page_no_text_layer 是否覆盖真实扫描页；关键字段/数字/证书号 OCR 错误分类（O/0、I/1、全半角、空白、标点）；原文引文回查通过率（按文档/页/字段切片） |
| high | 混合文本/OCR 页面与混合文档 | 当前路由主要依赖“无文本层且有图像”触发扫描页；tender_001 第 27/28 页含图像但仍有文本层（启发式信号，未 GT 验证），无法判断整份远程处理或页级 OCR 的边界。 | 同一 PDF 内同时有纯数字文本页、纯扫描页、盖章/图片覆盖仍带文本层的页面（至少 3 份）；页级扫描/文本/混合标签与页码映射 GT；MinerU 或本地 OCR 的页级输出一致性样本（如单页提交 vs 整份提交对照） | 逐页路由原因与整份远程升级比例；混合页是否误判为纯文本或整份误走 OCR；页数、页码、bbox 映射是否一致；OCR 文本与文本层在关键字段上的差异 |
| high | 复杂表格与跨页表格 | 当前只有合成 4×4 带框线表格和 tender_001 的 parser warning；缺少合并单元格、无框线表、跨页表、密集评分表、旋转页的行列/单元格 GT。 | 合并单元格表头、跨页续表、无框线/少框线、密集评分表、旋转 90° 或横向页各若干真实样本；表格 GT：页号、行/列数、每个单元格原文、合并关系、跨页续表边界；对 warning 页与非 warning 页都做抽样人工复核，区分空单元格与结构提取不确定 | missing_cells / irregular_table_rows 的 precision/recall（相对人工复核）；表格行完整率、空单元格误判率、跨页表边界正确率；表格内关键要求/金额/分值引文回查通过率 |
| medium | 空白页/章节分隔页/格式模板页 | tender_001 的低文本页包含投标函格式、签章页、章节过渡页等正常版式；当前阈值会把正常章节页/模板页标为 low_text，需要区分正常低文本与异常空白/抽取失败。 | 明确标注为正常空白、章节分隔、封面/签章模板、异常空白/文本层损坏的页面样本；含页眉页脚、水印、重复文本、竖排/旋转文本的页面 | blank_page / low_text_page 误报率；页眉页脚/水印噪声比例；空白页是否需要人工复核的判定一致性 |
| medium | 乱码/文本层异常 PDF | 当前样本未出现替换字符/控制字符；没有字体编码错误、文字重叠、矢量转曲、复制乱码或双层文本等低质量文本层样本。 | 字体缺失/编码错误导致乱码的 PDF、文字重叠或双图层 PDF、只含图片但有不可见 OCR 文本层的 PDF；页面级可读性标签与关键字段 GT | replacement/control 字符比例与乱码启发式检出；文本层看似存在但实际不可用的页面识别；关键字段回查失败类型分布 |
| medium | GT 覆盖与复核机制 | 现有 25 条 GT 只覆盖 11/73 页且只验证引文子串；没有覆盖空白/扫描/低文本/表格单元格，也未经双人复核。 | 对更多招标文件/企业材料建立整页文本或区域/block 级 GT，而不是只标引文；表格页、扫描页、混合页和低文本页纳入专门切片 GT；双人独立标注抽样与分歧记录，固定标注版本和样本哈希 | 按文档/页面类型/通道切片的回查率、字段召回率、表格完整率；标注者一致性；只有多样本切片结果才用于评估总体质量 |

## 11. 复现方式与输入来源

```bash
PYTHONPATH=backend backend/.venv/bin/python evaluation/parsing/diagnose_parsing_quality.py
```

输出文件：
- `evaluation/parsing/parsing_quality_diagnostics.json`
- `evaluation/parsing/DIAGNOSTICS_REPORT.md`

输入来源：
| 输入 | 路径 | 存在 | SHA-256前16位 |
|---|---|---|---|
| local_results | evaluation/parsing/local_tender_001_results.json | True | 396baec3ea883783 |
| local_parsed | data/tmp/evaluation/tender_001.parsed.json | True | d25decc88e67f298 |
| mineru_results | evaluation/parsing/real_tender_001_results.json | True | 21d790ceab211062 |
| mineru_parsed | data/tmp/evaluation/tender_001.mineru.parsed.json | True | c9addd01b25cc4e8 |
| ground_truth | data/seed/annotations/tender_001/requirements.json | True | 5b00c7f82c04b231 |
| tender_pdf | data/seed/tenders/raw/henan_ai_support_platform_tender_2025.pdf | True | 7e16b5137715f100 |
| synthetic_clean_pdf | experiments/document_parsing/fixtures/synthetic_tender_clean.pdf | True | d697854c03f63bf9 |
| synthetic_anomaly_pdf | experiments/document_parsing/fixtures/synthetic_scanned_and_empty.pdf | True | d2383f8f787c5e7a |

说明：`data/tmp/` 下 raw parsed JSON 与真实 MinerU 输出不入 Git；若在新工作区缺失，本地 `tender_001` 可由 PDF 重新运行 `evaluate_local_tender_001.py` 生成 raw，真实 MinerU 需显式授权后重跑 `evaluate_real_mineru.py --allow-external` 或使用已有 raw。提交的 JSON 仅包含逐页聚合特征、warning 和布尔回查结果，不含原始全文。
