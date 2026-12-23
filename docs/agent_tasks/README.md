# TenderMind 现行 Agent 任务书

路线图见 [../PRODUCTION_IMPROVEMENT_PLAN.md](../PRODUCTION_IMPROVEMENT_PLAN.md)。本目录只放**未完成/进行中**的任务书；已完成的任务书已归档至 [../archive/agent_tasks/](../archive/agent_tasks/README.md)，不要再当作待派任务重复安排。

## 当前一周可派发任务（黑客松 H0）

比赛准备以核心闭环稳定演示为目标。以下三项可以按职责并行，任务 1 和任务 2 先对齐同一演示场景与材料。代码改动限于演示阻断问题。

| 顺序 | 任务 | 任务书 | 建议关系 |
|---|---|---|---|
| 1 | 核心链路端到端彩排 | [HACKATHON_TASK_01_END_TO_END_REHEARSAL.md](HACKATHON_TASK_01_END_TO_END_REHEARSAL.md) | 技术主线，发现并处理演示阻断问题 |
| 2 | 演示场景与材料准备 | [HACKATHON_TASK_02_DEMO_SCENARIO.md](HACKATHON_TASK_02_DEMO_SCENARIO.md) | 与任务 1 共享材料和关键引用 |
| 3 | 演示环境固定与故障恢复 | [HACKATHON_TASK_03_DEMO_ENVIRONMENT.md](HACKATHON_TASK_03_DEMO_ENVIRONMENT.md) | 验证启动和恢复，不做生产扩展 |

推荐启动次序：先定演示材料和功能叙事（任务 2）→ 任务 1 按该场景完整彩排，只有明确阻断项进入代码修复 → 任务 3 固定启动、健康检查和恢复步骤 → 集成人员汇总冻结比赛版本。

## 赛后候选任务

下列任务书已经准备好，可在比赛后按优先级重新启动。本周不派发，除非工作直接解决了演示阻断问题。

| 任务 | 任务书 | 状态 |
|---|---|---|
| 真实检索案例验证 | [NEXT_TASK_01_REAL_RETRIEVAL_CASES.md](NEXT_TASK_01_REAL_RETRIEVAL_CASES.md) | 进行中：首批 5 例 draft 诊断见 [../retrieval/REAL_CASE_DIAGNOSTIC.md](../retrieval/REAL_CASE_DIAGNOSTIC.md) |
| P2 `r07` 无证据误召回实验 | [NEXT_TASK_02_P2_R07_FALSE_POSITIVE.md](NEXT_TASK_02_P2_R07_FALSE_POSITIVE.md) | 未派发 |
| 生产诊断到只读质量报告适配 | [NEXT_TASK_03_PRODUCTION_DIAGNOSTICS_REPORT_ADAPTER.md](NEXT_TASK_03_PRODUCTION_DIAGNOSTICS_REPORT_ADAPTER.md) | 未派发 |
| P3 远程 Provider 受控验证 | [NEXT_TASK_04_P3_REMOTE_PROVIDER_CONTROLLED_EVAL.md](NEXT_TASK_04_P3_REMOTE_PROVIDER_CONTROLLED_EVAL.md) | 未派发（门槛输入见 [../retrieval/P3_REMOTE.md](../retrieval/P3_REMOTE.md)、[../retrieval/REAL_EVAL_READINESS.md](../retrieval/REAL_EVAL_READINESS.md)） |
| P1 解析诊断侧车和真实样本 | [NEXT_TASK_05_P1_PARSING_DIAGNOSTICS.md](NEXT_TASK_05_P1_PARSING_DIAGNOSTICS.md) | 未派发（背景含被并入的 P1 后续清单） |

## 已交付前序任务

A–H 已完成并交付，任务书与交付物映射见 [../archive/agent_tasks/README.md](../archive/agent_tasks/README.md)。赛后任务 01/03/04/05 分别是其后续延伸，不重复实现前序交付。
