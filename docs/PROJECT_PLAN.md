# TenderMind 项目计划书

> **背景文档**：本文是项目立项阶段的产品背景计划书。当前阶段路线与执行重点以 [PRODUCTION_IMPROVEMENT_PLAN.md](PRODUCTION_IMPROVEMENT_PLAN.md) 为准；检索的现行规范与报告见 [retrieval/EVALUATION.md](retrieval/EVALUATION.md) 等文件，解析设计提案见 [parsing/OCR_ROUTING.md](parsing/OCR_ROUTING.md)，总入口见 [README.md](README.md)。

## AI-Powered Tender Intelligence & Bid Copilot
### 招投标智能分析与企业投标决策助手

**项目版本：** V1.0  
**项目类型：** AI × Business / Document Intelligence / Vertical AI Agent  
**项目周期：** 3–7 天  
**团队规模：** 4–5 人  
**项目阶段：** Hackathon MVP  
**核心技术：** OCR、PDF Parsing、LLM、RAG、Agent、Function Calling、Rule Engine、Cross-document Matching

---

# 第一章：项目概述

## 1.1 项目背景

在企业招投标业务中，投标团队需要阅读大量招标文件，并根据招标要求准备企业资质、认证证书、项目业绩、人员证明、技术方案等材料。

一份招标文件可能包含几十至几百页内容，关键要求往往分散在不同章节、表格和附件中。

传统人工处理方式存在以下问题：

1. 招标文件阅读和信息整理耗时。
2. 资格要求、商务要求、技术要求分散，容易遗漏。
3. 企业材料与招标要求之间缺乏自动关联。
4. 资质证书过期、企业信息不一致、业绩不满足条件等问题难以及时发现。
5. 缺失材料和待办事项依赖人工整理。
6. 审核结论缺少统一、可追溯的证据依据。

传统 PDF 问答工具虽然可以帮助用户阅读文档，但无法完整解决从招标要求提取到企业资质匹配、风险检测和投标任务管理的业务问题。

因此，本项目计划构建一套基于文档智能和 AI Agent 的招投标业务辅助系统。

## 1.2 产品定位

TenderMind 是一个面向企业投标团队的 AI 招投标智能分析与决策辅助平台。

用户上传招标文件和企业资料后，系统自动完成：

- 招标文件解析。
- 招标要求结构化提取。
- 企业资料解析与归档。
- 招标要求与企业材料智能匹配。
- 资格符合性审查。
- 缺失材料与风险识别。
- 原文证据定位。
- 投标任务清单生成。
- 审查报告导出。

产品不只是一个 PDF Chatbot，而是一个具备完整业务处理流程的 Document Intelligence Agent。

## 1.3 核心 Slogan

让每一条招标要求都有证据，让每一项投标任务都有依据。

## 1.4 目标用户

主要用户：

1. 中小企业投标部门。
2. 企业销售及商务团队。
3. 工程建设企业。
4. IT 软件和系统集成企业。
5. 政府采购服务商。
6. 专业招投标代理机构。

## 1.5 核心业务价值

| 业务问题 | TenderMind 解决方案 |
|---|---|
| 招标文件太长 | AI 自动解析并提取关键要求 |
| 招标要求分散 | 统一结构化管理 |
| 企业材料难匹配 | 跨文档智能关联 |
| 资质缺失或过期 | 自动风险识别 |
| 业绩要求复杂 | 自动检查时间、类型和证明材料 |
| 人工审核缺少依据 | 提供原文、页码和证据片段 |
| 投标任务整理困难 | 自动生成任务清单 |
| 审核结果难管理 | 可视化 Dashboard 和报告导出 |

---

# 第二章：产品核心功能

## 2.1 MVP 功能范围

MVP 必须实现以下八项核心功能：

1. 用户创建投标项目。
2. 上传招标文件和企业资料。
3. PDF / Word / 图片文档解析。
4. 招标要求自动提取。
5. 企业资料结构化提取。
6. 招标要求与企业证据智能匹配。
7. 风险识别和符合性矩阵生成。
8. 投标审查报告和任务清单导出。

所有功能围绕一个核心业务闭环：

**创建项目 → 上传文档 → 文档解析 → 要求提取 → 材料匹配 → 风险审查 → 任务生成 → 报告导出。**

## 2.2 功能模块一：项目管理

用户可以创建一个招投标分析项目。

项目字段：

- 项目名称。
- 采购单位。
- 项目编号。
- 招标文件。
- 项目描述。
- 创建时间。
- 分析状态。

功能要求：

1. 创建项目。
2. 编辑项目信息。
3. 查看项目列表。
4. 查看项目分析结果。
5. 删除项目。
6. 查看项目处理进度。

