# EXP-02 交付说明

分支：`explore/open-source`（独占工作目录 `experiments/open_source/`）

## 1. 任务与结论

**任务**：调研与 TenderMind 相似的招投标/合规审查项目，以及可复用的中文文档解析、RAG/知识库、LLM 工作流和前端证据交互技术，区分“直接复用 / 参考实现 / 不采用”，并做力所能及的最小复现。

**完成内容**：

- 调研并核验 10 个候选（8 个技术组件 + 2 个同类早期项目），另扫描并记录了 1 个同类项目作为观察；所有链接、版本/commit、许可证与维护状态均于 2026-12-20 实际访问核验。
- 产出统一比较矩阵、分维度选型影响、按优先级建议、3 个深度候选卡片（PyMuPDF / Docling / MinerU）和同类项目笔记。
- 在仓库外临时目录对 PyMuPDF 2.3 与 Docling 做了最小复现；复现脚本和真实结果保存在本目录 `repro/`，并如实记录失败（OCR 缺语言包、Docling 默认安装超出 `/tmp` 7.7GB 配额后改用 CPU 依赖）。
- 遵守边界：未修改 `docs/exploration/`、根目录依赖、README、Docker/CI；未提交第三方源码、模型、虚拟环境或缓存；未访问/暴露任何本地密钥。

**最重要的三条结论**：

1. **未发现成熟、可直接整体复用的同类开源招投标审查实现。** `rag-tender`（MIT，HEAD `b5e0f8e`，约 85 stars）是最接近的工作流参考，但其自身文档明确真实模型链路与准确率未验收；只适合借鉴 `SourceSpan`/原文回查/保守状态设计，不建议整库迁入。
2. **PyMuPDF 是已实测可用的 PDF 证据底层，但 AGPL-3.0 是必须提前决策的约束。** 合成中文 PDF 上文本、1-based 物理页、短语 bbox、3×3 表格实测通过；扫描页需额外中文 OCR 语言包且输出有噪声。Docling 代码 MIT、`DoclingDocument` provenance 设计契合证据契约；补装 `onnxruntime` 后，合成 2 页中文 PDF（含整页图片模拟扫描页）文本与 3×3 表格均正确，但默认安装依赖极重（本次因 `/tmp` 7.7GB 配额失败，改用 CPU 依赖后 venv 约 1.6GB+模型缓存约 1.7GB），且同一文档内 provenance 与单元格 bbox 坐标原点不同（BOTTOMLEFT vs TOPLEFT）；MinerU 中文能力最全但许可为自定义附加条款且模型权重许可因版本而异、部署最重，本轮未实测。
3. **P0 不需要 RAGFlow 或 LangGraph。** RAGFlow 是多服务重平台（README 建议 4C/16GB/50GB）且页码/bbox 级证据契约未核实；LangGraph 对当前有限状态 + 人工复核 + 确定性规则链路属于过度设计。前端证据定位优先复用 PDF.js 文本层/高亮（React 19 可用 `react-pdf` 11.1.0，MIT，锁定 `pdfjs-dist` 6.5.438）；解析器主选与 OCR 必要性应由 EXP-03 用真实中文样本对比后确定。

## 2. 变更清单

全部位于 `experiments/open_source/` 独占目录：

| 文件/目录 | 类型 | 说明 |
|---|---|---|
| `REPORT.md` | 文档 | 总报告：同类项目扫描、统一比较矩阵、选型影响、分级建议、待 EXP-03/04 实测问题、来源核验清单 |
| `PROJECT_CARDS.md` | 文档 | 3 个深度候选（PyMuPDF、Docling、MinerU）的身份、源码证据、许可、部署成本、实测结果与复用边界 |
| `REPRODUCTION.md` | 文档 | 实际环境、命令、结果、日志摘要、失败记录与未运行项说明 |
| `DELIVERY.md` | 文档 | 本交付说明 |
| `repro/pymupdf_repro.py` | 代码 | 自写的合成中文 PDF 最小复现脚本（生成 2 页样例，测文本/bbox/表格/OCR） |
| `repro/docling_repro.py` | 代码 | 自写的 Docling 最小复现脚本（调用 `docling convert`，仅处理合成 PDF） |
| `repro/results/pymupdf_result_default_env.json` | 生成结果 | PyMuPDF 默认环境（无中文 Tesseract 语言包）实测输出 |
| `repro/results/pymupdf_result_with_tessdata.json` | 生成结果 | 配置本地 `chi_sim.traineddata` 后 OCR 重试结果（2.4MB 语言包未提交） |
| `repro/results/docling_result.json` | 生成结果 | Docling 最小复现结果（合成 2 页 PDF 的文本、bbox、表格单元格与告警摘要） |
| `references/similar_projects_notes.md` | 文档 | 同类项目核验笔记（rag-tender、tender-review-kit、BidPilot-AI 及未核验搜索项） |
| `references/source_verification.md` | 文档 | 2026-12-20 实际核验通道、raw 路径、模型卡结果与临时环境说明 |
| `.gitignore` | 配置 | 排除局部虚拟环境、缓存、生成 `repro/out/`、日志、密钥、第三方源码/模型目录 |

