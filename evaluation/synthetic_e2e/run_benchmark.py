#!/usr/bin/env python3
"""Three-stage synthetic benchmark for the modular pipeline profiles.

Stages:
  A  parser fidelity on the synthetic PDFs (local; MinerU only with
     --allow-external and a configured MinerU endpoint)
  B  retrieval components with golden requirements and frozen local parses
  C  end-to-end profiles with the frozen remote LLM (only with
     --allow-external and a configured LLM endpoint)

Reports are written as JSON + Markdown under ``--report-dir`` (default
``data/tmp/synthetic_e2e/reports``).  All conclusions are synthetic-only:
``quality_conclusion_allowed`` is always false.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
RETRIEVAL_TOOLS = REPO_ROOT / "evaluation" / "retrieval" / "tools"
for path in (BACKEND_ROOT, RETRIEVAL_TOOLS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from _common import (
    load_json,
    load_jsonl,
    norm_ws,
    parse_pdf_document,
    resolve_local_path,
)
from retrieval_metrics import aggregate_query_metrics, evaluate_query

DATASET_DIR = HERE / "datasets" / "synthetic_e2e_v1"


def _golden_requirements(queries: list[dict[str, Any]]):
    from app.schemas.enums import RequirementCategory
    from app.schemas.evidence import EvidenceRef
    from app.schemas.requirement import Requirement

    requirements = []
    for query in queries:
        requirements.append(
            Requirement(
                id=query["requirement_id"],
                project_id=query["project_id"],
                category=RequirementCategory(query["category"]),
                name=query["requirement_name"],
                description=query["requirement_text"],
                mandatory=query["mandatory"],
                source=EvidenceRef(
                    document_id=query["tender_document_id"],
                    page_number=query["source_page_number"],
                    block_ids=list(query["source_block_ids"]),
                    source_text=query["source_text"],
                ),
            )
        )
    return requirements


def _material_records(
    project_id: str, parsed_docs: dict[str, Any], documents: list[dict[str, Any]]
):
    from app.services.analysis.retrieval import MaterialRecord

    return [
        MaterialRecord(
            project_id=doc.get("project_id", project_id),
            document=parsed_docs[doc["document_id"]],
        )
        for doc in documents
        if doc["document_role"] == "enterprise_material"
    ]


def _split_project_ids(splits: dict[str, Any], split: str) -> set[str] | None:
    if not split or split == "all":
        return None
    assignments = splits.get("assignments", {}).get("project", {})
    return {pid for pid, assigned in assignments.items() if assigned == split}


def _filter_split(items: list[dict[str, Any]], splits: dict[str, Any], split: str):
    allowed = _split_project_ids(splits, split)
    if allowed is None:
        return list(items)
    return [item for item in items if item.get("project_id") in allowed]


def _candidate_dicts(candidates: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "document_id": candidate.document_id,
            "page_number": candidate.page_number,
            "block_ids": list(candidate.block_ids),
            "anchor_block_id": candidate.anchor_block_id,
            "score": float(candidate.score),
        }
        for candidate in candidates
    ]


def _load_dataset(dataset_dir: Path):
    documents = load_jsonl(dataset_dir / "documents.jsonl")
    queries = load_jsonl(dataset_dir / "queries.jsonl")
    judgments = load_jsonl(dataset_dir / "judgments.jsonl")
    expected = load_jsonl(dataset_dir / "expected.jsonl")
    splits = load_json(dataset_dir / "splits.json")
    parsed_docs = {doc["document_id"]: parse_pdf_document(doc) for doc in documents}
    return documents, queries, judgments, expected, parsed_docs, splits


def stage_a(documents, queries, judgments, parsed_docs) -> dict[str, Any]:
    tender_id = next(
        d["document_id"] for d in documents if d["document_role"] == "tender"
    )

    def quote_grounded(doc_id: str, page_number: int, quote: str) -> bool:
        page = next(
            (p for p in parsed_docs[doc_id].pages if p.page_number == page_number), None
        )
        return page is not None and norm_ws(quote) in norm_ws(page.text)

    source_total = 0
    source_ok = 0
    for query in queries:
        source_total += 1
        source_ok += int(
            quote_grounded(
                query.get("tender_document_id", tender_id),
                query["source_page_number"],
                query["source_text"],
            )
        )
    evidence_total = 0
    evidence_ok = 0
    for judgment in judgments:
        for span in judgment.get("spans", []):
            evidence_total += 1
            evidence_ok += int(
                quote_grounded(
                    judgment["document_id"], span["page_number"], span["quote"]
                )
            )
    pages = sum(len(parsed.pages) for parsed in parsed_docs.values())
    blocks = sum(
        len(page.blocks) for parsed in parsed_docs.values() for page in parsed.pages
    )
    return {
        "status": "completed",
        "parser": "pdfplumber_local",
        "documents": len(documents),
        "pages": pages,
        "blocks": blocks,
        "tender_source_quote_grounded": f"{source_ok}/{source_total}",
        "evidence_quote_grounded": f"{evidence_ok}/{evidence_total}",
        "remote_mineru": {
            "status": "skipped",
            "reason": "run with --allow-external and MinerU configured for the remote parser stage",
        },
    }


def stage_a_mineru(
    documents,
    queries,
    expected,
    *,
    allow_external: bool,
    max_docs: int = 4,
) -> dict[str, Any]:
    """Remote MinerU fidelity check on a bounded document subset."""
    if not allow_external:
        return {"status": "skipped", "reason": "pass --allow-external for MinerU stage"}
    from app.core.config import Settings
    from app.ports import ParseDocumentInput
    from app.schemas.document import DataPolicy, Document
    from app.schemas.enums import DataOrigin
    from app.schemas.pipeline import ParserMode
    from app.schemas.project import Project
    from app.services.parsing.service import build_document_parsing_service

    settings = Settings()
    if not settings.mineru_configured:
        return {"status": "skipped", "reason": "MinerU not configured in .env"}
    service = build_document_parsing_service(
        settings, parser_mode=ParserMode.forced_remote
    )
    by_id = {doc["document_id"]: doc for doc in documents}
    # Tender of the first project + its first material + its technical table
    # document (or last material), then scanned twins with expectations.
    first_project = documents[0]["project_id"]
    project_docs = [d for d in documents if d["project_id"] == first_project]
    tender_doc = next(d for d in project_docs if d["document_role"] == "tender")
    materials = [d for d in project_docs if d["document_role"] == "enterprise_material"]
    targets: list[tuple[dict[str, Any], Path, list[str]]] = []
    tender_quotes = [
        q["source_text"]
        for q in queries
        if q["tender_document_id"] == tender_doc["document_id"]
    ]
    targets.append(
        (tender_doc, resolve_local_path(tender_doc["local_path"]), tender_quotes)
    )
    for doc in (materials[0], materials[-1]):
        quotes = [
            quote
            for row in expected
            if row.get("item_type") == "requirement"
            for ev in row.get("evidence", [])
            if ev["document_id"] == doc["document_id"]
            for quote in ev["quotes"]
        ]
        targets.append((doc, resolve_local_path(doc["local_path"]), quotes))
    scanned_rows = [
        row
        for row in expected
        if row.get("item_type")
        in ("scanned_document_expectation", "scanned_noisy_expectation")
        and row.get("source_document_id") in by_id
    ]
    for row in scanned_rows[:2]:
        source = by_id[row["source_document_id"]]
        if row.get("relative_path"):
            twin_path = REPO_ROOT / row["relative_path"]
        else:
            twin_path = (
                HERE
                / "datasets"
                / "synthetic_e2e_v1"
                / "pdfs"
                / "scanned"
                / row["file_name"]
            )
        record = {
            **source,
            "file_name": row["file_name"],
            "sha256": hashlib.sha256(twin_path.read_bytes()).hexdigest(),
            "page_count": 1,
        }
        targets.append((record, twin_path, list(row["gold_quotes"])))
    targets = targets[:max_docs]
    results: list[dict[str, Any]] = []
    for record, path, quotes in targets:
        project = Project(id=record["project_id"], name="synthetic mineru stage")
        document = Document.model_validate(
            {
                "id": record["document_id"],
                "project_id": record["project_id"],
                "file_name": path.name,
                "document_role": record["document_role"],
                "material_type": record["material_type"],
                "data_origin": record["data_origin"],
                "external_processing_allowed": True,
                "external_processing_note": record["license_note"],
                "external_targets": {
                    "mineru": True,
                    "llm": True,
                    "embedding": True,
                    "reranker": True,
                },
                "sha256": record["sha256"],
                "size_bytes": path.stat().st_size,
                "storage_path": record["local_path"],
                "page_count": record["page_count"],
            }
        )
        request = ParseDocumentInput(
            project=project,
            document=document,
            local_path=path,
            data_policy=DataPolicy(
                data_origin=DataOrigin.synthetic,
                external_processing_allowed=True,
                external_processing_note=record["license_note"],
                external_targets=document.external_targets,
            ),
        )
        started = time.perf_counter()
        try:
            parsed = service.parse(request)
        except Exception as exc:  # noqa: BLE001 - per-document failure is a stage result
            results.append(
                {
                    "document_id": record["document_id"],
                    "file_name": path.name,
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "seconds": round(time.perf_counter() - started, 3),
                }
            )
            continue
        page_texts = [norm_ws(page.text) for page in parsed.pages]
        grounded = sum(
            1 for quote in quotes if any(norm_ws(quote) in text for text in page_texts)
        )
        results.append(
            {
                "document_id": record["document_id"],
                "file_name": path.name,
                "status": "completed",
                "provider": parsed.parser.provider,
                "version": parsed.parser.version,
                "mode": parsed.parser.mode,
                "pages": parsed.page_count,
                "blocks": sum(len(p.blocks) for p in parsed.pages),
                "quotes_grounded": f"{grounded}/{len(quotes)}",
                "seconds": round(time.perf_counter() - started, 3),
            }
        )
    return {
        "status": "completed",
        "parser": "mineru_remote_forced",
        "documents": results,
    }


def _local_ml_providers(preset, ml_python: str | None):
    """Load subprocess local providers, or return (None, None, reason)."""
    from app.services.retrieval.local_ml_client import (
        LocalMLClient,
        WorkerEmbeddingProvider,
        WorkerReranker,
    )

    client = LocalMLClient(ml_python)
    try:
        embedder = WorkerEmbeddingProvider.load(
            client,
            model_id=preset.embedding.model_id or "Qwen/Qwen3-Embedding-0.6B",
            revision=preset.embedding.revision,
            max_length=preset.embedding.max_length,
            batch_size=preset.embedding.batch_size,
            query_instruction=preset.embedding.query_instruction,
        )
        reranker = WorkerReranker.load(
            client,
            model_id=preset.reranker.model_id or "Qwen/Qwen3-Reranker-0.6B",
            revision=preset.reranker.revision,
            max_length=preset.reranker.max_length,
            batch_size=preset.reranker.batch_size,
            instruction=preset.reranker.instruction,
        )
        return client, embedder, reranker, None
    except Exception as exc:  # noqa: BLE001 - report as unavailable, keep BM25 stage usable
        reason = f"{type(exc).__name__}: {exc}"
        try:
            client.close()
        except Exception:  # noqa: BLE001, S110 - best-effort subprocess cleanup
            pass
        return None, None, None, reason


def stage_b(
    documents,
    queries,
    judgments,
    parsed_docs,
    *,
    allow_external: bool,
    ml_python: str | None,
    splits: dict[str, Any] | None = None,
    split: str = "all",
    project_ids: list[str] | None = None,
) -> dict[str, Any]:
    from app.core.config import Settings
    from app.schemas.pipeline import preset_pipeline_config
    from app.services.retrieval.factory import build_retriever_factory

    if splits is not None:
        queries = _filter_split(list(queries), splits, split)
    if project_ids:
        allowed = set(project_ids)
        queries = [q for q in queries if q["project_id"] in allowed]
        documents = [d for d in documents if d["project_id"] in allowed]
    project_id = queries[0]["project_id"] if queries else ""
    golden = _golden_requirements(queries)
    records = _material_records(project_id, parsed_docs, documents)
    judgments_by_query: dict[str, list[dict[str, Any]]] = {}
    for row in judgments:
        judgments_by_query.setdefault(row["query_id"], []).append(row)
    query_by_id = {query["query_id"]: query for query in queries}
    results: dict[str, Any] = {}
    k_values = [1, 3, 5, 6]

    # Frozen offline settings: no accidental reads of the developer .env.
    offline_settings = Settings(_env_file=None)

    def run_profile(name: str, preset_id: str, retriever) -> dict[str, Any]:
        per_query = []
        started_all = time.perf_counter()
        for requirement in golden:
            started = time.perf_counter()
            candidates, _trace = retriever.search_with_trace(
                project_id=requirement.project_id,
                requirement=requirement,
                top_k=6,
                min_score=0.05,
            )
            latency = (time.perf_counter() - started) * 1000
            query = query_by_id[
                next(
                    q["query_id"]
                    for q in queries
                    if q["requirement_id"] == requirement.id
                )
            ]
            metrics = evaluate_query(
                query,
                _candidate_dicts(candidates),
                judgments_by_query.get(query["query_id"], []),
                k_values=k_values,
            )
            metrics["latency_ms"] = round(latency, 3)
            per_query.append(metrics)
        aggregate = aggregate_query_metrics(per_query, k_values)
        aggregate["wall_seconds"] = round(time.perf_counter() - started_all, 3)
        aggregate["preset_id"] = preset_id
        return aggregate

    # Local privacy: pure BM25, always runnable offline.
    privacy_preset = preset_pipeline_config("local_privacy_v1")
    privacy_factory = build_retriever_factory(privacy_preset, offline_settings)
    results["local_privacy_v1"] = run_profile(
        "local_privacy_v1", "local_privacy_v1", privacy_factory(records)
    )

    # Local enhanced: subprocess ML providers when an interpreter is given.
    enhanced_preset = preset_pipeline_config("local_enhanced_v1")
    client, embedder, reranker, load_error = _local_ml_providers(
        enhanced_preset, ml_python
    )
    if embedder is not None and reranker is not None:
        try:
            factory = build_retriever_factory(
                enhanced_preset, offline_settings, embedder=embedder, reranker=reranker
            )
            results["local_enhanced_v1"] = run_profile(
                "local_enhanced_v1", "local_enhanced_v1", factory(records)
            )
        finally:
            client.close()
    else:
        results["local_enhanced_v1"] = {
            "status": "skipped",
            "reason": f"local ML unavailable: {load_error}",
        }

    # Remote quality: only with explicit external allowance + configured keys.
    if allow_external:
        from app.services.retrieval.factory import build_reranker as _unused  # noqa: F401

        remote_preset = preset_pipeline_config("remote_quality_v1")
        real_settings = Settings()
        if (
            real_settings.remote_embedding_configured
            and real_settings.remote_reranker_configured
        ):
            factory = build_retriever_factory(remote_preset, real_settings)
            results["remote_quality_v1"] = run_profile(
                "remote_quality_v1", "remote_quality_v1", factory(records)
            )
        else:
            results["remote_quality_v1"] = {
                "status": "skipped",
                "reason": "SiliconFlow embedding/reranker not configured in .env",
            }
    else:
        results["remote_quality_v1"] = {
            "status": "skipped",
            "reason": "pass --allow-external to run remote providers on synthetic data",
        }
    return results


class _CachingLLMProvider:
    """Cache identical JSON calls across profiles (extraction stages)."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self._cache: dict[str, Any] = {}
        self.hits = 0
        self.misses = 0

    @property
    def provider_name(self) -> str:
        return getattr(self._inner, "provider_name", "openai_compatible")

    def complete_json(self, **kwargs: Any):
        payload = kwargs.get("user_payload", {})
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        key = hashlib.sha256(
            f"{kwargs.get('prompt_version')}\n{kwargs.get('system_prompt')}\n{canonical}".encode()
        ).hexdigest()
        if key in self._cache:
            self.hits += 1
            return self._cache[key]
        self.misses += 1
        result = self._inner.complete_json(**kwargs)
        self._cache[key] = result
        return result


