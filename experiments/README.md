# experiments 目录说明

本目录保存 TenderMind 在 Phase 1 正式实现之前的探索阶段代码、fixtures 与调研记录。除 `dataset/` 中的数据工具外，其余目录均为**历史探索**，不是当前正式业务实现，也不需要参与部署。

| 目录 | 当前定位 | 说明 |
|---|---|---|
| [dataset/](dataset/) | 仍在使用（数据工具） | [validate.py](dataset/validate.py) 校验 `data/seed/` 数据；[generate_synthetic.py](dataset/generate_synthetic.py) 生成 9 份合成材料；`SOURCE_RESEARCH*.md` 记录数据来源与复现方式 |
| [open_source/](open_source/) | 历史调研 | 同类项目与开源技术调研、最小复现记录；当前实现已按 [docs/architecture/ARCHITECTURE.md](../docs/architecture/ARCHITECTURE.md) 收敛 |
| [document_parsing/](document_parsing/) | 历史探索 | pdfplumber/PyMuPDF 解析验证原型；已被 `backend/app/services/parsing/` 正式解析链路取代 |
| [ai_matching/](ai_matching/) | 历史探索 | 早期 Mock 语义提取/匹配/规则验证；已被 `backend/app/services/analysis/` 和 `evaluation/ai_matching/` 取代，其中的 Mock 输出不代表真实模型结果 |
| [mini_demo/](mini_demo/) | 历史探索 | 早期 Next.js 交互原型；已被仓库内 `frontend/` 取代，保留作为交互与视觉验证记录 |

说明：

- `mini_demo/node_modules/`、`mini_demo/.next/` 等本地依赖与构建产物已被 `.gitignore` 排除，不入库；不再运行旧原型时可在本地清理。
- 各子目录的 `DELIVERY.md` 记录了当时任务结论，属于历史记录；当前有效文档见 [docs/README.md](../docs/README.md)。
- 数据集的真实/合成边界与当前目录结构见 [data/seed/README.md](../data/seed/README.md)。
