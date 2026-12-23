# P1-01 文档解析评估报告（本地 pdfplumber 与 MinerU 离线夹具）

- 日期：2026-12-20
- 分支：`phase1/parsing`（基线 `a5a2a03`，含 P1-00 共享契约）
- 数据集：`tender_001`（`data/seed/tenders/raw/henan_ai_support_platform_tender_2025.pdf`，73 页，SHA-256 `7e16b513...f43b7`）与 `data/seed/annotations/tender_001/requirements.json`（25 条人工标注要求）
- 正式解析实现：`backend/app/services/parsing/`、`backend/app/providers/mineru/`
- 机器可读结果：`evaluation/parsing/local_tender_001_results.json`

## 1. 结论摘要

1. **本地通道真实运行通过**：使用 `pdfplumber 0.11.11` 对 `tender_001` 实际解析 73 页、1062 个 block（1022 文本行级 block + 40 表格 block，表格分布在 32 页），全部 block 均带合法 `top_left + normalized_1000` bbox。未调用 MinerU 或 LLM；文档 `external_processing_allowed=false`、`external_processing_used=false`。
2. **25 条 Ground Truth 原文回查全部通过**：25/25 在对应物理页 `page.text` 连续匹配；25/25 找到连续 block 区间；25/25 构造 `EvidenceRef` 后通过 P1-00 `verify_evidence_ref` 契约校验（`unverified_requirement_ids=[]`）。
3. **表格 warning 保留且未被误报为失败**：`tender_001` 有 **18 页**出现表格结构 warning，共 **19 条 `missing_cells`（severity=`info`）**。这是 pdfplumber 将空单元格返回为 `None` 的结构不确定性提示，**不是 18 个解析错误**，也未隐藏：全部保留在页面、表格 block 和文档汇总 warning 中，供下游自动结论转人工复核。共 40 个表格，其余表格无 warning。
4. **稳定 block ID**：同一文档重复解析两次，1062 个 block ID 完全一致（`stable_block_ids=true`）。
5. **真实 MinerU 远程对照已完成**（2026-12-21，显式授权后）：`tender_001` 73 页经真实 MinerU v4 API（`mineru-pipeline-3.4.4`）解析成功，616 blocks / 42 表格 / 全部 bbox 合法，耗时约 64 秒；25 条 Ground Truth 中 23 条原文与连续 block 回查通过，剩余 2 条为 OCR 字符/空白标点差异（`ISO9001`→`IS09001`、`*.hntf 格式）,`→`*.hntf格式），`），未静默补写原文。

## 2. 自动化测试（默认不访问真实网络）

运行命令：

```bash
cd backend
/home/blue/anaconda3/envs/tendermind/bin/python -m pytest tests/parsing -q
```

实际结果：`39 passed`（全部 parsing 测试；连同 P1-00 契约测试共 `57 passed`）。

覆盖内容：

- **pdfplumber 合成样本回归**（`backend/tests/parsing/fixtures/` 中两个合成 PDF，复用 EXP-03 合成样本）：
  - 3 页物理页码 `[1,2,3]`、行级 block、中文文本、4×4 表格行列与精确归一化 bbox；
  - 扫描模拟页（`page_no_text_layer`）与空白页（`page_blank`）均 `needs_ocr=true` 且 warning 保留，正常页不误报；
  - 表格 `missing_cells`/`irregular_table_rows`/`empty_table` warning 保留到 block/page/document 元数据并带 `block_id`；
  - 重复解析稳定 block ID；损坏/缺失 PDF 显式失败；bbox 归一化与非法 bbox 返回 `null`。
- **MinerU 响应 fixture 离线测试**（`backend/tests/parsing/fixtures/mineru/*.json`，按 MinerU v4 公开 HTTP 批处理流程与 middle JSON 结构人工编写）：
  - 提交批次 → PUT 上传 → 轮询 pending/done → 下载 ZIP → 读取 `middle_json.json`；
  - 0-based `page_idx` 转 1-based `page_number`、规范化 bbox 与 point bbox 转换、HTML 表格转行、表格/页面 warning、原始 ZIP/middle JSON/task 元数据落盘；
  - 缺页（`page_idx=[0,2]`）、页数不匹配、缺少 `blocks`、重复/非法页码、ZIP 无 middle JSON、空页均失败关闭；
  - API 业务错误码、HTTP 5xx 有限重试（`max_retries+1` 次）、超时有限重试、轮询超时、任务 failed 状态；错误信息不泄露 API Key；
  - 未授权文档（`public_real`/`synthetic`/`user_upload`，以及通过服务路由的扫描页/强制远程文档）在 HTTP transport 层断言调用次数为 **0**；未授权文本型文档本地解析成功且 transport 调用次数为 0。
- 特别说明：未授权测试通过注入 `httpx.MockTransport` / `TransportSpy(httpx.BaseTransport)` 记录真实 `httpx.Client` transport 调用，断言请求列表为空/调用计数为 0，而不是仅断言某个业务函数未被调用。

## 3. `tender_001` 本地通道实际结果

