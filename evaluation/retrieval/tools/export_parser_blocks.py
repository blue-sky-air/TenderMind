#!/usr/bin/env python3
"""Export frozen local pdfplumber blocks for a retrieval dataset.

The parsed output is written to an ignored local cache
(``data/tmp/retrieval/<dataset_id>/blocks`` by default). It is never written
into the dataset directory, so real PDF full text stays out of Git.

Usage (from repository root):
    /path/to/tendermind/python evaluation/retrieval/tools/export_parser_blocks.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATASETS_DIR,
    DatasetError,
    compute_parser_profile,
    default_blocks_dir,
    load_json,
    load_jsonl,
    parse_pdf_document,
    resolve_local_path,
    utc_now,
    write_json,
)


def export_dataset_blocks(
    dataset_dir: Path,
    *,
    blocks_dir: Path | None = None,
    skip_missing: bool = False,
) -> dict[str, Any]:
    manifest = load_json(dataset_dir / "manifest.json")
    documents = load_jsonl(dataset_dir / "documents.jsonl")
    profile = compute_parser_profile()
    declared_profiles = manifest.get("parser_profiles", [])
    matches_profile = any(
        item.get("provider") == profile["provider"]
        and item.get("version") == profile["version"]
        and item.get("config_hash") == profile["config_hash"]
        for item in declared_profiles
        if isinstance(item, dict)
    )
    if not matches_profile:
        raise DatasetError(
            "manifest parser_profiles do not match the current local parser profile "
            f"{profile['provider']}/{profile['version']} config_hash={profile['config_hash']}"
        )

    dataset_id = manifest["dataset_id"]
    target_dir = blocks_dir or default_blocks_dir(dataset_id)
    target_dir.mkdir(parents=True, exist_ok=True)

    summary_docs: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for doc in documents:
        doc_id = doc["document_id"]
        local_path = resolve_local_path(doc["local_path"])
        cache_path = target_dir / f"{doc_id}.json"
        if not local_path.is_file():
            if skip_missing:
                skipped.append({"document_id": doc_id, "reason": "pdf_not_found"})
                continue
            raise DatasetError(f"document {doc_id}: PDF not found: {local_path}")
        parsed = parse_pdf_document(doc)
        payload = parsed.model_dump(mode="json")
        write_json(cache_path, payload)
        block_types = Counter(
            block.block_type for page in parsed.pages for block in page.blocks
        )
        warning_codes = Counter(
            warning.code for warning in parsed.warnings
        )
        summary_docs.append(
            {
                "document_id": doc_id,
                "document_role": doc["document_role"],
                "local_path": doc["local_path"],
                "sha256": doc["sha256"],
                "page_count": parsed.page_count,
                "block_count": sum(block_types.values()),
                "block_types": dict(sorted(block_types.items())),
                "needs_ocr_pages": [
                    page.page_number for page in parsed.pages if page.needs_ocr
                ],
                "document_warning_codes": sorted(warning_codes),
                "parser": {
                    "provider": parsed.parser.provider,
                    "version": parsed.parser.version,
                    "mode": parsed.parser.mode,
                    "external_processing_used": parsed.parser.external_processing_used,
                },
                "cache_file": str(cache_path),
            }
        )

    summary = {
        "dataset_id": dataset_id,
        "exported_at": utc_now(),
        "parser_profile": profile,
        "blocks_dir": str(target_dir),
        "documents": summary_docs,
        "skipped": skipped,
    }
    write_json(target_dir / "_export_summary.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DATASETS_DIR / "retrieval_pilot_v0",
    )
    parser.add_argument("--blocks-dir", type=Path, default=None)
    parser.add_argument(
        "--skip-missing",
        action="store_true",
        help="skip documents whose local PDF is unavailable (hash/quote checks then skip)",
    )
    args = parser.parse_args(argv)

    try:
        summary = export_dataset_blocks(
            args.dataset,
            blocks_dir=args.blocks_dir,
            skip_missing=args.skip_missing,
        )
    except (DatasetError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(
        f"Exported {len(summary['documents'])} documents to {summary['blocks_dir']} "
        f"(skipped={len(summary['skipped'])})"
    )
    print(f"parser_profile={summary['parser_profile']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
