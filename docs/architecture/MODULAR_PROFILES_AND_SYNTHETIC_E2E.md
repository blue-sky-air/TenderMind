# 模块化流水线档位与合成端到端评测设计

- 状态：**主体已实施并完成首轮多项目评测**（2026-12-26）。已落地：项目级配置与任务快照、三档预设与自动降档、按目标许可、解析三模式、统一检索工厂与本地 Qwen3-Reranker 适配器、本地 ML 子进程、前端档位面板、11 项目合成集（137 query，含长文档项目与 hard 项目：跨页表格/OCR 噪声/错误主体干扰/噪声扫描件，dev/holdout 切分）与三阶段 benchmark harness、dev 调参冻结（向量权重 1.0；远程档单独调参 alt instruction＋池 20）与 holdout 验证、MinerU 小样本远程解析跑批（含噪声扫描件）。未完成：全量项目 Stage C 跑批、解析变体表缓存（当前单槽位＋模式校验重解析）、本地 LLM 路由验证。
- 范围：项目级运行时可切换的解析/检索/Embedding/Reranker/LLM 档位，以及只用合成材料、覆盖上传到最终分析的端到端 benchmark。
- 权威边界：本文件定义要新建的模块化档位与合成评测；既有检索指标与标注规范仍以 [EVALUATION.md](../retrieval/EVALUATION.md) 为准，既有 P2/P3 实验结论仍以 [P2_SCHEME_A.md](../retrieval/P2_SCHEME_A.md)、[P3_REMOTE.md](../retrieval/P3_REMOTE.md) 为准。本文件不改变这两个结论，也不把合成集结果外推为真实生产准确率。

## 1. 目标与非目标

### 1.1 目标

1. 把当前流水线从“部署级全局配置”升级为“项目级可切换档位”：同一项目在运行时选择预设档位或逐模块覆盖，重新分析后得到可对比的结果。
2. 用项目预设表达企业在**数据外发意愿、成本预算、算力条件**之间的取舍：
   - 不愿外发检索材料时，解析与检索留在本地；
   - 本地 GPU/API 预算允许时，可在本地或远程使用向量检索与重排；
   - 所有档位共用同一证据回查契约，结论仍回到原始文档、页码与 block。
3. 用一整套可生成的合成招标文件与企业材料，从上传解析开始端到端比较三个预设档位，选出每个档位内部冻结的模型与参数，并量化质量、延迟和成本差异。
4. 保持比赛演示与真实生产共用同一套代码与契约：演示项目只是使用合成数据和某个档位运行真实流水线，而不是演示时另走一套 stub 流水线。

### 1.2 非目标（第一阶段）

- 不使用真实企业材料建评测集，不做真实生产质量结论。
- 不测试本地 LLM：接口与路由槽位预留，但第一阶段三档共用远程 LLM。
- 不建立多租户权限体系；“企业自选档位”在当前单部署形态下表现为项目配置，由部署方或项目操作者选择。
- 不横向扫描大量模型。第一阶段只冻结下文型号；模型候选扩展留作档位选定后的第二轮实验。
- 不引入独立向量数据库服务。向量索引仍在分析任务内构建；持久化索引与跨任务向量缓存不在第一阶段范围。

## 2. 现状基线（设计输入）

| 区域 | 当前实现 | 对本设计的含义 |
|---|---|---|
| 解析 | `pdfplumber` 本地优先，无文本层页面整篇转 MinerU；强制远程名单走 env | 需要新增显式 `parser_mode`，尤其是本地档不得自动转远程 |
| 生产检索 | `EvidenceIndex + RetrievalConfig.scheme_a_v1()`（BM25Plus、强词受控回退、材料类型受控回退、结构化加分、上下文扩展、多样性） | 本地隐私档直接沿用，不另起检索实现 |
| Hybrid 检索 | `HybridEvidenceRetriever` 已实现 BM25＋向量＋结构化 RRF＋可选 reranker，但未接入生产 `AnalysisEngine` | 需要统一候选/Trace 契约并由工厂注入引擎 |
| Embedding | 本地 Qwen3-Embedding-0.6B 与 SiliconFlow Qwen3-Embedding-4B 适配器已存在 | 两者同协议，可按档位选择；本地实际模型快照需写入 ML 环境 |
| Reranker | 本地现为 bge-reranker-base 的序列分类适配；远程为 SiliconFlow Qwen3-Reranker-4B | 本地增强档改用 Qwen3-Reranker-0.6B 时必须新写因果打分适配器，不能只改模型名 |
| LLM | OpenAI 兼容提供方，base_url/model 由 env 驱动；正式评测模型为 `deepseek-v4.1-flash`、`reasoning_effort=none` | 已是通用接口，本地端点可通过路由登记接入；第一阶段只用远程路由 |
| 配置作用域 | `Settings` 为部署全局 env；`Project` 无流水线字段；Worker 按全局 settings 解析提供方 | 需要项目级配置存储、任务快照和按快照构建提供方 |
| 外发许可 | 每文档单个布尔 `external_processing_allowed`＋说明；policy 层已有 target 字面量但共用同一布尔 | 需要按目标拆分许可，并保持 fail-closed |
| 解析缓存 | 文档只有一个 `parsed_document` 槽位；已解析则跳过重解析 | 切解析档位时若不引入配置键，会静默复用旧解析结果，这是必须修复的语义问题 |
| 演示模式 | `DEMO_MODE=true` 时整链替换为 contract stub | stub 不是档位；档位对比必须在 `DEMO_MODE=false` 的真实流水线上运行 |