项目状态：

- draft
- uploading
- parsing
- extracting
- matching
- reviewing
- completed
- failed

## 2.3 功能模块二：多模态文档解析

支持以下文件类型：

- PDF。
- DOCX。
- PNG。
- JPG / JPEG。
- XLSX（可作为辅助材料）。

文档分类：

- tender_document：招标文件。
- business_license：营业执照。
- qualification_certificate：资质证书。
- certification：体系认证证书。
- project_experience：项目业绩材料。
- personnel_certificate：人员资质材料。
- financial_document：财务材料。
- technical_document：技术材料。
- other：其他。

解析内容：

1. 文本内容。
2. 页面编号。
3. 文档标题。
4. 章节层级。
5. 表格内容。
6. 图片及 OCR 文本。
7. 关键实体。
8. 文档分类。

技术要求：

- PDF 优先使用 PyMuPDF。
- 对扫描件调用 OCR。
- 对复杂版面使用 Docling 或同类解析工具。
- 对表格尽量保留行列关系。
- 每个文本块必须保留 document_id、page_number、chunk_id。
- 不允许只保存纯文本而丢失原始页码。

建议解析输出：

```json
{
  "document_id": "doc_001",
  "file_name": "tender.pdf",
  "document_type": "tender_document",
  "pages": [
    {
      "page_number": 12,
      "text": "供应商资格要求...",
      "tables": [],
      "metadata": {}
    }
  ]
}
```

## 2.4 功能模块三：招标要求智能提取

从招标文件中提取原子化要求。

要求分为：

### A. 资格要求 Qualification

- 独立法人资格。
- 注册资本要求。
- 企业经营范围。
- 资质证书。
- 认证证书。
- 信用要求。
- 行业许可。
- 其他资格条件。

### B. 商务要求 Business

- 项目业绩。
- 合同履约经验。
- 财务要求。
- 付款条件。
- 服务期限。
- 服务地点。
- 商务响应要求。

### C. 技术要求 Technical

- 技术参数。
- 系统性能。
- 安全要求。
- 产品认证。
- 人员配置。
- 技术方案。
- 服务响应要求。

### D. 评分标准 Scoring

- 技术评分项。
- 商务评分项。
- 价格评分项。
- 资质加分项。
- 项目业绩评分。
- 人员配置评分。

### E. 材料提交要求 Submission

- 营业执照。
- 资质证书。
- 认证材料。
- 项目案例。
- 财务报告。
- 人员证明。
- 授权文件。
- 其他附件。

每一条要求都必须保存：

- requirement_id。
- requirement_name。
- category。
- description。
- mandatory。
- condition。
- source_document_id。
- source_page。
- source_text。
- confidence。
- related_material_types。

要求抽取结果必须结构化为 JSON。

示例：

```json
{
  "requirement_id": "R001",
  "category": "qualification",
  "name": "ISO9001认证要求",
  "description": "投标人须具有有效的ISO9001质量管理体系认证",
  "mandatory": true,
  "condition": {
    "certificate_type": "ISO9001",
    "validity_required": true
  },
  "source": {
    "document_id": "doc_001",
    "page_number": 13,
    "text": "投标人须具有有效的ISO9001质量管理体系认证"
  },
  "confidence": 0.96
}
```

要求：

- 不得凭空增加招标要求。
- 不得将建议性评分条件误判为强制资格条件。
- 保留原文引用。
- 无法判断时标记为待人工确认。
- 对相同要求进行去重。
- 保留要求之间的关联关系。

## 2.5 功能模块四：企业材料知识库

用户可以上传企业已有材料，系统建立项目级企业资料库。

支持：

- 营业执照。
- ISO 认证。
- 企业资质。
- 项目业绩。
- 人员证书。
- 财务材料。
- 技术方案。
- 企业介绍。

每份材料需要提取：

- 企业名称。
- 证书编号。
- 资质类型。
- 有效期。
- 发证机构。
- 项目名称。
- 合同金额。
- 项目时间。
- 项目内容。
- 人员姓名。
- 相关资质。

建立两种检索能力：

1. 结构化字段查询。
2. RAG 语义检索。

建议采用 PostgreSQL + pgvector。

企业资料应支持多个文件关联同一个业务实体。

例如：

企业 A → ISO9001 证书 → 证书编号 → 有效期。

## 2.6 功能模块五：跨文档智能匹配

这是 TenderMind 的核心模块。

系统将招标要求与企业材料进行关联。

匹配流程：

1. 获取招标要求。
2. 根据要求类型确定需要的材料类型。
3. 查询企业结构化资料。
4. 通过向量检索召回相关材料。
5. 使用 LLM 对材料进行语义匹配。
6. 使用规则引擎验证关键条件。
7. 生成匹配结果。
8. 保存证据引用。

