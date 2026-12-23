# P1 任务 C 设计说明：解析质量信号与 OCR 路由

- 状态：设计提案，先不改造生产路由、不修改 `backend/app/schemas/` 与共享 `ParsedDocument` 契约
- 依据：`evaluation/parsing/DIAGNOSTICS_REPORT.md`（P1 任务 B）与当前 `backend/app/services/parsing/service.py`、`backend/app/providers/mineru/`
- 目标：明确哪些解析质量信号先进入内部应用、哪些触发人工复核、哪些展示给前端需要改 API/Schema，以及页级 OCR 的准入条件与影响面

## 1. 任务 B 证据给出的设计边界

1. 当前真实样本只有 `tender_001` 一份，GT 是 25 条引文、覆盖 11/73 页，不能据此校准总体阈值或推导 OCR 准确率。
2. 已由 GT/契约验证的只有引文回查能力：本地 25/25、MinerU 23/25；失败是字符混淆与空白/全半角标点差异。
3. 空白/扫描检测目前只有合成夹具覆盖：`page_no_text_layer`、`page_blank` 能稳定标记合成页；没有真实扫描件，也没有执行 OCR。
4. 表格 `missing_cells` / `irregular_table_rows` 是结构复核提示，不是已确认错误；没有单元格/行列 GT。
5. `low_text_page`、`mixed_text_and_image`、高空单元格比例、跨通道文本差异都只是启发式信号；例如 `tender_001` p27/p28 有图像但仍有文本层，p19/p38/p41/p70 是模板/章节页，不能直接当成解析失败。

**结论：先以“内部诊断 + 现有 warning 传播 + 明确人工复核”为主，不把启发式阈值直接变成自动 OCR 或自动失败规则。**

## 2. 信号分层与准入建议

### 2.1 可先进入应用（不改变共享解析契约）

| 信号 | 来源 | 建议用途 | 说明 |
|---|---|---|---|
| `needs_ocr` / `page_no_text_layer` / `page_blank` | 现有 `ParsedPage` / `WarningItem` | 路由判断与人工复核入口 | 可重复的契约输出；仅凭它不能判断真实扫描质量，但可作为失败关闭依据 |
| `page_text_extraction_failed`、`text_line_extraction_failed`、`page_geometry_invalid` | 现有 parser warning | 高优先级复核/失败信号 | 直接表示文本或坐标抽取异常 |
| `table_warning_*`、`missing_cells`、`irregular_table_rows`、`empty_table`、`table_bbox_unusable`、`remote_table_unstructured` | 现有 page/block/table warning | 引用解释、复核提示 | 继续沿现有 `extraction_warnings` / `quality_flags` 传播；不把 warning 数量等同错误数 |
| `bbox_unusable`、`line_bbox_unavailable` | 现有 parser warning | 引用定位降级提示 | 无可靠 bbox 时前端显示原文定位，不伪造坐标 |
| 文档/页 `provider`、`mode`、`external_processing_used`、`duration_ms` | 现有 `ParseMetadata` | 审计与运行观测 | 仅单 provider 文档语义完整；混合页级路由会丢失逐页归因，见第 4 节 |
| 解析后的字符数、block/表格统计、warning 汇总 | 内部计算 | 内部观测、离线评测、运营排查 | 不改变 `ParsedDocument`；先写内部诊断结果 |

### 2.2 只作为内部诊断/评测，暂不驱动生产路由或自动失败

- `text_chars` / `non_whitespace_chars` 与 `low_text_page`（例如任务 B 的 80 字阈值）
- `image_count` / `image_coverage_ratio`、`high_image_coverage`、`mixed_text_and_image`
- `high_empty_table_cell_ratio`（无 `missing_cells` warning 时的空单元格比例）
- 替换字符/控制字符比例、重复页眉页脚/水印统计等未来启发式
- 跨通道文本量/表块差异、GT 失败原因分类、离线评测指标

这些信号适合作为内部诊断字段和人工复核排序依据；等真实低质量扫描、混合页和表格样本 + 人工 GT 校准阈值后，再考虑升格为路由或自动复核规则。

### 2.3 现有复核建议

| 情况 | 建议行为 |
|---|---|
| 未授权外发文档含 `page_no_text_layer` 页 | 失败关闭，标记 `requires_manual_review`，不得调用 MinerU 或任何新服务 |
| 已授权文档仅有 `page_blank` 页 | 不调用远程 OCR；标记该页为空白/人工复核，不阻断可正常本地解析的其他页（具体是否允许部分成功需产品确认） |
| 页面/文本抽取 error、几何异常、严重 bbox 问题 | 涉及该页的结论转人工复核 |
| 结论引用了表格 warning 页/表格 block | 保持现有 warning → `quality_flags` / `extraction_warnings` 传播；结论明确提示核对表格结构 |
| `low_text_page`、`mixed_text_and_image`、高空单元格比例 | 仅内部诊断或轻量复核提示，不自动阻断；避免把正常模板页/章节页误报为错误 |
| MinerU 与本地在 GT 引文回查上不一致 | 该引用/要求进入复核；不把单次差异当作总体 OCR 结论 |

