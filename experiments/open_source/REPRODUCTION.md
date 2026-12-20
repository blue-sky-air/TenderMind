# EXP-02 最小复现记录

日期：2026-12-20（Asia/Shanghai）

本文件只记录**实际执行过**的命令、结果与失败。未运行的候选不在此声称复现。

## 1. 环境

- 主机：Linux（x86_64），15Gi 内存，NVIDIA GeForce RTX 4060 Laptop GPU（有 GPU，但本次最小复现主要用 CPU 路径；Docling 安装拉入了 CUDA 依赖）
- 系统 Python：3.14.6；`uv` 可用
- 复现用虚拟环境（都在仓库外 `/tmp/opencode/exp02/`，未提交）：
  - PyMuPDF：`uv venv --python 3.12 venvs/pymupdf` → Python 3.12.16
  - Docling：`uv venv --python 3.12 venvs/docling` → Python 3.12.16
- 第三方源码克隆到 `/tmp/opencode/exp02/src/`（未复制进本仓库）
- 合成样例：由 `repro/pymupdf_repro.py` 生成的中文 PDF，内容为虚构示例（“演示招标文件（合成数据，仅用于解析验证）”及虚构表格），不含任何真实企业/项目数据。

> 说明：本目录脚本默认将生成物写入 `repro/out/`（已在 `.gitignore` 排除）；关键结果 JSON 复制到 `repro/results/` 便于审阅。

## 2. PyMuPDF 最小复现（已执行成功）

### 2.1 安装

```bash
cd /tmp/opencode/exp02
uv venv --python 3.12 venvs/pymupdf
uv pip install --python venvs/pymupdf/bin/python pymupdf
venvs/pymupdf/bin/python -c "import pymupdf; print(pymupdf.__version__)"
```

实际结果：

- 安装版本：`pymupdf 2.3`，同时安装了 `pymupdf-layout 2.3`、`pymupdf4llm 2.3`、`pyyaml`、`tabulate`（本次只使用了基础 API，未验证 ML 版面功能）。
- 安装后导入输出：`2.3 /tmp/opencode/exp02/venvs/pymupdf/lib/python3.12/site-packages/pymupdf/__init__.py`。

### 2.2 默认环境运行（无中文 OCR 语言包）

```bash
venvs/pymupdf/bin/python pymupdf_repro.py
```

脚本行为：生成 2 页合成中文 PDF（第 1 页可搜索文本 + 3×3 有框线中文表格；第 2 页是把第 1 页渲染为整页图片，模拟无文字层扫描页），然后提取文本/bbox/表格并尝试 OCR。

实际输出摘要（完整 JSON：`repro/results/pymupdf_result_default_env.json`）：

- `pages: 2`
- 第 1 页：`char_count: 144`；文本 block 及 bbox 正常，例如标题 `演示招标文件（合成数据，仅用于解析验证）` bbox `[72.0, 74.0, 392.0, 93.2]`
- 第 2 页（图片页）：`char_count: 0`、`image_count: 1`，无文本 block
- 短语搜索：`page.search_for("独立承担民事责任")` 命中，bbox `[180.0, 144.0, 276.0, 158.4]`
- 表格：`page.find_tables()` 识别 1 个表，bbox `[72.0, 260.0, 512.0, 356.0]`，3 行 3 列，提取结果：
  - `["评审因素", "资格条件", "分值"]`
  - `["营业执照", "有效期内", "10"]`
  - `["项目经理证书", "高级职称", "5"]`
- OCR：失败，输出
  - 标准错误：`Error opening data file /usr/share/tessdata/chi_sim.traineddata` / `Failed loading language 'chi_sim'` / `Tesseract couldn't load any languages!`
  - 脚本捕获异常：`FzErrorLibrary: code=3: Tesseract language initialisation failed`
- 脚本内置总耗时（含生成 PDF 与提取）：`0.944s`

### 2.3 补充中文语言包后重试 OCR

```bash
mkdir -p /tmp/opencode/exp02/tessdata
curl -sS --retry 2 -m 60 -L \
  "https://github.com/tesseract-ocr/tessdata_fast/raw/main/chi_sim.traineddata" \
  -o /tmp/opencode/exp02/tessdata/chi_sim.traineddata
TESSDATA_PREFIX=/tmp/opencode/exp02/tessdata venvs/pymupdf/bin/python - <<'PY'
import pymupdf, time
doc = pymupdf.open("/tmp/opencode/exp02/out/synthetic_zh.pdf")
p = doc[1]
t0 = time.perf_counter()
tp = p.get_textpage_ocr(language="chi_sim", dpi=150, full=True)
txt = p.get_text(textpage=tp)
print("OCR OK chars=", len(txt), "elapsed=", round(time.perf_counter() - t0, 2))
print(repr(txt[:300]))
PY
```

实际结果：

- 下载文件：`tessdata/chi_sim.traineddata`，2.4MB（来源 `tesseract-ocr/tessdata_fast`）
- 输出：`OCR OK chars= 114 elapsed= 0.72`
- 文本前 300 字符：
  ```
  '演示招标文件(合成数据\n，仅用于解析\n验证)\n第一章” 资格要求\n1 .投标人须具有独立承担民事责任的能力。\n2\n. ，近三年内至少完成一项类似项目，合同金额\n不低于1 0 0 万元。\n3 .，拟派项目经理须具备高级职称证书。\n'
  ```