未产生代码集成改动，未修改任何其他任务目录或根级文件。

## 3. 运行 / 复现方法

完整记录见 [REPRODUCTION.md](REPRODUCTION.md)。摘要：

- 环境：Linux x86_64，15Gi RAM，RTX 4060 Laptop GPU；`uv`；Python 3.12.16 虚拟环境。
- 第三方源码只克隆到 `/tmp/opencode/exp02/src/`；虚拟环境位于 `/tmp/opencode/exp02/venvs/`；均未入库。
- PyMuPDF：
  ```bash
  uv venv --python 3.12 /tmp/opencode/exp02/venvs/pymupdf
  uv pip install --python /tmp/opencode/exp02/venvs/pymupdf/bin/python pymupdf
  /tmp/opencode/exp02/venvs/pymupdf/bin/python repro/pymupdf_repro.py
  ```
  预期输出：`repro/out/pymupdf_result.json`（已复制的实际结果见 `repro/results/`）。
- Docling：
  ```bash
  uv venv --python 3.12 /tmp/opencode/exp02/venvs/docling
  uv pip install --python /tmp/opencode/exp02/venvs/docling/bin/python --torch-backend cpu docling
  uv pip install --python /tmp/opencode/exp02/venvs/docling/bin/python onnxruntime
  /tmp/opencode/exp02/venvs/pymupdf/bin/python repro/pymupdf_repro.py
  /tmp/opencode/exp02/venvs/docling/bin/python repro/docling_repro.py \
    repro/out/synthetic_zh.pdf repro/results/docling_result.json
  ```
  （实际安装与运行结果见 REPRODUCTION；首次未指定 CPU 后端时因 tmpfs 7.7GB 被 CUDA 依赖占满失败；`onnxruntime` 需补装，否则 RapidOCR 阶段失败但 CLI 仍返回 0。）

## 4. 实际验证记录

日期：2026-12-20。

| 动作 | 结果 |
|---|---|
| 仓库/版本/许可核验 | 通过 `git ls-remote`、PyPI/npm registry、GitHub API、raw 文件、Hugging Face API 核验 10 个短清单候选及多个模型卡；来源 URL 与 commit 见 REPORT 第 9 节 |
| PyMuPDF 安装 | 成功：`pymupdf 2.3`（附 `pymupdf-layout 2.3`、`pymupdf4llm 2.3`），Python 3.12.16；导入输出路径已记录 |
| PyMuPDF 合成样例（默认环境） | 成功：2 页；第 1 页 144 字符、短语 bbox `[180.0, 144.0, 276.0, 158.4]`、3×3 表格文本正确；第 2 页图片页 0 字符；OCR 因缺 `chi_sim.traineddata` 失败；脚本总耗时 0.944s |
| PyMuPDF 中文 OCR 重试 | 下载 `tessdata_fast/chi_sim.traineddata` 2.4MB，设置 `TESSDATA_PREFIX` 后成功：114 字符，0.72s，但有空格式缓存噪声，未恢复表格结构 |
| Docling 首次安装 | **失败**：未指定 CPU 后端时拉入 PyTorch CUDA 依赖，安装到 `triton` 时 `/tmp`（7.7GB tmpfs）配额耗尽：`Disk quota exceeded (os error 122)`（日志 `/tmp/opencode/exp02/docling_install.log`） |
| Docling 安装（CPU 重试） | 成功：`--torch-backend cpu` 安装 `docling 2.159.1`、`torch 2.16.0+cpu`、`transformers 5.27.1`、`rapidocr 3.10.1`、`onnxruntime 1.32.0`；venv 约 1.6GB |
| Docling 首次转换 | 退出码 0 但仅部分转换：缺 `onnxruntime` 导致 OCR stage 失败，第 2 页无文本/表格；日志含 `only partially converted` 警告 |
| Docling 补装 onnxruntime 后重跑 | 成功：2 页（第 1 页文本层、第 2 页整页图片）均提取 5 个文本项与 1 个 9 单元格表格；中文/表格文本正确；provenance 为 `BOTTOMLEFT`、单元格 bbox 为 `TOPLEFT`；封装脚本耗时 11.654s，结果见 `repro/results/docling_result.json`；日志无 ERROR/WARNING |
| 未运行项 | MinerU、PaddleOCR、RAGFlow、LangGraph、PDF.js、react-pdf、rag-tender、tender-review-kit 均未安装/运行，仅在文档/矩阵中标注“未实测/仅文档核验” |