## 3. 接口方案（内部接口优先，不动共享契约）

先新增独立内部模块（例如 `backend/app/services/parsing/diagnostics.py`）承载诊断结果；`DocumentParserPort.parse(request) -> ParsedDocument` 保持不变。后续可在 service/worker 内部使用 `parse_with_diagnostics()`，旧 `parse()` 继续返回 `parsed` 兼容调用方。

```python
# 设计草案：内部诊断模型，不放进 backend/app/schemas/
class QualitySignal(BaseModel):
    code: str                         # 例如 low_text_page / table_structure_warning
    evidence_tier: Literal["contract", "parser_reported", "heuristic"]
    severity: Literal["info", "warning", "error"]
    page_number: int
    block_ids: list[str] = []
    details: dict[str, Any] = {}

class PageQualityMetrics(BaseModel):
    page_number: int
    text_chars: int
    non_whitespace_chars: int
    image_count: int | None
    image_coverage_ratio: float | None
    block_count: int
    table_block_count: int
    needs_ocr: bool
    warning_codes: list[str]
    signals: list[QualitySignal] = []

class PageRouteDecision(BaseModel):
    page_number: int
    action: Literal["local", "remote_mineru", "manual_review"]
    reason_codes: list[str]             # 例如 page_no_text_layer / external_denied
    external_processing_required: bool
    provider: str | None = None         # 仅诊断/审计，不替代 ParsedPage

class PageProviderAttribution(BaseModel):
    page_number: int
    provider: str
    version: str
    mode: Literal["local", "remote"]
    external_processing_used: bool
    raw_output_path: str | None = None

class ParsingDiagnostics(BaseModel):
    schema_version: str
    document_id: str
    parser_version: str
    pages: list[PageQualityMetrics]
    route_decisions: list[PageRouteDecision]
    page_providers: list[PageProviderAttribution]  # page/provider/version/mode/external/raw_path
    summary: dict[str, Any]

class ParsingRunResult(BaseModel):
    parsed: ParsedDocument                # 仍是现有冻结契约
    diagnostics: ParsingDiagnostics       # 单独持久化/返回，避免污染共享契约
```

路由接口保持无副作用、先规划后执行：

```python
class ParsingRouter(Protocol):
    def plan(
        self,
        request: ParseDocumentInput,
        page_assessments: Sequence[PageQualityMetrics],
    ) -> ParsingPlan: ...

class ParsingPlan(BaseModel):
    pages: list[PageRouteDecision]
    document_external_processing_required: bool
    fallback_reason: str | None = None
```

### 3.1 持久化与 API 边界

展示层级矩阵：

| 信息 | 可先内部诊断 | 现有契约可间接展示 | 需要新增 API/Schema 才能直接展示给前端 |
|---|---|---|---|
| 页/块 warning、表格 warning | 是 | 是：`extraction_warnings`、`quality_flags` 已有前端展示 | 若需按文档/页汇总，需诊断 API |
| `needs_ocr`、`page_blank`、`page_no_text_layer` | 是 | 仅能通过分析结论/复核状态间接体现 | 是：当前文档列表 API 不返回页 warning |
| 页字符数、图像覆盖率、低文本/混合图文、空单元格比例 | 是（首选） | 否 | 未来诊断 API；不建议塞进 `ParsedDocument` |
| 逐页 provider/mode/external/raw path、路由原因 | 是（侧车） | 否 | 诊断 API；若要求进入主契约需改共享 `ParsedPage`/`ParseMetadata` |
| MinerU/LLM/新服务外发许可与调用审计 | 是 | 现有 `ParseMetadata.external_processing_used` 仅文档级 | 逐页外发清单需诊断 API |

- **不改共享 `ParsedDocument`**：诊断结果可以作为单独 JSON（如 `documents.parsing_diagnostics` 新列/旁路文件）保存；这需要数据库迁移但不需要改共享解析契约。
- **需要新增 API 才能展示给前端**：目前 `GET /projects/{id}/documents` 只返回 `Document` 元数据，不返回 `ParsedDocument` 或页 warning；建议先新增只读接口：
  `GET /api/v1/projects/{project_id}/documents/{document_id}/parsing-diagnostics` → `ParsingDiagnostics`（新 API DTO 放在 `schemas/api.py` 或独立诊断模块）。
- **现有契约已足够、无需改 Schema 的展示路径**：
  - 表格/block warning 已通过 `Requirement.extraction_warnings`、`EvidenceRef.quality_flags` 传到前端现有组件（`EvidenceDrawer` / `EvidenceSourceCard`）；
  - 解析失败/未授权 OCR 可继续使用现有 `ParseStatus.requires_manual_review`；但若要展示“哪些页、什么原因”，仍需新增诊断 API/错误详情。