## 3. 设计原则

1. **可替换单元是“档位组合包”，不是裸模块。** 换 Embedding 必然连带维度、池化、候选阈值和重建索引；换解析器必然改变 block 切分。因此项目配置保存预设或模块覆盖，但真正执行与对比的单位是解析后冻结的 `EffectiveProfile`。
2. **契约不变。** 无论哪个档位，解析输出仍是 `ParsedDocument`，证据仍经 `verify_evidence_ref` 回查，LLM 只看有限候选片段，确定性规则不交给模型。
3. **策略在任务快照中冻结。** 项目配置可随时修改，但每次分析在排队时生成不可变快照；运行中、暂停恢复时都使用快照，配置哈希随任务和检索诊断落库。
4. **外发 fail-closed，按目标检查。** 任一远程模块调用前必须确认全部参与文档对该目标已授权；本地解析、本地模型推理和 BM25 不触发外发许可。
5. **冲突先拦截、降档必须显式。** 许可或提供方不可用默认拦截；用户明确选择自动降档后，系统按整项目统一规则降级，并在任务、结果页和报告中同时展示“用户选择”与“实际生效”，不得把降档结果冒充原档位。
6. **本地与远程不混编同一种索引。** 一个项目的向量索引只能由一种 Embedding 模型构建。解析可以逐文档路由，但一个任务的解析模式由档位决定；Reranker 对一个任务只能使用一种远程/本地实现。
7. **成本与隐私对用户可见。** 档位卡片和高级设置实时列出实际外发目标、是否需要 GPU、主要成本来源；每次任务记录各模块调用量、token、延迟和缓存命中。
8. **合成结论有边界。** 所有报告必须标注数据集来源、生成器版本和“合成集结论”，字段 `quality_conclusion_allowed=false`，不得表述为真实材料准确率。

## 4. 三个预设档位（第一阶段唯一测试对象）

### 4.1 档位矩阵

| 维度 | 本地隐私档 `local_privacy_v1` | 本地增强档 `local_enhanced_v1` | 远程质量档 `remote_quality_v1` |
|---|---|---|---|
| 解析模式 | `local_only`：pdfplumber，仅本地 | `local_only`：pdfplumber，仅本地 | `auto`：文本层本地优先，无文本层整篇 MinerU |
| 检索器 | `bm25_scheme_a` | `hybrid` | `hybrid` |
| Embedding | 无 | 本地 `Qwen/Qwen3-Embedding-0.6B` | 远程 `Qwen/Qwen3-Embedding-4B`，SiliconFlow |
| Reranker | 无 | 本地 `Qwen/Qwen3-Reranker-0.6B`（新适配器） | 远程 `Qwen/Qwen3-Reranker-4B`，SiliconFlow |
| LLM | 远程路由，三档共用冻结参数 | 远程路由，同左 | 远程路由，同左 |
| 实际外发目标 | `llm` | `llm` | `mineru`（仅被路由文档）、`llm`、`embedding`、`reranker` |
| GPU | 不需要 | 建议 8GB 以上 GPU；CPU 只作可运行兜底 | 本地不需要（模型在远程） |
| 主要成本 | LLM token | LLM token＋本地算力 | LLM token＋MinerU 页面费＋Embedding/Reranker token 与请求 |

命名说明：第一阶段的“本地隐私档”指解析与检索不外发，但 LLM 仍走远程端点；本地 LLM 路由接通并验证前，不宣传为“全离线”。

### 4.2 本地增强档与远程质量档的同家族参数

- Embedding 两档均为 Qwen3 家族、全程使用同一条 query instruction：`为以下招投标要求检索相关的企业材料证据`。文档侧不加 instruction。
  - 本地：0.6B，1024 维，固定模型 revision，`local_files_only=true`，`max_length=512`，GPU batch 16。
  - 远程：4B，显式固定 `dimensions=2560`，batch 16，timeout 30s，retries 2。远程模型 revision 不可控，任务快照记录模型 ID、端点、实测维度和执行日期；维度与 2560 不符时失败关闭。
