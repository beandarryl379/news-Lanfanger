/* A股财经情报看板 · 前端逻辑（原生 JS，无外部依赖） */
(function () {
  "use strict";

  const TABS = ["important", "morning", "evening", "all"];
  const TAB_LABELS = {
    important: "今日重要",
    morning: "早报",
    evening: "晚报",
    all: "全部资讯",
  };
  const DIRECTION_CLASS = {
    "利好": "positive",
    "利空": "negative",
    "中性": "neutral",
    "混合": "mixed",
  };
  const PAGE_SIZE = 12;

  const state = {
    data: null,
    tab: "important",
    q: "",
    direction: "",
    industry: "",
    sector: "",
    stock: "",
    limit: PAGE_SIZE,
    expanded: new Set(),
    filtersOpen: false,
  };

  const els = {};
  let searchTimer = null;
  let toastTimer = null;

  /* ---------- 工具函数 ---------- */

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(value) {
    const raw = String(value || "").trim();
    if (!raw) return "";
    try {
      const parsed = new URL(raw, window.location.href);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") return parsed.href;
    } catch (err) {
      /* 非法链接直接忽略 */
    }
    return "";
  }

  const dtfFull = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });

  function dateParts(value) {
    if (!value) return null;
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return null;
    const parts = {};
    for (const part of dtfFull.formatToParts(date)) {
      if (part.type !== "literal") parts[part.type] = part.value;
    }
    return parts;
  }

  function formatFull(value) {
    const p = dateParts(value);
    if (!p) return "时间未知";
    return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`;
  }

  function formatShort(value) {
    const p = dateParts(value);
    if (!p) return "时间未知";
    return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
  }

  function showToast(message) {
    if (!els.toast) return;
    els.toast.textContent = message;
    els.toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => els.toast.classList.remove("is-visible"), 2400);
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (err) {
        /* 继续尝试兼容方案 */
      }
    }
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.left = "-9999px";
      area.style.top = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(area);
      return ok;
    } catch (err) {
      return false;
    }
  }

  function clampInt(value, min, max, fallback) {
    const num = Number.parseInt(value, 10);
    if (Number.isNaN(num)) return fallback;
    return Math.min(max, Math.max(min, num));
  }

  /* ---------- 数据读取与栏目 ---------- */

  function baseItems(tab) {
    const data = state.data || {};
    if (tab === "important") {
      const top = Array.isArray(data.today_top) ? data.today_top : [];
      if (top.length) return { items: top, fallback: false };
      const featured = Array.isArray(data.featured) ? data.featured : [];
      return {
        items: featured.length ? featured : (data.analyses || []).slice(0, 6),
        fallback: true,
      };
    }
    if (tab === "morning" || tab === "evening") {
      const digest = (data.digests || {})[tab] || {};
      return { items: Array.isArray(digest.items) ? digest.items : [], fallback: false };
    }
    return { items: Array.isArray(data.analyses) ? data.analyses : [], fallback: false };
  }

  function activeFilterCount() {
    return ["q", "direction", "industry", "sector", "stock"].filter((key) => Boolean(state[key])).length;
  }

  function currentHaystack(item) {
    const stocks = (item.stocks || []).map((s) => `${s.name || ""} ${s.code || ""}`);
    const sources = (item.sources || []).map((s) => s.source_name || "");
    return [
      item.title,
      item.core_fact,
      item.logic,
      item.risks,
      item.direction,
      (item.industries || []).join(" "),
      (item.sectors || []).join(" "),
      (item.source_names || []).join(" "),
      item.source,
      ...stocks,
      ...sources,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
  }

  function matchesFilters(item) {
    if (state.direction && item.direction !== state.direction) return false;
    if (state.industry && !(item.industries || []).includes(state.industry)) return false;
    if (state.sector && !(item.sectors || []).includes(state.sector)) return false;
    if (state.stock && !(item.stocks || []).some((s) => String(s.code) === String(state.stock))) {
      return false;
    }
    if (state.q) {
      const tokens = state.q.toLowerCase().split(/\s+/).filter(Boolean);
      if (tokens.length) {
        const haystack = currentHaystack(item);
        if (!tokens.every((token) => haystack.includes(token))) return false;
      }
    }
    return true;
  }

  function filteredItems(tab) {
    const base = baseItems(tab);
    return {
      items: base.items.filter(matchesFilters),
      total: base.items.length,
      fallback: base.fallback,
    };
  }

  /* ---------- 渲染：顶部统计与信源 ---------- */

  function renderHeaderSummary() {
    const data = state.data || {};
    const meta = data.meta || {};
    const analyses = Array.isArray(data.analyses) ? data.analyses : [];
    const top = Array.isArray(data.today_top) ? data.today_top : [];
    const featured = Array.isArray(data.featured) ? data.featured : [];
    const importantCount = top.length || featured.length || 0;
    const directions = data.directions || {};

    els.statImportant.textContent = String(importantCount);
    els.statPositive.textContent = String(Number(directions["利好"] || 0));
    els.statNegative.textContent = String(Number(directions["利空"] || 0));

    const aiCount = Number(meta.ai_count || 0);
    const totalCount = Number(meta.total_analyses || analyses.length || 0);
    els.statCoverage.textContent = totalCount ? `${aiCount}/${totalCount}` : "—";
    els.statCoverageNote.textContent = aiCount > 0
      ? "AI 深度解读 / 全部资讯"
      : "规则摘要模式 / 全部资讯";

    const updatedAt = meta.data_updated_at || meta.generated_at || "";
    const status = meta.last_run_status || "";
    const statusClass = status === "ok" ? "" : status === "failed" ? " status-dot--bad" : " status-dot--warn";
    els.updateChip.innerHTML = updatedAt
      ? `<span class="status-dot${statusClass}"></span>数据更新于 ${esc(formatFull(updatedAt))}`
      : `<span class="status-dot status-dot--warn"></span>暂无成功更新记录`;
    els.updateChip.title = meta.last_checked_at
      ? `最近一次检查：${formatFull(meta.last_checked_at)}（北京时间）`
      : "北京时间";

    const totalArticles = Number(meta.total_articles || 0);
    const totalEvents = Number(meta.total_events || 0);
    els.footerMeta.textContent = updatedAt
      ? `数据更新于 ${formatFull(updatedAt)}（北京时间） · 共收录 ${totalArticles} 篇资讯，聚类为 ${totalEvents} 个事件。`
      : "资讯聚合与解读工具，所有时间均为北京时间。";
    const pushStatus = meta.last_push_status || "";
    const pushLabels = { sent: "成功", partial: "部分成功", failed: "失败", skipped: "已跳过" };
    if (pushStatus) {
      const pushAt = pushStatus !== "skipped" && meta.last_push_at
        ? `（${formatFull(meta.last_push_at)}）` : "";
      els.footerMeta.textContent += ` · 企业微信最近推送：${pushLabels[pushStatus] || pushStatus}${pushAt}`;
    }

    if (data.disclaimer) {
      els.globalDisclaimer.innerHTML = `<strong>免责声明：</strong>${esc(data.disclaimer)}市场有风险，决策需独立判断。`;
    }

    renderSources();
  }

  function renderSources() {
    const data = state.data || {};
    const sources = Array.isArray(data.sources) ? data.sources.slice() : [];
    const stateLabels = {
      ok: "正常",
      empty: "无新内容",
      failed: "抓取失败",
      disabled: "未启用",
    };
    const stateRank = { ok: 0, empty: 1, failed: 2, disabled: 3 };
    const categoryLabels = {
      official: "官方",
      domestic: "国内财经",
      global: "全球",
      disclosure: "公司公告",
      institution: "机构",
    };
    sources.sort((a, b) => (stateRank[a.status] == null ? 4 : stateRank[a.status]) - (stateRank[b.status] == null ? 4 : stateRank[b.status]));

    const active = sources.filter((s) => s.status !== "disabled");
    const healthy = sources.filter((s) => s.status === "ok").length;
    const failed = sources.filter((s) => s.status === "failed").length;
    const lastAttempt = data.meta && data.meta.last_checked_at ? formatShort(data.meta.last_checked_at) : "";
    els.sourcesSummary.textContent = active.length
      ? `${active.length} 个启用信源 · ${healthy} 个正常 · ${failed} 个失败${lastAttempt ? ` · 检查于 ${lastAttempt}` : ""}`
      : "查看本次抓取结果与数据来源";

    if (!sources.length) {
      els.sourcesGrid.innerHTML = `<div class="source-card"><span class="source-meta">暂无信源状态信息。</span></div>`;
      return;
    }

    els.sourcesGrid.innerHTML = sources.map((source) => {
      const status = stateLabels[source.status] ? source.status : "empty";
      const label = stateLabels[status];
      const name = source.name || source.id || "未命名信源";
      const category = categoryLabels[source.category] || source.category || "信源";
      const counts = [];
      if (source.fetched != null) counts.push(`抓取 ${Number(source.fetched) || 0}`);
      if (source.kept != null) counts.push(`入选 ${Number(source.kept) || 0}`);
      const metaParts = [category, ...counts];
      if (source.last_success_at) metaParts.push(`上次成功 ${formatShort(source.last_success_at)}`);
      const errorHtml = source.status === "failed" && source.error
        ? `<span class="source-error" title="${esc(source.error)}">${esc(source.error)}</span>`
        : "";
      return `
        <div class="source-card${status === "disabled" ? " source-card--off" : ""}">
          <div class="source-top">
            <strong title="${esc(name)}">${esc(name)}</strong>
            <span class="source-state source-state--${esc(status)}">${esc(label)}</span>
          </div>
          <span class="source-meta">${esc(metaParts.join(" · "))}</span>
          ${errorHtml}
        </div>`;
    }).join("");
  }

  /* ---------- 渲染：标签页、筛选控件 ---------- */

  function renderTabsAndFilters() {
    const data = state.data || {};
    const counts = {
      important: baseItems("important").items.length,
      morning: ((data.digests || {}).morning || {}).items ? data.digests.morning.items.length : 0,
      evening: ((data.digests || {}).evening || {}).items ? data.digests.evening.items.length : 0,
      all: (data.analyses || []).length,
    };
    els.tabs.querySelectorAll("[data-count]").forEach((node) => {
      const key = node.getAttribute("data-count");
      node.textContent = String(counts[key] || 0);
    });

    els.tabs.querySelectorAll(".tab").forEach((tab) => {
      const selected = tab.getAttribute("data-tab") === state.tab;
      tab.classList.toggle("is-active", selected);
      tab.setAttribute("aria-selected", selected ? "true" : "false");
      tab.setAttribute("tabindex", selected ? "0" : "-1");
    });

    const filterCount = activeFilterCount();
    els.filterCount.textContent = String(filterCount);
    els.filterCount.hidden = filterCount === 0;
    els.clearFilters.hidden = filterCount === 0;
    els.toolbar.classList.toggle("filters-open", state.filtersOpen);
    els.filterToggle.setAttribute("aria-expanded", state.filtersOpen ? "true" : "false");

    els.searchInput.value = state.q;
    els.directionFilter.value = state.direction;
    els.industryFilter.value = state.industry;
    els.sectorFilter.value = state.sector;
    els.stockFilter.value = state.stock;
    renderActiveFilterChips();
  }

  function renderActiveFilterChips() {
    const chips = [];
    const add = (key, label, value) => {
      if (!value) return;
      chips.push(`
        <span class="filter-chip"><b>${esc(label)}：</b>${esc(value)}
          <button type="button" data-clear="${esc(key)}" aria-label="移除${esc(label)}筛选">×</button>
        </span>`);
    };
    add("q", "关键词", state.q);
    add("direction", "方向", state.direction);
    add("industry", "行业", state.industry);
    add("sector", "板块", state.sector);
    if (state.stock) {
      const stock = (state.data.stocks || []).find((s) => String(s.code) === String(state.stock));
      add("stock", "个股", stock ? `${stock.name} ${stock.code}` : state.stock);
    }
    els.activeFilters.innerHTML = chips.join("");
  }

  function populateFilters() {
    const data = state.data || {};
    const industries = Array.isArray(data.industries) ? data.industries.map((x) => x.name) : [];
    const sectors = Array.from(
      new Set((data.analyses || []).flatMap((item) => item.sectors || []))
    ).sort((a, b) => a.localeCompare(b, "zh-CN"));
    const stocks = Array.isArray(data.stocks) ? data.stocks.slice() : [];

    els.industryFilter.innerHTML = `<option value="">全部行业</option>` +
      industries.map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join("");
    els.sectorFilter.innerHTML = `<option value="">全部板块</option>` +
      sectors.map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join("");
    els.stockFilter.innerHTML = `<option value="">全部个股</option>` +
      stocks.map((s) => `<option value="${esc(s.code)}">${esc(s.name)} · ${esc(s.code)}</option>`).join("");

    // 分享链接里的筛选值可能已经不存在，回退为“全部”
    if (state.industry && !industries.includes(state.industry)) state.industry = "";
    if (state.sector && !sectors.includes(state.sector)) state.sector = "";
    if (state.stock && !stocks.some((s) => String(s.code) === String(state.stock))) state.stock = "";
    if (state.direction && !DIRECTION_CLASS[state.direction]) state.direction = "";
    if (!TABS.includes(state.tab)) state.tab = "important";
  }

  /* ---------- 渲染：内容标题与说明 ---------- */

  function renderContentHead(info) {
    const data = state.data || {};
    const meta = data.meta || {};
    const filterCount = activeFilterCount();
    let title = "今日重要";
    let sub = "按政策层级、信源权威与市场影响综合排序，聚焦最值得关注的变化。";
    let pills = [];
    const digest = (data.digests || {})[state.tab];

    if (state.tab === "morning" || state.tab === "evening") {
      title = `${TAB_LABELS[state.tab]}精选`;
      if (digest) {
        sub = `覆盖 ${formatShort(digest.window_start)} 至 ${formatShort(digest.window_end)}（北京时间），取重要度靠前的资讯按行业分组。`;
        pills = [
          `<span class="meta-pill meta-pill--accent">时间窗 ${esc(formatShort(digest.window_start))} → ${esc(formatShort(digest.window_end))}</span>`,
          `<span class="meta-pill">窗口内 ${Number(digest.window_count || 0)} 条 · 精选 ${(digest.items || []).length} 条</span>`,
        ];
        if (filterCount) {
          pills.push(`<span class="meta-pill">筛选后 ${info.items.length} 条</span>`);
        }
      } else {
        sub = "该时段暂无可用早晚报数据。";
      }
    } else if (state.tab === "all") {
      title = "全部资讯";
      sub = `保留最近 ${Number(meta.retention_days || 30)} 天的资讯与解读，按重要度综合排序。`;
      pills = [
        `<span class="meta-pill">${filterCount ? `筛选后 ${info.items.length} / 全部 ${info.total}` : `共 ${info.total} 条`}</span>`,
      ];
    } else {
      pills = [`<span class="meta-pill">${filterCount ? `筛选后 ${info.items.length} / 全部 ${info.total}` : `共 ${info.total} 条`}</span>`];
    }

    if (filterCount) {
      pills.push(`<span class="meta-pill meta-pill--accent">已应用 ${filterCount} 项筛选</span>`);
    }

    els.contentHead.innerHTML = `
      <div>
        <h2 class="content-title">${esc(title)}</h2>
        <p class="content-sub">${esc(sub)}</p>
      </div>
      <div class="digest-meta">${pills.join("")}</div>`;
  }

  function buildNotices(info) {
    const data = state.data || {};
    const meta = data.meta || {};
    const notices = [];
    const icon = `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v5"/><path d="M12 16.5v.01"/></svg>`;

    if (!meta.ai_enabled) {
      notices.push(notice(icon, "当前为规则摘要模式：尚未配置 DeepSeek API Key，AI 深度解读将在配置后自动启用；下列解读由关键词规则生成，仅供快速浏览。"));
    } else if (meta.rule_count > 0) {
      notices.push(notice(icon, `本期有 ${Number(meta.rule_count)} 条资讯使用规则摘要兜底（可能是 AI 本轮额度未覆盖或输出校验未通过），其余为 AI 深度解读。`));
    }
    if (state.tab === "important" && info.fallback) {
      notices.push(notice(icon, "今日重要暂无新内容，以下展示近期精选；你可以切换到「全部资讯」查看更多。"));
    }
    if ((state.tab === "morning" || state.tab === "evening") && data.digests && data.digests[state.tab]) {
      const digest = data.digests[state.tab];
      if (digest.complete === false) {
        notices.push(notice(icon, "当前展示的是最近一个已结束的早/晚报窗口，新一期内容将在对应时间点更新后生成。"));
      }
    }
    if (meta.last_run_status === "failed") {
      notices.push(notice(icon, "最近一次更新失败，以下展示上次成功保存的数据；抓取恢复后会自动替换。"));
    }
    return notices.map((text) => `<div class="notice">${icon}<span>${esc(text)}</span></div>`).join("");
  }

  function notice(_icon, text) {
    return text;
  }

  /* ---------- 渲染：资讯卡片 ---------- */

  function impactBars(level) {
    let html = `<span class="impact-bars" aria-hidden="true">`;
    for (let i = 1; i <= 5; i += 1) {
      html += `<i class="${i <= level ? "on" : ""}"></i>`;
    }
    return html + "</span>";
  }

  function stockChips(stocks) {
    const list = Array.isArray(stocks) ? stocks : [];
    if (!list.length) return `<span class="stock-none">未明确对应个股</span>`;
    return list.slice(0, 3).map((stock) => {
      const name = stock.name || "未命名";
      const code = stock.code || "";
      return `<span class="stock-chip">${esc(name)}${code ? `<code>${esc(code)}</code>` : ""}</span>`;
    }).join("") + (list.length > 3 ? `<span class="stock-chip stock-chip--more">+${list.length - 3}</span>` : "");
  }

  function renderCard(item, options) {
    const lead = Boolean(options && options.lead);
    const id = String(item.id || item.event_cluster_id || "");
    const open = state.expanded.has(id);
    const direction = DIRECTION_CLASS[item.direction] ? item.direction : "中性";
    const dirClass = DIRECTION_CLASS[direction];
    const importance = clampInt(item.importance, 1, 5, 3);
    const industries = Array.isArray(item.industries) ? item.industries.filter(Boolean) : [];
    const sectors = Array.isArray(item.sectors) ? item.sectors.filter(Boolean) : [];
    const stocks = Array.isArray(item.stocks) ? item.stocks : [];
    const sourceNames = Array.isArray(item.source_names) && item.source_names.length
      ? item.source_names.filter(Boolean)
      : (item.source ? [item.source] : []);
    const sourceShort = sourceNames.length
      ? sourceNames.slice(0, 2).join(" · ") + (sourceNames.length > 2 ? ` 等 ${sourceNames.length} 家` : "")
      : "来源未注明";
    const primaryUrl = safeUrl(item.url);
    const published = item.published_at || "";
    const isAI = item.analysis_mode === "ai";
    const modeTag = isAI
      ? `<span class="mode-tag mode-tag--ai">AI 解读</span>`
      : `<span class="mode-tag" title="当前为规则摘要，非 AI 深度解读">规则摘要</span>`;

    const tagHtml = [
      ...industries.map((name) => `<span class="tag tag--industry">${esc(name)}</span>`),
      ...sectors.map((name) => `<span class="tag tag--sector">${esc(name)}</span>`),
    ].join("");

    const sources = Array.isArray(item.sources) && item.sources.length
      ? item.sources
      : [{ source_name: item.source || "原文", title: item.title || "", url: primaryUrl, published_at: published }];

    const stocksDetail = stocks.length
      ? `<div class="stock-detail-list">${stocks.map((stock) => {
          const name = stock.name || "未命名";
          const code = stock.code || "";
          const reason = stock.reason || "资讯提及该公司，具体影响需结合基本面判断。";
          const confidence = stock.confidence ? `置信度 ${stock.confidence}` : "置信度未注明";
          return `
            <div class="stock-detail-item">
              <div class="stock-detail-head">
                <strong>${esc(name)}</strong>
                ${code ? `<code>${esc(code)}</code>` : ""}
                <span class="conf-tag">${esc(confidence)}</span>
              </div>
              <p>${esc(reason)}</p>
            </div>`;
        }).join("")}</div>`
      : `<p>未明确对应个股。本资讯未提及或无法强关联到具体上市公司，不强行推荐。</p>`;

    const sourceLinks = sources.map((source) => {
      const url = safeUrl(source.url);
      const label = source.source_name || source.source || "来源";
      const title = source.title || item.title || "查看原文";
      const time = source.published_at ? formatShort(source.published_at) : "";
      const nameHtml = url
        ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer"><span>${esc(label)} · ${esc(title)}</span><span>原文 ↗</span></a>`
        : `<span class="source-detail-list"><span>${esc(label)} · ${esc(title)}</span></span>`;
      return `<li>${nameHtml}${time ? `<small>${esc(time)}</small>` : ""}</li>`;
    }).join("");

    const detail =
      `<div class="detail-metrics">` +
        `<span>影响强度 <b>${esc(item.strength || "未注明")}</b></span>` +
        `<span>分析置信度 <b>${esc(item.confidence || "未注明")}</b></span>` +
        `<span>重要度 <b>${importance}/5</b></span>` +
      `</div>` +
      `<div class="detail-block logic-block"><h4>传导逻辑</h4><p>${esc(item.logic || "暂无解读，请以原始资讯为准。")}</p></div>` +
      `<div class="detail-block"><h4>关联个股与理由</h4>${stocksDetail}</div>` +
      `<div class="detail-block risk-block"><h4>风险与利空方向</h4><p>${esc(item.risks || "需关注事件进展、政策落地节奏及市场预期变化。")}</p></div>` +
      `<div class="detail-block"><h4>信息来源（${sources.length}）</h4><ul class="source-detail-list">${sourceLinks}</ul></div>` +
      `<p class="inline-disclaimer">${esc(item.disclaimer || "本内容仅供信息参考，不构成投资建议。")}</p>`;

    const originalBtn = primaryUrl
      ? `<a class="original-link" href="${esc(primaryUrl)}" target="_blank" rel="noopener noreferrer">阅读原文 ↗</a>`
      : "";

    return `
      <article class="card${lead ? " card--lead" : ""}${open ? " is-open" : ""}" data-id="${esc(id)}" data-dir="${esc(dirClass)}">
        <div class="card-top">
          <span class="pill pill--${esc(dirClass)}">${esc(direction)}</span>
          <span class="importance" data-level="${importance}" title="重要度 ${importance}/5">${impactBars(importance)}重要度 <b>${importance}</b></span>
          ${modeTag}
          <span class="card-source-time" title="发布时间（北京时间）">${esc(formatShort(published))}</span>
        </div>
        <h3 class="card-title">
          <button class="card-title-btn" type="button" data-action="toggle" data-id="${esc(id)}" aria-expanded="${open ? "true" : "false"}" aria-controls="detail-${esc(id)}">${esc(item.title || "未命名资讯")}</button>
        </h3>
        <p class="core-fact"><span class="fact-label">核心事实</span>${esc(item.core_fact || "暂无摘要")}</p>
        ${tagHtml ? `<div class="tag-row">${tagHtml}</div>` : ""}
        <div class="stock-row"><span>关联个股</span>${stockChips(stocks)}</div>
        <div class="card-meta">
          <span>来源：${esc(sourceShort)}</span>
          <span class="sep">·</span>
          <time datetime="${esc(published)}">${esc(formatShort(published))}</time>
        </div>
        <div class="card-actions">
          <button class="detail-toggle" type="button" data-action="toggle" data-id="${esc(id)}" aria-expanded="${open ? "true" : "false"}" aria-controls="detail-${esc(id)}">
            <span class="toggle-label">${open ? "收起解读" : isAI ? "查看 AI 解读" : "查看解读"}</span>
            <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>
          </button>
          ${originalBtn}
        </div>
        <div class="card-detail" id="detail-${esc(id)}" ${open ? "" : "hidden"}>${detail}</div>
      </article>`;
  }

  function emptyStateHtml(filtered) {
    const icon = `<span class="empty-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/><path d="M8 11h6"/></svg></span>`;
    const title = filtered ? "没有找到匹配的资讯" : "暂无资讯";
    const desc = filtered
      ? "试试更换关键词，或减少筛选条件。也可以清除全部筛选，查看完整内容。"
      : "当前时间窗内还没有可展示的内容，看板会在下一次自动更新后补充。";
    const btn = filtered
      ? `<button type="button" data-action="clear-filters">清除全部筛选</button>`
      : "";
    return `<div class="empty-state">${icon}<h3>${title}</h3><p>${desc}</p>${btn}</div>`;
  }

  function renderFeed(info) {
    const notices = buildNotices(info);
    let items = info.items.slice();
    if (state.tab === "all") {
      items = items.slice(0, state.limit);
      els.loadMoreWrap.hidden = info.items.length <= state.limit;
      els.loadMore.textContent = `加载更多资讯（剩余 ${Math.max(0, info.items.length - state.limit)} 条）`;
    } else {
      els.loadMoreWrap.hidden = true;
    }

    let body = "";
    if (!items.length) {
      body = emptyStateHtml(activeFilterCount() > 0);
    } else if (state.tab === "morning" || state.tab === "evening") {
      // 早/晚报按行业分组，同时保持组内重要度顺序；组按首次出现顺序排列。
      const groups = new Map();
      for (const item of items) {
        const key = (Array.isArray(item.industries) && item.industries[0]) || "宏观与政策";
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(item);
      }
      body = Array.from(groups.entries()).map(([name, list]) => {
        const headClass = name === "宏观与政策" ? "group-head group-head--macro" : "group-head";
        return `<div class="${headClass}"><h3>${esc(name)}</h3><span class="group-count">${list.length}</span></div>` +
          list.map((item) => renderCard(item, { lead: false })).join("");
      }).join("");
    } else if (state.tab === "important") {
      body = items.map((item, index) => renderCard(item, { lead: index === 0 })).join("");
    } else {
      body = items.map((item) => renderCard(item, { lead: false })).join("");
    }

    els.feed.innerHTML = notices + body;
    els.feed.setAttribute("aria-busy", "false");
  }

  /* ---------- 状态与 URL ---------- */

  function writeHash() {
    const params = new URLSearchParams();
    if (state.tab !== "important") params.set("tab", state.tab);
    if (state.q) params.set("q", state.q);
    if (state.direction) params.set("dir", state.direction);
    if (state.industry) params.set("industry", state.industry);
    if (state.sector) params.set("sector", state.sector);
    if (state.stock) params.set("stock", state.stock);
    const query = params.toString();
    const next = query ? `#${query}` : `${window.location.pathname}${window.location.search}`;
    try {
      window.history.replaceState(null, "", next);
    } catch (err) {
      /* 某些内嵌浏览器不允许修改地址，忽略即可 */
    }
  }

  function readHash() {
    try {
      const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
      if (TABS.includes(params.get("tab"))) state.tab = params.get("tab");
      state.q = (params.get("q") || "").slice(0, 100);
      state.direction = params.get("dir") || "";
      state.industry = params.get("industry") || "";
      state.sector = params.get("sector") || "";
      state.stock = params.get("stock") || "";
    } catch (err) {
      /* 忽略损坏的分享链接 */
    }
  }

  function resetLimit() {
    state.limit = PAGE_SIZE;
  }

  function clearAllFilters() {
    state.q = "";
    state.direction = "";
    state.industry = "";
    state.sector = "";
    state.stock = "";
    resetLimit();
  }

  function render() {
    if (!state.data) return;
    renderTabsAndFilters();
    const info = filteredItems(state.tab);
    renderContentHead(info);
    renderFeed(info);
    writeHash();
  }

  /* ---------- 交互事件 ---------- */

  function toggleCard(id) {
    const cards = els.feed.querySelectorAll(".card");
    let card = null;
    for (const node of cards) {
      if (node.getAttribute("data-id") === id) {
        card = node;
        break;
      }
    }
    if (!card) return;
    const detail = card.querySelector(".card-detail");
    const isOpen = card.classList.contains("is-open");
    const next = !isOpen;
    card.classList.toggle("is-open", next);
    if (detail) detail.hidden = !next;
    card.querySelectorAll('[data-action="toggle"]').forEach((btn) => {
      btn.setAttribute("aria-expanded", next ? "true" : "false");
    });
    const label = card.querySelector(".toggle-label");
    if (label) {
      const isAI = Boolean(card.querySelector(".mode-tag--ai"));
      label.textContent = next ? "收起解读" : isAI ? "查看 AI 解读" : "查看解读";
    }
    if (next) {
      state.expanded.add(id);
      // 展开后如果卡片底部被视口裁切，轻微滚动使其可见
      if (detail) {
        window.setTimeout(() => {
          const rect = detail.getBoundingClientRect();
          if (rect.bottom > window.innerHeight && rect.top < window.innerHeight) {
            const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
            card.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
          }
        }, 40);
      }
    } else {
      state.expanded.delete(id);
    }
  }

  function bindEvents() {
    els.searchInput.addEventListener("input", () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(() => {
        state.q = els.searchInput.value.trim();
        resetLimit();
        render();
      }, 120);
    });

    const selectMap = {
      directionFilter: "direction",
      industryFilter: "industry",
      sectorFilter: "sector",
      stockFilter: "stock",
    };
    Object.entries(selectMap).forEach(([elementKey, stateKey]) => {
      els[elementKey].addEventListener("change", () => {
        state[stateKey] = els[elementKey].value;
        resetLimit();
        render();
      });
    });

    els.tabs.addEventListener("click", (event) => {
      const tab = event.target.closest(".tab");
      if (!tab) return;
      const next = tab.getAttribute("data-tab");
      if (!TABS.includes(next) || next === state.tab) return;
      state.tab = next;
      resetLimit();
      render();
      const anchor = els.tabs.getBoundingClientRect().top + window.scrollY - 76;
      if (window.scrollY > anchor) {
        const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        window.scrollTo({ top: anchor, behavior: reduced ? "auto" : "smooth" });
      }
    });

    // 键盘左右方向键切换标签
    els.tabs.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
      const currentIndex = TABS.indexOf(state.tab);
      const delta = event.key === "ArrowRight" ? 1 : -1;
      const nextIndex = (currentIndex + delta + TABS.length) % TABS.length;
      const nextTab = els.tabs.querySelector(`[data-tab="${TABS[nextIndex]}"]`);
      if (nextTab) {
        nextTab.focus();
        nextTab.click();
      }
    });

    els.filterToggle.addEventListener("click", () => {
      state.filtersOpen = !state.filtersOpen;
      els.toolbar.classList.toggle("filters-open", state.filtersOpen);
      els.filterToggle.setAttribute("aria-expanded", state.filtersOpen ? "true" : "false");
    });

    els.clearFilters.addEventListener("click", () => {
      clearAllFilters();
      render();
    });

    els.activeFilters.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-clear]");
      if (!btn) return;
      const key = btn.getAttribute("data-clear");
      if (key in state) state[key] = "";
      resetLimit();
      render();
    });

    els.feed.addEventListener("click", (event) => {
      const actionNode = event.target.closest("[data-action]");
      if (!actionNode) return;
      const action = actionNode.getAttribute("data-action");
      if (action === "toggle") {
        event.preventDefault();
        toggleCard(actionNode.getAttribute("data-id"));
      } else if (action === "clear-filters") {
        clearAllFilters();
        render();
      }
    });

    els.loadMore.addEventListener("click", () => {
      state.limit += PAGE_SIZE;
      render();
      // 保持在原按钮附近，而不是跳回顶部
      const newButton = els.loadMore;
      if (newButton) {
        const rect = newButton.getBoundingClientRect();
        if (rect.top > window.innerHeight) {
          const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
          newButton.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
        }
      }
    });

    const retry = document.getElementById("retryBtn");
    if (retry) retry.addEventListener("click", () => loadData(true));

    els.shareBtn.addEventListener("click", async () => {
      const ok = await copyText(window.location.href);
      showToast(ok ? "看板链接已复制，可以直接发给别人" : "复制失败，请手动复制浏览器地址栏链接");
    });

    document.addEventListener("keydown", (event) => {
      const target = event.target;
      const typing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable);
      if (event.key === "/" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        els.searchInput.focus();
      }
      if (event.key === "Escape" && target === els.searchInput) {
        els.searchInput.blur();
      }
    });

    window.addEventListener("scroll", () => {
      els.toTop.classList.toggle("is-visible", window.scrollY > 560);
    }, { passive: true });

    els.toTop.addEventListener("click", () => {
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
    });
  }

  /* ---------- 加载与错误兜底 ---------- */

  function renderLoadError() {
    els.contentHead.innerHTML = "";
    els.loadMoreWrap.hidden = true;
    els.feed.setAttribute("aria-busy", "false");
    els.feed.innerHTML = `
      <div class="empty-state">
        <span class="empty-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9 2.4 18a1.8 1.8 0 0 0 1.6 2.7h16a1.8 1.8 0 0 0 1.6-2.7L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>
        </span>
        <h3>看板数据暂时无法读取</h3>
        <p>请稍后重试，或确认 data.json 已随站点一起发布。如果正在本地打开网页，请通过本地服务访问，而不是直接双击 HTML 文件。</p>
        <button type="button" id="retryBtn">重新加载</button>
      </div>`;
    const retry = document.getElementById("retryBtn");
    if (retry) retry.addEventListener("click", () => loadData(true));
  }

  async function loadData(showSkeleton) {
    if (showSkeleton) {
      els.feed.setAttribute("aria-busy", "true");
      els.contentHead.innerHTML = "";
      els.loadMoreWrap.hidden = true;
      els.feed.innerHTML = `
        <div class="loading-grid" aria-label="正在加载">
          <div class="skeleton skeleton--hero"></div>
          <div class="skeleton"></div>
          <div class="skeleton"></div>
          <div class="skeleton"></div>
        </div>`;
    }
    try {
      const response = await fetch(`data.json?ts=${Date.now()}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (!data || typeof data !== "object" || !data.meta || !Array.isArray(data.analyses)) {
        throw new Error("数据格式不正确");
      }
      state.data = data;
      populateFilters();
      renderHeaderSummary();
      render();
    } catch (err) {
      if (state.data) {
        render();
        showToast("刷新失败，继续展示上次加载的内容");
      } else {
        renderLoadError();
      }
    } finally {
      els.feed.setAttribute("aria-busy", "false");
    }
  }

  function cacheElements() {
    const ids = {
      feed: "feed",
      contentHead: "contentHead",
      loadMore: "loadMore",
      loadMoreWrap: "loadMoreWrap",
      tabs: "tabs",
      searchInput: "searchInput",
      directionFilter: "directionFilter",
      industryFilter: "industryFilter",
      sectorFilter: "sectorFilter",
      stockFilter: "stockFilter",
      clearFilters: "clearFilters",
      activeFilters: "activeFilters",
      filterToggle: "filterToggle",
      filterCount: "filterCount",
      toolbar: null,
      statImportant: "statImportant",
      statPositive: "statPositive",
      statNegative: "statNegative",
      statCoverage: "statCoverage",
      statCoverageNote: "statCoverageNote",
      updateChip: "updateChip",
      footerMeta: "footerMeta",
      globalDisclaimer: "globalDisclaimer",
      sourcesSummary: "sourcesSummary",
      sourcesGrid: "sourcesGrid",
      shareBtn: "shareBtn",
      toast: "toast",
      toTop: "toTop",
    };
    for (const [key, id] of Object.entries(ids)) {
      els[key] = id ? document.getElementById(id) : null;
    }
    els.toolbar = document.querySelector(".toolbar");
    els.toolbar = els.toolbar || document.querySelector(".filter-panel");
  }

  function init() {
    cacheElements();
    readHash();
    bindEvents();
    loadData(true);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
