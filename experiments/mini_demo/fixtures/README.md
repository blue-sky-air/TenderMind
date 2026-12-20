# Mini Demo 合成 Fixture 说明

`demo-data.json` 是 EXP-05 唯一的演示数据源，**全部为人工编写的合成数据**，不是真实招标文件、企业材料或模型输出。

## 元信息

- `dataset.provider = "fixture"`
- `dataset.analysis_mode = "fixture_static"`
- `dataset.notice = "合成演示数据，未执行真实 AI 分析"`
- `schema_version = "0.1"`
- 页面直接 import 该 JSON，不经过 API，不调用模型、解析器或 OCR。

## 包含内容

- `project`：1 个虚构项目摘要。
- `documents`：9 份合成演示文件元数据（1 份招标文件 + 8 份企业材料），均有 `synthetic: true`。
- `requirements`：8 条要求，覆盖六类匹配状态：
  - `matched`：REQ-001、REQ-007
  - `missing`：REQ-003
  - `partially_matched`：REQ-006
  - `mismatch`：REQ-004（信息冲突）、REQ-005（负偏离）
  - `expired`：REQ-002
  - `pending_review`：REQ-008
- `tasks`：6 条后续待办，通过 `requirement_id` 关联要求；高风险要求均有对应待办。

## 证据字段契约

每条要求包含 `requirement_source`，以及 `evidence` 数组（缺失场景为空数组）。每条证据遵循探索阶段共享约定：

```json
{
  "document_id": "doc_demo_001",
  "page_number": 3,
  "printed_page_number": 2,
  "source_text": "3.1.2 资格要求：投标人须具备……"
}
```

- `page_number` 为从 1 开始的物理页码，要求必须落在对应文档 `pages` 范围内。
- `printed_page_number` 仅在招标文件原文中提供，用于对照，不替代物理页码。
- `source_text` 为人工编写的连续原文片段（合成 fixture，并非从真实 PDF 抽取）。
- 不包含 `bbox` 字段；本 fixture 不声称具备坐标定位或 PDF Viewer 能力。
- `missing` 场景的 `evidence` 为空，`matching_explanation` 明确说明“仅表示当前材料集未找到证据，不能推断企业实际不具备该资格”。

## 其他规则字段

- `matching_status`：六类状态之一，沿用共享约定。
- `risk_level`：`high` / `medium` / `low`。
- `issue_type` / `issue_label`：场景标签，如 `information_conflict`（信息冲突）、`negative_deviation`（负偏离）、`expired_certificate`（证书已过期）。
- `rules[]`：静态规则结果，`result` 取 `pass` / `fail` / `not_found` / `undetermined` / `info`。
- `initial_review_status`：`confirmed` / `unreviewed` / `needs_followup`；运行时人工复核操作只修改前端本地状态，不写回本文件。

修改 fixture 后请运行 `npm test`，`tests/fixture.test.ts` 会校验 ID 唯一性、状态覆盖、证据页码与缺失语义。
