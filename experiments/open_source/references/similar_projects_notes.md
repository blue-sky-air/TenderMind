# 同类项目核验笔记（2026-12-20）

## HunterLzap/rag-tender

- URL: https://github.com/HunterLzap/rag-tender
- 核验：GitHub API 显示 MIT、约 85 stars、pushed_at 2026-10-22；HEAD `b5e0f8e447bc07c521531a30b426fa790ca290f8`（2026-10-22T19:16:59+08:00）；`git ls-remote --tags` 无 tag。
- 许可证：根目录 `LICENSE` 为 MIT（Copyright (c) 2026 RAG-Tender Assistant contributors）。
- 技术栈（`backend/pyproject.toml`）：Python `>=3.13`，FastAPI、SQLAlchemy async、Alembic、SQLite (aiosqlite)、pdfplumber、pypdfium2、pypdf、python-docx、openpyxl、opencv-python-headless、pydantic。
- 前端（`frontend/package.json`）：React 18、MUI 5、TanStack Query、Vite。
- 已读到的相关设计：
  - `backend/app/services/parser.py`：PDF 用 pdfplumber 提取行/词级 `word_spans`，表格用 `find_tables()` 并保存单元格 bbox/rowspan/colspan 与 `native_locator`；扫描页表格另有 `scan_tables.py` 离线定位。
  - `backend/app/services/suggestions.py`、`retrieval.py`：`SourceSpan` 关联 document/page/revision，保存 `bbox_json`，证据/建议/检索分块均回指来源。
  - `PROJECT_STATE.md`：要求模型返回 `block_id + quote` 并回查原文；按页小批提取；数值/日期/单位由规则核验；硬性要求缺证据默认 `needs_review`；开发阶段真实模型调用关闭；明确写明“真实服务的接口兼容性、提取准确率及扫描页转写质量尚未进行最终验收”。
  - `backend/tests/test_rules.py`：5 个规则测试（证书有效期按截止日、缺失数字不能判 pass、composite any 条件、强制要求无证据进入 pending review、货币单位换算）。
  - 全仓 `backend/tests` 共 71 个 `def test_`（仅静态计数，本任务未运行）。
- 结论：最接近 TenderMind 工作流的参考实现；不整体搬用，借鉴其证据数据结构、引用回查与保守状态设计。

## matongAI-lab/tender-review-kit

- URL: https://github.com/matongAI-lab/tender-review-kit
- 核验：GitHub API 显示 MIT、约 59 stars、pushed_at 2026-09-30；HEAD `360119b5f1e7016f2a7f9acc5e719f35b408a209`；可见 tag 最高 `v0.1.6`，但 README 当前版本自称 Community Edition `v0.1.10`（版本号与 tag 不一致，说明维护流程较早期）。
- README 明确说明：这不是独立软件，而是给 AI agent 用的 skill（技能包）；必须配一个能操作本地文件的 AI agent；当前状态 WIP；MIT 可自由使用/修改/商用。
- 设计：程序负责确定性取数/判词扫描/护栏/Excel，AI 负责读懂条款与判断；判词库分公开词库与用户本地词库；输出为投标核对清单（废标项、评分项、证明材料、时间节点、合同条款等），README 称每条带行号出处。
- 结论：借鉴“确定性扫描 + 模型判断 + 护栏”的分层与输出约束；不是可直接复用的解析/证据引擎。

## Router0824/BidPilot-AI

- URL: https://github.com/Router0824/BidPilot-AI
- 核验：GitHub API 显示 AGPL-3.0、约 102 stars、pushed_at 2026-12-02；tag 可见 `v1.1.0`、`v1.2.0`（未深入核验源码）。
- 定位：面向投标团队的 AI Agent 工作台，含要求矩阵、证据链、材料引用、审查确认与 Word 导出。
- 结论：AGPL-3.0 且为完整产品形态，仅作同类观察，不列入短清单深度候选。

## 未核验的搜索结果

- `zhiyuanvision-lang/tender-bid-checker-bidmatch`：搜索引擎结果出现，但 GitHub API 返回 404，无法核验仓库、许可证或源码，故不采纳。