匹配状态：

- matched：已找到匹配材料。
- missing：未找到材料。
- partially_matched：部分满足。
- mismatch：存在明确不一致。
- expired：材料已过期。
- pending_review：需要人工核验。

注意：

missing 仅表示当前上传材料中未找到证据，不等于企业实际不具备该资格。

系统必须区分：

- 企业确实不满足。
- 企业未上传证明材料。
- 证据不完整。
- 证据存在冲突。
- 证据需要人工核验。

## 2.7 功能模块六：规则引擎与风险识别

建立独立的规则引擎，不允许完全依赖 LLM 判断。

主要检查：

1. 证书是否过期。
2. 企业名称是否一致。
3. 证书类型是否匹配。
4. 项目业绩是否满足时间要求。
5. 合同金额是否满足条件。
6. 人员资质是否符合要求。
7. 是否缺少强制性证明材料。
8. 招标要求与企业材料是否存在明显冲突。

风险等级：

- critical：严重问题。
- high：高风险。
- medium：中风险。
- low：低风险。
- info：信息提示。

风险记录：

```json
{
  "risk_id": "RISK001",
  "requirement_id": "R002",
  "risk_type": "expired_certificate",
  "severity": "high",
  "description": "认证证书已超过有效期",
  "evidence": [
    {
      "document_id": "doc_002",
      "page_number": 2,
      "text": "有效期至2025年12月31日"
    }
  ],
  "suggestion": "请核验是否存在更新后的认证证书",
  "requires_human_review": true
}
```

风险等级由规则引擎和业务策略确定，LLM 只负责辅助理解与解释。

## 2.8 功能模块七：Evidence Trace 证据追溯

这是项目最重要的差异化功能之一。

每个匹配结果、风险结论都必须可以查看原始证据。

证据内容：

- 原始文件名称。
- 原始页码。
- 原文片段。
- 提取字段。
- 对应招标要求。
- 匹配原因。
- 规则检查结果。

前端必须支持点击证据后查看原文或 PDF 对应页面。

不允许只输出没有来源的 AI 结论。

## 2.9 功能模块八：Agent 工作流

建立一个受控的招投标分析 Agent。

Agent 工作流程：

```text
Start
  |
  v
检查项目文件
  |
  v
调用文档解析工具
  |
  v
提取招标要求
  |
  v
提取企业资料
  |
  v
检索企业证据
  |
  v
跨文档匹配
  |
  v
规则引擎检查
  |
  v
生成风险和缺失清单
  |
  v
生成投标任务
  |
  v
输出审查报告
  |
  v
End
```

Agent 工具定义：

### Tool 1: parse_document

输入：document_id。

输出：文档解析结果。

### Tool 2: extract_requirements

输入：招标文件解析内容。

输出：结构化招标要求。

### Tool 3: extract_company_profile

输入：企业材料。

输出：企业资质及业务信息。

### Tool 4: retrieve_evidence

输入：requirement_id、query、material_type。

输出：相关企业证据。

### Tool 5: match_requirement

输入：招标要求和候选证据。

输出：匹配状态、理由和证据引用。

### Tool 6: validate_rule

输入：要求、企业资料和业务规则。

输出：规则验证结果。

### Tool 7: generate_tasks

输入：风险和缺失材料列表。

输出：投标待办任务。

### Tool 8: generate_report

输入：完整分析结果。

输出：结构化报告。

Agent 必须支持工具调用日志和任务执行状态。

禁止 Agent 在没有证据的情况下自动编造企业资质、认证编号、项目业绩和合同金额。

---

# 第三章：差异化技术创新

## 3.1 Evidence-based Document Intelligence

项目的核心技术理念：

从非结构化文档中提取业务事实，通过证据关联和规则验证，生成可追溯的业务结论。

传统文档 AI：

文档 → OCR → LLM → 回答。

TenderMind：

文档 → 多模态解析 → 结构化要求 → 企业证据检索 → 跨文档匹配 → 规则验证 → 业务决策辅助。

## 3.2 Evidence Graph

建立要求与证据之间的关联关系。

核心关系：

- Requirement → Evidence。
- Requirement → Rule。
- Evidence → Document。
- Evidence → Extracted Entity。
- Risk → Requirement。
- Task → Risk。

MVP 不要求引入专门图数据库，使用 PostgreSQL 关系表即可。

## 3.3 Confidence-aware Review

根据证据完整性、字段提取质量、匹配结果和规则校验情况确定处理策略。

高可信度：展示自动匹配结果。

中可信度：要求人工确认。