失败项均已在 REPRODUCTION 中保留真实错误信息和已尝试步骤，没有把失败或未运行写成“已验证”。

## 5. 数据与依赖来源

- 调研对象（URL、版本、commit、许可证）：见 [REPORT.md](REPORT.md) 第 9 节与 [PROJECT_CARDS.md](PROJECT_CARDS.md)。
- 主要依赖与原许可：
  - PyMuPDF 2.3（PyPI；AGPL-3.0 或商业许可）—— https://github.com/pymupdf/PyMuPDF ，tag `2.3` `09f4ff9e0666e071c71676780d444d9d0e55cbed`
  - Docling 2.159.1（PyPI；代码 MIT；模型各自许可）—— https://github.com/docling-project/docling ，tag `v2.159.1` `75bbd034f05c967a1b38e63995f78b447acf34e2`
  - `tessdata_fast/chi_sim.traineddata`（2.4MB；仅局部 OCR 复现测试，未提交，来自 https://github.com/tesseract-ocr/tessdata_fast ）
- 合成数据：`repro/pymupdf_repro.py` 自写生成，无外部真实数据。
- 未引入任何第三方代码到 TenderMind。

## 6. Mock 与真实边界

- **真实执行**：版本/许可/文档/源码核验（实际网络访问 + 源码阅读）；PyMuPDF 与 Docling 的最小安装/命令执行；PyMuPDF 文本/bbox/表格/OCR 结果来自真实运行（输入是全合成的 PDF）。
- **人工整理**：同类项目扫描、矩阵归类、优先级建议基于实际核验后的判断；模型卡许可来自 Hugging Face API/模型卡文本。
- **未验证/文档宣称**：PaddleOCR、MinerU、RAGFlow、LangGraph、PDF.js/react-pdf、rag-tender、tender-review-kit 的所有能力均标为文档/源码宣称；未做真实中文表格准确率对比、未跑基准、未验证 PDF.js 前端交互。
- **Mock**：本任务没有构建 Mock 服务或伪造运行结果；所有生成物均为本机脚本真实输出。

## 7. 已知问题与风险

1. **许可证风险**：PyMuPDF AGPL-3.0 对商业/分发有约束；MinerU 附加条款涉及在线服务署名与超大规模商业门槛，模型权重还可能 AGPL-3.0 或各自条款；Docling 代码 MIT 但个别模型 preset 为 modified OpenRAIL-M；PaddleOCR 模型权重本次未逐一核查。
2. **部署成本**：Docling 默认安装拉入大量 CUDA/PyTorch 依赖（本次在 7.7GB `/tmp` tmpfs 上因配额失败，CPU 后端重试后 venv 约 1.6GB、模型缓存约 1.7GB）；安装后还需补 `onnxruntime` 才能使用 RapidOCR，且部分阶段失败时 CLI 仍可能返回退出码 0；MinerU 4.x 需模型下载与更多依赖；RAGFlow 需多容器基础设施。
3. **未实测候选的准确性不能推定**：中文复杂表格、扫描件 OCR、跨页表、旋转页坐标、bbox 到前端叠加对齐均未在真实招标文件上验证。
4. **工具链数据差异**：页码有 0-based/1-based 差异；bbox 有页面坐标与 0-1000 归一化差异；Docling/PyMuPDF 的坐标原点与旋转变换需在接入前核实。
5. **同类项目成熟度**：`rag-tender` 等仓库提交频率、社区规模与验收状态不足以作为生产依赖；`tender-review-kit` 的 README 版本号与 tag 不一致；搜索出现的个别仓库无法核验。
6. **网络/环境限制**：GitHub API 出现过 SSL EOF 瞬时错误，已用重试/其他通道补齐；Docling 安装受 `/tmp` tmpfs 容量限制，改用 CPU 依赖后重试（结果见 REPRODUCTION）；Docling 的扫描页结果来自清晰的合成渲染图，不代表真实低质量扫描件准确率。

