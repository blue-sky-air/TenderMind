"""Local, deterministic material-type classification from extracted PDF text.

Used at upload time when the user selects automatic recognition for
enterprise materials. This is a lightweight local text-layer check (no LLM,
no MinerU, no external processing): scanned PDFs without a text layer simply
yield little text and fall back to ``other`` with an ``auto_unknown`` status
so a human can correct the type in the document list.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.enums import MaterialType

# (phrase, weight) per type. Occurrences are capped per phrase so a document
# repeating one heading cannot dominate purely by repetition.
_RULES: dict[MaterialType, tuple[tuple[str, int], ...]] = {
    MaterialType.business_license: (
        ("营业执照", 5),
        ("统一社会信用代码", 3),
        ("登记机关", 2),
        ("法定代表人", 2),
        ("注册资本", 2),
        ("注册资金", 2),
        ("经营范围", 2),
        ("成立日期", 1),
    ),
    MaterialType.qualification_certificate: (
        ("资质证书", 5),
        ("建筑业企业资质", 4),
        ("安全生产许可证", 4),
        ("工程设计资质证书", 4),
        ("资质等级", 3),
        ("施工总承包", 2),
        ("专业承包", 2),
        ("发证机关", 2),
    ),
    MaterialType.certification: (
        ("iso9001", 5),
        ("iso27001", 5),
        ("iso45001", 5),
        ("iso14001", 5),
        ("质量管理体系认证证书", 5),
        ("信息安全管理体系认证证书", 5),
        ("体系认证证书", 4),
        ("认证证书", 3),
        ("gb/t 19001", 3),
    ),
    MaterialType.project_experience: (
        ("合同协议书", 4),
        ("中标通知书", 4),
        ("竣工验收", 4),
        ("验收报告", 3),
        ("施工合同", 3),
        ("业绩证明", 3),
        ("业绩", 3),
        ("合同签订", 2),
        ("合同金额", 2),
    ),
    MaterialType.personnel_certificate: (
        ("注册建造师", 5),
        ("一级建造师", 4),
        ("二级建造师", 4),
        ("职称证书", 4),
        ("安全生产考核合格证", 4),
        ("执业资格证书", 3),
        ("项目经理", 3),
        ("资格证书", 3),
        ("专业技术人员", 2),
    ),
    MaterialType.financial_document: (
        ("审计报告", 5),
        ("资产负债表", 5),
        ("利润表", 4),
        ("现金流量表", 4),
        ("财务报表", 3),
        ("会计师事务所", 3),
        ("无保留意见", 2),
    ),
    MaterialType.credit_record: (
        ("信用中国", 5),
        ("失信被执行人", 4),
        ("政府采购严重违法失信", 4),
        ("信用信息报告", 4),
        ("信用记录", 3),
        ("信用查询", 3),
    ),
    MaterialType.tax_social_security: (
        ("纳税证明", 5),
        ("完税证明", 4),
        ("社会保险", 4),
        ("社保缴纳", 4),
        ("社保缴费", 4),
        ("缴纳社会保险", 4),
    ),
    MaterialType.technical_document: (
        ("参数响应", 5),
        ("技术方案", 4),
        ("施工组织设计", 4),
        ("实施方案", 3),
        ("技术参数", 3),
        ("显存", 3),
        ("检测报告", 3),
        ("带宽", 2),
    ),
}

_MAX_OCCURRENCES_PER_PHRASE = 3
_FILENAME_HIT_BONUS = 3


@dataclass(frozen=True)
class MaterialClassification:
    material_type: MaterialType
    confidence: float
    status: str  # auto_detected | auto_uncertain | auto_unknown
    signals: tuple[str, ...]


def classify_material_text(
    head_text: str,
    *,
    rest_text: str = "",
    file_name: str = "",
) -> MaterialClassification:
    """Score material types over extracted text (head pages weighted higher)."""
    head = head_text.lower()
    rest = rest_text.lower()
    name = file_name.lower()

    scores: dict[MaterialType, int] = {}
    hits: dict[MaterialType, list[str]] = {}
    for material_type, rules in _RULES.items():
        score = 0
        phrases: list[str] = []
        for phrase, weight in rules:
            in_head = head.count(phrase)
            in_rest = rest.count(phrase)
            if in_head or in_rest:
                capped = min(in_head, _MAX_OCCURRENCES_PER_PHRASE) * 2 + min(
                    in_rest, _MAX_OCCURRENCES_PER_PHRASE
                )
                score += weight * capped
                phrases.append(phrase)
            elif phrase in name:
                score += _FILENAME_HIT_BONUS
                phrases.append(f"文件名:{phrase}")
        scores[material_type] = score
        hits[material_type] = phrases

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_type, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0
    signals = tuple(hits[top_type][:3])

    if top_score < 3:
        return MaterialClassification(MaterialType.other, 0.0, "auto_unknown", signals)

    share = top_score / (top_score + second_score) if second_score else 1.0
    strength = min(1.0, top_score / 16.0)
    confidence = round(min(0.99, share * 0.7 + strength * 0.3), 2)

    if top_score >= 6 and share >= 0.62:
        return MaterialClassification(top_type, confidence, "auto_detected", signals)
    return MaterialClassification(top_type, confidence, "auto_uncertain", signals)
