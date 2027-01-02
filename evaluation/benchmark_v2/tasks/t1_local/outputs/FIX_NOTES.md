# T1 第四轮最小修复说明（EvidenceRef block_ids 重复校验缺陷）

> 日期：2027-01-02　授权：执行者明确授权「修改共享代码做最小修复」并记入 RESULT.md（同 COMMON.md 第 1 节例外流程）。
> 改动清单与验证证据见本文档；结果数字见 `RESULT.md`。

## 1. 现象与报错原文

第四轮从 0 缓存环境续跑 F2 冒烟（`t1_local::p001`）时，在第 23 次新 LLM 调用后整单失败：

```text
ValidationError: 1 validation error for EvidenceRef
block_ids
  Value error, block_ids must be unique [type=value_error, input_value=['block_0032_0002', 'block_0032_0002'], input_type=list]
```

- 失败报告：`outputs/reports/smoke/benchmark_v2_20270102T042153.json`（`status=failed`，`seconds=2232.43`）
- 此时 provider_usage 统计：`cache_hits=94`、`cache_misses=23`、`prompt_tokens=70501`、`completion_tokens=39750`
- 历史长输出超时/枚举违规阻塞已被前序提交 `83d100f`（`max_tokens=4096` + 引擎对半拆分兜底）消除：新增 23 次调用全部正常落盘

## 2. 根因

1. 本地 Qwen3-8B 在抽取响应 `daf683a2…json`（2027-01-02 04:21:53 落盘）中返回的需求草稿 `合同履行期限` 引用了重复块：
   `block_ids=['block_0032_0002', 'block_0032_0002']`（同页 `block_0032_0002` 重复引用）。
2. `RequirementDraft`（`backend/app/services/analysis/llm_schemas.py`）只校验字段非空，**没有** `block_ids` 唯一性校验；只有 `CandidateSelection` 有。因此该响应通过严格 schema 校验并进入缓存。
3. `AnalysisEngine._validate_requirement_draft`（`backend/app/services/analysis/engine.py` 原第 818 行）用 `EvidenceRef(block_ids=list(draft.block_ids), ...)` 构造引用，`EvidenceRef._check_block_ids` 发现重复抛 `ValidationError`；该异常不在 `LLMRequestError` 体系内，未被 `_run_chunks_with_split` 捕获，导致整单失败。
4. 该响应已进入 LLM 磁盘缓存，原样重跑会稳定命中并复现同一报错；删缓存属于治标且规范不建议。

## 3. 最小修复（1 个文件、7 行内）

`backend/app/services/analysis/engine.py` → `_validate_requirement_draft`：

```python
# 去重（保持首次出现顺序），避免 EvidenceRef 唯一性校验抛出未捕获异常
block_ids = list(dict.fromkeys(draft.block_ids))
source = EvidenceRef(
    document_id=draft.document_id,
    page_number=draft.page_number,
    block_ids=block_ids,          # 原为 list(draft.block_ids)
    source_text=draft.source_text,
)
...
warnings.extend(
    self._requirement_warning_codes(request.tender, draft.page_number, block_ids)
)                                  # 原为 draft.block_ids
```

语义说明：LLM 对同一候选块重复引用时，按出现顺序去重即可得到等价证据；不改变候选块白名单校验、页码/原文 grounding 校验与后续拒绝逻辑，也不影响 prompt、dataset、chunk 默认值与其他档位。

## 4. 新增单测

`backend/tests/analysis/test_requirement_extraction.py`：

- `test_duplicate_block_ids_in_requirement_draft_are_deduped`
  - LLM 抽取返回 `block_ids=["b2","b2"]`，断言整单不崩溃、生成需求保留、`source.block_ids == ["b2"]`、无 `requirement_drafts_rejected` 记录。

验证命令与结果：

```bash
backend/.venv/bin/python -m pytest backend/tests/analysis/test_requirement_extraction.py -q   # 7 passed
backend/.venv/bin/python -m pytest backend/tests/analysis/ -q                                # 178 passed, 1 skipped
```

（skipped 项为未设置 `P3_TEST_PG_DSN` 的可选 pgvector 集成测试，与本次无关。）

## 5. 修复后冒烟结果

- 原样重跑 F2 冒烟命令（未删缓存、未改服务端 `generation_config.json`、端口/served name/参数不变），命中已有 110 条 LLM 缓存后继续，至 `status=completed`：
  - 报告：`outputs/reports/smoke/benchmark_v2_20270102T082840.json`
  - `requirements_extracted=585`、`extraction_recall=0.9444`（68/72）、
    `status_accuracy_on_matched=0.4706`、`status_accuracy_overall=0.4444`、`seconds=14266.656`
  - token：`prompt_tokens=1504659`、`completion_tokens=278253`、`total_tokens=1782912`
- checkpoint 已落盘：`work/stage_c_checkpoints/t1_local__p001.json`（后续全量 `--resume` 可直接跳过 p001）。

## 6. 影响面与偏差记录

- 共享文件改动：仅 `backend/app/services/analysis/engine.py` 一处防御性去重 + 对应单测；`run_benchmark.py`、prompt、dataset、服务端配置均未改。
- 已请示执行者并获授权（2027-01-02），非自主决策；未修改其他档位配置。
- 未完成项：全量三项目（p002/p003）按执行者指示暂不启动。
