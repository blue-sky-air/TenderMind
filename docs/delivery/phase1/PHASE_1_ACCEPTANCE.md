# Phase 1 真实闭环最终验收报告

- 验收日期：2026-12-21
- 代码分支：`main`（本地提交，未 push）
- 适用计划：`docs/archive/development/PHASE_1_PLAN.md`
- 主模型：OpenCode Go 订阅 `deepseek-v4.1-flash`（显示名 DeepSeek V4.1 Flash 1214）
- 备用模型：已预留 `LLM_BACKUP_MODEL=hy4-flash`（显式手动切换，不自动 fallback；本阶段未评测）
- 远程解析：真实 MinerU 托管 API v4（`https://mineru.net/api/v4`，实际返回 MinerU `pipeline 3.4.4` 输出）
- 运行模式：`DEMO_MODE=false`，真实 Provider 链路，未使用 Contract Stub/Mock/fixture 冒充结果

## 1. 结论

Phase 1 的真实垂直闭环已实际跑通：

- 真实公开招标文件 `tender_001` + 9 份合成企业材料通过真实 FastAPI、PostgreSQL、单 Worker 与真实 LLM 完成完整分析、证据回查、规则检查、风险/待办生成与人工复核持久化。
- 真实 MinerU 远程解析完成全量 `tender_001` 对照，并经 Worker 强制远程路由完成 API→Worker→MinerU→LLM 链路验证。
- 真实 LLM 同题评测（25 条 Ground Truth、10 个匹配案例）完成并记录指标，未使用 Mock 指标替代。
- Docker Compose 全栈（PostgreSQL、backend、worker、frontend）实际启动，前端容器通过真实后端完成浏览器端验证。
- 关键失败关闭与数据外发闸门通过自动化测试：未授权文档在 MinerU/LLM transport 层调用次数为 0；真实模式调用失败不退回 Stub/Mock。

明确保留的限制（非阻塞但需知晓）：仅执行 1 次真实模型评测（不宣称重复稳定性）；备用模型 `hy4-flash` 仅预留未评测；评测脚本仍使用行级 PDF 评测适配器；合成材料 PDF 水印字符会导致抽取主体名称带噪声并触发确定性 `pending_review`；单 Worker 同步长分析期间未独立刷新心跳。详见第 6 节。

## 2. 真实配置与授权

- 模型凭据、MinerU 凭据保存在被 `.gitignore` 忽略的本机 `/home/blue/code/TenderMind/.env`，未写入仓库、评测输出或本文档。
- `.env.example` 预留：`LLM_BASE_URL`、`LLM_API_KEY`、主模型 `LLM_MODEL`、备用模型 `LLM_BACKUP_MODEL`、可选 `LLM_ENABLE_THINKING` / `LLM_REASONING_EFFORT`；`Settings` 全部读取并由 Compose 透传。
- OpenCode Go 适配：请求发送 `User-Agent: TenderMind/0.1` 与每个 Provider 实例稳定的 `x-opencode-session`；主模型实际 API ID 为 `deepseek-v4.1-flash`，本地设置 `LLM_REASONING_EFFORT=none` 关闭默认思考开销。
- 协调者在验收会话中显式授权对公开招标文件 `tender_001` 及合成材料执行外部 LLM/MinerU 评测；评测脚本仍需显式 `--allow-external`，缺失时退出码 2、0 网络调用。

## 3. 验收用例逐项结果

