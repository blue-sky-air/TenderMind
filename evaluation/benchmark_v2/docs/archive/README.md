# benchmark_v2 文档归档索引

这里集中存放已完成阶段的计划、测试与验证记录，**不是现行任务说明**。
现行入口：benchmark 总览 [../../README.md](../../README.md) → [../../tasks/README.md](../../tasks/README.md)（四人分工）。

| 文档 | 内容 | 状态 |
|---|---|---|
| [TEST_FINDINGS.md](./TEST_FINDINGS.md) | 2026-12-29 云端全流程实测踩坑清单（环境缺失、0.6B 不自动下载等） | 历史记录；其结论已吸收进 `tasks/ENV_SETUP.md` 与各 TASK.md，原文保留备查 |
| [T1_FIX_PLAN.md](./T1_FIX_PLAN.md) | T1 长输出阻塞修复计划（temperature/max_tokens 设置化、引擎拆分兜底） | 已执行完毕（PR #6），不再作为待办 |
| [FIX_VERIFICATION.md](./FIX_VERIFICATION.md) | 上述修复的验证报告：单测全过、F2 冒烟观察到第 84 次调用阻塞已消除、但冒烟/全量未跑完 | 历史证据；正式全量由四位负责人按现行 TASK.md 执行并回填各自 RESULT.md |

现行参考（不在归档区）：[../CLOUD_RUNBOOK.md](../CLOUD_RUNBOOK.md)（云端运行手册）、
[../V100_INFERENCE_AGENT_BRIEF.md](../V100_INFERENCE_AGENT_BRIEF.md)（V100 推理栈实测回填）。
