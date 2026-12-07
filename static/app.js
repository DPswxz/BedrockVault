const state = {
  tab: "bestsellers",
  search: "",
  category: "All",
  onlyPaid: true,
  onlyUnowned: false,
  sort: "popular_desc",
  viewMode: "grid",
  currency: "MC",
  page: 1,
  pageSize: 24,
  updateType: "All",
  updateSearch: "",
  updateOnlyOwned: false,
  scheduleTimes: ["04:00", "10:00", "16:00", "22:00"],
  status: null,
  pollTimer: null,
  detailOpen: false,
};

const cardShotCache = {};
const cardShotIndex = {};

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
    return d.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
  } catch {
    return iso.slice(0, 10);
  }
}

function fmtDateFullCn(iso) {
  if (!iso) return "-";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso.slice(0, 10);
    return d.toLocaleDateString("zh-CN", { year: "numeric", month: "long", day: "numeric", weekday: "long" });
  } catch {
    return iso.slice(0, 10);
  }
}

function fmtDateTime(iso) {
  if (!iso) return "-";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
  } catch {
    return iso;
  }
}

function fmtPriceLabel(mc) {
  if (!mc || mc === 0) return `FREE`;
  if (state.currency === "CNY") return `¥${(mc * 0.042).toFixed(0)}`;
  return `${mc}`;
}

function fmtRatingNum(n) {
  return Number(n || 0).toLocaleString("en-US");
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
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
    content_update: ["资源包更新", "badge-update"],
    discount_start: ["开启打折", "badge-sale"],
    price_drop: ["价格下调", "badge-owned"],
    discount_end: ["折扣结束", "badge-cat"],
    price_up: ["价格上调", "badge-cat"],
    metadata_update: ["元数据更新", "badge-cat"],
  };
  const [label, cls] = map[type] || [type, "badge-cat"];
  return `<span class="badge ${cls}">${label}</span>`;
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(data.detail || data.message || `请求失败 (${resp.status})`);
  return data;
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

window.toggleCurrency = function () {
  state.currency = state.currency === "MC" ? "CNY" : "MC";
  const lbl = document.getElementById("currencyLabel");
  if (lbl) lbl.textContent = state.currency === "MC" ? "币种：Minecoins" : "币种：人民币估值";
  if (["bestsellers", "catalog", "sales", "owned"].includes(state.tab) && !state.detailOpen) {
    loadItems();
  }
};

window.toggleOnlyPaid = function () {
  state.onlyPaid = !state.onlyPaid;
  document.getElementById("btnOnlyPaid").classList.toggle("active", state.onlyPaid);
  state.page = 1;
  loadItems();
};

window.toggleOnlyUnowned = function () {
  state.onlyUnowned = !state.onlyUnowned;
  document.getElementById("btnOnlyUnowned").classList.toggle("active", state.onlyUnowned);
  state.page = 1;
  loadItems();
};

window.setViewMode = function (mode) {
  state.viewMode = mode;
  document.getElementById("btnViewGrid").classList.toggle("active", mode === "grid");
  document.getElementById("btnViewList").classList.toggle("active", mode === "list");
  loadItems();
};

async function loadStatus() {
  try {
    const data = await apiFetch("/api/status");
    state.status = data;
    const s = data.stats;
    const cats = data.categories || {};

    document.getElementById("cntAll").textContent = s.total_items;
    document.getElementById("cntSale").textContent = s.on_sale_count;
    document.getElementById("cntUpdates").textContent = s.updates_7d;
    document.getElementById("cntOwned").textContent = s.owned_count;

    document.getElementById("catCntAll").textContent = s.total_items;
    document.getElementById("catCntAddOn").textContent = cats["Add-On"] || 0;
    document.getElementById("catCntWorld").textContent = cats["World"] || 0;
    document.getElementById("catCntMashUp").textContent = cats["Mash-Up"] || 0;
    document.getElementById("catCntTexture").textContent = cats["Texture Pack"] || 0;
    document.getElementById("catCntSkin").textContent = cats["Skin Pack"] || 0;

    state.scheduleTimes = data.sync_schedule_times || ["04:00", "10:00", "16:00", "22:00"];
    document.getElementById("sidebarNextSync").textContent = `下次采集：${data.next_sync_label || "-"}`;
    const nextBadge = document.getElementById("nextSyncBadge");
    if (nextBadge) nextBadge.textContent = `下次自动采集：${data.next_sync_label || "-"}`;
    renderScheduleSlots();

    document.getElementById("demoBanner").classList.toggle("hidden", !data.is_demo);

    const dot = document.getElementById("syncDot");
    const syncBtn = document.getElementById("btnSyncNow");
    if (data.is_syncing) {
      dot.classList.add("spinning");
      syncBtn.textContent = "正在采集中...";
    } else {
      dot.classList.remove("spinning");
      syncBtn.textContent = "立即同步数据";
    }

    const accArea = document.getElementById("accountArea");
    if (data.account && data.account.signed_in) {
      accArea.innerHTML = `
        <div class="account-pill" style="cursor:pointer;" onclick="switchTab('profile')" title="查看个人主页与游戏数据">
          <span>● ${escapeHtml(data.account.gamertag || "已登录")}</span>
          <button class="account-logout" onclick="event.stopPropagation(); logoutMs()" title="退出微软账号">退出</button>
        </div>
      `;
    } else {
      accArea.innerHTML = `<button class="btn btn-emerald btn-full" onclick="openLoginModal()">登录微软账号</button>`;
    }
  } catch (e) {
    console.error(e);
  }
}