- 观察：中文 OCR 可运行，但存在空格/标点噪声（“1 0 0 万元”“1 .投标人”“第一章” 引号异常等），且第 2 页 OCR 只恢复文本，不恢复表格；`get_textpage_ocr` 不返回 Word 级 bbox（本次未进一步验证其 OCR 文本层坐标接口）。

### 2.4 结论

- PyMuPDF 的文本层、物理页遍历、精确短语 bbox、规则有框线表格在合成样例上可直接工作。
- 扫描页必须配置 Tesseract 中文语言包（或 RapidOCR）并做 OCR 后处理；不能把“安装 PyMuPDF”等同于“支持中文扫描件”。

## 3. Docling 最小复现

### 3.1 安装命令与失败记录

首次尝试（按 README 默认 `uv pip install docling`）：

```bash
cd /tmp/opencode/exp02
uv venv --python 3.12 venvs/docling
uv pip install --python venvs/docling/bin/python docling > /tmp/opencode/exp02/docling_install.log 2>&1
```

实际结果：**失败**。在 Linux 上默认解析到 PyTorch CUDA 运行时依赖，uv 缓存下载量超过 10GB，安装到 `triton==3.9.0` 时 `/tmp`（7.7GB tmpfs）配额耗尽：

```text
error: Failed to install: triton-3.9.0-cp312-abi3-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl
  cause: Failed to copy to `/tmp/opencode/exp02/venvs/docling/lib/python3.12/site-packages/triton/backends/nvidia/lib/cupti-blackwell/libnvperf_host.so`
  cause: failed to copy file ... Disk quota exceeded (os error 122)
```

清理失败环境后改用 CPU 依赖重试（成功）：

```bash
rm -rf /tmp/opencode/exp02/venvs/docling
cd /tmp/opencode/exp02
uv venv --python 3.12 venvs/docling
uv pip install --python venvs/docling/bin/python --torch-backend cpu docling
uv pip install --python venvs/docling/bin/python onnxruntime
```

实际安装结果（`uv pip list`）：

- `docling 2.159.1`、`docling-core 2.110.0`、`docling-parse 7.29.1`、`pypdfium2 5.15.2`
- `torch 2.16.0+cpu`、`transformers 5.27.1`、`rapidocr 3.10.1`
- 随后补装 `onnxruntime 1.32.0`（`flatbuffers 26.12.11`、`protobuf 7.37.1`）
- 虚拟环境体积约 1.6GB（不含模型缓存）；首次转换下载模型到 Hugging Face 缓存（`~/.cache/huggingface/hub`），模型缓存约 1.7GB。

> 说明：安装 `docling` 本身**没有**安装 `onnxruntime`，但 invoking RapidOCR 需要它；首次运行时因此出现 OCR 阶段失败（见 3.2）。

### 3.2 首次转换（缺少 onnxruntime，部分成功）

输入：第 2 节 PyMuPDF 脚本生成的合成中文 PDF `out/synthetic_zh.pdf`（也可由仓库内 `repro/pymupdf_repro.py` 重新生成）。

```bash
cd /tmp/opencode/exp02
rm -rf docling_out && mkdir -p docling_out
time venvs/docling/bin/docling convert out/synthetic_zh.pdf --to json \
  --output docling_out --ocr --ocr-engine rapidocr --ocr-lang ch \
  --device cpu --pipeline standard > docling_run.log 2>&1
```

实际结果：

- 命令退出码 `0`，日志显示转换耗时 95.76s（主要为首次下载 `docling-project/docling-layout-heron` 与 `docling-project/docling-models` v2.3.0 模型）。
- 但日志同时出现：
  ```text
  ERROR docling.pipeline.standard_pdf_pipeline: Stage ocr failed for run 1: onnxruntime is not installed.
  ImportError: onnxruntime is not installed.
  WARNING docling.cli.main: Document .../synthetic_zh.pdf was only partially converted.
  ```
- 输出 `synthetic_zh.json` 仅含第 1 页文本层内容（5 个 text item、1 个 table 9 个单元格），第 2 页无 OCR 文本/表格。**退出码 0 不等于全流程成功**；集成层需要检查日志/文档完整性或转换状态。

### 3.3 补装 onnxruntime 后重跑（成功）

```bash
cd /tmp/opencode/exp02
uv pip install --python venvs/docling/bin/python onnxruntime
rm -rf docling_out && mkdir -p docling_out
time venvs/docling/bin/docling convert out/synthetic_zh.pdf --to json \
  --output docling_out --ocr --ocr-engine rapidocr --ocr-lang ch \
  --device cpu --pipeline standard > docling_run2.log 2>&1
```

实际结果：

