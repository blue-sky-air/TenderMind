# EXP-03 交付说明：中文文档解析与证据定位技术验证

日期：2026-12-20

## 1. 任务与结论

**完成内容**：在 `experiments/document_parsing/` 内实现最小可运行 PDF 解析 CLI（`pymupdf` 基线 + `pdfplumber` 替代方案对比），输出稳定页级 JSON 契约，保留物理页码、文本、行/块 bbox、表格行列与 bbox、`needs_ocr`/warning，并提供 2 个合成 PDF fixture、自动化测试、JSON 样例、基准脚本和本地对比报告。

**最重要结论**：

1. **表格与默认可用性**：在本环境合成 4×4 划线表格上，`pdfplumber 0.11.11` 默认一次正确提取行列和 bbox；`pymupdf 2.1` 默认 layout analyzer 会把该表误检为 3×3 并串字；关闭 layout（`pymupdf4llm.use_layout(False)`）后配合 `find_tables(use_layout=False)` 才得到正确的 4×4 结果。该失败和规避方式已在 `COMPARISON.md` 与实际解析器选项中记录。
2. **页码与证据回溯**：两个后端对合成样本都输出 3 页且物理页码为 `[1,2,3]`，普通中文文本、含表格页和异常页均不丢页；pytest 中固定片段与确定性伪随机抽查片段均能在对应 PDF 物理页原文找到。
3. **异常页**：两后端都会把纯图像扫描模拟页和空白页标记 `needs_ocr=true` 且给出 warning，不会把空字符串静默当成功；正常第 3 页不误报。**OCR 本身未实现、未验证**（P1，仅标记）。真实招标文件样本未取得，所有实测仅来自合成样本，真实效果标记“未验证”。

**推荐**：P0 下一轮先用 `pdfplumber` 作为 PDF 文本+简单线框表格主解析器接入证据链；保留 PyMuPDF 作为文本块/图片/后续 OCR 扩展路径，但若采用需固定已验证的 layout 关闭 workaround 并重测版本。不要在真实样本验证前基于本 spike 锁定复杂表格或重版面工具。

## 2. 变更清单

独占目录：`experiments/document_parsing/`（在独立 git worktree `/home/blue/code/TenderMind-document-parsing` 中执行，避免与并行任务 `explore/dataset` 的工作区冲突）。

- **代码**
  - `src/document_parsing/common.py`：warning/表格归一化、原子写 JSON、sha256、文档契约封装。
  - `src/document_parsing/pymupdf_parser.py`：PyMuPDF 后端（文本、块 bbox、`find_tables`、OCR 标记、layout workaround）。
  - `src/document_parsing/pdfplumber_parser.py`：pdfplumber 后端（`extract_text`、`extract_text_lines` 行级 blocks、`find_tables`）。
  - `src/document_parsing/cli.py`、`__main__.py`：CLI 入口与参数解析。
  - `src/document_parsing/__init__.py`：包版本。
  - `scripts/generate_fixtures.py`：合成 PDF fixture 生成脚本（fontTools 预子集化 CJK 字体）。
  - `scripts/benchmark.py`：独立子进程计时/峰值内存基准脚本。
  - `tests/conftest.py`、`tests/test_cli.py`：11 项 pytest 测试（参数化覆盖两个后端）。
- **数据/fixture（合成）**
  - `fixtures/synthetic_tender_clean.pdf`（65 KB，3 页，含中文正文与 4×4 划线表格）。
  - `fixtures/synthetic_scanned_and_empty.pdf`（65 KB，3 页，扫描模拟图像页 + 空白页 + 正常文本页）。
- **文档**
  - `README.md`：简短使用说明与契约摘要。
  - `COMPARISON.md`：工具文档能力/本地实测区分、失败日志、性能内存、推荐与不适用场景。
  - `DELIVERY.md`：本文件。
- **生成物（小型，入库作证据样例）**
  - `outputs/synthetic_tender_clean.pymupdf.json`、`outputs/synthetic_tender_clean.pdfplumber.json`
  - `outputs/synthetic_scanned_and_empty.pymupdf.json`、`outputs/synthetic_scanned_and_empty.pdfplumber.json`
  - `outputs/benchmark_results.json`（7 次重复的原始明细与汇总）
- **配置**
  - `requirements.txt`（版本固定）、局部 `.gitignore`（排除 `.venv/`、缓存、`__pycache__` 等）。
- **未修改**：`docs/exploration/`、根 README、根级配置、其他任务目录均未改动。`.venv/` 保留在本地并被局部 `.gitignore` 忽略，未入库。

## 3. 运行/复现方法

