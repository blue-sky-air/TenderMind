# EXP-04 交付说明（DELIVERY）

## 1. 任务与结论

完成 EXP-04 P0：在合成招标页与企业材料上跑通“结构化要求提取 → 关键词证据召回 → 六类匹配状态 → 独立确定性规则 → 小样本评测”的最小闭环，全部输出带 Pydantic 校验、证据引用、人工复核标记与 Mock 来源标识。

最重要的三条结论：

1. **核心链路可运行且证据可审计**：一个命令从 fixture 生成 17 条原子要求（复合条款拆分为 R005/R006，评分项正确标为非强制）、17 条匹配、15 次规则判断；13 条有效结论均引用可逐字定位的页面原文，无证据结论为 0。
2. **确定性规则是本样本中最可靠的部分**：证书有效期（过期拦截 R003）、企业名称一致性（冲突拦截 R007）、金额阈值（累计 214 万 < 300 万拦截 R010）共 15/15 与人工 golden 一致，输入/结果/原因单独保存在 `risks.json`，不依赖模型。
3. **主要失败点在语义判断而非召回**：当前 Mock 匹配器不识别否定/缺失语境，把“未附中标通知书”（R008）和“未包含人员配置章节”（R013）中的关键词当作已满足，误判 `matched`（应为 `partially_matched`），状态正确率 15/17。真实模型能力本轮未配置、未实测，不能用 Mock 指标替代。

## 2. 变更清单

本任务全部新增内容均位于独占目录 `experiments/ai_matching/`（位于独立 worktree `/home/blue/code/TenderMind-ai-matching`，分支 `explore/ai-matching`）；未修改其他任务目录、`docs/exploration/`、根目录 README、根级依赖、仓库级 `.gitignore`、Docker/CI。

| 类型 | 路径 | 说明 |
|---|---|---|
| 文档 | `README.md` | 目录说明、运行命令、Mock/真实边界 |
| 文档 | `DELIVERY.md` | 本交付说明 |
| 文档 | `EVALUATION.md` | 小样本指标、人工核对、失败原因归类 |
| 配置 | `requirements.txt` | 直接依赖：`pydantic>=2,<3`、`pytest>=8` |
| 配置 | `.gitignore` | 局部忽略 `.venv/`、`__pycache__/`、`.pytest_cache/`、`.env*` |
| 代码 | `src/schemas.py` | Pydantic 严格 Schema、状态与证据契约校验 |
| 代码 | `src/extract.py` | Mock 离线启发式提取：编号条款、复合拆分、分类、强制性 |
| 代码 | `src/retrieve.py` | 内存词表召回（无向量库/数据库） |
| 代码 | `src/rules.py` | 独立确定性规则（证书有效期、企业名称、金额阈值） |
| 代码 | `src/match.py` | Mock 匹配状态推导、人工复核路由、证据逐字落地校验 |
| 代码 | `src/providers.py` | MockProvider、可选 OpenAI 兼容 Provider（超时/有限重试/严格解析）、Prompt 版本加载 |
| 代码 | `src/pipeline.py` | CLI 一键生成 requirements/matches/risks/metadata 并可评测 |
| 代码 | `src/evaluate.py` | golden 对比与指标输出 |
| 数据（合成） | `fixtures/parsed_tender.json` | 4 页合成招标文件，16 个编号条款 |
| 数据（合成） | `fixtures/company_materials.json` | 7 份合成企业材料（10 页） |
| 数据（人工整理） | `fixtures/golden_cases.json` | 17 条人工确认微型 golden |
| Prompt | `prompts/extract_requirements_v1.txt` | 带 `prompt_version` 的提取 Prompt |
| Prompt | `prompts/match_evidence_v1.txt` | 带 `prompt_version` 的复核 Prompt（本轮仅记录版本，未调用） |
| 测试 | `tests/conftest.py`、`tests/test_schema.py`、`test_extraction.py`、`test_rules.py`、`test_retrieval_matching.py`、`test_provider.py`、`test_pipeline_eval.py` | 43 个 pytest 用例 |
| 生成物 | `outputs/requirements.json` `matches.json` `risks.json` `run_metadata.json` `evaluation.json` | 由 Mock 管线实际生成并提交，用于复现核对 |

## 3. 运行 / 复现方法

环境版本：Python 3.14.6、pydantic 2.13.4、pytest 9.0.3（系统已有环境，本轮未创建 `.venv`，未额外下载依赖）。

```bash
cd /home/blue/code/TenderMind-ai-matching/experiments/ai_matching

# 一键生成 outputs/ 并运行 golden 评测
python3 -m src.pipeline --evaluate

# 单独评测已有 outputs/
python3 -m src.evaluate

# 运行测试
python3 -m pytest -q
```