window.switchTab = function (tab) {
  closeDetailView(true);
  state.tab = tab;
  state.page = 1;

  document.querySelectorAll("#navTabs .side-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
  });

  const isCatalogLike = ["bestsellers", "catalog", "sales", "owned"].includes(tab);
  document.getElementById("catalogControls").classList.toggle("hidden", !isCatalogLike);
  document.getElementById("sideCatSection").classList.toggle("hidden", !isCatalogLike);
  document.getElementById("sideFilterSection").classList.toggle("hidden", !isCatalogLike);
  document.getElementById("viewCatalog").classList.toggle("hidden", !isCatalogLike);
  document.getElementById("viewUpdates").classList.toggle("hidden", tab !== "updates");
  document.getElementById("viewProfile").classList.toggle("hidden", tab !== "profile");
  document.getElementById("viewSync").classList.toggle("hidden", tab !== "sync");

  if (tab === "bestsellers") {
    state.sort = "popular_desc";
    state.onlyPaid = true;
  } else if (tab === "sales") {
    state.sort = "discount_desc";
    state.onlyPaid = false;
  } else if (tab === "owned") {
    state.sort = "modified_desc";
    state.onlyPaid = false;
    state.onlyUnowned = false;
  } else if (tab === "catalog") {
    state.sort = "modified_desc";
    state.onlyPaid = false;
  }

  document.getElementById("sortSelect").value = state.sort;
  document.getElementById("btnOnlyPaid").classList.toggle("active", state.onlyPaid);
  document.getElementById("btnOnlyUnowned").classList.toggle("active", state.onlyUnowned);

  if (isCatalogLike) loadItems();
  if (tab === "updates") loadUpdates();
  if (tab === "profile") loadProfile(false);
  if (tab === "sync") {
    renderScheduleSlots();
    loadSyncRuns();
  }
};

