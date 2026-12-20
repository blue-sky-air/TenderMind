# EXP-04 小样本评测报告

日期：2026-12-20

评测对象：`fixtures/parsed_tender.json`（合成，4 页）+ `fixtures/company_materials.json`（合成，7 份材料）+ `fixtures/golden_cases.json`（人工逐条整理的 17 条 golden）

运行方式：`cd experiments/ai_matching && python3 -m src.pipeline --evaluate`

Provider：`mock` / `deterministic_heuristic_mock`（**未调用真实模型**）

> 本报告只描述该合成小样本，不能外推为真实招标文件上的产品准确率。当前没有真实模型实测数据，真实模型相关指标为“未验证”。golden set 由执行 Agent 单人阅读合成页面后整理并复核，**未经独立第二人复核**。

## 1. 总体指标

| 指标 | 结果 | 说明 |
|---|---:|---|
| 提取要求条数 | 17 / 17（预期 17） | 16 个编号条款，其中第 5 条复合要求拆为 R005、R006 两条原子项 |
| 提取字段正确数 | 68 / 68 | 每条比对 category、mandatory、page_number、source_text 四个字段；全部 source_text 可在对应物理页逐字找到 |
| 人工抽查提取问题 | 0 条（本样本内） | 详见第 2 节；启发式局限见第 5 节 |
| 引用页码/原文正确数 | 13 / 13（golden 证据核对）；13 / 13（实际引用逐字落地） | 13 条非缺失、非提交类结论各引用 1 个页面；无无效引用 |
| 匹配状态正确数 | 15 / 17 | 失败案例 R008、R013，详见第 4 节 |
| 无证据结论数量 | 0 | 所有非 `missing`/`pending_review` 结论均带有效证据 |
| 人工复核标记正确数 | 15 / 17 | 失败同样来自 R008、R013（应为 `requires_human_review=true`，实际 false） |
| 规则判断正确数 | 15 / 15 | 3 类确定性规则，共 15 次规则判断（12 条通过、3 条不通过） |
| 真实模型调用费用 | 未验证 | 未调用真实模型，无 token/成本数据 |

机器可读结果见 `outputs/evaluation.json`；生成物见 `outputs/requirements.json`、`outputs/matches.json`、`outputs/risks.json`、`outputs/run_metadata.json`。

### 匹配状态分布（实际 vs golden）

| 状态 | golden 条数 | 实际条数 | 说明 |
|---|---:|---:|---|
| `matched` | 8 | 10 | 实际多出 R008、R013（两处否定语境误判） |
| `missing` | 2 | 2 | R006 社保缴纳证明、R017 法定代表人授权委托书 |
| `partially_matched` | 2 | 0 | golden 为 R008、R013，实际被误判为 `matched` |
| `mismatch` | 2 | 2 | R007 企业名称不一致、R010 合同累计金额不足 |
| `expired` | 1 | 1 | R003 资质证书有效期至 2026-06-30，早于基准日 2026-12-20 |
| `pending_review` | 2 | 2 | R015 递交截止时间、R016 投标保证金（提交类，未用企业材料匹配） |

## 2. 要求提取人工检查

逐条核对生成结果与 golden：

- **条数与拆分**：17 条，覆盖 qualification / business / technical / scoring / submission 五类。第 5 条“拟派项目经理须具备机电工程专业二级及以上注册建造师证书，并提供近3个月在本单位缴纳社保证明。”被拆成 R005（建造师证书，`matched`）与 R006（社保证明，`missing`）两条原子要求，二者 `source_text` 均为第 2 页连续原文子串，保留共同 `source_sentence`。
- **评分项与强制性**：第 13 条“提供ISO 9001质量管理体系认证证书的得2分。”提取为 R014，`category=scoring`、`mandatory=false`，未误判为强制资格条件；其余 16 条 `mandatory=true`。
- **页码与原文**：所有 `page_number` 为 1 起始物理页码；所有 `source_text` 可在对应页原文中连续找到（测试 `test_extraction_produces_17_atomic_grounded_requirements` 覆盖）；无模型改写或补写。
- **抽查发现的问题**：本合成 fixture 内 0 条字段错误。但需注意 Mock 提取器是编号条款 + 关键词启发式：只识别行首 `数字.` 条款，依赖固定类别词表，无法处理无编号段落、表格单元格、跨行条款或同义表述；这是后续接入真实解析结果（EXP-03）时的已知局限。

## 3. 引用与证据核对

