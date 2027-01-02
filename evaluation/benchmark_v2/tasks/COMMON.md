# benchmark_v2 任务公共规范（三人分工共用，原四人 T2 已取消）

所有档位任务先读本文件，再读自己文件夹的 `TASK.md`，动手前先完成
[ENV_SETUP.md](./ENV_SETUP.md)（runner 解释器自举、本地模型预下载、ml-python 探测；
依据 `../docs/archive/TEST_FINDINGS.md` 云端实测修订）。本文件是合并时审查的依据。

## 1. 目录与权限边界

```text
evaluation/benchmark_v2/
├─ dataset/            ← 共享输入（生成物，14MB）。只读，禁止在本任务中修改/重生成
├─ generator/          ← 共享生成器。只读
├─ run_benchmark.py    ← 共享 runner。只读（发现 bug 写进 RESULT.md，不要直接改）
├─ serve_local_llm.sh / README.md  ← 只读参考
├─ docs/              ← 运行手册 V100_INFERENCE_AGENT_BRIEF.md + CLOUD_RUNBOOK.md（只读）；
│                        其 archive/ 为已完成计划/测试/验证记录（历史，非现行任务）
└─ tasks/
   ├─ COMMON.md（本文件）/ README.md（分工总览）/ ENV_SETUP.md（开工前必做，环境自举）
   ├─ t1_local/            ← 负责人 A 的全部产出只能进这里
   ├─ t3_hybrid/           ← 负责人 C
   └─ t4_remote/           ← 负责人 D
   （archive/t2_local_enhanced/ 为已取消的 T2 归档，勿执行）
```

- **每人只能新增/修改自己文件夹内的文件。** 共享文件（runner、dataset、generator、
  顶层文档）一律不动；确有问题记入自己的 `outputs/RESULT.md`「阻塞与偏差」一节，
  由整合人统一处理，避免多人改同一文件导致合并冲突。
- 任务过程中产生的报告、缓存、日志全部落在自己文件夹内（路径见各自 TASK.md），
  不写到 `data/tmp/` 或仓库其他位置。

## 2. 分支与协作规范（直连仓库）

本仓库已邀请各位协作者直接参与：每人在本仓库开自己的分支干活，
通过 Pull Request 合入默认分支（main）。分支命名不强制，但请遵守以下流程：

1. **克隆仓库并同步**：克隆本仓库后先更新到最新主干：
   `git checkout main && git pull`，确保拿到最新 dataset/runner
   （本任务的共享文件以主干为准）。
2. **开自己分支**：从最新 `main` 切出个人任务分支，建议命名
   `bench/<tier>-<姓名拼音或工号>`，例如 `bench/t1_local-lisi`；
   不强制格式，但一分支只做自己这一档，**不要直接往 main 提交或推送**。
3. **只在自己文件夹干活**：改动仅限 `evaluation/benchmark_v2/tasks/<tier>/`
   （见第 1 节）；commit 信息建议前缀 `bench(<tier>):`，
   例如 `bench(t2_local_enhanced): 提交三项目端到端结果`。
4. **推送与稍后补充**：过程中可随时把分支推到远程备份进度：
   `git push -u origin <你的分支>`；有后续修正用普通 push 追加 commit，
   不要 force push 已经提过 PR 的分支（确需重写历史要先在 PR 里说明）。
5. **提 PR**：在 GitHub 上以本仓库 `main` 为目标分支、自己的任务分支为源分支
   提 Pull Request，一次 PR 只包含自己这一档的产出；
   标题格式：`bench(<tier>): <一句话结果>`，
   例如 `bench(t3_hybrid): 三项目完成，状态准确率见 RESULT`。
6. **合并后清理**：PR 被合并后，本地切回 `main` 并 `git pull` 同步，
   再按需要开下一轮任务分支；旧任务分支可保留不必讨论。

整合人（仓库所有者）按 t1 → t3 → t4 顺序审查合并；三人目录互不重叠，
正常情况下无代码冲突，冲突仅可能来自误改共享文件——COMMON 第 1 节禁止此类改动。
- PR 描述必须包含：档位、运行机器（GPU 型号/是否云端 V100）、实际执行命令、
  最终采用的报告 JSON 文件名、关键结果数字（抽取召回/状态准确率/耗时/token）、
  是否使用兜底档或有偏差、是否经断点续跑完成、未完成项。模板见第 5 节。

## 3. 绝对禁止提交进仓库的东西

提交前用 `git status --short` 和 `git diff --cached --stat` 自查。以下任何文件
不得出现在 PR 中（每个任务文件夹已配 `.gitignore` 兜底，但仍须自查）：

