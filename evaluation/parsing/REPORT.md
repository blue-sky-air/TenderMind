# P1-01 文档解析评估报告（本地 pdfplumber 与 MinerU 离线夹具）

- 日期：2026-12-20
- 分支：`phase1/parsing`（基线 `a5a2a03`，含 P1-00 共享契约）
- 数据集：`tender_001`（`data/seed/raw/henan_ai_support_platform_tender_2025.pdf`，73 页，SHA-256 `7e16b513...f43b7`）与 `data/seed/requirements_ground_truth.json`（25 条人工标注要求）
- 正式解析实现：`backend/app/services/parsing/`、`backend/app/providers/mineru/`
- 机器可读结果：`evaluation/parsing/local_tender_001_results.json`

## 1. 结论摘要

1. **本地通道真实运行通过**：使用 `pdfplumber 0.11.11` 对 `tender_001` 实际解析 73 页、1062 个 block（1022 文本行级 block + 40 表格 block，表格分布在 32 页），全部 block 均带合法 `top_left + normalized_1000` bbox。未调用 MinerU 或 LLM；文档 `external_processing_allowed=false`、`external_processing_used=false`。
2. **25 条 Ground Truth 原文回查全部通过**：25/25 在对应物理页 `page.text` 连续匹配；25/25 找到连续 block 区间；25/25 构造 `EvidenceRef` 后通过 P1-00 `verify_evidence_ref` 契约校验（`unverified_requirement_ids=[]`）。
3. **表格 warning 保留且未被误报为失败**：`tender_001` 有 **18 页**出现表格结构 warning，共 **19 条 `missing_cells`（severity=`info`）**。这是 pdfplumber 将空单元格返回为 `None` 的结构不确定性提示，**不是 18 个解析错误**，也未隐藏：全部保留在页面、表格 block 和文档汇总 warning 中，供下游自动结论转人工复核。共 40 个表格，其余表格无 warning。
4. **稳定 block ID**：同一文档重复解析两次，1062 个 block ID 完全一致（`stable_block_ids=true`）。
5. **MinerU 远程通道只完成了人工编写响应 fixture 的离线验证，真实 MinerU 服务对照未执行/未验证**（原因见第 4 节）。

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

运行命令（本 worktree 中原始 PDF 被 `data/seed/.gitignore` 排除，因此显式指向主工作区本地原始文件；在存在该 PDF 的环境中可省略 `--pdf` 使用默认路径）：

```bash
cd /home/blue/code/TenderMind-document-parsing
PYTHONPATH=backend /home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/parsing/evaluate_local_tender_001.py \
  --pdf /home/blue/code/TenderMind/data/seed/raw/henan_ai_support_platform_tender_2025.pdf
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

## 4. 真实 MinerU 对照（未验证）

**状态：未验证 / 未执行。** 原因：

1. 当前环境未配置 `MINERU_API_URL` / `MINERU_API_KEY`（`Settings.mineru_configured=false`），本任务不添加真实密钥；
2. `tender_001` 为 `public_real`，其 `external_processing_allowed` 默认 `false`，平台页面再分发/外发许可待协调者确认，不能自行改为 `true` 上传；
3. 因此未对选定页面执行真实 MinerU 远程对照，未产生真实远程文本回查、表格结构、页数、耗时或失败数据。

本报告中的 MinerU 数据全部来自**人工编写的公开文档结构响应 fixture**（`backend/tests/parsing/fixtures/mineru/`）与离线 transport 测试，不代表真实 MinerU 服务的识别准确率或可用性。待协调者配置并显式授权后，才可对同一批选页运行真实对照并补充记录；在此之前不得宣称真实 MinerU 通道已验收。

## 5. 已知限制

- 本地解析沿用 EXP-03 的行级 block 策略，不虚构段落合并；`printed_page_number` 仍为 `null`。
- 表格 `missing_cells` 只在底层返回 `None` 时提示（`tender_001` 为 19 条/18 页）；复杂合并单元格、跨页表格的语义结构仍需人工复核。
- MinerU HTTP 客户端按 v4 公开批处理流程（`/file-urls/batch` → PUT → `/extract-results/batch/{batch_id}` → ZIP `middle_json.json`）实现；真实服务版本/字段差异未在真实网络验证，属于已知兼容风险。
- 未实现 DOCX/XLSX、OCR 本地引擎、复杂版面重排；扫描页仅标记并路由/失败关闭。