def stage_c(
    documents,
    queries,
    expected,
    parsed_docs,
    *,
    allow_external: bool,
    ml_python: str | None = None,
    project_ids: list[str] | None = None,
) -> dict[str, Any]:
    from datetime import date as _date

    if not allow_external:
        return {
            "status": "skipped",
            "reason": "pass --allow-external for real-LLM end-to-end runs",
        }
    from app.core.config import Settings
    from app.ports import AnalysisInput
    from app.providers.llm import OpenAICompatibleProvider
    from app.schemas.document import Document
    from app.schemas.pipeline import preset_pipeline_config
    from app.schemas.project import Project
    from app.services.analysis.engine import AnalysisEngine
    from app.services.retrieval.factory import build_retriever_factory

    real_settings = Settings()
    if not real_settings.llm_configured:
        return {"status": "skipped", "reason": "LLM not configured in .env"}
    frozen = real_settings.model_copy(
        update={
            "llm_reasoning_effort": "none",
            "llm_enable_thinking": None,
            "llm_timeout_seconds": 180.0,
            "llm_max_retries": 1,
        }
    )
    policies: dict[str, Document] = {}
    for record in documents:
        policies[record["document_id"]] = Document.model_validate(
            {
                "id": record["document_id"],
                "project_id": record["project_id"],
                "file_name": record["file_name"],
                "document_role": record["document_role"],
                "material_type": record["material_type"],
                "data_origin": record["data_origin"],
                "external_processing_allowed": True,
                "external_processing_note": record["license_note"],
                "external_targets": {
                    "mineru": True,
                    "llm": True,
                    "embedding": True,
                    "reranker": True,
                },
                "sha256": record["sha256"],
                "size_bytes": resolve_local_path(record["local_path"]).stat().st_size,
                "storage_path": record["local_path"],
                "page_count": record["page_count"],
            }
        )
    selected_projects = project_ids or sorted({d["project_id"] for d in documents})
    base = OpenAICompatibleProvider(frozen)
    caching = _CachingLLMProvider(base)
    results: dict[str, Any] = {}
    ml_clients: list[Any] = []
    enhanced_preset = preset_pipeline_config("local_enhanced_v1")
    ml_client, ml_embedder, ml_reranker, ml_error = _local_ml_providers(
        enhanced_preset, ml_python
    )
    if ml_client is not None:
        ml_clients.append(ml_client)
    for project_id in selected_projects:
        project_docs = [d for d in documents if d["project_id"] == project_id]
        tender_record = next(d for d in project_docs if d["document_role"] == "tender")
        tender_id = tender_record["document_id"]
        project = Project(id=project_id, name="synthetic e2e benchmark")
        expected_by_req = {
            row["requirement_id"]: row
            for row in expected
            if row.get("item_type") == "requirement"
            and row.get("project_id", project_id) == project_id
        }
        project_policies = {
            doc_id: policy
            for doc_id, policy in policies.items()
            if policy.project_id == project_id
        }
        for preset_id in ("local_privacy_v1", "local_enhanced_v1", "remote_quality_v1"):
            result_key = f"{preset_id}::{project_id}"
            preset = preset_pipeline_config(preset_id)
            if preset_id == "local_enhanced_v1":
                if ml_embedder is None or ml_reranker is None:
                    results[result_key] = {
                        "status": "skipped",
                        "reason": f"local ML unavailable: {ml_error}",
                    }
                    continue
                factory = build_retriever_factory(
                    preset,
                    real_settings,
                    document_policies=project_policies,
                    embedder=ml_embedder,
                    reranker=ml_reranker,
                )
            elif preset_id == "remote_quality_v1":
                try:
                    factory = build_retriever_factory(
                        preset, real_settings, document_policies=project_policies
                    )
                except Exception as exc:  # noqa: BLE001 - recorded below as skipped profile
                    results[result_key] = {
                        "status": "skipped",
                        "reason": f"{type(exc).__name__}: {exc}",
                    }
                    continue
            else:
                factory = build_retriever_factory(
                    preset, frozen, document_policies=project_policies
                )
            engine = AnalysisEngine(
                caching,
                document_policies=project_policies,
                retriever_factory=factory,
            )
            request = AnalysisInput(
                project=project,
                tender=parsed_docs[tender_id],
                enterprise_materials=[
                    parsed_docs[d["document_id"]]
                    for d in project_docs
                    if d["document_role"] == "enterprise_material"
                ],
                base_date=_date(2025, 8, 28),
            )
            started = time.perf_counter()
            try:
                result, _diagnostics = engine.analyze_with_diagnostics(request)
            except Exception as exc:  # noqa: BLE001 - record per-profile failure honestly
                results[result_key] = {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "seconds": round(time.perf_counter() - started, 3),
                }
                continue
            seconds = round(time.perf_counter() - started, 3)
            generated = result.requirements
            match_by_req = {item.requirement_id: item for item in result.matches}
            matched_gold = 0
            status_correct = 0
            status_total = 0
            used: set[str] = set()
            per_requirement: list[dict[str, Any]] = []
            for gold_id, gold in expected_by_req.items():
                chosen = None
                for candidate in generated:
                    if candidate.id in used:
                        continue
                    if candidate.source.page_number != gold["source_page"]:
                        continue
                    gold_norm = norm_ws(gold["source_quote"])
                    cand_norm = norm_ws(candidate.source.source_text)
                    if gold_norm in cand_norm or cand_norm in gold_norm:
                        chosen = candidate
                        break
                if chosen is None:
                    per_requirement.append(
                        {
                            "requirement_id": gold_id,
                            "expected_status": gold["expected_status"],
                            "extracted": False,
                        }
                    )
                    continue
                used.add(chosen.id)
                matched_gold += 1
                match = match_by_req.get(chosen.id)
                actual_status = match.status.value if match else None
                status_total += 1
                status_correct += int(actual_status == gold["expected_status"])
                per_requirement.append(
                    {
                        "requirement_id": gold_id,
                        "expected_status": gold["expected_status"],
                        "actual_status": actual_status,
                        "extracted": True,
                    }
                )
            results[result_key] = {
                "status": "completed",
                "seconds": seconds,
                "requirements_extracted": len(generated),
                "gold_matched": matched_gold,
                "gold_total": len(expected_by_req),
                "extraction_recall": round(matched_gold / len(expected_by_req), 6)
                if expected_by_req
                else None,
                "status_accuracy_on_matched": round(status_correct / status_total, 6)
                if status_total
                else None,
                "per_requirement": per_requirement,
            }
    results["_llm_cache"] = {"hits": caching.hits, "misses": caching.misses}
    for client in ml_clients:
        try:
            client.close()
        except Exception:  # noqa: BLE001, S110 - best-effort subprocess cleanup
            pass
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", type=Path, default=DATASET_DIR)
    ap.add_argument("--stages", default="A,B", help="comma list subset of A,B,C")
    ap.add_argument("--allow-external", action="store_true")
    ap.add_argument("--ml-python", default=None)
    ap.add_argument("--split", default="all", help="all | dev | holdout (Stage B)")
    ap.add_argument(
        "--projects",
        default=None,
        help="comma-separated project ids restricting Stage B (e.g. the long projects)",
    )
    ap.add_argument(
        "--mineru", action="store_true", help="run remote MinerU parser stage (Stage A)"
    )
    ap.add_argument("--mineru-max-docs", type=int, default=4)
    ap.add_argument(
        "--e2e-projects",
        default=None,
        help="comma-separated project ids for Stage C (default: all projects)",
    )
    ap.add_argument(
        "--report-dir",
        type=Path,
        default=REPO_ROOT / "data" / "tmp" / "synthetic_e2e" / "reports",
    )
    args = ap.parse_args()

    documents, queries, judgments, expected, parsed_docs, splits = _load_dataset(
        args.dataset
    )
    stages = {
        stage.strip().upper() for stage in args.stages.split(",") if stage.strip()
    }
    report: dict[str, Any] = {
        "dataset": str(args.dataset),
        "quality_conclusion_allowed": False,
        "label_provenance": "synthetic_generator",
        "stages": sorted(stages),
    }
    if "A" in stages:
        report["stage_a_parser"] = stage_a(documents, queries, judgments, parsed_docs)
        if args.mineru:
            report["stage_a_parser"]["remote_mineru"] = stage_a_mineru(
                documents,
                queries,
                expected,
                allow_external=args.allow_external,
                max_docs=args.mineru_max_docs,
            )
    if "B" in stages:
        report["stage_b_retrieval"] = stage_b(
            documents,
            queries,
            judgments,
            parsed_docs,
            allow_external=args.allow_external,
            ml_python=args.ml_python,
            splits=splits,
            split=args.split,
            project_ids=(
                [item.strip() for item in args.projects.split(",") if item.strip()]
                if args.projects
                else None
            ),
        )
    if "C" in stages:
        report["stage_c_end_to_end"] = stage_c(
            documents,
            queries,
            expected,
            parsed_docs,
            allow_external=args.allow_external,
            ml_python=args.ml_python,
            project_ids=(
                [item.strip() for item in args.e2e_projects.split(",") if item.strip()]
                if args.e2e_projects
                else None
            ),
        )

    args.report_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    json_path = args.report_dir / f"benchmark_{stamp}.json"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md_path = args.report_dir / f"benchmark_{stamp}.md"
    lines = [
        "# synthetic_e2e benchmark",
        "",
        "> 合成受控评测：quality_conclusion_allowed=false，不作真实材料结论。",
        "",
        "```json",
        json.dumps(
            {
                key: report.get(key)
                for key in ("stage_a_parser", "stage_b_retrieval", "stage_c_end_to_end")
                if key in report
            },
            ensure_ascii=False,
            indent=2,
        )[:6000],
        "```",
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
