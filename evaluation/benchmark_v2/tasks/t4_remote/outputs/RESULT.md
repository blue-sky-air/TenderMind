# T4 全远程档结果（含 Stage A/B 先行）
- 执行机器：本地笔记本 NVIDIA GeForce RTX 4060 Laptop GPU 8188MiB（非云端 V100；T4 全远程不依赖本地 GPU/8B 服务）
- 远程配置确认：MinerU 远程强制解析（33 份全部 provider=mineru）/ SiliconFlow embedding=Qwen/Qwen3-Embedding-4B、reranker=Qwen/Qwen3-Reranker-4B（REMOTE_EMBEDDING_ENABLED=true、REMOTE_RERANKER_ENABLED=true）/ LLM 模型名=deepseek-v4.1-flash（只写模型名不写 key）
- 实际命令：
  - Stage A+B：`backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py --stages A,B --parse-mineru --allow-external --report-dir evaluation/benchmark_v2/tasks/t4_remote/outputs/reports --parse-cache-dir evaluation/benchmark_v2/tasks/t4_remote/work/parsed_cache`
  - Stage C：`backend/.venv/bin/python evaluation/benchmark_v2/run_benchmark.py --stages C --tiers t4_remote --allow-external --llm-runs 1 --resume --report-dir evaluation/benchmark_v2/tasks/t4_remote/outputs/reports --parse-cache-dir evaluation/benchmark_v2/tasks/t4_remote/work/parsed_cache`（第 1 步与续跑均为同一命令原样执行）
- Stage A：本地通道 条款 213/213、证据 190/190、扫描件 0/14（documents_parsed=33，pages=646，blocks=23365）；
           MinerU 通道 条款 208/213、证据 176/190、扫描件 14/14（documents_parsed=33，pages=646，blocks=6690）；解析失败文档：无（两通道 documents_missing=[]）
- Stage B：bm25_local success@6=0.8372 / evidence recall@6=0.7353 / MRR=0.7631 / p50=79.06ms；
           hybrid_remote success@6=0.8372 / evidence recall@6=0.7941 / MRR=0.7426 / p50=584.12ms；
           hybrid_local skipped（local ML unavailable: No module named 'torch'，无 ml-python，属 TASK 预期正常，本地混合变体留待云端全量时补）
- Stage C 最终报告 JSON：outputs/reports/benchmark_v2_20270101T164313.json（Stage A/B 报告 JSON：outputs/reports/benchmark_v2_20270101T113318.json，两份均保留不删）
- 关键结果表：
  | 项目 | 抽取数 | 抽取召回 | 状态准确率(全量) | 耗时(s) | total_tokens |
  | p001 | 653 | 0.9583 | 0.5833 | 2333.614 | 1794070 |
  | p002 | 929 | 0.9714 | 0.5857 | 3757.401 | 2484370 |
  | p003 | 924 | 0.9718 | 0.6197 | 4123.569 | 2372844 |
- 补充数字（同源 JSON）：状态准确率(matched 子集) p001=0.6087 / p002=0.6029 / p003=0.6377；gold_matched p001=69/72、p002=68/70、p003=69/71；per_requirement 条数 72/70/71；三项目 token 合计 6651284（按各项目 token_usage_run 加总；MinerU 费用按 TASK 口径记 0 元）
- MinerU 明细：实际解析文档数 33（p001/p002/p003 各 11 份），失败文档无，扫描件在 MinerU 通道证据落地 14/14（本地通道 0/14）
- 断点续跑：是。Stage C 人工暂停 1 次（SIGTERM 正常终止，p001/p002 checkpoint 已落盘），原样命令 `--resume` 续跑，跳过 p001/p002 完成 p003（最终 JSON `_resume.loaded=2`）；p003 在续跑进程中另有 disk_cache_hits=10 复用先前部分调用缓存
- 阻塞与偏差（含 MinerU 排队/失败原文摘要）：无阻塞、无 MinerU 解析失败。三项目全部 completed，无失败条目。偏差仅两点：① 执行机器为本地 RTX 4060 而非云端 V100（T4 全远程不使用本地 GPU，该偏差不影响远程通道口径，如实记录）；② hybrid_local 变体 skipped 未补测（TASK 允许，留待云端全量时补）
- 自查：git status 仅本文件夹（outputs/reports/ 下 2 份 AB 报告 + 2 份 Stage C 报告、outputs/RESULT.md）；work/ 已被 .gitignore 忽略不提交；无密钥、无解析缓存、无模型文件；未改任何共享文件