- Reranker 两档均为 Qwen3 家族，instruction 用英文（模型卡建议多语言任务用英文定制 instruction）。两档最初共用同一条：

  `Given a tender requirement, retrieve passages from enterprise materials that contain relevant evidence for assessing compliance, whether supporting or contradicting, especially facts about entities, certificates and validity, project experience, dates, amounts, personnel and technical parameters.`

  dev 集单独调参后（`tune_remote.py`），远程档改用显式点名反向决定性证据的 instruction（过期/错范围证书、门槛前合同日期、低于门槛金额、主体名/信用代码不一致、低于要求的技术参数须高排），四字面命中 decisive Recall 0.864→0.970；该增益在 holdout 上同样成立（Recall@6 0.889→1.000），故远程档冻结此 instruction，本地档保持原指令。

  - 本地 0.6B：因果模型打分，不使用序列分类头。按官方模板构造输入：系统提示判定文档是否满足 query 与 instruction，答案只能 yes/no；用户部分依次放 instruction、query、document；末尾保留空 think 分隔后取最后一个位置的 `yes`/`no` logit，输出 `p(yes)`（两 logit 的 softmax 概率）。tokenizer 必须左填充；`true/false` token id 由 tokenizer 派生，不写死。`max_length=1024`，batch 8，固定模型 revision，`local_files_only=true`。截断时保留模板前后缀并对中间文本做 longest-first 截断；截断量写入该次调用诊断计数。
  - 远程 4B：SiliconFlow `/rerank`，显式传远程专用 instruction，`max_documents_per_request=64`，timeout 30s，retries 2。
  - rerank 池与排序：本地池 12 纯重排；远程池 20 且用 RRF blend（alpha=0.7，融合名次与重排名次加权）——扩入长/hard 项目的 dev 集上 blend0.7 优于纯重排（R@6 0.906 vs 0.884），能防止单点重排推翻融合排序、误降反向决定性证据。候选 passage 沿用混合检索器的 1200 字上限；纯重排同分维持融合顺序。

### 4.3 共享检索参数（冻结值）

本地增强档与远程质量档共用同一套融合参数，只换 Embedding/Reranker 提供方：

| 参数 | 冻结值 |
|---|---|
| 最终返回 `top_k` | 6（交给匹配 LLM 的候选数） |
| BM25 基础通道 | `scheme_a_v1`，`min_score=0.05` |
| 每通道候选池 | 20 |
| RRF | k=60；BM25 权重 3.0，向量权重 1.0；独立结构化通道权重 0（结构化已在 BM25 基础通道内计分，避免重复计数）。向量权重 0.3→1.0、本地 rerank 池 12（20 更差）、guard 0.6（0.5 使无证据候选暴涨）为本地档 dev 集调优结论；远程档单独调参结论见 §4.2（权重 1.0、池 20、alt instruction、RRF blend 0.7），冻结后用 holdout 验证 |
| 向量单独准入 | 无词面通道支持的纯向量候选须 cosine ≥ 0.6（防止无证据 query 被语义近似误召回） |
| 材料类型 | 基础通道沿用 Scheme A 的受控回退；向量通道按预测类型硬过滤（与既有 P3 评估配置一致） |
| 上下文 | 同页相邻 ±1 block 扩展 |
| 多样性 | 每文档≤3；每 `(document, block_type)`≤1；不足时 overflow 回填 |
| Rerank 池 | 本地 12 / 远程 20 |

上述值来自已有 P3 配置（[evaluate_p3_hybrid.py](../../evaluation/retrieval/tools/evaluate_p3_hybrid.py)）；在合成开发集上允许调整，但调整只发生在开发集，留出集运行前冻结。

### 4.4 LLM 冻结参数（三档共用）

| 项 | 固定值 |
|---|---|
| 路由 | 远程 OpenAI 兼容端点（第一阶段） |
| 模型 | `deepseek-v4.1-flash` |
| 思考强度 | `reasoning_effort=none` 全阶段；`enable_thinking` 不设置 |
| 温度 | `temperature=0`（现有提供方写死） |
| 超时/重试 | timeout 180s，retries 1（与既有正式评测的验收运行一致） |
| Prompt | 四个 prompt 版本整表冻结并记录版本与文件哈希；材料事实提取使用 v2 |
| 备用模型 | `hy4-flash` 不进入第一阶段矩阵，不自动切换 |

固定 LLM 的目的：三档对比只测解析与检索变量。匹配阶段单独开思考强度属于第二轮实验，不与档位结论混杂。

### 4.5 本地 LLM 路由的预留语义