| 计划 12.3 验收项 | 结果 | 真实证据 |
|---|---|---|
| 1. 创建项目并上传文件 | 通过 | 项目 `proj_305ae724006b4a13aa6b0045f78a921b`：API 创建项目并上传 `tender_001` + 9 份合成材料共 10 份；重复创建分析返回 409 `analysis_already_active` |
| 2. 本地与远程解析路由符合许可 | 通过 | 本地 pdfplumber 解析 `tender_001` 73 页；真实 MinerU 全量对照 73 页成功；Worker 强制远程单页项目 `proj_989fe76c6d1c4a7185a7851cc076ee4e` 验证 `provider=mineru/mode=remote/external_processing_used=true`；未授权闸门测试 transport 调用 0 |
| 3. 真实 LLM 产生要求和企业事实，ProviderRun 有记录 | 通过 | 垂直 job `job_aba4f9395e894cd9a1b9d89dbbf72573`：686 条 ProviderRun（423 次真实 `openai_compatible` 调用，0 失败，无 `contract_stub`）；同题评测 51 次真实调用、Schema 1.0 |
| 4. 展示正常匹配、缺失、过期、不匹配和待复核 | 通过 | 主项目真实结果含 matched 2、missing 532、pending_review 121；真实模型同题评测覆盖 6 类状态且 10/10 正确；状态覆盖项目（见 3.5）补齐 expired/mismatch 真实展示 |
| 5. 每条有效结论 block、页码、原文通过后端回查 | 通过 | 垂直项目要求来源 655/655、匹配证据 655/655、风险证据 653/653 全部通过共享校验器；前端证据抽屉展示原文/物理页码/block_ids |
| 6. 规则失败不会展示为通过 | 通过 | 真实评测规则一致性 1.0（10/10）；垂直项目失败规则均转人工复核（含证书有效期/主体一致性冲突），无失败规则展示为 matched |
| 7. 人工复核后刷新仍保留 | 通过 | API 复核写入并重查保持；Chromium 真实页面提交「标记需跟进」+备注，刷新后状态与备注仍保留；`reviewed_at` 非空 |
| 8. 关闭模型或 MinerU 服务出现真实错误/待复核，不生成假结果 | 通过（自动化覆盖 + 真实运行安全映射） | Provider 超时/HTTP/JSON/Schema 错误有限重试后安全失败；Worker 映射为明确失败/待复核；未配置 Provider 返回 503 `analysis_provider_not_configured`；失败不生成伪造结果；真实运行中曾真实暴露并修复 Schema 不匹配与重复 ID 问题（均未吞错） |
| 9. 未授权文档网络调用次数为 0 | 通过 | MinerU/LLM 自动化测试在注入 transport 层断言未授权文档调用为 0；`run_evaluation.py --run` 无 `--allow-external` 退出码 2/0 调用；MinerU 脚本无 `--allow-external` 退出码 2/0 调用 |
| 10. 前端测试、类型检查、构建，后端测试、迁移和数据校验通过 | 通过 | 前端 5 文件/40 测试、`npm run typecheck`、`npm run build`；后端 130 测试；`ruff check`/`format --check`；`docker compose config`；`alembic check` 无漂移 |

### 3.1 真实 MinerU 全量对照

- 脚本：`evaluation/parsing/evaluate_real_mineru.py --allow-external`
- 结果：`evaluation/parsing/real_tender_001_results.json`；原始输出仅保存在忽略目录。
- 指标：73 页、616 blocks（text 458 / heading 113 / table 42 / other 3）、全部 bbox 合法；42 表格覆盖 34 页；结构 warning 28 条/19 页（`irregular_table_rows` 12 条 warning、`missing_cells` 16 条 info），未隐藏也未误算为错误；耗时约 63.8 秒；25 条 Ground Truth 中 23 条通过原文/连续 block/契约回查。
- 2 条未通过为 OCR 字符/空白差异（p64 `ISO9001`→`IS09001`；p8 `*.hntf 格式）,`→`*.hntf格式），`），适配器按契约拒绝伪造，不静默改写。
- 真实运行发现并修复：预签名 URL 裸 PUT（原带 `Content-Type` 触发 403）；兼容托管 MinerU 3.4.4 返回的 `layout.json`/`*_content_list.json`（保留旧 `middle_json.json` fixture 兼容）；优先使用 `preproc_blocks` 保留整页表格 HTML 并提取嵌套 image/footnote 文本、生成表格结构 warning。

### 3.2 真实 LLM 同题评测（OpenCode Go `deepseek-v4.1-flash`）

- 脚本：`evaluation/ai_matching/run_evaluation.py --run --allow-external --runs 1`
- 结果：`evaluation/ai_matching/REPORT.md`、`real_eval_summary.json`、`readiness.json`；原始输出在忽略目录 `outputs/real/deepseek-v4.1-flash/run_01/`。
- 指标：51 次真实 HTTP 调用全部成功（Schema 1.0，0 失败）；要求提取 Recall **0.92**（23/25）、字段正确率 **0.913**（84/92：category 21/23、mandatory 17/23、page 23/23、source_text 23/23）；提取 655 条要求、引用回查 **655/655**，额外 632 条列为待人工复核；匹配状态 **10/10**（matched 3、missing 2、mismatch 2、expired 1、pending_review 1、partially_matched 1）、规则一致性 **1.0**、无证据结论 **0**、匹配证据 20/20 通过回查；总 token 356,578（prompt 228,612 / completion 127,966），累计延迟 523.0 秒。
- 修复：模型显示名与 API ID 映射；OpenCode Go 会话/UA 头；`LLM_REASONING_EFFORT=none` 性能优化；材料提取 Prompt v2 严格字段；重复稳定 requirement ID 去重；Provider 安全 Schema 错误摘要。

