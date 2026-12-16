const CATALOG_TABS = new Set(["bestsellers", "recent", "catalog", "creator", "sales", "owned"]);
const TAB_LABELS = {
  catalog: tr("全部市场"), bestsellers: tr("人气榜"), recent: tr("最近更新"), creator: tr("创作者"),
  creators: tr("创作者"), sales: tr("打折监控"), updates: tr("更新记录"), owned: tr("我的库存"), profile: tr("个人主页"),
};
const CATEGORY_LABELS = {
  "Add-On": tr("AddOn"), World: tr("世界"), "Mash-Up": tr("混搭"),
  "Texture Pack": tr("材质"), "Skin Pack": tr("皮肤"), All: tr("全部"), Other: tr("其他"),
};

const DEFAULT_ROUTE = {
  tab: "catalog",
  creator: "",
  search: "",
  creatorSearch: "",
  itemId: "",
  itemTitle: "",
  category: "Add-On",
  onlyPaid: true,
  ownership: "",
  sort: "popular_desc",
  viewMode: "grid",
  page: 1,
  updateType: "All",
  updateSearch: "",
  updateOnlyOwned: false,
};
const state = {
  ...DEFAULT_ROUTE,
  pageSize: 24,
  status: null,
  pollTimer: null,
  detailOpen: false,
};

const cardShotCache = {};
const cardShotIndex = {};
const PROFILE_STORAGE = "bv_profile_snapshot_v1";
let profileView = { revision: "" };
let statusRequest = 0;
let statusCheck;
let statusDisconnected = false;
let itemsController = null;
let catalogRequest = 0;
let detailRequest = 0;
let creatorsRequest = 0;
let updatesRequest = 0;
let deviceLoginRequest = 0;
let creators = null;
const searchInput = document.getElementById("searchInput");
let searchTimer = null;
let updTimer = null;
let activePage = null;
let restoringScroll = false;
const pageScroll = new Map();
const catalogSnapshots = new Map();

function skeletonLine(width) {
  return `<span class="skeleton-line skeleton-fill" style="--skeleton-width:${width}"></span>`;
}

function finishImageLoading(event) {
  const image = event.target;
  if (!(image instanceof HTMLImageElement)) return;
  const fallback = image.dataset.fallbackSrc;
  delete image.dataset.fallbackSrc;
  if (event.type === "error" && fallback) {
    setImageSource(image, fallback);
    return;
  }
  image.classList.remove("skeleton-fill");
}
document.addEventListener("load", finishImageLoading, true);
document.addEventListener("error", finishImageLoading, true);

function setImageSource(image, url) {
  if (image.getAttribute("src") === url) return;
  delete image.dataset.fallbackSrc;
  image.classList.add("skeleton-fill");
  image.src = url;
}

function coverAttributes(cached, original, eager = false) {
  if (!original) return "";
  const fallback = cached ? ` data-fallback-src="${escapeHtml(original)}"` : "";
  return `src="${escapeHtml(cached || original)}" class="skeleton-fill" decoding="async"${fallback}
    ${eager ? 'fetchpriority="high"' : 'loading="lazy"'}`;
}

function showToast(msg, duration = 3400) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add("hidden"), duration);
}

function fmtDate(iso) {
  if (!iso) return "-";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso.slice(0, 10);
    return d.toLocaleDateString(uiLocale, { year: "numeric", month: "2-digit", day: "2-digit" });
  } catch {
    return iso.slice(0, 10);
  }
}

function fmtFullDate(iso) {
  if (!iso) return "-";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso.slice(0, 10);
    return d.toLocaleDateString(uiLocale, { year: "numeric", month: "long", day: "numeric", weekday: "long" });
  } catch {
    return iso.slice(0, 10);
  }
}