输入：`fixtures/parsed_tender.json`（页面文本，`pages[].page_number` 从 1 开始）、`fixtures/company_materials.json`（企业材料页面）、`fixtures/golden_cases.json`（基准日 `2026-12-20` 与 golden）。

预期输出：`outputs/requirements.json`（17 条）、`outputs/matches.json`（17 条）、`outputs/risks.json`（15 条规则结果、3 条规则失败、7 条风险项）、`outputs/evaluation.json`；终端摘要为：

```text
provider=mock detail=deterministic_heuristic_mock requirements=17 matches=17 risks=7 out_dir=.../experiments/ai_matching/outputs
evaluation: extraction_fields=68/68 status=15/17 citation=13/13 rules=15/15 no_evidence_conclusions=0
```

可选真实模型调用命令见 `README.md`，本轮未配置 `AI_MATCHING_API_KEY` / `AI_MATCHING_MODEL`，未执行真实调用。

## 4. 实际验证记录

验证日期：2026-12-20。

| 命令 | 结果 |
|---|---|
| `python3 -m src.pipeline --evaluate` | 成功退出 0；生成 17 条要求、17 条匹配、7 条风险项；`extraction_fields=68/68 status=15/17 citation=13/13 rules=15/15 no_evidence_conclusions=0` |
| `python3 -m pytest -q` | `43 passed in 0.15s` |
| `git diff --check` | 无空白/冲突标记错误 |
| `python3 -m src.pipeline --provider openai_compatible`（在测试中清空 Key 环境变量） | 预期失败退出码 2，写入 `extraction_errors.json`，提示缺少 `AI_MATCHING_API_KEY`；未打印任何 Key |
| 真实模型调用 | **未验证**（环境无模型配置） |
| 独立第二人复核 golden | **未执行**（单人整理并复核） |

测试覆盖：Schema 非法字段/非法枚举/非缺失无证据拒绝/复核标记约束；复合要求拆分、评分项非强制、页码与原文落地；非法模型输出 JSON 与 Schema 拒绝、超时有限重试（1 次初始 + 2 次重试）、Key 不出现在输出和错误信息；空召回输出 `missing` 且措辞克制；伪造证据与错误页码被转为 `pending_review`；证书有效期边界（基准日前/当日/之后）、企业名称空白归一化与冲突、金额阈值边界（失败/恰好通过）；端到端输出结构与 golden 指标；CLI 生成与失败路径。

已知失败项（非测试失败，而是评测失败）：R008、R013 匹配状态误判，详见 `EVALUATION.md` 与 `outputs/evaluation.json` 的 `failure_cases`。

## 5. 数据与依赖来源

- 数据：`fixtures/` 下三个文件均为本任务自行编写，**无外部下载、无公开真实招标文件、无企业真实材料**；招标文档与企业材料中 `is_synthetic: true`，所有名称、编号、金额、证书、人员均明显虚构。
- 未读取或修改 EXP-03 目录；本 worktree 基线中不存在 EXP-03 输出，`parsed_tender.json` 使用自定义简化结构（`pages: [{page_number, text}]`），未声称来自真实解析器。
- 依赖：仅使用系统已安装的 `pydantic`（MIT，2.13.4）与 `pytest`（MIT，9.0.3）；其余均为 Python 标准库（`urllib.request`、`json`、`re`、`datetime`、`pathlib` 等）。未克隆或复制任何第三方项目，未引入向量库、数据库或 Agent 框架。
- Prompt 为本任务自写，含 `prompt_version` 标识；无外部 Prompt 来源。

## 6. Mock 与真实边界

| 环节 | 本轮实际实现 | 真实性标记 |
|---|---|---|
| 招标/企业输入 | 自建合成 fixture | 文件名、元数据 `is_synthetic: true`、页面文本“合成演示” |
| 要求提取 | 确定性启发式离线提取器 | `provider: "mock"`、`provider_detail: "deterministic_heuristic_mock"`、`real_model_called: false` |
| 证据召回 | 关键词/领域词表内存召回 | Mock 流程真实执行，但不是模型能力；非 RAG/向量检索 |
| 匹配判断 | 子串要点 + 确定性规则状态推导 | Mock，不是 LLM 语义判断；存在否定语境失败 |
| 规则检查 | 真实 Python 日期/字符串/金额计算 | 确定性真实计算，`provider: "deterministic_rule"` |
| golden set | 单人人工整理并复核的 17 条 | 人工整理，非真实业务标注；未独立双人复核 |
| 真实 LLM Provider | 代码已实现（OpenAI 兼容、超时、有限重试、Schema 校验），仅用假 transport 单测 | **未执行真实调用，未验证**；真实运行默认写到独立 `outputs/real/` 目录 |
| 输出标注 | 顶层和每条匹配保留 provider 字段；`run_metadata.json` 记录未调用真实模型 | 不混算 Mock 与真实模型指标 |