- 服务端登记 LLM 路由表：每条路由含路由 ID、端点类型（远程/本地）、模型 ID、参数模板、`is_local_endpoint` 与 `tested` 标记。密钥只存在于部署 env，项目配置只保存路由 ID。
- 第一阶段三个预设全部引用远程路由。本地路由（未来的 vLLM/Ollama 等 OpenAI 兼容端点）只登记槽位，`tested=false`，不进入 benchmark，也不出现在“已验证档位”宣传中。
- 本地端点不触发外发许可：闸门按路由的 `is_local_endpoint` 判定，本地端点调用记入提供方运行元数据但不要求 `llm` 目标许可。端点是否本地由服务端注册表声明，前端不能自填 URL 绕过。

## 5. 项目级配置、解析与生效

### 5.1 项目流水线配置（建议 schema）

项目保存“选择”，不保存已降级结果：

```jsonc
{
  "config_version": 1,
  "preset_id": "local_enhanced_v1",       // 与 overrides 冲突时以 overrides 为准，并标记自定义
  "parser_mode": "local_only",            // local_only | auto | forced_remote
  "retriever": "hybrid",                  // bm25_scheme_a | hybrid
  "embedding": {
    "route": "local",                     // none | local | remote
    "model_id": "Qwen/Qwen3-Embedding-0.6B",
    "dimensions": null,
    "query_instruction": "为以下招投标要求检索相关的企业材料证据",
    "max_length": 512
  },
  "reranker": {
    "route": "local",                     // none | local | remote
    "model_id": "Qwen/Qwen3-Reranker-0.6B",
    "instruction": "<§4.2 档位对应英文指令>",
    "max_length": 1024
  },
  "llm": { "route_id": "remote_default" },
  "consent_conflict_policy": "block"     // block | auto_downgrade
}
```

约束：

- 引擎不接受前端传来的任意 endpoint、API key 或本地模型路径；模型只能从服务端登记表按 ID 选择。
- `preset_id` 与逐模块字段同时存在且不一致时，生效配置标记 `customized=true`，界面显示“自定义组合”，不冒充预设档位（benchmark 只背书三个预设）。
- Reranker 开启时必须先有候选池（BM25 或 Hybrid 均可）；Embedding 远程时必须固定维度期望值；LLM 路由必须存在且已启用。
- 共享检索参数按 §4.3 存入配置快照；高级界面第一阶段不开放每个权重，只开放模块来源选择，避免用户界面变成不可验证的参数实验室。后续如需开放，必须同步给出参数说明与重置到预设的入口。

### 5.2 任务快照

每次创建分析任务时，在排队前完成预检与解析，生成不可变快照并存入任务行（建议一个 `pipeline_snapshot` JSONB 加一个 `pipeline_config_hash` 列）：

- `selected`：项目当时保存的配置；
- `effective`：通过许可与可用性检查后的实际生效配置；
- `preset_id/customized`、`config_version`、配置哈希（对规范化 JSON 做 SHA-256）；
- `downgrades[]`：模块、原选择、替补实现、原因码、受影响文档 ID；
- `outbound_targets`、`provider_descriptors`：各模块实际 provider/model/dimension/revision/route 的脱敏描述（不含密钥与原文）；
- `blockers[]`：仅在拦截时返回给前端，不生成可运行任务。

Worker 只读取快照构建提供方；项目中途改配置不影响已排队、运行中或暂停恢复的任务。检索诊断的配置身份升级为“流水线快照哈希＋检索策略哈希”双哈希。

### 5.3 存储与 API（建议）

- 数据：`projects.pipeline_config JSONB`（新迁移；既有项目默认 `local_privacy_v1`，迁移脚本同时生成配置哈希字段版本）；`analysis_jobs.pipeline_snapshot JSONB` 与 `pipeline_config_hash`。
- API：`GET/PUT /api/v1/projects/{project_id}/pipeline-config` 读取/保存选择；`POST .../pipeline-config/preview` 只做解析与可用性/许可预检，返回 selected、effective、blockers、downgrades 与外发目标清单，不创建任务、不发网络请求。
- 创建分析：`AnalysisCreateRequest` 增加可选的 `consent_resolution`（`block` 默认，或本次运行的 `auto_downgrade`）。检测到冲突且策略为 `block` 时同步返回错误码 `pipeline_consent_conflict`，details 列出文档与缺失目标，前端弹窗提供“去补授权”“改档位”“自动降档运行（含记住为项目默认）”三个动作。
- 兼容：不带新字段的旧客户端按项目已保存配置运行；项目无配置时用本地隐私预设，不回退到部署 env 的远程开关。

### 5.4 前端形态（建议）