- golden 共标注 13 条应引用证据（R001–R005、R007–R014 中除无证据要求外的全部结论）：实际 13 / 13 命中预期 `document_id`、`page_number`，且 `source_text` 包含人工标注的关键原文片段。
- 实际输出共 13 条证据引用（每个结论引用 1 个完整材料页文本）：13 / 13 通过“`source_text` 必须是对应页面原文连续子串”的落地校验，0 条无效/伪造引用。
- 证据粒度限制：Mock 匹配器引用的是**整页原文**，不是行级或 bbox 级片段；虽然可逐字核验，但引用粒度过粗，后续应缩小到条款/行级片段。解析器（EXP-03）如只提供文本未提供页码，则需先补齐 `page_number` 才能满足本契约。
- 所有 `missing` / `pending_review` 结论均未伪造证据；`missing` 的理由明确写明“仅表示当前材料未找到，不代表企业实际不具备”。

## 4. 失败案例与原因归类

状态判断失败 2 条，均为 `matched`（实际）对 `partially_matched`（golden）：

| 要求 | 原文要求 | golden | 实际 | 原因归类 |
|---|---|---|---|---|
| R008 | 投标人须提供类似项目合同协议书和中标通知书 | `partially_matched` + 人工复核 | `matched`，理由称“出现全部要点（合同协议书、中标通知书）” | **语义判断**：Mock 要点检查只做子串存在性判断，未识别原文“未附中标通知书”中的否定/缺失语境 |
| R013 | 投标人须提供项目实施方案，包含进度计划和人员配置 | `partially_matched` + 人工复核 | `matched`，理由称“出现全部要点（进度计划、人员配置）” | **语义判断**：未识别原文“本方案节选未包含人员配置章节”的否定表述 |

补充说明：

- 两条失败的**召回页面和引用页码是正确的**（`material_004` 第 2 页、`material_007` 第 1 页），不是解析或召回错误；但 `reasoning` 把“未包含/未附”误读为“已具备”，属于应当避免的证据误读，因此不能靠引用存在就视为可靠结论。
- 提取错误：0 条；召回错误：0 条（golden 期望页面均召回命中）；规则错误：0 条；标注问题：本样本未发现 golden 标注错误。
- 改进方向（本轮未实施，避免为评测过拟合）：要点检查加入否定词/缺失语境识别（“未附”“未包含”“无”“缺”等），或对候选证据做 NLI/LLM 复核并仅在 Schema 校验通过时采用；同时将整页证据缩小为最小连续原文片段。

## 5. 规则检查结果

三类确定性规则共执行 15 次判断（15 / 15 与 golden 一致），输入、结果、原因全部记录在 `outputs/risks.json` 的 `rule_results`，失败 3 次：

| 要求 | 规则 | 输入摘要 | 结果 | 原因 |
|---|---|---|---|---|
| R003 | `certificate_validity` | `base_date=2026-12-20`，`expiry_date=2026-06-30` | fail → `expired` | 证书有效期早于基准日期，已过期 |
| R007 | `company_name_consistency` | 登记名称“华信智联科技有限公司”，证据“承诺单位：华信智联科技（北京）有限公司” | fail → `mismatch` | 证据企业名称与营业执照名称不一致 |
| R010 | `amount_threshold` | 阈值 300 万元，证据合同金额 128 + 86 = 214 万元 | fail → `mismatch` | 合计金额低于要求阈值 |

通过项包括 R004 安全生产许可证有效期 2028-03-31（pass）、其余材料企业名称一致（pass），以及 R014 ISO 9001 证书材料名称一致（pass）。规则完全由 Python 日期/字符串/数值计算完成，未调用模型；`risks.json` 同时输出 7 条非 `matched` 风险项（含 2 条 `missing`、2 条 `pending_review`、1 条 `expired`、2 条 `mismatch`）。

## 6. 评测集覆盖与局限

- golden 覆盖：正常匹配（8 条）、材料缺失（2 条）、部分证据（2 条，均由 Mock 误判为 matched）、明确冲突（2 条：企业名称/金额规则）、证书过期（1 条）、提交类待复核（2 条），满足任务要求的五类场景并额外覆盖 `pending_review`。
- 规模仅 17 条要求、7 份合成材料；指标只描述本样本。真实文件中可能出现 OCR 噪声、跨页条款、表格要求、同义表达、多份并列证据与多个证书有效期，本轮未验证。
- 真实 LLM Provider 已实现 OpenAI 兼容调用、超时、有限重试与 Schema 校验错误记录，并用假 transport 做了单元测试（验证非法输出不被接受、有限重试次数、Key 不出现在结果/错误中）；但**未接入任何真实模型服务，真实调用与成本未验证**。
