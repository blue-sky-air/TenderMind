from __future__ import annotations

from app.schemas.enums import DocumentRole, MaterialType, RequirementCategory
from app.schemas.evidence import EvidenceRef
from app.schemas.requirement import Requirement
from app.services.analysis.retrieval import EvidenceIndex, MaterialRecord
from tests.analysis.helpers import make_parsed_document


def _req(name: str, description: str, source_text: str, category=RequirementCategory.qualification):
    return Requirement(
        id="req_1",
        project_id="proj_1",
        category=category,
        name=name,
        description=description,
        mandatory=True,
        source=EvidenceRef(
            document_id="tender_1",
            page_number=1,
            block_ids=["tender_block"],
            source_text=source_text,
        ),
    )


def _index() -> EvidenceIndex:
    def mat(doc_id, material_type, text, project_id="proj_1"):
        return MaterialRecord(
            project_id=project_id,
            document=make_parsed_document(
                doc_id,
                role=DocumentRole.enterprise_material,
                material_type=material_type,
                pages=[[(f"{doc_id}_b1", text)]],
            ),
        )

    return EvidenceIndex(
        [
            mat(
                "syn_001",
                MaterialType.business_license,
                "营业执照（副本） 名称 星澜智算科技（演示）有限公司 统一社会信用代码 DEMO-001",
            ),
            mat(
                "syn_002",
                MaterialType.certification,
                "质量管理体系认证证书 ISO 9001:2015 证书编号 CERT-1 有效期至 2027年05月31日",
            ),
            mat(
                "syn_003",
                MaterialType.certification,
                "信息安全管理体系认证证书 ISO/IEC 27001:2022 有效期至 2025年06月30日",
            ),
            mat(
                "syn_004",
                MaterialType.project_experience,
                "项目业绩证明 合同签订日期 2024年08月15日 合同金额 960万元",
            ),
            mat(
                "syn_006",
                MaterialType.project_experience,
                "项目业绩证明 供应商 星澜智算（演示）科技有限公司 统一社会信用代码 DEMO-099 "
                "合同签订日期 2024年08月21日",
            ),
            mat(
                "syn_009",
                MaterialType.technical_document,
                "技术参数响应表 GPU显存带宽 ≥4800 GB/s 1600 GB/s 卡间互联带宽 ≥900 GB/s 400 GB/s",
            ),
            mat(
                "foreign_doc",
                MaterialType.business_license,
                "营业执照（副本） 名称 其他项目公司",
                project_id="proj_other",
            ),
        ]
    )


def test_retrieval_requires_project_isolation_and_strong_topic_match() -> None:
    index = _index()
    license_req = _req(
        "营业执照",
        "投标人应提供营业执照副本扫描件",
        "提供营业执照副本扫描件",
    )
    hits = index.search(project_id="proj_1", requirement=license_req)
    assert [hit.document_id for hit in hits] == ["syn_001"]
    assert "foreign_doc" not in [hit.document_id for hit in hits]

    other_hits = index.search(project_id="proj_other", requirement=license_req)
    assert [hit.document_id for hit in other_hits] == ["foreign_doc"]


def test_retrieval_filters_material_type_before_bm25() -> None:
    index = _index()
    gpu_req = _req(
        "GPU参数",
        "显存带宽不低于4800 GB/s，卡间互联带宽不低于900 GB/s",
        "显存带宽不低于4800 GB/s，卡间互联带宽不低于900 GB/s",
        RequirementCategory.technical,
    )
    hits = index.search(project_id="proj_1", requirement=gpu_req)
    assert [hit.document_id for hit in hits] == ["syn_009"]
    assert "显存带宽" in hits[0].source_text
    wrong_type_hits = index.search(
        project_id="proj_1",
        requirement=gpu_req,
        allowed_types={MaterialType.financial_document},
    )
    assert wrong_type_hits == []


def test_missing_certificate_does_not_recall_unrelated_iso_certificates() -> None:
    index = _index()
    iso45001_req = _req(
        "ISO45001",
        "ISO45001 职业健康安全管理体系认证证书",
        "投标人具 ISO45001 职业健康安全管理体系认证证书",
    )
    assert index.search(project_id="proj_1", requirement=iso45001_req) == []

    iso9001_req = _req(
        "ISO9001",
        "ISO9001 质量管理体系认证证书",
        "提供 ISO9001 质量管理体系认证证书",
    )
    hits = index.search(project_id="proj_1", requirement=iso9001_req)
    assert [hit.document_id for hit in hits] == ["syn_002"]

    iso27001_req = _req(
        "ISO27001",
        "ISO27001 信息安全管理体系认证证书",
        "提供 ISO27001 信息安全管理体系认证证书",
    )
    hits = index.search(project_id="proj_1", requirement=iso27001_req)
    assert [hit.document_id for hit in hits] == ["syn_003"]