低可信度：标记待复核。

注意：不得将 LLM 自报的置信度直接视为真实概率。

## 3.4 Decision Trace

每个结论保留：

- 输入要求。
- 检索证据。
- 原文来源。
- 模型匹配理由。
- 规则检查结果。
- 最终状态。
- 人工审核记录。

---

# 第四章：技术架构

## 4.1 推荐技术栈

### Frontend

- Next.js。
- React。
- TypeScript。
- Tailwind CSS。
- shadcn/ui。
- Lucide Icons。
- PDF.js。

### Backend

- Python。
- FastAPI。
- Pydantic。
- SQLAlchemy。
- Alembic。

### Document Processing

- PyMuPDF。
- Docling。
- OCR 服务或本地 OCR 引擎。
- python-docx。
- openpyxl。

### AI

- 支持结构化输出的 LLM API。
- Embedding API。
- Function Calling。
- RAG。

### Agent

优先使用简单的工具调用工作流。

如果团队已有 LangGraph 经验，可以采用 LangGraph。

否则优先使用 Python 状态机 + Function Calling，避免为了框架增加复杂度。

### Database

- PostgreSQL。
- pgvector。

### Storage

- 本地文件存储用于开发和 Demo。
- 生产环境可替换为 S3 兼容对象存储。

### Deployment

- Docker。
- Docker Compose。
- 环境变量配置。

## 4.2 系统架构

```text
                    User
                     |
                     v
             Next.js Frontend
                     |
                     v
                FastAPI
                     |
        +------------+------------+
        |            |            |
        v            v            v
  Project API   Document API   Analysis API
        |            |            |
        |            v            |
        |      Document Parser    |
        |            |            |
        |            v            |
        |      OCR / Layout       |
        |            |            |
        +------------+------------+
                     |
                     v
              AI Processing
                     |
          +----------+----------+
          |          |          |
          v          v          v
       LLM         RAG       Rule Engine
          |          |          |
          +----------+----------+
                     |
                     v
                 Agent
                     |
                     v
             Evidence Matching
                     |
                     v
             Analysis Results
                     |
             +-------+-------+
             |               |
             v               v
         Dashboard       Report Export
```

## 4.3 关键工程原则

1. 文档解析、AI 分析、业务规则和前端展示必须分层。
2. 不能把所有逻辑塞进一个 Agent Prompt。
3. 所有 LLM 输出都必须经过 Pydantic Schema 校验。
4. 文档处理任务必须有状态管理。
5. 所有分析结果必须关联项目和原始文件。
6. 页面刷新后可以恢复分析结果。
7. 长耗时任务不能阻塞 HTTP 请求。
8. 对 LLM 调用设置超时、重试和错误处理。
9. 记录 Token 使用量和 API 调用成本。
10. 不允许将 API Key 硬编码在代码中。

---

# 第五章：数据库设计

建议使用 PostgreSQL。

## 5.1 projects

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | 项目 ID |
| name | VARCHAR | 项目名称 |
| project_code | VARCHAR | 项目编号 |
| purchaser | VARCHAR | 采购单位 |
| description | TEXT | 项目描述 |
| status | VARCHAR | 项目状态 |
| created_at | TIMESTAMP | 创建时间 |
| updated_at | TIMESTAMP | 更新时间 |

## 5.2 documents

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | 文档 ID |
| project_id | UUID | 所属项目 |
| filename | VARCHAR | 文件名 |
| file_type | VARCHAR | 文件类型 |
| document_category | VARCHAR | 文档分类 |
| storage_path | TEXT | 文件路径 |
| processing_status | VARCHAR | 解析状态 |
| page_count | INTEGER | 页数 |
| created_at | TIMESTAMP | 创建时间 |

## 5.3 document_chunks

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Chunk ID |
| document_id | UUID | 所属文档 |
| page_number | INTEGER | 页码 |
| content | TEXT | 文本内容 |
| embedding | VECTOR | 向量 |
| metadata | JSONB | 元数据 |

## 5.4 requirements

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | 要求 ID |
| project_id | UUID | 项目 ID |
| category | VARCHAR | 要求类别 |
| name | VARCHAR | 要求名称 |
| description | TEXT | 要求描述 |
| mandatory | BOOLEAN | 是否强制 |
| condition | JSONB | 判断条件 |
| source_document_id | UUID | 来源文件 |
| source_page | INTEGER | 来源页码 |
| source_text | TEXT | 原文 |
| confidence | FLOAT | 提取可信度 |

## 5.5 company_entities

保存企业和证书等结构化实体。

主要字段：

- id。
- project_id。
- entity_type。
- entity_name。
- attributes。
- source_document_id。
- source_page。