async function loadItems() {
  const params = new URLSearchParams({
    search: state.search,
    category: state.category,
    only_sale: state.tab === "sales" ? "true" : "false",
    only_owned: state.tab === "owned" ? "true" : "false",
    only_paid: state.onlyPaid ? "true" : "false",
    only_unowned: state.onlyUnowned && state.tab !== "owned" ? "true" : "false",
    sort: state.sort,
    page: String(state.page),
    page_size: String(state.pageSize),
  });

  const titleMap = {
    bestsellers: state.onlyPaid ? "付费热销榜" : "全站热销榜",
    catalog: "全部市场目录",
    sales: "打折监控榜",
    owned: "我的已购库存与 Add-On",
  };
  const catSuffix = state.category !== "All" ? ` · ${state.category}` : "";
  document.getElementById("viewTitle").textContent = `${titleMap[state.tab] || "市场库"}${catSuffix}`;

  const container = document.getElementById("itemsContainer");
  try {
    const data = await apiFetch(`/api/items?${params.toString()}`);
    document.getElementById("resultSummary").textContent = `共 ${data.total} 项`;
    renderPagination(data.total, data.page, data.page_size);

    if (!data.items.length) {
      container.className = "";
      container.innerHTML = `<div class="empty-state">没有符合条件的条目，请尝试切换分类或关闭左侧快捷筛选。</div>`;
      return;
    }

    if (state.viewMode === "list") {
      container.className = "table-wrap";
      container.innerHTML = `
        <table class="items-list-table">
          <thead>
            <tr>
              ${state.tab === "bestsellers" ? "<th>#</th>" : ""}
              <th>模组 / 作者</th>
              <th>分类</th>
              <th>最后更新</th>
              <th>评分</th>
              <th>价格</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            ${data.items
              .map((it, idx) => {
                const rank = (data.page - 1) * data.page_size + idx + 1;
                return `
                  <tr onclick="openItemDetail('${escapeHtml(it.id)}')">
                    ${state.tab === "bestsellers" ? `<td><span class="badge badge-rank ${rank <= 3 ? `badge-rank-${rank}` : ""}">#${rank}</span></td>` : ""}
                    <td>
                      <div style="display:flex;align-items:center;gap:12px;">
                        <img class="list-thumb" src="${escapeHtml(it.thumbnail_url || "")}" loading="lazy" />
                        <div>
                          <div style="font-weight:700;">${escapeHtml(it.title)}</div>
                          <div class="muted" style="font-size:0.84rem;">${escapeHtml(it.creator_name)}</div>
                        </div>
                      </div>
                    </td>
                    <td><span class="badge badge-cat">${escapeHtml(it.category)}</span></td>
                    <td class="muted">${fmtDate(it.last_modified_date)}</td>
                    <td>${renderDiamondPips(it.rating_average)} <span class="muted" style="font-size:0.84rem;">(${fmtRatingNum(it.rating_count)})</span></td>
                    <td style="font-family:ui-monospace,monospace;font-weight:700;color:#fbbf24;">${fmtPriceLabel(it.current_price)}</td>
                    <td>${it.is_owned ? `<span class="badge badge-owned">已拥有</span>` : `<span class="muted">-</span>`}</td>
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

        const dotsCount = Math.max(shots.length, 6);
        let dotsHtml = "";
        for (let d = 0; d < Math.min(dotsCount, 9); d++) {
          dotsHtml += `<span class="pager-dot ${d === 0 ? "active" : ""}"></span>`;
        }

        return `
          <div class="chunk-card-slot" onmouseenter="prefetchCardMedia('${escapeHtml(it.id)}')">
            <article class="chunk-card" onclick="openItemDetail('${escapeHtml(it.id)}')">
              <div class="chunk-thumb-wrap">
                <img id="card-img-${escapeHtml(it.id)}" src="${escapeHtml(it.thumbnail_url || "")}" alt="${escapeHtml(it.title)}" loading="lazy" />
                <div class="chunk-top-left">
                  ${state.tab === "bestsellers" ? `<span class="badge badge-rank ${rank <= 3 ? `badge-rank-${rank}` : ""}">#${rank}</span>` : ""}
                </div>
                <div class="chunk-top-right">
                  ${it.is_owned ? `<span class="badge badge-owned">已拥有</span>` : ""}
                  ${it.is_on_sale ? `<span class="badge badge-sale">-${it.discount_percent}%</span>` : ""}
                </div>
                <div class="chunk-price-pill">
                  <span>${fmtPriceLabel(it.current_price)}</span>
                  ${it.current_price > 0 && state.currency === "MC" ? `<span class="mc-coin-icon">M</span>` : ""}
                </div>
              </div>

              <div class="chunk-hover-pager" onclick="event.stopPropagation()">
                <button class="pager-arrow" onclick="stepCardShot('${escapeHtml(it.id)}', -1)" title="上一张预览">‹</button>
                <div class="pager-dots" id="card-dots-${escapeHtml(it.id)}">${dotsHtml}</div>
                <button class="pager-arrow" onclick="stepCardShot('${escapeHtml(it.id)}', 1)" title="下一张预览">›</button>
              </div>

              <div class="chunk-info">
                <div class="chunk-row-1">
                  <div class="chunk-title-wrap">
                    <span class="cat-mini-icon">${catIcon(it.category)}</span>
                    <span class="chunk-title">${escapeHtml(it.title)}</span>
                  </div>
                  ${renderDiamondPips(it.rating_average)}
                </div>

                <div class="chunk-hover-extra">
                  <div class="chunk-row-2">
                    <span>${escapeHtml(it.creator_name)}</span>
                    <span>${fmtRatingNum(it.rating_count)} Ratings</span>
                  </div>
                </div>
              </div>
            </article>
          </div>
        `;
      })
      .join("");
  } catch (e) {
    container.className = "";
    container.innerHTML = `<div class="empty-state">加载失败：${escapeHtml(e.message)}</div>`;
  }
}

const _prefetchPromises = new Map();
window.prefetchCardMedia = function (itemId) {
  if ((cardShotCache[itemId] || []).length > 1) return Promise.resolve(cardShotCache[itemId]);
  if (_prefetchPromises.has(itemId)) return _prefetchPromises.get(itemId);

  const p = apiFetch(`/api/items/${encodeURIComponent(itemId)}`)
    .then((it) => {
      const shots = [];
      if (it.thumbnail_url) shots.push(it.thumbnail_url);
      for (const s of it.screenshots || []) {
        if (s && !shots.includes(s)) shots.push(s);
      }
      if (shots.length > 0) {
        cardShotCache[itemId] = shots;
        updateCardDots(itemId);
      }
      return shots;
    })
    .catch(() => cardShotCache[itemId] || [])
    .finally(() => _prefetchPromises.delete(itemId));

  _prefetchPromises.set(itemId, p);
  return p;
};

function updateCardDots(itemId) {
  const dotsEl = document.getElementById(`card-dots-${itemId}`);
  if (!dotsEl) return;
  const shots = cardShotCache[itemId] || [];
  const cur = cardShotIndex[itemId] || 0;
  const total = Math.min(Math.max(shots.length, 1), 9);
  let html = "";
  for (let i = 0; i < total; i++) {
    html += `<span class="pager-dot ${i === cur % total ? "active" : ""}" onclick="event.stopPropagation(); jumpCardShot('${escapeHtml(itemId)}', ${i})"></span>`;
  }
  dotsEl.innerHTML = html;
}

window.jumpCardShot = async function (itemId, idx) {
  await window.prefetchCardMedia(itemId);
  const shots = cardShotCache[itemId] || [];
  if (shots.length <= 1) return;
  cardShotIndex[itemId] = idx % shots.length;
  const img = document.getElementById(`card-img-${itemId}`);
  if (img) img.src = shots[cardShotIndex[itemId]];
  updateCardDots(itemId);
};

window.stepCardShot = async function (itemId, delta) {
  await window.prefetchCardMedia(itemId);
  const shots = cardShotCache[itemId] || [];
  if (shots.length <= 1) {
    showToast("该模组暂无更多预览截图", 1800);
    return;
  }
  const next = ((cardShotIndex[itemId] || 0) + delta + shots.length) % shots.length;
  cardShotIndex[itemId] = next;
  const img = document.getElementById(`card-img-${itemId}`);
  if (img) img.src = shots[next];
  updateCardDots(itemId);
};

function renderPagination(total, page, pageSize) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const el = document.getElementById("pagination");
  if (totalPages <= 1) { el.innerHTML = ""; return; }
  el.innerHTML = `
    <button class="btn btn-secondary" ${page <= 1 ? "disabled" : ""} onclick="goPage(${page - 1})">上一页</button>
    <span class="muted">第 ${page} / ${totalPages} 页</span>
    <button class="btn btn-secondary" ${page >= totalPages ? "disabled" : ""} onclick="goPage(${page + 1})">下一页</button>
  `;
}

window.goPage = function (p) {
  state.page = Math.max(1, p);
  loadItems();
  window.scrollTo({ top: 0, behavior: "smooth" });
};

/* =========================================================
   FULL-WIDTH DETAIL VIEW
   ========================================================= */
let panoPaused = false;

window.openItemDetail = async function (itemId) {
  state.detailOpen = true;
  document.getElementById("viewCatalog").classList.add("hidden");
  document.getElementById("viewUpdates").classList.add("hidden");
  document.getElementById("viewProfile").classList.add("hidden");
  document.getElementById("viewSync").classList.add("hidden");
  document.getElementById("catalogControls").classList.add("hidden");
  document.getElementById("viewDetail").classList.remove("hidden");
  window.scrollTo({ top: 0, behavior: "instant" });

  const content = document.getElementById("detailContent");
  content.innerHTML = `<div class="empty-state">正在加载高清截图、全景图、评分分布与历史更新记录...</div>`;

  try {
    const it = await apiFetch(`/api/items/${encodeURIComponent(itemId)}`);
    document.getElementById("detailTitle").textContent = it.title;
    document.getElementById("detailCreator").textContent = it.creator_name;
    document.getElementById("detailTopBadges").innerHTML = `
      ${it.is_owned ? `<span class="badge badge-owned">已拥有</span>` : ""}
      ${it.is_on_sale ? `<span class="badge badge-sale">-${it.discount_percent}%</span>` : ""}
      <span class="badge badge-cat">${escapeHtml(it.category)}</span>
      <span class="badge badge-rank" style="font-size:0.95rem;padding:5px 12px;">
        ${fmtPriceLabel(it.current_price)}${it.current_price > 0 && state.currency === "MC" ? " MC" : ""}
      </span>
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
      : `<div class="muted">作者暂未在 PlayFab 填写官方 Changelog 文字。</div>`;

    const historyHtml = (it.update_logs || []).length
      ? `<div class="history-timeline">
           ${it.update_logs
             .map(
               (u) => `
             <div class="history-entry">
               <div class="history-entry-head">
                 <div style="display:flex;gap:8px;align-items:center;">
                   ${changeTypeBadge(u.change_type)}
                   <span style="font-size:0.86rem;color:#a1a8b8;">更新日期：${fmtDate(u.item_modified_date || u.detected_at)}</span>
                 </div>
                 <span style="font-size:0.82rem;color:#737b8c;">采集检测：${fmtDateTime(u.detected_at)}</span>
               </div>
               <div class="history-entry-summary">${escapeHtml(u.summary)}</div>
               ${u.old_value || u.new_value ? `<div class="history-entry-diff">${escapeHtml(u.old_value || "-")} → ${escapeHtml(u.new_value || "-")}</div>` : ""}
             </div>
           `
             )
             .join("")}
         </div>`
      : `<div class="muted">已纳入后台定时监测（每天 04/10/16/22 点），后续每次版本更新、资源包变动或价格调整都将自动追加为历史更新记录。</div>`;

    panoPaused = false;
    content.innerHTML = `
      <div class="media-section-label">
        <span>SCREENSHOTS (${shots.length})</span>
        <span class="muted" style="font-size:0.84rem;">按住鼠标左右拖动 / 滚轮滑动浏览 · 点击放大</span>
      </div>
      <div class="screenshots-strip-wrap">
        <button class="strip-nav-btn strip-nav-prev" onclick="scrollShotsStrip(-520)" title="向左滑动">‹</button>
        <div class="screenshots-strip" id="shotsStrip">
          ${shots.map((u) => `<div class="shot-card" data-url="${escapeHtml(u)}"><img src="${escapeHtml(u)}" alt="screenshot" draggable="false" loading="lazy" /></div>`).join("")}
        </div>
        <button class="strip-nav-btn strip-nav-next" onclick="scrollShotsStrip(520)" title="向右滑动">›</button>
      </div>

      ${
        it.panorama_url
          ? `<div class="panorama-block">
               <div class="media-section-label">
                 <span>PANORAMA 全景图预览</span>
                 <a class="btn btn-ghost btn-sm" href="${escapeHtml(it.panorama_url)}" target="_blank" rel="noopener noreferrer">查看原图 ↗</a>
               </div>
               <div class="panorama-stage" id="panoStage">
                 <div class="panorama-track" id="panoTrack" style="background-image:url('${escapeHtml(it.panorama_url)}');"></div>
                 <div class="panorama-hint">🌐 全景图自动漫游中 · 按住鼠标左右拖动</div>
                 <div class="panorama-controls">
                   <button class="btn btn-secondary btn-sm" id="btnPanoToggle" onclick="togglePanoPlay()">⏸ 暂停</button>
                 </div>
               </div>
             </div>`
          : ""
      }

      <div class="detail-bento">
        <div class="bento-col">
          <div class="bento-card">
            <h3 class="bento-title">Details</h3>
            <div class="details-lines">
              <div>Minimum Version: <strong>${escapeHtml(it.min_client_version || it.version_label || "Bedrock Latest")}</strong></div>
              <div>Launched: <strong>${fmtDateFullCn(it.creation_date)}</strong></div>
              <div>Updated: <strong>${fmtDateFullCn(it.last_modified_date)}</strong></div>
              <div>Price / Lowest: <strong style="color:#fbbf24;">${it.current_price === 0 ? "Free" : `${it.current_price} MC`}</strong> <span class="muted">/ 史低 ${it.lowest_price === 0 ? "Free" : `${it.lowest_price} MC`}</span></div>
            </div>
            ${it.description ? `<p class="muted" style="margin-top:16px;line-height:1.7;">${escapeHtml(it.description)}</p>` : ""}
          </div>

          <div class="bento-card">
            <div class="ratings-header">
              <div>
                <div class="ratings-big-count">${fmtRatingNum(it.rating_count)} Ratings</div>
                <div class="ratings-sub">(Minecraft Store)</div>
              </div>
              <div class="ratings-score-right">
                ${renderDiamondPips(it.rating_average)}
                <span>${it.rating_average || "-"}/5</span>
              </div>
            </div>
            <div class="rating-bars">${barsHtml}</div>
          </div>

          <div class="bento-card">
            <h3 class="bento-title">Minecoins 价格变动历史</h3>
            ${buildPriceChartSvg(it.price_history)}
          </div>
        </div>

        <div class="bento-col">
          <div class="bento-card">
            <h3 class="bento-title">
              <span>Changelog</span>
              ${it.version_label ? `<span class="badge badge-cat">v${escapeHtml(it.version_label)}</span>` : ""}
            </h3>
            ${changelogHtml}
          </div>

          <div class="bento-card">
            <h3 class="bento-title">
              <span>历史更新记录</span>
              <span class="badge badge-update">${(it.update_logs || []).length} 条记录</span>
            </h3>
            ${historyHtml}
          </div>
        </div>
      </div>
    `;

    bindShotsDrag();
    bindPanoDrag();
  } catch (e) {
    content.innerHTML = `<div class="empty-state">加载详情失败：${escapeHtml(e.message)}</div>`;
  }
};

window.closeDetailView = function (silent = false) {
  if (!state.detailOpen && silent) return;
  state.detailOpen = false;
  document.getElementById("viewDetail").classList.add("hidden");
  if (!silent) {
    const isCatalogLike = ["bestsellers", "catalog", "sales", "owned"].includes(state.tab);
    document.getElementById("catalogControls").classList.toggle("hidden", !isCatalogLike);
    document.getElementById("viewCatalog").classList.toggle("hidden", !isCatalogLike);
    document.getElementById("viewUpdates").classList.toggle("hidden", state.tab !== "updates");
    document.getElementById("viewProfile").classList.toggle("hidden", state.tab !== "profile");
    document.getElementById("viewSync").classList.toggle("hidden", state.tab !== "sync");
  }
};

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

  strip.addEventListener(
    "wheel",
    (e) => {
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
        e.preventDefault();
        strip.scrollLeft += e.deltaY;
      }
    },
    { passive: false }
  );

  strip.addEventListener("click", (e) => {
    if (moved > 8) return; // Was a drag, not a click
    const card = e.target.closest(".shot-card");
    if (card && card.dataset.url) openLightbox(card.dataset.url);
  });
}