- 项目设置区：三张预设卡（隐私范围、成本构成、GPU 要求、适用场景一句话），下方“高级设置”展开逐模块选择：解析模式、检索器、Embedding 来源、Reranker 来源、LLM 路由。
- 实时摘要：实际外发目标清单、预计重解析文档数、是否需 GPU；选择与预设不一致时卡片高亮失效并标“自定义”。
- 启动分析冲突弹窗：列明缺许可的文档与目标；按钮为“修改授权”“自动降档运行”“记住自动降档为项目默认”。
- 结果页：显示本次任务的生效档位（或“自定义”“已自动降档”徽标），点开可看快照摘要与各模块实际模型。

## 6. 外发许可（按目标）与自动降档

### 6.1 许可模型

在现单布尔基础上增加按目标许可。建议 `DataPolicy` 演进为：

- `external_processing_allowed`：总开关（兼容字段，表示任一目标可外发）；
- `external_targets`：`{"mineru": bool, "llm": bool, "embedding": bool, "reranker": bool}`；
- `external_processing_note`：任一目标为真时必填（沿用既有校验）。

新建/上传语义：总开关关闭 → 四目标全假；总开关开启 → 四目标默认全真，前端可单项取消。合成材料生成时直接四目标全真并填写生成器授权说明。

既有文档迁移必须保守，不得借迁移扩大授权：原 `external_processing_allowed=true` 迁为 `mineru=true, llm=true, embedding=false, reranker=false`（历史授权实际覆盖的仅是解析与 LLM），并在界面提示重新确认新增两项。原 false 全假不变。

闸门改造：[policy.py](../../backend/app/core/policy.py) 的检查改为按 `target` 读取对应目标许可；本地提供方（本地解析、本地 Embedding/Reranker、本地 LLM 路由）不调用该闸门。每次远程调用前仍逐目标检查，禁止用 LLM 许可推定 Embedding/Reranker 许可。

### 6.2 预检范围（整项目参与集合）

- `mineru`：`auto` 模式下预检全部文档（任一文档可能因无文本层整篇远程）；`forced_remote` 同理；`local_only` 不查。
- `embedding`（仅远程）：招标文件（query 文本来源）＋全部企业材料（被索引文档）。
- `reranker`（仅远程）：招标文件＋全部企业材料（保守取全集，因为候选文档运行期才确定）。
- `llm`（仅远程路由）：招标文件＋全部企业材料；本地路由跳过。

预检必须在创建任务、排队和任何网络调用之前完成；未授权时网络调用次数断言为 0（沿用现有 transport spy 测试口径）。

### 6.3 自动降档规则（整项目统一）

仅当用户在冲突弹窗明确选择（或项目默认策略为自动降档）时启用：

| 缺失项 | 替补实现 | 仍不可用时 |
|---|---|---|
| MinerU 许可/配置 | 解析模式改 `local_only` | 扫描页走现有 warning/人工复核路径，不静默当成功 |
| 远程 Embedding 许可/配置 | 本地 Embedding（模型快照可用时） | Embedding 关闭，检索降为 BM25 Scheme A |
| 远程 Reranker 许可/配置 | 本地 Reranker（模型快照可用时） | Reranker 关闭，保留融合排序 |
| 本地 Embedding/Reranker 模型不可用 | 对应模块关闭并记录 unavailable 原因 | 检索退回 BM25，不中断其他模块 |
| 远程 LLM 许可缺失 | 本地 LLM 路由（已登记、已配置且 `tested=true` 时） | **仍拦截**：第一阶段本地 LLM 未验证，无本地端点即不可运行 |

降档只替换缺失模块，其余模块保持用户选择。最终生效配置与原因写入任务快照、结果页徽标和 benchmark 明细；报告按“生效档位”归组，不按用户选择的档位归组。

### 6.4 运行期失败口径

- Embedding 建索引或查询失败：跳过向量通道，记录 `vector_error`，BM25 通道继续（沿用 Hybrid 既有回退）。
- Reranker 失败：保留融合排序，记录 `rerank_error`。
- MinerU 任务失败：整篇远程失败不以本地残缺结果冒充成功（沿用现有口径）；`auto` 模式下该失败属任务级失败并给出可读错误。
- LLM 匹配调用失败：该条转 `pending_review`（沿用现有口径）；要求/材料提取阶段失败按现有任务失败与检查点恢复口径处理。

## 7. 模块契约与接线改造

### 7.1 统一检索器输出

新增引擎侧检索器协议（示意）：

```text
search_with_trace(project_id, requirement, top_k)
  -> (candidates: list[RetrievedCandidate], trace: dict)
```

