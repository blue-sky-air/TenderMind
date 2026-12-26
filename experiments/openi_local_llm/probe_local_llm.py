"""探针:验证 TenderMind 本地 LLM 路由(local_default)对一个 OpenAI 兼容端点的可用性。

在 OpenI 云脑调试任务容器内使用:先在另一终端运行 serve_vllm.sh(仅 127.0.0.1),
再运行本脚本。它不连数据库、不起服务,直接复用生产代码路径:

1. 健康检查 GET /v1/models;
2. 严格 JSON 冒烟:生产 OpenAICompatibleProvider.complete_json(temperature=0、
   无 response_format、json.loads + Pydantic 严格校验),重复 N 次;
3. 路由解析检查:LLM_LOCAL_TESTED=false 时解析器应以 route_not_tested 拦截
   local_default=true 时应放行且出站目标不含 llm(本地端点语义);
4. --full-pipeline:用真实 AnalysisEngine 在一个合成项目上跑完整流水线
   (本地解析已冻结块 + BM25 + 模型匹配 + 确定性规则),与金标准对照。

端点配置优先级:--base-url/--model/--api-key 参数 > LLM_LOCAL_* 环境变量 >
LLM_* 环境变量。本地端点不需要真实密钥,vLLM 未设 --api-key 时接受任意 Bearer。

用法(在仓库根目录、能 import backend 的环境):
  LLM_LOCAL_BASE_URL=http://127.0.0.1:8000/v1 LLM_LOCAL_MODEL=tendermind-local \
  LLM_LOCAL_API_KEY=local-test \
  backend/.venv/bin/python experiments/openi_local_llm/probe_local_llm.py --full-pipeline
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
import time
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class _Smoke(BaseModel):
    deadline: str = Field(description="投标截止日期,格式 YYYY-MM-DD")
    certificate: str = Field(description="要求的证书名称")


def _load_settings(args: argparse.Namespace):
    from app.core.config import Settings

    base_url = (
        args.base_url
        or os.environ.get("LLM_LOCAL_BASE_URL")
        or os.environ.get("LLM_BASE_URL")
        or ""
    )
    model = (
        args.model
        or os.environ.get("LLM_LOCAL_MODEL")
        or os.environ.get("LLM_MODEL")
        or ""
    )
    api_key = (
        args.api_key
        or os.environ.get("LLM_LOCAL_API_KEY")
        or os.environ.get("LLM_API_KEY")
        or "local-test"
    )
    if not base_url.strip() or not model.strip():
        raise SystemExit(
            "缺少端点配置:设置 LLM_LOCAL_BASE_URL 与 LLM_LOCAL_MODEL,"
            "或用 --base-url/--model 参数传入"
        )
    from pydantic import SecretStr

    settings = Settings()
    return settings.model_copy(
        update={
            "llm_local_base_url": base_url,
            "llm_local_api_key": SecretStr(api_key),
            "llm_local_model": model,
            # 结构化抽取关思考;vLLM 侧另由 serve 脚本的 chat-template-kwargs 关闭。
            "llm_enable_thinking": False,
            "llm_reasoning_effort": None,
            "llm_timeout_seconds": 180.0,
            "llm_max_retries": 0,
        }
    )


def _health_check(base_url: str, api_key: str) -> None:
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                f"{base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # 探针只需报告失败原因
        raise SystemExit(
            f"[health] FAIL: GET /v1/models 失败({type(exc).__name__}: {exc})。"
            "先在另一终端运行 serve_vllm.sh 并等待 /health 就绪。"
        ) from exc
    ids = [item.get("id") for item in data.get("data", [])]
    print(f"[health] OK ({(time.perf_counter() - started) * 1000:.0f} ms) models={ids}")


def _resolver_check(settings) -> None:
    from app.schemas.document import ExternalTargets
    from app.schemas.pipeline import LLM_ROUTE_LOCAL, preset_pipeline_config
    from app.services.pipeline.availability import ProviderAvailability
    from app.services.pipeline.resolver import LLMRouteAvailability, resolve_pipeline

    selected = preset_pipeline_config("local_privacy_v1")
    selected.llm.route_id = LLM_ROUTE_LOCAL
    # 文档未授权任何外部目标:本地路由应放行(不外发),远程路由会被拦截。
    denied = [type("Doc", (), {"id": "probe-doc", "targets": ExternalTargets()})()]
    for tested in (False, True):
        availability = ProviderAvailability(
            mineru_configured=False,
            remote_embedding_configured=False,
            remote_reranker_configured=False,
            local_embedding_available=False,
            local_reranker_available=False,
            llm_routes={
                LLM_ROUTE_LOCAL: LLMRouteAvailability(
                    available=True, is_local_endpoint=True, tested=tested
                )
            },
        )
        resolution = resolve_pipeline(selected, denied, availability)  # type: ignore[arg-type]
        if tested:
            ok = resolution.snapshot is not None and "llm" not in resolution.snapshot.outbound_targets
            print(
                f"[resolver] LLM_LOCAL_TESTED=true -> "
                f"{'OK 放行且出站目标不含 llm' if ok else 'FAIL'} "
                f"blockers={[(b.module, b.reason_code) for b in resolution.blockers]}"
            )
        else:
            codes = [b.reason_code for b in resolution.blockers]
            print(
                f"[resolver] LLM_LOCAL_TESTED=false -> "
                f"{'OK 按预期拦截 route_not_tested' if 'route_not_tested' in codes else 'FAIL'} "
                f"blockers={codes}"
            )
    _ = settings  # 可用性由本探针显式构造,与真实端点无关


def _json_smoke(settings, reps: int) -> bool:
    from app.providers.llm.provider import LLMRequestError, OpenAICompatibleProvider
    from app.schemas.document import DataPolicy
    from app.worker.providers import _llm_provider_for_route

    provider = _llm_provider_for_route(settings, route_id="local_default")
    assert isinstance(provider, OpenAICompatibleProvider)
    source = [DataPolicy(data_origin="synthetic")]
    payload = {
        "text": "投标人须提交有效的 ISO9001 质量管理体系认证证书,且投标文件递交截止日期为2026年9月30日。"
    }
    passed = 0
    for index in range(1, reps + 1):
        started = time.perf_counter()
        try:
            result = provider.complete_json(
                system_prompt="你负责从文本中抽取结构化信息。只输出一个 JSON 对象,不要解释、不要代码围栏。",
                user_payload=payload,
                prompt_version="openi_probe_smoke_v1",
                response_model=_Smoke,
                source_documents=source,
            )
        except LLMRequestError as exc:
            print(
                f"[smoke {index}/{reps}] FAIL code={exc.code} "
                f"({(time.perf_counter() - started):.1f}s) {exc.safe_message}"
            )
            continue
        value_ok = result.value.deadline == "2026-09-30" and "ISO9001" in result.value.certificate
        passed += int(value_ok)
        print(
            f"[smoke {index}/{reps}] {'OK' if value_ok else 'WRONG-VALUE'} "
            f"({(time.perf_counter() - started):.1f}s) deadline={result.value.deadline} "
            f"certificate={result.value.certificate} tokens={result.run.token_usage}"
        )
    print(f"[smoke] {passed}/{reps} 通过")
    return passed == reps


def _load_benchmark_module():
    path = REPO_ROOT / "evaluation" / "synthetic_e2e" / "run_benchmark.py"
    spec = importlib.util.spec_from_file_location("synthetic_benchmark", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _full_pipeline(settings, project_id: str | None) -> None:
    from datetime import date as _date

    from app.ports import AnalysisInput
    from app.schemas.document import Document
    from app.schemas.pipeline import preset_pipeline_config
    from app.schemas.project import Project
    from app.services.analysis.engine import AnalysisEngine
    from app.services.retrieval.factory import build_retriever_factory
    from app.worker.providers import _llm_provider_for_route

    bench = _load_benchmark_module()
    documents, _queries, _judgments, expected, parsed_docs, _splits = bench._load_dataset(
        bench.DATASET_DIR
    )
    project_ids = sorted({d["project_id"] for d in documents})
    chosen_id = project_id or project_ids[0]
    if chosen_id not in project_ids:
        raise SystemExit(f"项目 {chosen_id} 不在合成集中,可选: {project_ids}")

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
                "size_bytes": bench.resolve_local_path(record["local_path"]).stat().st_size,
                "storage_path": record["local_path"],
                "page_count": record["page_count"],
            }
        )
    project_docs = [d for d in documents if d["project_id"] == chosen_id]
    tender_record = next(d for d in project_docs if d["document_role"] == "tender")
    expected_by_req = {
        row["requirement_id"]: row
        for row in expected
        if row.get("item_type") == "requirement" and row.get("project_id", chosen_id) == chosen_id
    }
    preset = preset_pipeline_config("local_privacy_v1")  # BM25 检索,无远程依赖
    preset.llm.route_id = "local_default"
    project_policies = {
        doc_id: policy
        for doc_id, policy in policies.items()
        if policy.project_id == chosen_id
    }
    factory = build_retriever_factory(preset, settings, document_policies=project_policies)
    provider = _llm_provider_for_route(settings, route_id="local_default")
    engine = AnalysisEngine(
        provider, document_policies=project_policies, retriever_factory=factory
    )
    request = AnalysisInput(
        project=Project(id=chosen_id, name="openi local llm probe"),
        tender=parsed_docs[tender_record["document_id"]],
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
    except Exception as exc:  # noqa: BLE001 - 探针如实报告首个失败阶段
        stats = provider.stats
        print(
            f"[full-pipeline] FAIL project={chosen_id} "
            f"seconds={time.perf_counter() - started:.1f} "
            f"error={type(exc).__name__}: {getattr(exc, 'safe_message', exc)} "
            f"code={getattr(exc, 'code', None)} "
            f"provider(attempts={stats.attempts} json_fail={stats.json_failures} "
            f"schema_fail={stats.schema_failures} http_fail={stats.http_failures})"
        )
        return
    seconds = time.perf_counter() - started

    match_by_req = {item.requirement_id: item for item in result.matches}
    used: set[str] = set()
    matched_gold = 0
    status_correct = 0
    status_total = 0
    for gold in expected_by_req.values():
        chosen = None
        for candidate in result.requirements:
            if candidate.id in used:
                continue
            if candidate.source.page_number != gold["source_page"]:
                continue
            gold_norm = bench.norm_ws(gold["source_quote"])
            cand_norm = bench.norm_ws(candidate.source.source_text)
            if gold_norm in cand_norm or cand_norm in gold_norm:
                chosen = candidate
                break
        if chosen is None:
            continue
        used.add(chosen.id)
        matched_gold += 1
        match = match_by_req.get(chosen.id)
        if match is not None:
            status_total += 1
            status_correct += int(match.status.value == gold["expected_status"])
    stats = provider.stats
    print(
        f"[full-pipeline] project={chosen_id} seconds={seconds:.1f} "
        f"extracted={len(result.requirements)} gold={len(expected_by_req)} "
        f"recall={matched_gold}/{len(expected_by_req)} "
        f"status_acc_on_matched={status_correct}/{status_total} "
        f"provider(attempts={stats.attempts} json_fail={stats.json_failures} "
        f"schema_fail={stats.schema_failures} http_fail={stats.http_failures})"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--full-pipeline", action="store_true")
    parser.add_argument("--project", default=None, help="合成项目 id(默认第一个)")
    parser.add_argument("--skip-resolver", action="store_true")
    args = parser.parse_args()

    settings = _load_settings(args)
    base_url = settings.llm_local_base_url or ""
    api_key = settings.llm_local_api_key.get_secret_value()  # type: ignore[union-attr]
    print(f"[config] base_url={base_url} model={settings.llm_local_model}")
    _health_check(base_url, api_key)
    if not args.skip_resolver:
        _resolver_check(settings)
    smoke_ok = _json_smoke(settings, max(1, args.reps))
    if args.full_pipeline:
        _full_pipeline(settings, args.project)
    return 0 if smoke_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
