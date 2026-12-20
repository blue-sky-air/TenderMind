"""Deterministic offline requirement extraction (MockProvider).

This is a deliberately simple heuristic baseline used when no real model is
configured. It is NOT an LLM and its outputs are labelled provider="mock".
It reads parsed page JSON, finds numbered clauses, splits compound clauses on
predicate conjunctions, classifies each atomic obligation and assigns stable
IDs in page/reading order.
"""

from __future__ import annotations

import re
from typing import Any

from .schemas import (
    Category,
    LLMRequirementOutput,
    Requirement,
)

NUMBERED_CLAUSE_RE = re.compile(r"^\s*(\d+)\s*[.、．]\s*(.+?)\s*$")
# Split on a comma followed by a coordinating predicate, e.g.
# "具备……证书，并提供近3个月……" -> two atomic obligations.
ATOMIC_SPLIT_RE = re.compile(r"[，,]\s*(?:并|且|同时)?(?=(?:提供|具备|具有|承诺|附上|提交))")

SCORING_RE = re.compile(r"得\s*\d+(?:\.\d+)?\s*分|加分|评分|分值")
SUBMISSION_CUES = ("投标文件", "递交", "截止", "保证金", "开标")
QUALIFICATION_CUES = (
    "营业执照",
    "资质",
    "许可证",
    "建造师",
    "社会保险",
    "社保",
    "失信",
    "联合体",
    "资格",
)
BUSINESS_CUES = (
    "业绩",
    "合同",
    "工期",
    "金额",
    "授权委托书",
    "协议书",
    "中标通知书",
)
TECHNICAL_CUES = (
    "质保",
    "实施方案",
    "技术",
    "进度计划",
    "人员配置",
    "质保期",
)


def strip_terminal_punctuation(text: str) -> str:
    return text.strip().rstrip("。；;，,").strip()


def classify(text: str) -> Category:
    if SCORING_RE.search(text):
        return Category.scoring
    if any(cue in text for cue in SUBMISSION_CUES):
        return Category.submission
    if any(cue in text for cue in QUALIFICATION_CUES):
        return Category.qualification
    if any(cue in text for cue in TECHNICAL_CUES):
        return Category.technical
    if any(cue in text for cue in BUSINESS_CUES):
        return Category.business
    return Category.business


def is_mandatory(text: str, category: Category) -> bool:
    if category is Category.scoring:
        return False
    if SCORING_RE.search(text) or "可选" in text or "加分" in text:
        return False
    return True


def iter_numbered_clauses(tender: dict[str, Any]):
    for page in tender["pages"]:
        page_number = int(page["page_number"])
        page_text = page["text"]
        for line in page_text.splitlines():
            match = NUMBERED_CLAUSE_RE.match(line)
            if not match:
                continue
            sentence = match.group(2).strip()
            yield page_number, page_text, sentence


def extract_outputs(tender: dict[str, Any]) -> list[LLMRequirementOutput]:
    outputs: list[LLMRequirementOutput] = []
    for page_number, page_text, sentence in iter_numbered_clauses(tender):
        parts = [part.strip() for part in ATOMIC_SPLIT_RE.split(sentence) if part.strip()]
        for part in parts:
            source_text = strip_terminal_punctuation(part)
            if not source_text:
                continue
            if source_text not in page_text:
                raise ValueError(
                    f"extracted source_text not found verbatim on page {page_number}: {source_text!r}"
                )
            if sentence not in page_text:
                raise ValueError(f"source_sentence not found on page {page_number}: {sentence!r}")
            category = classify(part)
            outputs.append(
                LLMRequirementOutput(
                    category=category,
                    mandatory=is_mandatory(part, category),
                    page_number=page_number,
                    source_text=source_text,
                    source_sentence=sentence,
                )
            )
    return outputs


def build_requirements(
    tender: dict[str, Any], outputs: list[LLMRequirementOutput]
) -> list[Requirement]:
    document_id = tender["document_id"]
    requirements: list[Requirement] = []
    for index, item in enumerate(outputs, start=1):
        requirements.append(
            Requirement(
                requirement_id=f"R{index:03d}",
                document_id=document_id,
                category=item.category,
                mandatory=item.mandatory,
                page_number=item.page_number,
                source_text=item.source_text,
                source_sentence=item.source_sentence,
            )
        )
    # Verify every requirement is grounded verbatim on the cited page.
    pages = {int(p["page_number"]): p["text"] for p in tender["pages"]}
    for req in requirements:
        page_text = pages.get(req.page_number)
        if page_text is None or req.source_text not in page_text:
            raise ValueError(f"{req.requirement_id} source_text is not grounded on page {req.page_number}")
    return requirements
