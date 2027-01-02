(() => {
  "use strict";

  const DATA_FILE = "./data.json";
  const LEVELS = ["P0", "P1", "P2", "P3"];
  const LEVEL_LABELS = { P0: "极其重要", P1: "很重要", P2: "重要", P3: "一般" };
  const IMPACT_LABELS = { P0: "极强", P1: "很强", P2: "强", P3: "中等", P4: "一般", P5: "观察" };
  const IMPACT_ORDER = ["P0", "P1", "P2", "P3", "P4", "P5"];
  const REL_ORDER = ["极高", "高", "中", "低"];
  const DIRECTIONS = ["利好", "利空", "中性", "混合"];
  const TABS = [
    { key: "important", label: "今日重要" },
    { key: "domestic", label: "国内新闻" },
    { key: "international", label: "国际新闻" },
    { key: "table", label: "利好表格" },
  ];
  const TAB_INFO = {
    important: { sub: "综合政策层级、市场影响与信源权威度排序，聚焦值得关注的变化。" },
    domestic: { sub: "国内重大政策、行业进展、公司公告与官方发布，按综合影响力排序。" },
    international: { sub: "影响全球金融市场与 A 股风险偏好的海外重大事件。" },
  };
  const CATEGORY_LABELS = {
    domestic: "国内财经",
    official: "官方机构",
    global: "全球市场",
    disclosure: "公司公告",
  };
  const DEFAULT_DISCLAIMER = "本看板仅聚合公开财经资讯并由模型辅助解读，仅供信息参考，不构成任何投资建议。";
  const ICON_INFO = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M12 11v5M12 8h.01"></path></svg>';
  const ICON_EVENT = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l2.4 5.3 5.8.7-4.3 4 1.2 5.7L12 15.9 6.9 18.7 8.1 13 3.8 9l5.8-.7L12 3z"></path></svg>';
  const ICON_EMPTY = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="5" width="16" height="14" rx="2"></rect><path d="M8 9h8M8 13h5"></path></svg>';
  const MENU_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"></path></svg>';

  const state = {
    data: null,
    analyses: [],
    byId: new Map(),
    byDate: new Map(),
    today: "",
    defaultDate: "",
    selectedDate: "",
    tab: "important",
    query: "",
    industry: "",
    sectors: new Set(),
    stock: "",
    level: "",
    filtersOpen: false,
    allSectors: false,
    tableSector: "",
    tableImpact: "",
    tableRelevance: "",
    tableImportance: "important",
    tableSort: "impact",
    tableAll: false,
    openSheet: null,
    lastFocus: null,
  };

  const els = {};
  let searchTimer = 0;
  let isComposing = false;
  let sheetTimer = 0;

  /* ---------- Generic helpers ---------- */

  function isObj(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function normalizeUrl(value) {
    if (!value) return "";
    try {
      const url = new URL(String(value), window.location.href);
      if (url.protocol === "http:" || url.protocol === "https:") return url.href;
    } catch (_) {
      /* ignore malformed URLs */
    }
    return "";
  }

  function toDate(value) {
    if (!value) return null;
    const date = value instanceof Date ? value : new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function beijingParts(value, options) {
    const date = toDate(value);
    if (!date) return null;
    try {
      const formatter = new Intl.DateTimeFormat("zh-CN", Object.assign({ timeZone: "Asia/Shanghai" }, options));
      const out = {};
      for (const part of formatter.formatToParts(date)) out[part.type] = part.value;
      return out;
    } catch (_) {
      return null;
    }
  }

  function beijingDateKey(value) {
    const p = beijingParts(value, { year: "numeric", month: "2-digit", day: "2-digit" });
    return p ? `${p.year}-${p.month}-${p.day}` : "";
  }

  function formatFull(value) {
    const p = beijingParts(value, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    return p ? `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}` : "--";
  }

  function formatShort(value) {
    const p = beijingParts(value, { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    return p ? `${p.month}-${p.day} ${p.hour}:${p.minute}` : "--";
  }

  function timeValue(value) {
    const date = toDate(value);
    return date ? date.getTime() : 0;
  }

  function weekdayForDate(dateStr) {
    const date = toDate(`${dateStr}T12:00:00+08:00`);
    if (!date) return "";
    return ["周日", "周一", "周二", "周三", "周四", "周五", "周六"][date.getUTCDay()] || "";
  }

  function dateHuman(dateStr) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateStr || ""));
    if (!match) return String(dateStr || "");
    return `${Number(match[2])}月${Number(match[3])}日 ${weekdayForDate(dateStr)}`.trim();
  }

  function uniqueStrings(list) {
    const result = [];
    const seen = new Set();
    if (!Array.isArray(list)) return result;
    for (const raw of list) {
      const text = String(raw == null ? "" : raw).trim();
      if (text && !seen.has(text)) {
        seen.add(text);
        result.push(text);
      }
    }
    return result;
  }

  function uniqueById(items) {
    const out = [];
    const seen = new Set();
    for (const item of items) {
      if (!isObj(item)) continue;
      const id = String(item.id || "");
      if (!id || seen.has(id)) continue;
      seen.add(id);
      out.push(item);
    }
    return out;
  }

  function importanceOf(item) {
    const raw = String(item && item.importance_level ? item.importance_level : "").toUpperCase().trim();
    return LEVELS.includes(raw) ? raw : "P3";
  }

  function normalizeImpact(value) {
    const raw = String(value || "").toUpperCase().trim();
    return IMPACT_ORDER.includes(raw) ? raw : "P4";
  }

  function normalizeDirection(value) {
    const raw = String(value || "").trim();
    return DIRECTIONS.includes(raw) ? raw : "中性";
  }

  function normalizeSourceCategory(value) {
    const raw = String(value || "").trim().toLowerCase();
    return ["domestic", "official", "global", "disclosure"].includes(raw) ? raw : "domestic";
  }

  function normalizeStrength(value, fallback) {
    const raw = String(value == null ? "" : value).trim();
    if (["极强", "很强", "强", "中等", "中", "一般", "弱", "观察"].includes(raw)) return raw;
    if (raw.includes("极强")) return "极强";
    if (raw.includes("很强") || raw.includes("较高")) return "很强";
    if (raw.includes("强")) return "强";
    if (raw.includes("观察") || raw.includes("有限")) return "弱";
    if (raw.includes("弱") || raw.includes("低")) return "弱";
    if (raw.includes("中") || raw.includes("一般")) return "中";
    return fallback || "中";
  }

  function normalizeRelevance(value) {
    const raw = String(value || "").trim();
    if (REL_ORDER.includes(raw)) return raw;
    if (raw.includes("极高")) return "极高";
    if (raw.includes("较高") || raw === "很强") return "高";
    if (raw.includes("高")) return "高";
    if (raw.includes("低") || raw.includes("弱")) return "低";
    if (raw.includes("中")) return "中";
    return "低";
  }

  function normalizeConfidence(value) {
    const raw = String(value || "").trim();
    if (["高", "中", "低"].includes(raw)) return raw;
    if (raw.includes("高")) return "高";
    if (raw.includes("低")) return "低";
    if (raw.includes("中")) return "中";
    return "未标注";
  }

  function normalizeStocks(list) {
    if (!Array.isArray(list)) return [];
    const out = [];
    const seen = new Set();
    for (const stock of list) {
      if (!isObj(stock)) continue;
      const name = String(stock.name || "").trim();
      if (!name) continue;
      const code = String(stock.code || "").trim();
      const key = `${name}|${code}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({
        name,
        code,
        reason: String(stock.reason || "").trim(),
        confidence: normalizeConfidence(stock.confidence),
      });
    }
    return out;
  }

  function relationInfo(value) {
    const raw = normalizeRelevance(value);
    if (raw === "极高" || raw === "高") {
      return { text: `强相关（${raw}）`, cls: raw === "极高" ? "rel-extreme" : "rel-high" };
    }
    if (raw === "中") return { text: "中等（中）", cls: "rel-mid" };
    return { text: `弱相关（${raw}）`, cls: "rel-low" };
  }

  function isAiMode(item) {
    return Boolean(item) && item.analysis_mode === "ai" && item.is_degraded !== true;
  }

  function modeInfo(item) {
    return isAiMode(item)
      ? { text: "AI 深度解读", cls: "is-ai" }
      : { text: "规则摘要", cls: "is-rule" };
  }

  function collectSources(item) {
    const out = [];
    const seen = new Set();
    const add = (name, title, url, published) => {
      const sourceName = String(name || "").trim() || String(item.source || "").trim() || "公开来源";
      const sourceTitle = String(title || "").trim() || String(item.title || "").trim() || "查看原文";
      const sourceUrl = String(url || "").trim();
      const sourceTime = String(published || "").trim() || String(item.published_at || "").trim();
      const key = normalizeUrl(sourceUrl) || `${sourceName}|${sourceTitle}`;
      if (seen.has(key)) return;
      seen.add(key);
      out.push({ name: sourceName, title: sourceTitle, url: sourceUrl, published_at: sourceTime });
    };
    if (Array.isArray(item.sources)) {
      for (const source of item.sources) {
        if (!isObj(source)) continue;
        add(source.source_name || source.source || source.name, source.title, source.url, source.published_at);
      }
    }
    add(item.source, item.title, item.url, item.published_at);
    return out;
  }

  function sourceDisplay(item) {
    const names = uniqueStrings(item.source_names);
    const sources = collectSources(item);
    const count = Math.max(Number(item.source_count) || 0, names.length, sources.length);
    const base = item.source || names[0] || (sources[0] && sources[0].name) || "公开来源";
    return count > 1 ? `${base} 等${count}源` : base;
  }

  function verdictInfo(item) {
    const dir = normalizeDirection(item.direction);
    const sectorImpact = normalizeStrength(item.sector_impact != null ? item.sector_impact : item.strength, "中");
    const stockImpact = normalizeStrength(item.stock_impact, "弱");
    const strong = ["极强", "很强", "强"].includes(sectorImpact) || item.strength === "强";
    if (dir === "利好") {
      return {
        text: `${strong ? "强利好" : "利好"} · 行业影响${sectorImpact} · 个股影响${stockImpact}`,
        cls: "is-bull",
        strong,
      };
    }
    if (dir === "利空") {
      return {
        text: `${strong ? "强利空" : "利空"} · 行业影响${sectorImpact} · 个股影响${stockImpact}`,
        cls: "is-bear",
        strong,
      };
    }
    if (dir === "混合") {
      return { text: `混合影响 · 行业影响${sectorImpact} · 个股影响${stockImpact}`, cls: "is-mixed", strong: false };
    }
    return { text: `中性 · 行业影响${sectorImpact} · 个股影响${stockImpact}`, cls: "", strong: false };
  }

  function directionClass(dir) {
    if (dir === "利好") return "dir-bullish";
    if (dir === "利空") return "dir-bearish";
    if (dir === "混合") return "dir-mixed";
    return "dir-neutral";
  }

  function stockDirectory() {
    const directory = new Map();
    if (state.data && Array.isArray(state.data.stocks)) {
      for (const stock of state.data.stocks) {
        if (!isObj(stock) || !stock.name) continue;
        directory.set(String(stock.name), { name: String(stock.name), code: String(stock.code || "") });
      }
    }
    for (const item of state.analyses) {
      for (const stock of normalizeStocks(item.stocks)) {
        if (!directory.has(stock.name)) directory.set(stock.name, { name: stock.name, code: stock.code });
        else if (!directory.get(stock.name).code && stock.code) directory.get(stock.name).code = stock.code;
      }
    }
    return directory;
  }

  function industryUniverse() {
    const names = new Set();
    if (state.data && Array.isArray(state.data.industries)) {
      for (const entry of state.data.industries) {
        if (isObj(entry) && entry.name) names.add(String(entry.name));
      }
    }
    for (const item of state.analyses) {
      for (const name of uniqueStrings(item.industries)) names.add(name);
    }
    return names;
  }

  function sectorUniverse() {
    const names = new Set();
    if (state.data && Array.isArray(state.data.sector_tags)) {
      for (const entry of state.data.sector_tags) {
        if (isObj(entry) && entry.name) names.add(String(entry.name));
      }
    }
    for (const item of state.analyses) {
      for (const name of uniqueStrings(item.sectors)) names.add(name);
    }
    return names;
  }

  function getDateItems(date) {
    return state.byDate.get(date) || [];
  }

  function dateHasData(date) {
    if (getDateItems(date).length) return true;
    const cal = state.data && Array.isArray(state.data.calendar) ? state.data.calendar : [];
    const entry = cal.find((item) => item && item.date === date);
    return Boolean(entry && entry.has_data);
  }

  function hasGlobalFilter() {
    return Boolean(state.query.trim() || state.industry || state.sectors.size || state.stock || state.level);
  }

  function sortByScore(items) {
    return items.slice().sort((a, b) => {
      return (Number(b.score) || 0) - (Number(a.score) || 0) || timeValue(b.published_at) - timeValue(a.published_at);
    });
  }

  function applyGlobalFilters(items) {
    const terms = state.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return items.filter((item) => {
      if (!isObj(item)) return false;
      if (state.industry) {
        const industries = Array.isArray(item.industries) ? item.industries : [];
        if (!industries.includes(state.industry)) return false;
      }
      if (state.sectors.size) {
        const sectors = uniqueStrings(item.sectors);
        if (!sectors.some((name) => state.sectors.has(name))) return false;
      }
      if (state.level && importanceOf(item) !== state.level) return false;
      if (state.stock) {
        const stocks = Array.isArray(item.stocks) ? item.stocks : [];
        const matched = stocks.some((stock) => String(stock && stock.name || "") === state.stock || String(stock && stock.code || "") === state.stock);
        if (!matched) return false;
      }
      if (terms.length) {
        const stocks = Array.isArray(item.stocks) ? item.stocks : [];
        const haystack = [
          item.title,
          item.core_fact,
          item.logic,
          item.risks,
          item.driver_event,
          item.direction,
          item.source,
          item.sector_impact,
          item.stock_impact,
          ...(Array.isArray(item.industries) ? item.industries : []),
          ...(Array.isArray(item.sectors) ? item.sectors : []),
          ...(Array.isArray(item.source_names) ? item.source_names : []),
          ...stocks.reduce((acc, stock) => {
            if (!isObj(stock)) return acc;
            acc.push(stock.name, stock.code, stock.reason);
            return acc;
          }, []),
        ].filter(Boolean).join(" ").toLowerCase();
        if (!terms.every((term) => haystack.includes(term))) return false;
      }
      return true;
    });
  }

  function getBaseItems(dateItems, tab) {
    if (tab === "important") {
      if (state.selectedDate === state.today) {
        const top = state.data && Array.isArray(state.data.today_top) ? uniqueById(state.data.today_top) : [];
        if (top.length) return top;
      }
      const important = dateItems.filter((item) => ["P0", "P1", "P2"].includes(importanceOf(item)));
      const pool = important.length ? important : dateItems;
      return sortByScore(pool).slice(0, 10);
    }
    if (tab === "domestic") {
      return sortByScore(dateItems.filter((item) => normalizeSourceCategory(item.source_category) !== "global"));
    }
    if (tab === "international") {
      return sortByScore(dateItems.filter((item) => normalizeSourceCategory(item.source_category) === "global"));
    }
    return [];
  }

  function tabLabel(tab) {
    if (tab === "important" && state.selectedDate !== state.today) return "当日重要";
    const found = TABS.find((item) => item.key === tab);
    return found ? found.label : "";
  }

  /* ---------- Initial load ---------- */

  function cacheElements() {
    [
      "updatedAt", "calendarStrip", "eventPanel", "dashboardStrip", "ruleNotice", "channelTabs",
      "searchInput", "searchClear", "filterToggle", "filterCount", "filterPanel", "industryFilter",
      "stockFilter", "clearSectors", "sectorCloud", "moreSectors", "clearLevel", "levelCloud",
      "activeFilters", "feedHead", "feed", "tableSection", "tableCount", "tableSector", "tableImpact",
      "tableRelevance", "tableImportance", "tableSort", "tableReset", "tableScroll", "tableMoreWrap",
      "exportCsv", "exportJson", "emptyState", "disclaimer", "openSources", "openAbout", "openPushPreview", "shareButton", "sheetBackdrop",
      "detailSheet", "detailBody", "detailClose", "infoSheet", "infoBody", "infoTitle", "infoClose", "toast",
    ].forEach((id) => { els[id] = document.getElementById(id); });
    els.calendarSection = document.querySelector(".calendar-section");
    els.toolbar = document.querySelector(".toolbar");
    els.tableHint = document.querySelector(".table-hint");
  }

  async function init() {
    cacheElements();
    bindStaticEvents();
    showLoading();
    try {
      const response = await fetch(`${DATA_FILE}?t=${Date.now()}`, { cache: "no-store", headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      hydrateData(payload);
      initStateFromUrl();
      updateHeader();
      renderAll();
      requestAnimationFrame(() => scrollSelectedChip(false));
    } catch (error) {
      console.error("[dashboard] 加载数据失败", error);
      showFatal(error);
    }
  }

  function hydrateData(raw) {
    if (!isObj(raw) || !Array.isArray(raw.analyses)) throw new Error("数据格式不正确");
    if (Number(raw.schema_version) < 2) throw new Error(`数据版本不兼容（${raw.schema_version == null ? "未知" : raw.schema_version}）`);
    state.data = raw;
    state.analyses = raw.analyses.filter((item) => isObj(item) && item.id);
    state.byId = new Map();
    state.byDate = new Map();
    for (const item of state.analyses) {
      state.byId.set(String(item.id), item);
      const key = beijingDateKey(item.published_at);
      if (!key) continue;
      if (!state.byDate.has(key)) state.byDate.set(key, []);
      state.byDate.get(key).push(item);
    }
    const cal = Array.isArray(raw.calendar) ? raw.calendar : [];
    state.today = (raw.meta && raw.meta.today) || (cal.find((entry) => entry && entry.is_today) || {}).date || beijingDateKey(new Date().toISOString());
  }

  function initStateFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const cal = Array.isArray(state.data.calendar) ? state.data.calendar : [];
    let defaultDate = state.today;
    if (!getDateItems(defaultDate).length) {
      const latestWithItems = cal.slice().reverse().find((entry) => entry && entry.has_data && getDateItems(entry.date).length);
      const latestFlagged = cal.slice().reverse().find((entry) => entry && entry.has_data);
      const chosen = latestWithItems || latestFlagged;
      if (chosen) defaultDate = chosen.date;
    }
    state.defaultDate = defaultDate;
    const requestedDate = params.get("date");
    const validDate = cal.some((entry) => entry && entry.date === requestedDate);
    state.selectedDate = validDate ? requestedDate : defaultDate;
    const requestedTab = params.get("tab");
    if (["important", "domestic", "international", "table"].includes(requestedTab)) state.tab = requestedTab;

    state.query = (params.get("q") || "").slice(0, 120);
    els.searchInput.value = state.query;

    const industries = industryUniverse();
    const requestedIndustry = params.get("ind") || "";
    state.industry = industries.has(requestedIndustry) ? requestedIndustry : "";

    const sectors = sectorUniverse();
    state.sectors = new Set((params.get("secs") || "").split(",").map((name) => name.trim()).filter((name) => name && sectors.has(name)));

    const directory = stockDirectory();
    let requestedStock = params.get("stock") || "";
    if (requestedStock && !directory.has(requestedStock)) {
      const byCode = Array.from(directory.values()).find((stock) => stock.code === requestedStock);
      requestedStock = byCode ? byCode.name : "";
    }
    state.stock = directory.has(requestedStock) ? requestedStock : "";

    const requestedLevel = params.get("level") || "";
    state.level = LEVELS.includes(requestedLevel) ? requestedLevel : "";
    const defaultFiltersOpen = window.innerWidth >= 760;
    state.filtersOpen = params.get("filters") === "1" || (!params.has("filters") && defaultFiltersOpen);
    state.allSectors = params.get("more") === "1";
    state.tableSector = "";
    state.tableImpact = "";
    state.tableRelevance = "";
    state.tableImportance = "important";
    state.tableSort = "impact";
    state.tableAll = false;
  }

  function updateHeader() {
    const meta = state.data.meta || {};
    const updated = meta.data_updated_at || meta.last_checked_at || meta.generated_at;
    els.updatedAt.textContent = updated ? formatFull(updated) : "暂无数据";
    els.updatedAt.title = meta.generated_at ? `页面生成时间：${formatFull(meta.generated_at)}（北京时间）` : "";
    els.disclaimer.textContent = state.data.disclaimer || DEFAULT_DISCLAIMER;
    document.title = meta.app_name ? `${meta.app_name} · 行业情报看板` : "每日全球财经情报 · 行业情报看板";
  }

  /* ---------- URL and toast ---------- */

  function syncUrl() {
    if (!state.data) return;
    const params = new URLSearchParams();
    if (state.selectedDate && state.selectedDate !== state.defaultDate) params.set("date", state.selectedDate);
    if (state.tab !== "important") params.set("tab", state.tab);
    if (state.query.trim()) params.set("q", state.query.trim());
    if (state.industry) params.set("ind", state.industry);
    if (state.sectors.size) params.set("secs", Array.from(state.sectors).join(","));
    if (state.stock) params.set("stock", state.stock);
    if (state.level) params.set("level", state.level);
    const defaultFiltersOpen = window.innerWidth >= 760;
    if (state.filtersOpen !== defaultFiltersOpen) params.set("filters", state.filtersOpen ? "1" : "0");
    if (state.allSectors) params.set("more", "1");
    const query = params.toString();
    const next = `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash || ""}`;
    try {
      window.history.replaceState(null, "", next);
    } catch (_) {
      /* ignore history restrictions */
    }
  }

  let toastTimer = 0;
  function showToast(message) {
    if (!els.toast) return;
    els.toast.textContent = message;
    els.toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => els.toast.classList.remove("is-visible"), 2600);
  }

  /* ---------- Rendering: navigation and overview ---------- */

  function renderAll() {
    if (!state.data) return;
    const dateItems = getDateItems(state.selectedDate);
    renderCalendar();
    renderEvents(dateItems);
    renderOverview(dateItems);
    renderRuleNotice(dateItems);
    renderFilterOptions(dateItems);
    renderTabs(dateItems);
    renderActiveFilters();
    applyFilterPanelState();
    renderMainView(dateItems);
    syncUrl();
  }

  function renderCalendar() {
    const cal = Array.isArray(state.data.calendar) ? state.data.calendar : [];
    const previousScroll = els.calendarStrip.scrollLeft;
    els.calendarStrip.innerHTML = cal.map((entry) => {
      if (!isObj(entry) || !entry.date) return "";
      const count = Number(entry.count) || 0;
      const eventCount = Number(entry.event_count) || (Array.isArray(entry.events) ? entry.events.length : 0);
      const isToday = Boolean(entry.is_today) || entry.date === state.today;
      const selected = entry.date === state.selectedDate;
      const weekday = entry.weekday || weekdayForDate(entry.date);
      const day = Number(entry.day) || Number(String(entry.date).slice(8, 10));
      const metaText = isToday ? "今日" : (entry.has_data ? `${count}条` : "暂无");
      const dayEvents = Array.isArray(entry.events) ? entry.events.filter(isObj) : [];
      const hasExtreme = dayEvents.some((event) => event.importance === "extreme");
      const aria = `${entry.date} ${weekday}，${count} 条资讯${eventCount ? `，${eventCount} 个重要事件` : ""}`;
      return `<button type="button" class="day-chip${selected ? " is-selected" : ""}${isToday ? " is-today" : ""}${hasExtreme ? " has-extreme-event" : ""}" data-date="${escapeHtml(entry.date)}" aria-pressed="${selected}" aria-label="${escapeHtml(aria)}">
        ${eventCount > 0 ? '<span class="day-event-dot" aria-hidden="true"></span>' : ""}
        <span class="day-weekday">${escapeHtml(weekday)}</span>
        <span class="day-num">${escapeHtml(day)}</span>
        <span class="day-meta">${escapeHtml(metaText)}</span>
      </button>`;
    }).join("");
    els.calendarStrip.scrollLeft = previousScroll;
  }

  function scrollSelectedChip(smooth) {
    if (!els.calendarStrip) return;
    const chip = els.calendarStrip.querySelector(".day-chip.is-selected");
    if (!chip) return;
    const stripRect = els.calendarStrip.getBoundingClientRect();
    const chipRect = chip.getBoundingClientRect();
    const target = els.calendarStrip.scrollLeft + (chipRect.left - stripRect.left) - (els.calendarStrip.clientWidth - chip.offsetWidth) / 2;
    try {
      els.calendarStrip.scrollTo({ left: Math.max(0, target), behavior: smooth ? "smooth" : "auto" });
    } catch (_) {
      els.calendarStrip.scrollLeft = Math.max(0, target);
    }
  }

  function renderEvents(dateItems) {
    const cal = Array.isArray(state.data.calendar) ? state.data.calendar : [];
    const entry = cal.find((item) => item && item.date === state.selectedDate);
    const events = entry && Array.isArray(entry.events) ? entry.events.filter(isObj) : [];
    if (!events.length) {
      els.eventPanel.hidden = true;
      els.eventPanel.innerHTML = "";
      return;
    }
    const content = events.map((event) => {
      const title = escapeHtml(event.title || "重要事件");
      const time = event.time ? `<span class="event-time">${escapeHtml(event.time)} 北京时间</span>` : "";
      const impact = event.impact ? `<p class="event-impact">${escapeHtml(event.impact)}</p>` : "";
      const levelKey = ["extreme", "high", "medium", "low"].includes(event.importance) ? event.importance : "medium";
      const levelLabel = { extreme: "极其重要", high: "重要", medium: "中等", low: "一般" }[levelKey];
      return `<div class="event-item">
        <div class="event-row"><span class="event-level event-level-${levelKey}">${levelLabel}</span>${time}<h3 class="event-name">${title}</h3></div>
        ${impact}
      </div>`;
    }).join("");
    els.eventPanel.hidden = false;
    els.eventPanel.innerHTML = `<div class="event-panel-icon">${ICON_EVENT}</div>
      <div class="event-panel-body"><p class="event-panel-title">重要事件日历 · 北京时间</p>${content}</div>`;
  }

  function renderOverview(dateItems) {
    let bull = 0;
    let bear = 0;
    let important = 0;
    let p0 = 0;
    for (const item of dateItems) {
      const dir = normalizeDirection(item.direction);
      if (dir === "利好") bull += 1;
      if (dir === "利空") bear += 1;
      const level = importanceOf(item);
      if (["P0", "P1", "P2"].includes(level)) important += 1;
      if (level === "P0") p0 += 1;
    }
    const cards = [
      { cls: "kpi--news", label: "当日资讯", value: dateItems.length, note: "已公开解读" },
      { cls: "kpi--bull", label: "利好", value: bull, note: "机会信号" },
      { cls: "kpi--bear", label: "利空", value: bear, note: "风险信号" },
      { cls: "kpi--major", label: "重要事件", value: important, note: `P0–P2 · P0 ${p0} 条` },
    ];
    els.dashboardStrip.innerHTML = cards.map((card) => `<div class="kpi ${card.cls}">
      <span class="kpi-label">${escapeHtml(card.label)}</span>
      <span class="kpi-value">${escapeHtml(card.value)}</span>
      <span class="kpi-note">${escapeHtml(card.note)}</span>
    </div>`).join("");
  }

  function renderRuleNotice(dateItems) {
    if (!dateItems.length) {
      els.ruleNotice.hidden = true;
      els.ruleNotice.innerHTML = "";
      return;
    }
    const aiCount = dateItems.filter(isAiMode).length;
    const ruleCount = dateItems.length - aiCount;
    if (ruleCount <= 0) {
      els.ruleNotice.hidden = true;
      els.ruleNotice.innerHTML = "";
      return;
    }
    const text = aiCount === 0
      ? "当前为规则摘要模式：未配置 DeepSeek API Key 或本轮 AI 暂不可用，以下解读由关键词规则生成，仅供快速浏览。"
      : `本期有 ${ruleCount} 条资讯使用规则摘要兜底（可能是 AI 本轮额度未覆盖或输出校验未通过），其余为 AI 深度解读。`;
    els.ruleNotice.hidden = false;
    els.ruleNotice.innerHTML = `${ICON_INFO}<span>${escapeHtml(text)}</span>`;
  }

  function filterBaseForOptions(dateItems) {
    if (state.tab === "table") {
      return getTableRows(dateItems)
        .map(rowCandidate)
        .filter((item) => applyGlobalFilters([item]).length > 0);
    }
    return getBaseItems(dateItems, state.tab).filter(isObj);
  }

  function renderFilterOptions(dateItems) {
    const baseItems = filterBaseForOptions(dateItems || []);

    const industryCounts = new Map();
    for (const item of baseItems) {
      for (const name of uniqueStrings(item.industries)) industryCounts.set(name, (industryCounts.get(name) || 0) + 1);
    }
    if (state.industry) industryCounts.set(state.industry, industryCounts.get(state.industry) || 0);
    const sortedIndustries = Array.from(industryCounts.keys()).sort((a, b) => {
      return (industryCounts.get(b) || 0) - (industryCounts.get(a) || 0) || a.localeCompare(b, "zh-CN");
    });
    els.industryFilter.innerHTML = '<option value="">全部行业</option>' + sortedIndustries.map((name) => {
      return `<option value="${escapeHtml(name)}">${escapeHtml(name)}（${industryCounts.get(name) || 0}）</option>`;
    }).join("");
    els.industryFilter.value = state.industry;

    const fullDirectory = stockDirectory();
    const stockCounts = new Map();
    for (const item of baseItems) {
      for (const stock of normalizeStocks(item.stocks)) {
        if (!stockCounts.has(stock.name)) stockCounts.set(stock.name, { code: stock.code, count: 0 });
        const entry = stockCounts.get(stock.name);
        entry.count += 1;
        if (!entry.code && stock.code) entry.code = stock.code;
      }
    }
    if (state.stock && !stockCounts.has(state.stock)) {
      if (fullDirectory.has(state.stock)) {
        stockCounts.set(state.stock, { code: fullDirectory.get(state.stock).code, count: 0 });
      } else {
        state.stock = "";
      }
    }
    const stockRows = Array.from(stockCounts.entries()).map(([name, entry]) => ({
      name,
      code: entry.code || (fullDirectory.get(name) && fullDirectory.get(name).code) || "",
      count: entry.count,
    })).sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, "zh-CN"));
    els.stockFilter.innerHTML = '<option value="">全部个股</option>' + stockRows.map((stock) => {
      const label = `${stock.name}${stock.code ? `（${stock.code}）` : ""}（${stock.count}）`;
      return `<option value="${escapeHtml(stock.name)}">${escapeHtml(label)}</option>`;
    }).join("");
    els.stockFilter.value = state.stock;

    const universe = sectorUniverse();
    for (const selected of Array.from(state.sectors)) {
      if (!universe.has(selected)) state.sectors.delete(selected);
    }
    const sectorCounts = new Map();
    for (const item of baseItems) {
      for (const name of uniqueStrings(item.sectors)) sectorCounts.set(name, (sectorCounts.get(name) || 0) + 1);
    }
    const names = Array.from(sectorCounts.keys());
    for (const selected of state.sectors) {
      if (!names.includes(selected)) {
        names.push(selected);
        sectorCounts.set(selected, 0);
      }
    }
    names.sort((a, b) => (sectorCounts.get(b) || 0) - (sectorCounts.get(a) || 0) || a.localeCompare(b, "zh-CN"));

    const previousSectorScroll = els.sectorCloud.scrollTop;
    if (!names.length) {
      els.sectorCloud.innerHTML = '<span class="no-stock">当前频道暂无板块数据</span>';
    } else {
      const displayed = state.allSectors
        ? names
        : Array.from(new Set([...names.filter((name) => state.sectors.has(name)), ...names.slice(0, 5)]));
      els.sectorCloud.innerHTML = displayed.map((name) => {
        const active = state.sectors.has(name);
        return `<button type="button" class="sector-chip${active ? " is-active" : ""}" data-filter-sector="${escapeHtml(name)}" aria-pressed="${active}">${escapeHtml(name)}<span class="count">${sectorCounts.get(name) || 0}</span></button>`;
      }).join("");
    }
    els.sectorCloud.scrollTop = previousSectorScroll;
    els.moreSectors.hidden = names.length <= 5;
    els.moreSectors.setAttribute("aria-expanded", String(state.allSectors));
    els.moreSectors.innerHTML = `${MENU_ICON}<span>${state.allSectors ? "收起板块" : `展开全部 ${names.length} 个板块`}</span>`;

    const levelCounts = new Map();
    for (const item of baseItems) {
      const level = importanceOf(item);
      levelCounts.set(level, (levelCounts.get(level) || 0) + 1);
    }
    if (state.level && !LEVELS.includes(state.level)) state.level = "";
    els.levelCloud.innerHTML = LEVELS.map((level) => {
      const active = state.level === level;
      return `<button type="button" class="level-chip${active ? " is-active" : ""}" data-level="${level}" aria-pressed="${active}">${level} ${escapeHtml(LEVEL_LABELS[level])}<span class="level-count">${levelCounts.get(level) || 0}</span></button>`;
    }).join("");

    const activeCount = (state.industry ? 1 : 0) + state.sectors.size + (state.stock ? 1 : 0) + (state.level ? 1 : 0);
    els.filterCount.textContent = String(activeCount);
    els.filterCount.hidden = activeCount === 0;
  }

  function renderTabs(dateItems) {
    const counts = {};
    for (const tab of ["important", "domestic", "international"]) {
      counts[tab] = applyGlobalFilters(getBaseItems(dateItems, tab)).length;
    }
    counts.table = getTableRows(dateItems).filter((row) => {
      return applyGlobalFilters([rowCandidate(row)]).length > 0 && rowMatchesTableFilters(row);
    }).length;
    els.channelTabs.innerHTML = TABS.map((tab) => {
      const active = state.tab === tab.key;
      return `<button type="button" class="channel-tab${active ? " is-active" : ""}${tab.key === "table" ? " is-table" : ""}" data-tab="${tab.key}" aria-pressed="${active}">${escapeHtml(tabLabel(tab.key))}<span class="tab-count">${counts[tab.key] || 0}</span></button>`;
    }).join("");
  }

  function renderActiveFilters() {
    const chips = [];
    const addChip = (kind, value, label) => {
      chips.push(`<span class="active-chip">${escapeHtml(label)}<button type="button" data-clear-filter="${kind}" data-value="${escapeHtml(value)}" aria-label="移除筛选：${escapeHtml(label)}">×</button></span>`);
    };
    if (state.query.trim()) addChip("query", "", `关键词：${state.query.trim()}`);
    if (state.industry) addChip("industry", state.industry, `行业：${state.industry}`);
    for (const sector of state.sectors) addChip("sector", sector, `板块：${sector}`);
    if (state.stock) addChip("stock", state.stock, `个股：${state.stock}`);
    if (state.level) addChip("level", state.level, `等级：${state.level} ${LEVEL_LABELS[state.level]}`);
    if (!chips.length) {
      els.activeFilters.hidden = true;
      els.activeFilters.innerHTML = "";
      return;
    }
    els.activeFilters.hidden = false;
    els.activeFilters.innerHTML = `<span class="active-filter-count">已应用 ${chips.length} 项筛选</span>${chips.join("")}<button type="button" class="text-btn" id="clearAllFilters">清除全部筛选</button>`;
  }

  function applyFilterPanelState() {
    els.filterPanel.hidden = !state.filtersOpen;
    els.filterToggle.setAttribute("aria-expanded", String(state.filtersOpen));
    els.filterToggle.classList.toggle("is-open", state.filtersOpen);
  }

  /* ---------- Rendering: feed and cards ---------- */

  function renderMainView(dateItems) {
    const isTable = state.tab === "table";
    els.emptyState.hidden = true;
    if (isTable) {
      els.feed.hidden = true;
      els.feedHead.hidden = true;
      els.tableSection.hidden = false;
      renderTable(dateItems);
      return;
    }
    els.tableSection.hidden = true;
    const base = getBaseItems(dateItems, state.tab);
    if (!dateItems.length && !base.length) {
      showEmptyState();
      return;
    }
    const filtered = applyGlobalFilters(base);
    els.feedHead.hidden = false;
    els.feedHead.innerHTML = buildFeedHead(filtered.length, base.length, state.tab);
    els.feed.hidden = false;
    if (!filtered.length) {
      els.feed.innerHTML = buildFeedEmpty();
      return;
    }
    els.feed.innerHTML = `<div class="news-rail" role="list">${filtered.map(renderCard).join("")}</div>`;
  }

  function buildFeedHead(count, baseCount, tab) {
    let title = tabLabel(tab);
    let sub = (TAB_INFO[tab] || TAB_INFO.important).sub;
    if (tab === "important" && state.selectedDate === state.today && state.data.meta && state.data.meta.today_top_fallback) {
      sub += " 今日高重要度条目有限，展示当日公开资讯。";
    }
    if (state.selectedDate !== state.today) sub += ` · ${dateHuman(state.selectedDate)}`;
    const countText = hasGlobalFilter() ? `筛选后 ${count} 条` : `共 ${count} 条`;
    const titleMarkup = `<div><h2>${escapeHtml(title)}</h2><p class="feed-sub">${escapeHtml(sub)}</p></div>`;
    const countMarkup = `<span class="feed-count">${escapeHtml(countText)}</span>`;
    const hint = `<p class="feed-rail-hint">左右滑动查看更多 · 点击卡片查看解读</p>`;
    return titleMarkup + countMarkup + hint;
  }

  function buildFeedEmpty() {
    const buttons = [];
    if (hasGlobalFilter()) buttons.push('<button type="button" class="text-btn" id="feedEmptyReset">清除全部筛选</button>');
    return `<div class="feed-empty">${ICON_EMPTY}<h3>没有符合条件的内容</h3><p>可以更换关键词、放宽行业或板块条件，或者查看其他日期的资讯。</p>${buttons.join("")}</div>`;
  }

  function showEmptyState() {
    els.feed.hidden = true;
    els.feedHead.hidden = true;
    els.tableSection.hidden = true;
    els.emptyState.hidden = false;
    const cal = Array.isArray(state.data.calendar) ? state.data.calendar : [];
    const latest = cal.slice().reverse().find((entry) => entry && entry.has_data && getDateItems(entry.date).length);
    const target = getDateItems(state.today).length ? state.today : (latest ? latest.date : state.today);
    const isToday = state.selectedDate === state.today;
    const title = isToday ? "今日数据尚未更新" : `${dateHuman(state.selectedDate)} 暂无公开资讯`;
    const text = isToday
      ? "自动任务运行后会在这里展示最新情报。你仍可查看最近有数据的日期或刷新页面。"
      : "该日期暂无已公开的解读。请选择日历中有数据的日期，或回到最近有数据的日期查看。";
    const label = target === state.today ? "回到今日" : "查看最近有数据的日期";
    els.emptyState.innerHTML = `${ICON_EMPTY}<h3>${escapeHtml(title)}</h3><p>${escapeHtml(text)}</p><button type="button" class="text-btn" id="emptyBackToday">${escapeHtml(label)}</button>`;
    els.emptyState.dataset.targetDate = target;
  }

  function renderCard(item) {
    const level = importanceOf(item);
    const dir = normalizeDirection(item.direction);
    const mode = modeInfo(item);
    const verdict = verdictInfo(item);
    const sectors = uniqueStrings(item.sectors);
    const shownSectors = sectors.slice(0, 4);
    const title = item.title || "未命名资讯";
    const fact = item.core_fact || "暂无核心事实";
    const href = normalizeUrl(item.url) || normalizeUrl((collectSources(item)[0] || {}).url);
    const source = sourceDisplay(item);
    const time = formatShort(item.published_at);
    const tags = shownSectors.length
      ? shownSectors.map((name) => `<button type="button" class="sector-tag" data-sector="${escapeHtml(name)}" title="点击按该板块筛选">${escapeHtml(name)}</button>`).join("")
        + (sectors.length > shownSectors.length ? `<span class="sector-tag sector-tag--more">+${sectors.length - shownSectors.length}</span>` : "")
      : '<span class="sector-tag sector-tag--more">未明确板块</span>';
    const sourceMarkup = href
      ? `<a class="card-source" data-source-link href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer" title="打开原文">${escapeHtml(source)} · ${escapeHtml(time)} ↗</a>`
      : `<span class="card-source">${escapeHtml(source)} · ${escapeHtml(time)}</span>`;
    const driver = item.driver_event
      ? `<p class="card-driver" title="${escapeHtml(item.driver_event)}"><b>驱动：</b>${escapeHtml(item.driver_event)}</p>`
      : "";
    return `<article class="news-card level-${level.toLowerCase()}" data-id="${escapeHtml(item.id)}" role="listitem" tabindex="0" aria-label="查看解读：${escapeHtml(title)}">
      <div class="card-top">
        <span class="level-badge" title="重要程度"><span class="level-code">${level}</span>${escapeHtml(LEVEL_LABELS[level])}</span>
        <span class="dir-tag ${directionClass(dir)}">${escapeHtml(dir)}</span>
        <span class="mode-badge ${mode.cls}">${escapeHtml(mode.text)}</span>
      </div>
      <h3 class="card-title">${escapeHtml(title)}</h3>
      <div class="fact-block"><span class="fact-label">核心事实</span><p class="fact-text">${escapeHtml(fact)}</p></div>
      <p class="impact-verdict ${verdict.cls}${verdict.strong ? " is-strong" : ""}">${escapeHtml(verdict.text)}</p>
      <div class="card-tags">${tags}</div>
      ${driver}
      <div class="card-foot">
        ${sourceMarkup}
        <span class="card-more">查看解读 ›</span>
      </div>
    </article>`;
  }

  /* ---------- Rendering: table ---------- */

  function rowFromAnalysis(item) {
    const stocks = normalizeStocks(item.stocks);
    const sectors = uniqueStrings(item.sectors);
    const industries = uniqueStrings(item.industries);
    const target = stocks.map((stock) => stock.name).join("、")
      || sectors.slice(0, 2).join("、")
      || industries.slice(0, 2).join("、")
      || String(item.title || "").slice(0, 24);
    const level = normalizeImpact(item.impact_level);
    return {
      id: item.id,
      analysis_id: item.id,
      target,
      sectors,
      impact_level: level,
      impact_label: IMPACT_LABELS[level],
      sector_impact: normalizeStrength(item.sector_impact != null ? item.sector_impact : item.strength, "中"),
      stock_impact: normalizeStrength(item.stock_impact, "弱"),
      driver_event: item.driver_event || item.title || "",
      relevance: normalizeRelevance(item.relevance),
      stocks,
      direction: "利好",
      source: item.source || "",
      url: item.url || "",
      published_at: item.published_at || "",
      title: item.title || "",
      core_fact: item.core_fact || "",
      importance_level: importanceOf(item),
    };
  }

  function getTableRows(dateItems) {
    if (state.selectedDate === state.today && state.data && Array.isArray(state.data.table_rows) && state.data.table_rows.length) {
      return state.data.table_rows.filter(isObj).map((row) => Object.assign({}, row));
    }
    return sortByScore(dateItems.filter((item) => normalizeDirection(item.direction) === "利好")).slice(0, 40).map(rowFromAnalysis);
  }

  function rowCandidate(row) {
    const base = state.byId.get(String(row.analysis_id || row.id || "")) || {};
    const stocks = Array.isArray(row.stocks) && row.stocks.length ? row.stocks : (Array.isArray(base.stocks) ? base.stocks : []);
    return Object.assign({}, base, row, {
      stocks,
      industries: Array.isArray(base.industries) ? base.industries : (Array.isArray(row.industries) ? row.industries : []),
      importance_level: base.importance_level || row.importance_level || "P3",
      source_category: base.source_category || row.source_category || "domestic",
      sector_impact: row.sector_impact != null ? row.sector_impact : base.sector_impact,
      stock_impact: row.stock_impact != null ? row.stock_impact : base.stock_impact,
    });
  }

  function rowMatchesTableFilters(row) {
    const sectors = uniqueStrings(row.sectors);
    if (state.tableSector && !sectors.includes(state.tableSector)) return false;
    if (state.tableImpact && normalizeImpact(row.impact_level) !== state.tableImpact) return false;
    if (state.tableRelevance && normalizeRelevance(row.relevance) !== state.tableRelevance) return false;
    const importance = importanceOf(rowCandidate(row));
    if (state.tableImportance === "important" && !["P0", "P1", "P2"].includes(importance)) return false;
    if (state.tableImportance === "p0" && importance !== "P0") return false;
    return true;
  }

  function sortTableRows(rows) {
    const impactRank = (level) => {
      const index = IMPACT_ORDER.indexOf(normalizeImpact(level));
      return index < 0 ? 9 : index;
    };
    const relevanceRank = (value) => {
      const index = REL_ORDER.indexOf(normalizeRelevance(value));
      return index < 0 ? 0 : REL_ORDER.length - index;
    };
    return rows.slice().sort((a, b) => {
      if (state.tableSort === "time") {
        return timeValue(b.published_at) - timeValue(a.published_at) || impactRank(a.impact_level) - impactRank(b.impact_level);
      }
      if (state.tableSort === "board") {
        const sa = uniqueStrings(a.sectors)[0] || "";
        const sb = uniqueStrings(b.sectors)[0] || "";
        return sa.localeCompare(sb, "zh-CN") || impactRank(a.impact_level) - impactRank(b.impact_level) || relevanceRank(b.relevance) - relevanceRank(a.relevance);
      }
      if (state.tableSort === "relevance") {
        return relevanceRank(b.relevance) - relevanceRank(a.relevance) || impactRank(a.impact_level) - impactRank(b.impact_level) || timeValue(b.published_at) - timeValue(a.published_at);
      }
      return impactRank(a.impact_level) - impactRank(b.impact_level) || relevanceRank(b.relevance) - relevanceRank(a.relevance) || timeValue(b.published_at) - timeValue(a.published_at);
    });
  }

  function renderTable(dateItems) {
    const allRows = getTableRows(dateItems);
    const globalRows = allRows.filter((row) => applyGlobalFilters([rowCandidate(row)]).length > 0);
    const sortedSectors = Array.from(new Set(allRows.flatMap((row) => uniqueStrings(row.sectors)))).sort((a, b) => a.localeCompare(b, "zh-CN"));
    if (state.tableSector && !sortedSectors.includes(state.tableSector)) state.tableSector = "";
    if (state.tableImpact && !IMPACT_ORDER.includes(state.tableImpact)) state.tableImpact = "";
    if (state.tableRelevance && !REL_ORDER.includes(state.tableRelevance)) state.tableRelevance = "";
    if (!["all", "important", "p0"].includes(state.tableImportance)) state.tableImportance = "important";
    if (!["impact", "relevance", "time", "board"].includes(state.tableSort)) state.tableSort = "impact";

    els.tableSector.innerHTML = '<option value="">全部板块</option>' + sortedSectors.map((name) => {
      return `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`;
    }).join("");
    els.tableSector.value = state.tableSector;
    els.tableImpact.innerHTML = '<option value="">全部等级</option>' + IMPACT_ORDER.map((level) => {
      return `<option value="${level}">${level} ${escapeHtml(IMPACT_LABELS[level])}</option>`;
    }).join("");
    els.tableImpact.value = state.tableImpact;
    els.tableRelevance.innerHTML = '<option value="">全部关联度</option>' + REL_ORDER.map((value) => {
      return `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`;
    }).join("");
    els.tableRelevance.value = state.tableRelevance;
    els.tableImportance.value = state.tableImportance;
    els.tableSort.value = state.tableSort;

    const filtered = globalRows.filter(rowMatchesTableFilters);
    const sorted = sortTableRows(filtered);
    const nonDefaultTableFilter = Boolean(state.tableSector || state.tableImpact || state.tableRelevance || state.tableImportance !== "important");
    if (hasGlobalFilter() || nonDefaultTableFilter) {
      els.tableCount.textContent = `筛选后 ${sorted.length} / ${allRows.length} 条`;
    } else {
      els.tableCount.textContent = `共 ${sorted.length} 条`;
    }

    if (!sorted.length) {
      els.tableScroll.innerHTML = buildTableEmpty(allRows.length, globalRows.length);
      els.tableMoreWrap.hidden = true;
      els.tableMoreWrap.innerHTML = "";
      return;
    }

    const shown = state.tableAll ? sorted : sorted.slice(0, 10);
    const body = shown.map((row, index) => {
      const candidate = rowCandidate(row);
      const id = String(row.analysis_id || row.id || "");
      const target = String(row.target || "未明确标的");
      const driver = String(row.driver_event || row.title || "");
      const sectors = uniqueStrings(row.sectors);
      const sectorHtml = sectors.length
        ? `<div class="td-sector-row">${sectors.slice(0, 4).map((name) => `<span class="td-sector">${escapeHtml(name)}</span>`).join("")}${sectors.length > 4 ? `<span class="td-sector">+${sectors.length - 4}</span>` : ""}</div>`
        : '<span class="no-stock">未明确板块</span>';
      const impact = normalizeImpact(row.impact_level);
      const sectorImpact = normalizeStrength(row.sector_impact, "中");
      const stockImpact = normalizeStrength(row.stock_impact, "弱");
      const relation = relationInfo(row.relevance);
      const stocks = normalizeStocks(row.stocks);
      const stockHtml = stocks.length
        ? stocks.map((stock) => `<div class="stock-line"><b>${escapeHtml(stock.name)}</b>${stock.code ? `<span>${escapeHtml(stock.code)}</span>` : ""}<small>置信度 ${escapeHtml(stock.confidence)}</small></div>`).join("")
        : '<span class="no-stock">未明确对应个股</span>';
      const href = normalizeUrl(row.url || candidate.url);
      const source = String(row.source || candidate.source || "公开来源");
      const sourceHtml = href
        ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer" title="打开原文">${escapeHtml(source)} ↗</a>`
        : escapeHtml(source);
      const direction = normalizeDirection(row.direction);
      return `<tr data-id="${escapeHtml(id)}" tabindex="0" aria-label="查看解读：${escapeHtml(target)}">
        <td class="td-index">${index + 1}</td>
        <td class="td-target"><strong>${escapeHtml(target)}</strong>${driver ? `<small title="${escapeHtml(driver)}">${escapeHtml(driver)}</small>` : ""}</td>
        <td class="td-sectors">${sectorHtml}</td>
        <td class="td-impact"><span class="impact-badge impact-${impact}"><code>${impact}</code>${escapeHtml(IMPACT_LABELS[impact])}</span></td>
        <td class="td-strength"><div>行业：${escapeHtml(sectorImpact)}</div><div>个股：${escapeHtml(stockImpact)}</div></td>
        <td class="td-relevance"><span class="rel-pill ${relation.cls}">${escapeHtml(relation.text)}</span></td>
        <td class="td-stocks">${stockHtml}</td>
        <td class="td-direction"><span class="direction-text">${escapeHtml(direction)}</span></td>
        <td class="td-source">${sourceHtml}</td>
        <td class="td-time">${escapeHtml(formatShort(row.published_at || candidate.published_at))}</td>
      </tr>`;
    }).join("");
    els.tableScroll.innerHTML = `<table class="bull-table">
      <thead><tr>
        <th>序号</th><th>事件 / 驱动</th><th>利好板块</th><th>影响等级</th><th>影响强度</th><th>关联度</th><th>相关个股</th><th>方向</th><th>来源</th><th>发布时间</th>
      </tr></thead>
      <tbody>${body}</tbody>
    </table>`;
    els.tableScroll.scrollLeft = 0;
    els.tableMoreWrap.hidden = sorted.length <= 10;
    els.tableMoreWrap.innerHTML = sorted.length > 10
      ? `<button type="button" class="text-btn" id="tableMoreBtn">${state.tableAll ? "收起，仅看前 10 条" : `展开全部 ${sorted.length} 条`}</button>`
      : "";
    if (els.tableHint) {
      els.tableHint.textContent = sorted.length > 10 && !state.tableAll
        ? "默认仅展示前 10 条，可展开查看全部；手机端左右滑动表格查看全部字段，点击任意一行查看完整解读。"
        : "手机端可左右滑动表格查看全部字段，点击任意一行查看完整解读。";
    }
  }

  function buildTableEmpty(totalRows, globalRows) {
    const globalActive = hasGlobalFilter();
    const nonDefault = Boolean(state.tableSector || state.tableImpact || state.tableRelevance || state.tableImportance !== "important");
    if (!globalActive && !nonDefault) {
      if (state.tableImportance === "important" && totalRows > 0) {
        return `<div class="table-empty"><strong>暂无 P0–P2 重要级别的利好条目</strong><p>可将上方“重要程度”切换为“全部级别（含一般）”，查看较低等级的记录。</p></div>`;
      }
      return '<div class="table-empty"><strong>当日暂无公开的利好条目</strong><p>当看板出现方向为“利好”的解读时，会自动汇总到这里。</p></div>';
    }
    const buttons = [];
    if (globalActive || globalRows === 0) buttons.push('<button type="button" class="text-btn" id="feedEmptyReset">清除全局筛选</button>');
    if (nonDefault) buttons.push('<button type="button" class="text-btn" id="tableEmptyReset">重置表格筛选</button>');
    return `<div class="table-empty"><strong>暂无符合条件的利好条目</strong><p>可以清除关键词或筛选条件后再查看；表格仅展示方向为“利好”的公开解读。</p><div class="table-empty-actions">${buttons.join("")}</div></div>`;
  }

  /* ---------- Export: current filtered table rows ---------- */

  function currentTableRows() {
    const dateItems = getDateItems(state.selectedDate);
    const allRows = getTableRows(dateItems);
    const globalRows = allRows.filter((row) => applyGlobalFilters([rowCandidate(row)]).length > 0);
    return sortTableRows(globalRows.filter(rowMatchesTableFilters));
  }

  function exportRecord(row, index) {
    const candidate = rowCandidate(row);
    const impact = normalizeImpact(row.impact_level);
    const stocks = normalizeStocks(row.stocks).map((stock) => ({
      name: stock.name,
      code: stock.code || "",
      reason: stock.reason || "",
      confidence: stock.confidence || "",
    }));
    return {
      index: index + 1,
      id: String(row.analysis_id || row.id || ""),
      title: String(row.title || candidate.title || ""),
      core_fact: String(row.core_fact || candidate.core_fact || ""),
      target: String(row.target || "未明确标的"),
      sectors: uniqueStrings(row.sectors),
      importance_level: importanceOf(candidate),
      importance_label: LEVEL_LABELS[importanceOf(candidate)] || "",
      impact_level: impact,
      impact_label: IMPACT_LABELS[impact] || "",
      sector_impact: normalizeStrength(row.sector_impact != null ? row.sector_impact : candidate.sector_impact, "中"),
      stock_impact: normalizeStrength(row.stock_impact != null ? row.stock_impact : candidate.stock_impact, "弱"),
      relevance: normalizeRelevance(row.relevance),
      direction: normalizeDirection(row.direction),
      stocks,
      source: String(row.source || candidate.source || ""),
      url: normalizeUrl(row.url || candidate.url),
      published_at: String(row.published_at || candidate.published_at || ""),
      published_at_beijing: formatFull(row.published_at || candidate.published_at),
    };
  }

  function csvCell(value) {
    let text = String(value == null ? "" : value);
    // Prevent spreadsheet formula injection when the file is opened in Excel.
    if (/^[=+\-@]/.test(text)) text = `'${text}`;
    return `"${text.replace(/"/g, '""')}"`;
  }

  function downloadFile(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.rel = "noopener";
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  function exportCurrentTable(format) {
    if (!state.data) return;
    try {
      const rows = currentTableRows();
      if (!rows.length) {
        showToast("当前筛选结果为空，没有可导出的条目");
        return;
      }
      const records = rows.map(exportRecord);
      const nowIso = new Date().toISOString();
      const parts = beijingParts(nowIso, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
      const stamp = parts ? `${parts.year}${parts.month}${parts.day}-${parts.hour}${parts.minute}` : "export";
      const metadata = {
        exported_at: nowIso,
        exported_at_beijing: formatFull(nowIso),
        timezone: "Asia/Shanghai",
        selected_date: state.selectedDate,
        page_url: window.location.href,
        filters: {
          query: state.query.trim(),
          industry: state.industry,
          sectors: Array.from(state.sectors),
          stock: state.stock,
          level: state.level,
          table_sector: state.tableSector,
          table_impact: state.tableImpact,
          table_relevance: state.tableRelevance,
          table_importance: state.tableImportance,
          table_sort: state.tableSort,
        },
        row_count: records.length,
      };
      if (format === "json") {
        const payload = Object.assign({}, metadata, {
          rows: records,
          disclaimer: state.data.disclaimer || DEFAULT_DISCLAIMER,
        });
        downloadFile(`${stamp}_利好表格.json`, JSON.stringify(payload, null, 2), "application/json;charset=utf-8");
        showToast(`已导出 ${records.length} 条为 JSON`);
        return;
      }
      const headers = [
        "序号", "事件/驱动", "资讯标题", "核心事实", "重要程度", "利好板块", "影响等级",
        "行业影响", "个股影响", "关联度", "相关个股", "个股关联理由", "方向", "来源",
        "来源链接", "发布时间（北京时间）",
      ];
      const lines = records.map((record) => [
        record.index,
        record.target,
        record.title,
        record.core_fact,
        `${record.importance_level} ${record.importance_label}`.trim(),
        record.sectors.join("、"),
        `${record.impact_level} ${record.impact_label}`.trim(),
        record.sector_impact,
        record.stock_impact,
        record.relevance,
        record.stocks.length
          ? record.stocks.map((stock) => `${stock.name}${stock.code ? `（${stock.code}）` : ""}（置信度 ${stock.confidence || "未标注"}）`).join("；")
          : "未明确对应个股",
        record.stocks.map((stock) => `${stock.name}：${stock.reason || "未说明"}`).join("；"),
        record.direction,
        record.source,
        record.url,
        record.published_at_beijing,
      ].map(csvCell).join(","));
      downloadFile(
        `${stamp}_利好表格.csv`,
        `\uFEFF${headers.map(csvCell).join(",")}\r\n${lines.join("\r\n")}\r\n`,
        "text/csv;charset=utf-8",
      );
      showToast(`已导出 ${records.length} 条为 CSV，可用 Excel 打开`);
    } catch (error) {
      console.error("[dashboard] 导出失败", error);
      showToast("导出失败，请刷新页面后重试");
    }
  }

  /* ---------- Sheets: detail and info ---------- */

  function openSheet(sheet) {
    window.clearTimeout(sheetTimer);
    if (state.openSheet && state.openSheet !== sheet) {
      state.openSheet.classList.remove("is-open");
      state.openSheet.hidden = true;
    }
    state.lastFocus = document.activeElement;
    state.openSheet = sheet;
    els.sheetBackdrop.hidden = false;
    sheet.hidden = false;
    document.body.classList.add("sheet-open");
    requestAnimationFrame(() => sheet.classList.add("is-open"));
    const closeButton = sheet.querySelector(".sheet-close");
    if (closeButton) window.setTimeout(() => closeButton.focus({ preventScroll: true }), 60);
  }

  function closeSheet() {
    const sheet = state.openSheet;
    if (!sheet) return;
    state.openSheet = null;
    sheet.classList.remove("is-open");
    els.sheetBackdrop.hidden = true;
    document.body.classList.remove("sheet-open");
    window.clearTimeout(sheetTimer);
    sheetTimer = window.setTimeout(() => {
      if (!sheet.classList.contains("is-open")) sheet.hidden = true;
    }, 270);
    if (state.lastFocus && document.contains(state.lastFocus)) {
      try { state.lastFocus.focus({ preventScroll: true }); } catch (_) { /* ignore */ }
    }
  }

  function openDetail(id) {
    const item = state.byId.get(String(id || ""));
    if (!item) {
      showToast("暂未找到对应解读，请刷新后重试");
      return;
    }
    const level = importanceOf(item);
    const impact = normalizeImpact(item.impact_level);
    const dir = normalizeDirection(item.direction);
    const mode = modeInfo(item);
    const verdict = verdictInfo(item);
    const sectorImpact = normalizeStrength(item.sector_impact != null ? item.sector_impact : item.strength, "中");
    const stockImpact = normalizeStrength(item.stock_impact, "弱");
    const confidence = normalizeConfidence(item.confidence);
    const industries = uniqueStrings(item.industries);
    const sectors = uniqueStrings(item.sectors);
    const stocks = normalizeStocks(item.stocks);
    const sources = collectSources(item);
    const logic = String(item.logic || "").trim() || "暂无传导逻辑说明。";
    const risks = String(item.risks || "").trim() || "暂无明确风险提示。";
    const fact = String(item.core_fact || "").trim() || "暂无核心事实。";
    const title = String(item.title || "未命名资讯");
    const industryTitle = dir === "利好" ? "利好行业" : "相关行业";
    const sectorTitle = dir === "利好" ? "利好板块" : "相关板块";
    const tagList = (names) => names.length
      ? `<div class="tag-row">${names.map((name) => `<span class="detail-tag">${escapeHtml(name)}</span>`).join("")}</div>`
      : '<span class="no-stock">暂无明确归类</span>';
    const stockMarkup = stocks.length
      ? `<div class="stock-list">${stocks.map((stock) => `<div class="stock-card">
          <div class="stock-head">
            <strong>${escapeHtml(stock.name)}</strong>
            ${stock.code ? `<span class="stock-code">${escapeHtml(stock.code)}</span>` : ""}
            <span class="stock-conf">置信度 ${escapeHtml(stock.confidence)}</span>
          </div>
          <p class="stock-reason">${escapeHtml(stock.reason || "资讯明确提及该公司，具体业务关联尚未提供。")}</p>
        </div>`).join("")}</div>`
      : '<div class="empty-stock">未明确对应个股。本资讯未提及或无法强关联到具体上市公司，不强行推荐。</div>';
    const sourceMarkup = sources.length
      ? `<div class="source-list">${sources.map((source) => {
          const href = normalizeUrl(source.url);
          const sourceTitle = source.title || source.name || "查看原文";
          return `<div class="source-item">
            ${href ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(sourceTitle)} ↗</a>` : `<a>${escapeHtml(sourceTitle)}</a>`}
            <span>${escapeHtml(source.name)}${source.published_at ? ` · ${escapeHtml(formatFull(source.published_at))} 北京时间` : ""}</span>
          </div>`;
        }).join("")}</div>`
      : '<span class="no-stock">来源链接暂缺</span>';
    const metric = (label, value, hot) => `<div class="metric-box"><span class="metric-label">${escapeHtml(label)}</span><span class="metric-value${hot ? " metric-hot" : ""}">${escapeHtml(value)}</span></div>`;
    const ruleNote = isAiMode(item)
      ? ""
      : '<div class="empty-stock" style="margin-top:10px">本条当前由规则摘要兜底（AI 未覆盖或输出校验未通过），仅供快速浏览，建议结合原文核实。</div>';
    els.detailBody.innerHTML = `<div class="sheet-head">
        <h2 id="sheetTitle">${escapeHtml(title)}</h2>
        <div class="sheet-badges">
          <span class="level-badge level-${level.toLowerCase()}" title="重要程度"><span class="level-code">${level}</span>${escapeHtml(LEVEL_LABELS[level])}</span>
          <span class="dir-tag ${directionClass(dir)}">${escapeHtml(dir)}</span>
          <span class="mode-badge ${mode.cls}">${escapeHtml(mode.text)}</span>
        </div>
        <div class="sheet-meta">
          <span>来源：${escapeHtml(sourceDisplay(item))}</span>
          <span>发布：${escapeHtml(formatFull(item.published_at))}（北京时间）</span>
        </div>
      </div>
      <div class="fact-block sheet-fact"><span class="fact-label">核心事实</span><p>${escapeHtml(fact)}</p></div>
      ${ruleNote}
      <div class="metric-grid">
        ${metric("重要程度", `${level} · ${LEVEL_LABELS[level]}`, level === "P0")}
        ${metric("影响等级", `${impact} · ${IMPACT_LABELS[impact]}`, impact === "P0")}
        ${metric("行业影响", sectorImpact, ["极强", "很强", "强"].includes(sectorImpact))}
        ${metric("个股影响", stockImpact, ["极强", "很强", "强"].includes(stockImpact))}
      </div>
      <div class="detail-section">
        <h3>方向与强度</h3>
        <p class="impact-verdict ${verdict.cls}${verdict.strong ? " is-strong" : ""}">${escapeHtml(verdict.text)}</p>
        <p style="margin-top:5px">分析置信度：${escapeHtml(confidence)} · 关联度：${escapeHtml(relationInfo(item.relevance).text)}</p>
      </div>
      <div class="detail-section"><h3>传导逻辑</h3><p>${escapeHtml(logic)}</p></div>
      <div class="detail-section"><h3>${escapeHtml(industryTitle)}</h3>${tagList(industries)}</div>
      <div class="detail-section"><h3>${escapeHtml(sectorTitle)}</h3>${tagList(sectors)}</div>
      <div class="detail-section"><h3>关联个股</h3>${stockMarkup}</div>
      <div class="detail-section"><h3>风险与反向情形</h3><p class="risks-box">${escapeHtml(risks)}</p></div>
      <div class="detail-section"><h3>来源链接</h3>${sourceMarkup}</div>
      <p class="detail-disclaimer">${escapeHtml(item.disclaimer || state.data.disclaimer || DEFAULT_DISCLAIMER)}<br>本页面仅聚合公开资讯并进行辅助解读，不提供买卖点，不承诺收益。</p>`;
    openSheet(els.detailSheet);
  }

  function normalizeSourceStatus(status, error) {
    const raw = String(status || "").toLowerCase();
    if (["ok", "failed", "disabled"].includes(raw)) return raw;
    if (error) return "failed";
    return raw === "skipped" ? "disabled" : "disabled";
  }

  function pushStatusText(meta) {
    const status = String(meta.last_push_status || "");
    if (!status) return "尚未记录";
    const labels = { success: "成功", failed: "失败", skipped: "未触发", partial: "部分成功" };
    const label = labels[status] || status;
    return meta.last_push_at ? `${label} · ${formatFull(meta.last_push_at)}` : label;
  }

  function openPushPreview() {
    if (!state.data) return;
    const preview = isObj(state.data.push_preview) ? state.data.push_preview : {};
    const messages = uniqueStrings(preview.messages);
    const summary = preview.window_start && preview.window_end
      ? `${formatFull(preview.window_start)} 至 ${formatFull(preview.window_end)}（北京时间）`
      : "覆盖时间以页面生成时为准";
    els.infoTitle.textContent = "企业微信每日总结预览";
    els.infoBody.innerHTML = `<div class="info-summary">自动任务每天北京时间 21:00 发送一次“每日总结”；09:00 只更新看板，不自动推送。企业微信群机器人需在仓库 Secrets 中配置 <code>WECOM_WEBHOOK_URL</code>；未配置时不会发送。下面是使用当前数据生成的演示预览，<strong>不会实际发送消息</strong>，也不包含任何密钥。</div>
      <div class="push-preview-meta">
        <span>${escapeHtml(preview.label || "每日总结")}</span>
        <span>${escapeHtml(summary)}</span>
        <span>共 ${messages.length} 页</span>
      </div>
      ${messages.length
        ? messages.map((message, index) => `<div class="push-preview-card">
            <div class="push-preview-head"><span>Markdown 预览</span><span>第 ${index + 1} / ${messages.length} 页</span></div>
            <pre class="push-preview-text">${escapeHtml(message)}</pre>
          </div>`).join("")
        : '<div class="table-empty"><strong>当前数据尚未生成推送预览</strong><p>等待下一次自动更新后，这里会显示每日总结的企业微信 Markdown 预览。</p></div>'}
      <div class="info-section"><h3>推送规则</h3><p>每天 21:00 自动推送“每日总结”；手动运行 workflow 时可以选择“推送”发送最新摘要，也可以选择“仅预览”只查看 Markdown 而不发消息。内容过长时会按企业微信 4096 字节上限自动分页。推送失败会写入运行日志，不会影响看板更新。</p></div>
      <div class="info-note">本预览仅供信息参考，不构成任何投资建议。实际推送需要你先在本群机器人中取得 Webhook 并配置到 GitHub Secrets。</div>`;
    openSheet(els.infoSheet);
  }

  function openInfo(kind) {
    if (!state.data) return;
    const meta = state.data.meta || {};
    const sources = Array.isArray(state.data.sources) ? state.data.sources.filter(isObj) : [];
    if (kind === "about") {
      els.infoTitle.textContent = "看板说明";
      els.infoBody.innerHTML = `<div class="info-summary">本看板聚合公开财经新闻、官方政策、行业进展与全球重大事件，借助 AI 提取核心事实并梳理财经影响链。所有内容公开只读，不含任何交易指令或收益承诺。</div>
        <div class="info-section"><h3>重要程度（P0–P3）</h3><p>P0 极其重要 · P1 很重要 · P2 重要 · P3 一般。重要程度会直接影响排序，P0 事件在卡片顶部明确标注“极其重要”。</p></div>
        <div class="info-section"><h3>影响等级（P0–P5）</h3><p>P0 极强 · P1 很强 · P2 强 · P3 中等 · P4 一般 · P5 观察。用来衡量事件对行业与个股的潜在影响力度，不代表涨跌概率。</p></div>
        <div class="info-section"><h3>关联度</h3><p>强相关、中等、弱相关反映事件与板块、个股业务基本面的关联紧密程度。表格默认仅展示重要程度 P0–P2 的条目，可在表格内切换为全部级别。</p></div>
        <div class="info-section"><h3>解读方式</h3><p>AI 深度解读由模型对核心事实、影响方向与传导逻辑进行结构化分析；当个别条目未完成 AI 解读或输出校验未通过时，会使用规则摘要兜底，并在卡片上标明“规则摘要”。</p></div>
        <div class="info-section"><h3>更新与时间</h3><p>自动任务每天北京时间 09:00 与 21:00 抓取并更新看板；企业微信“每日总结”每天 21:00 自动推送一次，09:00 不推送。手动运行时可选择是否推送或仅预览。页面上的发布时间、更新时间与日期均按北京时间显示。抓取失败时会保留上次已生成的数据并显示更新时间。</p></div>
        <div class="info-section"><h3>筛选与导出</h3><p>支持按关键词、行业、板块（可多选）、关联个股与重要等级筛选。在“利好表格”中点击“导出 Excel/CSV”或“导出 JSON”，可以下载当前筛选与排序后的全部结果；CSV 带 BOM，可直接用 Excel 打开。</p></div>
        <div class="info-section"><h3>合规边界</h3><p>不提供买卖点、不承诺收益、不构成投资建议。个股仅限资讯明确提及或能够强关联的公司，并给出理由与置信度；没有明确对应时显示“未明确对应个股”。原始信源链接均在卡片与详情中提供。</p></div>
        <div class="info-note">${escapeHtml(state.data.disclaimer || DEFAULT_DISCLAIMER)}<br>信源抓取遵循 robots 与公开访问原则；不抓取登录、付费墙或受限制内容。</div>`;
      openSheet(els.infoSheet);
      return;
    }

    els.infoTitle.textContent = "数据来源与运行状态";
    const okCount = sources.filter((source) => normalizeSourceStatus(source.status, source.error) === "ok").length;
    const failedCount = sources.filter((source) => normalizeSourceStatus(source.status, source.error) === "failed").length;
    const disabledCount = sources.length - okCount - failedCount;
    const rows = sources.map((source) => {
      const status = normalizeSourceStatus(source.status, source.error);
      const label = status === "ok" ? "正常" : status === "failed" ? "失败" : "暂停";
      const name = escapeHtml(source.name || source.id || "未命名来源");
      const category = CATEGORY_LABELS[String(source.category || "")] || escapeHtml(source.category || "其他");
      const parts = [];
      if (status === "ok") parts.push(`本次抓取 ${Number(source.fetched) || 0} 条，保留 ${Number(source.kept) || 0} 条`);
      if (status === "failed") parts.push(`抓取失败${source.error ? `：${String(source.error).slice(0, 160)}` : ""}`);
      if (status === "disabled") parts.push("当前已暂停或未启用");
      if (source.last_success_at) parts.push(`上次成功 ${formatShort(source.last_success_at)}`);
      if (source.last_attempt_at) parts.push(`最近检查 ${formatShort(source.last_attempt_at)}`);
      return `<div class="status-row">
        <span class="status-dot ${status}" aria-hidden="true"></span>
        <div class="status-main">
          <div class="status-name">${name} <span style="font-weight:400;color:#9a9183;font-size:10px">· ${category}</span></div>
          <div class="status-sub">${escapeHtml(parts.join(" · ") || "暂无运行记录")}</div>
        </div>
        <span class="status-state">${label}</span>
      </div>`;
    }).join("");
    const aiCount = Number(meta.ai_count) || 0;
    const ruleCount = Number(meta.rule_count) || 0;
    els.infoBody.innerHTML = `<div class="info-summary">共 ${sources.length} 个信源：正常 ${okCount} 个，失败 ${failedCount} 个，暂停 ${disabledCount} 个。抓取失败的信源会保留上次已成功入库的数据，不会清空看板；错误信息已做脱敏处理。</div>
      <div class="status-list">${rows || '<span class="no-stock">暂无信源状态记录</span>'}</div>
      <div class="info-section"><h3>更新与时间</h3>
        <div class="kv-list">
          <div class="kv-row"><span>数据更新时间</span><b>${escapeHtml(formatFull(meta.data_updated_at))}</b></div>
          <div class="kv-row"><span>最近抓取检查</span><b>${escapeHtml(formatFull(meta.last_checked_at))}</b></div>
          <div class="kv-row"><span>自动更新</span><b>每日 09:00 / 21:00 抓取更新（北京时间）</b></div>
          <div class="kv-row"><span>自动推送</span><b>每日 21:00 企业微信每日总结</b></div>
          <div class="kv-row"><span>最近推送</span><b>${escapeHtml(pushStatusText(meta))}</b></div>
          <div class="kv-row"><span>公开解读</span><b>AI ${aiCount} 条 · 规则 ${ruleCount} 条</b></div>
        </div>
      </div>
      <div class="info-section"><h3>说明</h3><p>资讯解读由 AI 与规则摘要共同组成，个别条目可能处于规则摘要兜底模式。请以原始信源和正式公告为准；本看板仅供信息参考，不构成投资建议。</p></div>
      <div class="info-note">${escapeHtml(state.data.disclaimer || DEFAULT_DISCLAIMER)}</div>`;
    openSheet(els.infoSheet);
  }

  /* ---------- Loading and fatal states ---------- */

  function showLoading() {
    els.feed.hidden = false;
    els.feedHead.hidden = true;
    els.tableSection.hidden = true;
    els.emptyState.hidden = true;
    els.feed.innerHTML = '<div class="feed-empty"><h3>正在载入情报…</h3><p>正在获取最新财经资讯与解读。</p></div>';
  }

  function showFatal(error) {
    if (els.calendarSection) els.calendarSection.hidden = true;
    els.eventPanel.hidden = true;
    els.dashboardStrip.hidden = true;
    els.ruleNotice.hidden = true;
    els.channelTabs.hidden = true;
    if (els.toolbar) els.toolbar.hidden = true;
    els.filterPanel.hidden = true;
    els.activeFilters.hidden = true;
    els.feedHead.hidden = true;
    els.tableSection.hidden = true;
    els.emptyState.hidden = true;
    els.feed.hidden = false;
    els.feed.innerHTML = `<div class="fatal-error"><h2>数据暂时无法加载</h2><p>看板本身可以打开，但数据文件读取失败（${escapeHtml(error && error.message ? error.message : "未知错误")}）。这通常是网络波动或部署尚未完成，稍后重试即可。</p><button type="button" id="retryLoad">重新加载</button></div>`;
    els.updatedAt.textContent = "数据加载失败";
    els.disclaimer.textContent = DEFAULT_DISCLAIMER;
    els.openSources.hidden = true;
    els.openAbout.hidden = true;
  }

  /* ---------- User actions ---------- */

  function setSearchQuery(value) {
    state.query = String(value || "").slice(0, 120);
    els.searchClear.hidden = !state.query;
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(renderAll, 120);
  }

  function clearAllFilters() {
    state.query = "";
    state.industry = "";
    state.sectors.clear();
    state.stock = "";
    state.level = "";
    els.searchInput.value = "";
    els.searchClear.hidden = true;
    renderAll();
  }

  function resetTableFilters() {
    state.tableSector = "";
    state.tableImpact = "";
    state.tableRelevance = "";
    state.tableImportance = "important";
    state.tableSort = "impact";
    state.tableAll = false;
    renderAll();
  }

  function chooseDate(date) {
    const cal = Array.isArray(state.data.calendar) ? state.data.calendar : [];
    if (!cal.some((entry) => entry && entry.date === date)) return;
    state.selectedDate = date;
    state.tableAll = false;
    renderAll();
    requestAnimationFrame(() => scrollSelectedChip(true));
  }

  function goToLatestOrToday() {
    let target = state.today;
    if (!getDateItems(target).length) {
      const cal = Array.isArray(state.data.calendar) ? state.data.calendar : [];
      const latest = cal.slice().reverse().find((entry) => entry && entry.has_data && getDateItems(entry.date).length);
      if (latest) target = latest.date;
    }
    state.selectedDate = target;
    state.tableAll = false;
    renderAll();
    requestAnimationFrame(() => scrollSelectedChip(true));
  }

  function chooseTab(tab) {
    if (!["important", "domestic", "international", "table"].includes(tab)) return;
    state.tab = tab;
    state.tableAll = false;
    renderAll();
  }

  function toggleFilterSector(name) {
    if (!name) return;
    if (state.sectors.has(name)) state.sectors.delete(name);
    else state.sectors.add(name);
    renderAll();
  }

  function filterByCardSector(name) {
    if (!name) return;
    state.sectors = new Set([name]);
    state.allSectors = true;
    renderAll();
    showToast(`已按板块筛选：${name}`);
  }

  function toggleLevel(level) {
    if (!LEVELS.includes(level)) return;
    state.level = state.level === level ? "" : level;
    renderAll();
  }

  function applyClearFilter(kind, value) {
    if (kind === "query") {
      state.query = "";
      els.searchInput.value = "";
      els.searchClear.hidden = true;
    } else if (kind === "industry") {
      state.industry = "";
    } else if (kind === "sector") {
      state.sectors.delete(value);
    } else if (kind === "stock") {
      state.stock = "";
    } else if (kind === "level") {
      state.level = "";
    }
    renderAll();
  }

  async function copyShareUrl() {
    const url = window.location.href;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(url);
      } else {
        throw new Error("clipboard unavailable");
      }
      showToast("链接已复制，可直接分享");
    } catch (_) {
      try {
        const area = document.createElement("textarea");
        area.value = url;
        area.setAttribute("readonly", "");
        area.style.position = "fixed";
        area.style.left = "-9999px";
        document.body.appendChild(area);
        area.select();
        const ok = document.execCommand("copy");
        area.remove();
        if (!ok) throw new Error("copy failed");
        showToast("链接已复制，可直接分享");
      } catch (__) {
        showToast("复制失败，请手动复制浏览器地址栏链接");
      }
    }
  }

  /* ---------- Event wiring ---------- */

  function bindStaticEvents() {
    els.searchInput.addEventListener("compositionstart", () => { isComposing = true; });
    els.searchInput.addEventListener("compositionend", () => {
      isComposing = false;
      setSearchQuery(els.searchInput.value);
    });
    els.searchInput.addEventListener("input", () => {
      state.query = els.searchInput.value.slice(0, 120);
      els.searchClear.hidden = !state.query;
      if (isComposing) return;
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(renderAll, 120);
    });
    els.searchClear.addEventListener("click", () => {
      state.query = "";
      els.searchInput.value = "";
      els.searchClear.hidden = true;
      window.clearTimeout(searchTimer);
      renderAll();
      els.searchInput.focus();
    });
    els.filterToggle.addEventListener("click", () => {
      state.filtersOpen = !state.filtersOpen;
      applyFilterPanelState();
      syncUrl();
    });
    els.industryFilter.addEventListener("change", () => {
      state.industry = els.industryFilter.value;
      renderAll();
    });
    els.stockFilter.addEventListener("change", () => {
      state.stock = els.stockFilter.value;
      renderAll();
    });
    els.clearSectors.addEventListener("click", () => {
      state.sectors.clear();
      renderAll();
    });
    els.clearLevel.addEventListener("click", () => {
      state.level = "";
      renderAll();
    });
    els.moreSectors.addEventListener("click", () => {
      state.allSectors = !state.allSectors;
      renderFilterOptions(getDateItems(state.selectedDate));
      syncUrl();
    });
    els.tableSector.addEventListener("change", () => {
      state.tableSector = els.tableSector.value;
      state.tableAll = false;
      renderAll();
    });
    els.tableImpact.addEventListener("change", () => {
      state.tableImpact = els.tableImpact.value;
      state.tableAll = false;
      renderAll();
    });
    els.tableRelevance.addEventListener("change", () => {
      state.tableRelevance = els.tableRelevance.value;
      state.tableAll = false;
      renderAll();
    });
    els.tableImportance.addEventListener("change", () => {
      state.tableImportance = els.tableImportance.value;
      state.tableAll = false;
      renderAll();
    });
    els.tableSort.addEventListener("change", () => {
      state.tableSort = els.tableSort.value;
      state.tableAll = false;
      renderAll();
    });
    els.tableReset.addEventListener("click", resetTableFilters);
    els.shareButton.addEventListener("click", copyShareUrl);
    els.openSources.addEventListener("click", () => openInfo("sources"));
    els.openAbout.addEventListener("click", () => openInfo("about"));
    els.openPushPreview.addEventListener("click", openPushPreview);
    els.exportCsv.addEventListener("click", () => exportCurrentTable("csv"));
    els.exportJson.addEventListener("click", () => exportCurrentTable("json"));
    els.detailClose.addEventListener("click", closeSheet);
    els.infoClose.addEventListener("click", closeSheet);
    els.sheetBackdrop.addEventListener("click", closeSheet);
    document.addEventListener("click", handleDelegatedClick);
    document.addEventListener("keydown", handleKeydown);
  }

  function handleDelegatedClick(event) {
    const target = event.target && event.target.nodeType === 1 ? event.target : null;
    if (!target) return;

    const clearFilter = target.closest("[data-clear-filter]");
    if (clearFilter) {
      event.preventDefault();
      applyClearFilter(clearFilter.dataset.clearFilter || "", clearFilter.dataset.value || "");
      return;
    }
    if (target.closest("#clearAllFilters")) {
      event.preventDefault();
      clearAllFilters();
      return;
    }
    if (target.closest("#feedEmptyReset")) {
      event.preventDefault();
      clearAllFilters();
      return;
    }
    if (target.closest("#tableEmptyReset")) {
      event.preventDefault();
      resetTableFilters();
      return;
    }
    if (target.closest("#tableMoreBtn")) {
      event.preventDefault();
      state.tableAll = !state.tableAll;
      renderAll();
      return;
    }
    if (target.closest("#emptyBackToday")) {
      event.preventDefault();
      goToLatestOrToday();
      return;
    }
    if (target.closest("#retryLoad")) {
      event.preventDefault();
      window.location.reload();
      return;
    }
    const tabButton = target.closest("[data-tab]");
    if (tabButton) {
      event.preventDefault();
      chooseTab(tabButton.dataset.tab || "");
      return;
    }
    const dateButton = target.closest("[data-date]");
    if (dateButton) {
      event.preventDefault();
      chooseDate(dateButton.dataset.date || "");
      return;
    }
    const filterSector = target.closest("[data-filter-sector]");
    if (filterSector) {
      event.preventDefault();
      toggleFilterSector(filterSector.dataset.filterSector || "");
      return;
    }
    const levelButton = target.closest("[data-level]");
    if (levelButton) {
      event.preventDefault();
      toggleLevel(levelButton.dataset.level || "");
      return;
    }
    const cardSector = target.closest(".news-card [data-sector]");
    if (cardSector) {
      event.preventDefault();
      filterByCardSector(cardSector.dataset.sector || "");
      return;
    }
    if (target.closest("a")) return;
    const card = target.closest(".news-card[data-id], .bull-table tbody tr[data-id]");
    if (card) {
      event.preventDefault();
      openDetail(card.dataset.id || "");
    }
  }

  function handleKeydown(event) {
    if (event.key === "Escape" && state.openSheet) {
      event.preventDefault();
      closeSheet();
      return;
    }
    if (state.openSheet) return;
    if (event.key !== "Enter" && event.key !== " ") return;
    const target = event.target && event.target.nodeType === 1 ? event.target : null;
    if (!target) return;
    if (target.closest("a, button, input, select, textarea")) return;
    const card = target.closest(".news-card[data-id], .bull-table tbody tr[data-id]");
    if (!card) return;
    event.preventDefault();
    openDetail(card.dataset.id || "");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