function fmtDateTime(iso) {
  if (!iso) return "-";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleString(uiLocale, { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
  } catch {
    return iso;
  }
}

function contentUpdatedAt(item) {
  const updateTime = Date.parse(item.content_updated_at);
  const releaseTime = Date.parse(item.released_at);
  return Number.isFinite(updateTime) && (!Number.isFinite(releaseTime) || updateTime > releaseTime)
    ? item.content_updated_at
    : "";
}

function renderMarketDate(item, sort) {
  const update = sort === "recent_desc" ? contentUpdatedAt(item) : "";
  const date = update || item.released_at;
  if (!date) return "–";
  return `<time class="market-date" datetime="${escapeHtml(date)}" title="${fmtDateTime(date)}">${update ? tr("更新") : tr("上架")} · ${fmtDate(date)}</time>`;
}

function fmtPriceLabel(mc, withUnit = true) {
  if (!(mc > 0)) return tr("免费");
  const amount = fmtRatingNum(mc);
  return withUnit ? tr("{0} MC", amount) : amount;
}

function fmtRatingNum(n) {
  return Number(n || 0).toLocaleString(uiLocale);
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function categoryName(category) {
  return Object.hasOwn(CATEGORY_LABELS, category) ? CATEGORY_LABELS[category] : category;
}

function catIcon(cat) {
  const icons = {
    "Add-On": `<svg class="ui-ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19.439 7.85c-.049.322.059.648.289.878l1.568 1.568c.47.47.706 1.087.706 1.704s-.235 1.233-.706 1.704l-1.611 1.611a.98.98 0 0 1-.837.276c-.47-.07-.802-.48-.968-.925a2.501 2.501 0 1 0-3.214 3.214c.446.166.855.497.925.968a.979.979 0 0 1-.276.837l-1.61 1.61a2.404 2.404 0 0 1-1.705.707 2.402 2.402 0 0 1-1.704-.706l-1.568-1.568a1.026 1.026 0 0 0-.877-.29c-.493.074-.84.504-1.02.968a2.5 2.5 0 1 1-3.237-3.237c.464-.18.894-.527.967-1.02a1.026 1.026 0 0 0-.289-.877l-1.568-1.568A2.402 2.402 0 0 1 1.998 12c0-.617.236-1.234.706-1.704L4.23 8.77c.24-.24.581-.353.917-.303.515.077.877.528 1.073 1.01a2.5 2.5 0 1 0 3.259-3.259c-.482-.196-.933-.558-1.01-1.073-.05-.336.062-.676.303-.917l1.525-1.525A2.402 2.402 0 0 1 12 1.998c.617 0 1.234.236 1.704.706l1.568 1.568c.23.23.556.338.877.29.493-.074.84-.504 1.02-.968a2.5 2.5 0 1 1 3.237 3.237c-.464.18-.894.527-.967 1.02Z"/></svg>`,
    World: `<svg class="ui-ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/></svg>`,
    "Mash-Up": `<svg class="ui-ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/></svg>`,
    "Texture Pack": `<svg class="ui-ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18.376 2.622a1 1 0 1 1 3.002 3.002L17.36 9.643a.5.5 0 0 0 0 .707l.944.944a2.41 2.41 0 0 1 0 3.408l-.944.944a.5.5 0 0 1-.707 0L8.354 7.348a.5.5 0 0 1 0-.707l.944-.944a2.41 2.41 0 0 1 3.408 0l.944.944a.5.5 0 0 0 .707 0z"/><path d="M9 8c-1.804 2.71-3.97 3.46-6.583 3.948a.507.507 0 0 0-.302.819l7.32 8.883a1 1 0 0 0 1.185.204C12.735 20.405 16 16.792 16 15"/></svg>`,
    "Skin Pack": `<svg class="ui-ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.38 3.46 16 2a4 4 0 0 1-8 0L3.62 3.46a2 2 0 0 0-1.34 2.23l.58 3.47a1 1 0 0 0 .99.84H6v10c0 1.1.9 2 2 2h8a2 2 0 0 0 2-2V10h2.15a1 1 0 0 0 .99-.84l.58-3.47a2 2 0 0 0-1.34-2.23z"/></svg>`,
  };
  return icons[cat] || `<svg class="ui-ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="14" height="14" x="5" y="5" rx="2"/></svg>`;
}

function renderDiamondPips(avg) {
  const filled = Math.round(Number(avg || 0));
  let html = `<span class="diamond-pips" title="${avg || 0} / 5">`;
  for (let i = 1; i <= 5; i++) {
    html += `<span class="${i <= filled ? "pip-on" : "pip-off"}">◆</span>`;
  }
  html += `</span>`;
  return html;
}

function changeTypeBadge(type) {
  const map = {
    content_update: [tr("资源包更新"), "badge-update"],
    discount_start: [tr("开启打折"), "badge-sale"],
    price_drop: [tr("价格下调"), "badge-owned"],
    discount_end: [tr("折扣结束"), "badge-cat"],
    price_up: [tr("价格上调"), "badge-cat"],
  };
  const [label, cls] = map[type] || [type, "badge-cat"];
  return `<span class="badge ${cls}">${label}</span>`;
}

function renderUpdateText(update, summaryClass, diffClass) {
  let diff = "";
  if (update.change_type === "content_update") {
    const version = (value) => value?.match(/(?:^|\s)ver:(\S+)/)?.[1] || value?.match(/^v(\S+)$/)?.[1];
    const previous = version(update.old_value);
    const latest = version(update.new_value);
    if (previous && latest && previous !== latest) diff = `${tr("包版本")} ${previous} → ${latest}`;
    else if (latest || previous) diff = `${tr("包版本")} ${latest || previous}`;
  } else if ((uiLocale !== "ja-JP" || !update.summary) && (update.old_value || update.new_value)) {
    diff = `${update.old_value || "-"} → ${update.new_value || "-"}`;
  }
  const summary = (update.change_type === "content_update" ? update.summary : localizedPrice(update.summary)) || tr("作者暂未提供本次更新的详细说明。");
  return `<div class="${summaryClass}">${escapeHtml(summary)}</div>${diff ? `<div class="${diffClass}">${escapeHtml(diff)}</div>` : ""}`;
}

async function apiFetch(url, { onResponse, ...options } = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await resp.json().catch(() => {
    if (options.signal?.aborted) throw options.signal.reason;
    return {};
  });
  if (!resp.ok) {
    const error = new Error(localizedError(data.detail || data.message) || `${tr("请求失败")} (${resp.status})`);
    error.status = resp.status;
    throw error;
  }
  onResponse?.(resp);
  return data;
}

const PUBLIC_MARKET_CACHE = "bedrockvault-market-v1";
const CARD_CACHE_FIELDS = "id title titles creator_name category thumbnail_url screenshots media_checked current_price discount_percent is_on_sale rating_average rating_count last_modified_date released_at content_updated_at cover_url";
const UPDATE_CACHE_FIELDS = "item_id item_title titles change_type summary old_value new_value item_modified_date detected_at category creator_name thumbnail_url";
const publicSnapshots = new WeakSet();
let marketCacheWrites = Promise.resolve();

function cacheFields(data, fields) {
  return Object.fromEntries(fields.split(" ").filter(key => Object.hasOwn(data, key)).map(key => [key, data[key]]));
}

function marketCacheProjection(path, data) {
  if (path === "api/items") {
    return {
      ...cacheFields(data, "total page page_size creator_group_name creator_website_url chunk_synced_at"),
      items: data.items.map(item => cacheFields(item, CARD_CACHE_FIELDS)),
    };
  }
  if (path === "api/updates") {
    return { updates: data.updates.map(update => cacheFields(update, UPDATE_CACHE_FIELDS)) };
  }
  if (path === "api/creators") {
    return { creators: data.creators.map(creator => cacheFields(creator, "creator_name aliases item_count average_rating website_url")) };
  }
  const detail = cacheFields(data, `${CARD_CACHE_FIELDS} creator_group_name creator_website_url description descriptions version_label public_changelog panorama_url min_client_version lowest_price`);
  detail.documentation_link = data.documentation_link ? cacheFields(data.documentation_link, "kind url") : null;
  detail.rating_breakdown = Object.fromEntries(Object.entries(data.rating_breakdown || {})
    .map(([star, rating]) => [star, cacheFields(rating, "percent")]));
  detail.price_history = (data.price_history || []).map(price => cacheFields(price, "price recorded_at"));
  detail.update_logs = (data.update_logs || []).map(update => cacheFields(update, UPDATE_CACHE_FIELDS));
  return detail;
}

function writeMarketSnapshot(url, path, data, version) {
  if (!version || !window.caches) return;
  const write = marketCacheWrites.then(async () => {
    const text = JSON.stringify({ version, savedAt: Date.now(), data: marketCacheProjection(path, data) });
    if (new Blob([text]).size > 256 * 1024) return;
    const cache = await caches.open(PUBLIC_MARKET_CACHE);
    await cache.put(url, new Response(text, { headers: { "Content-Type": "application/json" } }));
    const keys = await cache.keys();
    if (keys.length > 100) await Promise.all(keys.slice(0, keys.length - 100).map(key => cache.delete(key)));
  });
  marketCacheWrites = write.catch(() => {});
}

async function fetchMarket(url, options, onRefresh, { initialData = null, force = false } = {}) {
  const [path, query = ""] = url.split("?");
  const params = new URLSearchParams(query);
  const key = new URL(url, location.href).href;
  const signals = () => {
    const timeout = AbortSignal.timeout(path.startsWith("api/items/") ? 20000 : 15000);
    return options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;
  };
  if (!window.caches || ["only_owned", "only_unowned"].some(filter => params.get(filter) === "true")) {
    return initialData || apiFetch(url, { ...options, signal: signals() });
  }
  if (initialData) {
    writeMarketSnapshot(key, path, initialData, initialData.market_version);
    return initialData;
  }

  const fromNetwork = async () => {
    let version;
    const data = await apiFetch(url, { ...options, signal: signals(), onResponse: response => {
      version = response.headers.get("X-Bedrock-Market-Version");
    } });
    writeMarketSnapshot(key, path, data, version);
    return data;
  };
  if (force) return fromNetwork();

  let snapshot;
  try {
    const saved = await (await caches.open(PUBLIC_MARKET_CACHE)).match(key);
    snapshot = await saved?.json();
  } catch {}
  if (!snapshot?.data) return fromNetwork();
  if (options.signal?.aborted) throw options.signal.reason;
  publicSnapshots.add(snapshot.data);

  (async () => {
    await statusCheck;
    const needsOwnership = path !== "api/creators" && state.signedIn;
    const detailsStale = path.startsWith("api/items/") && Date.now() - snapshot.savedAt > 30 * 60 * 1000;
    if (!needsOwnership && !detailsStale && snapshot.version === state.marketVersion) return;
    if (options.signal?.aborted) return;
    const revision = profileView.revision;
    const fresh = await fromNetwork();
    if (revision !== profileView.revision) return;
    const hasOwnership = fresh.is_owned || fresh.items?.some(item => item.is_owned) || fresh.updates?.some(update => update.is_owned);
    if (hasOwnership || JSON.stringify(marketCacheProjection(path, fresh)) !== JSON.stringify(snapshot.data)) onRefresh(fresh);
  })().catch(() => {});
  return snapshot.data;
}

window.toggleSidebar = function () {
  const collapsed = document.body.classList.toggle("sidebar-collapsed");
  try {
    localStorage.setItem("bv_sidebar_collapsed", collapsed ? "1" : "0");
  } catch {}
};

// Restore saved sidebar state on load
try {
  if (localStorage.getItem("bv_sidebar_collapsed") === "1") {
    document.body.classList.add("sidebar-collapsed");
  }
} catch {}

function updatePressedState(button, pressed) {
  button.classList.toggle("active", pressed);
  button.setAttribute("aria-pressed", String(pressed));
}

function updateSelectedCategory() {
  document.querySelectorAll("#categoryTabs .category-btn").forEach((button) => {
    updatePressedState(button, button.dataset.cat === state.category);
  });
  document.getElementById("categorySelect").value = state.category;
}

window.toggleOnlyPaid = function () {
  state.onlyPaid = !state.onlyPaid;
  updatePressedState(document.getElementById("btnOnlyPaid"), state.onlyPaid);
  state.page = 1;
  savePageState();
  loadItems();
};

function updateOwnershipFilters() {
  for (const [value, id] of [["owned", "btnOnlyOwned"], ["unowned", "btnOnlyUnowned"]]) {
    const button = document.getElementById(id);
    button.classList.toggle("hidden", state.tab === "owned");
    updatePressedState(button, state.ownership === value);
  }
}

window.toggleOwnership = function (value) {
  state.ownership = state.ownership === value ? "" : value;
  updateOwnershipFilters();
  state.page = 1;
  savePageState();
  loadItems();
};

function creatorHref(name = "") {
  return routeHref({ tab: name ? "creator" : "creators", creator: name });
}

function openCreatorRoute(href) {
  const creator = new URL(href, location.href).searchParams.get("creator")?.trim() || "";
  switchTab(creator ? "creator" : "creators", { creator });
}

function currentRoute() {
  return Object.fromEntries(Object.keys(DEFAULT_ROUTE).map(key => [key, state[key]]));
}

function tabRoute(route, tab) {
  const defaults = {
    catalog: { sort: "popular_desc", onlyPaid: true },
    bestsellers: { sort: "popular_desc", onlyPaid: true },
    recent: { sort: "recent_desc", onlyPaid: true },
    sales: { sort: "discount_desc", onlyPaid: false },
    creator: { sort: "popular_desc", onlyPaid: false },
    owned: { sort: "modified_desc", onlyPaid: false },
  };
  return {
    ...route, ...defaults[tab], tab, ownership: "", category: DEFAULT_ROUTE.category, page: 1, search: "", creator: "", itemId: "", itemTitle: "",
  };
}

function routeHref(route) {
  const url = new URL(location.pathname, location.origin);
  if (route.itemId) url.searchParams.set("item", route.itemId);
  else if (route.tab === "creator") url.searchParams.set("creator", route.creator);
  else if (route.tab === "catalog" && route.search) url.searchParams.set("q", route.search);
  else if (route.tab !== "catalog") url.hash = route.tab;
  return url.pathname + url.search + url.hash;
}

function routeFromLocation() {
  const params = new URLSearchParams(location.search);
  const itemId = params.get("item")?.trim();
  if (itemId) return { ...DEFAULT_ROUTE, itemId };
  const creator = params.get("creator")?.trim();
  if (creator) return { ...tabRoute(DEFAULT_ROUTE, "creator"), creator };
  const tab = location.hash.slice(1);
  if (tab !== "creator" && tab !== "catalog" && Object.hasOwn(TAB_LABELS, tab)) {
    return tabRoute(DEFAULT_ROUTE, tab);
  }
  return { ...DEFAULT_ROUTE, search: params.get("q")?.trim() || "" };
}

function routeLabel(route) {
  if (route.itemId) return route.itemTitle || tr("商品详情");
  const label = route.creator || (route.search ? tr("搜索「{0}」", route.search) : TAB_LABELS[route.tab]);
  return route.page > 1 ? `${label} · ${tr("第 {0} 页", route.page)}` : label;
}

function renderBrowsePath() {
  const trail = document.getElementById("browseTrail");
  const here = routeLabel(activePage.route);
  const separator = '<span class="browse-separator" aria-hidden="true">›</span>';
  trail.innerHTML = activePage.ancestors.map((page, index) => `
    <li>${index ? separator : ""}<a href="${escapeHtml(page.href)}" data-distance="${activePage.ancestors.length - index}"
      title="${escapeHtml(page.label)}">${escapeHtml(page.label)}</a></li>
  `).join("") + `<li>${activePage.ancestors.length ? separator : ""}<span aria-current="page"
    title="${escapeHtml(here)}">${escapeHtml(here)}</span></li>`;
  const route = activePage.route;
  const isMarketRoot = route.tab === "catalog" && !route.itemId && !route.search;
  document.getElementById("browseBack").classList.toggle("hidden", !activePage.ancestors.length && isMarketRoot);
  trail.scrollLeft = trail.scrollWidth;
}

function savePageState() {
  if (!activePage || history.state?.bvPage?.id !== activePage.id) return;
  const previousLabel = routeLabel(activePage.route);
  activePage.route = currentRoute();
  if (!restoringScroll) pageScroll.set(activePage.id, window.scrollY);
  activePage.scroll = pageScroll.get(activePage.id) ?? activePage.scroll;
  history.replaceState({ bvPage: activePage }, "", routeHref(activePage.route));
  if (routeLabel(activePage.route) !== previousLabel) renderBrowsePath();
}

function navigate(route, { replace = false } = {}) {
  if (!replace && Object.keys(DEFAULT_ROUTE).every(key => route[key] === state[key])) return;
  savePageState();
  const ancestors = replace ? activePage.ancestors : [
    ...activePage.ancestors, { href: routeHref(activePage.route), label: routeLabel(activePage.route) },
  ];
  const entry = { id: replace ? activePage.id : newPageId(), route, ancestors, scroll: 0 };
  if (replace) pageScroll.delete(entry.id);
  if (replace) history.replaceState({ bvPage: entry }, "", routeHref(route));
  else history.pushState({ bvPage: entry }, "", routeHref(route));
  showPage(entry);
}

function newPageId() {
  return crypto.randomUUID?.() || Math.random().toString(36).slice(2);
}

function goBack() {
  if (activePage.ancestors.length) {
    history.back();
    return;
  }
  const target = state.tab === "creator" && !state.detailOpen ? tabRoute(DEFAULT_ROUTE, "creators") : { ...DEFAULT_ROUTE };
  navigate(target, { replace: true });
}

function renderCreators() {
  if (!creators) return;
  const term = state.creatorSearch.trim().toLocaleLowerCase();
  const matches = creators.filter(creator => [creator.creator_name, ...(creator.aliases || [])]
    .some(name => name.toLocaleLowerCase().includes(term)));
  document.getElementById("creatorSummary").textContent = tr("共 {0} 位 · 有官网优先，组内按累计评价数排序", fmtRatingNum(matches.length));
  document.getElementById("creatorsList").innerHTML = matches.length ? matches.map((creator) => `
    <div class="creator-tile">
      <div class="creator-card-info">
        <a class="creator-card-name" href="${escapeHtml(creatorHref(creator.creator_name))}" data-creator-route>${escapeHtml(creator.creator_name)}</a>
        ${creator.website_url ? `<a class="creator-tile-site" href="${escapeHtml(creator.website_url)}" target="_blank" rel="noopener noreferrer" aria-label="${escapeHtml(tr("{0} 官网", creator.creator_name))}">${tr("官网")} <span aria-hidden="true">↗</span></a>` : ""}
      </div>
      <div class="creator-card-stats">
        ${Number.isFinite(creator.average_rating) ? `<span title="${tr("按作品评价数量加权")}">${tr("评分 {0}", `<strong>${creator.average_rating.toFixed(1)}/5</strong>`)}</span>` : ""}
        <span>${withUnit(`<strong>${fmtRatingNum(creator.item_count)}</strong>`, "件作品")}</span>
      </div>
    </div>
  `).join("") : `<div class="empty-state">${term ? tr("没有找到匹配的创作者。") : tr("暂无创作者。")}</div>`;
}

async function loadCreators({ force = false } = {}) {
  const request = ++creatorsRequest;
  const list = document.getElementById("creatorsList");
  if (creators) renderCreators();
  else {
    list.setAttribute("aria-busy", "true");
    list.innerHTML = `<div class="creator-tile skeleton-panel" aria-hidden="true">
      <div class="creator-card-info">${skeletonLine("min(65%, 12rem)")}${skeletonLine("2rem")}</div>
      <div class="creator-card-stats">${skeletonLine("5rem")}${skeletonLine("4rem")}</div>
    </div>`.repeat(6);
  }
  const paint = data => {
    if (request !== creatorsRequest) return;
    // Keep the API's total-rating order within each group, including cached lists.
    creators = [...data.creators].sort((a, b) => Number(Boolean(b.website_url)) - Number(Boolean(a.website_url)));
    renderCreators();
  };
  try {
    paint(await fetchMarket("api/creators?all_creators=true", {}, paint, { force }));
  } catch (e) {
    if (request === creatorsRequest && !creators) {
      list.innerHTML = `<div class="empty-state catalog-loading-error">${tr("加载创作者失败：")}${escapeHtml(e.message)}
        <button class="btn btn-secondary" onclick="loadCreators()">${tr("重试")}</button></div>`;
    }
  } finally {
    if (request === creatorsRequest) list.removeAttribute("aria-busy");
  }
}

window.setViewMode = function (mode) {
  state.viewMode = mode;
  document.getElementById("btnViewGrid").classList.toggle("active", mode === "grid");
  document.getElementById("btnViewList").classList.toggle("active", mode === "list");
  savePageState();
  loadItems();
};

function loadStatus() {
  statusCheck = refreshStatus();
  return statusCheck;
}

async function refreshStatus() {
  const request = ++statusRequest;
  try {
    const data = await apiFetch(
      state.tab === "profile" ? "api/status?watch_profile=true" : "api/status",
      { signal: AbortSignal.timeout(12000) },
    );
    if (request !== statusRequest) return;
    const reconnected = statusDisconnected;
    statusDisconnected = false;
    state.status = data;
    const s = data.stats;
    const signedIn = Boolean(data.account?.signed_in);
    const revision = data.account?.profile_revision || "";
    if (revision !== profileView.revision) {
      catalogSnapshots.clear();
      resetProfileView(revision, data.account?.profile_cache_key);
    }
    if (!signedIn) clearStoredProfile();
    if (state.tab === "profile") {
      profileView.targetVersion = data.profile_version || null;
      loadProfile();
    }
    if (state.signedIn && !signedIn) {
      location.reload();
      return;
    }
    state.signedIn = signedIn;
    const finishedAt = s.last_sync?.finished_at || "";
    const marketChanged = state.marketVersion !== undefined && state.marketVersion !== data.market_version;
    const syncFinished = state.lastSyncFinished !== undefined && state.lastSyncFinished !== finishedAt && finishedAt;
    state.marketVersion = data.market_version;
    state.lastSyncFinished = finishedAt;
    // A cached page can open while the first status and catalog requests both fail.
    if (reconnected || marketChanged || syncFinished) {
      catalogSnapshots.clear();
      if (state.tab === "updates") loadUpdates({ background: true });
      else if (state.tab === "creators") loadCreators({ force: true });
      else if (CATALOG_TABS.has(state.tab)) loadItems({ background: true });
    }
    document.getElementById("demoBanner").classList.toggle("hidden", !data.is_demo);

    const accArea = document.getElementById("accountArea");
    if (data.account && data.account.signed_in) {
      accArea.innerHTML = `
        <div class="account-pill" style="cursor:pointer;" onclick="switchTab('profile')" title="${tr("查看个人主页与游戏数据")}">
          <span>● ${escapeHtml(data.account.gamertag || tr("已登录"))}</span>
          <button class="account-logout" onclick="event.stopPropagation(); logoutMs()" title="${tr("退出微软账号")}">${tr("退出")}</button>
        </div>
      `;
    } else {
      accArea.innerHTML = `<button class="btn btn-emerald btn-full" onclick="openLoginModal()">${tr("登录微软账号")}</button>`;
    }
    accArea.removeAttribute("aria-busy");
  } catch (e) {
    if (request !== statusRequest) return;
    statusDisconnected = true;
    if (!state.status) {
      const accArea = document.getElementById("accountArea");
      accArea.innerHTML = `<button class="btn btn-emerald btn-full" onclick="openLoginModal()">${tr("登录微软账号")}</button>`;
      accArea.removeAttribute("aria-busy");
      if (state.tab === "profile") {
        profileMessage(document.getElementById("profileContent"), tr("暂时无法获取账号状态。"), "retry");
      }
    }
    console.error(e);
  }
}

window.switchTab = function (tab, options = {}) {
  navigate({ ...tabRoute(currentRoute(), tab), ...options });
};

function showPage(entry, { initialData = null, restore = false } = {}) {
  clearTimeout(searchTimer);
  clearTimeout(updTimer);
  if (!document.getElementById("lightboxModal").classList.contains("hidden")) closeLightbox();
  if (!document.getElementById("loginModal").classList.contains("hidden")) closeLoginModal();
  activePage = entry;
  Object.assign(state, DEFAULT_ROUTE, entry.route);
  state.detailOpen = Boolean(state.itemId);
  ++detailRequest;

  const creatorDirectory = state.tab === "creators" && !state.detailOpen;
  searchInput.value = creatorDirectory ? state.creatorSearch : state.search;
  searchInput.placeholder = creatorDirectory ? tr("搜索创作者…") : tr("搜索");
  searchInput.setAttribute("aria-label", creatorDirectory ? tr("搜索创作者") : tr("搜索全市场商品或作者"));
  document.querySelectorAll("#navTabs .side-btn").forEach(button => {
    const selected = button.dataset.tab === (state.tab === "creator" ? "creators" : state.tab);
    button.classList.toggle("active", selected);
  });

  updateSelectedCategory();
  document.getElementById("sortSelect").value = state.sort;
  updatePressedState(document.getElementById("btnOnlyPaid"), state.onlyPaid);
  updateOwnershipFilters();
  document.getElementById("btnViewGrid").classList.toggle("active", state.viewMode === "grid");
  document.getElementById("btnViewList").classList.toggle("active", state.viewMode === "list");
  document.getElementById("updateSearchInput").value = state.updateSearch;
  document.getElementById("updateOnlyOwned").checked = state.updateOnlyOwned;
  document.querySelectorAll("#updateTypePills .f-chip").forEach(button => {
    button.classList.toggle("active", button.dataset.type === state.updateType);
  });

  const catalog = !state.detailOpen && CATALOG_TABS.has(state.tab);
  if (!catalog) itemsController?.abort();
  document.getElementById("catalogControls").classList.toggle("hidden", !catalog);
  document.getElementById("catalogCategories").classList.toggle("hidden", !catalog);
  document.getElementById("viewCatalog").classList.toggle("hidden", !catalog);
  document.getElementById("viewCreators").classList.toggle("hidden", !creatorDirectory);
  document.getElementById("viewUpdates").classList.toggle("hidden", state.detailOpen || state.tab !== "updates");
  document.getElementById("viewProfile").classList.toggle("hidden", state.detailOpen || state.tab !== "profile");
  const detailView = document.getElementById("viewDetail");
  detailView.classList.toggle("hidden", !state.detailOpen);
  detailView.removeAttribute("aria-busy");

  renderBrowsePath();
  const top = pageScroll.get(entry.id) ?? entry.scroll;
  restoringScroll = top > 0;
  window.scrollTo({ top: 0, behavior: "instant" });
  let content;
  if (state.detailOpen) content = renderItemDetail(state.itemId);
  else if (catalog) content = loadItems({ initialData, restore });
  else if (creatorDirectory) content = loadCreators();
  else if (state.tab === "updates") content = loadUpdates();
  else if (state.tab === "profile") {
    loadProfile();
    content = loadStatus().then(() => activePage === entry && loadProfile());
  }
  if (restoringScroll) {
    Promise.resolve(content).then(() => {
      if (activePage !== entry || !restoringScroll) return;
      window.scrollTo({ top, behavior: "instant" });
      restoringScroll = false;
    });
  }
}

async function loadItems({ background = false, initialData = null, restore = false } = {}) {
  if (!CATALOG_TABS.has(state.tab) || state.detailOpen || (background && itemsController)) return;
  itemsController?.abort();
  const request = ++catalogRequest;
  const page = activePage;
  const controller = new AbortController();
  itemsController = controller;
  const addOnCategory = state.category === "Add-On";
  const chunkPopular = state.tab === "bestsellers";
  const sort = state.sort;
  const showMarketDate = sort === "recent_desc" || sort === "newest";
  const listView = state.viewMode === "list";
  const listHead = listView ? `
    <thead>
      <tr>
        ${chunkPopular ? "<th>#</th>" : ""}
        <th>${tr("模组 / 作者")}</th>
        <th>${tr("分类")}</th>
        <th>${showMarketDate ? tr("更新 / 上架") : tr("最后更新")}</th>
        <th>${tr("评分")}</th>
        <th>${tr("价格")}</th>
        <th>${tr("状态")}</th>
      </tr>
    </thead>` : "";
  document.getElementById("creatorDirectoryLink").classList.toggle("hidden", state.tab !== "creator");
  const websiteLink = document.getElementById("creatorWebsiteLink");
  if (!background) {
    websiteLink.classList.add("hidden");
    websiteLink.removeAttribute("href");
  }
  document.getElementById("sortSelect").value = state.sort;
  const params = new URLSearchParams({
    search: state.search,
    creator: state.tab === "creator" ? state.creator : "",
    category: state.category,
    include_texture_packs: String(addOnCategory),
    chunk_popular: String(chunkPopular),
    only_sale: state.tab === "sales" ? "true" : "false",
    only_owned: String(state.tab === "owned" || state.ownership === "owned"),
    only_paid: state.onlyPaid ? "true" : "false",
    only_unowned: String(state.tab !== "owned" && state.ownership === "unowned"),
    sort,
    page: String(state.page),
    page_size: String(state.pageSize),
    compact: "true",
  });
  const query = params.toString();
  const cached = initialData || (restore && catalogSnapshots.get(query));
  const version = state.marketVersion;
  const accountRevision = profileView.revision;

  const titleMap = {
    bestsellers: tr("人气榜"),
    recent: tr("最近更新"),
    catalog: state.search ? tr("搜索结果") : tr("全部市场目录"),
    creator: state.creator,
    sales: tr("打折监控榜"),
    owned: tr("我的已购库存与 Add-On"),
  };
  const categoryLabel = categoryName(state.category);
  const catSuffix = state.category !== "All" ? ` · ${categoryLabel}` : "";
  document.getElementById("viewTitle").textContent = state.tab === "catalog" && addOnCategory && !state.search
    ? categoryLabel
    : `${titleMap[state.tab] || tr("市场库")}${catSuffix}`;

  const container = document.getElementById("itemsContainer");
  const showPlaceholder = !cached && (!background || !container.querySelector(".chunk-card, .items-list-table:not(.catalog-placeholder-table)"));
  if (showPlaceholder) {
    document.getElementById("pagination").replaceChildren();
    container.className = listView ? "table-wrap" : "chunk-grid";
    if (listView) {
      const row = `<tr>${chunkPopular ? "<td></td>" : ""}<td colspan="6">
        <div class="catalog-placeholder-list-row">
          <span class="list-thumb skeleton-fill"></span>
          <span class="catalog-placeholder-line skeleton-fill"></span>
        </div>
      </td></tr>`;
      container.innerHTML = `<table class="items-list-table catalog-placeholder-table" aria-hidden="true">
        ${listHead}<tbody>${row.repeat(6)}</tbody>
      </table>`;
    } else {
      const placeholder = `<div class="catalog-placeholder" aria-hidden="true">
        <div class="chunk-thumb-wrap skeleton-fill"></div>
        <div class="chunk-info">
          <div class="chunk-row-1 catalog-placeholder-heading">
            <span class="catalog-placeholder-line skeleton-fill"></span>
          </div>
          ${showMarketDate ? '<div class="market-date catalog-placeholder-date"><span class="catalog-placeholder-line skeleton-fill"></span></div>' : ""}
        </div>
      </div>`;
      container.innerHTML = placeholder.repeat(6);
    }
  }
  container.setAttribute("aria-busy", "true");
  let timedOut = false;
  const timeout = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, 15000);

  const paint = data => {
    if (request !== catalogRequest || page !== activePage || controller.signal.aborted) return;
    if (!publicSnapshots.has(data) && version === state.marketVersion && accountRevision === profileView.revision) {
      catalogSnapshots.delete(query);
      catalogSnapshots.set(query, data);
      if (catalogSnapshots.size > 24) catalogSnapshots.delete(catalogSnapshots.keys().next().value);
    }
    if (state.tab === "creator") {
      if (data.creator_group_name && data.creator_group_name !== state.creator) {
        state.creator = data.creator_group_name;
        document.getElementById("viewTitle").textContent = `${state.creator}${catSuffix}`;
        savePageState();
      }
      if (data.creator_website_url) {
        websiteLink.href = data.creator_website_url;
        websiteLink.classList.remove("hidden");
      }
    }
    renderPagination(data.total, data.page, data.page_size);

    if (!data.items.length) {
      container.className = "";
      if ((state.tab === "owned" || state.ownership === "owned") && state.signedIn === false) {
        container.innerHTML = `<div class="empty-state catalog-loading-error">${tr("登录后即可查看已拥有的商品。")}
          <button class="btn btn-emerald" onclick="openLoginModal()">${tr("登录微软账号")}</button></div>`;
        return;
      }
      const message = chunkPopular && !data.chunk_synced_at
        ? tr("人气榜正在同步，请稍后再试。")
        : tr("没有符合条件的条目，请尝试切换分类或调整筛选。");
      container.innerHTML = `<div class="empty-state">${message}</div>`;
      return;
    }

    if (listView) {
      container.className = "table-wrap";
      container.innerHTML = `
        <table class="items-list-table">
          ${listHead}
          <tbody>
            ${data.items
              .map((it, idx) => {
                const rank = (data.page - 1) * data.page_size + idx + 1;
                return `
                  <tr onclick="openItemDetail('${escapeHtml(it.id)}')">
                    ${state.tab === "bestsellers" ? `<td><span class="badge badge-rank ${rank <= 3 ? `badge-rank-${rank}` : ""}">#${rank}</span></td>` : ""}
                    <td>
                      <div style="display:flex;align-items:center;gap:12px;">
                        ${it.thumbnail_url || it.screenshots?.[0] ? `<img class="list-thumb skeleton-fill" src="${escapeHtml(it.cover_url || it.thumbnail_url || it.screenshots[0])}"
                          ${it.cover_url ? `data-fallback-src="${escapeHtml(it.thumbnail_url || it.screenshots[0])}"` : ""} alt="" loading="lazy" decoding="async" />` : ""}
                        <div>
                          <div style="font-weight:700;">${escapeHtml(productTitle(it))}</div>
                          <div class="muted" style="font-size:0.84rem;">${escapeHtml(it.creator_name)}</div>
                        </div>
                      </div>
                    </td>
                    <td><span class="badge badge-cat">${escapeHtml(categoryName(it.category))}</span></td>
                    <td class="muted">${showMarketDate ? renderMarketDate(it, sort) : fmtDate(it.last_modified_date)}</td>
                    <td>${renderDiamondPips(it.rating_average)} <span class="muted" style="font-size:0.84rem;">(${fmtRatingNum(it.rating_count)})</span></td>
                    <td style="font-family:ui-monospace,monospace;font-weight:700;color:#fbbf24;">${fmtPriceLabel(it.current_price)}</td>
                    <td>${it.is_owned ? `<span class="badge badge-owned">${tr("已拥有")}</span>` : `<span class="muted">-</span>`}</td>
                  </tr>
                `;
              })
              .join("")}
          </tbody>
        </table>
      `;
      return;
    }

    container.className = "chunk-grid";
    container.innerHTML = data.items
      .map((it, idx) => {
        const rank = (data.page - 1) * data.page_size + idx + 1;
        const shots = [];
        if (it.thumbnail_url) shots.push(it.thumbnail_url);
        for (const s of it.screenshots || []) {
          if (s && !shots.includes(s)) shots.push(s);
        }
        cardShotCache[it.id] = shots;
        cardShotIndex[it.id] = 0;

        return `
          <div class="chunk-card-slot"${shots.length <= 1 && !it.media_checked ? ` onmouseenter="prefetchCardMedia('${escapeHtml(it.id)}')"` : ""}>
            <article class="chunk-card" onclick="openItemDetail('${escapeHtml(it.id)}')">
              <div class="chunk-thumb-wrap">
                <img id="card-img-${escapeHtml(it.id)}" ${coverAttributes(it.cover_url, shots[0], idx === 0)} alt="${escapeHtml(productTitle(it))}" />
                <div class="chunk-top-left">
                  ${state.tab === "bestsellers" ? `<span class="badge badge-rank ${rank <= 3 ? `badge-rank-${rank}` : ""}">#${rank}</span>` : ""}
                </div>
                <div class="chunk-top-right">
                  ${it.is_owned ? `<span class="badge badge-owned">${tr("已拥有")}</span>` : ""}
                  ${it.is_on_sale ? `<span class="badge badge-sale">-${it.discount_percent}%</span>` : ""}
                </div>
                <div class="chunk-price-pill">
                  <span>${fmtPriceLabel(it.current_price, false)}</span>
                  ${it.current_price > 0 ? `<img class="mc-coin-icon" src="static/minecoin.png" alt="${tr("金币")}" width="22" height="22">` : ""}
                </div>
              </div>

              <div class="chunk-hover-pager${shots.length < 2 ? " hidden" : ""}" onclick="event.stopPropagation()">
                <button class="pager-arrow" onclick="stepCardShot('${escapeHtml(it.id)}', -1)" title="${tr("上一张预览")}">‹</button>
                <div class="pager-dots" id="card-dots-${escapeHtml(it.id)}">${renderCardDots(it.id, shots.length, 0)}</div>
                <button class="pager-arrow" onclick="stepCardShot('${escapeHtml(it.id)}', 1)" title="${tr("下一张预览")}">›</button>
              </div>

              <div class="chunk-info">
                <div class="chunk-row-1">
                  <div class="chunk-title-wrap">
                    <span class="cat-mini-icon">${catIcon(it.category)}</span>
                    <span class="chunk-title">${escapeHtml(productTitle(it))}</span>
                  </div>
                  ${renderDiamondPips(it.rating_average)}
                </div>
                ${showMarketDate ? renderMarketDate(it, sort) : ""}

                <div class="chunk-hover-extra">
                  <div class="chunk-row-2">
                    <span>${escapeHtml(it.creator_name)}</span>
                    <span>${withUnit(fmtRatingNum(it.rating_count), "Ratings")}</span>
                  </div>
                </div>
              </div>
            </article>
          </div>
        `;
      })
      .join("");
  };

  try {
    const memory = !initialData && cached;
    paint(memory || await fetchMarket(`api/items?${query}`, { signal: controller.signal }, paint, {
      initialData, force: background,
    }));
    if (controller.signal.aborted) throw controller.signal.reason;
  } catch (e) {
    if (itemsController !== controller || (controller.signal.aborted && !timedOut)) return;
    if (!showPlaceholder) {
      showToast(tr("商品刷新失败，请稍后再试。"));
      return;
    }
    container.className = "";
    container.innerHTML = `<div class="empty-state catalog-loading-error">
      <div>${timedOut ? tr("商品加载超时，请重试。") : `${tr("加载失败：")}${escapeHtml(e.message)}`}</div>
      <button type="button" class="btn btn-secondary">${tr("重试")}</button>
    </div>`;
    container.querySelector("button").onclick = () => loadItems();
  } finally {
    clearTimeout(timeout);
    if (itemsController === controller) {
      itemsController = null;
      container.setAttribute("aria-busy", "false");
    }
  }
}

const _prefetchPromises = new Map();
window.prefetchCardMedia = function (itemId) {
  if ((cardShotCache[itemId] || []).length > 1) return Promise.resolve(cardShotCache[itemId]);
  if (_prefetchPromises.has(itemId)) return _prefetchPromises.get(itemId);

  const p = apiFetch(`api/items/${encodeURIComponent(itemId)}`)
    .then((it) => {
      const shots = [];
      if (it.thumbnail_url) shots.push(it.thumbnail_url);
      for (const s of it.screenshots || []) {
        if (s && !shots.includes(s)) shots.push(s);
      }
      if (shots.length > 0) {
        cardShotCache[itemId] = shots;
        const image = document.getElementById(`card-img-${itemId}`);
        if (image && !image.hasAttribute("src")) setImageSource(image, shots[0]);
        updateCardDots(itemId);
      }
      return shots;
    })
    .catch(() => cardShotCache[itemId] || [])
    .finally(() => _prefetchPromises.delete(itemId));

  _prefetchPromises.set(itemId, p);
  return p;
};

function renderCardDots(itemId, total, active) {
  let html = "";
  for (let i = 0; i < total; i++) {
    html += `<span class="pager-dot ${i === active ? "active" : ""}" onclick="event.stopPropagation(); jumpCardShot('${escapeHtml(itemId)}', ${i})"></span>`;
  }
  return html;
}

function updateCardDots(itemId) {
  const dotsEl = document.getElementById(`card-dots-${itemId}`);
  if (!dotsEl) return;
  const count = (cardShotCache[itemId] || []).length;
  dotsEl.parentElement.classList.toggle("hidden", count < 2);
  dotsEl.innerHTML = renderCardDots(itemId, count, cardShotIndex[itemId] || 0);
}

window.jumpCardShot = async function (itemId, idx) {
  await window.prefetchCardMedia(itemId);
  const shots = cardShotCache[itemId] || [];
  if (shots.length <= 1) return;
  cardShotIndex[itemId] = idx % shots.length;
  const img = document.getElementById(`card-img-${itemId}`);
  if (img) setImageSource(img, shots[cardShotIndex[itemId]]);
  updateCardDots(itemId);
};

window.stepCardShot = async function (itemId, delta) {
  await window.prefetchCardMedia(itemId);
  const shots = cardShotCache[itemId] || [];
  if (shots.length <= 1) {
    showToast(tr("该模组暂无更多预览截图"), 1800);
    return;
  }
  const next = ((cardShotIndex[itemId] || 0) + delta + shots.length) % shots.length;
  cardShotIndex[itemId] = next;
  const img = document.getElementById(`card-img-${itemId}`);
  if (img) setImageSource(img, shots[next]);
  updateCardDots(itemId);
};

function renderPagination(total, page, pageSize) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const el = document.getElementById("pagination");
  if (totalPages <= 1) { el.innerHTML = ""; return; }
  el.innerHTML = `
    <button class="btn btn-secondary" ${page <= 1 ? "disabled" : ""} onclick="goPage(${page - 1})">${tr("上一页")}</button>
    <span class="muted">${tr("第 {0} 页", `${page} / ${totalPages}`)}</span>
    <button class="btn btn-secondary" ${page >= totalPages ? "disabled" : ""} onclick="goPage(${page + 1})">${tr("下一页")}</button>
  `;
}

window.goPage = function (p) {
  navigate({ ...currentRoute(), page: Math.max(1, p) });
};

/* =========================================================
   FULL-WIDTH DETAIL VIEW
   ========================================================= */
function renderDetailPlaceholder(content) {
  const panel = `<div class="bento-card skeleton-panel">
    <h3 class="bento-title">${skeletonLine("8rem")}</h3>
    <div class="skeleton-lines">${skeletonLine("90%")}${skeletonLine("72%")}${skeletonLine("55%")}</div>
  </div>`;
  content.innerHTML = `<div aria-hidden="true">
    <div class="media-section-label skeleton-media-label">${skeletonLine("7rem")}</div>
    <div class="screenshots-strip-wrap">
      <div class="screenshots-strip skeleton-shots">
        ${'<div class="shot-card skeleton-fill"></div>'.repeat(3)}
      </div>
    </div>
    <div class="detail-bento"><div class="bento-col">${panel}</div><div class="bento-col">${panel}</div></div>
  </div>`;
}

window.openItemDetail = function (itemId) {
  navigate({ ...currentRoute(), itemId, itemTitle: "" });
};

async function renderItemDetail(itemId, { force = false } = {}) {
  const request = ++detailRequest;
  const view = document.getElementById("viewDetail");
  view.setAttribute("aria-busy", "true");

  const content = document.getElementById("detailContent");
  const badges = document.getElementById("detailTopBadges");
  const creatorLink = document.getElementById("detailCreator");
  const title = document.getElementById("detailTitle");
  title.innerHTML = `<span class="detail-title-placeholder" aria-hidden="true">${skeletonLine("clamp(8rem, 20vw, 16rem)")}</span>`;
  creatorLink.innerHTML = `<span aria-hidden="true">${skeletonLine("5rem")}</span>`;
  badges.innerHTML = `<div class="detail-top-actions detail-actions-placeholder" aria-hidden="true">
    ${skeletonLine("4.5rem")}${skeletonLine("3.5rem")}${skeletonLine("8.5rem")}
  </div>`;
  creatorLink.removeAttribute("href");
  renderDetailPlaceholder(content);

  const paint = it => {
    if (request !== detailRequest) return;
    state.itemTitle = productTitle(it);
    savePageState();
    title.textContent = productTitle(it);
    creatorLink.textContent = it.creator_name;
    if (it.creator_name && !["Unknown", "Minecraft Creator"].includes(it.creator_name)) {
      creatorLink.href = creatorHref(it.creator_group_name || it.creator_name);
    }
    const docs = it.documentation_link;
    const docsLabel = docs && ({
      wiki: tr("官方 Wiki"),
      guide: tr("官方玩法指南"),
      faq: tr("官方 FAQ"),
      community_wiki: tr("社区 Wiki"),
      community_guide: tr("社区玩法指南"),
    })[docs.kind];
    badges.innerHTML = `
      ${it.is_owned ? `<span class="badge badge-owned">${tr("已拥有")}</span>` : ""}
      ${it.is_on_sale ? `<span class="badge badge-sale">-${it.discount_percent}%</span>` : ""}
      <span class="badge badge-cat">${escapeHtml(categoryName(it.category))}</span>
      <span class="badge badge-rank" style="font-size:0.95rem;padding:5px 12px;">
        ${fmtPriceLabel(it.current_price)}
      </span>
      ${it.creator_website_url ? `<a class="btn btn-secondary detail-docs-link" href="${escapeHtml(it.creator_website_url)}" target="_blank" rel="noopener noreferrer">${tr("创作者官网")} <span aria-hidden="true">↗</span></a>` : ""}
      ${docsLabel ? `<a class="btn btn-secondary detail-docs-link" href="${escapeHtml(docs.url)}" target="_blank" rel="noopener noreferrer">${docsLabel} <span aria-hidden="true">↗</span></a>` : ""}
      <a class="btn btn-emerald detail-market-link" href="https://www.minecraft.net/${uiLocale === "ja-JP" ? "ja-jp" : "en-us"}/marketplace/pdp/${encodeURIComponent(it.id)}" target="_blank" rel="noopener noreferrer">${it.current_price > 0 && !it.is_owned ? tr("前往官方市场购买") : tr("在官方市场查看")} <span aria-hidden="true">↗</span></a>
    `;

    const shots = [];
    for (const s of it.screenshots || []) {
      if (s && !shots.includes(s)) shots.push(s);
    }
    if (!shots.length && it.thumbnail_url) shots.push(it.thumbnail_url);

    const bd = it.rating_breakdown || {};
    const barsHtml = [5, 4, 3, 2, 1]
      .map((star) => {
        const pct = (bd[String(star)] && bd[String(star)].percent) || 0;
        return `
          <div class="rating-bar-row">
            <span>${star} ◆</span>
            <div class="rating-track"><div class="rating-fill" style="width:${pct}%;"></div></div>
            <span class="rating-pct">${pct}%</span>
          </div>
        `;
      })
      .join("");

    const rawCl = (it.public_changelog || "").trim();
    const clLines = rawCl
      ? rawCl.split(/\r?\n/).map((l) => l.replace(/^[\s•\-\*]+/, "").trim()).filter(Boolean)
      : [];
    const changelogHtml = clLines.length
      ? `<ul class="changelog-list">${clLines.map((l) => `<li>${escapeHtml(l)}</li>`).join("")}</ul>`
      : `<div class="muted">${tr("作者暂未在 PlayFab 填写官方 Changelog 文字。")}</div>`;

    const historyHtml = (it.update_logs || []).length
      ? `<div class="history-timeline">
           ${it.update_logs
             .map(
               (u) => `
             <div class="history-entry">
               <div class="history-entry-head">
                 <div style="display:flex;gap:8px;align-items:center;">
                   ${changeTypeBadge(u.change_type)}
                   <span style="font-size:0.86rem;color:#a1a8b8;">${tr("更新日期：")}${fmtDate(u.item_modified_date || u.detected_at)}</span>
                 </div>
                 <span style="font-size:0.82rem;color:#737b8c;">${tr("采集检测：")}${fmtDateTime(u.detected_at)}</span>
               </div>
               ${u.change_type === "content_update" && u.item_title ? `<div class="update-title">${escapeHtml(uiLocale === "zh-CN" ? u.item_title : productTitle(it))}</div>` : ""}
               ${renderUpdateText(u, "history-entry-summary", "history-entry-diff")}
             </div>
           `
             )
             .join("")}
         </div>`
      : `<div class="muted">${tr("暂无历史记录。后续内容与价格变动将在这里显示。")}</div>`;

    content.innerHTML = `
      <div class="media-section-label">
        <span>${tr("SCREENSHOTS")} (${shots.length})</span>
      </div>
      <div class="screenshots-strip-wrap">
        <button class="strip-nav-btn strip-nav-prev" onclick="scrollShotsStrip(-520)" title="${tr("向左滑动")}">‹</button>
        <div class="screenshots-strip" id="shotsStrip">
          ${shots.map((u) => `<div class="shot-card" data-url="${escapeHtml(u)}"><img class="skeleton-fill" src="${escapeHtml(u)}" alt="${tr("SCREENSHOTS")}" draggable="false" loading="lazy" /></div>`).join("")}
        </div>
        <button class="strip-nav-btn strip-nav-next" onclick="scrollShotsStrip(520)" title="${tr("向右滑动")}">›</button>
      </div>

      ${
        it.panorama_url
          ? `<div class="panorama-block">
               <div class="media-section-label">
                 <span>${tr("PANORAMA 全景图预览")}</span>
                 <a class="btn btn-ghost btn-sm" href="${escapeHtml(it.panorama_url)}" target="_blank" rel="noopener noreferrer">${tr("查看原图")} ↗</a>
               </div>
               <div class="panorama-stage skeleton-fill" id="panoStage">
                 <div class="panorama-track" id="panoTrack"></div>
               </div>
             </div>`
          : ""
      }

      <div class="detail-bento">
        <div class="bento-col">
          <div class="bento-card">
            <h3 class="bento-title">${tr("详情")}</h3>
            <div class="details-lines">
              ${it.min_client_version ? `<div>${tr("最低支持版本")} <strong>${escapeHtml(it.min_client_version)}</strong></div>` : ""}
              <div>${tr("上架日期")} <strong>${fmtFullDate(it.released_at)}</strong></div>
              ${contentUpdatedAt(it) ? `<div>${tr("内容更新")} <strong>${fmtFullDate(contentUpdatedAt(it))}</strong></div>` : ""}
              <div>${tr("价格")} <strong style="color:#fbbf24;">${fmtPriceLabel(it.current_price)}</strong> <span class="muted">/ ${tr("史低")} ${fmtPriceLabel(it.lowest_price)}</span></div>
            </div>
            ${(it.descriptions?.[uiLocale] || it.description) ? `<p class="muted" style="margin-top:16px;line-height:1.7;">${escapeHtml((it.descriptions?.[uiLocale] || it.description))}</p>` : ""}
          </div>

          <div class="bento-card">
            <div class="ratings-header">
              <div>
                <div class="ratings-big-count">${withUnit(fmtRatingNum(it.rating_count), "Ratings")}</div>
                <div class="ratings-sub">${tr("Minecraft Store")}</div>
              </div>
              <div class="ratings-score-right">
                ${renderDiamondPips(it.rating_average)}
                <span>${it.rating_average || "-"}/5</span>
              </div>
            </div>
            <div class="rating-bars">${barsHtml}</div>
          </div>

          <div class="bento-card">
            <h3 class="bento-title">${tr("Minecoins 价格变动历史")}</h3>
            ${buildPriceChartSvg(it.price_history)}
          </div>
        </div>

        <div class="bento-col">
          <div class="bento-card">
            <h3 class="bento-title">
              <span>${tr("Changelog")}</span>
              ${it.version_label ? `<span class="badge badge-cat">${tr("包版本")} ${escapeHtml(it.version_label)}</span>` : ""}
            </h3>
            ${changelogHtml}
          </div>

          <div class="bento-card">
            <h3 class="bento-title">
              <span>${tr("历史更新记录")}</span>
              <span class="badge badge-update">${withUnit(fmtRatingNum(it.update_logs?.length), "条记录")}</span>
            </h3>
            ${historyHtml}
          </div>
        </div>
      </div>
    `;

    bindShotsDrag();
    bindPanoDrag(it.panorama_url);
  };

  try {
    paint(await fetchMarket(`api/items/${encodeURIComponent(itemId)}`, {}, paint, { force }));
  } catch (e) {
    if (request !== detailRequest) return;
    title.textContent = "";
    creatorLink.textContent = "";
    badges.replaceChildren();
    content.innerHTML = `<div class="empty-state catalog-loading-error">${tr("加载详情失败：")}${escapeHtml(e.message)}
      <button class="btn btn-secondary" type="button">${tr("重试")}</button></div>`;
    content.querySelector("button").onclick = () => renderItemDetail(itemId, { force: true });
  } finally {
    if (request === detailRequest) view.removeAttribute("aria-busy");
  }
}

window.scrollShotsStrip = function (dx) {
  const strip = document.getElementById("shotsStrip");
  if (strip) strip.scrollBy({ left: dx, behavior: "smooth" });
};

function bindShotsDrag() {
  const strip = document.getElementById("shotsStrip");
  if (!strip) return;
  let isDown = false;
  let startX = 0;
  let startScroll = 0;
  let moved = 0;

  strip.addEventListener("mousedown", (e) => {
    isDown = true;
    moved = 0;
    startX = e.pageX;
    startScroll = strip.scrollLeft;
    strip.classList.add("dragging");
  });

  window.addEventListener("mousemove", (e) => {
    if (!isDown) return;
    const dx = e.pageX - startX;
    moved = Math.max(moved, Math.abs(dx));
    strip.scrollLeft = startScroll - dx;
  });

  window.addEventListener("mouseup", () => {
    if (!isDown) return;
    isDown = false;
    strip.classList.remove("dragging");
  });

  strip.addEventListener("click", (e) => {
    if (moved > 8) return; // Was a drag, not a click
    const card = e.target.closest(".shot-card");
    if (card && card.dataset.url) openLightbox(card.dataset.url);
  });
}

function bindPanoDrag(url) {
  const stage = document.getElementById("panoStage");
  const track = document.getElementById("panoTrack");
  if (!stage || !track || !url) return;
  const image = new Image();
  image.onload = () => {
    track.style.backgroundImage = `url(${JSON.stringify(image.src)})`;
    stage.classList.remove("skeleton-fill");
  };
  image.onerror = () => stage.classList.remove("skeleton-fill");
  image.src = url;
  let dragging = false, startX = 0, posX = 0;
  stage.onmousedown = (e) => {
    dragging = true;
    startX = e.clientX;
    track.style.animation = "none";
  };
  window.onmousemove = (e) => {
    if (!dragging) return;
    posX += (e.clientX - startX) * 0.7;
    startX = e.clientX;
    track.style.backgroundPosition = `${posX}px center`;
  };
  window.onmouseup = () => { dragging = false; };
}

window.openLightbox = function (url) {
  setImageSource(document.getElementById("lightboxImg"), url);
  document.getElementById("lightboxModal").classList.remove("hidden");
};

window.closeLightbox = function () {
  document.getElementById("lightboxModal").classList.add("hidden");
};

function buildPriceChartSvg(history) {
  if (!history || !history.length) return `<div class="muted">${tr("暂无价格历史点")}</div>`;
  const w = 620, h = 155, pad = 28;
  const prices = history.map((p) => p.price);
  const minP = Math.min(...prices);
  const maxP = Math.max(...prices, minP + 100);
  const pts = history.map((p, idx) => {
    const x = history.length === 1 ? w / 2 : pad + (idx / (history.length - 1)) * (w - pad * 2);
    const y = h - pad - ((p.price - minP) / Math.max(1, maxP - minP)) * (h - pad * 2);
    return { x, y, ...p };
  });
  const poly = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const circles = pts
    .map(
      (p) => `
      <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.5" fill="#f59e0b" stroke="#0a0b0e" stroke-width="2"></circle>
      <text x="${p.x.toFixed(1)}" y="${(p.y - 10).toFixed(1)}" text-anchor="middle" fill="#e5e7eb" font-size="12">${p.price}</text>
      <text x="${p.x.toFixed(1)}" y="${h - 6}" text-anchor="middle" fill="#737b8c" font-size="11">${new Date(p.recorded_at).toLocaleDateString(uiLocale, { month: "2-digit", day: "2-digit" })}</text>
    `
    )
    .join("");
  return `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:155px;display:block;">
      <line x1="${pad}" y1="${h - pad}" x2="${w - pad}" y2="${h - pad}" stroke="#232733" />
      <polyline fill="none" stroke="#22c55e" stroke-width="2.4" points="${poly}" />
      ${circles}
    </svg>
  `;
}

/* =========================================================
   PERSONAL PROFILE & MINECRAFT GAME STATS
   ========================================================= */
function resetProfileView(revision = "", cacheKey = "") {
  if (profileView.revision) clearStoredProfile(profileView.revision);
  profileView = { revision, cacheKey, data: null, pending: null, targetVersion: null, retryAfter: 0, restored: false };
  document.getElementById("profileContent").replaceChildren();
}

function clearStoredProfile(revision) {
  try {
    const stored = localStorage.getItem(PROFILE_STORAGE);
    if (stored && (!revision || JSON.parse(stored).revision === revision)) localStorage.removeItem(PROFILE_STORAGE);
  } catch {}
}

function profileStorageKey(view, usage) {
  const bytes = Uint8Array.from(view.cacheKey.match(/../g), (byte) => parseInt(byte, 16));
  return crypto.subtle.importKey("raw", bytes, "AES-GCM", false, [usage]);
}

async function restoreStoredProfile(view) {
  try {
    const stored = JSON.parse(localStorage.getItem(PROFILE_STORAGE));
    if (!stored || stored.revision !== view.revision) return null;
    const key = await profileStorageKey(view, "decrypt");
    const iv = Uint8Array.from(atob(stored.iv), (char) => char.charCodeAt(0));
    const ciphertext = Uint8Array.from(atob(stored.ciphertext), (char) => char.charCodeAt(0));
    const raw = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, ciphertext);
    return JSON.parse(new TextDecoder().decode(raw));
  } catch {
    return null;
  }
}

async function saveStoredProfile(view, data) {
  try {
    const key = await profileStorageKey(view, "encrypt");
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const raw = new TextEncoder().encode(JSON.stringify(data));
    const ciphertext = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, raw));
    if (profileView !== view || view.data !== data) return;
    const encode = (bytes) => btoa(Array.from(bytes, (byte) => String.fromCharCode(byte)).join(""));
    localStorage.setItem(PROFILE_STORAGE, JSON.stringify({
      revision: view.revision,
      iv: encode(iv),
      ciphertext: encode(ciphertext),
    }));
  } catch {}
}

function profileMessage(host, message, action) {
  host.removeAttribute("aria-busy");
  host.innerHTML = `<section class="profile-message">
    <h1>${tr("个人主页")}</h1>
    <p role="status">${escapeHtml(message)}</p>
    ${action === "login"
      ? `<button class="btn btn-emerald" onclick="openLoginModal()">${tr("登录微软账号")}</button>`
      : action === "retry"
        ? `<button class="btn btn-secondary" onclick="loadProfile(true)">${tr("重试")}</button>`
        : ""}
  </section>`;
}

function renderProfilePlaceholder(host) {
  const metrics = `<div class="hero-metric-box skeleton-panel">
    <div class="hero-metric-label skeleton-text">${skeletonLine("6rem")}</div>
    <div class="hero-metric-val skeleton-text">${skeletonLine("4rem")}</div>
  </div>`;
  const panel = `<div class="panel-card skeleton-panel">
    <div class="panel-head">${skeletonLine("7rem")}</div>
    <div class="title-row-card skeleton-lines">${skeletonLine("65%")}${skeletonLine("85%")}</div>
  </div>`;
  host.setAttribute("aria-busy", "true");
  host.innerHTML = `
    <div class="profile-toolbar">
      <h1>${tr("个人主页")}</h1>
      <div class="profile-toolbar-actions" aria-hidden="true">
        ${skeletonLine("min(10rem, 38vw)")}${skeletonLine("8rem")}
      </div>
    </div>
    <div class="profile-hero" aria-hidden="true">
      <div class="profile-identity">
        <div class="profile-avatar skeleton-fill"></div>
        <div class="profile-gamertag skeleton-text">${skeletonLine("min(10rem, 36vw)")}</div>
      </div>
      <div class="profile-hero-metrics">${metrics.repeat(2)}</div>
    </div>
    <div class="stats-grid-4" aria-hidden="true">
      ${`<div class="stat-card skeleton-panel">
        <div class="stat-card-label skeleton-text">${skeletonLine("75%")}</div>
        <div class="stat-card-value skeleton-text">${skeletonLine("55%")}</div>
        <div class="stat-card-sub skeleton-text">${skeletonLine("85%")}</div>
      </div>`.repeat(2)}
    </div>
    <div class="profile-bento" aria-hidden="true">${panel.repeat(2)}</div>`;
}

function profileRefreshState(host, message = "", busy = false) {
  const button = host.querySelector(".profile-refresh");
  if (button) {
    button.disabled = busy;
    button.classList.toggle("skeleton-fill", busy);
    button.setAttribute("aria-busy", String(busy));
  }
  const notice = host.querySelector(".profile-notice");
  if (notice) {
    notice.textContent = message;
    notice.classList.toggle("hidden", !message);
  }
}

window.loadProfile = async function (forceRefresh = false) {
  const host = document.getElementById("profileContent");
  const view = profileView;
  if (!view.revision) {
    if (!state.status) {
      renderProfilePlaceholder(host);
      if (forceRefresh) await loadStatus();
      return;
    }
    profileMessage(host, tr("登录后可查看 Xbox 资料、Minecraft 成就和已购内容。"), "login");
    return;
  }
  if (view.pending) return view.pending;
  if (!view.data && (forceRefresh || !(Date.now() < view.retryAfter))) renderProfilePlaceholder(host);
  view.pending = (async () => {
    if (!view.restored) {
      view.restored = true;
      const saved = await restoreStoredProfile(view);
      if (profileView !== view) return;
      if (saved?.version) {
        view.data = saved;
        renderProfile(host, saved);
      }
    }
    const unchanged = view.data && (!view.targetVersion || view.data.version === view.targetVersion);
    if (!forceRefresh && (unchanged || Date.now() < view.retryAfter)) return;
    if (view.data) profileRefreshState(host, "", true);
    const options = { cache: "no-store", signal: AbortSignal.timeout(60000) };
    return forceRefresh
      ? apiFetch("api/profile/refresh", { ...options, method: "POST" })
      : apiFetch("api/profile", options);
  })()
    .then((data) => {
      if (!data || profileView !== view) return;
      view.targetVersion = data.version;
      view.retryAfter = 0;
      if (view.data?.version !== data.version) {
        view.data = data;
        renderProfile(host, data);
        saveStoredProfile(view, data);
      }
      const warnings = [];
      if (data.stale) warnings.push(tr("Xbox 资料刷新失败。"));
      if (data.library_stale) warnings.push(tr("已购库刷新失败。"));
      profileRefreshState(host, warnings.length ? warnings.join("") + tr("正在显示上次保存的数据。") : "");
      if (forceRefresh) {
        if (!warnings.length) showToast(tr("个人资料和已购库已刷新"));
        loadStatus();
      }
    })
    .catch((error) => {
      if (profileView !== view) return;
      if (error.status === 401) {
        resetProfileView();
        profileMessage(host, tr("微软登录会话已结束。"), "login");
      } else if (view.data) {
        view.retryAfter = Date.now() + 30_000;
        profileRefreshState(host, tr("暂时无法刷新，正在显示上次保存的资料。"));
      } else {
        view.retryAfter = Date.now() + 30_000;
        profileMessage(host, error.message, "retry");
      }
    })
    .finally(() => { view.pending = null; });
  return view.pending;
};

function renderProfile(host, data) {
  host.removeAttribute("aria-busy");
  const p = data.profile || {};
  const lib = data.library_summary || {};
  const heroStats = data.hero_stats || [];
  const titles = data.minecraft_titles || [];

  const mins = Number(data.minutes_played || 0);
  const hoursStr = mins >= 60
    ? withUnit((mins / 60).toLocaleString(uiLocale, { maximumFractionDigits: 1 }), "小时")
    : withUnit(fmtRatingNum(mins), "分钟");

  const statLabels = {
    BlockBrokenTotal: tr("挖掘方块总数"),
    MobKilledTotal: tr("击杀生物总数"),
    DistanceTravelledTotal: tr("累计移动距离"),
    MinutesPlayed: tr("累计游玩时长"),
  };

  const heroStatCards = heroStats
    .filter((stat) => stat.key !== "MinutesPlayed")
    .map(
      (st) => `
      <div class="stat-card">
        <div class="stat-card-label">${escapeHtml(statLabels[st.key] || st.label)}</div>
        <div class="stat-card-value">${fmtRatingNum(st.value)}</div>
      </div>
    `
    )
    .join("");

  const libValMc = Number(lib.total_minecoins_value || 0);
  const catBreakdown = (lib.by_category || [])
    .map((c) => `<span class="badge badge-cat">${escapeHtml(categoryName(c.category))} · ${fmtRatingNum(c.cnt)}</span>`)
    .join("");

  const titlesHtml = titles.length
    ? titles
        .map((t) => {
          const progress = Math.max(0, Math.min(100, Number(t.progress_percent) || 0));
          return `
        <div class="title-row-card">
          <div class="title-row-head">
            <div>
              <div class="title-row-name">${escapeHtml(t.name)}</div>
              <div class="profile-row-meta">${escapeHtml((t.devices || []).join(" / ") || tr("平台未知"))} · ${escapeHtml(fmtDate(t.last_played))}</div>
            </div>
            <span class="badge badge-cat">${tr("成就 {0} 项", fmtRatingNum(t.current_achievements))} · ${fmtRatingNum(t.current_gamerscore)}/${fmtRatingNum(t.total_gamerscore)} G</span>
          </div>
          <div class="ach-bar-track" role="progressbar" aria-label="${tr("成就进度")}" aria-valuenow="${progress}">
            <div class="ach-bar-fill" style="width:${progress}%;"></div>
          </div>
        </div>
      `;
        })
        .join("")
    : `<div class="muted">${tr("暂未拉取到 Minecraft 平台游玩记录")}</div>`;

  const recentOwnedHtml = (lib.recently_updated_owned || []).length
    ? (lib.recently_updated_owned || [])
        .map(
          (it) => `
        <button class="title-row-card profile-owned-item" type="button" data-item-id="${escapeHtml(it.id)}">
          ${it.thumbnail_url ? `<img class="list-thumb skeleton-fill" src="${escapeHtml(it.thumbnail_url)}" alt="" loading="lazy" />` : ""}
          <span class="profile-owned-copy">
            <strong class="title-row-name">${escapeHtml(productTitle(it))}</strong>
            <span class="profile-row-meta">${escapeHtml(it.creator_name)} · ${escapeHtml(tr("更新于 {0}", fmtDate(it.last_modified_date)))}</span>
          </span>
          <span class="badge badge-cat">${escapeHtml(categoryName(it.category))}</span>
        </button>
      `
        )
        .join("")
    : `<div class="muted">${tr("暂无已购模组记录")}</div>`;

  host.innerHTML = `
    <div class="profile-toolbar">
      <h1>${tr("个人主页")}</h1>
      <div class="profile-toolbar-actions">
        <div class="profile-freshness">${tr("Xbox 资料更新于")} <time datetime="${escapeHtml(data.fetched_at)}">${escapeHtml(fmtDateTime(data.fetched_at))}</time></div>
        <button class="btn btn-secondary profile-refresh" type="button" onclick="loadProfile(true)">${tr("刷新资料和库存")}</button>
      </div>
    </div>
    <div class="profile-notice hidden" role="status"></div>
    <div class="profile-hero">
      <div class="profile-identity">
        ${p.avatar_url ? `<img class="profile-avatar skeleton-fill" src="${escapeHtml(p.avatar_url)}" alt="${escapeHtml(p.gamertag)}" />` : `<div class="profile-avatar"></div>`}
        <div>
          <div class="profile-name-row">
            <h2 class="profile-gamertag">${escapeHtml(p.gamertag || state.status?.account?.gamertag || tr("Xbox 玩家"))}</h2>
            ${p.account_tier ? `<span class="badge badge-cat">${escapeHtml(p.account_tier)}</span>` : ""}
            ${p.reputation ? `<span class="badge badge-owned">${escapeHtml(p.reputation)}</span>` : ""}
          </div>
          ${p.bio ? `<p class="profile-bio">${escapeHtml(p.bio)}</p>` : ""}
          ${p.xuid || p.playfab_id ? `<details class="profile-ids"><summary>${tr("账号标识")}</summary><div>XUID ${escapeHtml(p.xuid || "-")} · PlayFab ${escapeHtml(p.playfab_id || "-")}</div></details>` : ""}
        </div>
      </div>

      <div class="profile-hero-metrics">
        <div class="hero-metric-box">
          <div class="hero-metric-label">${tr("Xbox 总玩家分数")}</div>
          <div class="hero-metric-val" style="color:#4ade80;">${fmtRatingNum(p.gamerscore)} G</div>
        </div>
        <div class="hero-metric-box">
          <div class="hero-metric-label">${tr("Minecoins 余额")}</div>
          <div class="hero-metric-val" style="color:#fbbf24;">${fmtRatingNum(data.minecoins)} MC</div>
        </div>
      </div>
    </div>

    <div class="stats-grid-4">
      <div class="stat-card">
        <div class="stat-card-label">${tr("已购资产库估值")}</div>
        <div class="stat-card-value" style="color:#fbbf24;">${fmtRatingNum(libValMc)} MC</div>
        <div class="stat-card-sub">${withUnit(fmtRatingNum(lib.total_owned), "项市场商品")}</div>
      </div>
      <div class="stat-card">
        <div class="stat-card-label">${tr("Minecraft 累计游玩")}</div>
        <div class="stat-card-value" style="color:#38bdf8;">${hoursStr}</div>
        <div class="stat-card-sub">${tr("来自 Xbox Live 统计")}</div>
      </div>
      ${heroStatCards}
    </div>

    <div class="profile-bento">
      <div class="panel-card">
        <div class="panel-head">
          <h2>${tr("Minecraft 成就")}</h2>
        </div>
        ${titlesHtml}
      </div>

      <div class="panel-card">
        <div class="panel-head">
          <h2>${tr("已购内容")}</h2>
          <button class="btn btn-ghost btn-sm" onclick="switchTab('owned')">${tr("查看全部")}</button>
        </div>
        ${catBreakdown ? `<div class="profile-categories">${catBreakdown}</div>` : ""}
        ${recentOwnedHtml}
      </div>
    </div>
  `;
  host.querySelectorAll(".profile-owned-item").forEach((button) => {
    button.onclick = () => openItemDetail(button.dataset.itemId);
  });
}

/* Updates Feed */
async function loadUpdates({ background = false } = {}) {
  const request = ++updatesRequest;
  const params = new URLSearchParams({
    change_type: state.updateType,
    only_owned: state.updateOnlyOwned ? "true" : "false",
    search: state.updateSearch,
    limit: "100",
  });
  const list = document.getElementById("updatesList");
  const summary = document.getElementById("updatesSummary");
  const showPlaceholder = !background || !list.querySelector(".update-row:not(.skeleton-panel)");
  if (showPlaceholder) {
    summary.textContent = "";
    list.setAttribute("aria-busy", "true");
    list.innerHTML = `<div class="update-row skeleton-panel" aria-hidden="true">
      <div class="skeleton-update-content">
        <div class="update-header">
          ${skeletonLine("4rem")}${skeletonLine("4rem")}${skeletonLine("min(15rem, 70%)")}
        </div>
        <div class="update-summary skeleton-text">${skeletonLine("75%")}</div>
      </div>
      <div class="update-time skeleton-text">${skeletonLine("min(7rem, 22vw)")}${skeletonLine("min(5rem, 18vw)")}</div>
    </div>`.repeat(5);
  }
  const paint = data => {
    if (request !== updatesRequest) return;
    summary.textContent = withUnit(fmtRatingNum(data.updates.length), "条记录");
    if (!data.updates.length) {
      list.innerHTML = `<div class="empty-state">${tr("暂无符合条件的更新记录。")}</div>`;
      return;
    }
    list.innerHTML = data.updates
      .map(
        (u) => `
        <div class="update-row" onclick="openItemDetail('${escapeHtml(u.item_id)}')">
          <div>
            <div class="update-header">
              ${changeTypeBadge(u.change_type)}
              ${u.is_owned ? `<span class="badge badge-owned">${tr("已拥有")}</span>` : ""}
              <span class="badge badge-cat">${escapeHtml(categoryName(u.category))}</span>
              <span class="update-title">${escapeHtml(productTitle(u))}</span>
            </div>
            ${renderUpdateText(u, "update-summary", "update-diff")}
          </div>
          <div class="update-time">
            <div>${tr("检测：")}${fmtDateTime(u.detected_at)}</div>
            <div>${tr("修改：")}${fmtDate(u.item_modified_date)}</div>
          </div>
        </div>
      `
      )
      .join("");
  };

  try {
    paint(await fetchMarket(`api/updates?${params.toString()}`, {}, paint, { force: background }));
  } catch (e) {
    if (request !== updatesRequest || !showPlaceholder) return;
    list.innerHTML = `<div class="empty-state catalog-loading-error">${tr("加载失败：")}${escapeHtml(e.message)}
      <button class="btn btn-secondary" onclick="loadUpdates()">${tr("重试")}</button></div>`;
  } finally {
    if (request === updatesRequest) list.removeAttribute("aria-busy");
  }
}

/* Microsoft Device Code Auth */
window.openLoginModal = function () {
  document.getElementById("loginModal").classList.remove("hidden");
  const body = document.getElementById("loginModalBody");
  body.removeAttribute("aria-busy");
  body.innerHTML = `
    <div style="text-align:center;padding:10px 0;">
      <p class="muted" style="margin-bottom:18px;">${tr("点击下方按钮生成微软官方设备码，完成 Xbox Live 与 PlayFab (20CA2) 授权。")}</p>
      <button class="btn btn-emerald" onclick="startDeviceLogin()">${tr("生成微软登录设备码")}</button>
    </div>
  `;
};

window.closeLoginModal = function () {
  ++deviceLoginRequest;
  if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  document.getElementById("loginModalBody").removeAttribute("aria-busy");
  document.getElementById("loginModal").classList.add("hidden");
};

window.startDeviceLogin = async function () {
  const request = ++deviceLoginRequest;
  const body = document.getElementById("loginModalBody");
  body.setAttribute("aria-busy", "true");
  body.innerHTML = `<div class="skeleton-device" aria-hidden="true">
    <div class="muted skeleton-text">${skeletonLine("12rem")}</div>
    <div class="device-code-box skeleton-panel">
      <div class="device-code-value skeleton-text">${skeletonLine("10rem")}</div>
      <div class="skeleton-device-actions">${skeletonLine("6rem")}${skeletonLine("10rem")}</div>
    </div>
    <div class="muted skeleton-text">${skeletonLine("85%")}</div>
  </div>`;
  try {
    const res = await apiFetch("api/auth/device/start", { method: "POST", signal: AbortSignal.timeout(20000) });
    if (request !== deviceLoginRequest) return;
    const uri = res.verification_uri || "https://www.microsoft.com/link";
    const code = res.user_code;
    body.innerHTML = `
      <div>
        <div class="muted">${tr("第 1 步：复制下方 8 位设备码")}</div>
        <div class="device-code-box">
          <div class="device-code-value">${escapeHtml(code)}</div>
          <div style="display:flex;justify-content:center;gap:10px;flex-wrap:wrap;">
            <button class="btn btn-secondary btn-sm" onclick="navigator.clipboard.writeText('${escapeHtml(code)}');showToast(tr('已复制设备码'))">${tr("复制设备码")}</button>
            <a class="btn btn-emerald btn-sm" href="${escapeHtml(uri)}" target="_blank" rel="noopener noreferrer">${tr("打开微软验证页面")} ↗</a>
          </div>
        </div>
        <div id="pollStatus" class="muted" style="text-align:center;">${tr("第 2 步：在微软页面输入设备码并登录，本页正在自动等待授权完成...")}</div>
      </div>
    `;
    function offerNewCode(message) {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "btn btn-secondary btn-sm";
      retry.textContent = tr("重新获取代码");
      retry.onclick = startDeviceLogin;
      pollStatus.replaceChildren(message, document.createElement("br"), retry);
    }
    const intervalMs = Math.max(4, res.interval || 5) * 1000;
    const expiresAt = Date.now() + res.expires_in * 1000;
    const pollStatus = document.getElementById("pollStatus");
    const waitingText = pollStatus.textContent;
    if (state.pollTimer) clearInterval(state.pollTimer);
    let waitingForPoll = false;
    state.pollTimer = setInterval(async () => {
      if (waitingForPoll) return;
      waitingForPoll = true;
      try {
        const poll = await apiFetch("api/auth/device/poll", {
          method: "POST",
          body: JSON.stringify({ device_code: res.device_code }),
          signal: AbortSignal.timeout(60000),
        });
        if (request !== deviceLoginRequest) {
          if (poll.status === "authorized") {
            await loadStatus();
            loadItems({ background: true });
          }
          return;
        }
        if (poll.status === "pending") {
          pollStatus.textContent = waitingText;
        } else if (poll.status === "authorized") {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          showToast(tr("欢迎 {0}！正在同步你的 Add-On 与市场数据", poll.gamertag), 5000);
          closeLoginModal();
          await loadStatus();
          setTimeout(() => { loadStatus(); loadItems({ background: true }); }, 3500);
        } else if (poll.status === "expired_token" || poll.status === "access_denied") {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          offerNewCode(tr("设备码已过期或被取消，请重新生成。"));
        }
      } catch (err) {
        if (request !== deviceLoginRequest) return;
        const transient = err instanceof TypeError || err.name === "TimeoutError" ||
          [502, 503, 504].includes(err.status);
        if (transient && Date.now() < expiresAt) {
          pollStatus.textContent = tr("连接暂时中断，正在自动重试，请保留此页面。");
          return;
        }
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        offerNewCode(Date.now() >= expiresAt
          ? tr("设备码已过期，请重新生成。") : `${tr("授权失败：")}${err.message}`);
      } finally {
        waitingForPoll = false;
      }
    }, intervalMs);
  } catch (e) {
    if (request !== deviceLoginRequest) return;
    body.innerHTML = `<div class="empty-state catalog-loading-error">${tr("获取设备码失败：")}${escapeHtml(e.message)}
      <button class="btn btn-secondary" onclick="startDeviceLogin()">${tr("重试")}</button></div>`;
  } finally {
    if (request === deviceLoginRequest) body.removeAttribute("aria-busy");
  }
};

window.logoutMs = async function () {
  if (!confirm(tr("确定要退出此浏览器的微软账号吗？"))) return;
  try {
    await apiFetch("api/auth/logout", { method: "POST" });
    resetProfileView();
    location.reload();
  } catch (e) {
    showToast(e.message);
  }
};

/* Bind Events */
document.getElementById("navTabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".side-btn");
  if (!btn) return;
  switchTab(btn.dataset.tab);
});

function selectCatalogCategory(category) {
  state.category = category;
  updateSelectedCategory();
  state.page = 1;
  savePageState();
  loadItems();
}

document.getElementById("categoryTabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".category-btn");
  if (btn) selectCatalogCategory(btn.dataset.cat);
});

document.getElementById("categorySelect").addEventListener("change", (e) => {
  selectCatalogCategory(e.target.value);
});

const catalogOptionsToggle = document.getElementById("catalogOptionsToggle");
catalogOptionsToggle.addEventListener("click", () => {
  const open = catalogOptionsToggle.getAttribute("aria-expanded") === "true";
  catalogOptionsToggle.setAttribute("aria-expanded", String(!open));
});

document.addEventListener("click", (e) => {
  if (!e.target.closest("#catalogControls")) catalogOptionsToggle.setAttribute("aria-expanded", "false");
  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const trailLink = e.target.closest("#browseTrail a[data-distance]");
  if (trailLink) {
    e.preventDefault();
    history.go(-Number(trailLink.dataset.distance));
    return;
  }
  const creatorLink = e.target.closest("a[data-creator-route][href]");
  if (!creatorLink) return;
  e.preventDefault();
  if (creatorLink.id === "creatorDirectoryLink") {
    const index = activePage.ancestors.findLastIndex(page => page.href === creatorHref());
    if (index >= 0) {
      history.go(index - activePage.ancestors.length);
      return;
    }
  }
  openCreatorRoute(creatorLink.href);
});

document.getElementById("browseBack").addEventListener("click", goBack);

window.searchCatalog = function (value) {
  const search = value.trim();
  const isCatalog = state.tab === "catalog" && !state.detailOpen;
  const route = tabRoute(currentRoute(), "catalog");
  if (isCatalog && search) {
    route.category = state.category;
    route.sort = state.sort;
    route.onlyPaid = state.onlyPaid;
    route.ownership = state.ownership;
  }
  navigate({ ...route, search }, { replace: isCatalog && Boolean(state.search && search) });
};

searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  if (state.tab === "creators" && !state.detailOpen) {
    state.creatorSearch = searchInput.value;
    savePageState();
    renderCreators();
  } else {
    searchTimer = setTimeout(() => searchCatalog(searchInput.value), 220);
  }
});

document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    catalogOptionsToggle.setAttribute("aria-expanded", "false");
    searchInput.focus();
    searchInput.select();
  } else if (e.key === "Escape") {
    if (catalogOptionsToggle.getAttribute("aria-expanded") === "true") {
      catalogOptionsToggle.setAttribute("aria-expanded", "false");
      catalogOptionsToggle.focus();
    } else if (!document.getElementById("lightboxModal").classList.contains("hidden")) closeLightbox();
    else if (!document.getElementById("loginModal").classList.contains("hidden")) closeLoginModal();
    else if (state.detailOpen) goBack();
  }
});

document.getElementById("sortSelect").addEventListener("change", (e) => {
  state.sort = e.target.value;
  state.page = 1;
  savePageState();
  loadItems();
});

document.getElementById("updateSearchInput").addEventListener("input", (e) => {
  clearTimeout(updTimer);
  updTimer = setTimeout(() => {
    state.updateSearch = e.target.value;
    savePageState();
    loadUpdates();
  }, 220);
});

document.getElementById("updateTypePills").addEventListener("click", (e) => {
  const pill = e.target.closest(".f-chip");
  if (!pill) return;
  document.querySelectorAll("#updateTypePills .f-chip").forEach((p) => p.classList.remove("active"));
  pill.classList.add("active");
  state.updateType = pill.dataset.type;
  savePageState();
  loadUpdates();
});

document.getElementById("updateOnlyOwned").addEventListener("change", (e) => {
  state.updateOnlyOwned = e.target.checked;
  savePageState();
  loadUpdates();
});

/* Boot */
function readCatalogBootstrap() {
  const element = document.getElementById("catalogBootstrap");
  if (!element) return null;
  try {
    return JSON.parse(element.textContent);
  } catch {
    return null;
  } finally {
    element.remove();
  }
}

const initialCatalog = readCatalogBootstrap();
const firstPage = history.state?.bvPage || { id: newPageId(), route: routeFromLocation(), ancestors: [], scroll: 0 };
const defaultCatalog = ["tab", "itemId", "search", "category", "sort", "onlyPaid", "ownership", "page"]
  .every(key => firstPage.route[key] === DEFAULT_ROUTE[key]);
if (defaultCatalog && initialCatalog) state.marketVersion = initialCatalog.market_version;
history.scrollRestoration = "manual";
history.replaceState({ bvPage: firstPage }, "", routeHref(firstPage.route));
showPage(firstPage, { initialData: defaultCatalog ? initialCatalog : null });
if (state.tab !== "profile" || state.detailOpen) loadStatus();

window.addEventListener("popstate", (event) => {
  const entry = event.state?.bvPage || { id: newPageId(), route: routeFromLocation(), ancestors: [], scroll: 0 };
  if (!event.state?.bvPage) history.replaceState({ bvPage: entry }, "", routeHref(entry.route));
  showPage(entry, { restore: true });
});
window.addEventListener("scroll", () => {
  if (activePage && !restoringScroll) pageScroll.set(activePage.id, window.scrollY);
}, { passive: true });
window.addEventListener("pagehide", savePageState);
window.addEventListener("online", loadStatus);
setInterval(loadStatus, 15000);

if ("serviceWorker" in navigator) {
  const worker = navigator.serviceWorker;
  if (!worker.controller) {
    worker.addEventListener("controllerchange", () => {
      const urls = [...document.images]
        .filter(image => image.complete && image.naturalWidth && image.currentSrc)
        .map(image => image.currentSrc);
      worker.controller?.postMessage({ type: "bedrockvault-seen-artwork", urls });
    }, { once: true });
  }
  worker.register("./sw.js", { updateViaCache: "none" }).catch(() => {});
}