运行命令（原始 PDF 默认路径为 `data/seed/tenders/raw/henan_ai_support_platform_tender_2025.pdf`；若本地 PDF 被清理，可按 `data/seed/README.md` 重新下载后使用 `--pdf` 指定路径）：

```bash
cd /home/blue/code/TenderMind
PYTHONPATH=backend /home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/parsing/evaluate_local_tender_001.py
```

实际结果（详见 `local_tender_001_results.json`）：

| 指标 | 结果 |
|---|---|
| 页数 | 73 |
| block 数 | 1062（text=1022，table=40） |
| 合法 normalized bbox block 数 | 1062 / 1062 |
| 有表格页数 / 表格数 | 32 页 / 40 个表格 |
| `needs_ocr=true` 页 | 0 |
| Ground Truth 页文本匹配 | 25 / 25 |
| Ground Truth 连续 block 区间匹配 | 25 / 25 |
| 通过 `verify_evidence_ref` 契约校验 | 25 / 25 |
| 重复解析稳定 block ID | true（1062/1062） |
| 页面 warning | `missing_cells` 19 条（severity=`info`），分布在 18 页 |
| 文档 warning | `table_warnings_present` |
| Provider / 模式 | `pdfplumber` / `local` |
| 外部处理使用 | false（未授权、无网络调用） |
| 本次解析耗时 | 1973 ms（单机、仅供复现记录，不据此推断性能） |

完整 parsed JSON 只写入被 `.gitignore` 忽略的 `data/tmp/evaluation/tender_001.parsed.json`，未入库；入库结果只包含汇总、19 条 warning 页码/计数与 25 条要求回查的页码/block_ids/布尔结果，不包含真实文档全文。

表格 warning 说明：`missing_cells` 是 `info` 级别，表示表格中存在返回 `None` 的单元格（按契约存为空字符串以放入 `list[list[str]]`），无法仅凭此判断单元格本身为空还是结构提取不确定；因此不把它计为解析失败。下游若基于带该 warning 的表格 block 生成自动结论，应转人工复核。

## 4. 真实 MinerU 对照（2026-12-21 已执行）

### 4.1 真实调用与兼容性修复

环境通过 `.env` 配置了独立 MinerU API 凭据（`MINERU_API_URL=https://mineru.net/api/v4`），协调者在验收会话中显式授权对公开招标文件 `tender_001` 执行远程对照。未传 `--allow-external` 时脚本退出码 2 且不发起网络调用，已实测。

真实调用发现并修复了两处与托管 MinerU v4 现网行为的差异：

1. **上传预签名 URL 不能带 `Content-Type`**：此前 PUT 带 `Content-Type: application/pdf` 会触发 OSS `SignatureDoesNotMatch`（HTTP 403）；已改为裸 PUT（不带 Authorization/Content-Type），真实上传成功，并增加测试断言。
2. **托管返回 ZIP 结构已更新**：真实 MinerU v4 现网返回 `layout.json`、`*_content_list.json`、`*_content_list_v2.json`、`*_model.json`、`full.md` 等（MinerU 3.4.4 pipeline），而非旧 fixture 的 `middle_json.json`。适配器现同时兼容旧 `middle_json.json` 与真实 `layout.json` 结构；优先使用 `preproc_blocks` 以避免整页表格的 `para_blocks` 删除行导致内容丢失，并将真实表格 HTML 转为 `ParsedTable.rows`、把嵌套 image/footnote 文本纳入 block。原始 ZIP 在解包前即落盘到忽略目录。

### 4.2 实际结果

运行命令：

```bash
PYTHONPATH=backend /home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/parsing/evaluate_real_mineru.py --allow-external
```

机器可读结果：`evaluation/parsing/real_tender_001_results.json`；原始完整输出仅保存在忽略目录 `data/tmp/evaluation/tender_001.mineru.parsed.json` 与 `data/tmp/mineru/tender_001/`，不入库。

| 指标 | 真实 MinerU 结果 |
|---|---|
| Provider / 版本 / 模式 | `mineru` / `mineru-pipeline-3.4.4` / `remote` |
| 外部处理使用 | true（已显式授权） |
| 页数 | 73（与本地一致） |
| block 数 | 616（text=458，heading=113，table=42，other=3） |
| 合法 normalized bbox | 616 / 616 |
| 表格数 / 有表格页数 | 42 / 34 页 |
| 表格结构 warning | 28 条 / 19 页：`irregular_table_rows` 12 条（warning）、`missing_cells` 16 条（info）；不隐藏，也不误算为解析错误 |
| `needs_ocr=true` 页 | 0 |
| Ground Truth 原文匹配 | 23 / 25 |
| Ground Truth 连续 block 区间匹配 | 23 / 25 |
| 通过 `verify_evidence_ref` 契约校验 | 23 / 25 |
| 外部调用总耗时（含上传、轮询、下载） | 63,792 ms |

未通过的 2 条均为 OCR/空白字符差异，非静默改写：

- `tender_001_r18`（p64）：Ground Truth 为 `ISO9001`，MinerU 实际输出 `IS09001`（字母 O/数字 0 识别差异）。
- `tender_001_r21`（p8）：Ground Truth 为 `*.hntf 格式）,`，MinerU 输出 `*.hntf格式），`（空格与半角/全角逗号差异）。