- `EvidenceIndex` 与 `HybridEvidenceRetriever` 都适配到现有 `RetrievedCandidate`（保留 anchor_block_id、block_type、context_expanded、score_components、channel_hits），`to_prompt_dict` 不变。
- BM25 档位直接返回现有 Scheme A 结果；Hybrid 档位返回融合/重排后结果；是否启用 Reranker 由工厂组合决定，引擎不感知是哪种实现。
- `AnalysisEngine` 构造时注入检索器工厂与完整流水线快照（或由 Worker 构建好的检索器），删除引擎内写死 `EvidenceIndex(PRODUCTION_RETRIEVAL_CONFIG)` 的现状。`_build_analysis_index` 改为按快照构建：材料事实摘要仍注入 BM25 基础通道（保持与生产现行语义一致），向量通道只索引原始 block 文本。
- 检索诊断身份由“策略哈希”升级为“流水线快照哈希＋策略哈希＋Provider 描述哈希”，保证报告可区分同策略不同提供方。

### 7.2 提供方工厂

建议在 `backend/app/worker/providers.py` 之外新增按快照构建的工厂层，职责：

- 解析器：按 `parser_mode` 构建 `DocumentParsingService` 的模式参数（`local_only` 禁止转远程；`auto` 沿用现行无文本层转远程；`forced_remote` 沿用强制名单机制）。
- Embedding：按 route 构建本地/远程适配器或 `None`；远程必须校验启用开关、端点与期望维度。
- Reranker：按 route 构建本地 Qwen3 新适配器/远程适配器或 `None`。
- LLM：按路由表构建现有 OpenAI 兼容提供方（远程或未来本地端点共用同一类，仅 settings 不同）。
- 全部工厂输出 `describe()` 脱敏描述进入任务快照；构建失败区分“配置缺失（拦截）”与“运行期失败（按模块回退）”。

### 7.3 本地 ML 进程边界

本地 Embedding 与本地 Reranker 现有实现都依赖 torch/transformers，评测期通过独立 ML worker 子进程调用。生产接线二选一，须在实现任务中定版：

1. 后端镜像增加 ML 依赖并在 Worker 进程内懒加载（部署重、与现有轻依赖后端冲突）；
2. 保留独立本地 ML worker 进程协议（stdio JSON-lines 或本地端口），主进程只传文本与参数（与现有评测做法一致，推荐）。

无论哪种，本地模型必须 `local_files_only=true`、固定 revision，加载失败按 §6.3 降档/拦截处理；CPU 模式允许启动但需在档位卡片标注延迟显著更高。

### 7.4 解析缓存键

解析结果缓存键定义为：`(document_id, document_sha256, parse_config_hash)`，其中 `parse_config_hash` 覆盖解析模式、provider、provider 版本（MinerU 侧记录服务版本）。目标存储为解析变体表（同一文档可存本地与远程两份 `ParsedDocument`），分析任务开始时把快照命中的变体物化到现有 `document_blocks`；缓存未命中才调用解析器。实现阶段若工期受限，可先用单槽位＋哈希不一致重解析的简化实现，但必须保留“不一致不得复用旧结果”的语义断言，变体表作为紧随其后的优化。

## 8. 合成数据集规格

### 8.1 生成原则

1. **事实先行**：先用结构化事实库定义企业与材料事实（主体名称/信用代码、证书类型与有效期、业绩项目与合同日期/金额、人员证书、财务指标、技术参数），再渲染招标要求文本与材料 PDF。金标中的期望状态与生效规则结论由事实库按确定性规则推导，不由 LLM 输出反推。
2. **金标与解析器解耦**：证据金标保存为文档、物理页和原文引用（quote），不预设某个解析器的 block_id。评测命中按“候选 block 集合与金标引用的文本重叠/包含”映射，本地与 MinerU 两套 blocks 公平对照。
3. **同义与扰动受控生成**：同一事实可按模板家族生成多种表述（全称/简称、英文缩写、中文数字与阿拉伯数字、万元/元、日期格式变体），同家族样本必须同属一个 split，防止模板泄漏虚增分数。
4. **PDF 形态多样但可复现**：文本层 PDF 用程序化排版生成（含页眉页脚、水印噪声、表格）；扫描页用渲染图片再封装 PDF 并加可控噪声/倾斜。生成器记录种子、模板版本、渲染参数，保证可重生成与可审计。
5. **许可一次到位**：合成文档四目标外发全真并附生成器说明，使远程解析/Embedding/Reranker 在合成集上可测；报告仍标注非真实数据。

### 8.2 覆盖切片（每项至少有正例或难负例）

- 要求类别：资格、商务/财务、税社保/信用、认证资质、业绩、人员、技术参数、评分、提交类。
- 证据关系：支持、明确反驳（参数/日期/金额不达标）、过期、混合（同组既有支持又有冲突字段）、跨文档联合（同一主体多文档一致性）、无证据（材料池确无对应事实）。
- 载体形态：纯文本段落、表格主证据（列头与行值一同构成证据）、扫描页、标题与正文分离、页眉页脚模板噪声块。
- 扰动：OCR 形近错字（O/0、I/1、全半角）、同义改写、材料类型误标、错误企业/错误主体同名材料、已过期证书的同类难负例、数量与单位陷阱。

