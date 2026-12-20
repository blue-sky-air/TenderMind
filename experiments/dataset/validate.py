#!/usr/bin/env python3
"""Validate TenderMind EXP-01 seed dataset.

Default checks use only the Python standard library. When poppler-utils
(`pdfinfo`, `pdftotext`) are installed, the script additionally verifies PDF
page counts, synthetic markers in PDF text, and that every ground-truth
source_text is a contiguous quote on its stated PDF page (whitespace-insensitive,
checked against both default and -layout pdftotext output).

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
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SEED = ROOT / "data" / "seed"

ALLOWED_CATEGORIES = {"qualification", "business", "technical", "scoring", "submission"}
ALLOWED_STATUSES = {"matched", "missing", "partially_matched", "mismatch", "expired", "pending_review"}
MANIFEST_REQUIRED = [
    "document_id",
    "file_name",
    "local_path",
    "origin",
    "announcement_url",
    "download_url",
    "retrieved_at",
    "sha256",
    "size_bytes",
    "page_count",
    "language",
    "content_features",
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
    m = re.search(r"^Pages:\s*(\d+)", out.decode("utf-8", "replace"), re.M)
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


def validate_manifest(manifest: dict, ck: Checker, allow_missing_raw: bool) -> dict[str, dict]:
    files = manifest.get("files", [])
    ck.check(isinstance(files, list) and len(files) > 0, "manifest.files 应是非空数组")
    seen_ids: set[str] = set()
    entries: dict[str, dict] = {}
    seed_resolved = SEED.resolve()

    for entry in files:
        doc_id = entry.get("document_id", "<missing>")
        ck.check(doc_id not in seen_ids, f"document_id 重复: {doc_id}")
        seen_ids.add(doc_id)
        entries[doc_id] = entry

        for field in MANIFEST_REQUIRED:
            ck.check(field in entry, f"manifest {doc_id}: 缺字段 {field}")
        origin = entry.get("origin")
        ck.check(origin in {"public_real", "synthetic"}, f"manifest {doc_id}: origin 非法 {origin!r}")
        ck.check(isinstance(entry.get("content_features"), list) and len(entry["content_features"]) > 0,
                 f"manifest {doc_id}: content_features 应为非空数组")
        ck.check(isinstance(entry.get("size_bytes"), int) and entry["size_bytes"] > 0,
                 f"manifest {doc_id}: size_bytes 应为正数")
        ck.check(isinstance(entry.get("page_count"), int) and entry["page_count"] > 0,
                 f"manifest {doc_id}: page_count 应为正数")
        ck.check(isinstance(entry.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) is not None,
                 f"manifest {doc_id}: sha256 应为64位hex")
        ck.check(isinstance(entry.get("language"), str) and bool(entry["language"]),
                 f"manifest {doc_id}: language 缺失")

        local_path = entry.get("local_path", "")
        path = (SEED / local_path).resolve()
        ck.check(str(path).startswith(str(seed_resolved) + "/"), f"manifest {doc_id}: local_path 越出 data/seed")
        ck.check(entry.get("file_name") == Path(local_path).name,
                 f"manifest {doc_id}: file_name 与 local_path 文件名不一致")

        if origin == "synthetic":
            ck.check(entry.get("synthetic") is True, f"manifest {doc_id}: 合成材料必须有合成标记 synthetic=true")
            ck.check(entry.get("committed_to_git") is True, f"manifest {doc_id}: 合成材料应标记 committed_to_git=true")
            ck.check(entry.get("announcement_url") is None and entry.get("download_url") is None,
                     f"manifest {doc_id}: 合成材料 URL 应为 null")
            ck.check("generation_method" in entry and "test_purpose" in entry,
                     f"manifest {doc_id}: 合成材料应说明生成方式和测试目的")
        else:
            ck.check(entry.get("synthetic") is False, f"manifest {doc_id}: 真实材料 synthetic 应为 false")
            ck.check(isinstance(entry.get("announcement_url"), str) and entry["announcement_url"].startswith("http"),
                     f"manifest {doc_id}: 真实材料应记录公告页 URL")
            ck.check(isinstance(entry.get("download_url"), str) and entry["download_url"].startswith("http"),
                     f"manifest {doc_id}: 真实材料应记录下载 URL")

        if path.exists():
            ck.check(path.stat().st_size == entry["size_bytes"],
                     f"manifest {doc_id}: 文件大小不符 {path.stat().st_size} != {entry['size_bytes']}")
            ck.check(sha256_of(path) == entry["sha256"], f"manifest {doc_id}: sha256 不匹配")
            pages = pdfinfo_pages(path)
            if pages is not None:
                ck.check(pages == entry["page_count"],
                         f"manifest {doc_id}: 页数不符 pdfinfo={pages} manifest={entry['page_count']}")
            full_text = pdftotext_full(path)
            if full_text is not None and origin == "synthetic":
                ck.check("SYNTHETIC" in full_text and "合成演示" in full_text,
                         f"manifest {doc_id}: 合成PDF文本中应含 SYNTHETIC/合成演示 标记")
        else:
            if origin == "public_real" and allow_missing_raw:
                ck.warn(f"真实文件未下载(跳过文件内容校验): {local_path}；可按 README/manifest 下载")
            else:
                ck.check(False, f"manifest {doc_id}: local_path 文件不存在: {path}")
    return entries


def validate_synthetic_manifest(manifest_entries: dict[str, dict], ck: Checker) -> None:
    data = load_json(SEED / "synthetic" / "materials.json", ck)
    if not data:
        return
    ck.check(data.get("synthetic") is True, "synthetic/materials.json: 顶层 synthetic 应为 true")
    mats = data.get("materials", [])
    ck.check(isinstance(mats, list) and len(mats) >= 6, "synthetic/materials.json: 至少应有6份合成材料")
    syn_manifest_ids = {m.get("material_id") for m in mats}
    root_syn_ids = {k for k, v in manifest_entries.items() if v.get("origin") == "synthetic"}
    ck.check(syn_manifest_ids == root_syn_ids,
             f"合成材料清单不一致: materials.json={sorted(syn_manifest_ids)} manifest={sorted(root_syn_ids)}")
    for m in mats:
        mid = m.get("material_id", "<missing>")
        ck.check(m.get("synthetic") is True, f"合成材料 {mid}: 缺 synthetic=true")
        ck.check("purpose" in m and bool(m["purpose"]), f"合成材料 {mid}: 缺测试目的 purpose")
        ck.check("generation_method" in m, f"合成材料 {mid}: 缺 generation_method")
        p = SEED / m.get("local_path", "")
        ck.check(p.exists(), f"合成材料 {mid}: 文件不存在 {p}")
        if p.exists():
            ck.check(sha256_of(p) == m.get("sha256"), f"合成材料 {mid}: sha256 不匹配")
        root = manifest_entries.get(mid)
        if root:
            ck.check(root.get("sha256") == m.get("sha256"), f"合成材料 {mid}: manifest 与 materials.json sha256 不一致")


def validate_requirements(manifest_entries: dict[str, dict], ck: Checker, allow_missing_raw: bool) -> dict:
    data = load_json(SEED / "requirements_ground_truth.json", ck)
    if not data:
        return {}
    reqs = data.get("requirements", [])
    ck.check(isinstance(reqs, list) and len(reqs) >= 15, f"ground truth 至少15条，实际 {len(reqs)}")
    doc_id = data.get("document_id")
    ck.check(doc_id in manifest_entries, f"ground truth document_id 未在 manifest 中: {doc_id}")
    id_map: dict[str, dict] = {}
    for r in reqs:
        rid = r.get("requirement_id", "<missing>")
        ck.check(rid not in id_map, f"requirement_id 重复: {rid}")
        id_map[rid] = r
        for field in REQ_REQUIRED:
            ck.check(field in r, f"ground truth {rid}: 缺字段 {field}")
        ck.check(r.get("category") in ALLOWED_CATEGORIES, f"ground truth {rid}: category 非法 {r.get('category')!r}")
        ck.check(isinstance(r.get("mandatory"), bool), f"ground truth {rid}: mandatory 应为布尔值")
        ck.check(r.get("document_id") == doc_id, f"ground truth {rid}: document_id 与顶层不一致")
        ck.check(isinstance(r.get("page_number"), int) and r["page_number"] >= 1,
                 f"ground truth {rid}: page_number 非法")
        source = r.get("source_text", "")
        ck.check(isinstance(source, str) and len(source) >= 4, f"ground truth {rid}: source_text 过短")
        ck.check("..." not in source and "……" not in source, f"ground truth {rid}: source_text 不得含省略号")
        notes = r.get("annotation_notes", {})
        for key in ("atomicity", "mandatory", "uncertainty"):
            ck.check(isinstance(notes.get(key), str) and bool(notes.get(key)),
                     f"ground truth {rid}: 缺 annotation_notes.{key}")
        if doc_id in manifest_entries:
            entry = manifest_entries[doc_id]
            ck.check(1 <= r.get("page_number", 0) <= entry.get("page_count", 0),
                     f"ground truth {rid}: 页码越界")
            raw_path = SEED / entry["local_path"]
            if raw_path.exists():
                if shutil.which("pdftotext"):
                    raw = pdftotext_page(raw_path, r["page_number"], layout=False)
                    layout = pdftotext_page(raw_path, r["page_number"], layout=True)
                    hit = bool(
                        (raw is not None and norm_ws(source) in norm_ws(raw))
                        or (layout is not None and norm_ws(source) in norm_ws(layout))
                    )
                    ck.check(hit, f"ground truth {rid}: source_text 未在 p{r['page_number']} 找到连续匹配")
                elif not allow_missing_raw:
                    ck.warn("未安装 pdftotext，跳过 source_text 原文匹配校验")
            elif not allow_missing_raw:
                ck.warn(f"原始文件未就绪，跳过 source_text 原文匹配: {raw_path}")
    cats = {r.get("category") for r in reqs}
    ck.check(cats == ALLOWED_CATEGORIES, f"ground truth 类别应覆盖 {sorted(ALLOWED_CATEGORIES)}，实际 {sorted(cats)}")
    # Check declared summary consistency
    declared = data.get("requirement_count")
    if declared is not None:
        ck.check(declared == len(reqs), "ground truth requirement_count 不一致")
    return id_map


def validate_cases(id_map: dict, manifest_entries: dict[str, dict], ck: Checker) -> None:
    data = load_json(SEED / "matching_cases.json", ck)
    if not data:
        return
    cases = data.get("cases", [])
    ck.check(isinstance(cases, list) and len(cases) >= 6, f"matching cases 至少6个，实际 {len(cases)}")
    ck.check(data.get("document_id") in manifest_entries, "matching_cases document_id 不在 manifest")
    syn_ids = {k for k, v in manifest_entries.items() if v.get("origin") == "synthetic"}
    seen: set[str] = set()
    statuses: list[str] = []
    types: list[str] = []
    for c in cases:
        cid = c.get("case_id", "<missing>")
        ck.check(cid not in seen, f"case_id 重复: {cid}")
        seen.add(cid)
        ck.check(isinstance(c.get("title"), str) and bool(c["title"]), f"case {cid}: 缺 title")
        ck.check(c.get("requirement_id") in id_map, f"case {cid}: requirement_id 不存在 {c.get('requirement_id')}")
        ck.check(c.get("expected_status") in ALLOWED_STATUSES,
                 f"case {cid}: expected_status 非法 {c.get('expected_status')}")
        ck.check(isinstance(c.get("reason"), str) and len(c["reason"]) >= 10, f"case {cid}: 缺清晰 reason")
        statuses.append(c.get("expected_status"))
        types.append(c.get("case_type"))
        mids = c.get("material_ids", [])
        ck.check(isinstance(mids, list), f"case {cid}: material_ids 应为数组")
        for mid in mids:
            ck.check(mid in syn_ids, f"case {cid}: material_id 不存在 {mid}")
        if c.get("expected_status") == "missing":
            ck.check(len(mids) == 0 and len(c.get("evidence", [])) == 0,
                     f"case {cid}: missing 案例不应有材料证据")
            disclaimer = c.get("missing_disclaimer", "")
            ck.check("不代表" in disclaimer and "missing" in disclaimer,
                     f"case {cid}: missing 案例必须注明不代表企业实际不具备资格")
        else:
            ck.check(len(mids) > 0 and len(c.get("evidence", [])) > 0,
                     f"case {cid}: 非 missing 案例应有材料与证据")
        for ev in c.get("evidence", []):
            ck.check(ev.get("material_id") in syn_ids,
                     f"case {cid}: evidence material_id 不存在 {ev.get('material_id')}")
            ck.check(isinstance(ev.get("quote"), str) and len(ev["quote"]) >= 2,
                     f"case {cid}: evidence quote 缺失")

    ck.check(statuses.count("missing") >= 2, f"matching cases 应至少2个 missing，实际 {statuses.count('missing')}")
    ck.check(statuses.count("mismatch") >= 2, f"matching cases 应至少2个 mismatch，实际 {statuses.count('mismatch')}")
    ck.check(statuses.count("expired") >= 1, f"matching cases 应至少1个 expired，实际 {statuses.count('expired')}")
    ck.check("cross_document_conflict" in types or "cross_document_conflict" in data.get("case_types", []),
             "matching cases 应至少1个 cross_document_conflict 跨文档冲突案例")
    ck.check(len(set(statuses)) >= 5, f"matching cases 状态多样性偏低: {sorted(set(statuses))}")

    # Validate evidence quotes appear in synthetic material PDFs when poppler is available.
    if shutil.which("pdftotext"):
        text_cache: dict[str, str] = {}
        for c in cases:
            for ev in c.get("evidence", []):
                mid = ev.get("material_id")
                if mid not in manifest_entries:
                    continue
                entry = manifest_entries[mid]
                p = SEED / entry["local_path"]
                if not p.exists():
                    continue
                if mid not in text_cache:
                    text_cache[mid] = norm_ws(pdftotext_full(p) or "")
                ck.check(norm_ws(ev["quote"]) in text_cache[mid],
                         f"case {c.get('case_id')}: evidence quote 未在 {mid} 文本中找到: {ev['quote'][:30]}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--allow-missing-raw",
        action="store_true",
        help="允许真实招标 PDF 尚未下载（仍校验 manifest/JSON/合成材料）",
    )
    args = parser.parse_args()
    ck = Checker()

    manifest = load_json(SEED / "manifest.json", ck)
    if not manifest:
        print("FATAL: manifest.json 无法加载")
        return 1
    entries = validate_manifest(manifest, ck, args.allow_missing_raw)
    validate_synthetic_manifest(entries, ck)
    id_map = validate_requirements(entries, ck, args.allow_missing_raw)
    validate_cases(id_map, entries, ck)

    # Required documentation files
    for rel in ["README.md", "synthetic/materials.json", "requirements_ground_truth.json", "matching_cases.json"]:
        ck.check((SEED / rel).exists(), f"缺少 data/seed/{rel}")
    for rel in ["DELIVERY.md", "SOURCE_RESEARCH.md"]:
        ck.check((HERE / rel).exists(), f"缺少 experiments/dataset/{rel}")

    print(f"checks passed: {ck.passed}/{ck.checks}")
    print(f"manifest files: {len(entries)} (real={sum(1 for e in entries.values() if e.get('origin')=='public_real')}, synthetic={sum(1 for e in entries.values() if e.get('origin')=='synthetic')})")
    print(f"ground truth requirements: {len(id_map)}")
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
