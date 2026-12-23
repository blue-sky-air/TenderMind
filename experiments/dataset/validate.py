#!/usr/bin/env python3
"""Validate TenderMind EXP-01 seed dataset.

Checks the semantic seed layout under data/seed/:
- tenders/manifest.json + 10 real public tender PDFs under tenders/real/ (ignored locally)
- materials/real/manifest.json + 8 real public enterprise-material PDFs (ignored locally, one enterprise folder each)
- materials/synthetic/manifest.json + 9 tracked synthetic PDFs
- annotations/tender_001/{requirements,matching_cases}.json
- annotations/tender_004/{requirements,matching_cases}.json

Default checks use only the Python standard library. When poppler-utils
(`pdfinfo`, `pdftotext`) are installed, the script additionally verifies PDF
page counts, synthetic markers in PDF text, and that ground-truth source_text
and matching evidence quotes are contiguous quotes in the corresponding PDF
page (whitespace-insensitive, checked against both default and -layout
pdftotext output).

Usage:
    python3 experiments/dataset/validate.py
    python3 experiments/dataset/validate.py --allow-missing-raw
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SEED = ROOT / "data" / "seed"

ALLOWED_CATEGORIES = {"qualification", "business", "technical", "scoring", "submission"}
ALLOWED_STATUSES = {"matched", "missing", "partially_matched", "mismatch", "expired", "pending_review"}
MANIFEST_REQUIRED = [
    "document_id",
    "title",
    "file_name",
    "local_path",
    "origin",
    "synthetic",
    "retrieved_at",
    "sha256",
    "size_bytes",
    "page_count",
    "language",
    "redistribution_note",
    "committed_to_git",
]
REQ_REQUIRED = [
    "requirement_id",
    "category",
    "description",
    "mandatory",
    "document_id",
    "page_number",
    "printed_page_number",
    "source_text",
]


class Checker:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.checks = 0
        self.passed = 0

    def check(self, condition: bool, message: str) -> None:
        self.checks += 1
        if condition:
            self.passed += 1
        else:
            self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)


def norm_ws(text: str) -> str:
    return re.sub(r"[\s\u3000]+", "", text)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path, ck: Checker):
    ck.check(path.exists(), f"缺少文件: {path}")
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        ck.check(True, f"JSON 可解析: {path.relative_to(ROOT)}")
        return data
    except Exception as exc:  # noqa: BLE001
        ck.check(False, f"JSON 解析失败 {path}: {exc}")
        return None


def pdfinfo_pages(path: Path) -> int | None:
    if not shutil.which("pdfinfo"):
        return None
    try:
        out = subprocess.check_output(["pdfinfo", str(path)], stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"^Pages:\s*(\d+)", out.decode("utf-8", "replace"), re.MULTILINE)
    return int(m.group(1)) if m else None


def pdftotext_page(path: Path, page: int, layout: bool = False) -> str | None:
    if not shutil.which("pdftotext"):
        return None
    cmd = ["pdftotext"]
    if layout:
        cmd.append("-layout")
    cmd += ["-f", str(page), "-l", str(page), str(path), "-"]
    try:
        return subprocess.check_output(cmd, stderr=subprocess.DEVNULL).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return None


def pdftotext_full(path: Path) -> str | None:
    if not shutil.which("pdftotext"):
        return None
    try:
        return subprocess.check_output(["pdftotext", str(path), "-"], stderr=subprocess.DEVNULL).decode(
            "utf-8", "replace"
        )
    except Exception:  # noqa: BLE001
        return None


def quote_found_on_page(path: Path, page: int | None, quote: str) -> bool | None:
    """Return True/False when pdftotext is available and the file exists, else None."""
    if not shutil.which("pdftotext") or not path.exists():
        return None
    target = norm_ws(quote)
    if page is not None:
        raw = pdftotext_page(path, page, layout=False)
        layout = pdftotext_page(path, page, layout=True)
        if raw is None and layout is None:
            return None
        return bool(
            (raw is not None and target in norm_ws(raw))
            or (layout is not None and target in norm_ws(layout))
        )
    full = pdftotext_full(path)
    if full is None:
        return None
    return target in norm_ws(full)


def validate_manifest(
    *,
    kind: str,
    rel_path: str,
    ck: Checker,
    allow_missing_raw: bool,
    seen_ids: set[str],
) -> dict[str, dict]:
    manifest = load_json(SEED / rel_path, ck)
    if not manifest:
        return {}
    expected_origin = "synthetic" if kind == "synthetic_material" else "public_real"
    ck.check(manifest.get("origin") is None, f"{rel_path}: 顶层不应有 origin 字段")
    files = manifest.get("files", [])
    ck.check(isinstance(files, list) and len(files) > 0, f"{rel_path}: files 应是非空数组")
    ck.check(manifest.get("paths_are_relative_to") == "data/seed/", f"{rel_path}: paths_are_relative_to 应为 data/seed/")
    counts = manifest.get("counts", {})
    if isinstance(counts, dict) and "total" in counts:
        ck.check(counts["total"] == len(files), f"{rel_path}: counts.total 与 files 数量不一致")
    if kind == "synthetic_material":
        ck.check(manifest.get("synthetic") is True, f"{rel_path}: 顶层 synthetic 应为 true")
        ck.check(isinstance(manifest.get("notice"), str) and bool(manifest["notice"]), f"{rel_path}: 缺合成材料 notice")
        ck.check(isinstance(manifest.get("company_name"), str) and bool(manifest["company_name"]), f"{rel_path}: 缺 company_name")
    entries: dict[str, dict] = {}
    seed_resolved = SEED.resolve()

    for entry in files:
        doc_id = entry.get("document_id", "<missing>")
        ck.check(doc_id not in seen_ids, f"{rel_path}: document_id 重复 {doc_id}")
        seen_ids.add(doc_id)
        entries[doc_id] = entry

        for field in MANIFEST_REQUIRED:
            ck.check(field in entry, f"{rel_path} {doc_id}: 缺字段 {field}")
        origin = entry.get("origin")
        ck.check(origin == expected_origin, f"{rel_path} {doc_id}: origin 应为 {expected_origin!r}，实际 {origin!r}")
        ck.check(isinstance(entry.get("title"), str) and bool(entry["title"]), f"{rel_path} {doc_id}: 缺 title")
        ck.check(isinstance(entry.get("size_bytes"), int) and entry["size_bytes"] > 0,
                 f"{rel_path} {doc_id}: size_bytes 应为正数")
        ck.check(isinstance(entry.get("page_count"), int) and entry["page_count"] > 0,
                 f"{rel_path} {doc_id}: page_count 应为正数")
        ck.check(isinstance(entry.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) is not None,
                 f"{rel_path} {doc_id}: sha256 应为64位hex")
        ck.check(isinstance(entry.get("language"), str) and bool(entry["language"]),
                 f"{rel_path} {doc_id}: language 缺失")
        ck.check(isinstance(entry.get("redistribution_note"), str) and bool(entry["redistribution_note"]),
                 f"{rel_path} {doc_id}: redistribution_note 缺失")
        if "content_features" in entry:
            ck.check(isinstance(entry["content_features"], list) and len(entry["content_features"]) > 0,
                     f"{rel_path} {doc_id}: content_features 应为非空数组")

        local_path = entry.get("local_path", "")
        expected_prefix = {
            "tender": "tenders/real/",
            "real_material": "materials/real/",
            "synthetic_material": "materials/synthetic/",
        }[kind]
        ck.check(local_path.startswith(expected_prefix), f"{rel_path} {doc_id}: local_path 应以 {expected_prefix} 开头")
        path = (SEED / local_path).resolve()
        ck.check(str(path).startswith(str(seed_resolved) + "/"), f"{rel_path} {doc_id}: local_path 越出 data/seed")
        ck.check(entry.get("file_name") == Path(local_path).name,
                 f"{rel_path} {doc_id}: file_name 与 local_path 文件名不一致")

        if kind == "synthetic_material":
            ck.check(entry.get("synthetic") is True, f"{rel_path} {doc_id}: 合成材料必须有 synthetic=true")
            ck.check(entry.get("committed_to_git") is True, f"{rel_path} {doc_id}: 合成材料应标记 committed_to_git=true")
            ck.check(entry.get("announcement_url") is None and entry.get("download_url") is None,
                     f"{rel_path} {doc_id}: 合成材料 URL 应为 null")
            ck.check("material_id" in entry and entry["material_id"] == doc_id,
                     f"{rel_path} {doc_id}: material_id 应与 document_id 一致")
            ck.check("document_type" in entry, f"{rel_path} {doc_id}: 缺 document_type")
            ck.check("generation_method" in entry, f"{rel_path} {doc_id}: 缺 generation_method")
            ck.check(bool(entry.get("test_purpose") or entry.get("purpose")),
                     f"{rel_path} {doc_id}: 缺测试目的 test_purpose/purpose")
        else:
            ck.check(entry.get("synthetic") is False, f"{rel_path} {doc_id}: 真实材料 synthetic 应为 false")
            ck.check(entry.get("committed_to_git") is False, f"{rel_path} {doc_id}: 真实材料应标记 committed_to_git=false")
            download_url = entry.get("download_url")
            ck.check(isinstance(download_url, str) and download_url.startswith("http"),
                     f"{rel_path} {doc_id}: 真实材料应记录下载 URL")
            announcement_url = entry.get("announcement_url")
            source_note = entry.get("source_page_or_site")
            ck.check(
                (isinstance(announcement_url, str) and announcement_url.startswith("http"))
                or (isinstance(source_note, str) and bool(source_note)),
                f"{rel_path} {doc_id}: 真实材料应记录公告页 URL 或来源页面说明",
            )

        if path.exists():
            ck.check(path.stat().st_size == entry["size_bytes"],
                     f"{rel_path} {doc_id}: 文件大小不符 {path.stat().st_size} != {entry['size_bytes']}")
            ck.check(sha256_of(path) == entry["sha256"], f"{rel_path} {doc_id}: sha256 不匹配")
            pages = pdfinfo_pages(path)
            if pages is not None:
                ck.check(pages == entry["page_count"],
                         f"{rel_path} {doc_id}: 页数不符 pdfinfo={pages} manifest={entry['page_count']}")
            full_text = pdftotext_full(path)
            if full_text is not None and origin == "synthetic":
                ck.check("SYNTHETIC" in full_text and "合成演示" in full_text,
                         f"{rel_path} {doc_id}: 合成PDF文本中应含 SYNTHETIC/合成演示 标记")
        else:
            if origin == "public_real" and allow_missing_raw:
                ck.warn(f"真实文件未下载(跳过文件内容校验): {local_path}；可按 README/manifest 下载")
            else:
                ck.check(False, f"{rel_path} {doc_id}: local_path 文件不存在: {path}")
    return entries


def validate_requirements(
    *,
    rel_path: str,
    expected_doc_id: str,
    manifest_entries: dict[str, dict],
    ck: Checker,
    allow_missing_raw: bool,
) -> dict[str, dict]:
    data = load_json(SEED / rel_path, ck)
    if not data:
        return {}
    ck.check(data.get("document_id") == expected_doc_id,
             f"{rel_path}: document_id 应为 {expected_doc_id}，实际 {data.get('document_id')!r}")
    reqs = data.get("requirements", [])
    ck.check(isinstance(reqs, list) and len(reqs) >= 15, f"{rel_path}: ground truth 至少15条，实际 {len(reqs)}")
    declared_count = data.get("requirement_count", data.get("count"))
    if declared_count is not None:
        ck.check(declared_count == len(reqs), f"{rel_path}: 声明的 requirement 数量与实际不一致")
    if expected_doc_id in manifest_entries:
        anchor = data.get("anchor_sha256")
        if anchor is not None:
            ck.check(anchor == manifest_entries[expected_doc_id].get("sha256"),
                     f"{rel_path}: anchor_sha256 与 manifest sha256 不一致")
    id_map: dict[str, dict] = {}
    for r in reqs:
        rid = r.get("requirement_id", "<missing>")
        ck.check(rid not in id_map, f"requirement_id 重复: {rid}")
        id_map[rid] = r
        for field in REQ_REQUIRED:
            ck.check(field in r, f"{rel_path} {rid}: 缺字段 {field}")
        ck.check(r.get("category") in ALLOWED_CATEGORIES, f"{rel_path} {rid}: category 非法 {r.get('category')!r}")
        ck.check(isinstance(r.get("mandatory"), bool), f"{rel_path} {rid}: mandatory 应为布尔值")
        ck.check(r.get("document_id") == expected_doc_id, f"{rel_path} {rid}: document_id 与顶层不一致")
        ck.check(isinstance(r.get("page_number"), int) and r["page_number"] >= 1,
                 f"{rel_path} {rid}: page_number 非法")
        source = r.get("source_text", "")
        ck.check(isinstance(source, str) and len(source) >= 4, f"{rel_path} {rid}: source_text 过短")
        ck.check("..." not in source and "……" not in source, f"{rel_path} {rid}: source_text 不得含省略号")
        notes = r.get("annotation_notes", {})
        for key in ("atomicity", "mandatory", "uncertainty"):
            ck.check(isinstance(notes.get(key), str) and bool(notes.get(key)),
                     f"{rel_path} {rid}: 缺 annotation_notes.{key}")
        if expected_doc_id in manifest_entries:
            entry = manifest_entries[expected_doc_id]
            ck.check(1 <= r.get("page_number", 0) <= entry.get("page_count", 0),
                     f"{rel_path} {rid}: 页码越界")
            raw_path = SEED / entry["local_path"]
            if raw_path.exists():
                hit = quote_found_on_page(raw_path, r["page_number"], source)
                if hit is None:
                    ck.warn("未安装 pdftotext，跳过 source_text 原文匹配校验")
                else:
                    ck.check(hit, f"{rel_path} {rid}: source_text 未在 p{r['page_number']} 找到连续匹配")
            elif not allow_missing_raw:
                ck.warn(f"原始文件未就绪，跳过 source_text 原文匹配: {raw_path}")
    cats = Counter(r.get("category") for r in reqs)
    ck.check(set(cats) == ALLOWED_CATEGORIES,
             f"{rel_path}: 类别应覆盖 {sorted(ALLOWED_CATEGORIES)}，实际 {sorted(cats)}")
    expected_summary = data.get("category_summary")
    if expected_summary is not None:
        ck.check(dict(cats) == dict(expected_summary), f"{rel_path}: category_summary 与实际类别计数不一致")
    return id_map


def validate_cases(
    *,
    rel_path: str,
    expected_doc_id: str,
    req_ids: dict[str, dict],
    material_entries: dict[str, dict],
    ck: Checker,
    allow_missing_raw: bool,
) -> int:
    data = load_json(SEED / rel_path, ck)
    if not data:
        return 0
    ck.check(data.get("document_id") == expected_doc_id,
             f"{rel_path}: document_id 应为 {expected_doc_id}，实际 {data.get('document_id')!r}")
    cases = data.get("cases", [])
    ck.check(isinstance(cases, list) and len(cases) >= 6, f"{rel_path}: matching cases 至少6个，实际 {len(cases)}")
    if data.get("case_count") is not None:
        ck.check(data["case_count"] == len(cases), f"{rel_path}: case_count 与实际案例数不一致")
    seen: set[str] = set()
    statuses: list[str] = []
    types: list[str] = []
    for c in cases:
        cid = c.get("case_id", "<missing>")
        ck.check(cid not in seen, f"{rel_path}: case_id 重复: {cid}")
        seen.add(cid)
        ck.check(isinstance(c.get("title"), str) and bool(c["title"]), f"{rel_path} {cid}: 缺 title")
        ck.check(c.get("requirement_id") in req_ids, f"{rel_path} {cid}: requirement_id 不存在 {c.get('requirement_id')}")
        ck.check(c.get("expected_status") in ALLOWED_STATUSES,
                 f"{rel_path} {cid}: expected_status 非法 {c.get('expected_status')}")
        ck.check(isinstance(c.get("reason"), str) and len(c["reason"]) >= 10, f"{rel_path} {cid}: 缺清晰 reason")
        statuses.append(c.get("expected_status"))
        types.append(c.get("case_type"))
        mids = c.get("material_ids", [])
        ck.check(isinstance(mids, list), f"{rel_path} {cid}: material_ids 应为数组")
        for mid in mids:
            ck.check(mid in material_entries, f"{rel_path} {cid}: material_id 不存在 {mid}")
        if c.get("expected_status") == "missing":
            ck.check(len(c.get("evidence", [])) == 0,
                     f"{rel_path} {cid}: missing 案例不应有材料证据")
            disclaimer = c.get("missing_disclaimer", "")
            ck.check("不代表" in disclaimer and "missing" in disclaimer,
                     f"{rel_path} {cid}: missing 案例必须注明不代表企业实际不具备资格")
        else:
            ck.check(len(mids) > 0 and len(c.get("evidence", [])) > 0,
                     f"{rel_path} {cid}: 非 missing 案例应有材料与证据")
        for ev in c.get("evidence", []):
            mid = ev.get("material_id")
            ck.check(mid in material_entries, f"{rel_path} {cid}: evidence material_id 不存在 {mid}")
            ck.check(isinstance(ev.get("quote"), str) and len(ev["quote"]) >= 2,
                     f"{rel_path} {cid}: evidence quote 缺失")
            if mid not in material_entries or not isinstance(ev.get("quote"), str):
                continue
            entry = material_entries[mid]
            path = SEED / entry["local_path"]
            if not path.exists():
                if not allow_missing_raw and entry.get("origin") == "public_real":
                    ck.warn(f"{rel_path} {cid}: 真实材料未就绪，跳过 evidence 回查: {path}")
                continue
            hit = quote_found_on_page(path, ev.get("page_number"), ev["quote"])
            if hit is not None:
                ck.check(hit, f"{rel_path} {cid}: evidence quote 未在 {mid} "
                              f"{'p' + str(ev['page_number']) if ev.get('page_number') else '全文'}找到: "
                              f"{ev['quote'][:30]}")

    declared_counts = data.get("status_counts")
    if declared_counts is not None:
        actual_counts = dict(Counter(statuses))
        ck.check(dict(declared_counts) == actual_counts,
                 f"{rel_path}: status_counts 与实际不一致: declared={declared_counts} actual={actual_counts}")
    ck.check(statuses.count("missing") >= 2,
             f"{rel_path}: matching cases 应至少2个 missing，实际 {statuses.count('missing')}")
    ck.check(statuses.count("mismatch") >= 1,
             f"{rel_path}: matching cases 应至少1个 mismatch，实际 {statuses.count('mismatch')}")
    ck.check(statuses.count("matched") >= 1,
             f"{rel_path}: matching cases 应至少1个 matched，实际 {statuses.count('matched')}")
    ck.check(len(set(statuses)) >= 5, f"{rel_path}: matching cases 状态多样性偏低: {sorted(set(statuses))}")
    if expected_doc_id == "tender_001":
        ck.check("cross_document_conflict" in types,
                 f"{rel_path}: 应至少1个 cross_document_conflict 跨文档冲突案例")
    return len(cases)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--allow-missing-raw",
        action="store_true",
        help="允许真实招标/企业材料 PDF 尚未下载（仍校验 manifest/JSON/合成材料）",
    )
    args = parser.parse_args()
    ck = Checker()
    seen_ids: set[str] = set()

    tenders = validate_manifest(
        kind="tender", rel_path="tenders/manifest.json", ck=ck,
        allow_missing_raw=args.allow_missing_raw, seen_ids=seen_ids,
    )
    real_materials = validate_manifest(
        kind="real_material", rel_path="materials/real/manifest.json", ck=ck,
        allow_missing_raw=args.allow_missing_raw, seen_ids=seen_ids,
    )
    synthetic_materials = validate_manifest(
        kind="synthetic_material", rel_path="materials/synthetic/manifest.json", ck=ck,
        allow_missing_raw=args.allow_missing_raw, seen_ids=seen_ids,
    )

    req_001 = validate_requirements(
        rel_path="annotations/tender_001/requirements.json", expected_doc_id="tender_001",
        manifest_entries=tenders, ck=ck, allow_missing_raw=args.allow_missing_raw,
    )
    req_004 = validate_requirements(
        rel_path="annotations/tender_004/requirements.json", expected_doc_id="tender_004",
        manifest_entries=tenders, ck=ck, allow_missing_raw=args.allow_missing_raw,
    )
    cases_001 = validate_cases(
        rel_path="annotations/tender_001/matching_cases.json", expected_doc_id="tender_001",
        req_ids=req_001, material_entries=synthetic_materials, ck=ck,
        allow_missing_raw=args.allow_missing_raw,
    )
    cases_004 = validate_cases(
        rel_path="annotations/tender_004/matching_cases.json", expected_doc_id="tender_004",
        req_ids=req_004, material_entries=real_materials, ck=ck,
        allow_missing_raw=args.allow_missing_raw,
    )

    # Required documentation files
    for rel in [
        "README.md",
        ".gitignore",
        "tenders/manifest.json",
        "materials/real/manifest.json",
        "materials/synthetic/manifest.json",
        "annotations/tender_001/requirements.json",
        "annotations/tender_001/matching_cases.json",
        "annotations/tender_004/requirements.json",
        "annotations/tender_004/matching_cases.json",
    ]:
        ck.check((SEED / rel).exists(), f"缺少 data/seed/{rel}")
    for rel in ["DELIVERY.md", "SOURCE_RESEARCH.md", "SOURCE_RESEARCH_EXPANDED.md"]:
        ck.check((HERE / rel).exists(), f"缺少 experiments/dataset/{rel}")

    print(f"checks passed: {ck.passed}/{ck.checks}")
    print(f"tenders: {len(tenders)} (public_real)")
    print(f"materials: {len(real_materials)} real + {len(synthetic_materials)} synthetic")
    print(f"annotations: tender_001 {len(req_001)} requirements / {cases_001} cases; "
          f"tender_004 {len(req_004)} requirements / {cases_004} cases")
    if ck.warnings:
        print("warnings:")
        for w in ck.warnings:
            print("  -", w)
    if ck.errors:
        print("errors:")
        for e in ck.errors:
            print("  -", e)
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