环境版本：Linux x86_64（`Linux-7.3.8-zen1-1-zen-x86_64-with-glibc2.44`，28 逻辑核），Python `3.14.6`。

```bash
cd /home/blue/code/TenderMind-document-parsing/experiments/document_parsing

# 安装固定版本依赖（实际验证使用 .venv）
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

# 运行 CLI（默认 pymupdf）
PYTHONPATH=src .venv/bin/python -m document_parsing \
  fixtures/synthetic_tender_clean.pdf outputs \
  --parser pymupdf --document-id synthetic_tender_clean \
  --output-name synthetic_tender_clean.pymupdf.json

# 对比后端
PYTHONPATH=src .venv/bin/python -m document_parsing \
  fixtures/synthetic_tender_clean.pdf outputs \
  --parser pdfplumber --document-id synthetic_tender_clean \
  --output-name synthetic_tender_clean.pdfplumber.json

# 异常页样本
PYTHONPATH=src .venv/bin/python -m document_parsing \
  fixtures/synthetic_scanned_and_empty.pdf outputs \
  --parser pymupdf --document-id synthetic_scanned_and_empty \
  --output-name synthetic_scanned_and_empty.pymupdf.json
PYTHONPATH=src .venv/bin/python -m document_parsing \
  fixtures/synthetic_scanned_and_empty.pdf outputs \
  --parser pdfplumber --document-id synthetic_scanned_and_empty \
  --output-name synthetic_scanned_and_empty.pdfplumber.json

# 自动化测试
PYTHONPATH=src .venv/bin/python -m pytest -v tests

# 重新生成 fixtures（可选；已提交 PDF 无需本机字体即可解析）
.venv/bin/python scripts/generate_fixtures.py

# 本地小样本基准（可选）
.venv/bin/python scripts/benchmark.py
```

输入与预期输出：输入为本地 PDF 路径 + 输出目录；成功时退出码 0，在输出目录生成 `<output-name>` JSON，打印页数和顶层 warning 数量。失败（不存在/非 PDF/损坏）退出码 1，stderr 有 `error:`，不生成目标 JSON。期望样例已在 `outputs/` 中：

- clean PDF：3 页；第 2 页 1 个 4×4 表格；无顶层 warning。
- anomaly PDF：3 页；第 1、2 页 `needs_ocr=true` 与 `needs_ocr` warning；顶层 `pages_need_ocr` 列 `1, 2`。

## 4. 实际验证记录

执行日期：2026-12-20（本机时区）。真实执行命令与结果：

1. `.venv/bin/python scripts/generate_fixtures.py`
   - 结果：生成两个 66,151 / 66,340 字节的 PDF（`fixtures/` 共 136 KB 级），使用系统思源黑体子集嵌入。
2. `PYTHONPATH=src .venv/bin/python -m document_parsing fixtures/synthetic_tender_clean.pdf outputs --parser pymupdf --document-id synthetic_tender_clean --output-name synthetic_tender_clean.pymupdf.json`
   - 结果：退出 0；`parsed ... with pymupdf: 3 page(s), 0 top-level warning(s)`。
3. 同上的 `pdfplumber` 运行：退出 0；3 页、0 顶层 warning。
4. anomaly PDF 两后端运行：退出 0；各 3 页、1 顶层 warning（`pages_need_ocr`）。
5. `PYTHONPATH=src .venv/bin/python -m pytest -v tests`
   - 结果：`collected 11 items`，`11 passed in 2.42s`（Python 3.14.6 / pytest 9.0.3）。
   - 覆盖：两后端 clean PDF JSON 契约与页数/页码；固定片段 + 确定性随机行抽查回溯；表格行列/bbox 精确校验；扫描页/空白页 warning（两后端）；非 PDF 损坏输入（两后端）与不存在输入清理失败。
6. `.venv/bin/python scripts/benchmark.py`
   - 结果：写入 `outputs/benchmark_results.json`；7 次重复（另有 1 次 warm-up 不计入）。中位结果见 `COMPARISON.md` 3.4 节（PyMuPDF 解析约 120–129 ms、峰值 RSS 约 78–88 MB；pdfplumber 约 6–21 ms、约 39–40 MB；仅 3 页合成 PDF，不可外推）。
7. 失败项/明显失败记录：
   - PyMuPDF 2.1 默认 `Page.find_tables()` 在合成表格页误检 3×3 且单元格串字；`use_layout=False` 仍丢表头/末列字符；关闭 layout analyzer 后修复（详见 `COMPARISON.md` 3.3 节与 `outputs/synthetic_tender_clean.pymupdf.json`）。
   - pytest 中两后端损坏/非 PDF 用例按预期失败退出（测试通过，属于验证异常路径）。
   - 真实 PDF 样本对比、OCR、DOCX/XLSX、复杂表格、旋转页、加密 PDF、大文件性能：**未执行/未验证**。
