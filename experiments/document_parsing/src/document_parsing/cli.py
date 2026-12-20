from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .common import DocumentParsingError, write_json_atomic
from .pdfplumber_parser import parse_pdf as parse_with_pdfplumber
from .pymupdf_parser import parse_pdf as parse_with_pymupdf

PARSERS = {
    "pymupdf": parse_with_pymupdf,
    "pdfplumber": parse_with_pdfplumber,
}


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="document-parsing",
        description=(
            "Parse a local PDF into a stable page-level JSON contract, with "
            "physical page numbers, warnings and table extraction."
        ),
    )
    parser.add_argument("input_pdf", type=Path, help="Path to a local PDF file")
    parser.add_argument(
        "output_dir",
        type=Path,
        help="Directory for the generated JSON file",
    )
    parser.add_argument(
        "--parser",
        choices=sorted(PARSERS),
        default="pymupdf",
        help="Parser backend to use (default: pymupdf)",
    )
    parser.add_argument(
        "--document-id",
        default=None,
        help="Stable document ID in the output (default: input file stem)",
    )
    parser.add_argument(
        "--document-type",
        default="tender_document",
        help="document_type value in the output (default: tender_document)",
    )
    parser.add_argument(
        "--output-name",
        default=None,
        help="Output JSON file name (default: <input stem>.json)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)

    input_path: Path = args.input_pdf
    output_dir: Path = args.output_dir
    output_name = args.output_name or f"{input_path.stem}.json"
    if not output_name.endswith(".json"):
        output_name = f"{output_name}.json"
    output_path = output_dir / output_name

    document_id = args.document_id or input_path.stem
    parse_func = PARSERS[args.parser]
    try:
        result = parse_func(
            input_path,
            document_id=document_id,
            document_type=args.document_type,
        )
        write_json_atomic(output_path, result)
    except DocumentParsingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write output ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1

    print(
        f"parsed {input_path} with {args.parser}: "
        f"{result['page_count']} page(s), {len(result['warnings'])} top-level warning(s) "
        f"-> {output_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
