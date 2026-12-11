(() => {
  const PAGE_SIZE = 48;

  const state = {
    allItems: [],
    filtered: [],
    page: 1,
    chunkCache: new Map(),
  };

  const els = {
    statsText: document.getElementById("statsText"),
    searchInput: document.getElementById("searchInput"),
    clearBtn: document.getElementById("clearBtn"),
    categoryFilter: document.getElementById("categoryFilter"),
    brandFilter: document.getElementById("brandFilter"),
    statusFilter: document.getElementById("statusFilter"),
    minPrice: document.getElementById("minPrice"),
    maxPrice: document.getElementById("maxPrice"),
    sortSelect: document.getElementById("sortSelect"),
    resultsCount: document.getElementById("resultsCount"),
    productGrid: document.getElementById("productGrid"),
    topPagination: document.getElementById("topPagination"),
    bottomPagination: document.getElementById("bottomPagination"),
    dialog: document.getElementById("productDialog"),
    closeDialogBtn: document.getElementById("closeDialogBtn"),
    dialogBreadcrumb: document.getElementById("dialogBreadcrumb"),
    dialogTitle: document.getElementById("dialogTitle"),
    dialogBody: document.getElementById("dialogBody"),
  };

  // Fallback for browsers without declarative closedby support
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    els.dialog.addEventListener("click", (event) => {
      if (event.target !== els.dialog) return;
      const rect = els.dialog.getBoundingClientRect();
      const isInside =
        rect.top <= event.clientY &&
        event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX &&
        event.clientX <= rect.left + rect.width;
      if (!isInside) els.dialog.close();
    });
  }

  els.closeDialogBtn.addEventListener("click", () => els.dialog.close());

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function populateSelect(selectEl, values, label) {
    const sorted = Array.from(values).filter(Boolean).sort((a, b) => a.localeCompare(b));
    const frag = document.createDocumentFragment();
    const def = document.createElement("option");
    def.value = "";
    def.textContent = label;
    frag.appendChild(def);
    for (const val of sorted) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = val;
      frag.appendChild(opt);
    }
    selectEl.replaceChildren(frag);
  }

  function buildFilterOptions(items) {
    const topCats = new Set();
    const brands = new Set();
    const statuses = new Set();
    for (const item of items) {
      if (item.cat) {
        const top = item.cat.split(" > ")[0].trim();
        if (top) topCats.add(top);
      }
      if (item.b) brands.add(item.b);
      if (item.s) statuses.add(item.s);
    }
    populateSelect(els.categoryFilter, topCats, "All Categories");
    populateSelect(els.brandFilter, brands, "All Brands");
    populateSelect(els.statusFilter, statuses, "All Statuses");
  }

  function applyFilters() {
    const query = els.searchInput.value.trim().toLowerCase();
    const tokens = query ? query.split(/\s+/).filter(Boolean) : [];
    const cat = els.categoryFilter.value;
    const brand = els.brandFilter.value;
    const status = els.statusFilter.value;
    const minP = els.minPrice.value !== "" ? Number(els.minPrice.value) : null;
    const maxP = els.maxPrice.value !== "" ? Number(els.maxPrice.value) : null;
    const sortBy = els.sortSelect.value;

    const out = state.allItems.filter((item) => {
      if (cat && !(item.cat === cat || item.cat.startsWith(cat + " > "))) return false;
      if (brand && item.b !== brand) return false;
      if (status && item.s !== status) return false;
      if (minP !== null && (item.p == null || item.p < minP)) return false;
      if (maxP !== null && (item.p == null || item.p > maxP)) return false;
      if (tokens.length > 0) {
        const hay = `${item.t} ${item.b} ${item.c} ${item.cat} ${item.kf}`.toLowerCase();
        for (const tok of tokens) {
          if (!hay.includes(tok)) return false;
        }
      }
      return true;
    });

    if (sortBy === "price_asc") {
      out.sort((a, b) => (a.p ?? Infinity) - (b.p ?? Infinity));
    } else if (sortBy === "price_desc") {
      out.sort((a, b) => (b.p ?? -1) - (a.p ?? -1));
    } else if (sortBy === "name_asc") {
      out.sort((a, b) => a.t.localeCompare(b.t));
    }

    state.filtered = out;
    state.page = 1;
    renderPage();
  }

  function renderPagination(container, totalPages) {
    if (totalPages <= 1) {
      container.replaceChildren();
      return;
    }
    const frag = document.createDocumentFragment();
    const addBtn = (label, targetPage, disabled = false, active = false) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = label;
      btn.disabled = disabled;
      if (active) btn.classList.add("active");
      btn.addEventListener("click", () => {
        state.page = targetPage;
        renderPage();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
      frag.appendChild(btn);
    };

    addBtn("Prev", state.page - 1, state.page <= 1);
    const start = Math.max(1, state.page - 2);
    const end = Math.min(totalPages, state.page + 2);
    if (start > 1) addBtn("1", 1, false, state.page === 1);
    for (let p = start; p <= end; p++) {
      addBtn(String(p), p, false, p === state.page);
    }
    if (end < totalPages) addBtn(String(totalPages), totalPages, false, state.page === totalPages);
    addBtn("Next", state.page + 1, state.page >= totalPages);

    container.replaceChildren(frag);
  }

  function renderPage() {
    const total = state.filtered.length;
    const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    if (state.page > totalPages) state.page = totalPages;

    const start = (state.page - 1) * PAGE_SIZE;
    const slice = state.filtered.slice(start, start + PAGE_SIZE);

    els.resultsCount.textContent =
      total === 0
        ? "No matching products found."
        : `Showing ${start + 1}–${start + slice.length} of ${total.toLocaleString()} products`;

    renderPagination(els.topPagination, totalPages);
    renderPagination(els.bottomPagination, totalPages);

    const frag = document.createDocumentFragment();
    for (const item of slice) {
      const card = document.createElement("article");
      card.className = "card";
      card.tabIndex = 0;
      const statusCls = item.s && item.s.toLowerCase().includes("in stock") ? "in-stock" : "out-stock";
      const regHtml =
        item.rp && item.rp !== item.ps
          ? `<span class="price-reg">${escapeHtml(item.rp)}</span>`
          : "";

      card.innerHTML = `
        <div class="card-img-wrap">
          ${item.img ? `<img src="${escapeHtml(item.img)}" alt="${escapeHtml(item.t)}" loading="lazy" />` : `<span>No Image</span>`}
        </div>
        <div class="card-meta">
          <span>${escapeHtml(item.b || "Star Tech")}${item.c ? ` • #${escapeHtml(item.c)}` : ""}</span>
          <span class="badge ${statusCls}">${escapeHtml(item.s || "N/A")}</span>
        </div>
        <h3 class="card-title">${escapeHtml(item.t)}</h3>
        <p class="card-features">${escapeHtml(item.kf || item.cat)}</p>
        <div class="card-price-row">
          <span class="price-main">${escapeHtml(item.ps || "Call for price")}</span>
          ${regHtml}
        </div>
      `;

      const open = () => openProductModal(item);
      card.addEventListener("click", open);
      card.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
      frag.appendChild(card);
    }

    els.productGrid.replaceChildren(frag);
  }

  async function loadChunk(chunkIdx) {
    if (state.chunkCache.has(chunkIdx)) return state.chunkCache.get(chunkIdx);
    const padded = String(chunkIdx).padStart(3, "0");
    const resp = await fetch(`data/chunks/chunk_${padded}.json`);
    if (!resp.ok) throw new Error(`Failed to load chunk ${padded}`);
    const data = await resp.json();
    state.chunkCache.set(chunkIdx, data);
    return data;
  }

  async function openProductModal(item) {
    els.dialogBreadcrumb.textContent = item.cat || "Star Tech";
    els.dialogTitle.textContent = item.t;
    els.dialogBody.innerHTML = `<p class="loading-msg">Loading full specifications and details…</p>`;
    els.dialog.showModal();

    try {
      const chunk = await loadChunk(item.ch);
      const full = chunk[item.li];
      if (!full) throw new Error("Product record not found in chunk");
      renderModalDetails(full);
    } catch (err) {
      els.dialogBody.innerHTML = `<p class="loading-msg">Could not load details: ${escapeHtml(err.message)}</p>`;
    }
  }

  function renderModalDetails(p) {
    const imgs = p.image_urls || [];
    const mainSrc = imgs[0] || "";
    const thumbsHtml = imgs
      .map(
        (u, idx) => `
          <button type="button" class="${idx === 0 ? "active" : ""}" data-src="${escapeHtml(u)}">
            <img src="${escapeHtml(u)}" alt="Thumbnail ${idx + 1}" />
          </button>`
      )
      .join("");

    const featuresHtml = (p.key_features || [])
      .map((f) => `<li>${escapeHtml(f)}</li>`)
      .join("");

    const specsHtml = Object.entries(p.specifications || {})
      .map(([secName, rows]) => {
        const trs = Object.entries(rows || {})
          .map(
            ([k, v]) => `
              <tr>
                <th>${escapeHtml(k)}</th>
                <td>${escapeHtml(v)}</td>
              </tr>`
          )
          .join("");
        return `
          <div class="spec-section">
            <h3>${escapeHtml(secName)}</h3>
            <table class="spec-table"><tbody>${trs}</tbody></table>
          </div>`;
      })
      .join("");

    els.dialogBody.innerHTML = `
      <div class="detail-top">
        <div>
          <div class="gallery-main">
            ${mainSrc ? `<img id="modalMainImg" src="${escapeHtml(mainSrc)}" alt="${escapeHtml(p.title)}" />` : "No Image"}
          </div>
          ${imgs.length > 1 ? `<div class="gallery-thumbs" id="modalThumbs">${thumbsHtml}</div>` : ""}
        </div>
        <div>
          <div class="detail-meta-list">
            ${p.brand ? `<span class="detail-meta-pill">Brand: <strong>${escapeHtml(p.brand)}</strong></span>` : ""}
            ${p.product_code ? `<span class="detail-meta-pill">Code: <strong>${escapeHtml(p.product_code)}</strong></span>` : ""}
            ${p.status ? `<span class="detail-meta-pill">Status: <strong>${escapeHtml(p.status)}</strong></span>` : ""}
          </div>
          <div class="detail-price">
            ${escapeHtml(p.price || "N/A")}
            ${p.regular_price ? `<span class="price-reg" style="margin-left:8px;font-size:1rem;">Regular: ${escapeHtml(p.regular_price)}</span>` : ""}
          </div>
          ${featuresHtml ? `<ul class="detail-features">${featuresHtml}</ul>` : ""}
          <a class="visit-btn" href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer">
            View on Star Tech ↗
          </a>
        </div>
      </div>
      ${specsHtml}
      ${p.description ? `<div class="spec-section"><h3>Description</h3><div class="desc-box">${escapeHtml(p.description)}</div></div>` : ""}
    `;

    const thumbs = els.dialogBody.querySelector("#modalThumbs");
    const mainImg = els.dialogBody.querySelector("#modalMainImg");
    if (thumbs && mainImg) {
      thumbs.addEventListener("click", (e) => {
        const btn = e.target.closest("button[data-src]");
        if (!btn) return;
        mainImg.src = btn.dataset.src;
        for (const b of thumbs.querySelectorAll("button")) {
          b.classList.toggle("active", b === btn);
        }
      });
    }
  }

  let debounceTimer = null;
  els.searchInput.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(applyFilters, 180);
  });

  [els.categoryFilter, els.brandFilter, els.statusFilter, els.sortSelect].forEach((el) =>
    el.addEventListener("change", applyFilters)
  );
  [els.minPrice, els.maxPrice].forEach((el) =>
    el.addEventListener("input", () => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(applyFilters, 220);
    })
  );

  els.clearBtn.addEventListener("click", () => {
    els.searchInput.value = "";
    els.categoryFilter.value = "";
    els.brandFilter.value = "";
    els.statusFilter.value = "";
    els.minPrice.value = "";
    els.maxPrice.value = "";
    els.sortSelect.value = "default";
    applyFilters();
  });

  async function init() {
    try {
      const resp = await fetch("data/search-index.json");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.allItems = await resp.json();
      els.statsText.textContent = `${state.allItems.length.toLocaleString()} scraped products indexed`;
      buildFilterOptions(state.allItems);
      applyFilters();
    } catch (err) {
      els.statsText.textContent = "Failed to load catalog data.";
      els.resultsCount.textContent = `Error: ${err.message}. Serve this folder via HTTP or GitHub Pages.`;
    }
  }

  init();
})();