def test_cross_document_consistency_allows_all_material_types() -> None:
    index = _index()

    def mat(doc_id, material_type, text):
        return MaterialRecord(
            project_id="proj_1",
            document=make_parsed_document(
                doc_id,
                role=DocumentRole.enterprise_material,
                material_type=material_type,
                pages=[[(f"{doc_id}_b1", text)]],
            ),
        )

    index = EvidenceIndex(
        [
            mat(
                "syn_001",
                MaterialType.business_license,
                "营业执照（副本） 名称 星澜智算科技（演示）有限公司 统一社会信用代码 DEMO-001",
            ),
            mat(
                "syn_006",
                MaterialType.project_experience,
                "项目业绩证明 供应商 星澜智算（演示）科技有限公司 统一社会信用代码 DEMO-099",
            ),
        ]
    )
    consistency_req = _req(
        "主体一致性",
        "同一投标主体的名称与统一社会信用代码一致性",
        "名称与统一社会信用代码一致性",
    )
    hits = index.search(project_id="proj_1", requirement=consistency_req, top_k=10)
    assert {hit.document_id for hit in hits} == {"syn_001", "syn_006"}


def test_project_experience_returns_relevant_blocks_with_top_k_limit() -> None:
    index = _index()
    perf_req = _req(
        "类似业绩",
        "自2022年1月1日以来类似业绩案例，以合同签订日为准",
        "提供类似项目合同业绩",
        RequirementCategory.scoring,
    )
    hits = index.search(project_id="proj_1", requirement=perf_req, top_k=1)
    assert len(hits) == 1
    assert hits[0].document_id in {"syn_004", "syn_006"}
    assert hits[0].material_type == MaterialType.project_experience
    all_hits = index.search(project_id="proj_1", requirement=perf_req, top_k=10)
    assert {hit.document_id for hit in all_hits} == {"syn_004", "syn_006"}


def test_soft_strong_term_coverage_fallback_recalls_paraphrased_evidence() -> None:
    from app.services.analysis.retrieval import RetrievalConfig, RetrievalTrace

    def mat(doc_id, material_type, pages):
        return MaterialRecord(
            project_id="proj_1",
            document=make_parsed_document(
                doc_id,
                role=DocumentRole.enterprise_material,
                material_type=material_type,
                pages=pages,
            ),
        )

    # "质最" / "证昼" simulate OCR/paraphrase drift where the strong topic
    # phrase "质量管理体系" is absent but most query tokens still match.
    records = [
        mat(
            "syn_002",
            MaterialType.certification,
            [[("b1", "质最管理体系认证证昼")]],
        ),
        mat(
            "syn_001",
            MaterialType.business_license,
            [[("b1", "其他公司营业执照")]],
        ),
    ]
    req = _req(
        "质量管理体系认证证书",
        "提供质量管理体系认证证书",
        "提供质量管理体系认证证书",
        RequirementCategory.qualification,
    )
    baseline = EvidenceIndex(records)
    assert baseline.search(project_id="proj_1", requirement=req) == []

    soft = EvidenceIndex(
        records,
        config=RetrievalConfig(
            version="test_soft_coverage",
            strong_term_policy="soft_coverage",
            strong_term_fallback_coverage=0.45,
        ),
    )
    hits, trace = soft.search_with_trace(project_id="proj_1", requirement=req)
    assert [hit.document_id for hit in hits] == ["syn_002"]
    assert isinstance(trace, RetrievalTrace)
    assert trace.strong_term_fallback_candidates >= 1
    assert trace.config_hash == soft.config.config_hash