8. 其余实际执行验证：
   - `git diff --check`（提交前执行，见下方 Git 记录）；`git status --short` 最终检查。
   - 未执行真实 EXP-01 样本验证：执行时协调者工作区 `data/seed/raw`、`data/seed/synthetic`、`data/seed/excerpts` 均为空。

## 5. 数据与依赖来源

- **数据**：无外部下载、无真实招标文件。两个 fixture 均由本目录 `scripts/generate_fixtures.py` 合成；所有单位、项目编号、金额、人员/证书类信息均为明显虚构（标题/正文含“合成样例”）。`outputs/` 中 JSON 是这两个合成 PDF 的真实解析器输出，不是手工编写或用 mock 替代的解析结果。
- **字体**：生成 fixture 时读取本机系统字体 `/usr/share/fonts/adobe-source-han-sans/SourceHanSansCN-Regular.otf`（思源黑体 / Adobe Source Han Sans CN，SIL Open Font License 1.1），通过 fontTools 只嵌入用到的字形子集；仓库只提交生成的 PDF，不提交字体文件。解析已提交 PDF 不需要该字体。
- **Python 依赖（`requirements.txt` 实际安装版本）**：
  - `pymupdf==2.1`（PyPI：https://pypi.org/project/pymupdf/2.1/；内置 MuPDF 1.28.6；许可证：GNU AGPL-3.0 或 Artifex 商业许可双协议；注意 AGPL 合规约束）。该版本依赖链还安装了 `pymupdf4llm==2.1`、`pymupdf-layout==2.1`、`onnxruntime`、`numpy` 等，未逐一审计其全部许可证。
  - `pdfplumber==0.11.11`（PyPI：https://pypi.org/project/pdfplumber/0.11.11/；MIT；依赖 `pdfminer.six==20260107` MIT、`pypdfium2==5.15.2` 等）。
  - `fonttools==4.63.0`（PyPI：https://pypi.org/project/fonttools/4.63.0/；MIT；仅重新生成 fixtures 使用）。
  - `pytest==9.0.3`（PyPI：https://pypi.org/project/pytest/9.0.3/；MIT；仅测试使用）。
- **第三方项目**：未放入或复制任何第三方仓库；未下载外部模型；未使用 API Key/Cookie/令牌。

## 6. Mock 与真实边界

- **真实执行**：两个 parser 对合成 PDF 的真实文本/表格/bbox 提取、文件打开错误处理、JSON 写出、测试与 benchmark 都是实际运行。
- **合成 fixture**：`fixtures/` 两个 PDF 全部为自建合成样本，内容虚构，文件名、标题与正文标注“合成样例/虚构”；不含真实企业或个人数据。
- **Mock**：无 mock parser；无手工编写 JSON 冒充工具输出（`outputs/` 均由 CLI 命令生成）。
- **人工整理/修正**：无人工修正解析结果。
- **未执行**：OCR（仅标记 `needs_ocr`）、真实文件解析对比、复杂版面/表格、LLM/向量化、DOCX/XLSX、数据库/API/前端。

## 7. 已知问题与风险

1. **真实样本未验证**：fixture 仅 2 个 × 3 页、简单单栏中文和规则划线表格；不能证明真实招标文件的提取精度、表格召回、版面顺序或异常覆盖率。
2. **PyMuPDF 2.1 layout bug 与 workaround**：需依赖 `pymupdf4llm.use_layout(False)` 全局关闭 layout 标志，且这是本环境版本的实测现象；升级 PyMuPDF 或其他环境可能复现/修复不同，需回归测试。该 workaround 对单进程 CLI 安全，若未来用于并发服务需确认全局开关影响。
3. **表格局限**：只验证了简单网格；合并/跨页/无框线/嵌套表格、多行换行单元格、页眉页脚突起等未验证；`missing_cells`/`irregular_table_rows` 仅给 warning，不能保证结构正确。表格文字同时保留在 `pages[].text` 中，与 `tables[].rows` 存在内容重复，下游抽取时需注意去重。
4. **扫描页/空白页**：`needs_ocr` 仅根据“提取文本为空”判断，不能区分纯空白页是否值得 OCR（warning 文案有区分图像/无图像，但 `needs_ocr` 都为 true）；OCR 未接入。图片型表格/印章未验证。
5. **页码/bbox**：`printed_page_number` 未实现，恒为 `null`；物理页码由工具页序 1..N 给出。bbox 坐标原点/单位一致，但不同工具对文本块上下沿取整略有差异，逐字级 bbox 精度未评估。PyMuPDF 文本在表格页有额外空行/前导空格，若下游要求紧凑文本需归一化但不要破坏原文证据匹配。
6. **错误/安全**：密码保护 PDF 仅代码路径会报错，未用真实加密样本验证；损坏 PDF 能清理失败，但大文件/超时/恶意 PDF 未测试；无隐私脱敏功能。
7. **性能内存**：仅测 3 页合成文件，PyMuPDF 2.1 安装依赖较重（峰值 RSS 约 78–88 MB vs pdfplumber 约 39–40 MB），生产部署需重新在真实规模上测量。
8. **许可证风险**：PyMuPDF AGPL-3.0/commercial 对闭源分发有约束，需协调者/法务确认；本轮未审计全部传递依赖许可证。