function bindPanoDrag() {
  const stage = document.getElementById("panoStage");
  const track = document.getElementById("panoTrack");
  if (!stage || !track) return;
  let dragging = false, startX = 0, posX = 0;
  stage.onmousedown = (e) => {
    if (e.target.closest("button")) return;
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

window.togglePanoPlay = function () {
  panoPaused = !panoPaused;
  const track = document.getElementById("panoTrack");
  const btn = document.getElementById("btnPanoToggle");
  if (track) track.classList.toggle("paused", panoPaused);
  if (btn) btn.textContent = panoPaused ? "▶ 播放" : "⏸ 暂停";
};

window.openLightbox = function (url) {
  document.getElementById("lightboxImg").src = url;
  document.getElementById("lightboxModal").classList.remove("hidden");
};

window.closeLightbox = function () {
  document.getElementById("lightboxModal").classList.add("hidden");
};

function buildPriceChartSvg(history) {
  if (!history || !history.length) return `<div class="muted">暂无价格历史点</div>`;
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
      <text x="${p.x.toFixed(1)}" y="${h - 6}" text-anchor="middle" fill="#737b8c" font-size="11">${fmtDate(p.recorded_at).slice(5)}</text>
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
window.loadProfile = async function (forceRefresh = false) {
  const host = document.getElementById("profileContent");
  host.innerHTML = `<div class="empty-state">正在从 Xbox Live 与 PlayFab 拉取个人资料、Minecoins 余额与 Minecraft 游戏统计...</div>`;
  try {
    const data = await apiFetch(`/api/profile?refresh=${forceRefresh ? "true" : "false"}`);
    const p = data.profile || {};
    const lib = data.library_summary || {};
    const heroStats = data.hero_stats || [];
    const titles = data.minecraft_titles || [];

    const mins = Number(data.minutes_played || 0);
    const hoursStr = mins >= 60 ? `${(mins / 60).toFixed(1)} 小时` : `${mins} 分钟`;

    const statLabelCn = {
      BlockBrokenTotal: "挖掘方块总数",
      MobKilledTotal: "击杀生物总数",
      DistanceTravelledTotal: "累计移动距离",
      MinutesPlayed: "累计游玩时长",
    };

    const heroStatCards = heroStats
      .map(
        (st) => `
        <div class="stat-card">
          <div class="stat-card-label">${escapeHtml(statLabelCn[st.key] || st.label)}</div>
          <div class="stat-card-value">${fmtRatingNum(st.value)}</div>
          <div class="stat-card-sub">${escapeHtml(st.label)}</div>
        </div>
      `
      )
      .join("");

    const libValMc = Number(lib.total_minecoins_value || 0);
    const libValRmb = (libValMc * 0.042).toFixed(0);
    const catBreakdown = (lib.by_category || [])
      .map((c) => `<span class="badge badge-cat">${escapeHtml(c.category)}: ${c.cnt}</span>`)
      .join("");

    const titlesHtml = titles.length
      ? titles
          .map(
            (t) => `
          <div class="title-row-card">
            <div class="title-row-head">
              <div>
                <div class="title-row-name">${escapeHtml(t.name)}</div>
                <div class="muted" style="font-size:0.82rem;">平台：${escapeHtml((t.devices || []).join(" / ") || "-")} · 最近游玩：${fmtDate(t.last_played)}</div>
              </div>
              <span class="badge badge-cat">${t.current_achievements} 成就 · ${t.current_gamerscore}/${t.total_gamerscore} G</span>
            </div>
            <div class="ach-bar-track">
              <div class="ach-bar-fill" style="width:${Math.min(100, t.progress_percent || 0)}%;"></div>
            </div>
          </div>
        `
          )
          .join("")
      : `<div class="muted">暂未拉取到 Minecraft 平台游玩记录</div>`;

    const recentOwnedHtml = (lib.recently_updated_owned || []).length
      ? (lib.recently_updated_owned || [])
          .map(
            (it) => `
          <div class="title-row-card" style="cursor:pointer;display:flex;align-items:center;gap:12px;" onclick="openItemDetail('${escapeHtml(it.id)}')">
            <img class="list-thumb" src="${escapeHtml(it.thumbnail_url || "")}" loading="lazy" />
            <div style="flex:1;min-width:0;">
              <div class="title-row-name" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(it.title)}</div>
              <div class="muted" style="font-size:0.82rem;">${escapeHtml(it.creator_name)} · 更新于 ${fmtDate(it.last_modified_date)}</div>
            </div>
            <span class="badge badge-cat">${escapeHtml(it.category)}</span>
          </div>
        `
          )
          .join("")
      : `<div class="muted">暂无已购模组记录</div>`;

    host.innerHTML = `
      <div class="profile-hero">
        <div class="profile-identity">
          ${p.avatar_url ? `<img class="profile-avatar" src="${escapeHtml(p.avatar_url)}" alt="${escapeHtml(p.gamertag)}" />` : `<div class="profile-avatar"></div>`}
          <div>
            <div class="profile-name-row">
              <h1 class="profile-gamertag">${escapeHtml(p.gamertag || "Xbox 玩家")}</h1>
              ${p.account_tier ? `<span class="badge badge-cat">${escapeHtml(p.account_tier)}</span>` : ""}
              ${p.reputation ? `<span class="badge badge-owned">${escapeHtml(p.reputation)}</span>` : ""}
            </div>
            <div class="profile-ids">XUID: ${escapeHtml(p.xuid || "-")} · PlayFab: ${escapeHtml(p.playfab_id || "-")}</div>
            ${p.bio ? `<div class="muted" style="margin-top:6px;">${escapeHtml(p.bio)}</div>` : ""}
          </div>
        </div>

        <div class="profile-hero-metrics">
          <div class="hero-metric-box">
            <div class="hero-metric-label">Xbox 总玩家分数</div>
            <div class="hero-metric-val" style="color:#4ade80;">${fmtRatingNum(p.gamerscore)} G</div>
          </div>
          <div class="hero-metric-box">
            <div class="hero-metric-label">Minecoins 余额</div>
            <div class="hero-metric-val" style="color:#fbbf24;">${fmtRatingNum(data.minecoins)} MC</div>
          </div>
          <div style="display:flex;align-items:center;">
            <button class="btn btn-secondary" onclick="loadProfile(true)">刷新数据</button>
          </div>
        </div>
      </div>

      <div class="stats-grid-4">
        <div class="stat-card">
          <div class="stat-card-label">已购资产库估值</div>
          <div class="stat-card-value" style="color:#fbbf24;">${fmtRatingNum(libValMc)} MC</div>
          <div class="stat-card-sub">约 ¥${libValRmb} · 共 ${lib.total_owned || 0} 项市场商品</div>
        </div>
        <div class="stat-card">
          <div class="stat-card-label">Minecraft 累计游玩</div>
          <div class="stat-card-value" style="color:#38bdf8;">${hoursStr}</div>
          <div class="stat-card-sub">来自 Xbox Live 统计</div>
        </div>
        ${heroStatCards}
      </div>

      <div class="profile-bento">
        <div class="panel-card">
          <div class="panel-head">
            <h2>Minecraft 各平台游玩与成就进度</h2>
          </div>
          ${titlesHtml}
        </div>

        <div class="panel-card">
          <div class="panel-head">
            <h2>我的资产库分布与近期更新</h2>
            <button class="btn btn-ghost btn-sm" onclick="switchTab('owned')">查看全部库存 →</button>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">${catBreakdown}</div>
          ${recentOwnedHtml}
        </div>
      </div>
    `;
  } catch (e) {
    host.innerHTML = `
      <div class="empty-state">
        <div style="margin-bottom:14px;">${escapeHtml(e.message)}</div>
        <button class="btn btn-emerald" onclick="openLoginModal()">登录微软账号</button>
      </div>
    `;
  }
};

/* Updates Feed */
async function loadUpdates() {
  const params = new URLSearchParams({
    change_type: state.updateType,
    only_owned: state.updateOnlyOwned ? "true" : "false",
    search: state.updateSearch,
    limit: "100",
  });
  const list = document.getElementById("updatesList");
  try {
    const data = await apiFetch(`/api/updates?${params.toString()}`);
    document.getElementById("updatesSummary").textContent = `共 ${data.updates.length} 条记录`;
    if (!data.updates.length) {
      list.innerHTML = `<div class="empty-state">暂无符合条件的更新记录。</div>`;
      return;
    }
    list.innerHTML = data.updates
      .map(
        (u) => `
        <div class="update-row" onclick="openItemDetail('${escapeHtml(u.item_id)}')">
          <div>
            <div class="update-header">
              ${changeTypeBadge(u.change_type)}
              ${u.is_owned ? `<span class="badge badge-owned">已拥有</span>` : ""}
              <span class="badge badge-cat">${escapeHtml(u.category)}</span>
              <span class="update-title">${escapeHtml(u.item_title)}</span>
            </div>
            <div class="update-summary">${escapeHtml(u.summary)}</div>
            ${u.old_value || u.new_value ? `<div class="update-diff">${escapeHtml(u.old_value || "-")} → ${escapeHtml(u.new_value || "-")}</div>` : ""}
          </div>
          <div class="update-time">
            <div>检测：${fmtDateTime(u.detected_at)}</div>
            <div>修改：${fmtDate(u.item_modified_date)}</div>
          </div>
        </div>
      `
      )
      .join("");
  } catch (e) {
    list.innerHTML = `<div class="empty-state">加载失败：${escapeHtml(e.message)}</div>`;
  }
}

/* Schedule Management */
function renderScheduleSlots() {
  const el = document.getElementById("scheduleSlots");
  if (!el) return;
  el.innerHTML = state.scheduleTimes
    .map(
      (t) => `
      <span class="slot-pill">
        <span>⏰ ${escapeHtml(t)}</span>
        <button class="slot-remove" onclick="removeScheduleTime('${escapeHtml(t)}')" title="移除">✕</button>
      </span>
    `
    )
    .join("");
}

window.addScheduleTime = function () {
  const val = document.getElementById("newTimeInput").value;
  if (!val) return;
  if (!state.scheduleTimes.includes(val)) {
    state.scheduleTimes.push(val);
    state.scheduleTimes.sort();
    renderScheduleSlots();
  }
};

window.removeScheduleTime = function (t) {
  if (state.scheduleTimes.length <= 1) return showToast("至少保留 1 个定时时间点");
  state.scheduleTimes = state.scheduleTimes.filter((x) => x !== t);
  renderScheduleSlots();
};

window.resetDefaultSchedule = function () {
  state.scheduleTimes = ["04:00", "10:00", "16:00", "22:00"];
  renderScheduleSlots();
  saveScheduleTimes();
};

window.saveScheduleTimes = async function () {
  try {
    const res = await apiFetch("/api/sync/schedule", {
      method: "POST",
      body: JSON.stringify({ times: state.scheduleTimes }),
    });
    state.scheduleTimes = res.sync_schedule_times;
    renderScheduleSlots();
    showToast(`定时计划已保存，下次采集：${res.next_sync_label}`);
    loadStatus();
  } catch (e) {
    showToast(e.message);
  }
};

async function loadSyncRuns() {
  const tbody = document.getElementById("syncRunsBody");
  try {
    const data = await apiFetch("/api/sync/runs?limit=20");
    if (!data.runs.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="muted">暂无采集记录</td></tr>`;
      return;
    }
    tbody.innerHTML = data.runs
      .map(
        (r) => `
        <tr>
          <td>${fmtDateTime(r.started_at)}</td>
          <td>${escapeHtml(r.run_type)}</td>
          <td><span class="badge ${r.status === "success" ? "badge-owned" : r.status === "error" ? "badge-sale" : "badge-update"}">${escapeHtml(r.status)}</span></td>
          <td>${r.items_scanned}</td>
          <td>${r.new_items}</td>
          <td>${r.updates_detected}</td>
          <td>${r.price_changes}</td>
          <td class="muted">${escapeHtml(r.message || "-")}</td>
        </tr>
      `
      )
      .join("");
  } catch (e) {
    tbody.innerHTML = `<tr><td colspan="8" class="muted">加载失败：${escapeHtml(e.message)}</td></tr>`;
  }
}

/* Microsoft Device Code Auth */
window.openLoginModal = function () {
  document.getElementById("loginModal").classList.remove("hidden");
  document.getElementById("loginModalBody").innerHTML = `
    <div style="text-align:center;padding:10px 0;">
      <p class="muted" style="margin-bottom:18px;">点击下方按钮生成微软官方设备码，完成 Xbox Live 与 PlayFab (20CA2) 授权。</p>
      <button class="btn btn-emerald" onclick="startDeviceLogin()">生成微软登录设备码</button>
    </div>
  `;
};

window.closeLoginModal = function () {
  if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
  document.getElementById("loginModal").classList.add("hidden");
};

window.startDeviceLogin = async function () {
  const body = document.getElementById("loginModalBody");
  body.innerHTML = `<div class="muted" style="text-align:center;padding:24px;">正在向微软请求设备登录码...</div>`;
  try {
    const res = await apiFetch("/api/auth/device/start", { method: "POST" });
    const uri = res.verification_uri || "https://www.microsoft.com/link";
    const code = res.user_code;
    body.innerHTML = `
      <div>
        <div class="muted">第 1 步：复制下方 8 位设备码</div>
        <div class="device-code-box">
          <div class="device-code-value">${escapeHtml(code)}</div>
          <div style="display:flex;justify-content:center;gap:10px;flex-wrap:wrap;">
            <button class="btn btn-secondary btn-sm" onclick="navigator.clipboard.writeText('${escapeHtml(code)}');showToast('已复制设备码')">复制设备码</button>
            <a class="btn btn-emerald btn-sm" href="${escapeHtml(uri)}" target="_blank" rel="noopener noreferrer">打开微软验证页面 ↗</a>
          </div>
        </div>
        <div id="pollStatus" class="muted" style="text-align:center;">第 2 步：在微软页面输入设备码并登录，本页正在自动等待授权完成...</div>
      </div>
    `;
    const intervalMs = Math.max(4, res.interval || 5) * 1000;
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(async () => {
      try {
        const poll = await apiFetch("/api/auth/device/poll", {
          method: "POST",
          body: JSON.stringify({ device_code: res.device_code }),
        });
        if (poll.status === "authorized") {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          showToast(`欢迎 ${poll.gamertag}！正在同步你的 Add-On 与市场数据`, 5000);
          closeLoginModal();
          await loadStatus();
          setTimeout(() => { loadStatus(); loadItems(); }, 3500);
        } else if (poll.status === "expired_token" || poll.status === "access_denied") {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          document.getElementById("pollStatus").textContent = "设备码已过期或被取消，请重新生成。";
        }
      } catch (err) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        document.getElementById("pollStatus").textContent = `授权失败：${err.message}`;
      }
    }, intervalMs);
  } catch (e) {
    body.innerHTML = `<div class="empty-state">获取设备码失败：${escapeHtml(e.message)}</div>`;
  }
};

window.logoutMs = async function () {
  if (!confirm("确定要退出微软账号并清除本地已购库存缓存吗？")) return;
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
    showToast("已退出微软账号");
    await loadStatus();
    loadItems();
  } catch (e) {
    showToast(e.message);
  }
};

window.triggerManualSync = async function () {
  const pages = parseInt(document.getElementById("pagesInput")?.value || "10", 10) || 10;
  try {
    const res = await apiFetch("/api/sync/trigger", {
      method: "POST",
      body: JSON.stringify({ max_pages: pages }),
    });
    showToast(res.message || "已启动同步");
    await loadStatus();
    setTimeout(() => {
      loadStatus();
      if (state.tab === "sync") loadSyncRuns();
      else if (state.tab === "updates") loadUpdates();
      else loadItems();
    }, 4000);
  } catch (e) {
    showToast(e.message, 4500);
  }
};

/* Bind Events */
document.getElementById("navTabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".side-btn");
  if (btn) switchTab(btn.dataset.tab);
});

document.getElementById("categoryTabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".side-btn");
  if (!btn) return;
  document.querySelectorAll("#categoryTabs .side-btn").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  state.category = btn.dataset.cat;
  state.page = 1;
  if (state.detailOpen) closeDetailView();
  loadItems();
});

document.getElementById("btnSyncNow").addEventListener("click", triggerManualSync);

let searchTimer = null;
document.getElementById("searchInput").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    state.search = e.target.value;
    state.page = 1;
    if (state.detailOpen) closeDetailView();
    if (!["bestsellers", "catalog", "sales", "owned"].includes(state.tab)) {
      switchTab("catalog");
    } else {
      loadItems();
    }
  }, 220);
});

document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    const inp = document.getElementById("searchInput");
    inp.focus();
    inp.select();
  } else if (e.key === "Escape") {
    closeLightbox();
    closeLoginModal();
    if (state.detailOpen) closeDetailView();
  }
});

document.getElementById("sortSelect").addEventListener("change", (e) => {
  state.sort = e.target.value;
  state.page = 1;
  loadItems();
});

let updTimer = null;
document.getElementById("updateSearchInput").addEventListener("input", (e) => {
  clearTimeout(updTimer);
  updTimer = setTimeout(() => {
    state.updateSearch = e.target.value;
    loadUpdates();
  }, 220);
});

document.getElementById("updateTypePills").addEventListener("click", (e) => {
  const pill = e.target.closest(".f-chip");
  if (!pill) return;
  document.querySelectorAll("#updateTypePills .f-chip").forEach((p) => p.classList.remove("active"));
  pill.classList.add("active");
  state.updateType = pill.dataset.type;
  loadUpdates();
});

document.getElementById("updateOnlyOwned").addEventListener("change", (e) => {
  state.updateOnlyOwned = e.target.checked;
  loadUpdates();
});

/* Boot */
loadStatus().then(() => loadItems());
setInterval(loadStatus, 15000);