### 4.3 边界与说明

- MinerU 的真实价值在于表格页面：修复 `preproc_blocks` 选择后，页面 7/8/9/10/53/54 等表格内容均恢复可检索，真实输出 42 个表格覆盖 34 页；本地 pdfplumber 识别 40 个表格覆盖 32 页，二者表格切分并不完全相同，属于正常解析器差异。
- 真实 MinerU 不提供统一的结构 warning 字段；当前 `irregular_table_rows` / `missing_cells` 由适配器依据 HTML 行列结构确定性检测，语义与本地 pdfplumber warning 保持一致，均提示下游人工复核而非直接判失败。
- 真实 MinerU 的 OCR 文本不保证与 pdfplumber 文本层逐字符一致，因此基于 `source_text` 连续子串的 `EvidenceRef` 会拒绝上述 2 条 Ground Truth 引用；这是契约“失败关闭”的预期行为，不会伪造回查成功。

## 5. 已知限制

- 本地解析沿用 EXP-03 的行级 block 策略，不虚构段落合并；`printed_page_number` 仍为 `null`。
- 表格 `missing_cells` 只在底层返回 `None`/空单元格时提示（本地 `tender_001` 为 19 条/18 页；真实 MinerU 适配器检测 16 条/19 页警告页）；复杂合并单元格、跨页表格的语义结构仍需人工复核。
- MinerU HTTP 客户端与适配器已对真实 v4 托管服务验证（`/file-urls/batch` → 裸 PUT → `/extract-results/batch/{batch_id}` → ZIP `layout.json`/`*_content_list.json`，MinerU 3.4.4 pipeline）；同时保留旧 `middle_json.json` fixture 兼容。托管服务未来若再次改变 ZIP/JSON 结构，仍需适配。
- 未实现 DOCX/XLSX、OCR 本地引擎、复杂版面重排；扫描页仅标记并路由/失败关闭。

## 6. P1 任务 B 补充：解析质量离线诊断（2026-12-23）

在不修改生产 parser 与 `backend/app/schemas/` 的前提下，新增离线诊断脚本：

- 脚本：`evaluation/parsing/diagnose_parsing_quality.py`
- 分切片报告：`evaluation/parsing/DIAGNOSTICS_REPORT.md`
- 机器可读结果：`evaluation/parsing/parsing_quality_diagnostics.json`
- 复现命令：

```bash
PYTHONPATH=backend backend/.venv/bin/python \
  evaluation/parsing/diagnose_parsing_quality.py
```

诊断范围与主要观察（详见 `DIAGNOSTICS_REPORT.md`，本节仅摘要）：

1. **样本切片**：2 个本地合成夹具（干净文本/4×4表格、扫描模拟/空白/正常页）+ `tender_001` 本地 pdfplumber（73 页/1062 blocks/40 表格）+ 真实 MinerU（73 页/616 blocks/42 表格）；逐页特征、warning 和异常样本均在诊断 JSON 中列出，并与 committed 汇总结果交叉核对一致。
2. **已由 GT/契约验证**：本地通道 25/25 条 GT 引文通过 page_text + 连续 block + `verify_evidence_ref` 契约；真实 MinerU 23/25，通过条目与既有基线一致，失败 2 条（`tender_001_r18` p64、`tender_001_r21` p8）仍是字符混淆 `O/0` 与空白/全半角标点差异，失败原因分类仅为启发式排查。GT 只覆盖 11/73 页的引文片段，不是整页或 OCR 准确率。
3. **空白页/疑似扫描页**：合成夹具第 1 页（无文本层+图像覆盖约 100%，未执行 OCR）触发 `page_no_text_layer`，第 2 页（无文本无图像）触发 `page_blank`；`tender_001` 两通道均无空白页、无 `needs_ocr` 页。当前 seed 仍没有真实扫描样本。
4. **表格 warning**：本地 18 页 / 19 条（全部 `missing_cells` info）；真实 MinerU 19 页 / 28 条（12 条 `irregular_table_rows` warning + 16 条 `missing_cells` info）；均保留为结构复核提示，不等同于解析错误。额外以启发式列出本地 p29/p38/p39/p71 高空单元格比例但无 warning 的页面，需表格 GT 复核。
5. **文本量/混合页启发式信号**：`tender_001` 本地低文本页 [19,28,38,41,70]，MinerU [19,28,41,70]；p27/p28 含图像但仍有文本层（混合图文启发式，未触发当前路由）；跨通道文本量相对差超阈值的页 [2,21,22,29,38]，表块数量差异页 [50,51]。这些均未经 GT 验证。
6. **不能外推与后续补样**：不从单份 `tender_001` 推导总体 OCR 准确率；下一步优先补真实低质量扫描件、混合文本/OCR 页面、复杂/跨页表格及对应页级/单元格 GT，另补正常空白/模板页、乱码文本层样本与双人复核 GT。具体清单见 `DIAGNOSTICS_REPORT.md` 第 10 节和诊断 JSON 的 `next_sample_requirements`。