## 8. 集成建议

- **可供其他模块复用的文件**：
  - `REPORT.md` 第 4、5、6 节的选型矩阵与“页码/表格/扫描件/规则/部署”判断，可直接作为协调者评审材料和 EXP-03/EXP-04 的输入。
  - `PROJECT_CARDS.md` 的许可证与输出契约摘要（尤其 MinerU `page_idx` 0-based、bbox 0-1000；Docling provenance）可供共享证据 JSON 设计参考。
  - `repro/pymupdf_repro.py` 可作为 EXP-03 最小中文合成样例的起点（需替换为真实样本对比时不要复用其合成内容作为评测数据）。
- **Schema/接口建议**：坚持 README 5.1 的 `{document_id, page_number(1-based), source_text, bbox?}`；解析器适配层显式记录坐标原点/单位/归一化；扫描页 fail-closed，OCR 文本不得直接判为确定满足；规则引擎保持纯函数/可单测。
- **不兼容/注意点**：PyMuPDF AGPL 与潜在闭源分发不兼容；Docling `DoclingDocument` JSON 与共享契约不是一一对应，需要适配；MinerU `structured_content` 外层页索引为 0-based 且 bbox 归一化，不能直接存为共享 bbox；React-PDF 11 需要 React 19 且 pdfjs-dist worker 版本必须严格一致。

## 9. 需要协调者决定的问题

1. **PyMuPDF 许可路线**：是否接受 AGPL-3.0 用于当前/后续产品形态，或预算商业许可，或要求 EXP-03 优先测试宽松许可替代（如 Docling/文内其他库）？这会影响 MVP 解析底座选型。
2. **主解析器取舍**：在 EXP-03 实测结果出来前，是否保持“PyMuPDF 做基础文本/bbox/简单表格 + 可选 OCR”，还是允许 EXP-03 引入 Docling/MinerU/PaddleOCR 其中 1 个作为主解析器？建议限定只对比 1 个重模型方案，避免多套依赖并存。
3. **扫描件范围**：主演示样本是否必须覆盖中文扫描页/图片型 PDF？若是，需要明确接受 OCR 噪声与人工复核，并追加中文 OCR 语言包/引擎验证；若否，可先按 fail-closed 标记处理。
4. **同类项目利用方式**：是否允许后续任务参考 `rag-tender` 的数据模型/测试用例（仅借鉴，不复制代码）？本交付未复制其任何代码。
5. **模型许可合规要求**：若采用涉及模型权重的解析器，是否要求逐模型建立许可清单（尤其 MinerU 附加条款、Docling 的 OpenRAIL preset）？

## 10. Git 信息

- 基线 commit：`70f26b3`（`docs: add parallel exploration tasks`）
- 工作分支：`explore/open-source`（通过独立 worktree `/home/blue/code/TenderMind-open-source` 开发与提交，位于同一仓库下；工作结束后可清理 worktree，分支保留）
- 交付内容提交（包含全部交付文档、复现脚本与结果）：`7b92520d8b3c85b71f5a289e18b610901239800b`
- 最终分支 HEAD：本文件补记该 hash 后形成的最后一次提交（`git log -1 --format=%H explore/open-source`；交付回报中给出具体 hash）
- 提交前检查：`git diff --cached --check` 通过；`git status --short` 仅包含 `experiments/open_source/`；不 push、不 merge。本地忽略目录 `repro/out/` 已清理（脚本可重新生成），无其他有意保留的本地忽略文件。