本轮没有任何真实模型输出，所有指标均为 Mock + 合成数据结果。

## 7. 已知问题与风险

1. **否定语境盲区**：`match.py` 要点检查仅做子串包含，把“未附中标通知书”“未包含人员配置章节”判为满足，导致 R008/R013 误判 `matched`；真实语义判断/否定识别尚未验证。
2. **证据粒度过粗**：当前引用整页 `source_text`，虽逐字可核验但不利于人工快速审阅；未实现行级/条款级片段提取，未涉及 bbox（输入 fixture 本身也没有 bbox）。
3. **提取启发式脆弱**：只处理行首编号条款，依赖固定类别关键词，不处理无编号段落、表格、跨页条款和同义改写；接入真实解析文本后召回/拆分质量很可能显著下降。
4. **召回阈值与词表针对本 fixture**：`MIN_SCORE=0.6` 与领域词表在 7 份合成材料上调通，仅作基线；对长材料、多个候选页、别名/缩写未验证。
5. **评测样本小且非独立标注**：17 条要求、单人 golden，无统计显著性；只描述本样本，不能外推。
6. **真实模型与成本未验证**：未配置模型，无真实调用次数、token、成本、延迟数据；Provider 的 `response_format` 未强制使用，依赖模型返回文本并严格解析，实际模型遵循度未测。
7. **安全/隐私**：当前只用合成数据；若后续切换真实企业材料，需评估材料脱敏、Prompt 注入（招标文件文本可能包含对抗指令）、Key 管理与日志脱敏；代码不打印 Key，但尚无完整审计日志。
8. **规则范围有限**：仅实现证书有效期、企业名称一致性、金额阈值三类；日期格式只覆盖“YYYY年M月D日”和 `expiry_date` 基准日比较，未覆盖扫描件 OCR 错误、多证书取最优、联合体名称等场景。

## 8. 集成建议

- **最小集成路径**：直接复用 `src/schemas.py` 的 `Requirement`、`EvidenceRef`、`MatchResult`、`RuleResult` 与 `requirements.json`/`matches.json`/`risks.json` 结构；Mini Demo（EXP-05）只需读取 `outputs/` 即可展示“要求 → 证据 → 状态 → 规则/风险”，无需启动服务。
- **与 EXP-03 对接契约**：管线输入期望 `parsed_tender.json` 结构为 `{document_id, pages: [{page_number, text}]}`，`page_number` 为从 1 开始的物理页码；EXP-03 输出需保留页级文本与物理页码，若不兼容需在适配层转换（只读 EXP-03 输出，不修改其目录）。
- **与 EXP-01 对接**：可将 `fixtures/` 的合成样本替换为共享种子样本，注意保持 `is_synthetic`/来源元数据并在结果中重新标记 provider；golden 需按新样本重新人工确认。
- **可复用命令/接口**：`python3 -m src.pipeline --fixtures-dir ... --out-dir ... --provider mock --evaluate`；规则函数 `evaluate_rules_for_requirement` 可独立复用；`parse_model_json` 与 `OpenAICompatibleProvider` 可在配置真实模型后直接验证，不需改业务结构。
- **建议的下一轮修复优先级**：先补否定/缺失语境识别（避免把“未附/未包含”当满足）并把证据缩小到行/最小连续片段，再用真实模型/人工复核对照；不要在本轮 Mock 指标上继续调参过拟合。

## 9. 需要协调者决定的问题

1. 是否在下一轮切换共享种子样本（EXP-01/EXP-03 的主演示招标文件与企业材料），并明确 EXP-03 输出中物理页码/证据片段（行级还是页级）的契约。
2. 是否为 EXP-04 配置可用模型与预算做小样本真实调用对照（记录模型、调用次数、token/成本），以及是否安排独立第二人复核 golden set。
3. 证据粒度是否要求行级/`bbox`；当前映射为页级文本，如果 Mini Demo 需要高亮原文，需要先决定解析器侧是否输出坐标/片段契约。

## 10. Git 信息

- 基线 commit：`70f26b3`（`docs: add parallel exploration tasks`）
- 最终分支：`explore/ai-matching`
- 工作区：独立 worktree `/home/blue/code/TenderMind-ai-matching`
- 最终 commit hash：见最终交付回报与 `git rev-parse HEAD`（DELIVERY.md 与交付物在同一提交入库，文件内无法静态写入自身 commit hash；本地 commit，未 push/merge/PR）
- 有意保留的本地忽略文件：无（未创建 `.venv`；`__pycache__/`、`.pytest_cache/` 由局部 `.gitignore` 忽略，未提交）