| 类别 | 典型路径/后缀 |
|---|---|
| 模型权重 | `_v100_probe/`、`models/`、`*.safetensors`、`*.bin`、`*.gguf`、`*.pt`、`*.pth`、`*.onnx` |
| 虚拟环境 | `venv*/`、`.venv/`、`site-packages/` |
| HF/模型缓存 | `~/.cache/huggingface/`、`hub/`、`checkpoints/` |
| 解析缓存与中间产物 | 自己文件夹的 `work/`（含 `parsed_cache/` 逐文档解析 JSON、`llm_cache/` 调用缓存、`stage_c_checkpoints/` 断点检查文件；三者均不进 git、只跟本机走——换机只拉仓库等于从零重算，解析缓存可由 dataset PDF 分钟级重建，LLM 缓存与 checkpoint 不带走） |
| 日志 | `*.log`、`nohup.out`、`logs/`、终端截图 |
| 密钥 | `.env`、任何含 API Key 的文件或截图（`.env` 已被根 .gitignore 忽略，不要强制提交） |
| Python 缓存 | `__pycache__/`、`.pytest_cache/`、`*.pyc` |
| 其他大文件 | 单个文件 >5MB 先停下来问，不要直接提交（报告 JSON 通常 <1MB） |

自查命令（分支上提交前执行，应无输出或只列自己 outputs 内文件）：

```bash
git ls-files --cached | grep -Ei '\.(safetensors|gguf|pt|pth|bin|onnx)$'   # 应无输出
git status --short                                                          # 应只有 tasks/<自己的tier>/ 下文件
```

## 4. 产出命名约定

- 报告 JSON 由 runner 按时间戳自动生成到 `outputs/reports/`，不要私自改名；
  `outputs/RESULT.md` 中注明**最终采用哪一个 JSON**（其余 JSON 保留不删，作为过程证据）。
- 冒烟（F2）报告放 `outputs/reports/smoke/` 子目录，与全量结果分开。
- `RESULT.md` 用自己 TASK.md 末尾的模板填写：手工抄录关键数字，注明命令与偏差。
  **禁止手改 JSON 里的数字**，RESULT.md 的数字必须能与 JSON 对上（整合人会核）。

## 5. PR 描述模板

```text
档位：<tier，如 t1_local>
执行机器：<云端 V100 32GB / 本地；本地 LLM 服务端口/模型名>
实际命令：<粘贴最终全量命令；如用兜底档在此注明>
最终报告 JSON：outputs/reports/benchmark_v2_<时间戳>.json
关键结果：
- 抽取召回：p001 .. / p002 .. / p003 ..
- 状态准确率（matched 子集 / 全量）：..
- 单项目耗时与 token 用量：..
阻塞与偏差：<无 / 说明，如 ml 组件不可用改用 t3_hybrid_bm25>
断点续跑：<否 / 是，中断 N 次后以 --resume 完成>
自查：git status 仅含本档文件夹文件；无模型/venv/缓存/密钥文件
```

## 6. 环境与密钥纪律

- 远程调用（MinerU / SiliconFlow / 远程 LLM）统一用云端 `.env` 中既有 key，
  不要在任何文档、RESULT、commit message、截图中复制 key 内容。
- `--allow-external` 表示你确认本次远程调用的数据范围（合成数据集，无真实企业材料）。
- 本地服务（vLLM）只监听本机回环地址，不要改端口对外暴露。
- 同一台 V100 机器上三档任务**必须串行**（本地 8B 服务占约 29GB 显存，
  无法与他人任务并行）；若各人有独立机器可并行。排期见 `tasks/README.md`。

## 7. 失败与阻塞处理

- 中断优先断点续跑（第 8 节）；某一步失败（如模型下载失败、MinerU 单文档解析失败）
  按 TASK.md 的兜底说明处理，不得为了跑通而修改共享 runner、dataset 或 prompt。
- 超过 1 小时无法自解：停跑，在 RESULT.md 写清错误原文、已尝试步骤与时间，
  并在 PR 里标注「阻塞未完成」，已完成部分的报告 JSON 照样提交——部分结果可用，
  整合人按项目粒度汇总。
- 任何参数调整（模型名、端口、轮次）只在自己 TASK 允许范围内，并记入 RESULT.md。

## 8. 断点续跑（runner 已内置，任务命令默认带 `--resume`）

全量命令一旦中断（进程被杀、断网、机器重启、手动停），不要从零重跑：

1. 恢复被中断的外部条件（本地 vLLM 服务重启、ml-python 路径不变），
   **原样重跑同一条全量命令**（TASK.md 中的命令自带 `--resume`）。
2. 已完成的「档×项目」条目会从 `work/stage_c_checkpoints/` 读回跳过（日志打印
   `resume: skip completed ...`），解析缓存、LLM 磁盘缓存同样复用，
   中断最多损失当前正在跑的那一个项目。
3. 指纹保护：数据集、LLM 端点/模型、档位列表、chunk 参数、ml-python 若与上次不同，
   checkpoint 自动失效、从头跑——这是正常保护，不是 bug，不要删缓存硬凑一致。
4. 失败的条目不落 checkpoint，重跑会重试，这是预期的。
5. 一直跑到全部项目完成后，`outputs/reports/` 下最后那份完整 JSON 才是最终交付依据，
   `RESULT.md` 注明「本轮是否经断点续跑」；`work/` 全部内容仍不提交。