## 5.6 evidence

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | 证据 ID |
| project_id | UUID | 项目 ID |
| document_id | UUID | 来源文档 |
| requirement_id | UUID | 关联要求 |
| evidence_text | TEXT | 原文证据 |
| extracted_data | JSONB | 提取信息 |
| page_number | INTEGER | 页码 |
| relevance_score | FLOAT | 检索相关性 |

## 5.7 matches

主要字段：

- id。
- requirement_id。
- status。
- evidence_ids。
- matching_reason。
- confidence。
- rule_result。
- requires_human_review。
- created_at。

## 5.8 risks

主要字段：

- id。
- project_id。
- requirement_id。
- risk_type。
- severity。
- description。
- evidence_ids。
- suggestion。
- status。

## 5.9 tasks

主要字段：

- id。
- project_id。
- requirement_id。
- risk_id。
- title。
- description。
- priority。
- status。
- due_date。
- created_at。

## 5.10 agent_runs

主要字段：

- id。
- project_id。
- status。
- current_step。
- execution_log。
- token_usage。
- error_message。
- started_at。
- completed_at。

所有核心表必须具备主键、外键和必要索引。

---

# 第六章：API 设计

统一 API 前缀：

`/api/v1`

## 6.1 项目管理

POST `/projects`

创建项目。

GET `/projects`

获取项目列表。

GET `/projects/{project_id}`

获取项目详情。

DELETE `/projects/{project_id}`

删除项目。

## 6.2 文档管理

POST `/projects/{project_id}/documents`

上传文件。

GET `/projects/{project_id}/documents`

获取文件列表。

GET `/documents/{document_id}`

获取文档详情。

GET `/documents/{document_id}/pages/{page_number}`

获取页面解析内容。

DELETE `/documents/{document_id}`

删除文件。

## 6.3 分析任务

POST `/projects/{project_id}/analysis`

启动分析任务。

GET `/projects/{project_id}/analysis/status`

获取分析进度。

GET `/projects/{project_id}/requirements`

获取招标要求。

GET `/projects/{project_id}/matches`

获取匹配结果。

GET `/projects/{project_id}/risks`

获取风险列表。

GET `/projects/{project_id}/tasks`

获取投标任务。

## 6.4 证据查看

GET `/evidence/{evidence_id}`

获取证据详情。

必须返回：

- 原文内容。
- 文档名称。
- 页码。
- 关联要求。
- 关联匹配结果。

## 6.5 人工审核

POST `/matches/{match_id}/review`

人工确认匹配结果。

POST `/risks/{risk_id}/review`

人工确认风险。

## 6.6 报告导出

GET `/projects/{project_id}/report`

获取报告数据。

POST `/projects/{project_id}/report/export`

导出 PDF 报告。

---

# 第七章：前端页面设计

产品整体视觉风格：

- 深色科技风。
- 黑色或深灰背景。
- 紫色作为主强调色。
- 清晰的数据卡片。
- 高密度但易读的信息布局。
- 使用适量动效体现 AI 分析过程。

产品不应做成传统后台管理系统，而应该具有现代 AI SaaS 产品的体验。

## 7.1 首页 Dashboard

展示：

- 项目总数。
- 已完成分析项目。
- 待审核事项。
- 高风险事项。
- 最近分析项目。
- 新建项目入口。

## 7.2 项目创建页面

字段：

- 项目名称。
- 采购单位。
- 项目编号。
- 项目描述。

创建完成进入项目工作台。

## 7.3 文档上传页面

采用拖拽式文件上传。

分成两个区域：

A. 招标文件。

B. 企业材料。

支持批量上传。

显示：

- 文件名称。
- 文件类型。
- 上传进度。
- 解析状态。
- 页数。
- 解析错误信息。

## 7.4 AI 分析工作台

展示 Agent 当前执行步骤：

1. 正在解析招标文件。
2. 正在提取招标要求。
3. 正在解析企业材料。
4. 正在搜索匹配证据。
5. 正在执行规则检查。
6. 正在生成分析报告。

必须使用后端真实任务状态，不允许用纯前端假进度冒充真实执行。

## 7.5 符合性矩阵页面

这是最核心的产品页面。

显示：

| 招标要求 | 企业材料 | 匹配状态 | 风险 |
|---|---|---|---|
| 独立法人资格 | 营业执照 | 已匹配 | 低 |
| ISO9001认证 | 认证证书 | 待核验 | 中 |
| 类似项目业绩 | 项目合同 | 已匹配 | 低 |
| 注册资本要求 | 营业执照 | 不符合 | 高 |
| 人员资质 | 暂无材料 | 缺失 | 高 |

以上为界面示例数据。

支持：