### 3.3 真实 API + PostgreSQL + Worker 垂直闭环

- 项目：`proj_305ae724006b4a13aa6b0045f78a921b`
- Job：`job_aba4f9395e894cd9a1b9d89dbbf72573`（`completed`，attempt=1，耗时 1322.5 秒）
- 文档：10 份，全部 `parse_status=parsed`
- 结果：requirements **655**、matches **655**、risks **653**、tasks **653**
- 匹配状态：matched **2**、missing **532**、pending_review **121**
- 证据校验：requirements 655/655、matches 655/655、risks 653/653 全部通过共享 `verify_evidence_ref`/`verify_match_evidence`
- ProviderRun：686 条（`openai_compatible` 423 次调用、`deterministic_retrieval` 203、`deterministic_router` 60），全部成功、0 失败；token 798,300（prompt 644,411 / completion 153,889）；累计延迟 1,310,421 ms；`uses_contract_stub=false`
- 人工复核：`needs_followup` + 备注落库并在刷新/重查后保持，`reviewed_at` 已写入
- 项目隔离：新项目 `proj_ce5b1f5c18e247a98a0cbd9904677f61` 查询 matches/requirements/documents 均为 0（看不到旧项目数据）
- 说明：合成材料 PDF 水印字符混入文本层，模型抽取的部分主体名称/信用代码带噪声，确定性规则正确将其降级为 `pending_review`（失败关闭），未伪造 matched/expired。

### 3.4 真实 MinerU 经 Worker 路由

- 项目：`proj_989fe76c6d1c4a7185a7851cc076ee4e`；文档：`doc_8854d93296804fe089ee69d26e88d110`
- Job：`job_08554e14f587468f9783addb61c19abc`（`completed`）
- 通过临时 Worker 注入 `MINERU_FORCE_REMOTE_DOCUMENT_IDS` 强制远程；真实请求上传 → 轮询 → 下载 ZIP → 解析；耗时 11.1 秒。
- 解析元数据：`provider=mineru`、`mode=remote`、`version=mineru-pipeline-3.4.4`、`external_processing_used=true`；原始 ZIP/归一化 middle JSON 落盘忽略目录 `data/tmp/mineru/<document_id>/`。
- 随后真实 LLM 分析完成 29 条要求/匹配；ProviderRun 31 条（2 次真实模型调用，6,995 tokens），无 Stub。

### 3.5 状态覆盖真实验证

为在真实 UI 中覆盖全部匹配状态，使用 `tender_001` 第 64/66 页节选 + 3 份合成材料创建真实分析项目：

- 项目 `proj_1f761f17f5784c20a44827d84a8378e7`，job `job_2efabf1c8e754bc695cdda9490ff01d8`（completed，105.2 秒）
- 38 条要求 / 38 条匹配：missing 26、pending_review 5、partially_matched 4、mismatch 2、expired 1
- 真实规则示例：`mismatch` 由 `project_date_threshold=fail`（2021 年合同早于 2022-01-01 门槛），`expired` 由 `certificate_validity=fail`（ISO27001 有效期至 2025-06-30）
- 该展示项目未包含营业执照，因此没有触发主体一致性冲突；与主垂直项目（matched 2 / missing 532 / pending_review 121）及真实同题评测（六类状态 10/10）共同覆盖全部状态
- 浏览器打开该项目页面确认展示“已过期”“不一致”“部分匹配”“材料缺失”“待人工复核”标签与模型标识 `deepseek-v4.1-flash`，控制台无错误

### 3.6 前端真实页面与容器验收

- 前端镜像：`docker compose build frontend` 成功构建 `tendermind-frontend:phase1`；Compose 全栈 4 服务均为 Up，`/api/v1/health` 返回 `{"status":"ok","demo_mode":false}`，`http://localhost:3000/` 返回 200。
- 真实项目页面：`http://localhost:3000/projects/proj_305ae724006b4a13aa6b0045f78a921b`（Chromium headless）
  - 页面明确显示“真实 API 模式”，无 Fixture 演示横幅；显示真实模型 `deepseek-v4.1-flash`；
  - 矩阵/列表展示 655 条要求与匹配；`missing` 文案为“当前上传材料中未找到证据”，不表述为企业实际不合格；
  - 键盘 Enter 打开证据抽屉，展示要求原文、材料证据、物理第 N 页、`block_ids`、规则结果、`provider_run_id`、模型标识；
  - 在抽屉填写备注并点击「标记需跟进」，提示“复核状态已提交并保存到后端”，刷新页面后备注与复核状态仍保留；控制台无错误。
