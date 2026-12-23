#!/usr/bin/env python3
"""Validate a P0 retrieval evaluation dataset.

Usage (from repository root):
    python evaluation/retrieval/tools/validate_dataset.py \
      --dataset evaluation/retrieval/datasets/retrieval_pilot_v0

Checks:
- JSON Schema structure for manifest / queries / judgments / splits;
- ID uniqueness, manifest counts and frozen parser profile;
- document hashes, roles, material types and per-document license metadata;
- query source page/block/quote grounding against the frozen parser output;
- judgment page/block/quote grounding and span alignment;
- split leakage by tender project / synthetic template / OCR variant group;
- no-evidence query pool closure and adjudication fields.

Full parsed text is read from ``data/tmp/retrieval/<dataset_id>/blocks`` when
present, or parsed locally on demand from the PDF. Real PDFs are never written
into the dataset by this script.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    DATASETS_DIR,
    SCHEMA_DIR,
    DatasetError,
    compute_parser_profile,
    default_blocks_dir,
    load_json,
    load_jsonl,
    load_parsed_document,
    norm_ws,
    resolve_local_path,
    sha256_file,
)

REQUIRED_FILES = (
    "manifest.json",
    "queries.jsonl",
    "documents.jsonl",
    "judgments.jsonl",
    "splits.json",
    "disagreements.jsonl",
    "exclusions.jsonl",
)
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")
DOCUMENT_REQUIRED_FIELDS = (
    "document_id",
    "project_id",
    "document_role",
    "material_type",
    "title",
    "file_name",
    "local_path",
    "sha256",
    "page_count",
    "data_origin",
    "synthetic",
    "public_source_url",
    "original_license",
    "can_local_view_by_named_reviewers",
    "external_provider_allowed",
    "annotation_text_commit_allowed",
    "license_note",
    "template_group_id",
    "ocr_variant_group_id",
)
MATERIAL_TYPES = {
    "business_license",
    "qualification_certificate",
    "certification",
    "project_experience",
    "personnel_certificate",
    "financial_document",
    "technical_document",
    "credit_record",
    "tax_social_security",
    "other",
}
DATA_ORIGINS = {"public_real", "synthetic", "user_upload"}
DOCUMENT_ROLES = {"tender", "enterprise_material"}
EXCLUSION_ITEM_TYPES = {"query", "document", "judgment"}
DISAGREEMENT_RESOLUTIONS = {"open", "resolved", "uncertain"}


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "errors": self.errors,
            "warnings": self.warnings,
            "stats": self.stats,
        }


class DatasetValidator:
    def __init__(
        self,
        dataset_dir: Path,
        *,
        blocks_dir: Path | None = None,
        allow_missing_blocks: bool = False,
    ) -> None:
        self.dataset_dir = dataset_dir.resolve()
        self.blocks_dir = blocks_dir
        self.allow_missing_blocks = allow_missing_blocks
        self.result = ValidationResult()
        self.schemas: dict[str, dict[str, Any]] = {}
        self.manifest: dict[str, Any] = {}
        self.queries: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []
        self.judgments: list[dict[str, Any]] = []
        self.splits: dict[str, Any] = {}
        self.exclusions: list[dict[str, Any]] = []
        self.disagreements: list[dict[str, Any]] = []
        self.docs_by_id: dict[str, dict[str, Any]] = {}
        self.queries_by_id: dict[str, dict[str, Any]] = {}
        self.parsed_docs: dict[str, Any] = {}
        self._schema_checked: dict[tuple[str, int], bool] = {}

    # ------------------------------------------------------------------ utils
    def error(self, message: str) -> None:
        self.result.errors.append(message)

    def warn(self, message: str) -> None:
        self.result.warnings.append(message)

    def _load_schema(self, name: str) -> dict[str, Any]:
        if name not in self.schemas:
            self.schemas[name] = load_json(SCHEMA_DIR / name)
        return self.schemas[name]

    def _schema_validate(self, schema_name: str, instance: Any, label: str) -> bool:
        try:
            import jsonschema
        except ImportError as exc:  # pragma: no cover - dev dependency is installed
            self.error("jsonschema is required for schema validation")
            raise DatasetError("jsonschema is required") from exc
        schema = self._load_schema(schema_name)
        validator = jsonschema.Draft202012Validator(
            schema,
            format_checker=jsonschema.FormatChecker(),
        )
        errors = sorted(validator.iter_errors(instance), key=lambda item: list(item.path))
        for item in errors:
            where = ".".join(str(part) for part in item.path) or "<root>"
            self.error(f"{label}: schema error at {where}: {item.message}")
        return not errors

    def _load_json_required(self, name: str) -> Any | None:
        path = self.dataset_dir / name
        if not path.is_file():
            self.error(f"missing required file: {name}")
            return None
        try:
            return load_json(path)
        except Exception as exc:  # noqa: BLE001
            self.error(f"{name}: cannot parse JSON: {exc}")
            return None

    def _load_jsonl_required(self, name: str) -> list[dict[str, Any]]:
        path = self.dataset_dir / name
        if not path.is_file():
            self.error(f"missing required file: {name}")
            return []
        try:
            return load_jsonl(path)
        except DatasetError as exc:
            self.error(str(exc))
            return []

    # --------------------------------------------------------------- top-level
    def validate(self) -> ValidationResult:
        if not self.dataset_dir.is_dir():
            self.error(f"dataset directory not found: {self.dataset_dir}")
            return self.result

        for required in REQUIRED_FILES:
            if not (self.dataset_dir / required).is_file():
                self.error(f"missing required file: {required}")

        manifest = self._load_json_required("manifest.json")
        if isinstance(manifest, dict):
            self.manifest = manifest
            self._schema_validate("manifest.schema.json", manifest, "manifest.json")
        elif manifest is not None:
            self.error("manifest.json: top-level value must be an object")

        raw_queries = self._load_jsonl_required("queries.jsonl")
        for index, row in enumerate(raw_queries, start=1):
            if self._schema_validate(
                "queries.schema.json", row, f"queries.jsonl:{index}"
            ):
                self.queries.append(row)

        raw_documents = self._load_jsonl_required("documents.jsonl")
        for index, row in enumerate(raw_documents, start=1):
            self._validate_document_record(row, f"documents.jsonl:{index}")
        self.documents = raw_documents

        splits = self._load_json_required("splits.json")
        if isinstance(splits, dict):
            self.splits = splits
            if self._schema_validate("splits.schema.json", splits, "splits.json"):
                pass

        raw_judgments = self._load_jsonl_required("judgments.jsonl")
        for index, row in enumerate(raw_judgments, start=1):
            if self._schema_validate(
                "judgments.schema.json", row, f"judgments.jsonl:{index}"
            ):
                self.judgments.append(row)

        self.exclusions = self._load_jsonl_required("exclusions.jsonl")
        self.disagreements = self._load_jsonl_required("disagreements.jsonl")

        self._index_documents()
        self._load_parsed_documents()
        self._validate_queries()
        self._validate_judgments()
        self._validate_splits()
        self._validate_metadata_rows()
        self._validate_counts()
        self._validate_manifest_relations()
        return self.result

    # -------------------------------------------------------------- documents
    def _validate_document_record(self, row: dict[str, Any], label: str) -> None:
        missing = [name for name in DOCUMENT_REQUIRED_FIELDS if name not in row]
        if missing:
            self.error(f"{label}: missing document fields: {', '.join(missing)}")
            return
        doc_id = row.get("document_id")
        if not isinstance(doc_id, str) or not doc_id:
            self.error(f"{label}: document_id must be a non-empty string")
        role = row.get("document_role")
        if role not in DOCUMENT_ROLES:
            self.error(f"{label}: invalid document_role {role!r}")
        material_type = row.get("material_type")
        if role == "tender" and material_type is not None:
            self.error(f"{label}: tender document must have material_type=null")
        if role == "enterprise_material" and material_type not in MATERIAL_TYPES:
            self.error(f"{label}: enterprise_material requires a valid material_type")
        if material_type is not None and material_type not in MATERIAL_TYPES:
            self.error(f"{label}: invalid material_type {material_type!r}")
        origin = row.get("data_origin")
        if origin not in DATA_ORIGINS:
            self.error(f"{label}: invalid data_origin {origin!r}")
        if not isinstance(row.get("synthetic"), bool):
            self.error(f"{label}: synthetic must be boolean")
        if origin == "synthetic" and row.get("synthetic") is not True:
            self.error(f"{label}: synthetic data_origin requires synthetic=true")
        if not isinstance(row.get("page_count"), int) or row["page_count"] < 1:
            self.error(f"{label}: page_count must be an integer >= 1")
        sha = row.get("sha256")
        if not isinstance(sha, str) or not HEX_SHA256.match(sha):
            self.error(f"{label}: sha256 must be 64 lowercase hex characters")
        for flag in (
            "can_local_view_by_named_reviewers",
            "external_provider_allowed",
            "annotation_text_commit_allowed",
        ):
            if not isinstance(row.get(flag), bool):
                self.error(f"{label}: {flag} must be boolean")
        for text_field in ("title", "file_name", "local_path", "original_license", "license_note"):
            if not isinstance(row.get(text_field), str) or not row[text_field].strip():
                self.error(f"{label}: {text_field} must be a non-empty string")
        if not isinstance(row.get("public_source_url"), (str, type(None))):
            self.error(f"{label}: public_source_url must be string or null")
        for group_field in ("template_group_id", "ocr_variant_group_id"):
            if not isinstance(row.get(group_field), (str, type(None))):
                self.error(f"{label}: {group_field} must be string or null")

    def _index_documents(self) -> None:
        seen: set[str] = set()
        for row in self.documents:
            doc_id = row.get("document_id")
            if not isinstance(doc_id, str):
                continue
            if doc_id in seen:
                self.error(f"documents.jsonl: duplicate document_id {doc_id}")
            seen.add(doc_id)
            self.docs_by_id[doc_id] = row

    def _load_parsed_documents(self) -> None:
        dataset_id = self.manifest.get("dataset_id")
        blocks_dir = self.blocks_dir
        if blocks_dir is None and isinstance(dataset_id, str):
            blocks_dir = default_blocks_dir(dataset_id)
        for doc_id, row in self.docs_by_id.items():
            # Verify PDF hash when the local original is present, even if cache exists.
            local_path = resolve_local_path(row["local_path"])
            if local_path.is_file():
                actual = sha256_file(local_path)
                if actual != row["sha256"]:
                    self.error(
                        f"documents.jsonl: {doc_id} sha256 mismatch "
                        f"(record={row['sha256']}, file={actual})"
                    )
            try:
                parsed = load_parsed_document(row, blocks_dir)
            except (FileNotFoundError, DatasetError) as exc:
                if self.allow_missing_blocks:
                    self.warn(f"document {doc_id}: block verification skipped: {exc}")
                    continue
                self.error(f"document {doc_id}: cannot load frozen parser blocks: {exc}")
                continue
            if parsed.document_id != doc_id:
                self.error(
                    f"document {doc_id}: frozen parse document_id is {parsed.document_id!r}"
                )
            if parsed.page_count != row["page_count"]:
                self.error(
                    f"document {doc_id}: parsed page_count {parsed.page_count} != "
                    f"document record {row['page_count']}"
                )
            profile = compute_parser_profile()
            if parsed.parser.provider != profile["provider"] or (
                parsed.parser.version != profile["version"]
            ):
                self.error(
                    f"document {doc_id}: parsed profile {parsed.parser.provider}/"
                    f"{parsed.parser.version} does not match current profile "
                    f"{profile['provider']}/{profile['version']}"
                )
            self.parsed_docs[doc_id] = parsed

    # ----------------------------------------------------------------- queries
    def _project_material_pool(self, project_id: str) -> list[str]:
        return sorted(
            doc_id
            for doc_id, row in self.docs_by_id.items()
            if row.get("project_id") == project_id
            and row.get("document_role") == "enterprise_material"
        )

    def _verify_span(
        self,
        *,
        label: str,
        parsed_doc: Any,
        page_number: int,
        block_ids: list[str],
        quote: str,
    ) -> None:
        if parsed_doc is None:
            return
        if not isinstance(page_number, int) or page_number < 1 or page_number > parsed_doc.page_count:
            self.error(f"{label}: page_number {page_number!r} out of range")
            return
        page = next(
            (item for item in parsed_doc.pages if item.page_number == page_number),
            None,
        )
        if page is None:
            self.error(f"{label}: page {page_number} not found in parsed document")
            return
        if not isinstance(block_ids, list) or not block_ids:
            self.error(f"{label}: block_ids must be a non-empty list")
            return
        if len(set(block_ids)) != len(block_ids):
            self.error(f"{label}: block_ids contain duplicates")
            return
        block_index = {block.block_id: index for index, block in enumerate(page.blocks)}
        missing = [block_id for block_id in block_ids if block_id not in block_index]
        if missing:
            self.error(f"{label}: block_ids not found on page {page_number}: {missing}")
            return
        indices = [block_index[block_id] for block_id in block_ids]
        if indices != sorted(indices):
            self.error(f"{label}: block_ids are not in reading order")
            return
        if indices != list(range(indices[0], indices[-1] + 1)):
            self.error(f"{label}: block_ids must be contiguous on page {page_number}")
            return
        referenced_text = "".join(
            block.text for block in page.blocks[indices[0] : indices[-1] + 1]
        )
        target = norm_ws(quote)
        if not target:
            self.error(f"{label}: quote is empty after whitespace normalization")
        elif target not in norm_ws(referenced_text):
            self.error(
                f"{label}: quote is not a contiguous substring of referenced blocks "
                f"on page {page_number}"
            )

    def _validate_queries(self) -> None:
        seen: set[str] = set()
        group_projects: dict[str, tuple[str, str]] = {}
        for row in self.queries:
            query_id = row["query_id"]
            label = f"query {query_id}"
            if query_id in seen:
                self.error(f"queries.jsonl: duplicate query_id {query_id}")
            seen.add(query_id)
            self.queries_by_id[query_id] = row
            project_id = row["project_id"]
            tender_id = row["tender_document_id"]
            tender = self.docs_by_id.get(tender_id)
            if tender is None:
                self.error(f"{label}: tender_document_id {tender_id!r} not in documents")
            else:
                if tender.get("document_role") != "tender":
                    self.error(f"{label}: {tender_id} is not a tender document")
                if tender.get("project_id") != project_id:
                    self.error(f"{label}: tender document belongs to another project")
                if tender.get("sha256") != row["tender_sha256"]:
                    self.error(f"{label}: tender_sha256 does not match tender document")
            pool = self._project_material_pool(project_id)
            if not pool:
                self.error(f"{label}: project {project_id} has no enterprise materials")
            if "pool_document_ids" in row:
                declared = row["pool_document_ids"]
                if len(set(declared)) != len(declared):
                    self.error(f"{label}: pool_document_ids contains duplicates")
                if set(declared) != set(pool):
                    self.error(
                        f"{label}: pool_document_ids must equal the frozen project "
                        f"material pool {pool}"
                    )
            status = row.get("annotation_status")
            if status in {"adjudicated", "generated"}:
                if not row.get("annotator_ids"):
                    self.error(f"{label}: {status} query requires annotator_ids")
                if not row.get("reviewer_id"):
                    self.error(f"{label}: {status} query requires reviewer_id")
            if status == "generated" and self.manifest.get("label_provenance") not in {
                "synthetic_generator",
                "mixed",
            }:
                self.warn(
                    f"{label}: annotation_status=generated but manifest "
                    "label_provenance is not synthetic_generator/mixed"
                )
            if row.get("pool_status") == "no_relevant_evidence_in_pool":
                if "pool_document_ids" not in row:
                    self.error(f"{label}: no-evidence query requires pool_document_ids")
                elif set(row["pool_document_ids"]) != set(pool):
                    self.error(f"{label}: no-evidence pool must equal project material pool")
                min_annotators = 1 if status == "generated" else 2
                if len(row.get("annotator_ids", [])) < min_annotators:
                    self.error(
                        f"{label}: no-evidence query requires at least "
                        f"{min_annotators} annotator_ids"
                    )
                if not row.get("adjudicator_id"):
                    self.error(f"{label}: no-evidence query requires adjudicator_id")
                if not row.get("pool_frozen_at"):
                    self.error(f"{label}: no-evidence query requires pool_frozen_at")
                if not row.get("adjudication_note"):
                    self.error(f"{label}: no-evidence query requires adjudication_note")

            group_id = row["query_group_id"]
            group_key = (project_id, tender_id)
            if group_id in group_projects and group_projects[group_id] != group_key:
                self.error(
                    f"{label}: query_group_id {group_id!r} crosses project/tender boundaries"
                )
            group_projects[group_id] = group_key

            tender_parsed = self.parsed_docs.get(tender_id)
            if tender_parsed is None and not self.allow_missing_blocks:
                # Already reported at load time; avoid duplicate noise.
                pass
            else:
                self._verify_span(
                    label=f"{label} source",
                    parsed_doc=tender_parsed,
                    page_number=row["source_page_number"],
                    block_ids=row["source_block_ids"],
                    quote=row["source_text"],
                )

    # --------------------------------------------------------------- judgments
    def _validate_judgments(self) -> None:
        for index, row in enumerate(self.judgments, start=1):
            label = f"judgments.jsonl:{index} ({row.get('query_id')}/{row.get('evidence_group_id')})"
            query = self.queries_by_id.get(row["query_id"])
            if query is None:
                self.error(f"{label}: unknown query_id {row['query_id']!r}")
            doc = self.docs_by_id.get(row["document_id"])
            if doc is None:
                self.error(f"{label}: unknown document_id {row['document_id']!r}")
                continue
            if row["document_sha256"] != doc["sha256"]:
                self.error(f"{label}: document_sha256 does not match document record")
            if doc.get("document_role") != "enterprise_material":
                self.error(f"{label}: judgments must reference enterprise materials")
            if query is not None:
                if doc.get("project_id") != query["project_id"]:
                    self.error(f"{label}: judged document belongs to another project")
                if "pool_document_ids" in query and row["document_id"] not in query["pool_document_ids"]:
                    self.error(f"{label}: judged document is outside the frozen query pool")
            grade = row["relevance_grade"]
            if grade >= 1 and not row["spans"]:
                self.error(f"{label}: relevance_grade {grade} requires at least one span")
            if grade == 0 and not row.get("negative_reason"):
                self.error(f"{label}: relevance_grade 0 requires negative_reason")
            parsed_doc = self.parsed_docs.get(row["document_id"])
            for span_index, span in enumerate(row["spans"], start=1):
                self._verify_span(
                    label=f"{label} span {span_index}",
                    parsed_doc=parsed_doc,
                    page_number=span["page_number"],
                    block_ids=span["block_ids"],
                    quote=span["quote"],
                )
                if span["span_type"] in {"table_row", "table_cells"} and parsed_doc:
                    page = next(
                        (
                            item
                            for item in parsed_doc.pages
                            if item.page_number == span["page_number"]
                        ),
                        None,
                    )
                    if page is not None:
                        blocks = {block.block_id: block for block in page.blocks}
                        if not any(
                            blocks.get(block_id) is not None
                            and blocks[block_id].block_type == "table"
                            for block_id in span["block_ids"]
                        ):
                            self.warn(
                                f"{label} span {span_index}: table span_type references "
                                "no table block"
                            )
            if (
                query is not None
                and query.get("pool_status") == "no_relevant_evidence_in_pool"
                and grade >= 2
            ):
                self.error(f"{label}: no-evidence query cannot have grade {grade} judgment")

        # Auto-generated gold labels must be explicitly marked; do not let them
        # masquerade as human-adjudicated judgments.
        if self.manifest.get("label_provenance") == "synthetic_generator":
            for index, row in enumerate(self.judgments, start=1):
                if row.get("label_source") != "synthetic_generator":
                    self.error(
                        f"judgments.jsonl:{index}: label_provenance=synthetic_generator "
                        "requires label_source=synthetic_generator"
                    )

        # Same evidence group must stay within one query and one document item set.
        group_docs: dict[tuple[str, str], set[str]] = defaultdict(set)
        for row in self.judgments:
            group_docs[(row["query_id"], row["evidence_group_id"])].add(row["document_id"])
        self.result.stats["evidence_groups"] = len(group_docs)
        self.result.stats["multi_document_groups"] = sum(
            1 for docs in group_docs.values() if len(docs) > 1
        )

    # ------------------------------------------------------------------ splits
    def _validate_splits(self) -> None:
        if not self.splits:
            return
        dataset_id = self.manifest.get("dataset_id")
        if self.splits.get("dataset_id") != dataset_id:
            self.error("splits.json: dataset_id does not match manifest")
        method = self.splits.get("split_method")
        if method != self.manifest.get("split_method"):
            self.error("splits.json: split_method does not match manifest")
        if method == "pilot_single_project" and self.splits.get("split_status") != (
            "pilot_single_project_not_statistically_independent"
        ):
            self.error(
                "splits.json: pilot_single_project must use "
                "split_status=pilot_single_project_not_statistically_independent"
            )
        assignments = self.splits.get("assignments", {})
        project_map = assignments.get("project", {})
        template_map = assignments.get("template_group", {})
        ocr_map = assignments.get("ocr_variant_group", {})

        known_projects = {
            row["project_id"] for row in self.documents
        } | {row["project_id"] for row in self.queries}
        for project_id in sorted(known_projects):
            if project_id not in project_map:
                self.error(f"splits.json: project {project_id!r} has no split assignment")
        for project_id in project_map:
            if project_id not in known_projects:
                self.warn(f"splits.json: unused project assignment {project_id!r}")

        for doc in self.documents:
            doc_id = doc.get("document_id")
            template_group = doc.get("template_group_id")
            if template_group and template_group not in template_map:
                self.error(
                    f"splits.json: template_group {template_group!r} for {doc_id} "
                    "has no split assignment"
                )
            ocr_group = doc.get("ocr_variant_group_id")
            if ocr_group and ocr_group not in ocr_map:
                self.error(
                    f"splits.json: ocr_variant_group {ocr_group!r} for {doc_id} "
                    "has no split assignment"
                )
            if (
                doc.get("project_id") in project_map
                and template_group in template_map
                and project_map[doc["project_id"]] != template_map[template_group]
            ):
                self.error(
                    f"splits.json: leakage between project {doc['project_id']!r} "
                    f"and template_group {template_group!r} for {doc_id}"
                )
            if (
                doc.get("project_id") in project_map
                and ocr_group in ocr_map
                and project_map[doc["project_id"]] != ocr_map[ocr_group]
            ):
                self.error(
                    f"splits.json: leakage between project {doc['project_id']!r} "
                    f"and ocr_variant_group {ocr_group!r} for {doc_id}"
                )

        if self.manifest.get("status") == "pilot":
            assigned_splits = set(project_map.values()) | set(template_map.values()) | set(
                ocr_map.values()
            )
            if assigned_splits and assigned_splits != {"pilot"}:
                self.error("splits.json: pilot dataset must assign all groups to 'pilot'")

        folds = self.splits.get("folds")
        if folds:
            seen_projects: set[str] = set()
            for fold in folds:
                for project_id in fold["project_ids"]:
                    if project_id in seen_projects:
                        self.error(
                            f"splits.json: project {project_id!r} appears in multiple folds"
                        )
                    seen_projects.add(project_id)

    # ------------------------------------------------------ metadata jsons/md
    def _validate_metadata_rows(self) -> None:
        for index, row in enumerate(self.exclusions, start=1):
            label = f"exclusions.jsonl:{index}"
            for field_name in ("item_type", "item_id", "reason", "recorded_at", "recorded_by"):
                if not isinstance(row.get(field_name), str) or not row[field_name].strip():
                    self.error(f"{label}: missing/blank {field_name}")
            if row.get("item_type") not in EXCLUSION_ITEM_TYPES:
                self.error(f"{label}: invalid item_type {row.get('item_type')!r}")
        for index, row in enumerate(self.disagreements, start=1):
            label = f"disagreements.jsonl:{index}"
            query_id = row.get("query_id")
            if not isinstance(query_id, str) or not query_id.strip():
                self.error(f"{label}: missing query_id")
            elif query_id not in self.queries_by_id:
                self.error(f"{label}: unknown query_id {query_id!r}")
            if row.get("resolution") not in DISAGREEMENT_RESOLUTIONS:
                self.error(f"{label}: invalid resolution {row.get('resolution')!r}")
            if not isinstance(row.get("note"), str) or not row["note"].strip():
                self.error(f"{label}: missing note")

    # ------------------------------------------------------------------ counts
    def _validate_counts(self) -> None:
        projects = {
            row.get("project_id") for row in self.documents
        } | {row.get("project_id") for row in self.queries}
        projects.discard(None)
        evidence_groups = {
            (row["query_id"], row["evidence_group_id"]) for row in self.judgments
        }
        actual = {
            "projects": len(projects),
            "queries": len(self.queries),
            "documents": len(self.documents),
            "evidence_groups": len(evidence_groups),
            "judgments": len(self.judgments),
        }
        self.result.stats.update(actual)
        self.result.stats["annotation_status_counts"] = dict(
            Counter(row.get("annotation_status") for row in self.queries)
        )
        self.result.stats["judgment_status_counts"] = dict(
            Counter(row.get("judgment_status") for row in self.judgments)
        )
        declared = self.manifest.get("counts")
        if isinstance(declared, dict):
            for key, value in actual.items():
                if declared.get(key) != value:
                    self.error(
                        f"manifest.json: counts.{key} is {declared.get(key)!r}, actual is {value}"
                    )

    def _validate_manifest_relations(self) -> None:
        profiles = self.manifest.get("parser_profiles")
        if isinstance(profiles, list):
            current = compute_parser_profile()
            matched = any(
                item.get("provider") == current["provider"]
                and item.get("version") == current["version"]
                and item.get("config_hash") == current["config_hash"]
                for item in profiles
                if isinstance(item, dict)
            )
            if not matched:
                self.error(
                    "manifest.json: frozen parser_profiles do not match current parser "
                    f"profile {current['provider']}/{current['version']} "
                    f"(config_hash={current['config_hash']})"
                )
        dataset_id = self.manifest.get("dataset_id")
        if isinstance(dataset_id, str) and dataset_id != self.dataset_dir.name:
            self.warn(
                f"manifest.json: dataset_id {dataset_id!r} differs from directory name "
                f"{self.dataset_dir.name!r}"
            )


def validate_dataset(
    dataset_dir: Path,
    *,
    blocks_dir: Path | None = None,
    allow_missing_blocks: bool = False,
) -> ValidationResult:
    return DatasetValidator(
        dataset_dir,
        blocks_dir=blocks_dir,
        allow_missing_blocks=allow_missing_blocks,
    ).validate()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DATASETS_DIR / "retrieval_pilot_v0",
        help="path to a retrieval dataset directory",
    )
    parser.add_argument(
        "--blocks-dir",
        type=Path,
        default=None,
        help="directory with frozen <document_id>.json parsed blocks "
        "(default: data/tmp/retrieval/<dataset_id>/blocks)",
    )
    parser.add_argument(
        "--allow-missing-blocks",
        action="store_true",
        help="skip page/block/quote checks when PDF or cached blocks are unavailable",
    )
    parser.add_argument("--json", action="store_true", help="print JSON result")
    args = parser.parse_args(argv)

    result = validate_dataset(
        args.dataset,
        blocks_dir=args.blocks_dir,
        allow_missing_blocks=args.allow_missing_blocks,
    )
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        status = "PASS" if result.ok else "FAIL"
        print(
            f"[{status}] {args.dataset} "
            f"errors={len(result.errors)} warnings={len(result.warnings)}"
        )
        for error in result.errors:
            print(f"ERROR: {error}")
        for warning in result.warnings:
            print(f"WARN: {warning}")
        print("STATS:", json.dumps(result.stats, ensure_ascii=False, sort_keys=True))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
