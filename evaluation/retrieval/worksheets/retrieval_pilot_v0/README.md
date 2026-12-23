# retrieval_pilot_v0 双人盲标说明

> 本目录的生成文件（`worksheet_*.csv`、`materials/`、`materials_blocks.json`、`query_list.md`、`pool_review_template.jsonl`）由 `evaluation/retrieval/tools/make_blind_worksheet.py` 一键生成，属可再生生成物，**不入 Git**（见仓库根 `.gitignore`）。使用前先在仓库根目录运行：
>
> ```bash
> python evaluation/retrieval/tools/make_blind_worksheet.py \
>   --dataset evaluation/retrieval/datasets/retrieval_pilot_v0
> ```
>
> 然后按本文填写，或启动 `annotation_app/`（需先生成 `materials_blocks.json`）。

## 角色与盲标纪律

- 标注员 A / B **各自独立**填写 `worksheet_A.csv` / `worksheet_B.csv`，互不可见对方结果。
- 盲标阶段**不要查看** `evaluation/retrieval/reports/`、任何 trace、检索分数或模型输出。
- 两份工作表内容完全相同；请先阅读本说明和 `query_list.md`，用 2–3 条样例校准口径后再正式标注。
- 真实 PDF 原件只在本地查看；`materials/*.md` 是本地冻结解析 block 的定位稿。

## 相关性等级（relevance_grade）

| 等级 | 标签 | 定义 |
|---:|---|---|
| 3 | decisive | 直接提供该要求判断所需核心事实/响应，主体与范围相符；包括满足证据和明确不满足/过期/冲突证据 |
| 2 | supporting | 提供必要上下文或联合证据，单独不足以完成判断 |
| 1 | contextual | 主题相关，可帮助定位/解释，但不支持结论所需事实 |
| 0 | irrelevant | 无实质关系，或仅词面重合/通用模板；必须填写 `negative_reason` |

`decision_polarity` 单独填写：`supports` / `contradicts` / `mixed` / `unknown`。
等级 3 的反向证据（例如过期证书）仍是相关证据，不能标成负例。

## 填写方式（CSV）

- 每个 `query_id × document_id` 已预置一行。该材料不相关时：填 `relevance_grade=0` 和 `negative_reason`。
- 一份材料有多组独立证据时，复制该 `document_id` 的行，用不同的 `evidence_group_id` 区分。
- 需要多份材料联合成立（或跨文档冲突）时，使用同一个 `evidence_group_id`，各文档分别填行，并设置 `joint_support=true` 和相应 `relation_type`。
- `block_ids` 多个时用 `;` 分隔（按阅读顺序）；`quality_flags` 多个时用 `;` 分隔。
- `quote` 必须逐字摘自对应 block 的解析文本（空白差异可归一化比较），不能使用省略号拼接不连续文本；不连续片段拆成多条 span 或说明。
- 表格证据需要包含列标题上下文时，把表头与目标行所在 block 一起放入同一 evidence group。
- 若某 query 在完整材料池中确实没有任何等级 2/3 证据：两位标注者各自完成全池检查后填写 `pool_review_template.jsonl` 中 `pool_status=no_relevant_evidence_in_pool`，由第三人/仲裁者确认后再写入正式 query 记录。
- 未审阅材料保持空白，**不要**按负例处理。

## 定位参考

- 候选材料 block 清单：`materials/<document_id>.md`
- query 清单：`query_list.md`
- 空白工作表：`worksheet_A.csv`、`worksheet_B.csv`
- 前端展示用冻结块快照：`materials_blocks.json`

## 更推荐：用浏览器标注小应用

如果不想手填 CSV，可以启动独立标注应用，边看本说明边点选原文块：

```bash
/home/blue/anaconda3/envs/tendermind/bin/python   evaluation/retrieval/annotation_app/server.py --host 0.0.0.0 --port 8090
```

启动后终端会打印标注员 A、标注员 B 和仲裁者三个链接，把对应链接发给同学即可远程填写。
数据保存在本地 SQLite，刷新或重启不丢失。

## 完成后的自动检查

```bash
python evaluation/retrieval/tools/compute_agreement.py \
  --annotator-a <path/to/worksheet_A.csv> \
  --annotator-b <path/to/worksheet_B.csv> \
  --output <agreement.json>
```

建议门槛：关键证据存在性原始一致率 ≥ 90%；相关性等级加权 Cohen's kappa ≥ 0.70；
证据 document/page 定位一致率 ≥ 95%。未达标时先修订口径并重标争议类别，不以多数票掩盖规范歧义。