- 前端自动化回归：5 个测试文件 / 40 个测试通过；`npm run typecheck`、`npm run build` 通过。

## 4. 工程与自动化验证记录

- 后端：`ruff check .`、`ruff format --check .`、`python -m pytest tests -q` → **130 passed**（含新增的真实 MinerU layout ZIP、重复 requirement ID 去重、OpenCode 会话头、reasoning effort、材料 Prompt v2 等回归）。
- 前端：`npm test`（40 passed）、`npm run typecheck`、`npm run build`。
- 容器/数据库：`docker compose config --quiet` 通过；`docker compose run --rm --no-deps backend alembic check` 输出 `No new upgrade operations detected.`；真实 PostgreSQL 16 测试库跑完整 API/Worker 测试。
- 外发闸门：未授权 `public_real`/`synthetic`/`user_upload` 及强制远程文档在 MinerU/LLM transport 层 0 调用；无 `--allow-external` 的真实评测/MinerU 脚本退出码 2。

## 5. 交付物索引

- 代码修复：`backend/app/providers/llm/provider.py`、`backend/app/core/config.py`、`backend/app/services/analysis/engine.py`、`backend/app/services/analysis/prompts.py`、`backend/prompts/extract_material_facts_v2.txt`、`backend/app/providers/mineru/{client,adapter,provider}.py`
- 真实评测：`evaluation/ai_matching/{REPORT.md,real_eval_summary.json,readiness.json,run_evaluation.py}`；`evaluation/parsing/{REPORT.md,real_tender_001_results.json,evaluate_real_mineru.py}`
- 配置：`.env.example`、`docker-compose.yml`（新增 `LLM_BACKUP_MODEL`、`LLM_ENABLE_THINKING`、`LLM_REASONING_EFFORT` 透传）
- 交付补记：`docs/archive/delivery/phase1/P1-01.md`、`P1-02.md`、`P1-03.md`、`P1-04.md` 与本文档
- 机器可读验收汇总：`evaluation/phase1/acceptance_summary.json`

## 6. 未验证项、已知限制与后续事项

1. **真实模型仅运行 1 次**：不宣称稳定性；后续可补 `--runs 3` 重复方差。
2. **备用模型未评测**：`hy4-flash` 仅预留配置，不自动切换；真正切换时修改 `.env` 的 `LLM_MODEL` 或手动启用备用并重跑评测。
3. **评测解析适配器**：`run_evaluation.py` 使用本地行级 pdfplumber 适配器，含碎片/水印噪声；生产完整链路使用 P1-01 解析器。
4. **水印噪声与主体一致性**：合成 PDF 水印字符混入文本层，真实模型抽取的部分主体信息带噪声；确定性规则按设计转 `pending_review`，不进行模糊猜测。该情况也导致主垂直项目未直接出现 expired/mismatch，由真实匹配评测与状态覆盖项目验证。
5. **MinerU OCR 字符差异**：真实 `tender_001` 25 条 GT 中 23 条原文回查通过，2 条因 OCR 字符/空白差异被契约拒绝（未伪造）。
6. **模型额外提取**：655 条提取中 632 条在 25 条抽样 GT 之外，列为待人工复核；后续可优化 Prompt 降低复核负担。
7. **长任务心跳**：单 Worker 同步分析期间不会独立刷新心跳；超过 `WORKER_HEARTBEAT_TIMEOUT_SECONDS` 仅适合单 Worker 运行，后续可加心跳线程。
8. **成本**：OpenCode Go 返回 `cost: 0`（订阅额度内）与用量字段；未折算实际金额。
9. **Phase 2 范围**：PDF 页面渲染/bbox 高亮、报告导出、DOCX/XLSX、pgvector 等仍未实现，按计划留待 Phase 2。

## 7. 复核命令

```bash
cd /home/blue/code/TenderMind
docker compose config --quiet
docker compose up -d --no-build
curl -sS http://127.0.0.1:8000/api/v1/health
curl -sS -o /dev/null -w '%{http_code}\n' http://localhost:3000/

cd backend
/home/blue/anaconda3/envs/tendermind/bin/ruff check .
/home/blue/anaconda3/envs/tendermind/bin/ruff format --check .
/home/blue/anaconda3/envs/tendermind/bin/python -m pytest tests -q

cd ../frontend
npm test
npm run typecheck
npm run build

cd ..
/home/blue/anaconda3/envs/tendermind/bin/python evaluation/ai_matching/run_evaluation.py --check
/home/blue/anaconda3/envs/tendermind/bin/python evaluation/parsing/evaluate_local_tender_001.py
```
