#!/usr/bin/env python3
"""CLI export: write reviewer-adjudicated results back into a dataset.

Examples:
    python evaluation/retrieval/annotation_app/export_annotations.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
      --db data/tmp/annotation_app/annotations.db

    # actually overwrite judgments.jsonl / queries.jsonl / manifest.json
    python evaluation/retrieval/annotation_app/export_annotations.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0 \
      --db data/tmp/annotation_app/annotations.db --write
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dataset_loader import (
    DEFAULT_DATASET_DIR,
    AnnotationError,
    load_annotation_dataset,
)
from exporter import build_export_payload, write_export_payload
from storage import AnnotationStore

REPO_ROOT = HERE.parents[2]
DEFAULT_DB_PATH = REPO_ROOT / "data" / "tmp" / "annotation_app" / "annotations.db"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--worksheet-dir", type=Path, default=None)
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument(
        "--write",
        action="store_true",
        help="overwrite dataset manifest/queries/judgments files (default: dry run)",
    )
    parser.add_argument(
        "--require-complete",
        action="store_true",
        help="return exit code 2 when some queries are not fully adjudicated",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if not args.db.is_file():
        print(f"ERROR: annotation database not found: {args.db}", file=sys.stderr)
        return 1
    try:
        dataset = load_annotation_dataset(
            args.dataset,
            worksheet_dir=args.worksheet_dir,
            blocks_dir=args.blocks_dir,
        )
        store = AnnotationStore(args.db)
        payload = build_export_payload(dataset, store)
    except AnnotationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    summary = {
        "dataset_id": payload["dataset_id"],
        "stats": payload["stats"],
        "complete_query_ids": payload["complete_query_ids"],
        "incomplete_queries": payload["incomplete_queries"],
    }
    if args.write:
        write_export_payload(Path(dataset["dataset_dir"]), payload)
        summary["written_to"] = dataset["dataset_dir"]
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        stats = payload["stats"]
        print(
            f"dataset={payload['dataset_id']} complete_queries={stats['complete_queries']}/"
            f"{stats['total_queries']} adjudicated_judgments={stats['adjudicated_judgments']}"
        )
        if payload["incomplete_queries"]:
            print("incomplete:", json.dumps(payload["incomplete_queries"], ensure_ascii=False))
        if args.write:
            print(f"written to {dataset['dataset_dir']}")
            print(
                "next: python evaluation/retrieval/tools/validate_dataset.py "
                f"--dataset {dataset['dataset_dir']}"
            )
    if args.require_complete and payload["incomplete_queries"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
