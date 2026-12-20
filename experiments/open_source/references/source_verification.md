# 2026-12-20 来源核验命令与 URL 记录

本文件便于复核 REPORT/PROJECT_CARDS 中的版本、许可证和源码位置。第三方仓库仅在 `/tmp/opencode/exp02` 临时克隆，未复制到本仓库。

## 使用的核验通道

- GitHub API（`https://api.github.com/repos/<owner>/<repo>`）：stars、license、pushed_at、archived；部分请求出现 SSL EOF 后重试。
- `git ls-remote --tags https://github.com/<owner>/<repo>.git`：tag 与 peeled commit。
- PyPI JSON API：`https://pypi.org/pypi/<pkg>/json`（版本、上传时间、requires_python、license 字段）。
- npm registry：`https://registry.npmjs.org/<pkg>`（版本、发布时间、license、peerDependencies）。
- raw.githubusercontent.com：读取指定 tag 的 README/LICENSE/pyproject/源码。
- Hugging Face API：`https://huggingface.co/api/models/<repo>` 与 `raw/main/README.md` 模型卡（license 元数据）。
- 本地源码克隆（depth=1，HEAD）：
  - `https://github.com/pymupdf/PyMuPDF.git` → `565b5d4e8fdeb1661449dd341746544a2f118c1a`
  - `https://github.com/docling-project/docling.git` → `f3fc4a6b0b9ee10b50decbf555454975cfb5cb8f`
  - `https://github.com/opendatalab/MinerU.git` → `b9dce50fb3e5abd057003d83032cc7728e776df7`
  - `https://github.com/HunterLzap/rag-tender.git` → `b5e0f8e447bc07c521531a30b426fa790ca290f8`
  - `https://github.com/wojtekmaj/react-pdf.git` → `d0d632ddd897806e3a93bef25938908d268bf516`

## 关键 raw 路径

- PyMuPDF：`pymupdf/PyMuPDF` 的 `COPYING`、`README.md`、`docs/recipes-text.rst`、`docs/installation.rst`、`docs/functions.rst`。
- Docling：`docling-project/docling` 的 `LICENSE`、`README.md`、`pyproject.toml`、`docs/usage/model_catalog.md`、`docs/concepts/chunking.md`、`docling/pipeline/standard_pdf_pipeline.py`、`docling/datamodel/pipeline_options.py`；`docling-project/docling-core` 的 `docling_core/types/doc/document.py`、`docling_core/transforms/chunker/hybrid_chunker.py`。
- MinerU：`opendatalab/MinerU` 的 `LICENSE.md`、`README.md`、`pyproject.toml`、`mineru/version.py`、`mineru/model/registry.py`、`docs/zh/reference/output_files.md`、`docs/proposals/structured-content-schema.md`、`docs/next/model-assets.md`。
- PaddleOCR：`PaddlePaddle/PaddleOCR` tag `v3.8.0` 的 `README.md`、`LICENSE`、`pyproject.toml`。
- RAGFlow：`infiniflow/ragflow` tag `v1.1.0` 的 `README.md`、`LICENSE`、`pyproject.toml`、`docker/README.md`。
- LangGraph：`langchain-ai/langgraph` 的 `LICENSE`、`libs/langgraph/README.md`。
- PDF.js：`mozilla/pdf.js` tag `v6.5.438` 的 `package.json`、`LICENSE`、`README.md`、`src/display/api.js`、`web/text_layer_builder.js`、`web/text_highlighter.js`。
- react-pdf：`wojtekmaj/react-pdf` tag `v11.1.0` 的 `LICENSE`、`README.md`、`packages/react-pdf/package.json`、`packages/react-pdf/src/Page.tsx`。
- rag-tender：`HunterLzap/rag-tender` 的 `README.md`、`LICENSE`、`PROJECT_STATE.md`、`backend/pyproject.toml`、`backend/app/services/parser.py`、`suggestions.py`、`retrieval.py`、`backend/tests/test_rules.py`、`frontend/package.json`。
- tender-review-kit：`matongAI-lab/tender-review-kit` 的 `README.md`、`LICENSE`。

## 模型卡核验

- Hugging Face API 查询结果（2026-12-20）：
  - `docling-project/docling-layout-heron`：`apache-2.0`
  - `docling-project/docling-models`：`cdla-permissive-2.0`, `apache-2.0`
  - `ibm-granite/granite-docling-258M`：`apache-2.0`
  - `opendatalab/MinerU-4_models_torch`：`apache-2.0`（raw README front matter）
  - `opendatalab/MinerU-4_models_onnx`：未标统一 license；README 声明 “The original models retain their respective licenses and attribution.”
  - `opendatalab/MinerU2.5-Pro-2605-1.2B`：`apache-2.0`
  - `opendatalab/MinerU2.5-Pro-2604-1.2B`：`apache-2.0`
  - `opendatalab/MinerU2.5-2509-1.2B`：`agpl-3.0`

## 复现环境（未入库）

- 虚拟环境：`/tmp/opencode/exp02/venvs/pymupdf`、`/tmp/opencode/exp02/venvs/docling`
- 生成物：`/tmp/opencode/exp02/out/`、`/tmp/opencode/exp02/docling_out/`
- OCR 语言数据：`/tmp/opencode/exp02/tessdata/chi_sim.traineddata`（2.4MB，`tessdata_fast`）