## 8. 集成建议

- **复用入口**：`PYTHONPATH=src .venv/bin/python -m document_parsing <pdf> <out_dir> --parser pymupdf|pdfplumber --document-id <id>`；也可直接 import `document_parsing.pymupdf_parser.parse_pdf` / `document_parsing.pdfplumber_parser.parse_pdf`。
- **与 EXP-04 的契约兼容**：使用 `schema_version: "0.1"` 的 JSON：
  - 证据定位直接取 `pages[].page_number`（从 1 开始物理页码）+ `pages[].text`；若需要精确定位，可从 `pages[].blocks[].bbox` 或 `pages[].tables[].bbox` 取坐标。要求抽取出的 `source_text` 必须从 `pages[].text` 或 block/table 输出中选择连续原文，不能由模型改写；由于表格页文本包含空白/换行差异，建议在生成 `source_text` 时保留实际提取文本，并在校验时规范化空白后再比对。
  - `document_id` 可由调用方经 `--document-id` 传入；输出顶层有 `pages[].printed_page_number` 字段（本轮为 `null`，不会伪造印刷页码）。
  - 对 `warnings` 的建议格式为对象 `{"code": ..., "message": ...}`；下游可按 `needs_ocr` / `pages_need_ocr` / `table_extraction_failed` 等 code 做展示或重试；`tables[].rows` 中缺失单元格为 `null`，并附 `warnings`。
  - 与建议契约的扩展字段：`page_count`、`source`（sha256/大小）、每页 `width`/`height`/`needs_ocr`/`printed_page_number`、block 的 `block_index`/`lines`、table 的 `page_number`/`table_index`/`row_count`/`column_count` 等、`parser.options`/`coordinate_system`。下游应忽略未知字段以保持兼容。
- **不兼容/需协调事项**：pdfplumber blocks 为行级（无段落 block API），PyMuPDF blocks 为文档原生块；二者字段结构一致但粒度/文本空白不完全一致，下游不要假设 block text 与 pdfplumber 完全相同。若要统一更严格的段落/表格规范，应在下一轮契约中固定后再接入正式后端。

## 9. 需要协调者决定的问题

1. **解析器主选型**：是否接受以 `pdfplumber` 作为 P0 集成主解析器（本合成样本表现更好），还是继续以 PyMuPDF 为主并保留 layout workaround？若未来需要 PyMuPDF OCR 能力，是否采用“PyMuPDF 文本+pdfplumber 表格”的组合适配层，还是升级/换版重测后再定。
2. **PyMuPDF 许可证**：`pymupdf` 的 AGPL-3.0/商业许可是否满足项目后续分发约束；若不满足，需在下一轮改用 pdfplumber/其他 MIT/BSD 方案并移除 PyMuPDF 依赖。
3. **真实样本与 P1 优先级**：EXP-01 真实样本交付后，是否安排在本 CLI 上重跑基准并验证复杂表格；扫描件 OCR（本地 Tesseract 或其他）是否必要时再做 P1 对比，以及是否需要 Docling/MinerU 复杂版面评估。
4. **证据契约细节**：`source_text` 校验是否采用“空白规范化后包含”规则，以及表格文本是否需从 `pages[].text` 中剔除/保留（目前两个 parser 都保留页面正文含表格文本，表格结构在 `tables` 中另有表达）。

## 10. Git 信息

- 基线 commit：`70f26b3`（`docs: add parallel exploration tasks`）。
- 建议/最终分支：`explore/document-parsing`。
- 工作区：独立 git worktree `/home/blue/code/TenderMind-document-parsing`；未改动其他分支/任务目录，未 push/merge/创建 PR。
- 交付 commit hash：`e1dc802883deb9c70861497d7de9a8de01509257`（包含全部交付物与 `DELIVERY.md` 的 commit；提交后仅回填本行会另记一条文档元数据提交，最终分支 HEAD 以交付回报为准）。
