# TenderMind 文档索引

本目录区分**当前有效文档**与**历史过程归档**。历史文档保留当时的计划、探索记录和交付过程，不代表当前实现状态或目录结构。当前唯一路线图是 [PRODUCTION_IMPROVEMENT_PLAN.md](PRODUCTION_IMPROVEMENT_PLAN.md)；检索主题的现行规范与报告集中在 [retrieval/](retrieval/)，解析设计提案在 [parsing/](parsing/)。

## 当前有效文档

| 文档 | 内容 |
|---|---|
| [PRODUCTION_IMPROVEMENT_PLAN.md](PRODUCTION_IMPROVEMENT_PLAN.md) | ★ 唯一路线图：当前以黑客松核心链路演示为目标（H0），赛后保留 P0–P6 生产化路线 |
| [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) | 系统架构、核心数据链与契约、分析流水线、配置、API、本地开发、测试与评测（§10 检索默认配置与诊断接口） |
| [DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md) | Docker 四容器部署说明：卷与环境注入、本地 ML 挂载、GPU 直通（compose override）宿主配置与排障 |
| [architecture/ARCHITECTURE.md](architecture/ARCHITECTURE.md) | Phase 1 架构决策、数据策略、共享 Schema、状态机与端口契约 |
| [architecture/MODULAR_PROFILES_AND_SYNTHETIC_E2E.md](architecture/MODULAR_PROFILES_AND_SYNTHETIC_E2E.md) | 模块化流水线档位（本地隐私/本地增强/远程质量）与合成端到端评测：项目级配置快照、按目标外发许可与自动降档、模型冻结参数、任务拆分 T1–T11；主体已实施（pilot），合成集见 `evaluation/synthetic_e2e/` |
| [architecture/tendermind-workflow.html](architecture/tendermind-workflow.html) | TenderMind 招标符合性分析工作流流程图（独立 HTML，浏览器直接打开） |
| [PROJECT_PLAN.md](PROJECT_PLAN.md) | 产品背景计划书（背景文档，阶段路线以主计划书为准） |
| [agent_tasks/README.md](agent_tasks/README.md) | 现行任务书索引：当前一周黑客松任务（3）+ 赛后候选任务（5） |
| [retrieval/EVALUATION.md](retrieval/EVALUATION.md) | P0 检索评测规范（权威版本）：标注规范、数据格式、指标定义、数据与许可边界；操作速查见 `evaluation/retrieval/README.md` |
| [retrieval/P2_SCHEME_A.md](retrieval/P2_SCHEME_A.md) | P2 轻依赖检索方案 A：已成生产默认的逐项 pilot 实验、配置 hash、失败案例与验收记录 |
| [retrieval/QUALITY_MONITORING.md](retrieval/QUALITY_MONITORING.md) | P2 检索质量跟踪与抽样复核方案 + 离线只读监控报告器实现附录（含生产 trace 持久化落地记录） |
| [retrieval/REAL_CASE_DIAGNOSTIC.md](retrieval/REAL_CASE_DIAGNOSTIC.md) | 真实材料小规模检索诊断（进行中，draft 待审，无正式金标） |
| [retrieval/REAL_EVAL_READINESS.md](retrieval/REAL_EVAL_READINESS.md) | 真实检索评测样本许可与就绪门槛（NEXT_TASK_01 冻结首个真实评测集时即失效，届时归档） |
| [retrieval/P3_REMOTE.md](retrieval/P3_REMOTE.md) | P3 效果优先实验总记录：本地原型、远程试验计划与命令、失败复核、成本/可靠性门槛（未接入生产默认） |
| [parsing/OCR_ROUTING.md](parsing/OCR_ROUTING.md) | P1 解析质量信号与页级 OCR 路由设计提案（未实施，NEXT_TASK_05 输入） |
| [delivery/phase1/PHASE_1_ACCEPTANCE.md](delivery/phase1/PHASE_1_ACCEPTANCE.md) | Phase 1 真实闭环最终验收报告（真实模型、MinerU、数据库、Worker 与容器） |

相关入口：

- [仓库 README](../README.md)
- [种子数据集说明](../data/seed/README.md)
- [扩充真实数据集来源调研](../experiments/dataset/SOURCE_RESEARCH_EXPANDED.md)
- [模型评测报告](../evaluation/ai_matching/REPORT.md) 与 [解析评测报告](../evaluation/parsing/REPORT.md)（§6 为 P1 离线诊断摘要）
- [experiments 说明](../experiments/README.md)

## 历史归档

以下内容已移至 [archive/](archive/README.md) 保留，用于追溯 Phase 1 之前的探索、任务级交付过程和已完成的检索任务：

- [探索阶段任务总览](archive/exploration/README.md) 及五份探索任务文档（EXP-01 ~ EXP-05）
- [Phase 1 开发计划](archive/development/PHASE_1_PLAN.md)
- 任务级交付记录：[P1-00](archive/delivery/phase1/P1-00.md)、[P1-01](archive/delivery/phase1/P1-01.md)、[P1-02](archive/delivery/phase1/P1-02.md)、[P1-03](archive/delivery/phase1/P1-03.md)、[P1-04](archive/delivery/phase1/P1-04.md)
- 已完成的生产化 Agent 任务书 A–H：[archive/agent_tasks/](archive/agent_tasks/README.md)（含任务→交付物映射）
- P2 小案例诊断流程演练稿：[archive/retrieval/P2_SMALL_CASE_DIAGNOSTIC.md](archive/retrieval/P2_SMALL_CASE_DIAGNOSTIC.md)（仅合成 pilot，无真实材料结论）

> 归档文档中的路径（例如旧版 `data/seed/raw/`、`data/seed/manifest.json`）反映当时结构；当前数据目录结构以 [data/seed/README.md](../data/seed/README.md) 为准。