- 按要求类型筛选。
- 按风险等级筛选。
- 按匹配状态筛选。
- 点击查看原始证据。
- 人工修改审核状态。

## 7.6 证据详情抽屉

点击匹配结果后展示：

- 招标要求原文。
- 企业材料原文。
- 来源文件。
- 原始页码。
- 提取字段。
- AI 匹配解释。
- 规则验证结果。
- 人工审核按钮。

## 7.7 风险中心

展示：

- 高风险数量。
- 中风险数量。
- 缺失材料。
- 过期证书。
- 信息冲突。
- 待人工复核。

## 7.8 投标任务中心

自动生成：

- 补充营业执照材料。
- 核验认证证书有效期。
- 补充类似项目证明。
- 确认人员资质。
- 完善技术响应材料。

任务可以标记：

- todo。
- in_progress。
- completed。

## 7.9 报告中心

支持生成投标初步审查报告：

1. 项目概览。
2. 招标要求摘要。
3. 资格符合性分析。
4. 技术及商务要求分析。
5. 材料匹配情况。
6. 风险清单。
7. 缺失材料清单。
8. 后续任务建议。
9. 证据索引。

报告必须注明 AI 辅助分析结果，需要人工复核。

---

# 第八章：Prompt Engineering 设计

所有 Prompt 必须独立存放，不要散落在业务代码中。

建议目录：

`backend/prompts/`

## 8.1 招标要求抽取 Prompt

角色：

你是一名专业的招投标文件分析助手。

任务：

从招标文件中提取所有与投标相关的要求。

要求：

1. 区分资格、商务、技术、评分和材料提交要求。
2. 将复合要求拆分为独立原子要求。
3. 保留原始文本。
4. 提取页码。
5. 判断是否强制。
6. 不允许自行增加招标文件中不存在的要求。
7. 无法确定时标记为待人工确认。

输出必须符合预定义 JSON Schema。

## 8.2 企业材料提取 Prompt

角色：

你是一名企业资质材料解析助手。

任务：

提取企业资料中的结构化业务信息。

重点：

- 企业名称。
- 证书类型。
- 证书编号。
- 有效期。
- 发证机构。
- 项目名称。
- 项目时间。
- 合同金额。
- 项目范围。
- 人员信息。

所有字段必须保留原文证据。

无法确认的字段输出 null。

## 8.3 证据匹配 Prompt

角色：

你是一名企业投标资格匹配助手。

输入：

1. 招标要求。
2. 企业候选材料。
3. 结构化企业信息。

任务：

判断企业材料是否能够证明招标要求。

判断规则：

- 有直接且充分的证据：matched。
- 有部分证据但不完整：partially_matched。
- 没有找到材料：missing。
- 证据与要求明确冲突：mismatch。
- 证据有效期不符合要求：expired。
- 无法确定：pending_review。

注意：

不能把没有找到证据直接判定为企业不具备资格。

不能编造证书、项目案例或证明材料。

输出：

- status。
- reasoning。
- evidence_ids。
- missing_information。
- requires_human_review。

## 8.4 风险分析 Prompt

角色：

你是一名企业招投标风险辅助分析助手。

任务：

根据招标要求、企业证据和规则检查结果，识别潜在风险。

要求：

1. 只依据输入材料判断。
2. 引用原文证据。
3. 区分明确问题与待核验问题。
4. 提供可执行建议。
5. 不生成无法证明的事实。

---

# 第九章：开发计划和团队分工

## 9.1 团队分工

### 成员 A：文档智能工程师

负责：

- PDF 解析。
- OCR。
- 表格解析。
- 文档分类。
- 文档 Chunk。
- 页码定位。

交付物：Document Parser。

### 成员 B：AI / Agent 工程师

负责：

- 招标要求抽取。
- 企业材料抽取。
- RAG。
- 跨文档匹配。
- 规则引擎。
- Agent Workflow。

交付物：AI Analysis Engine。

### 成员 C：后端工程师

负责：

- FastAPI。
- PostgreSQL。
- 文件存储。
- 数据库模型。
- API。
- 任务状态管理。

交付物：Backend API。

### 成员 D：前端工程师

负责：

- Next.js。
- Dashboard。
- 文件上传。
- 符合性矩阵。
- 证据详情。
- 风险中心。
- 报告展示。

交付物：Frontend Application。

### 成员 E：产品与质量负责人

负责：

- 真实业务场景。
- 测试数据准备。
- Ground Truth 标注。
- 测试用例。
- 产品流程。
- UI 验收。
- PPT 和 Demo。

交付物：Test Dataset、Demo Script、Presentation。

## 9.2 七天开发排期

### Day 1：工程搭建