- 退出码 `0`；日志无 ERROR/WARNING；转换耗时 7.32s，整个命令 wall time 约 12.26s（模型已缓存；CPU 推理）。
- `synthetic_zh.json` 大小 265,465 字节，`schema_name: DoclingDocument`，`version: 1.13.0`，`pages: ["1","2"]`。
- 第 1 页（文本层）：5 个 text item（标题/章节标题/3 条要求，中文与原文一致），每个带 `prov.page_no=1` 与 bbox（`coord_origin: BOTTOMLEFT`）；1 个 table，9 个单元格，中文单元格文本全部正确，单元格 bbox 为 `coord_origin: TOPLEFT`。
- 第 2 页（整页图片，无文字层，简单合成扫描页）：
  - RapidOCR 中文恢复 5 个 text item，文本与第 1 页一致（无 PyMuPDF+Tesseract 的“1 0 0”空格）；
  - 识别出 1 个 table，9 个单元格，文本同样为 `评审因素/资格条件/分值/营业执照/有效期内/10/项目经理证书/高级职称/5`；
  - 文本/表格 provenance 的 bbox 为 `BOTTOMLEFT`，单元格 bbox 为 `TOPLEFT`。
- 仓库内封装脚本 `repro/docling_repro.py` 的实跑结果（`repro/results/docling_result.json`）：`ok: true`，`elapsed_seconds: 11.654`，`text_items_by_page: {"1":5,"2":5}`，`table_cells_by_page: {"1":9,"2":9}`，`warnings_or_errors: []`。

```bash
# 在仓库内复现（需先在 docling 环境安装 onnxruntime，并使用 docling 环境的 python 执行）
/tmp/opencode/exp02/venvs/pymupdf/bin/python repro/pymupdf_repro.py
/tmp/opencode/exp02/venvs/docling/bin/python repro/docling_repro.py \
  repro/out/synthetic_zh.pdf repro/results/docling_result.json
```

### 3.4 结论与限制

- Docling 在**清晰的合成中文文本页与由矢量渲染得到的简单扫描页**上同时得到了正确文本、页码+bbox provenance 和 3×3 表格单元格文本；代码 MIT，结构化模型符合 TenderMind 方向。
- 限制：合成扫描页非常干净，不代表真实低质量/倾斜/盖章扫描件准确率；未验证合并单元格/跨页表/无线框表；未测真实招标文件；默认安装依赖极重；`onnxruntime` 需手动补装且部分失败时 CLI 可能仍返回 0；同一文档内 bbox `coord_origin` 不一致（BOTTOMLEFT vs TOPLEFT）。

## 4. 未安装/未运行的项目及原因

- **MinerU**：4.x 基础包 + 模型资源（ONNX/llama.cpp/VLM 权重）体积大、首次需下载模型；本轮已选中 PyMuPDF/Docling 两个最小复现，不为凑数安装；仅做源码/文档/模型卡核验。
- **PaddleOCR**：PaddlePaddle/PaddleX 依赖与模型下载较重；仅文档/源码核验，等待 EXP-03 需要时实测。
- **RAGFlow**：需要 Docker Compose 多服务/约 4C/16GB/50GB 资源，且本质是平台而非单模块；按任务边界未安装。
- **LangGraph**：未安装；其必要性根据源码/文档与当前有限状态链路判断，P0 不引入。
- **PDF.js / react-pdf**：未搭建前端工程实跑；只核验 npm 版本、README 与源码 API。
- **rag-tender / tender-review-kit**：未安装或运行其测试；只读源码/文档/测试清单。

## 5. 数据与失败记录汇总

| 项目 | 命令/动作 | 结果 |
|---|---|---|
| 数据采集 | 初次批量 GitHub API 请求 | 部分请求出现 `SSL: UNEXPECTED_EOF_WHILE_READING`；改为 `curl --retry` / `git ls-remote` / raw 文件补齐；个别仓库（如 bidmatch）404 未核验 |
| 源码获取 | `git clone --depth 1` 到 `/tmp/opencode/exp02/src/` | 成功：PyMuPDF、docling、MinerU、rag-tender、react-pdf；均未提交到 TenderMind |
| PyMuPDF OCR | 默认环境调用 `get_textpage_ocr(language="chi_sim")` | 失败（缺少 `chi_sim.traineddata`）；配置本地 tessdata 后重试成功但有文本噪声 |
| Docling 首次安装 | 默认 `uv pip install docling` | 失败：CUDA 依赖超出 `/tmp` 7.7GB tmpfs 配额（`triton` 复制时报 `Disk quota exceeded (os error 122)`）；后以 `--torch-backend cpu` 成功安装 |
| Docling 首次转换 | RapidOCR 未装 `onnxruntime` | CLI 退出码 0 但仅部分成功（OCR stage failed），第 2 页无文本/表格 |
| Docling 重跑 | 补装 `onnxruntime 1.32.0` 后转换 + `repro/docling_repro.py` | 成功：2 页均提取 5 文本项、9 表格单元格；脚本耗时 11.654s，日志无告警；结果见 `repro/results/docling_result.json` |

> 所有未运行项在 [REPORT.md](REPORT.md) 与 [PROJECT_CARDS.md](PROJECT_CARDS.md) 中均标注为“未实测/仅文档核验”，不构成“已验证”。
