/* TenderMind P0 证据盲标台 — no-build vanilla JS frontend */
(() => {
  "use strict";

  const GRADE_META = {
    0: {
      label: "0 · 不相关",
      short: "不相关",
      desc: "没有实质关系，或只是字面碰巧相同",
    },
    1: {
      label: "1 · 仅背景",
      short: "背景",
      desc: "主题相关，但没给出能支持判断的事实",
    },
    2: {
      label: "2 · 辅助证据",
      short: "辅助",
      desc: "有用但不完整，通常要和其他材料一起看",
    },
    3: {
      label: "3 · 关键证据",
      short: "关键",
      desc: "直接能支撑判断：满足、过期、冲突或明确不满足",
    },
  };

  const POLARITY_META = {
    supports: { label: "支持符合", desc: "这份材料支持“满足/符合”" },
    contradicts: { label: "指向不符合", desc: "过期、冲突、数值不够等" },
    mixed: { label: "两边都有", desc: "同一材料里同时有支持和冲突" },
    unknown: { label: "方向不确定", desc: "有证据但还不能判断方向" },
  };

  const RELATION_META = {
    none: "独立证据（默认，通常选这个）",
    joint_support: "多份材料联合才成立",
    same_entity_check: "检查是否同一主体",
    cross_document_conflict: "不同材料之间互相矛盾",
    corroboration: "多份材料互相印证",
    temporal_update: "新材料更新旧材料",
  };

  const NEGATIVE_REASON_META = {
    wrong_entity: "主体不对（不是同一家公司/人）",
    wrong_scope: "范围不对（项目类型/适用范围不符）",
    expired: "已过期或不在有效期内",
    wrong_time_period: "时间或报告期不对",
    wrong_value_or_unit: "数值或单位不符合",
    wrong_certificate_scope: "证书类型或范围不覆盖",
    similar_project: "相似但不是要求的那种业绩",
    template_only: "只是模板/格式文字，没有实际内容",
    keyword_overlap_only: "只是字面重复了关键词",
    other: "其他（请在备注里写清楚）",
  };

  const CATEGORY_LABEL = {
    qualification: "资格",
    business: "商务",
    technical: "技术",
    scoring: "评分",
    submission: "提交",
  };

  const MATERIAL_TYPE_LABEL = {
    business_license: "营业执照",
    certification: "认证证书",
    qualification_certificate: "资质证书",
    project_experience: "业绩证明",
    personnel_certificate: "人员证书",
    financial_document: "财务/审计",
    technical_document: "技术响应",
    credit_record: "信用记录",
    tax_social_security: "纳税/社保",
    other: "其他材料",
  };

  const POOL_STATUS_LABEL = {
    pending_review: "待人工复核",
    has_positive_evidence: "存在有效证据",
    no_relevant_evidence_in_pool: "材料池中无有效证据",
  };

  const ROLE_SHORT = {
    annotator_a: "A",
    annotator_b: "B",
    adjudicated: "终",
  };

  function emptyEditor() {
    return {
      grade: null,
      decision_polarity: "unknown",
      relation_type: "none",
      joint_support: false,
      spans: [],
      negative_reason: null,
      annotation_note: "",
      evidence_group_id: "",
    };
  }

  const state = {
    token: "",
    session: null,
    role: null,
    mode: "annotator",
    dataset: null,
    queries: [],
    queryIndex: {},
    docs: {},
    judgments: [],
    poolReviews: [],
    reviewWorkspace: null,
    progress: null,
    currentQueryId: null,
    currentDocId: null,
    filter: "all",
    editor: emptyEditor(),
    editingGroupId: null,
    showNewForm: false,
    selectedBlocks: [],
    dirty: false,
    poolNote: "",
    poolChecked: false,
    guideOpen: window.innerWidth >= 1360,
  };

  const $ = (selector) => document.querySelector(selector);

  function esc(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function extractToken(raw) {
    const text = String(raw || "").trim();
    const match = text.match(/[?&]token=([^&#\s]+)/);
    return match ? decodeURIComponent(match[1]) : text;
  }

  function loginVisible() {
    const view = $("#loginView");
    return view && !view.classList.contains("hidden");
  }

  function showView(viewId) {
    for (const id of ["loginView", "loadingView", "appView"]) {
      const el = document.getElementById(id);
      if (el) el.classList.toggle("hidden", id !== viewId);
    }
  }

  function showLogin(message = "") {
    showView("loginView");
    const errorEl = $("#loginError");
    if (errorEl) {
      errorEl.textContent = message || "";
      errorEl.classList.toggle("hidden", !message);
    }
  }

  async function api(path, options = {}) {
    const headers = { ...(options.headers || {}), "X-Annotation-Token": state.token };
    let body = options.body;
    if (body !== undefined && typeof body !== "string") {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    let response;
    try {
      response = await fetch(path, { ...options, headers, body });
    } catch (err) {
      throw new Error("网络连接失败，请检查服务是否还在运行");
    }
    let data = null;
    try {
      data = await response.json();
    } catch (_) {
      data = null;
    }
    if (!response.ok) {
      if (response.status === 401) {
        localStorage.removeItem("tm_annotation_token");
        state.token = "";
        const message =
          typeof data?.detail === "string"
            ? data.detail
            : "访问链接无效或已变化，请找组织者重新获取链接";
        showLogin(message);
        throw new Error(message);
      }
      let message =
        typeof data?.detail === "string"
          ? data.detail
          : `请求失败（${response.status}）`;
      if (Array.isArray(data?.detail)) {
        message = data.detail.map((item) => item.msg || JSON.stringify(item)).join("；");
      }
      throw new Error(message);
    }
    return data;
  }

  let toastTimer = null;
  function toast(message, type = "info") {
    const el = $("#toast");
    if (!el) return;
    el.textContent = message;
    el.className = `toast show ${type}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.className = "toast";
    }, type === "error" ? 4200 : 2600);
  }

  // ----------------------------------------------------------------- data
  function applyDataset(dataset) {
    state.dataset = dataset;
    state.queries = dataset.queries || [];
    state.queryIndex = Object.fromEntries(
      state.queries.map((query) => [query.query_id, query])
    );
    state.docs = Object.fromEntries(
      (dataset.documents || []).map((doc) => [doc.document_id, doc])
    );
  }

  function applyWorkspace(workspace) {
    applyDataset(workspace.dataset);
    state.judgments = workspace.judgments || [];
    state.poolReviews = workspace.pool_reviews || [];
    state.progress = workspace.progress;
  }

  function applyReviewWorkspace(workspace) {
    state.reviewWorkspace = workspace;
    applyDataset(workspace.dataset);
    state.progress = workspace.progress;
  }

  function currentQuery() {
    return state.queryIndex[state.currentQueryId] || null;
  }

  function poolDocs(query) {
    return (query?.pool_document_ids || [])
      .map((docId) => state.docs[docId])
      .filter(Boolean);
  }

  function currentDoc() {
    return state.docs[state.currentDocId] || null;
  }

  function reviewerRows(role, queryId, docId) {
    const rows = state.reviewWorkspace?.judgments?.[role] || [];
    return rows.filter((row) => row.query_id === queryId && row.document_id === docId);
  }

  function annotatorRows(queryId, docId) {
    return state.judgments.filter(
      (row) => row.query_id === queryId && row.document_id === docId
    );
  }

  function currentEditorRole() {
    return state.mode === "reviewer" ? "adjudicated" : state.role;
  }

  function currentRows(queryId = state.currentQueryId, docId = state.currentDocId) {
    return state.mode === "reviewer"
      ? reviewerRows("adjudicated", queryId, docId)
      : annotatorRows(queryId, docId);
  }

  function ownPoolReview(queryId) {
    if (state.mode === "reviewer") {
      const pool = state.reviewWorkspace?.pool_reviews?.adjudicated;
      if (!pool) return null;
      if (Array.isArray(pool)) {
        return pool.find((row) => row.query_id === queryId) || null;
      }
      return pool[queryId] || null;
    }
    return state.poolReviews.find((row) => row.query_id === queryId) || null;
  }

  function recomputeAnnotatorProgress() {
    const perQuery = {};
    let completed = 0;
    for (const query of state.queries) {
      const rows = state.judgments.filter((row) => row.query_id === query.query_id);
      const gradesByDoc = {};
      for (const row of rows) {
        (gradesByDoc[row.document_id] ||= []).push(row.relevance_grade);
      }
      const reviewed = query.pool_document_ids.filter((docId) => gradesByDoc[docId]);
      const complete = reviewed.length === query.pool_document_ids.length;
      if (complete) completed += 1;
      perQuery[query.query_id] = {
        reviewed_document_ids: reviewed,
        reviewed_count: reviewed.length,
        total_documents: query.pool_document_ids.length,
        complete,
        max_grade_by_document: Object.fromEntries(
          Object.entries(gradesByDoc).map(([docId, grades]) => [docId, Math.max(...grades)])
        ),
        pool_review:
          state.poolReviews.find((row) => row.query_id === query.query_id) || null,
      };
    }
    state.progress = {
      total_queries: state.queries.length,
      completed_queries: completed,
      per_query: perQuery,
    };
  }

  function chooseInitialQuery() {
    if (state.mode === "reviewer") {
      const progress = state.reviewWorkspace.progress;
      const query =
        state.queries.find(
          (item) => !progress.per_query[item.query_id]?.final_complete
        ) || state.queries[0];
      return query?.query_id || null;
    }
    const query =
      state.queries.find(
        (item) => !state.progress.per_query[item.query_id]?.complete
      ) || state.queries[0];
    return query?.query_id || null;
  }

  function choosePreferredDoc(query) {
    if (!query || !query.pool_document_ids.length) return null;
    if (state.mode === "reviewer") {
      const info = state.reviewWorkspace.progress.per_query[query.query_id];
      const next = (info?.final_missing_document_ids || []).find((docId) =>
        query.pool_document_ids.includes(docId)
      );
      return next || query.pool_document_ids[0];
    }
    const info = state.progress.per_query[query.query_id];
    const reviewed = new Set(info?.reviewed_document_ids || []);
    return (
      query.pool_document_ids.find((docId) => !reviewed.has(docId)) ||
      query.pool_document_ids[0]
    );
  }

  function initEditorForDoc() {
    state.editor = emptyEditor();
    state.editingGroupId = null;
    state.selectedBlocks = [];
    state.dirty = false;
    const rows = currentRows();
    state.showNewForm = rows.length === 0;
  }

  function initQuerySelection() {
    const query = currentQuery();
    state.currentDocId = choosePreferredDoc(query);
    const review = ownPoolReview(state.currentQueryId);
    state.poolNote = review?.note || "";
    state.poolChecked = Boolean(review?.checked_all_documents);
    initEditorForDoc();
  }

  // ------------------------------------------------------------ header/guide
  function renderTopbar() {
    const session = state.session;
    let progressText = "";
    let progressPct = 0;
    let extra = "";
    if (state.mode === "reviewer") {
      const rp = state.reviewWorkspace.progress;
      progressText = `A ${rp.a_complete_queries}/${rp.total_queries} · B ${rp.b_complete_queries}/${rp.total_queries} · 仲裁 ${rp.final_complete_queries}/${rp.total_queries}`;
      progressPct = rp.total_queries
        ? (rp.final_complete_queries / rp.total_queries) * 100
        : 0;
      const disagreements = rp.queries_with_disagreements.length;
      if (disagreements) {
        extra = `<span class="diff-pill">有 A/B 分歧的题：${disagreements}</span>`;
      }
    } else {
      const p = state.progress;
      progressText = `已完成 ${p.completed_queries} / ${p.total_queries} 题`;
      progressPct = p.total_queries ? (p.completed_queries / p.total_queries) * 100 : 0;
    }
    $("#topbar").innerHTML = `
      <div class="topbar-left">
        <div class="brand">
          <span class="brand-mark">证</span>
          <div>
            <strong>证据盲标台</strong>
            <span class="brand-sub">TenderMind P0</span>
          </div>
        </div>
        <div class="dataset-pill" title="${esc(state.dataset.dataset_id)}">
          ${esc(state.dataset.dataset_id)}
          <span class="dataset-status">${esc(state.dataset.status || "pilot")}</span>
        </div>
        ${
          state.dataset.evaluation_reference_date
            ? `<span class="ref-pill" title="${esc(state.dataset.evaluation_reference_date_basis || "")}">基准日 ${esc(state.dataset.evaluation_reference_date)}</span>`
            : ""
        }
      </div>
      <div class="topbar-center">
        <div class="progress-block">
          <div class="progress-line">
            <span>${esc(progressText)}</span>
            <span id="saveStatus" class="save-status ${state.dirty ? "dirty" : ""}">
              ${state.dirty ? "有未保存修改" : state.mode === "reviewer" ? "仲裁视图" : "修改已保存到本地服务"}
            </span>
          </div>
          <div class="progress-track"><i style="width:${progressPct}%"></i></div>
        </div>
        ${extra}
      </div>
      <div class="topbar-actions">
        <span class="role-badge role-${esc(state.role)}">${esc(session.role_label)}</span>
        ${
          state.mode === "reviewer"
            ? `<button class="btn ghost light" data-action="refresh">刷新</button>
               <button class="btn ghost light" data-action="export-json">导出仲裁结果</button>`
            : ""
        }
        <button class="btn ghost light" data-action="toggle-guide">
          ${state.guideOpen ? "收起说明" : "边看说明"}
        </button>
      </div>
    `;
  }

  function updateSaveStatus() {
    const el = $("#saveStatus");
    if (!el) return;
    if (state.mode === "reviewer") {
      el.textContent = state.dirty ? "有未保存修改" : "仲裁视图";
    } else {
      el.textContent = state.dirty ? "有未保存修改" : "修改已保存到本地服务";
    }
    el.classList.toggle("dirty", state.dirty);
  }

  function renderGuide() {
    const reviewerPrefix =
      state.mode === "reviewer"
        ? `
      <div class="guide-callout">
        <strong>你在做仲裁</strong>
        <p>先看 A 和 B 是否一致：一致的材料可以一键采用；有分歧的材料，先读原文，再决定采用哪边，或自己写一份最终判断。所有材料都有“仲裁结果”后，这道题才算完成。</p>
      </div>`
        : `
      <div class="guide-callout">
        <strong>你只需要找“对判断有用的证据”</strong>
        <p>不用判断企业最终能不能中标。看到有用的原文就勾选，然后选一个最接近的 0–3 档就好。</p>
      </div>`;

    const referenceDate = state.dataset?.evaluation_reference_date;
    const referenceBasis =
      state.dataset?.evaluation_reference_date_basis || "以招标文件规定的投标截止/开标时间为准";
    const referenceBlock = referenceDate
      ? `<p class="guide-ref">评审基准日：<b>${esc(referenceDate)}</b><br><span>${esc(referenceBasis)}</span></p>`
      : `<p class="guide-ref">本数据集未登记评审基准日；遇到日期判断请先问组织者，不要用今天的日期猜。</p>`;
    $("#guideBody").innerHTML = `
      ${reviewerPrefix}
      <section class="guide-section">
        <h3>3 步标完一份材料</h3>
        <ol class="mini-steps">
          <li><b>读要求</b>：看题目在问什么，不急着找关键词。</li>
          <li><b>翻材料</b>：在左侧原文里勾选能支持判断的原文块，点“引用所选块”。</li>
          <li><b>选档位</b>：右边选 0–3、方向，写一句备注，点保存。</li>
        </ol>
      </section>
      <section class="guide-section">
        <h3>0–3 档怎么选</h3>
        <div class="guide-grade-list">
          <div class="guide-grade grade-3"><b>3 关键证据</b><span>直接能下结论。比如营业执照证明主体；证书号/有效期直接决定是否有效；明确不满足、过期、冲突也算 3。</span></div>
          <div class="guide-grade grade-2"><b>2 辅助证据</b><span>有用但不完整。比如审计报告只有摘要页，需要另一份材料一起看。</span></div>
          <div class="guide-grade grade-1"><b>1 仅背景</b><span>主题相关，但没给出判断所需事实。比如目录里提到“认证”，但没有证书内容。</span></div>
          <div class="guide-grade grade-0"><b>0 不相关</b><span>没关系，或者只是字面碰巧一样。记得选一条“不相关原因”。</span></div>
        </div>
        <p class="guide-tip">小口诀：能直接下结论 → 3；有用但不完整 → 2；只是背景 → 1；没关系 → 0。</p>
      </section>
      <section class="guide-section">
        <h3>方向怎么选</h3>
        <ul class="plain-list">
          <li><b>支持符合</b>：材料支持“满足/符合”。</li>
          <li><b>指向不符合</b>：过期、冲突、数值不够、主体不对等。</li>
          <li><b>两边都有 / 方向不确定</b>：拿不准就选不确定，并在备注写一句原因。</li>
        </ul>
        <p class="guide-tip">档位和方向是两件事：档位看“这条证据有多有用”，方向看“它站在满足还是不符合那一边”。能直接证明“过期/冲突/不满足”的材料，仍然是 <b>3 关键证据</b>，不要因为它是不利证据就标成 0。</p>
      </section>
      <section class="guide-section guide-rules">
        <h3>判定标准速查</h3>
        ${referenceBlock}
        <p class="guide-rule-line"><b>一句话：</b>有效期早于基准日=过期；数值先统一单位再看 ≥/≤；主体先比信用代码；冲突双方都标，多份材料放同一证据组。</p>
        <details>
          <summary>日期是否过期，以哪一天为准？</summary>
          <ul class="plain-list">
            <li><b>有效期：</b>截止日早于评审基准日 → 已过期（方向“指向不符合”）；起始日晚于基准日 → 尚未生效。</li>
            <li><b>时间门槛：</b>要求“2022-01-01 以来”且写明“以合同签订日为准”，就看合同签订日；即使验收日在 2022 年后，签订日更早也不符合。</li>
            <li><b>年度报告：</b>要求“2024 年度审计报告”，看会计期间/报告期是不是 2024 年，不能只看报告出具日期。</li>
            <li><b>看不清/缺日期：</b>无法判断是否覆盖基准日时，方向选“不确定”，备注写清缺什么，不要猜。</li>
          </ul>
        </details>
        <details>
          <summary>数值和单位怎么比？</summary>
          <ul class="plain-list">
            <li>先统一单位再比（GB/s 与 TB/s、GHz 与 MHz、万元与元）。</li>
            <li>“≥ / 不低于 / 不少于”包含等于；“&gt; / 超过”不包含等于。</li>
            <li>例：要求显存带宽 ≥4800 GB/s，响应写 1600 GB/s → 不满足，方向“指向不符合”。</li>
            <li>缺单位、口径不同（含税/不含税、单颗/整机）或文字读不清 → 方向“不确定”，写备注，不要脑补。</li>
          </ul>
        </details>
        <details>
          <summary>主体不对怎么判断？</summary>
          <ul class="plain-list">
            <li>先比统一社会信用代码；代码不同基本就是不同主体。名称只接受空白、全半角、法定后缀等明显差异，不能凭名字相似认定同一家。</li>
            <li>如果这份材料被拿来证明“投标人自己”的条件，却写的是别家公司/别的主体 → 方向“指向不符合”，不相关原因可选“主体不对”。</li>
            <li>如果它只是材料池里无关的第三方文件，并不用于响应这条要求 → 标 0 档并选“主体不对”。</li>
          </ul>
        </details>
        <details>
          <summary>多份材料互相冲突怎么标？</summary>
          <ul class="plain-list">
            <li>例：营业执照写“星澜智算科技（演示）有限公司 / …910001”，业绩证明写“星澜智算（演示）科技有限公司 / …910099”。</li>
            <li>双方都保留为关键证据，填同一个证据组 ID，关系类型选“不同材料之间互相矛盾”，勾选联合证据。</li>
            <li>整组结论就是“信息不一致”→ 方向选“指向不符合”；如果组里既有基准信息又有冲突信息，也可选“两边都有”，并在备注写清双方字段、值、日期。不要把冲突的一方标成 0。</li>
          </ul>
        </details>
      </section>
      <section class="guide-section">
        <h3>原文怎么引</h3>
        <p>在左侧勾选原文块（同一页要连续），点“引用所选块”。<b>不要手打改写引文</b>；选错了就在右侧引用卡片上点移除。</p>
      </section>
      <section class="guide-section">
        <h3>卡住了？看这里</h3>
        <details>
          <summary>一份材料里有多处独立证据怎么办？</summary>
          <p>保存第一条后，点“再添加一组判断”继续标。同一份材料可以有多组证据。</p>
        </details>
        <details>
          <summary>几份材料要合在一起才成立 / 互相矛盾？</summary>
          <p>展开“跨文档 / 高级选项”，把关系类型改成“联合”或“冲突”，并在不同材料里填同一个证据组 ID。拿不准先用默认独立证据，在备注写清楚。</p>
        </details>
        <details>
          <summary>全部看完了，没有一条等级 2/3 证据？</summary>
          <p>先给材料池里每份材料都保存判断（没关系统一标 0 并选原因），然后在题目底部勾选“已逐份检查”，点“确认材料池中无有效证据”。这只表示当前材料池里没找到，不代表企业实际没有。</p>
        </details>
        <details>
          <summary>拿不准怎么办？</summary>
          <p>选最接近的档位，把疑问写在备注里；不确定方向就选“方向不确定”。不要空着不标。</p>
        </details>
      </section>
      <p class="guide-foot">盲标阶段不显示任何检索分数、排名或模型答案。提交后仍可回来修改，直到仲裁者处理。</p>
    `;
  }

  // -------------------------------------------------------------- query rail
  function gradeDotsHtml(query) {
    const info = state.progress.per_query[query.query_id];
    return query.pool_document_ids
      .map((docId) => {
        const grade = info?.max_grade_by_document?.[docId];
        const cls = grade === undefined ? "missing" : `g${grade}`;
        const title =
          grade === undefined
            ? `${docId} 未标注`
            : `${docId} 当前最高档：${GRADE_META[grade].short}`;
        return `<span class="dot ${cls}" title="${esc(title)}"></span>`;
      })
      .join("");
  }

  function reviewDotsHtml(query) {
    const info = state.reviewWorkspace.progress.per_query[query.query_id];
    const parts = [];
    for (const [role, key] of [
      ["annotator_a", "a_complete"],
      ["annotator_b", "b_complete"],
      ["adjudicated", "final_complete"],
    ]) {
      const done = info?.[key];
      parts.push(
        `<span class="role-dot ${done ? "done" : ""}">${ROLE_SHORT[role]}</span>`
      );
    }
    return parts.join("");
  }

  function renderQueryRail() {
    const filters =
      state.mode === "reviewer"
        ? [
            ["all", "全部"],
            ["differences", "有分歧"],
            ["todo", "待仲裁"],
            ["done", "已完成"],
          ]
        : [
            ["all", "全部"],
            ["todo", "未完成"],
            ["done", "已完成"],
          ];
    const queries = state.queries.filter((query) => {
      if (state.filter === "all") return true;
      if (state.mode === "reviewer") {
        const info = state.reviewWorkspace.progress.per_query[query.query_id];
        if (state.filter === "differences") return info.differing_document_ids.length > 0;
        if (state.filter === "todo") return !info.final_complete;
        if (state.filter === "done") return info.final_complete;
      } else {
        const complete = state.progress.per_query[query.query_id].complete;
        return state.filter === "done" ? complete : !complete;
      }
      return true;
    });
    $("#queryRail").innerHTML = `
      <div class="rail-title">
        <div>
          <p class="eyebrow">题目清单</p>
          <h2>先选一条要求</h2>
        </div>
        <span class="rail-count">${state.queries.length}</span>
      </div>
      <div class="filter-row">
        ${filters
          .map(
            ([key, label]) =>
              `<button class="filter-chip ${state.filter === key ? "active" : ""}" data-action="set-filter" data-filter="${key}">${label}</button>`
          )
          .join("")}
      </div>
      <div class="query-list">
        ${
          queries.length
            ? queries
                .map((query) => {
                  const index = state.queries.findIndex(
                    (item) => item.query_id === query.query_id
                  );
                  const active = query.query_id === state.currentQueryId;
                  const info =
                    state.mode === "reviewer"
                      ? state.reviewWorkspace.progress.per_query[query.query_id]
                      : state.progress.per_query[query.query_id];
                  const diffCount =
                    state.mode === "reviewer"
                      ? info.differing_document_ids.length
                      : 0;
                  const footer =
                    state.mode === "reviewer"
                      ? `${reviewDotsHtml(query)}${diffCount ? `<span class="diff-mini">分歧 ${diffCount}</span>` : ""}`
                      : `${gradeDotsHtml(query)}<span class="mini-count">${info.reviewed_count}/${info.total_documents}</span>`;
                  return `
                    <button class="query-card ${active ? "active" : ""}" data-action="select-query" data-query-id="${esc(query.query_id)}">
                      <div class="query-card-top">
                        <span class="q-index">Q${String(index + 1).padStart(2, "0")}</span>
                        <span class="tag">${esc(CATEGORY_LABEL[query.category] || query.category)}</span>
                        ${query.mandatory ? `<span class="tag tag-mandatory">必须</span>` : ""}
                        ${info.pool_review ? `<span class="tag tag-pool">${esc(POOL_STATUS_LABEL[info.pool_review.pool_status] || "已确认")}</span>` : ""}
                      </div>
                      <p class="q-text">${esc(query.requirement_text)}</p>
                      <div class="q-footer">${footer}</div>
                    </button>`;
                })
                .join("")
            : `<div class="empty-mini">这个筛选下暂时没有题目</div>`
        }
      </div>
    `;
  }

  // ------------------------------------------------------------------- main
  function selectionInfo() {
    const doc = currentDoc();
    if (!doc || !state.selectedBlocks.length) {
      return { valid: false, message: "请先勾选原文块", page: null, ids: [] };
    }
    const pages = [...new Set(state.selectedBlocks.map((item) => item.page_number))];
    if (pages.length > 1) {
      return { valid: false, message: "只能选择同一页内的原文块", page: null, ids: [] };
    }
    const pageNumber = pages[0];
    const page = doc.pages.find((item) => item.page_number === pageNumber);
    if (!page) {
      return { valid: false, message: "页码不存在", page: null, ids: [] };
    }
    const indexById = new Map(
      page.blocks.map((block, index) => [block.block_id, index])
    );
    const entries = state.selectedBlocks
      .map((item) => ({ id: item.block_id, index: indexById.get(item.block_id) }))
      .filter((item) => item.index !== undefined)
      .sort((a, b) => a.index - b.index);
    if (!entries.length) {
      return { valid: false, message: "请先勾选原文块", page: null, ids: [] };
    }
    const indices = entries.map((item) => item.index);
    const contiguous = indices.every(
      (value, position) => position === 0 || value === indices[position - 1] + 1
    );
    if (!contiguous) {
      return {
        valid: false,
        message: "请选择同一页内连续的原文块（不能跳着选）",
        page: pageNumber,
        ids: entries.map((item) => item.id),
      };
    }
    return {
      valid: true,
      message: "",
      page: pageNumber,
      ids: entries.map((item) => item.id),
    };
  }

  function renderSelectionBar() {
    const info = selectionInfo();
    if (!state.selectedBlocks.length) {
      return `<div class="selection-bar empty">在左侧原文块前打勾，再点“引用所选块”</div>`;
    }
    return `
      <div class="selection-bar ${info.valid ? "ready" : "invalid"}">
        <span>已选 ${state.selectedBlocks.length} 块${info.valid ? "" : ` · ${esc(info.message)}`}</span>
        <div class="selection-actions">
          <button class="btn tiny" data-action="clear-selection">清空</button>
          <button class="btn small primary" data-action="add-span" ${info.valid ? "" : "disabled"}>
            引用所选块
          </button>
        </div>
      </div>`;
  }

  function renderBlocks(doc) {
    if (!doc) return "";
    return doc.pages
      .map(
        (page) => `
        <div class="page-group">
          <div class="page-label">第 ${page.page_number} 页</div>
          ${page.blocks
            .map((block) => {
              const checked = state.selectedBlocks.some(
                (item) =>
                  item.page_number === page.page_number &&
                  item.block_id === block.block_id
              );
              const warnings = (block.warning_codes || [])
                .map((code) => `<span class="warn-chip">${esc(code)}</span>`)
                .join("");
              return `
                <label class="block-card ${checked ? "selected" : ""} ${block.block_type === "table" ? "table-block" : ""}">
                  <input
                    type="checkbox"
                    data-action="toggle-block"
                    data-page="${page.page_number}"
                    data-block-id="${esc(block.block_id)}"
                    ${checked ? "checked" : ""}
                  />
                  <div class="block-content">
                    <div class="block-meta">
                      <span class="block-id">${esc(block.block_id)}</span>
                      ${block.block_type === "table" ? `<span class="block-type">表格</span>` : ""}
                      ${warnings}
                    </div>
                    <pre class="block-text">${esc(block.text)}</pre>
                  </div>
                </label>`;
            })
            .join("")}
        </div>`
      )
      .join("");
  }

  function renderGradeBadge(grade) {
    const meta = GRADE_META[grade] || GRADE_META[0];
    return `<span class="grade-badge grade-${grade}">${esc(meta.label)}</span>`;
  }

  function renderSavedRows(rows) {
    if (!rows.length) return "";
    return `
      <div class="saved-rows">
        ${rows
          .map((row) => {
            const spans = (row.spans || [])
              .map((span) => {
                const quote =
                  span.quote.length > 220
                    ? `${span.quote.slice(0, 220)}…`
                    : span.quote;
                return `<blockquote class="quote-snippet">${esc(quote)}<small>P${span.page_number} · ${esc(
                  (span.block_ids || []).join(", ")
                )}</small></blockquote>`;
              })
              .join("");
            const polarity =
              row.relevance_grade > 0
                ? POLARITY_META[row.decision_polarity]?.label || row.decision_polarity
                : "";
            const relation =
              row.relation_type && row.relation_type !== "none"
                ? RELATION_META[row.relation_type] || row.relation_type
                : "";
            const negative =
              row.relevance_grade === 0 && row.negative_reason
                ? NEGATIVE_REASON_META[row.negative_reason] || row.negative_reason
                : "";
            return `
              <div class="saved-row grade-border-${row.relevance_grade}">
                <div class="saved-row-head">
                  ${renderGradeBadge(row.relevance_grade)}
                  ${polarity ? `<span class="meta-chip">${esc(polarity)}</span>` : ""}
                  ${negative ? `<span class="meta-chip">${esc(negative)}</span>` : ""}
                  ${relation ? `<span class="meta-chip warning">${esc(relation)}</span>` : ""}
                  ${row.joint_support ? `<span class="meta-chip warning">联合证据</span>` : ""}
                  <span class="group-id" title="证据组 ID">${esc(row.evidence_group_id)}</span>
                </div>
                ${spans}
                <p class="saved-note">${esc(row.annotation_note || "")}</p>
                <div class="row-actions">
                  <button class="btn tiny ghost" data-action="edit-row" data-group-id="${esc(row.evidence_group_id)}">编辑</button>
                  <button class="btn tiny danger-ghost" data-action="delete-row" data-group-id="${esc(row.evidence_group_id)}">删除</button>
                </div>
              </div>`;
          })
          .join("")}
      </div>`;
  }

  function renderGradeFields() {
    const editor = state.editor;
    if (editor.grade === null) {
      const spanHint = editor.spans.length
        ? `<p class="hint subtle">已引用 ${editor.spans.length} 段原文；选好档位后会出现方向和备注。</p>`
        : "";
      return `<p class="hint">先点一个最接近的档位，下面会出现需要填写的内容。</p>${spanHint}`;
    }
    if (editor.grade === 0) {
      return `
        <div class="form-row">
          <label class="field-label">为什么它不相关？（必选）</label>
          <select class="text-input" data-field="negative_reason">
            <option value="">请选择原因…</option>
            ${Object.entries(NEGATIVE_REASON_META)
              .map(
                ([value, label]) =>
                  `<option value="${value}" ${editor.negative_reason === value ? "selected" : ""}>${esc(label)}</option>`
              )
              .join("")}
          </select>
        </div>
        ${renderNoteField()}`;
    }
    const spansHtml = editor.spans.length
      ? editor.spans
          .map(
            (span, index) => `
          <div class="span-chip">
            <div class="span-chip-head">
              <span>P${span.page_number} · ${esc((span.block_ids || []).join(", "))}</span>
              <button class="btn tiny danger-ghost" data-action="remove-span" data-index="${index}">移除</button>
            </div>
            <p class="span-quote">${esc(span.quote)}</p>
          </div>`
          )
          .join("")
      : `<div class="empty-spans">还没有引用原文。在左侧勾选原文块，再点“引用所选块”。</div>`;
    const advancedOpen =
      editor.relation_type !== "none" ||
      editor.joint_support ||
      Boolean(editor.evidence_group_id);
    return `
      <div class="form-row">
        <label class="field-label">证据方向</label>
        <div class="polarity-grid">
          ${Object.entries(POLARITY_META)
            .map(
              ([value, meta]) => `
            <button type="button" class="polarity-option ${editor.decision_polarity === value ? "active" : ""}" data-action="set-polarity" data-polarity="${value}">
              <span>${esc(meta.label)}</span>
              <small>${esc(meta.desc)}</small>
            </button>`
            )
            .join("")}
        </div>
      </div>
      <div class="form-row">
        <label class="field-label">引用的原文证据（至少一段）</label>
        ${spansHtml}
      </div>
      <details class="advanced" ${advancedOpen ? "open" : ""}>
        <summary>跨文档 / 高级选项（通常不用动）</summary>
        <div class="form-row">
          <label class="field-label">关系类型</label>
          <select class="text-input" data-field="relation_type">
            ${Object.entries(RELATION_META)
              .map(
                ([value, label]) =>
                  `<option value="${value}" ${editor.relation_type === value ? "selected" : ""}>${esc(label)}</option>`
              )
              .join("")}
          </select>
        </div>
        <label class="check-row">
          <input type="checkbox" data-field="joint_support" ${editor.joint_support ? "checked" : ""} />
          <span>需要和其他材料合在一起才成立（联合证据）</span>
        </label>
        <div class="form-row">
          <label class="field-label">证据组 ID（可选）</label>
          <input
            class="text-input mono"
            type="text"
            data-field="evidence_group_id"
            value="${esc(editor.evidence_group_id || state.editingGroupId || "")}"
            ${state.editingGroupId ? "readonly" : ""}
            placeholder="留空自动生成；跨材料联合/冲突时填同一个 ID"
          />
          <p class="hint subtle">同一材料有多组独立证据时，保存后再点“再添加一组判断”。</p>
        </div>
      </details>
      ${renderNoteField()}`;
  }

  function renderNoteField() {
    return `
      <div class="form-row">
        <label class="field-label">备注（可选，建议写一句理由）</label>
        <textarea class="text-input textarea" rows="3" data-field="annotation_note" placeholder="例如：证书在有效期内，认证范围覆盖本项目…">${esc(state.editor.annotation_note || "")}</textarea>
      </div>`;
  }

  function renderEditorPane() {
    const rows = currentRows();
    const editing = Boolean(state.editingGroupId);
    const showForm = state.showNewForm || editing;
    const hasPositiveRows = rows.some((row) => row.relevance_grade >= 1);
    const canAddNew = rows.length === 0 || hasPositiveRows;
    const title = state.mode === "reviewer" ? "最终仲裁判断" : "这份材料的判断";
    const editor = state.editor;
    return `
      <div class="editor-headline">
        <div>
          <p class="eyebrow">${state.mode === "reviewer" ? "仲裁填写" : "标注填写"}</p>
          <h3>${title}</h3>
        </div>
        <span class="muted">${rows.length ? `已保存 ${rows.length} 条` : "还没保存"}</span>
      </div>
      ${renderSavedRows(rows)}
      ${
        rows.length && !showForm && canAddNew
          ? `<button class="btn ghost wide add-row-btn" data-action="start-new">＋ 再添加一组判断</button>`
          : ""
      }
      ${
        showForm
          ? `
        <div class="editor-card ${editing ? "editing" : ""}">
          <div class="editor-card-head">
            <strong>${editing ? "编辑已保存判断" : "新增判断"}</strong>
            ${editing || rows.length ? `<button class="btn tiny ghost" data-action="cancel-edit">取消</button>` : ""}
          </div>
          <div class="form-row">
            <label class="field-label">这份材料和这条要求的关系？</label>
            <div class="grade-grid">
              ${[0, 1, 2, 3]
                .map(
                  (grade) => `
                <button type="button" class="grade-option grade-${grade} ${editor.grade === grade ? "active" : ""}" data-action="set-grade" data-grade="${grade}">
                  <b>${esc(GRADE_META[grade].label)}</b>
                  <small>${esc(GRADE_META[grade].desc)}</small>
                </button>`
                )
                .join("")}
            </div>
          </div>
          ${renderGradeFields()}
          <div class="editor-actions">
            <button class="btn primary wide" data-action="save-judgment">
              ${state.mode === "reviewer" ? "保存仲裁结果" : "保存这份材料"}
            </button>
          </div>
        </div>`
          : ""
      }
      ${
        !showForm && !rows.length
          ? `<div class="empty-editor">还没有保存判断，点上方按钮开始。</div>`
          : ""
      }
    `;
  }

  function renderCompareCard(role, rows) {
    const label = state.session ? (role === "annotator_a" ? "标注员 A" : "标注员 B") : role;
    if (!rows.length) {
      return `
        <div class="compare-card empty">
          <div class="compare-head"><strong>${label}</strong><span class="status-dot missing">未标注</span></div>
          <p class="muted">这位标注员还没有保存这份材料的判断。</p>
        </div>`;
    }
    const content = rows
      .map((row) => {
        const quotes = (row.spans || [])
          .map(
            (span) =>
              `<blockquote class="quote-snippet">${esc(span.quote)}<small>P${span.page_number} · ${esc(
                (span.block_ids || []).join(", ")
              )}</small></blockquote>`
          )
          .join("");
        const polarity =
          row.relevance_grade > 0
            ? POLARITY_META[row.decision_polarity]?.label || row.decision_polarity
            : "";
        const negative =
          row.relevance_grade === 0 && row.negative_reason
            ? NEGATIVE_REASON_META[row.negative_reason] || row.negative_reason
            : "";
        return `
          <div class="compare-row">
            <div class="saved-row-head">
              ${renderGradeBadge(row.relevance_grade)}
              ${polarity ? `<span class="meta-chip">${esc(polarity)}</span>` : ""}
              ${negative ? `<span class="meta-chip">${esc(negative)}</span>` : ""}
            </div>
            ${quotes}
            <p class="saved-note">${esc(row.annotation_note || "")}</p>
          </div>`;
      })
      .join("");
    return `
      <div class="compare-card">
        <div class="compare-head">
          <strong>${label}</strong>
          <button class="btn tiny primary-ghost" data-action="review-accept-doc" data-source-role="${role}">采用 ${label} 的结果</button>
        </div>
        ${content}
      </div>`;
  }

  function renderReviewComparison(doc) {
    const rowsA = reviewerRows("annotator_a", state.currentQueryId, doc.document_id);
    const rowsB = reviewerRows("annotator_b", state.currentQueryId, doc.document_id);
    return `
      <div class="compare-section">
        <div class="pane-head">
          <span>A / B 对比</span>
          <span class="muted">一致就直接采用；有分歧先读原文再定</span>
        </div>
        <div class="compare-grid">
          ${renderCompareCard("annotator_a", rowsA)}
          ${renderCompareCard("annotator_b", rowsB)}
        </div>
      </div>`;
  }

  function renderMaterialCard(doc, query, active) {
    const rows = currentRows(query.query_id, doc.document_id);
    let body = "";
    if (state.mode === "reviewer") {
      const rowsA = reviewerRows("annotator_a", query.query_id, doc.document_id);
      const rowsB = reviewerRows("annotator_b", query.query_id, doc.document_id);
      const info = state.reviewWorkspace.progress.per_query[query.query_id];
      const diff = info.differing_document_ids.includes(doc.document_id);
      const maxGrade = (rowsList) =>
        rowsList.length ? Math.max(...rowsList.map((row) => row.relevance_grade)) : null;
      const gradeTag = (label, value) =>
        `<span class="mini-grade ${value === null ? "missing" : `g${value}`}">${label}${value === null ? "·" : ` ${value}`}</span>`;
      body = `
        <div class="mat-status">
          ${gradeTag("A", maxGrade(rowsA))}
          ${gradeTag("B", maxGrade(rowsB))}
          ${gradeTag("终", maxGrade(rows))}
          ${diff ? `<span class="diff-mini">分歧</span>` : ""}
        </div>`;
    } else {
      const info = state.progress.per_query[query.query_id];
      const grade = info.max_grade_by_document[doc.document_id];
      const cls = grade === undefined ? "missing" : `g${grade}`;
      body = `<div class="mat-status"><span class="mini-grade ${cls}">${grade === undefined ? "未标" : GRADE_META[grade].short}</span></div>`;
    }
    return `
      <button class="material-card ${active ? "active" : ""}" data-action="select-doc" data-doc-id="${esc(doc.document_id)}">
        <span class="material-dot ${rows.length ? "done" : ""}"></span>
        <div class="material-card-body">
          <strong>${esc(doc.title)}</strong>
          <small>${esc(doc.document_id)} · ${esc(MATERIAL_TYPE_LABEL[doc.material_type] || doc.material_type || "材料")}</small>
          ${body}
        </div>
      </button>`;
  }

  function renderPoolFooter() {
    const query = currentQuery();
    if (!query) return "";
    const queryId = query.query_id;
    const poolCount = query.pool_document_ids.length;
    const review = state.mode === "reviewer"
      ? state.reviewWorkspace.progress.per_query[queryId].pool_review_final
      : state.progress.per_query[queryId].pool_review;

    if (state.mode === "reviewer") {
      const info = state.reviewWorkspace.progress.per_query[queryId];
      const reviewA = info.pool_review_a;
      const reviewB = info.pool_review_b;
      const finalRows = state.reviewWorkspace.judgments.adjudicated.filter(
        (row) => row.query_id === queryId
      );
      const finalDocs = new Set(finalRows.map((row) => row.document_id));
      const missingFinal = query.pool_document_ids.filter((docId) => !finalDocs.has(docId));
      const maxGrade = finalRows.length
        ? Math.max(...finalRows.map((row) => row.relevance_grade))
        : 0;
      const conclusionCard = (label, item) => `
        <div class="pool-compare-item">
          <strong>${label}</strong>
          ${item ? `<span class="meta-chip">${esc(POOL_STATUS_LABEL[item.pool_status] || item.pool_status)}</span>${item.note ? `<p class="muted">${esc(item.note)}</p>` : ""}` : `<span class="muted">未提交</span>`}
        </div>`;
      const adoptButton = (role, item) =>
        item
          ? `<button class="btn tiny ghost" data-action="review-accept-pool" data-source-role="${role}">采用${role === "annotator_a" ? " A" : " B"} 的池结论</button>`
          : "";
      const canConfirmNoEvidence = !missingFinal.length && maxGrade <= 1;
      return `
        <section class="pool-card">
          <div class="pool-head">
            <div>
              <p class="eyebrow">本题材料池结论（仲裁）</p>
              <h3>最终确认材料池里有没有等级 2/3 证据</h3>
            </div>
            ${
              review
                ? `<span class="pool-badge">${esc(POOL_STATUS_LABEL[review.pool_status] || review.pool_status)}</span>`
                : `<span class="pool-badge pending">未确认</span>`
            }
          </div>
          <div class="pool-compare-grid">
            ${conclusionCard("标注员 A", reviewA)}
            ${conclusionCard("标注员 B", reviewB)}
            ${adoptButton("annotator_a", reviewA)}
            ${adoptButton("annotator_b", reviewB)}
          </div>
          <div class="pool-form">
            ${
              missingFinal.length
                ? `<p class="hint">还有 ${missingFinal.length} 份材料没有最终仲裁结果；全部处理后才能确认“材料池中无有效证据”。</p>`
                : maxGrade >= 2
                  ? `<p class="hint">最终结果中已出现等级 2/3 证据，可以确认“存在有效证据”。</p>
                     <button class="btn small primary" data-action="save-pool-review" data-status="has_positive_evidence">确认存在有效证据</button>`
                  : `<p class="hint">全部材料都已仲裁，且没有等级 2/3 证据。</p>
                     <label class="check-row"><input type="checkbox" data-field="pool_checked" data-scope="pool" ${state.poolChecked ? "checked" : ""}/><span>我已逐份复核完整材料池</span></label>
                     <input class="text-input" type="text" data-field="pool_note" data-scope="pool" value="${esc(state.poolNote)}" placeholder="仲裁说明（确认无证据时必填）"/>
                     <button class="btn small primary" data-action="save-pool-review" data-status="no_relevant_evidence_in_pool" ${state.poolChecked ? "" : "disabled"}>确认材料池中无有效证据</button>`
            }
            ${review?.note ? `<p class="hint subtle">已保存说明：${esc(review.note)}</p>` : ""}
          </div>
        </section>`;
    }

    const info = state.progress.per_query[queryId];
    const maxGrade = Math.max(0, ...Object.values(info.max_grade_by_document || {}));
    const reviewed = info.reviewed_count;
    const allReviewed = info.complete;
    return `
      <section class="pool-card">
        <div class="pool-head">
          <div>
            <p class="eyebrow">本题材料池结论</p>
            <h3>全部材料里，有没有等级 2/3 的证据？</h3>
          </div>
          ${
            review
              ? `<span class="pool-badge">${esc(POOL_STATUS_LABEL[review.pool_status] || review.pool_status)}</span>`
              : `<span class="pool-badge pending">未确认</span>`
          }
        </div>
        ${
          !allReviewed
            ? `<p class="hint">已审阅 ${reviewed}/${poolCount} 份材料。全部标完后，可以在这里确认材料池结论。</p>`
            : maxGrade >= 2
              ? `<p class="hint">已经发现等级 2/3 的证据，材料池里有有效证据。</p>
                 <button class="btn small primary" data-action="save-pool-review" data-status="has_positive_evidence">确认存在有效证据</button>`
              : `<p class="hint">全部 ${poolCount} 份材料都标完了，而且都没有等级 2/3 证据。确认前请再检查一遍。</p>
                 <label class="check-row"><input type="checkbox" data-field="pool_checked" data-scope="pool" ${state.poolChecked ? "checked" : ""}/><span>我已逐份检查以上全部 ${poolCount} 份材料</span></label>
                 <input class="text-input" type="text" data-field="pool_note" data-scope="pool" value="${esc(state.poolNote)}" placeholder="补充说明（可选）"/>
                 <button class="btn small primary" data-action="save-pool-review" data-status="no_relevant_evidence_in_pool" ${state.poolChecked ? "" : "disabled"}>确认材料池中无有效证据</button>`
        }
        ${review?.note ? `<p class="hint subtle">已保存说明：${esc(review.note)}</p>` : ""}
      </section>`;
  }

  function renderMain() {
    const query = currentQuery();
    if (!query) {
      $("#main").innerHTML = `<div class="empty-main">没有可标注的题目。</div>`;
      return;
    }
    const doc = currentDoc();
    const queryIndex = state.queries.findIndex(
      (item) => item.query_id === query.query_id
    );
    const docIndex = query.pool_document_ids.findIndex(
      (docId) => docId === state.currentDocId
    );
    const info =
      state.mode === "reviewer"
        ? state.reviewWorkspace.progress.per_query[query.query_id]
        : state.progress.per_query[query.query_id];
    const currentDocGrade = doc
      ? info.max_grade_by_document?.[doc.document_id]
      : undefined;
    const reviewComparisonHeader =
      state.mode === "reviewer" && info.differing_document_ids.length
        ? `<span class="diff-pill">本题有 ${info.differing_document_ids.length} 份材料 A/B 不一致</span>`
        : state.mode === "reviewer" && info.all_documents_agreed
          ? `<span class="agree-pill">A/B 全部一致</span>`
          : "";
    const reviewActions =
      state.mode === "reviewer"
        ? `<div class="review-actions">
             <span>快捷仲裁：</span>
             <button class="btn tiny ghost" data-action="review-accept-query" data-source-role="annotator_a" data-only-agreed="true">一致项采用 A</button>
             <button class="btn tiny ghost" data-action="review-accept-query" data-source-role="annotator_a" data-only-agreed="false">全部采用 A</button>
             <button class="btn tiny ghost" data-action="review-accept-query" data-source-role="annotator_b" data-only-agreed="false">全部采用 B</button>
           </div>`
        : "";
    const oldScroll = $("#blocksScroller")?.scrollTop || 0;
    const docTitle = doc
      ? `${esc(doc.title)} <small>${esc(doc.document_id)} · ${esc(MATERIAL_TYPE_LABEL[doc.material_type] || doc.material_type)}</small>`
      : "请选择一份材料";
    const materialRail = poolDocs(query)
      .map((item) => renderMaterialCard(item, query, item.document_id === state.currentDocId))
      .join("");
    const detailGrid = doc
      ? `
        <div class="detail-grid ${state.mode === "reviewer" ? "reviewer-grid" : ""}">
          <div class="blocks-pane">
            <div class="pane-head">
              <span>材料原文</span>
              <span class="muted">勾选同一页连续块，再点“引用所选块”</span>
            </div>
            <div id="selectionBar">${renderSelectionBar()}</div>
            <div class="blocks-scroller" id="blocksScroller">${renderBlocks(doc)}</div>
          </div>
          <div class="editor-pane">
            ${
              state.mode === "reviewer"
                ? `${renderReviewComparison(doc)}${renderEditorPane()}`
                : renderEditorPane()
            }
          </div>
        </div>`
      : `<div class="empty-main">这道题没有材料。</div>`;

    $("#main").innerHTML = `
      <section class="query-head panel">
        <div class="query-eyebrow">
          <span class="q-index">Q${String(queryIndex + 1).padStart(2, "0")}</span>
          <span class="tag">${esc(CATEGORY_LABEL[query.category] || query.category)}</span>
          ${query.mandatory ? `<span class="tag tag-mandatory">必须满足</span>` : ""}
          <span class="query-id">${esc(query.query_id)}</span>
          ${reviewComparisonHeader}
        </div>
        <h1 class="requirement-text">${esc(query.requirement_text)}</h1>
        <details class="source-details">
          <summary>看招标原文出处（第 ${query.source_page_number} 页）</summary>
          <p>${esc(query.source_text || "")}</p>
          ${query.atomicity_note ? `<p class="hint subtle">拆分说明：${esc(query.atomicity_note)}</p>` : ""}
          ${query.derivation_note ? `<p class="hint subtle">来源说明：${esc(query.derivation_note)}</p>` : ""}
        </details>
        ${reviewActions}
      </section>
      <div class="workspace">
        <aside class="material-rail panel">
          <div class="rail-head">
            <span>材料清单</span>
            <span class="muted">${info.reviewed_count ?? (state.mode === "reviewer" ? query.pool_document_ids.length - info.final_missing_document_ids.length : 0)}/${query.pool_document_ids.length}</span>
          </div>
          <div class="material-list">${materialRail}</div>
        </aside>
        <section class="material-detail panel">
          <div class="material-head">
            <div>
              <h2>${docTitle}</h2>
              ${doc?.license_note ? `<p class="license-note">${esc(doc.license_note)}</p>` : ""}
            </div>
            <div class="doc-nav">
              <button class="btn tiny ghost" data-action="prev-doc" ${docIndex <= 0 ? "disabled" : ""}>← 上一份</button>
              <button class="btn tiny ghost" data-action="next-doc" ${docIndex >= query.pool_document_ids.length - 1 ? "disabled" : ""}>下一份 →</button>
            </div>
          </div>
          ${detailGrid}
        </section>
      </div>
      ${renderPoolFooter()}
    `;
    const blocks = $("#blocksScroller");
    if (blocks) blocks.scrollTop = oldScroll;
  }

  function renderAll() {
    document.body.classList.toggle("guide-open", state.guideOpen);
    renderTopbar();
    renderQueryRail();
    renderGuide();
    renderMain();
  }

  // --------------------------------------------------------------- actions
  function confirmDiscard() {
    if (!state.dirty) return true;
    return window.confirm("当前有还没保存的修改，确定离开吗？");
  }

  function selectionValidAndUpdate() {
    const info = selectionInfo();
    const bar = $("#selectionBar");
    if (bar) bar.innerHTML = renderSelectionBar();
    return info;
  }

  function loadRowForEdit(groupId) {
    const row = currentRows().find((item) => item.evidence_group_id === groupId);
    if (!row) {
      toast("找不到这条判断，可能已被更新", "error");
      return;
    }
    state.editingGroupId = row.evidence_group_id;
    state.editor = {
      grade: row.relevance_grade,
      decision_polarity: row.decision_polarity || "unknown",
      relation_type: row.relation_type || "none",
      joint_support: Boolean(row.joint_support),
      spans: JSON.parse(JSON.stringify(row.spans || [])),
      negative_reason: row.negative_reason || null,
      annotation_note: row.annotation_note || "",
      evidence_group_id: row.evidence_group_id,
    };
    state.showNewForm = true;
    state.selectedBlocks = [];
    state.dirty = false;
    renderMain();
  }

  function addSelectedSpan() {
    const info = selectionInfo();
    if (!info.valid) {
      toast(info.message, "error");
      return;
    }
    const doc = currentDoc();
    const page = doc.pages.find((item) => item.page_number === info.page);
    const blocks = info.ids.map((blockId) =>
      page.blocks.find((block) => block.block_id === blockId)
    );
    const span = {
      page_number: info.page,
      block_ids: blocks.map((block) => block.block_id),
      quote: blocks.map((block) => block.text).join("\n"),
      span_type: blocks.some((block) => block.block_type === "table") ? "table_row" : "text",
      table_coordinates: null,
      quality_flags: [],
    };
    const duplicate = state.editor.spans.some(
      (item) =>
        item.page_number === span.page_number &&
        JSON.stringify(item.block_ids) === JSON.stringify(span.block_ids)
    );
    if (duplicate) {
      toast("这段原文已经引用过了", "warn");
    } else {
      state.editor.spans.push(span);
      state.dirty = true;
      toast("已加入证据引用", "success");
    }
    state.selectedBlocks = [];
    renderMain();
  }

  function clientEditorError() {
    const editor = state.editor;
    if (editor.grade === null) return "请先选择 0–3 档";
    if (editor.grade === 0) {
      if (!editor.negative_reason) return "标为 0（不相关）时，请选择不相关原因";
      return null;
    }
    if (!editor.spans.length) return "等级 1/2/3 至少需要引用一段原文证据";
    if (!editor.decision_polarity) return "请选择证据方向";
    return null;
  }

  async function saveEditor() {
    const error = clientEditorError();
    if (error) {
      toast(error, "error");
      return;
    }
    const editor = state.editor;
    const payload = {
      query_id: state.currentQueryId,
      document_id: state.currentDocId,
      evidence_group_id:
        state.editingGroupId ||
        (editor.evidence_group_id && editor.evidence_group_id.trim()) ||
        undefined,
      relevance_grade: editor.grade,
      decision_polarity: editor.grade === 0 ? "unknown" : editor.decision_polarity,
      relation_type: editor.grade === 0 ? "none" : editor.relation_type,
      joint_support: editor.grade === 0 ? false : editor.joint_support,
      spans: editor.grade === 0 ? [] : editor.spans,
      negative_reason: editor.grade === 0 ? editor.negative_reason : null,
      annotation_note: editor.annotation_note || "",
      judgment_status: state.mode === "reviewer" ? "adjudicated" : "draft",
    };
    try {
      const response = await api("/api/judgments", { method: "PUT", body: payload });
      if (state.mode === "reviewer") {
        toast("仲裁结果已保存", "success");
        await refreshReviewWorkspace();
        return;
      }
      const saved = response.judgment;
      state.judgments = state.judgments.filter(
        (row) =>
          !(
            row.query_id === saved.query_id &&
            row.document_id === saved.document_id &&
            row.evidence_group_id === saved.evidence_group_id
          )
      );
      state.judgments.push(saved);
      recomputeAnnotatorProgress();
      state.dirty = false;
      state.editingGroupId = null;
      state.editor = emptyEditor();
      state.selectedBlocks = [];
      state.showNewForm = false;
      toast("已保存", "success");
      renderAll();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function deleteRow(groupId) {
    if (!window.confirm("确定删除这条判断吗？")) return;
    try {
      await api(
        `/api/judgments/${encodeURIComponent(state.currentQueryId)}/${encodeURIComponent(
          state.currentDocId
        )}/${encodeURIComponent(groupId)}`,
        { method: "DELETE" }
      );
      if (state.mode === "reviewer") {
        toast("已删除仲裁判断", "success");
        await refreshReviewWorkspace();
        return;
      }
      state.judgments = state.judgments.filter(
        (row) =>
          !(
            row.query_id === state.currentQueryId &&
            row.document_id === state.currentDocId &&
            row.evidence_group_id === groupId
          )
      );
      recomputeAnnotatorProgress();
      if (state.editingGroupId === groupId) {
        state.editingGroupId = null;
        state.editor = emptyEditor();
        state.showNewForm = currentRows().length === 0;
        state.dirty = false;
      }
      toast("已删除", "success");
      renderAll();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function savePoolReview(status) {
    try {
      const response = await api("/api/pool-review", {
        method: "PUT",
        body: {
          query_id: state.currentQueryId,
          pool_status: status,
          checked_all_documents:
            status === "no_relevant_evidence_in_pool" ? state.poolChecked : true,
          note: state.poolNote.trim(),
        },
      });
      if (state.mode === "reviewer") {
        toast("材料池结论已保存", "success");
        await refreshReviewWorkspace();
        return;
      }
      state.poolReviews = state.poolReviews.filter(
        (row) => row.query_id !== response.pool_review.query_id
      );
      state.poolReviews.push(response.pool_review);
      if (response.progress) state.progress = response.progress;
      else recomputeAnnotatorProgress();
      state.dirty = false;
      toast("材料池结论已保存", "success");
      renderAll();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function refreshReviewWorkspace() {
    const previousQueryId = state.currentQueryId;
    const previousDocId = state.currentDocId;
    const filter = state.filter;
    try {
      const workspace = await api("/api/review/workspace");
      applyReviewWorkspace(workspace);
      state.filter = filter;
      if (!state.queryIndex[previousQueryId]) {
        state.currentQueryId = chooseInitialQuery();
        initQuerySelection();
      } else {
        state.currentQueryId = previousQueryId;
        const query = currentQuery();
        state.currentDocId = query.pool_document_ids.includes(previousDocId)
          ? previousDocId
          : choosePreferredDoc(query);
        const review = ownPoolReview(state.currentQueryId);
        state.poolNote = review?.note || state.poolNote || "";
        state.poolChecked = Boolean(review?.checked_all_documents);
        initEditorForDoc();
      }
      renderAll();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function reviewAcceptDoc(sourceRole) {
    try {
      await api("/api/review/accept", {
        method: "POST",
        body: {
          query_id: state.currentQueryId,
          document_id: state.currentDocId,
          source_role: sourceRole,
        },
      });
      toast(`已采用${sourceRole === "annotator_a" ? " A" : " B"}的结果`, "success");
      await refreshReviewWorkspace();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function reviewAcceptQuery(sourceRole, onlyAgreed) {
    if (!onlyAgreed) {
      const ok = window.confirm(
        `确定把本题全部材料都采用${sourceRole === "annotator_a" ? " A" : " B"}的结果吗？已有仲裁结果会被覆盖。`
      );
      if (!ok) return;
    }
    try {
      const response = await api("/api/review/accept-query", {
        method: "POST",
        body: {
          query_id: state.currentQueryId,
          source_role: sourceRole,
          only_agreed: onlyAgreed,
        },
      });
      toast(
        `已复制 ${response.copied_document_ids.length} 份材料${
          response.skipped_document_ids.length
            ? `，跳过 ${response.skipped_document_ids.length} 份`
            : ""
        }`,
        "success"
      );
      await refreshReviewWorkspace();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function reviewAcceptPool(sourceRole) {
    try {
      await api("/api/review/accept-pool", {
        method: "POST",
        body: {
          query_id: state.currentQueryId,
          source_role: sourceRole,
        },
      });
      toast("已采用材料池结论", "success");
      await refreshReviewWorkspace();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function exportJson() {
    try {
      const payload = await api("/api/review/export");
      const blob = new Blob([JSON.stringify(payload, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${state.dataset.dataset_id}_adjudicated_export.json`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      const incomplete = payload.incomplete_queries?.length || 0;
      toast(
        incomplete
          ? `已导出（还有 ${incomplete} 道题未完全仲裁）`
          : "已导出全部仲裁结果",
        incomplete ? "warn" : "success"
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function handleFieldElement(el) {
    const field = el.dataset.field;
    if (!field) return;
    if (el.dataset.scope === "pool") {
      if (field === "pool_note") state.poolNote = el.value;
      if (field === "pool_checked") state.poolChecked = el.checked;
      state.dirty = true;
      updateSaveStatus();
      if (field === "pool_checked") renderMain();
      return;
    }
    if (field === "annotation_note") state.editor.annotation_note = el.value;
    else if (field === "negative_reason") {
      state.editor.negative_reason = el.value || null;
      state.editor.annotation_note = state.editor.annotation_note || "";
    } else if (field === "relation_type") state.editor.relation_type = el.value;
    else if (field === "joint_support") state.editor.joint_support = el.checked;
    else if (field === "evidence_group_id") state.editor.evidence_group_id = el.value;
    state.dirty = true;
    updateSaveStatus();
  }

  async function handleClick(event) {
    const target = event.target.closest("[data-action]");
    if (!target) return;
    const action = target.dataset.action;
    if (action === "toggle-block") return;
    if (action === "toggle-guide") {
      state.guideOpen = !state.guideOpen;
      localStorage.setItem("tm_guide_open", state.guideOpen ? "1" : "0");
      document.body.classList.toggle("guide-open", state.guideOpen);
      renderTopbar();
      return;
    }
    if (action === "set-filter") {
      state.filter = target.dataset.filter;
      renderQueryRail();
      return;
    }
    if (action === "select-query") {
      if (!confirmDiscard()) return;
      state.currentQueryId = target.dataset.queryId;
      initQuerySelection();
      renderAll();
      return;
    }
    if (action === "select-doc") {
      if (!confirmDiscard()) return;
      state.currentDocId = target.dataset.docId;
      initEditorForDoc();
      renderMain();
      return;
    }
    if (action === "prev-doc" || action === "next-doc") {
      if (!confirmDiscard()) return;
      const query = currentQuery();
      const currentIndex = query.pool_document_ids.indexOf(state.currentDocId);
      const nextIndex = action === "prev-doc" ? currentIndex - 1 : currentIndex + 1;
      if (nextIndex < 0 || nextIndex >= query.pool_document_ids.length) return;
      state.currentDocId = query.pool_document_ids[nextIndex];
      initEditorForDoc();
      renderMain();
      return;
    }
    if (action === "set-grade") {
      const grade = Number(target.dataset.grade);
      state.editor.grade = grade;
      if (grade === 0) {
        state.editor.spans = [];
        state.editor.decision_polarity = "unknown";
        state.editor.relation_type = "none";
        state.editor.joint_support = false;
      }
      state.dirty = true;
      renderMain();
      return;
    }
    if (action === "set-polarity") {
      state.editor.decision_polarity = target.dataset.polarity;
      state.dirty = true;
      renderMain();
      return;
    }
    if (action === "clear-selection") {
      state.selectedBlocks = [];
      renderMain();
      return;
    }
    if (action === "add-span") {
      addSelectedSpan();
      return;
    }
    if (action === "remove-span") {
      const index = Number(target.dataset.index);
      state.editor.spans.splice(index, 1);
      state.dirty = true;
      renderMain();
      return;
    }
    if (action === "save-judgment") {
      await saveEditor();
      return;
    }
    if (action === "start-new") {
      state.editingGroupId = null;
      state.editor = emptyEditor();
      state.showNewForm = true;
      state.dirty = false;
      renderMain();
      return;
    }
    if (action === "cancel-edit") {
      state.editingGroupId = null;
      state.editor = emptyEditor();
      state.showNewForm = currentRows().length === 0;
      state.dirty = false;
      renderMain();
      return;
    }
    if (action === "edit-row") {
      loadRowForEdit(target.dataset.groupId);
      return;
    }
    if (action === "delete-row") {
      await deleteRow(target.dataset.groupId);
      return;
    }
    if (action === "save-pool-review") {
      await savePoolReview(target.dataset.status);
      return;
    }
    if (action === "review-accept-doc") {
      await reviewAcceptDoc(target.dataset.sourceRole);
      return;
    }
    if (action === "review-accept-query") {
      await reviewAcceptQuery(
        target.dataset.sourceRole,
        target.dataset.onlyAgreed === "true"
      );
      return;
    }
    if (action === "review-accept-pool") {
      await reviewAcceptPool(target.dataset.sourceRole);
      return;
    }
    if (action === "refresh") {
      if (state.mode === "reviewer") await refreshReviewWorkspace();
      return;
    }
    if (action === "export-json") {
      await exportJson();
    }
  }

  function handleChange(event) {
    const el = event.target;
    if (el.matches('input[type="checkbox"][data-action="toggle-block"]')) {
      const page = Number(el.dataset.page);
      const blockId = el.dataset.blockId;
      const exists = state.selectedBlocks.some(
        (item) => item.page_number === page && item.block_id === blockId
      );
      if (el.checked && !exists) {
        state.selectedBlocks.push({ page_number: page, block_id: blockId });
      } else if (!el.checked) {
        state.selectedBlocks = state.selectedBlocks.filter(
          (item) => !(item.page_number === page && item.block_id === blockId)
        );
      }
      el.closest(".block-card")?.classList.toggle("selected", el.checked);
      selectionValidAndUpdate();
      return;
    }
    const fieldEl = el.closest("[data-field]");
    if (fieldEl) handleFieldElement(fieldEl);
  }

  function handleInput(event) {
    const el = event.target;
    if (el.matches('input[type="checkbox"]')) return;
    if (el.tagName === "SELECT") return;
    const fieldEl = el.closest("[data-field]");
    if (fieldEl) handleFieldElement(fieldEl);
  }

  async function bootWithToken() {
    showView("loadingView");
    try {
      const session = await api("/api/session");
      state.session = session;
      state.role = session.role;
      state.mode = session.role === "reviewer" ? "reviewer" : "annotator";
      if (state.mode === "annotator") {
        const workspace = await api("/api/workspace");
        applyWorkspace(workspace);
      } else {
        const workspace = await api("/api/review/workspace");
        applyReviewWorkspace(workspace);
      }
      const savedGuide = localStorage.getItem("tm_guide_open");
      if (savedGuide !== null) state.guideOpen = savedGuide === "1";
      else state.guideOpen = window.innerWidth >= 1360;
      state.filter = "all";
      state.currentQueryId = chooseInitialQuery();
      initQuerySelection();
      showView("appView");
      renderAll();
    } catch (err) {
      if (!loginVisible()) showLogin(err.message);
    }
  }

  function bindEvents() {
    $("#loginForm")?.addEventListener("submit", async (event) => {
      event.preventDefault();
      const raw = $("#tokenInput")?.value || "";
      const token = extractToken(raw);
      if (!token) {
        showLogin("请粘贴访问链接或 token");
        return;
      }
      state.token = token;
      localStorage.setItem("tm_annotation_token", token);
      await bootWithToken();
    });
    document.addEventListener("click", handleClick);
    document.addEventListener("change", handleChange);
    document.addEventListener("input", handleInput);
    window.addEventListener("beforeunload", (event) => {
      if (state.dirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    });
  }

  async function init() {
    bindEvents();
    const params = new URLSearchParams(window.location.search);
    const urlToken = params.get("token");
    if (urlToken) {
      state.token = extractToken(urlToken);
      localStorage.setItem("tm_annotation_token", state.token);
    } else {
      state.token = localStorage.getItem("tm_annotation_token") || "";
    }
    if (!state.token) {
      showLogin();
      return;
    }
    await bootWithToken();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