- **必须改共享 Schema 才能做的事（暂缓）**：
  - 在 `ParsedPage` 上直接展示逐页 provider/mode/external_processing_used、页质量指标或路由原因；
  - 在 `ParseMetadata` 上表达混合 provider（当前只有单份 `provider`/`version`/`mode`/`raw_output_path`；`mode` 只有 local/remote）。
  - 由于所有共享模型 `extra="forbid"`，这些改动需协调者统一更新 Pydantic、JSON Schema、示例与契约测试；本任务不建议直接改。

## 4. 页级 OCR 的影响面与可行性边界

### 4.1 当前整份路由行为

`DocumentParsingService.parse` 先本地解析；发现任意 `page_no_text_layer` 后整份文档调用 MinerU（一次提交整份 PDF）。影响：

- 成本/隐私：即使只有 1 页疑似扫描，也会外发整份 PDF 的全部页面；
- 元数据简单：单次 `ParsedDocument` 的 provider/mode/raw path 语义一致；
- 无跨 provider 合并问题，但无法节省纯文本页的远程成本。

### 4.2 页级/页子集路由的关键约束

| 影响面 | 必须保证 | 风险/待验证 |
|---|---|---|
| 页码 | MinerU `page_idx` 0-based 只能映射到原 PDF 的 1-based 物理页码；最终 `pages` 仍连续 1..N | 当前 `convert_mineru_payload` 强制 `page_idx == 0..n-1`，子集响应复用前需要显式 `page_number_map`；不能把子集第 0 页误写成物理第 1 页 |
| bbox | 仍为原页 `top_left + normalized_1000`；无可靠坐标保持 `null` | 子集页尺寸需与原页一致；不要在不同页间平移/缩放 bbox |
| block ID | 保持 `block_{original_page:04d}_{index:04d}`，页内序号连续、全文档唯一 | 合并时不能用子集序号重编号，也不能改变本地页原 block ID；跨页表格拆在不同 provider 时需复核标记 |
| 证据回查 | `verify_evidence_ref` 按 `page_number + 连续 block_ids + source_text` 校验；必须对混合结果回归 GT 引文 | 混合页不能有重复/缺失 block；跨页证据本来就要求单页引用，需确认表格续表不被误合并 |
| MinerU 请求成本/延迟 | 优先考虑把疑似页合并为一个子集 PDF 一次提交；记录每请求页数/耗时/失败重试 | 当前 client 一次请求绑定单个文件，子集 PDF 生成/上传/轮询及 MinerU 是否按页计费需实测；不要用每页一次请求造成额外固定开销 |
| 解析元数据/审计 | 文档级 `external_processing_used=true` 只要有任意外发页；逐页 provider/raw path/外部使用放诊断侧车 | 当前 `ParseMetadata` 无法表达混合 provider；若暂不改契约，只能保留整份路由或接受文档级聚合语义 |
| 外发许可 | 任何远程页仍先调用现有 `ensure_external_processing_allowed(document, target="mineru")`；未授权不得生成/上传子集 | 未来本地 OCR、embedding、reranker 等新增服务必须有独立 `target` 与许可闸门，不能复用 MinerU/LLM 许可或配置 API Key 自动放行 |

### 4.3 建议的推进顺序

1. **现在（P1 设计/观测）**：保持 `service.py` 整份路由不变；仅在内部计算 `PageQualityMetrics`/`ParsingDiagnostics`，继续使用现有 warning 传播；补权限、页码、bbox、block ID、证据回查回归测试。
2. **条件性试点（任务 B 样本补齐后）**：仅在真实低质量扫描、混合文本/OCR 和表格样本 + GT 显示页级路由有净收益时，增加配置开关试验页子集 MinerU；先验证 MinerU API 的子集页码映射、响应结构、成本和失败回退。
3. **再决定默认切换**：满足以下条件才考虑默认页级路由：
   - 未授权文档零网络调用测试通过；
   - 混合合并结果通过页码连续、bbox 合法、block ID 稳定、GT 引文回查与跨项目隔离回归；
   - 单文档请求数/延迟/费用不高于现整份路由的可接受预算；
   - 产品确认“部分页本地 + 部分页远程/人工复核”的 `ParsedDocument` 元数据语义，或批准诊断侧车 API。

## 5. 本任务不做的改动

- 不修改 `backend/app/schemas/`、`backend/app/ports.py`、`backend/app/services/parsing/service.py`、MinerU provider/adapter；
- 不把任务 B 的启发式阈值写入生产路由或自动失败逻辑；
- 不引入新的 OCR/embedding/reranker 服务，也不改变现有 MinerU/LLM 外发许可字段。