def test_soft_material_type_fallback_recovers_misrouted_class_only_when_needed() -> None:
    from app.services.analysis.retrieval import RetrievalConfig

    def mat(doc_id, material_type, text, project_id="proj_1"):
        return MaterialRecord(
            project_id=project_id,
            document=make_parsed_document(
                doc_id,
                role=DocumentRole.enterprise_material,
                material_type=material_type,
                pages=[[("b1", text)]],
            ),
        )

    req = _req(
        "批量复制操作系统",
        "设备管理须支持批量复制操作系统（含应用、驱动、分区）到多台设备，并提供第三方检测报告",
        "支持批量复制操作系统，以上功能要求提供第三方检测报告及证明材料",
        RequirementCategory.technical,
    )
    records = [
        mat(
            "syn_010",
            MaterialType.technical_document,
            "设备管理支持批量复制操作系统到多台设备，并提供第三方检测报告",
        ),
        mat(
            "foreign",
            MaterialType.technical_document,
            "设备管理支持批量复制操作系统，并提供第三方检测报告",
            project_id="proj_other",
        ),
    ]
    # The material-type rule maps "检测报告" to certification/qualification,
    # so a hard filter drops the technical_document material.
    assert EvidenceIndex(records).search(project_id="proj_1", requirement=req) == []

    soft = EvidenceIndex(
        records,
        config=RetrievalConfig(
            version="test_soft_material_fallback",
            material_type_policy="soft_fallback",
        ),
    )
    hits, trace = soft.search_with_trace(project_id="proj_1", requirement=req)
    assert [hit.document_id for hit in hits] == ["syn_010"]
    assert trace.excluded_project == 1
    assert trace.material_type_fallback_candidates >= 1


def test_adjacent_context_expansion_stays_on_same_page_and_is_contiguous() -> None:
    from app.services.analysis.retrieval import RetrievalConfig

    doc = make_parsed_document(
        "syn_001",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.business_license,
        pages=[
            [
                ("p1_b1", "营业执照副本扫描件"),
                ("p1_b2", "登记机关 市场监督管理局"),
            ],
            [("p2_b1", "附页 说明")],
        ],
    )
    index = EvidenceIndex(
        [MaterialRecord(project_id="proj_1", document=doc)],
        config=RetrievalConfig(
            version="test_context_expand",
            expand_adjacent_blocks=1,
        ),
    )
    req = _req(
        "营业执照",
        "投标人应提供营业执照副本扫描件",
        "提供营业执照副本扫描件",
    )
    hits, trace = index.search_with_trace(project_id="proj_1", requirement=req, top_k=1)
    assert len(hits) == 1
    hit = hits[0]
    assert hit.page_number == 1
    assert hit.block_ids == ["p1_b1", "p1_b2"]
    assert "登记机关" in hit.source_text
    assert "p2_b1" not in hit.block_ids
    assert hit.anchor_block_id == "p1_b1"
    assert hit.context_expanded is True
    assert trace.context_expanded_candidates == 1


def test_diversity_keeps_one_candidate_per_document_block_type_before_backfill() -> None:
    from app.services.analysis.retrieval import RetrievalConfig

    block_types = {
        "b1": "text",
        "b2": "text",
        "b3": "text",
        "b4": "table",
    }
    doc_a = make_parsed_document(
        "doc_a",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.certification,
        pages=[
            [
                ("b1", "质量管理体系认证证书 正文一"),
                ("b2", "质量管理体系认证证书 正文二"),
                ("b3", "质量管理体系认证证书 正文三"),
                ("b4", "质量管理体系认证证书 证书编号 X"),
            ]
        ],
        block_types=block_types,
    )
    doc_b = make_parsed_document(
        "doc_b",
        role=DocumentRole.enterprise_material,
        material_type=MaterialType.certification,
        pages=[[("d_b1", "质量管理体系认证证书 另一份")]],
    )
    records = [
        MaterialRecord(project_id="proj_1", document=doc_a),
        MaterialRecord(project_id="proj_1", document=doc_b),
    ]
    req = _req(
        "质量管理体系认证证书",
        "提供质量管理体系认证证书",
        "提供质量管理体系认证证书",
    )
    index = EvidenceIndex(
        records,
        config=RetrievalConfig(
            version="test_diversity",
            diversity_policy="document_block_type",
            diversity_max_per_group=1,
            diversity_backfill=True,
        ),
    )
    hits, trace = index.search_with_trace(
        project_id="proj_1", requirement=req, top_k=3
    )
    groups = [(hit.document_id, hit.anchor_block_type) for hit in hits]
    assert len(groups) == len(set(groups))
    assert ("doc_a", "text") in groups
    assert ("doc_a", "table") in groups
    assert ("doc_b", "text") in groups
    assert trace.diversity_suppressed >= 1

    no_backfill = EvidenceIndex(
        records,
        config=RetrievalConfig(
            version="test_diversity_no_backfill",
            diversity_policy="document_block_type",
            diversity_max_per_group=1,
            diversity_backfill=False,
        ),
    )
    hits_no_backfill, _ = no_backfill.search_with_trace(
        project_id="proj_1", requirement=req, top_k=6
    )
    assert len(hits_no_backfill) == 3
