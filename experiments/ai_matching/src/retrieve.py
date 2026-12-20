"""Minimal in-memory lexical recall over synthetic company materials.

No embeddings, no vector DB: requirement text is mapped to a small domain
lexicon and scored by the fraction of requirement terms present in each
material page. This is intentionally simple and its recall weaknesses are part
of what the experiment measures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .schemas import Requirement

MIN_SCORE = 0.6

# Domain lexicon for this vertical fixture. Longest-first overlap resolution is
# applied so "合同协议书" is not double counted as both "合同" and "合同协议书".
LEXICON: tuple[str, ...] = (
    "营业执照",
    "电子与智能化工程专业承包",
    "资质证书",
    "资质",
    "有效期",
    "安全生产许可证",
    "项目经理",
    "机电工程",
    "二级",
    "注册建造师",
    "社保证明",
    "社会保险",
    "失信被执行人名单",
    "类似项目",
    "业绩",
    "合同协议书",
    "中标通知书",
    "合同",
    "累计金额",
    "金额",
    "工期",
    "90日历天",
    "承诺",
    "质保期",
    "2年",
    "实施方案",
    "进度计划",
    "人员配置",
    "ISO 9001",
    "质量管理体系认证证书",
    "投标文件",
    "递交",
    "投标保证金",
    "保证金",
    "法定代表人授权委托书",
    "授权委托书",
)


@dataclass(frozen=True)
class MaterialPage:
    document_id: str
    page_number: int
    text: str


@dataclass(frozen=True)
class RetrievalHit:
    page: MaterialPage
    score: float
    matched_terms: tuple[str, ...]
    total_terms: int


def build_material_pages(company_materials: dict[str, Any]) -> list[MaterialPage]:
    pages: list[MaterialPage] = []
    for document in company_materials["documents"]:
        for page in document["pages"]:
            pages.append(
                MaterialPage(
                    document_id=document["document_id"],
                    page_number=int(page["page_number"]),
                    text=page["text"],
                )
            )
    return pages


def tokenize_requirement(text: str) -> list[str]:
    present = [term for term in LEXICON if term in text]
    # Drop shorter lexicon hits that are substrings of a longer hit present in
    # the same requirement (e.g. keep "合同协议书", drop "合同").
    filtered = [
        term
        for term in present
        if not any(term != other and term in other for other in present)
    ]
    # Stable, deterministic order.
    return sorted(set(filtered), key=lambda t: (-len(t), t))


def retrieve(requirement: Requirement, pages: list[MaterialPage]) -> list[RetrievalHit]:
    terms = tokenize_requirement(requirement.source_text)
    if not terms:
        return []
    hits: list[RetrievalHit] = []
    for page in pages:
        matched = tuple(term for term in terms if term in page.text)
        if not matched:
            continue
        score = len(matched) / len(terms)
        if score < MIN_SCORE:
            continue
        hits.append(
            RetrievalHit(
                page=page,
                score=round(score, 4),
                matched_terms=matched,
                total_terms=len(terms),
            )
        )
    hits.sort(key=lambda h: (-h.score, h.page.document_id, h.page.page_number))
    return hits