- 确定业务场景。
- 建立前后端项目。
- 建立数据库。
- 完成文件上传。
- 完成基础 PDF 解析。

验收：文件上传成功，能够提取文本和页码。

### Day 2：文档智能

- 招标要求抽取。
- 企业材料提取。
- 表格识别。
- 结构化输出。
- 数据持久化。

验收：能够生成结构化招标要求和企业资料。

### Day 3：RAG 和匹配

- 企业资料向量化。
- 检索模块。
- 证据召回。
- 语义匹配。
- 匹配状态分类。

验收：能够实现招标要求与企业资料匹配。

### Day 4：Agent 和规则引擎

- Agent 工作流。
- 工具调用。
- 规则验证。
- 风险识别。
- 任务生成。

验收：能够完整跑通分析业务流程。

### Day 5：前端页面

- Dashboard。
- 文件上传。
- AI 分析进度。
- 符合性矩阵。
- 证据查看。
- 风险中心。

验收：前后端完成联调。

### Day 6：测试与优化

- 解析准确性测试。
- 匹配结果测试。
- 证据定位测试。
- 异常情况处理。
- 报告导出。

验收：核心流程可以稳定运行。

### Day 7：比赛准备

- 完整 Demo 演练。
- PPT。
- 演示视频。
- 项目部署。
- 备用数据准备。
- 现场问题准备。

验收：能够独立完成一次完整项目演示。

---

# 第十章：测试数据和评测

## 10.1 数据来源

优先使用公开真实招标文件：

1. 中国政府采购网：https://www.ccgp.gov.cn/
2. 全国公共资源交易平台：https://www.ggzy.gov.cn/
3. 中国招标投标公共服务平台：https://www.cebpubservice.com/
4. 世界银行采购文件：https://www.worldbank.org/ext/en/what-we-do/project-procurement/framework
5. 欧盟 TED：https://ted.europa.eu/

企业材料来源：

1. 国家企业信用信息公示系统：https://www.gsxt.gov.cn/
2. 全国认证认可信息公共服务平台：https://cx.cnca.cn/

注意：

真实公开招标文件与合成企业材料应明确区分。合成数据只用于模拟投标材料和测试正反例，不能冒充真实企业证明。

## 10.2 第一版数据集

准备：

- 3 份真实招标文件。
- 10–15 份企业材料。
- 30–50 条人工标注要求。
- 至少 5 个缺失材料案例。
- 至少 5 个证据不匹配案例。
- 至少 3 个过期证书案例。
- 至少 3 个跨文档信息冲突案例。

## 10.3 评测指标

| 指标 | 说明 |
|---|---|
| Requirement Recall | 招标要求提取召回率 |
| Extraction Accuracy | 字段提取准确率 |
| Classification Accuracy | 要求分类准确率 |
| Evidence Recall | 证据召回率 |
| Matching Accuracy | 匹配判断准确率 |
| Citation Accuracy | 原文和页码准确率 |
| Risk Detection Recall | 风险识别召回率 |
| Hallucination Rate | 无依据结论比例 |

必须使用人工标注的 Ground Truth 进行评估。

不要在没有实际测试的情况下编造准确率和效率提升数字。

---

# 第十一章：MVP 验收标准

最终 MVP 必须满足：

1. 可以创建一个招投标分析项目。
2. 可以上传一份招标文件。
3. 可以上传多份企业材料。
4. 可以提取招标文件的结构化要求。
5. 可以识别企业材料中的核心信息。
6. 可以将招标要求与企业证据进行关联。
7. 可以区分符合、部分符合、缺失、不匹配、过期和待核验。
8. 每条结论可以追溯到原始文档及页码。
9. 可以生成风险列表。
10. 可以生成投标待办事项。
11. 可以导出初步审查报告。
12. 页面刷新后仍然可以查看已经生成的结果。

核心验收案例：

输入：

- 一份真实招标文件。
- 一份营业执照。
- 一份认证证书。
- 一份项目业绩证明。
- 一份缺失或不符合要求的材料。

预期：

系统能够自动提取招标要求，匹配企业材料，发现至少一个测试中预先设置的缺失或不匹配情况，并展示证据和建议。

---

# 第十二章：非 MVP 功能

以下功能不纳入第一版开发：

1. 自动生成完整投标书。
2. 自动提交政府采购平台。
3. 自动抓取所有招标网站。
4. 多租户企业 SaaS。
5. 复杂权限系统。
6. 企业级 SSO。
7. 大规模知识图谱。
8. 多 Agent 自主协商。
9. 复杂工作流可视化编排。
10. 真实法律或招标资格的自动最终裁定。

以上功能作为后续产品迭代方向。

---

