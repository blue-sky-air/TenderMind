#!/usr/bin/env python3
"""Generate blind annotation worksheets for a retrieval dataset.

The generated worksheets contain only queries, frozen material block text and
blank judgment templates. They never include retrieval scores or rankings, so
annotators A/B can label independently.

Usage (from repository root):
    /path/to/tendermind/python evaluation/retrieval/tools/make_blind_worksheet.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATASETS_DIR,
    DatasetError,
    default_blocks_dir,
    load_json,
    load_jsonl,
    load_parsed_document,
    utc_now,
    write_json,
    write_jsonl,
)

WORKSHEETS_DIR = Path(__file__).resolve().parents[1] / "worksheets"
WORKSHEET_COLUMNS = [
    "query_id",
    "document_id",
    "relevance_grade",
    "decision_polarity",
    "evidence_group_id",
    "relation_type",
    "joint_support",
    "page_number",
    "block_ids",
    "span_type",
    "quote",
    "quality_flags",
    "negative_reason",
    "annotation_note",
    "judgment_status",
    "annotator_id",
]


def _write_csv(path: Path, queries: list[dict[str, Any]], document_ids: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=WORKSHEET_COLUMNS)
        writer.writeheader()
        for query in queries:
            for doc_id in document_ids:
                writer.writerow(
                    {
                        "query_id": query["query_id"],
                        "document_id": doc_id,
                    }
                )


def _render_blocks(parsed: Any) -> str:
    lines: list[str] = []
    for page in parsed.pages:
        lines.append(f"## Page {page.page_number}")
        lines.append("")
        if not page.blocks:
            lines.append("_（本页无解析 block）_")
            lines.append("")
        for block in page.blocks:
            warning_codes = sorted(
                {warning.code for warning in block.warnings}
                | {
                    warning.code
                    for warning in page.warnings
                    if block.block_id in warning.block_ids
                }
            )
            suffix = f" warnings={','.join(warning_codes)}" if warning_codes else ""
            lines.append(f"### {block.block_id} | type={block.block_type}{suffix}")
            lines.append("")
            lines.append("```text")
            lines.append(block.text)
            lines.append("```")
            lines.append("")
    return "\n".join(lines)


def generate_worksheets(
    dataset_dir: Path,
    *,
    blocks_dir: Path | None = None,
    output_dir: Path | None = None,
) -> Path:
    manifest = load_json(dataset_dir / "manifest.json")
    documents = load_jsonl(dataset_dir / "documents.jsonl")
    queries = load_jsonl(dataset_dir / "queries.jsonl")
    dataset_id = manifest["dataset_id"]
    target_dir = output_dir or WORKSHEETS_DIR / dataset_id
    effective_blocks_dir = blocks_dir or default_blocks_dir(dataset_id)
    materials = [doc for doc in documents if doc["document_role"] == "enterprise_material"]
    document_ids = [doc["document_id"] for doc in materials]
    target_dir.mkdir(parents=True, exist_ok=True)

    # Material block listings (no retrieval output).
    materials_dir = target_dir / "materials"
    materials_dir.mkdir(parents=True, exist_ok=True)
    snapshot_docs: list[dict[str, Any]] = []
    for doc in materials:
        try:
            parsed = load_parsed_document(doc, effective_blocks_dir)
        except (FileNotFoundError, DatasetError) as exc:
            raise DatasetError(
                f"cannot load blocks for {doc['document_id']}: {exc}. "
                "Run export_parser_blocks.py first."
            ) from exc
        header = [
            f"# {doc['document_id']} — {doc['title']}",
            "",
            f"- project_id: `{doc['project_id']}`",
            f"- material_type: `{doc['material_type']}`",
            f"- file_name: `{doc['file_name']}`",
            f"- sha256: `{doc['sha256']}`",
            f"- data_origin: `{doc['data_origin']}` / synthetic=`{doc['synthetic']}`",
            f"- license_note: {doc['license_note']}",
            "",
            "> 本文件只用于盲标定位：按 Page / block_id 引用原文，不要在标注中改写 quote。",
            "",
            _render_blocks(parsed),
        ]
        (materials_dir / f"{doc['document_id']}.md").write_text(
            "\n".join(header), encoding="utf-8"
        )
        if doc.get("annotation_text_commit_allowed"):
            snapshot_docs.append(
                {
                    "document_id": doc["document_id"],
                    "title": doc["title"],
                    "material_type": doc["material_type"],
                    "file_name": doc["file_name"],
                    "license_note": doc["license_note"],
                    "pages": [
                        {
                            "page_number": page.page_number,
                            "blocks": [
                                {
                                    "block_id": block.block_id,
                                    "block_type": block.block_type,
                                    "text": block.text,
                                    "warning_codes": sorted(
                                        {
                                            warning.code for warning in block.warnings
                                        }
                                        | {
                                            warning.code
                                            for warning in page.warnings
                                            if block.block_id in warning.block_ids
                                        }
                                    ),
                                }
                                for block in page.blocks
                            ],
                        }
                        for page in parsed.pages
                    ],
                }
            )
    write_json(
        target_dir / "materials_blocks.json",
        {
            "dataset_id": dataset_id,
            "generated_at": utc_now(),
            "note": "仅包含 annotation_text_commit_allowed=true 的材料冻结解析块；供盲标前端本地展示，不含检索分数/排名。",
            "documents": snapshot_docs,
        },
    )

    # Query list.
    query_lines = [
        f"# {dataset_id} 盲标 query 清单",
        "",
        f"- query 数：{len(queries)}",
        f"- 材料池文档数：{len(document_ids)}（{', '.join(document_ids)}）",
        "- 本清单不包含任何检索候选、分数或排名。",
        "",
        "| query_id | category | mandatory | requirement_text | source_page | expected_material_types | annotation_status |",
        "|---|---|---|---|---:|---|---|",
    ]
    for query in queries:
        req_text = query["requirement_text"].replace("|", "\\|").replace("\n", " ")
        query_lines.append(
            f"| `{query['query_id']}` | {query['category']} | {query['mandatory']} | "
            f"{req_text} | {query['source_page_number']} | "
            f"{', '.join(query['expected_material_types'])} | "
            f"{query['annotation_status']} |"
        )
    query_lines.append("")
    (target_dir / "query_list.md").write_text("\n".join(query_lines), encoding="utf-8")

    # Identical blank worksheets for A and B.
    _write_csv(target_dir / "worksheet_A.csv", queries, document_ids)
    _write_csv(target_dir / "worksheet_B.csv", queries, document_ids)

    # Pool completeness template for no-evidence claims.
    pool_rows = [
        {
            "query_id": query["query_id"],
            "pool_status": "",
            "pool_document_ids": query.get("pool_document_ids", document_ids),
            "pool_frozen_at": query.get("pool_frozen_at"),
            "annotator_ids": [],
            "adjudicator_id": "",
            "adjudication_note": "",
        }
        for query in queries
    ]
    write_jsonl(target_dir / "pool_review_template.jsonl", pool_rows)

    instructions = f"""# {dataset_id} 双人盲标说明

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
/home/blue/anaconda3/envs/tendermind/bin/python \
  evaluation/retrieval/annotation_app/server.py --host 0.0.0.0 --port 8090
```

启动后终端会打印标注员 A、标注员 B 和仲裁者三个链接，把对应链接发给同学即可远程填写。
数据保存在本地 SQLite，刷新或重启不丢失。

## 完成后的自动检查

```bash
python evaluation/retrieval/tools/compute_agreement.py \\
  --annotator-a <path/to/worksheet_A.csv> \\
  --annotator-b <path/to/worksheet_B.csv> \\
  --output <agreement.json>
```

建议门槛：关键证据存在性原始一致率 ≥ 90%；相关性等级加权 Cohen's kappa ≥ 0.70；
证据 document/page 定位一致率 ≥ 95%。未达标时先修订口径并重标争议类别，不以多数票掩盖规范歧义。
"""
    (target_dir / "README.md").write_text(instructions, encoding="utf-8")
    return target_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DATASETS_DIR / "retrieval_pilot_v0",
    )
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        target = generate_worksheets(
            args.dataset, blocks_dir=args.blocks_dir, output_dir=args.output
        )
    except (DatasetError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Blind worksheets written to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