### 8.3 规模与切分（第一版目标）

- 6 个独立合成项目（货物、软件/服务、工程/集成各 2 个），每项目 1 份招标文件＋8–12 份企业材料，合计 100 条以上原子要求 query。
- 按项目＋模板家族分组切分：4 个项目开发集（允许调权重/阈值/instruction），2 个项目留出集（冻结配置后只跑一次验收）。同一事实模板的变体与同一文档的 OCR 变体不得跨集合。
- 约束：现有证据契约只允许同一物理页连续 block 引用，因此单条证据 span 必须落在同一物理页（可含同页多 block/表格头＋行）；跨文档联合证据由多个单页 span 组成组，`joint_support=true`。

### 8.4 数据产物

建议目录（实现阶段可微调，但须复用现有 retrieval schema）：

```text
evaluation/synthetic_e2e/
├── generator/            # 事实库、模板、渲染器、种子与版本记录
├── datasets/
│   └── synthetic_e2e_v1/
│       ├── manifest.json        # 项目/文档/SHA/许可/解析版本/生成器版本
│       ├── queries.jsonl        # 原子要求（只含生产可用字段）
│       ├── judgments.jsonl      # 证据组相关性/极性/联合关系（复用 retrieval schema）
│       ├── expected.jsonl       # 期望要求字段、材料事实、最终状态与规则结论
│       └── splits.json          # 项目级开发/留出切分
└── reports/              # 三档组件与端到端报告（只存汇总与 trace，不存文档全文）
```

冻结解析块与逐档 trace 写入被忽略的 `data/tmp/`，与现有 retrieval 评测惯例一致。

## 9. 评测方案（三阶段，结论分层）

### 9.1 阶段 A：解析保真（按解析模式）

同一批 synthetic PDF 分别用本地与远程解析：页数、GT 引用连续匹配率、连续 block 区间命中率、表格表头＋关键单元格保真抽样、warning 分布、扫描页路由正确率、耗时与远程费用计数。产出决定 `auto` 路由是否可信，不单独决定档位胜负。

### 9.2 阶段 B：检索组件（开发集调参，留出集验证）

在金标要求与冻结解析块上对照 BM25、Hybrid(本地)、Hybrid(远程) 及 reranker 开关的组件指标：Evidence Recall@6、decisive Recall@6、Success@6、Joint Complete@6、MRR、nDCG@6、无证据候选数/误召回率、引用回查率、候选池召回上限（@20 与 rerank 池 @12）、各通道贡献与过滤原因计数、延迟与远程 token 成本。

允许的调参范围：融合权重、向量单独准入阈值、reranker 池大小、reranker instruction。调参只用开发集；选定后写入档位配置并冻结，再在留出集跑同一套组件指标作为端到端前的健全性检查。

### 9.3 阶段 C：端到端三档验收（留出集，完整链路）

对每个留出项目分别以三档运行完整流程：上传产物（合成 PDF）→解析→要求提取→材料事实提取→检索→匹配→规则→风险/待办。LLM 与 prompt 按 §4.4 冻结；要求/材料提取按“文档 SHA＋解析配置哈希＋LLM 路由/参数＋prompt 版本”缓存复用（缓存命中单独计数，冷启动成本另行报告），匹配调用不跨档复用。

主指标（预登记，报告必须同时给出）：

- 最终状态准确率（按要求宏平均，并按状态与类别切片）；任何非 `matched` 结论的引用必须回查通过（目标 100%）。
- decisive Recall@6、Joint Complete@6、无证据 query 的误召回候选与假 `matched` 率。
- 要求提取的原子级命中与字段正确率、材料事实错误率（主体、证书有效期、日期、金额等关键字段单独计）。

次指标：每档总延迟、LLM/Embedding/Reranker 调用次数与 token、MinerU 文档数、缓存命中率、人工复核率、失败与降级次数。

判定口径：三档不评出唯一的“全球最优”，而是按隐私与预算约束分别验收——本地隐私档必须满足“零远程解析/检索调用（LLM 除外）”的硬约束；本地增强档与远程质量档在留出集上的质量差若不显著（按项目 bootstrap 配对差值报告置信区间），则默认推荐本地增强以省外发与 API 成本。所有端到端结论标注合成集边界。

### 9.4 报告与复现

每档每项目输出机器可读 JSON＋Markdown 摘要：数据版本与哈希、生成器版本、解析/模型/ prompt/参数快照、生效档位与降级记录、逐条要求的结果与金标对照、错误分类（解析丢失/提取错误/检索漏召回/重排降位/匹配误判/规则冲突）。错误分类目标是定位到层，而不是只报一个总分。

## 10. 实施任务拆分