# 第十三章：后续商业化方向

## 13.1 产品收费模式

可探索：

- 按项目收费。
- 按文档处理量收费。
- 企业年度订阅。
- 企业私有化部署。
- 专业投标服务机构定制版。

## 13.2 后续功能规划

V2：

- 投标响应文件辅助生成。
- 技术评分分析。
- 投标竞争力分析。
- 多项目管理。
- 企业资料自动更新。

V3：

- 企业级知识库。
- 多人协同审核。
- 招标项目智能推荐。
- 投标任务自动流转。
- ERP / CRM 系统集成。

## 13.3 产品长期愿景

从招标文件智能阅读工具，升级为企业投标决策和投标工作流平台。

---

# 第十四章：开发 Agent 执行指令

以下内容是交给 AI 编程 Agent 的直接执行要求。

## 14.1 你的角色

你是一名资深全栈工程师、AI 应用架构师和产品工程师。

你需要根据本项目计划书，负责设计、实现、测试和交付 TenderMind MVP。

不要只输出方案或代码片段，要实际创建项目文件、实现模块、运行测试并持续修复问题。

## 14.2 开发原则

1. 优先实现端到端可运行的业务闭环。
2. 不要过度设计。
3. 不要为了展示技术而增加无用模块。
4. 先实现核心业务，再完善 UI。
5. 优先使用稳定、成熟的技术。
6. 所有 AI 输出必须结构化。
7. 所有业务结论必须有证据。
8. 关键结论必须支持人工复核。
9. 所有关键操作必须有错误处理。
10. 所有 API 必须有清晰的输入输出 Schema。

## 14.3 开发执行顺序

请严格按照以下顺序推进：

**Phase 1：项目初始化**

- 检查当前工作目录。
- 创建前后端项目。
- 配置环境变量。
- 配置数据库。
- 创建基础目录结构。
- 创建 README。

**Phase 2：基础业务系统**

- 创建项目管理模块。
- 创建文件上传模块。
- 创建文档管理模块。
- 实现 PDF 文本提取。
- 保存解析结果。

**Phase 3：AI 文档理解**

- 实现招标要求提取。
- 实现企业材料提取。
- 定义 JSON Schema。
- 实现 RAG 检索。
- 实现证据关联。

**Phase 4：智能分析**

- 实现要求与材料匹配。
- 实现规则引擎。
- 实现风险检测。
- 实现 Agent Workflow。
- 实现任务生成。

**Phase 5：前端**

- 实现 Dashboard。
- 实现文档上传。
- 实现分析进度。
- 实现符合性矩阵。
- 实现证据详情。
- 实现风险中心。
- 实现报告页面。

**Phase 6：测试和交付**

- 运行单元测试。
- 运行接口测试。
- 运行端到端测试。
- 检查核心流程。
- 修复问题。
- 编写部署说明。

## 14.4 建议项目目录

```text
tendermind/
├── frontend/
│   ├── app/
│   │   ├── dashboard/
│   │   ├── projects/
│   │   ├── analysis/
│   │   ├── risks/
│   │   └── tasks/
│   ├── components/
│   │   ├── dashboard/
│   │   ├── documents/
│   │   ├── requirements/
│   │   ├── evidence/
│   │   └── risks/
│   ├── lib/
│   └── types/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── document_parser/
│   │   ├── ai_engine/
│   │   ├── rag/
│   │   ├── agent/
│   │   ├── rule_engine/
│   │   └── database/
│   ├── prompts/
│   └── tests/
│
├── data/
│   ├── uploads/
│   ├── demo/
│   └── benchmark/
│
├── docs/
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── API.md
│   └── DATABASE.md
│
├── docker-compose.yml
├── .env.example
└── README.md
```

## 14.5 交付要求

最终必须交付：

1. 完整源代码。
2. 可运行的前端。
3. 可运行的后端。
4. 数据库初始化脚本和迁移。
5. `.env.example`。
6. README。
7. API 文档。
8. 核心测试用例。
9. Demo 测试数据。
10. 项目启动命令。

开发过程中，每完成一个 Phase，先检查该阶段是否可运行，再继续下一个阶段。

遇到无法访问的外部 API 时，不允许伪造真实响应。可以实现明确标记的 Mock Provider，用于本地开发和演示。

如果缺少 LLM API Key，使用 Mock Provider 完成流程测试，并保留真实 API 接口。

如果发现技术选型存在实际兼容问题，可以在不改变核心产品目标的情况下进行调整，但必须记录调整原因。

**最终目标：在 3–7 天内交付一个真正可以运行、可以上传真实招标文件、可以分析企业材料、可以展示跨文档证据匹配和风险检测的 TenderMind MVP。**
