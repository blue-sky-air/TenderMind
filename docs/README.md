# TenderMind 文档索引

本目录区分**当前有效文档**与**历史过程归档**。历史文档保留当时的计划、探索记录和交付过程，不代表当前实现状态或目录结构。

## 当前有效文档

| 文档 | 内容 |
|---|---|
| [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) | 系统架构、核心数据链与契约、分析流水线、配置、API、本地开发、测试与评测 |
| [architecture/ARCHITECTURE.md](architecture/ARCHITECTURE.md) | Phase 1 架构决策、数据策略、共享 Schema、状态机与端口契约 |
| [architecture/tendermind-workflow.html](architecture/tendermind-workflow.html) | TenderMind 招标符合性分析工作流流程图（独立 HTML，浏览器直接打开） |
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | 产品目标、阶段规划与整体背景 |
| [delivery/phase1/PHASE_1_ACCEPTANCE.md](delivery/phase1/PHASE_1_ACCEPTANCE.md) | Phase 1 真实闭环最终验收报告（真实模型、MinerU、数据库、Worker 与容器） |

相关入口：

- [仓库 README](../README.md)
- [种子数据集说明](../data/seed/README.md)
- [扩充真实数据集来源调研](../experiments/dataset/SOURCE_RESEARCH_EXPANDED.md)
- [模型评测报告](../evaluation/ai_matching/REPORT.md) 与 [解析评测报告](../evaluation/parsing/REPORT.md)
- [experiments 说明](../experiments/README.md)

## 历史归档

以下内容已移至 [archive/](archive/README.md) 保留，用于追溯 Phase 1 之前的探索与任务级交付过程：

- [探索阶段任务总览](archive/exploration/README.md) 及五份探索任务文档（EXP-01 ~ EXP-05）
- [Phase 1 开发计划](archive/development/PHASE_1_PLAN.md)
- 任务级交付记录：[P1-00](archive/delivery/phase1/P1-00.md)、[P1-01](archive/delivery/phase1/P1-01.md)、[P1-02](archive/delivery/phase1/P1-02.md)、[P1-03](archive/delivery/phase1/P1-03.md)、[P1-04](archive/delivery/phase1/P1-04.md)

> 归档文档中的路径（例如旧版 `data/seed/raw/`、`data/seed/manifest.json`）反映当时结构；当前数据目录结构以 [data/seed/README.md](../data/seed/README.md) 为准。