| 编号 | 任务 | 交付物 | 验收要点 |
|---|---|---|---|
| T1 | 共享契约：流水线配置、快照、按目标许可、解析配置哈希 | schemas＋JSON Schema 导出＋契约测试 | 既有契约测试全绿；新字段 `extra=forbid` 不破旧 payload 校验路径 |
| T2 | 预设登记表与配置解析器（selected→effective） | 三预设常量、resolver、纯函数单测 | 冲突定位到文档×目标；自动降档矩阵全覆盖用例 |
| T3 | 许可闸门与上传 API 按目标化（含保守迁移） | policy、上传/详情 DTO、迁移脚本 | 未授权目标 transport 调用为 0；既有 true 不被迁移放大授权 |
| T4 | 项目配置存储与任务快照持久化 | DB 迁移、仓储、preview/创建分析 API | 中途改项目配置不影响已创建任务；快照哈希可复现 |
| T5 | 解析模式与解析缓存键 | `local_only/auto/forced_remote`、缓存命中/重解析 | 本地档扫描页不发远程；切档不复用异配置解析结果 |
| T6 | 检索器统一契约与引擎注入 | 适配层、工厂、诊断身份升级 | 三预设在同一引擎路径运行；引用回查与诊断字段不回归 |
| T7 | 本地 Qwen3-Reranker-0.6B 适配器 | 新 provider（官方模板、左填充、yes/no 概率）＋测试夹具 | 已知相关/不相关对排序正确；batch 填充不变性；与远程同 instruction |
| T8 | 提供方工厂与 Worker 按快照接线（含本地 ML 进程边界定版） | 工厂、路由表、本地 LLM 预留槽位 | 远程开关缺失时在预检拦截而非运行期静默失败；本地模型缺失按规则降档/拦截 |
| T9 | 前端项目设置（预设卡＋高级展开＋冲突弹窗＋生效徽标） | 项目设置区、启动冲突处理、结果页徽标 | 改模块即标自定义；降档原因可见；无密钥/URL 输入框 |
| T10 | 合成生成器与数据集 v1 | 事实库、渲染器、金标、validator | 金标引用连续回查通过；split 无模板泄漏；manifest 许可齐全 |
| T11 | 组件评测与端到端跑批、报告 | 阶段 A/B/C 报告、成本表、错误分类 | 三档同口径对照；缓存命中与冷启动成本分开报告；结论边界标注 |

建议顺序：T1→T2→T3→T4 为契约与存储骨架；T5/T6/T7/T8 为运行能力；T9 可与 T5–T8 并行联调；T10–T11 在接口冻结后执行全量跑批，开发集小批可随 T6/T7 先行。

## 11. 主要风险与待定实现项

1. **本地 ML 部署形态**：进程内依赖与独立 ML worker 的取舍影响镜像体积、GPU 共存与故障隔离，应在 T8 定版并记录延迟基线；CPU 兜底只保证可运行，不保证体验。
2. **远程模型漂移**：SiliconFlow 侧模型 revision 不可锁定，靠模型 ID＋维度断言＋执行日期留痕；若留出集验收期间维度或分数分布突变，报告须标记漂移并重跑。
3. **MinerU auto 路由阈值**：第一版只以无文本层为触发；复杂表格是否强制远程留待阶段 A 数据决定，写进开发集结论后再收紧路由规则。
4. **解析变体存储**：变体表能减少切档重解析成本，但增加 `document_blocks` 物化一致性复杂度；若工期受限先单槽位重解析，必须保留配置哈希断言。
5. **合成集偏差**：纯合成结论不等价于真实分布。生成器模板、噪声与词面多样性是本项目最大的效度风险，须靠切片覆盖（§8.2）与生成器版本审计控制；后续若有可合法使用的真实材料，再按 [REAL_EVAL_READINESS.md](../retrieval/REAL_EVAL_READINESS.md) 增加独立锚点集复核三档排序是否一致。
6. **LLM 单次方差**：远程 LLM 即使 temperature=0 也可能有服务端非确定性；端到端报告至少对一个留出项目做重复运行估计方差，主结论基于配对全量结果而非单条案例。

## 12. 总体验收门槛

- 同一合成项目可在三档间切换并完成重跑，结果页明确显示每次任务的生效档位与模型。
- 许可冲突在启动前拦截且零网络调用；选择自动降档后生效配置与降档原因可查，LLM 无许可无本地端点时仍被拦截。
- 本地隐私档在合成端到端中远程调用仅限 LLM（MinerU/Embedding/Reranker 调用计数为 0）。
- 三档端到端在留出集完成同口径报告：状态准确率、决定性召回、联合证据、无证据误召回、引用回查、人工复核率、延迟与成本齐全，错误可定位到层。
- 既有 P0/P2/P3 回归测试与契约测试保持通过；新路径不改变证据回查、跨项目隔离与规则否决语义。
