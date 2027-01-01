#!/usr/bin/env python3
"""benchmark_v2 runner：四档配置（全本地 / 本地增强 / 混合 / 全远程）对比。

Stages:
  A  解析保真（本地 pdfplumber 全量；MinerU 远程全量需 --allow-external，
     结果缓存于 --mineru-cache-dir，后续运行免重复解析）
  B  检索组件（金标需求为查询：BM25 / 本地混合 / 远程混合，本地解析通道）
  C  端到端（生产 AnalysisEngine 按档运行；LLM 支持远程与本地 vLLM 两种端点，
     抽取调用跨档缓存；--llm-runs >1 时各轮独立重跑不走缓存；
     --max-prompt-block-chars 默认 6000，四档统一，避免本地 8B 长输出尾部崩坏）

报告 JSON+MD 写入 --report-dir（默认 data/tmp/benchmark_v2/reports）。
结论口径：合成金标（label_provenance=synthetic_generator）。

断点续跑：
  * 解析（两通道）逐文档缓存于 --parse-cache-dir（原子写、文件名带 PDF sha256
    前缀），重跑同命令直接复用已解析文档。
  * Stage C 每完成一个「档×项目」就向 --checkpoint-dir（默认
    <parse-cache-dir>/../stage_c_checkpoints）原子写入一条 checkpoint；
    LLM 调用结果另落盘缓存于 <parse-cache-dir>/../llm_cache。
    加 --resume 时，指纹（数据集哈希+LLM端点/模型+档位列表+ml-python）匹配的
    已完成条目直接跳过并进最终报告；只丢当前正在跑的一个条目，不重花已完成调用。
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
for path in (BACKEND_ROOT,):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

DATASET_DIR = HERE / "dataset"

TIER_DEFS = {
    "t1_local": dict(preset="local_privacy_v1", parser="local", llm="local8b", needs_ml=False),
    "t2_local_enhanced": dict(preset="local_enhanced_v1", parser="local", llm="local8b", needs_ml=True),
    "t2_local_14b": dict(preset="local_enhanced_v1", parser="local", llm="local14b", needs_ml=True),
    "t3_hybrid": dict(preset="local_enhanced_v1", parser="local", llm="remote", needs_ml=True),
    "t3_hybrid_bm25": dict(preset="local_privacy_v1", parser="local", llm="remote", needs_ml=False),
    "t4_remote": dict(preset="remote_quality_v1", parser="mineru", llm="remote", needs_ml=False),
}


def load_jsonl(name: str) -> list[dict[str, Any]]:
    return [json.loads(l) for l in (DATASET_DIR / name).read_text().splitlines() if l.strip()]


def norm_ws(text: str) -> str:
    import re
    return re.sub(r"[\s　]+", "", text)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def doc_path(record: dict[str, Any]) -> Path:
    return DATASET_DIR / record["local_path"]


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def _atomic_write_json(path: Path, data: Any) -> None:
    _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def make_document(record: dict[str, Any]):
    from app.schemas.document import Document
    path = doc_path(record)
    return Document.model_validate({
        "id": record["document_id"],
        "project_id": record["project_id"],
        "file_name": record["file_name"],
        "document_role": record["document_role"],
        "material_type": None if record["document_role"] == "tender" else record["material_type"],
        "data_origin": record["data_origin"],
        "external_processing_allowed": True,
        "external_processing_note": "benchmark_v2 synthetic",
        "external_targets": {"mineru": True, "llm": True, "embedding": True, "reranker": True},
        "sha256": record.get("sha256") or sha256_file(path),
        "size_bytes": path.stat().st_size,
        "storage_path": record["local_path"],
        "page_count": record["page_count"],
    })


# ---------------------------------------------------------------------------
# 解析通道（含缓存）
# ---------------------------------------------------------------------------

def parse_local_all(documents, cache_dir: Path | None):
    from app.ports import ParseDocumentInput
    from app.schemas.document import DataPolicy
    from app.schemas.enums import DataOrigin
    from app.schemas.project import Project
    from app.services.parsing.local_pdfplumber import PdfplumberParser
    from app.schemas.parsing import ParsedDocument

    parser = PdfplumberParser()
    parsed: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    for record in documents:
        file_hash = record.get("sha256") or sha256_file(doc_path(record))
        cache = cache_dir / f"{record['document_id']}.{file_hash[:12]}.json" if cache_dir else None
        if cache and cache.is_file():
            try:
                parsed[record["document_id"]] = ParsedDocument.model_validate_json(cache.read_text())
                meta[record["document_id"]] = {"cached": True}
                continue
            except Exception:  # noqa: BLE001 - corrupt cache (e.g. killed mid-write): reparse
                meta[record["document_id"]] = {"cache_corrupt_reparsed": True}
                cache.unlink(missing_ok=True)
        document = make_document(record)
        project = Project(id=record["project_id"], name="benchmark_v2")
        request = ParseDocumentInput(
            project=project, document=document, local_path=doc_path(record),
            data_policy=DataPolicy(data_origin=DataOrigin.synthetic,
                                   external_processing_allowed=True,
                                   external_processing_note="benchmark_v2 synthetic",
                                   external_targets=document.external_targets),
        )
        started = time.perf_counter()
        result = parser.parse(request)
        seconds = round(time.perf_counter() - started, 3)
        parsed[record["document_id"]] = result
        meta[record["document_id"]] = {**meta.get(record["document_id"], {}), "seconds": seconds}
        if cache:
            try:
                _atomic_write_text(cache, result.model_dump_json())
            except Exception:  # noqa: BLE001
                meta[record["document_id"]]["cache_write_failed"] = True
    return parsed, meta


def parse_mineru_all(documents, cache_dir: Path | None, allow_external: bool):
    from app.ports import ParseDocumentInput
    from app.schemas.document import DataPolicy
    from app.schemas.enums import DataOrigin
    from app.schemas.pipeline import ParserMode
    from app.schemas.project import Project
    from app.schemas.parsing import ParsedDocument
    from app.services.parsing.service import build_document_parsing_service
    from app.core.config import Settings

    if not allow_external:
        return {}, {"status": "skipped", "reason": "pass --allow-external for MinerU parsing"}
    settings = Settings()
    if not settings.mineru_configured:
        return {}, {"status": "skipped", "reason": "MinerU not configured in .env"}
    service = build_document_parsing_service(settings, parser_mode=ParserMode.forced_remote)
    parsed: dict[str, Any] = {}
    meta: dict[str, Any] = {}
    for record in documents:
        file_hash = record.get("sha256") or sha256_file(doc_path(record))
        cache = cache_dir / f"{record['document_id']}.{file_hash[:12]}.json" if cache_dir else None
        if cache and cache.is_file():
            try:
                parsed[record["document_id"]] = ParsedDocument.model_validate_json(cache.read_text())
                meta[record["document_id"]] = {"cached": True}
                continue
            except Exception:  # noqa: BLE001 - corrupt cache: reparse below
                meta[record["document_id"]] = {"cache_corrupt_reparsed": True}
                cache.unlink(missing_ok=True)
        document = make_document(record)
        project = Project(id=record["project_id"], name="benchmark_v2")
        request = ParseDocumentInput(
            project=project, document=document, local_path=doc_path(record),
            data_policy=DataPolicy(data_origin=DataOrigin.synthetic,
                                   external_processing_allowed=True,
                                   external_processing_note="benchmark_v2 synthetic",
                                   external_targets=document.external_targets),
        )
        started = time.perf_counter()
        try:
            result = service.parse(request)
        except Exception as exc:  # noqa: BLE001 - per-document failure recorded
            meta[record["document_id"]] = {"status": "failed",
                                           "error": f"{type(exc).__name__}: {exc}",
                                           "seconds": round(time.perf_counter() - started, 3)}
            continue
        parsed[record["document_id"]] = result
        meta[record["document_id"]] = {"seconds": round(time.perf_counter() - started, 3),
                                       "provider": result.parser.provider}
        if cache:
            try:
                _atomic_write_text(cache, result.model_dump_json())
            except Exception:  # noqa: BLE001
                meta[record["document_id"]]["cache_write_failed"] = True
    return parsed, meta


# ---------------------------------------------------------------------------
# Stage A
# ---------------------------------------------------------------------------

def stage_a_channel(documents, requirements, parsed_docs, channel: str) -> dict[str, Any]:
    by_id = {d["document_id"]: d for d in documents}
    scanned_ids = {d["document_id"] for d in documents if d.get("scanned")}

    def grounded(doc_id: str, page: int, quote: str) -> bool:
        doc = parsed_docs.get(doc_id)
        if doc is None:
            return False
        page_obj = next((p for p in doc.pages if p.page_number == page), None)
        return page_obj is not None and norm_ws(quote) in norm_ws(page_obj.text)

    src_ok = src_total = 0
    ev_ok = ev_total = 0
    scan_ok = scan_total = 0
    for r in requirements:
        src_total += 1
        src_ok += int(grounded(r["document_id"], r["source_page"], r["source_text"]))
        for ev in r["evidence"]:
            if ev["document_id"] in scanned_ids:
                scan_total += 1
                scan_ok += int(grounded(ev["document_id"], ev["page_number"], ev["source_text"]))
            else:
                ev_total += 1
                ev_ok += int(grounded(ev["document_id"], ev["page_number"], ev["source_text"]))
    missing_docs = [d["document_id"] for d in documents if d["document_id"] not in parsed_docs]
    return {
        "channel": channel,
        "documents_parsed": len(parsed_docs),
        "documents_missing": missing_docs,
        "pages": sum(len(p.pages) for p in parsed_docs.values()),
        "blocks": sum(len(pg.blocks) for p in parsed_docs.values() for pg in p.pages),
        "tender_quote_grounded": f"{src_ok}/{src_total}",
        "evidence_quote_grounded": f"{ev_ok}/{ev_total}",
        "scanned_evidence_grounded": f"{scan_ok}/{scan_total}",
    }


# ---------------------------------------------------------------------------
# Stage B
# ---------------------------------------------------------------------------

def _golden_requirement(r: dict):
    from app.schemas.enums import RequirementCategory
    from app.schemas.evidence import EvidenceRef
    from app.schemas.requirement import Requirement
    return Requirement(
        id=r["requirement_id"], project_id=r["project_id"],
        category=RequirementCategory(r["category"]),
        name=r["name"], description=r["description"], mandatory=r["mandatory"],
        source=EvidenceRef(document_id=r["document_id"], page_number=r["source_page"],
                           block_ids=[f"block_{r['source_page']:04d}_0001"],
                           source_text=r["source_text"]),
    )


def _material_records(project_id, parsed_docs, documents):
    from app.services.analysis.retrieval import MaterialRecord
    return [MaterialRecord(project_id=project_id, document=parsed_docs[d["document_id"]])
            for d in documents
            if d["project_id"] == project_id and d["document_role"] == "enterprise_material"
            and d["document_id"] in parsed_docs]


def stage_b(documents, requirements, parsed_local, *, allow_external, ml_python, project_ids):
    from app.core.config import Settings
    from app.schemas.pipeline import preset_pipeline_config
    from app.services.retrieval.factory import build_retriever_factory

    projects = project_ids or sorted({d["project_id"] for d in documents})
    offline = Settings(_env_file=None)
    real = Settings()

    def run_variant(name: str, factory_for_project) -> dict[str, Any]:
        per_project: dict[str, Any] = {}
        agg = dict(has_evidence=0, any_hit=0, ev_hit=0, ev_total=0, mrr_sum=0.0,
                   missing_total=0, missing_false=0, missing_candidates=0, latency_ms=[])
        wall = time.perf_counter()
        for pid in projects:
            reqs = [r for r in requirements if r["project_id"] == pid]
            retriever = factory_for_project(pid)
            p_agg = dict(has_evidence=0, any_hit=0, ev_hit=0, ev_total=0, mrr_sum=0.0,
                         missing_total=0, missing_false=0, missing_candidates=0, latency_ms=[])
            for r in reqs:
                started = time.perf_counter()
                candidates, _trace = retriever.search_with_trace(
                    project_id=pid, requirement=_golden_requirement(r), top_k=6, min_score=0.05)
                p_agg["latency_ms"].append((time.perf_counter() - started) * 1000)
                cand_keys = [(c.document_id, c.page_number) for c in candidates]
                if r["expected_status"] == "missing" or not r["evidence"]:
                    p_agg["missing_total"] += 1
                    p_agg["missing_false"] += int(bool(candidates))
                    p_agg["missing_candidates"] += len(candidates)
                    continue
                ev_keys = {(e["document_id"], e["page_number"]) for e in r["evidence"]}
                hits = [i for i, k in enumerate(cand_keys, 1) if k in ev_keys]
                p_agg["has_evidence"] += 1
                p_agg["any_hit"] += int(bool(hits))
                p_agg["ev_hit"] += len(ev_keys & set(cand_keys))
                p_agg["ev_total"] += len(ev_keys)
                p_agg["mrr_sum"] += (1.0 / hits[0]) if hits else 0.0
            per_project[pid] = _summarize(p_agg)
            for k in ("has_evidence", "any_hit", "ev_hit", "ev_total", "mrr_sum",
                      "missing_total", "missing_false", "missing_candidates"):
                agg[k] += p_agg[k]
            agg["latency_ms"].extend(p_agg["latency_ms"])
        out = _summarize(agg)
        out["wall_seconds"] = round(time.perf_counter() - wall, 3)
        out["per_project"] = per_project
        return out

    results: dict[str, Any] = {}
    # BM25（本地隐私档检索面对照）
    privacy = preset_pipeline_config("local_privacy_v1")
    factory = build_retriever_factory(privacy, offline)
    results["bm25_local"] = run_variant(
        "bm25_local", lambda pid: factory(_material_records(pid, parsed_local, documents)))

    # 本地混合（本地向量+reranker）
    enhanced = preset_pipeline_config("local_enhanced_v1")
    client, embedder, reranker, load_error = _local_ml_providers(enhanced, ml_python)
    if embedder is not None and reranker is not None:
        try:
            factory = build_retriever_factory(enhanced, offline, embedder=embedder, reranker=reranker)
            results["hybrid_local"] = run_variant(
                "hybrid_local", lambda pid: factory(_material_records(pid, parsed_local, documents)))
        finally:
            client.close()
    else:
        results["hybrid_local"] = {"status": "skipped", "reason": f"local ML unavailable: {load_error}"}

    # 远程混合（SiliconFlow 4B）
    if allow_external and real.remote_embedding_configured and real.remote_reranker_configured:
        remote_preset = preset_pipeline_config("remote_quality_v1")
        factory = build_retriever_factory(remote_preset, real)
        results["hybrid_remote"] = run_variant(
            "hybrid_remote", lambda pid: factory(_material_records(pid, parsed_local, documents)))
    else:
        results["hybrid_remote"] = {"status": "skipped",
                                    "reason": "needs --allow-external + SiliconFlow configured"}
    return results


def _summarize(a: dict[str, Any]) -> dict[str, Any]:
    lat = sorted(a.get("latency_ms") or [])
    def pct(q: float):
        if not lat:
            return None
        idx = min(len(lat) - 1, int(round(q * (len(lat) - 1))))
        return round(lat[idx], 2)
    return {
        "success_any@6": round(a["any_hit"] / a["has_evidence"], 4) if a["has_evidence"] else None,
        "evidence_recall@6": round(a["ev_hit"] / a["ev_total"], 4) if a["ev_total"] else None,
        "mrr": round(a["mrr_sum"] / a["has_evidence"], 4) if a["has_evidence"] else None,
        "missing_false_retrieval_rate": round(a["missing_false"] / a["missing_total"], 4)
        if a["missing_total"] else None,
        "missing_avg_candidates": round(a["missing_candidates"] / a["missing_total"], 3)
        if a["missing_total"] else None,
        "n_has_evidence": a["has_evidence"],
        "n_missing": a["missing_total"],
        "latency_p50_ms": pct(0.5),
        "latency_p95_ms": pct(0.95),
    }


def _local_ml_providers(preset, ml_python: str | None):
    from app.services.retrieval.local_ml_client import LocalMLClient, WorkerEmbeddingProvider, WorkerReranker
    client = LocalMLClient(ml_python)
    try:
        embedder = WorkerEmbeddingProvider.load(
            client, model_id=preset.embedding.model_id or "Qwen/Qwen3-Embedding-0.6B",
            revision=preset.embedding.revision, max_length=preset.embedding.max_length,
            batch_size=preset.embedding.batch_size,
            query_instruction=preset.embedding.query_instruction)
        reranker = WorkerReranker.load(
            client, model_id=preset.reranker.model_id or "Qwen/Qwen3-Reranker-0.6B",
            revision=preset.reranker.revision, max_length=preset.reranker.max_length,
            batch_size=preset.reranker.batch_size, instruction=preset.reranker.instruction)
        return client, embedder, reranker, None
    except Exception as exc:  # noqa: BLE001
        reason = f"{type(exc).__name__}: {exc}"
        try:
            client.close()
        except Exception:  # noqa: BLE001, S110
            pass
        return None, None, None, reason


# ---------------------------------------------------------------------------
# Stage C
# ---------------------------------------------------------------------------

class TaggingCachingProvider:
    """按 LLM tag 隔离缓存键 + 累计 token 用量（成本核算）。

    缓存两层：进程内 dict + 可选磁盘缓存（按 key 哈希存 JSON）。
    磁盘命中不重复计 token（真实调用未发生，费用按实际调用计）。
    """

    def __init__(self, inner: Any, tag: str, *, namespace: str | None = None,
                 disk_cache_dir: Path | None = None) -> None:
        self._inner = inner
        self.tag = tag
        self._cache: dict[str, Any] = {}
        self.hits = 0
        self.misses = 0
        self.disk_hits = 0
        self.disk_enabled = disk_cache_dir is not None
        self._disk_dir = disk_cache_dir
        self._namespace = namespace or tag
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0

    @property
    def provider_name(self) -> str:
        return getattr(self._inner, "provider_name", "openai_compatible")

    def clear_memory_caches(self) -> None:
        self._cache.clear()

    def _disk_path(self, key: str) -> Path | None:
        if not self.disk_enabled or self._disk_dir is None:
            return None
        safe_ns = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in self._namespace)
        return self._disk_dir / safe_ns / f"{key}.json"

    def _disk_load(self, key: str, response_model: Any):
        path = self._disk_path(key)
        if path is None or not path.is_file() or response_model is None:
            return None
        try:
            from app.providers.llm.provider import LLMCallResult
            from app.schemas.provider import ProviderRunMeta
            data = json.loads(path.read_text())
            return LLMCallResult(
                value=response_model.model_validate(data["value"]),
                run=ProviderRunMeta.model_validate(data["run"]),
            )
        except Exception:  # noqa: BLE001 - corrupt/unreadable disk entry: fall through to live call
            return None

    def _disk_store(self, key: str, result: Any) -> None:
        path = self._disk_path(key)
        if path is None:
            return
        try:
            _atomic_write_json(path, {
                "value": result.value.model_dump(mode="json"),
                "run": result.run.model_dump(mode="json"),
            })
        except Exception:  # noqa: BLE001 - serialization varies by response model; memory cache still applies
            pass

    def complete_json(self, **kwargs: Any):
        payload = kwargs.get("user_payload", {})
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        key = hashlib.sha256(
            f"{self.tag}\n{kwargs.get('prompt_version')}\n{kwargs.get('system_prompt')}\n{canonical}".encode()
        ).hexdigest()
        if key in self._cache:
            self.hits += 1
            return self._cache[key]
        disk_result = self._disk_load(key, kwargs.get("response_model"))
        if disk_result is not None:
            self._cache[key] = disk_result
            self.hits += 1
            self.disk_hits += 1
            return disk_result
        self.misses += 1
        result = self._inner.complete_json(**kwargs)
        usage = getattr(getattr(result, "run", None), "token_usage", None)
        if usage is not None:
            self.prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
            self.completion_tokens += int(getattr(usage, "completion_tokens", 0) or 0)
            self.total_tokens += int(getattr(usage, "total_tokens", 0) or 0)
        self._cache[key] = result
        self._disk_store(key, result)
        return result

    def usage_snapshot(self) -> dict[str, int]:
        return {"prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "total_tokens": self.total_tokens,
                "cache_hits": self.hits, "disk_cache_hits": self.disk_hits,
                "cache_misses": self.misses}


def _settings_for_tag(tag: str, args) -> Any:
    from app.core.config import Settings
    from pydantic import SecretStr
    real = Settings()
    if tag == "remote":
        return real.model_copy(update={
            "llm_reasoning_effort": "none",
            "llm_enable_thinking": None,
            "llm_timeout_seconds": 180.0,
            "llm_max_retries": 1,
            "llm_temperature": 0.0,
            "llm_max_tokens": None,   # 显式隔离：防止 .env 的 LLM_MAX_TOKENS 泄漏到远程档
        })
    if tag == "local8b":
        return real.model_copy(update={
            "llm_base_url": args.local_base_url,
            "llm_model": args.local_model,
            "llm_api_key": SecretStr("local-vllm"),
            "llm_reasoning_effort": None,
            "llm_enable_thinking": False,
            "llm_timeout_seconds": 600.0,
            "llm_max_retries": 1,
            "llm_temperature": 0.0,
            "llm_max_tokens": 4096,
        })
    if tag == "local14b":
        return real.model_copy(update={
            "llm_base_url": args.local_base_url,
            "llm_model": args.local14_model,
            "llm_api_key": SecretStr("local-vllm"),
            "llm_reasoning_effort": None,
            "llm_enable_thinking": False,
            "llm_timeout_seconds": 600.0,
            "llm_max_retries": 1,
            "llm_temperature": 0.0,
            "llm_max_tokens": 4096,
        })
    raise ValueError(tag)


def _stage_c_fingerprint(args, tiers: list[str]) -> str:
    components: dict[str, Any] = {
        "documents_jsonl_sha256": sha256_file(DATASET_DIR / "documents.jsonl"),
        "requirements_jsonl_sha256": sha256_file(DATASET_DIR / "requirements.jsonl"),
        "tiers": sorted(tiers),
        "llm_runs": args.llm_runs,
        "max_prompt_block_chars": args.max_prompt_block_chars,
        "ml_python": args.ml_python or "",
        "llm_endpoints": {},
    }
    for tag in sorted({TIER_DEFS[t]["llm"] for t in tiers}):
        settings = _settings_for_tag(tag, args)
        components["llm_endpoints"][tag] = {
            "base_url": settings.llm_base_url,
            "model": settings.llm_model,
            "enable_thinking": settings.llm_enable_thinking,
            "reasoning_effort": settings.llm_reasoning_effort,
            "temperature": settings.llm_temperature,
            "max_tokens": settings.llm_max_tokens,
        }
    canonical = json.dumps(components, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _load_checkpoints(checkpoint_dir: Path | None, fingerprint: str) -> tuple[dict[str, Any], dict[str, Any]]:
    loaded: dict[str, Any] = {}
    info: dict[str, Any] = {"loaded": 0, "fingerprint_mismatch_files": 0, "corrupt_files": 0}
    if checkpoint_dir is None or not checkpoint_dir.is_dir():
        return loaded, info
    for path in sorted(checkpoint_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except Exception:  # noqa: BLE001
            info["corrupt_files"] += 1
            continue
        if data.get("fingerprint") != fingerprint:
            info["fingerprint_mismatch_files"] += 1
            continue
        result = data.get("result") or {}
        if result.get("status") == "completed" and data.get("key"):
            loaded[data["key"]] = result
    info["loaded"] = len(loaded)
    return loaded, info


def _write_checkpoint(checkpoint_dir: Path | None, key: str, result: dict[str, Any], fingerprint: str) -> None:
    if checkpoint_dir is None or result.get("status") != "completed":
        return
    try:
        _atomic_write_json(checkpoint_dir / (key.replace("::", "__") + ".json"),
                           {"key": key, "fingerprint": fingerprint, "result": result})
    except Exception:  # noqa: BLE001 - checkpoint is best-effort; final report remains authoritative
        pass


def stage_c(documents, requirements, parsed_by_channel, *, args, tiers, project_ids,
            checkpoint_dir: Path | None = None, resume: bool = False):
    from datetime import date as _date
    from app.core.config import Settings
    from app.ports import AnalysisInput
    from app.providers.llm import OpenAICompatibleProvider
    from app.schemas.pipeline import preset_pipeline_config
    from app.schemas.project import Project
    from app.services.analysis.engine import AnalysisEngine
    from app.services.retrieval.factory import build_retriever_factory

    if not tiers:
        return {"status": "skipped", "reason": "no tiers selected"}
    real = Settings()
    fingerprint = _stage_c_fingerprint(args, tiers)
    loaded_checkpoints, resume_info = _load_checkpoints(checkpoint_dir, fingerprint) if resume else ({}, {"loaded": 0})
    providers: dict[str, TaggingCachingProvider] = {}
    for tag in {TIER_DEFS[t]["llm"] for t in tiers}:
        tag_settings = _settings_for_tag(tag, args)
        providers[tag] = TaggingCachingProvider(
            OpenAICompatibleProvider(tag_settings), tag,
            namespace=(f"{tag}-{tag_settings.llm_model}"
                       f"-t{tag_settings.llm_temperature}"
                       f"-m{tag_settings.llm_max_tokens}"),
            disk_cache_dir=args.parse_cache_dir.parent / "llm_cache",
        )

    enhanced_preset = preset_pipeline_config("local_enhanced_v1")
    ml_client = ml_embedder = ml_reranker = None
    ml_error = None
    if any(TIER_DEFS[t]["needs_ml"] for t in tiers):
        ml_client, ml_embedder, ml_reranker, ml_error = _local_ml_providers(enhanced_preset, args.ml_python)

    projects = project_ids or sorted({d["project_id"] for d in documents})
    policies = {d["document_id"]: make_document(d) for d in documents}
    results: dict[str, Any] = {}
    resumed_keys: list[str] = []
    try:
        for pid in projects:
            gold = {r["requirement_id"]: r for r in requirements if r["project_id"] == pid}
            project = Project(id=pid, name=f"benchmark_v2 {pid}")
            project_policies = {k: v for k, v in policies.items() if v.project_id == pid}
            for tier_id in tiers:
                tdef = TIER_DEFS[tier_id]
                channel = tdef["parser"]
                parsed_docs = parsed_by_channel.get(channel) or {}
                if channel == "mineru" and not parsed_docs:
                    results[f"{tier_id}::{pid}"] = {"status": "skipped", "reason": "MinerU parses unavailable"}
                    continue
                if tdef["needs_ml"] and (ml_embedder is None or ml_reranker is None):
                    results[f"{tier_id}::{pid}"] = {"status": "skipped",
                                                    "reason": f"local ML unavailable: {ml_error}"}
                    continue
                preset = preset_pipeline_config(tdef["preset"])
                kwargs: dict[str, Any] = {"document_policies": project_policies}
                if tdef["needs_ml"]:
                    kwargs.update(embedder=ml_embedder, reranker=ml_reranker)
                try:
                    factory = build_retriever_factory(preset, real, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    results[f"{tier_id}::{pid}"] = {"status": "skipped",
                                                    "error": f"{type(exc).__name__}: {exc}"}
                    continue
                for run_idx in range(1, args.llm_runs + 1):
                    key = f"{tier_id}::{pid}" + (f"::run{run_idx}" if args.llm_runs > 1 else "")
                    if key in loaded_checkpoints:
                        results[key] = loaded_checkpoints[key]
                        resumed_keys.append(key)
                        print(f"resume: skip completed {key}", file=sys.stderr)
                        continue
                    provider = providers[tdef["llm"]]
                    if run_idx > 1:
                        provider.clear_memory_caches()
                        provider.disk_enabled = False
                    else:
                        provider.disk_enabled = True
                    usage_before = provider.usage_snapshot()
                    engine = AnalysisEngine(provider, document_policies=project_policies,
                                            retriever_factory=factory,
                                            max_prompt_block_chars=args.max_prompt_block_chars)
                    request = AnalysisInput(
                        project=project, tender=parsed_docs[f"{pid}_tender"],
                        enterprise_materials=[parsed_docs[d["document_id"]]
                                              for d in documents
                                              if d["project_id"] == pid
                                              and d["document_role"] == "enterprise_material"
                                              and d["document_id"] in parsed_docs],
                        base_date=_date(2026, 8, 28),
                    )
                    started = time.perf_counter()
                    try:
                        result, _diag = engine.analyze_with_diagnostics(request)
                    except Exception as exc:  # noqa: BLE001
                        results[key] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}",
                                        "seconds": round(time.perf_counter() - started, 3)}
                        continue
                    seconds = round(time.perf_counter() - started, 3)
                    generated = result.requirements
                    match_by_req = {m.requirement_id: m for m in result.matches}
                    used: set[str] = set()
                    matched_gold = correct = 0
                    per_req = []
                    for gid, grow in gold.items():
                        chosen = None
                        for cand in generated:
                            if cand.id in used:
                                continue
                            if cand.source.page_number != grow["source_page"]:
                                continue
                            gn, cn = norm_ws(grow["source_text"]), norm_ws(cand.source.source_text)
                            if gn in cn or cn in gn:
                                chosen = cand
                                break
                        if chosen is None:
                            per_req.append({"requirement_id": gid,
                                            "expected_status": grow["expected_status"],
                                            "extracted": False, "actual_status": None})
                            continue
                        used.add(chosen.id)
                        matched_gold += 1
                        m = match_by_req.get(chosen.id)
                        actual = m.status.value if m else None
                        correct += int(actual == grow["expected_status"])
                        per_req.append({"requirement_id": gid,
                                        "expected_status": grow["expected_status"],
                                        "extracted": True, "actual_status": actual})
                    usage_after = provider.usage_snapshot()
                    results[key] = {
                        "status": "completed", "seconds": seconds,
                        "tier": tier_id, "parser_channel": channel, "llm_tag": tdef["llm"],
                        "preset": tdef["preset"],
                        "requirements_extracted": len(generated),
                        "gold_matched": matched_gold, "gold_total": len(gold),
                        "extraction_recall": round(matched_gold / len(gold), 4) if gold else None,
                        "status_accuracy_on_matched": round(correct / matched_gold, 4) if matched_gold else None,
                        "status_accuracy_overall": round(correct / len(gold), 4) if gold else None,
                        "token_usage_run": {k: usage_after[k] - usage_before[k]
                                            for k in ("prompt_tokens", "completion_tokens", "total_tokens")},
                        "per_requirement": per_req,
                    }
                    _write_checkpoint(checkpoint_dir, key, results[key], fingerprint)
    finally:
        if ml_client is not None:
            try:
                ml_client.close()
            except Exception:  # noqa: BLE001, S110
                pass
    for tag, provider in providers.items():
        results[f"_provider_usage::{tag}"] = provider.usage_snapshot()
    results["_resume"] = {
        "enabled": resume,
        "checkpoint_dir": str(checkpoint_dir) if checkpoint_dir else None,
        "fingerprint": fingerprint,
        "loaded": resume_info.get("loaded", 0),
        "fingerprint_mismatch_files": resume_info.get("fingerprint_mismatch_files", 0),
        "corrupt_files": resume_info.get("corrupt_files", 0),
        "skipped_completed_keys": resumed_keys,
        "note": "provider_usage 只累计本次进程实际调用；checkpoint 命中的条目 token 已计入各自 token_usage_run",
    }
    return results


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stages", default="A,B", help="comma list subset of A,B,C")
    ap.add_argument("--tiers", default="t1_local,t2_local_enhanced,t3_hybrid,t4_remote",
                    help="comma list of tier ids (stage C)")
    ap.add_argument("--projects", default=None, help="comma-separated project ids")
    ap.add_argument("--allow-external", action="store_true")
    ap.add_argument("--ml-python", default=None)
    ap.add_argument("--local-base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--local-model", default="Qwen3-8B")
    ap.add_argument("--local14-model", default="Qwen3-14B-GPTQ")
    ap.add_argument("--llm-runs", type=int, default=1)
    ap.add_argument("--max-prompt-block-chars", type=int, default=6000,
                    help="Stage C 引擎 prompt chunk 大小（四档统一默认 6000；12000 时本地 8B 长输出尾部易超时/枚举违规，见 t1 RESULT）")
    ap.add_argument("--resume", action="store_true",
                    help="Stage C 跳过 checkpoint 中指纹匹配的已完成条目（断点续跑）")
    ap.add_argument("--checkpoint-dir", type=Path, default=None,
                    help="Stage C checkpoint 目录（默认 <parse-cache-dir>/../stage_c_checkpoints）")
    ap.add_argument("--parse-mineru", action="store_true",
                    help="also parse all documents via MinerU for Stage A (in addition to Stage C t4)")
    ap.add_argument("--report-dir", type=Path,
                    default=REPO_ROOT / "data" / "tmp" / "benchmark_v2" / "reports")
    ap.add_argument("--parse-cache-dir", type=Path,
                    default=REPO_ROOT / "data" / "tmp" / "benchmark_v2" / "parsed_cache")
    args = ap.parse_args()

    documents = load_jsonl("documents.jsonl")
    requirements = load_jsonl("requirements.jsonl")
    project_ids = [p.strip() for p in args.projects.split(",") if p.strip()] if args.projects else None
    if project_ids:
        documents = [d for d in documents if d["project_id"] in project_ids]
        requirements = [r for r in requirements if r["project_id"] in project_ids]
    stages = {s.strip().upper() for s in args.stages.split(",") if s.strip()}
    tiers = [t.strip() for t in args.tiers.split(",") if t.strip()]

    report: dict[str, Any] = {
        "benchmark": "benchmark_v2_synthetic_v1",
        "quality_conclusion_allowed": False,
        "label_provenance": "synthetic_generator",
        "stages": sorted(stages),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "projects": project_ids or sorted({d["project_id"] for d in documents}),
        "tiers": tiers if "C" in stages else [],
    }

    parsed_local = None
    if stages & {"A", "B", "C"}:
        parsed_local, meta_local = parse_local_all(
            documents, args.parse_cache_dir / "local")
        report["parse_local_meta"] = meta_local
    parsed_mineru: dict[str, Any] = {}
    if args.parse_mineru or ("C" in stages and "t4_remote" in tiers):
        parsed_mineru, meta_mineru = parse_mineru_all(
            documents, args.parse_cache_dir / "mineru", args.allow_external)
        report["parse_mineru_meta"] = meta_mineru
    parsed_by_channel = {"local": parsed_local or {}, "mineru": parsed_mineru}

    if "A" in stages:
        report["stage_a"] = {
            "local": stage_a_channel(documents, requirements, parsed_local or {}, "local"),
        }
        if parsed_mineru:
            report["stage_a"]["mineru"] = stage_a_channel(
                documents, requirements, parsed_mineru, "mineru")
        else:
            report["stage_a"]["mineru"] = {"status": "skipped",
                                           "reason": "MinerU parses unavailable (need --allow-external)"}
    if "B" in stages:
        report["stage_b"] = stage_b(
            documents, requirements, parsed_local or {},
            allow_external=args.allow_external, ml_python=args.ml_python,
            project_ids=project_ids)
    if "C" in stages:
        if not args.allow_external and any(TIER_DEFS[t]["llm"] == "remote" for t in tiers):
            print("warning: remote tiers selected without --allow-external; "
                  "they will still call configured remote endpoints. Pass the flag to acknowledge.",
                  file=sys.stderr)
        checkpoint_dir = args.checkpoint_dir or (args.parse_cache_dir.parent / "stage_c_checkpoints")
        report["stage_c"] = stage_c(
            documents, requirements, parsed_by_channel, args=args,
            tiers=tiers, project_ids=project_ids,
            checkpoint_dir=checkpoint_dir, resume=args.resume)

    args.report_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    json_path = args.report_dir / f"benchmark_v2_{stamp}.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    md_lines = [
        "# benchmark_v2 report (raw)",
        "",
        "> 合成金标：quality_conclusion_allowed=false。正式对比报告见 REPORT.md（人工汇总后定稿）。",
        "",
        "```json",
        json.dumps({k: report.get(k) for k in ("stage_a", "stage_b") if k in report},
                   ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if "stage_c" in report:
        md_lines.append("## Stage C summary")
        for key, val in report["stage_c"].items():
            if isinstance(val, dict) and val.get("status") == "completed":
                md_lines.append(
                    f"- {key}: recall={val.get('extraction_recall')} "
                    f"status_on_matched={val.get('status_accuracy_on_matched')} "
                    f"status_overall={val.get('status_accuracy_overall')} "
                    f"seconds={val.get('seconds')} tokens={val.get('token_usage_run')}")
            else:
                md_lines.append(f"- {key}: {val if not isinstance(val, dict) else val.get('status')}")
    md_path = args.report_dir / f"benchmark_v2_{stamp}.md"
    md_path.write_text("\n".join(md_lines) + "\n")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
