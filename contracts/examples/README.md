# Contract Examples (P1-00)

所有文件均为 **合成示例**，不包含真实企业材料、私有文档、真实 API Key 或真实模型/MinerU 调用结果。

- `complete_analysis.json`：完整“项目 → 文档 → 解析块 → 要求 → 证据 → 匹配 → 规则 → 风险 → 任务”示例，覆盖 `matched`、`missing`、`expired`、`mismatch` 四类状态，并包含一条已完成的人工复核记录。
- `parsed_document.json`：标准化解析输出示例（Page / Block / Warning / ParseMetadata）。

## 校验方式

```bash
# 仓库根目录，已激活 tendermind conda 环境（或使用其 python 绝对路径）
python backend/scripts/export_contract_schemas.py
cd backend && pytest tests/contracts
```

`contracts/schemas/*.schema.json` 由 `backend/app/schemas/registry.py` 中的 Pydantic 模型生成；测试会检查磁盘上的 Schema 与模型一致，并用 `jsonschema` 校验示例。

`source_text` 不是只靠 Schema 校验：`ProjectAnalysisBundle` 与 `backend/tests/contracts` 会通过 `app.schemas.validation.verify_evidence_ref` 检查其规范化空白后是否为所引用 `block_ids` 的连续子串，以及 `block_ids` 是否真实存在于对应文档/物理页。
