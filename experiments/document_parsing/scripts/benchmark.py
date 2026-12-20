#!/usr/bin/env python3
"""Measure local parse time and peak RSS on the synthetic fixtures.

Each parser/fixture run executes in a fresh Python subprocess so imports and
peak memory do not leak between measurements. This is a small technical spike
on synthetic fixtures, not a production benchmark.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TASK_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = TASK_DIR / "src"
FIXTURES_DIR = TASK_DIR / "fixtures"
DEFAULT_OUTPUT = TASK_DIR / "outputs" / "benchmark_results.json"

CHILD_CODE = r"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
parser_name = sys.argv[2]
input_path = Path(sys.argv[3])
output_path = Path(sys.argv[4])

import resource

if parser_name == "pymupdf":
    from document_parsing.pymupdf_parser import parse_pdf
else:
    from document_parsing.pdfplumber_parser import parse_pdf
from document_parsing.common import write_json_atomic

start = time.perf_counter()
payload = parse_pdf(input_path, document_id="benchmark", document_type="tender_document")
write_json_atomic(output_path, payload)
elapsed = time.perf_counter() - start
rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print("BENCH_JSON:" + json.dumps({
    "parse_seconds": elapsed,
    "peak_rss_kb": rss_kb,
    "parser_name": payload["parser"]["name"],
    "parser_version": payload["parser"]["version"],
    "page_count": payload["page_count"],
}))
"""


def run_once(parser_name: str, input_path: Path, tmp_dir: Path) -> dict:
    output_path = tmp_dir / f"{input_path.stem}.{parser_name}.json"
    env = os.environ.copy()
    started = time.perf_counter()
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD_CODE,
            str(SRC_DIR),
            parser_name,
            str(input_path),
            str(output_path),
        ],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    process_wall = time.perf_counter() - started
    if proc.returncode != 0:
        raise RuntimeError(
            f"benchmark child failed ({parser_name}, {input_path.name}): {proc.stderr}"
        )
    marker_line = next(
        line for line in proc.stdout.splitlines() if line.startswith("BENCH_JSON:")
    )
    metrics = json.loads(marker_line.removeprefix("BENCH_JSON:"))
    metrics["process_wall_seconds"] = process_wall
    return metrics


def summarize(values: list[float]) -> dict:
    return {
        "median": round(statistics.median(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    fixtures = [
        FIXTURES_DIR / "synthetic_tender_clean.pdf",
        FIXTURES_DIR / "synthetic_scanned_and_empty.pdf",
    ]
    parsers = ["pymupdf", "pdfplumber"]

    results = []
    with tempfile.TemporaryDirectory(prefix="exp03_bench_") as tmp_name:
        tmp_dir = Path(tmp_name)
        for parser_name in parsers:
            for fixture in fixtures:
                # Warm-up run, not included in statistics.
                run_once(parser_name, fixture, tmp_dir)
                runs = [
                    run_once(parser_name, fixture, tmp_dir) for _ in range(args.repeats)
                ]
                results.append(
                    {
                        "parser": parser_name,
                        "parser_version": runs[0]["parser_version"],
                        "fixture": fixture.name,
                        "fixture_size_bytes": fixture.stat().st_size,
                        "page_count": runs[0]["page_count"],
                        "repeats": args.repeats,
                        "parse_seconds": summarize(
                            [run["parse_seconds"] for run in runs]
                        ),
                        "process_wall_seconds": summarize(
                            [run["process_wall_seconds"] for run in runs]
                        ),
                        "peak_rss_mb": summarize(
                            [run["peak_rss_kb"] / 1024 for run in runs]
                        ),
                        "runs": [
                            {
                                "parse_seconds": round(run["parse_seconds"], 4),
                                "process_wall_seconds": round(
                                    run["process_wall_seconds"], 4
                                ),
                                "peak_rss_kb": run["peak_rss_kb"],
                            }
                            for run in runs
                        ],
                    }
                )

    output = {
        "measured_at": "2026-12-20",
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_count": os.cpu_count(),
            "measurement": (
                "Fresh Python subprocess per run; timer covers parse_pdf() plus "
                "atomic JSON write inside the measured process, excluding "
                "interpreter startup and imports; peak RSS is ru_maxrss of that child."
            ),
            "scope": (
                "Synthetic fixtures only (2 PDFs x 3 pages each); excludes real "
                "tender documents, large files, OCR and concurrent workloads."
            ),
        },
        "fixtures": [
            {
                "name": path.name,
                "size_bytes": path.stat().st_size,
                "pages": 3,
            }
            for path in fixtures
        ],
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {args.output}")
    for item in results:
        print(
            f"{item['parser']:10s} {item['fixture']:36s} "
            f"parse median={item['parse_seconds']['median']*1000:.1f} ms "
            f"process wall median={item['process_wall_seconds']['median']*1000:.1f} ms "
            f"peak RSS median={item['peak_rss_mb']['median']:.1f} MB"
        )


if __name__ == "__main__":
    main()
