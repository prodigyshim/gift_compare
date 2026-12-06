/* 고향선물 — app logic */
(() => {
  "use strict";

  const BASE = "https://www.ilovegohyang.go.kr";
  const DATA_URL = "./data.json";
  const DATA_GZ_URL = "./data.json.gz";
  const PAGE = 36;
  const CKEY = "gohyang-compare-v1";
  const THEME_KEY = "gohyang-theme";
  const THEME_CHOICE_KEY = "gohyang-theme-choice";
  const DEFAULT_THEME = "light";
  const nf = new Intl.NumberFormat("ko-KR");
  const $ = (s) => document.querySelector(s);

  const esc = (v) =>
    String(v ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));

  const detailURL = (code) => `${BASE}/items/details.html?code=${encodeURIComponent(code || "")}`;
  const eventURL = (ev) => `${BASE}/featured/eventDetail.html?pages=${encodeURIComponent(ev?.id ?? "")}`;

  const CERT = {
    confirmed: { short: "확정", full: "확정 혜택", cls: "confirmed" },
    first_come: { short: "선착순", full: "선착순", cls: "first" },
    raffle: { short: "추첨", full: "추첨", cls: "raffle" },
    unknown: { short: "확인 필요", full: "확인 필요", cls: "unknown" },
  };
  const CERT_ORDER = { confirmed: 0, first_come: 1, raffle: 2, unknown: 3 };

  const certOf = (ev) => (ev && CERT[ev.certainty] ? ev.certainty : "unknown");
  const certCls = (type) => (CERT[type] ? CERT[type].cls : "unknown");
  const bestEvent = (evs) =>
    (evs || []).slice().sort((a, b) => CERT_ORDER[certOf(a)] - CERT_ORDER[certOf(b)])[0] || null;

  function eventFacts(ev) {
    const benefits = Array.isArray(ev?.benefits) ? ev.benefits : [];
    const methods = [...new Set(benefits.map((b) => b.method).filter(Boolean))];
    const conditions = [...new Set(benefits.map((b) => b.condition).filter(Boolean))];
    return { methods, conditions };
  }

  const state = { q: "", max: 30000, ev: "all", cert: "all", region: "", sort: "recommend", compare: new Set() };

  let DATA = null;
  let BY_ID = new Map();
  let REGION_EVENTS = new Map();
  let filtered = [];
  let rendered = 0;
  let io = null;
  let qTimer = null;
  let pTimer = null;
  let toastTimer = null;
  let refreshing = false;

  const el = {
    grid: $("#grid"),
    empty: $("#empty"),
    sentinel: $("#sentinel"),
    resultCount: $("#resultCount"),
    resultMeta: $("#resultMeta"),
    q: $("#q"),
    maxPrice: $("#maxPrice"),
    priceChips: $("#priceChips"),
    eventSeg: $("#eventSeg"),
    certSeg: $("#certSeg"),
    region: $("#region"),
    sort: $("#sort"),
    resetBtn: $("#resetBtn"),
    emptyReset: $("#emptyReset"),
    exportBtn: $("#exportBtn"),
    dataTime: $("#dataTime"),
    refreshBtn: $("#refreshBtn"),
    themeBtn: $("#themeBtn"),
    themeLabel: $("#themeLabel"),
    statItems: $("#statItems"),
    statUnder: $("#statUnder"),
    statEvents: $("#statEvents"),
    statConfirmed: $("#statConfirmed"),
    eyebrowText: $("#eyebrowText"),
    footEvents: $("#footEvents"),
    dock: $("#dock"),
    dockItems: $("#dockItems"),
    dockCount: $("#dockCount"),
    dockClear: $("#dockClear"),
    compareBtn: $("#compareBtn"),
    eventModal: $("#eventModal"),
    eventModalBody: $("#eventModalBody"),
    compareModal: $("#compareModal"),
    cmpBody: $("#cmpBody"),
    toast: $("#toast"),
  };

  init();

  function init() {
    let saved = null;
    try {
      if (localStorage.getItem(THEME_CHOICE_KEY) === "1") {
        saved = localStorage.getItem(THEME_KEY);
      } else {
        localStorage.removeItem(THEME_KEY);
      }
    } catch (e) { /* ignore */ }
    applyTheme(saved || DEFAULT_THEME, false);
    restoreURL();
    bindEvents();
    renderSkeletons();
    loadData(false);
  }

  function applyTheme(t, persist = true) {
    const next = t === "light" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, next);
        localStorage.setItem(THEME_CHOICE_KEY, "1");
      } catch (e) { /* ignore */ }
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", next === "light" ? "#f3f5ec" : "#080a08");
    if (el.themeLabel) el.themeLabel.textContent = next === "light" ? "라이트 모드" : "다크 모드";
    if (el.themeBtn) {
      const use = el.themeBtn.querySelector("use");
      if (use) use.setAttribute("href", next === "light" ? "#i-sun" : "#i-moon");
      el.themeBtn.setAttribute("aria-label", next === "light" ? "다크 테마로 전환" : "라이트 테마로 전환");
      el.themeBtn.title = next === "light" ? "다크 테마로 전환" : "라이트 테마로 전환";
    }
  }

  /* ── data ─────────────────────────────────────────────── */
  async function fetchDataset(url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const buf = await res.arrayBuffer();
    const bytes = new Uint8Array(buf);
    const gzipped = bytes.length > 2 && bytes[0] === 0x1f && bytes[1] === 0x8b;

    if (!gzipped) return JSON.parse(new TextDecoder("utf-8").decode(bytes));
    if (typeof DecompressionStream === "undefined") {
      throw new Error("This browser cannot decompress gzip");
    }
    const stream = new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"));
    return JSON.parse(await new Response(stream).text());
  }

  async function loadData(silent) {
    try {
      const prev = DATA?.generatedAt;
      const bust = silent ? `?v=${Date.now()}` : "";
      let d;
      try {
        d = await fetchDataset(DATA_GZ_URL + bust);
      } catch (gzErr) {
        console.warn("data.json.gz unavailable, falling back to data.json", gzErr);
        d = await fetchDataset(DATA_URL + bust);
      }
      DATA = d;

      BY_ID = new Map(d.items.map((it) => [it.id, it]));
      REGION_EVENTS = new Map();
      for (const ev of d.events) {
        if (!ev.regionCode) continue;
        if (!REGION_EVENTS.has(ev.regionCode)) REGION_EVENTS.set(ev.regionCode, []);
        REGION_EVENTS.get(ev.regionCode).push(ev);
      }

      state.compare = new Set([...state.compare].filter((id) => BY_ID.has(id)));

      el.statItems.textContent = nf.format(d.counts.items);
      el.statUnder.textContent = nf.format(d.counts.itemsUnder30k);
      el.statEvents.textContent = nf.format(d.counts.events);
      if (el.statConfirmed) el.statConfirmed.textContent = nf.format(d.counts.eventsConfirmed ?? 0);
      el.dataTime.innerHTML = `데이터 <b>${fmtTime(d.generatedAt)}</b> 기준`;
      el.eyebrowText.textContent = `고향사랑e음 답례품 ${nf.format(d.counts.items)}개`;
      el.footEvents.textContent = nf.format(d.counts.events);

      fillRegions();
      if (state.region && !DATA.regions.some((r) => r.code === state.region)) state.region = "";
      restoreCompare();
      syncControls();
      applyFilters(true);

      if (silent) {
        toast(prev && prev === d.generatedAt
          ? "이미 최신 데이터예요"
          : "최신 데이터로 새로 고쳤어요");
      }
    } catch (err) {
      console.error(err);
      el.grid.innerHTML = "";
      el.empty.hidden = false;
      el.resultCount.textContent = "데이터 오류";
      el.resultMeta.textContent = "data.json을 불러오지 못했어요. 웹 주소로 접속하거나 start.bat으로 실행해 주세요.";
      toast("데이터를 불러오지 못했어요");
    }
  }

  function fmtTime(iso) {
    if (!iso) return "-";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "-";
    const parts = new Intl.DateTimeFormat("ko-KR", {
      timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hour12: false,
    }).formatToParts(d);
    const get = (t) => parts.find((p) => p.type === t)?.value || "";
    return `${get("month")}.${get("day")} ${get("hour")}:${get("minute")}`;
  }

  function fillRegions() {
    const groups = new Map();
    for (const r of DATA.regions) {
      const g = r.name.split(" ")[0] || "기타";
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(r);
    }
    const frag = document.createDocumentFragment();
    const all = document.createElement("option");
    all.value = "";
    all.textContent = "전체 지역";
    frag.appendChild(all);
    for (const [g, list] of groups) {
      const og = document.createElement("optgroup");
      og.label = g;
      for (const r of list) {
        const o = document.createElement("option");
        o.value = r.code;
        o.textContent = r.name;
        og.appendChild(o);
      }
      frag.appendChild(og);
    }
    el.region.innerHTML = "";
    el.region.appendChild(frag);
  }

  /* ── filtering ────────────────────────────────────────── */
  function applyFilters(resetScroll) {
    const q = state.q.trim().toLowerCase();
    filtered = DATA.items.filter((it) => {
      if (state.max > 0 && it.price > state.max) return false;
      if (state.region && it.regionCode !== state.region) return false;
      const evs = REGION_EVENTS.get(it.regionCode);
      if (state.ev === "yes" && !evs) return false;
      if (state.ev === "no" && evs) return false;
      if (state.cert !== "all") {
        if (!evs) return false;
        const sure = (e) => certOf(e) !== "raffle" && !(e.risks || []).includes("raffle");
        if (state.cert === "confirmed" && !evs.some((e) => certOf(e) === "confirmed")) return false;
        if (state.cert === "noraffle" && !evs.some(sure)) return false;
      }
      if (q && !it.name.toLowerCase().includes(q) && !it.region.toLowerCase().includes(q)) return false;
      return true;
    });

    const byName = (a, b) => a.name.localeCompare(b.name, "ko");
    const rankByRegion = new Map();
    for (const [code, evs] of REGION_EVENTS) {
      const best = bestEvent(evs);
      rankByRegion.set(code, best ? CERT_ORDER[certOf(best)] : 9);
    }
    switch (state.sort) {
      case "price_asc": filtered.sort((a, b) => a.price - b.price || byName(a, b)); break;
      case "price_desc": filtered.sort((a, b) => b.price - a.price || byName(a, b)); break;
      case "name": filtered.sort(byName); break;
      case "region": filtered.sort((a, b) => a.region.localeCompare(b.region, "ko") || byName(a, b)); break;
      default:
        filtered.sort((a, b) => {
          const ra = rankByRegion.get(a.regionCode) ?? 9;
          const rb = rankByRegion.get(b.regionCode) ?? 9;
          if (ra !== rb) return ra - rb;
          if (a.price !== b.price) return b.price - a.price;
          if (a.id !== b.id) return b.id - a.id;
          return byName(a, b);
        });
    }

    updateHead();
    el.resetBtn.hidden = !isDirty();
    if (resetScroll) renderGrid();
  }

  function updateHead() {
    const n = filtered.length;
    el.resultCount.textContent = n ? `${nf.format(n)}개` : "0개";
    if (!n) {
      el.resultMeta.textContent = "조건을 바꿔 다시 찾아보세요.";
      return;
    }
    let sum = 0, evCount = 0, confirmedCount = 0;
    const prices = [];
    for (const it of filtered) {
      sum += it.price;
      prices.push(it.price);
      const evs = REGION_EVENTS.get(it.regionCode);
      if (evs) {
        evCount++;
        if (evs.some((e) => certOf(e) === "confirmed")) confirmedCount++;
      }
    }
    prices.sort((a, b) => a - b);
    const median = prices[Math.floor(prices.length / 2)];
    el.resultMeta.innerHTML =
      `<span>중간값 ${nf.format(median)}P</span> · <span>평균 ${nf.format(Math.round(sum / n))}P</span> · ` +
      `<span>이벤트 있는 상품 ${nf.format(evCount)}개</span> · <span>확정 혜택 상품 ${nf.format(confirmedCount)}개</span>`;
  }

  function isDirty() {
    return !!(state.q || state.max !== 30000 || state.ev !== "all" || state.cert !== "all" || state.region);
  }

  /* ── rendering ────────────────────────────────────────── */
  function renderSkeletons() {
    el.empty.hidden = true;
    el.grid.innerHTML = Array.from({ length: 8 }).map(() => `
      <article class="card skeleton">
        <div class="sk sk-img"></div>
        <div class="sk-body">
          <div class="sk sk-line w60"></div>
          <div class="sk sk-line w90"></div>
          <div class="sk sk-line w40"></div>
        </div>
      </article>`).join("");
    el.resultCount.textContent = "불러오는 중…";
    el.resultMeta.textContent = "잠시만 기다려 주세요.";
  }

  function renderGrid() {
    el.grid.innerHTML = "";
    rendered = 0;
    if (!filtered.length) {
      el.empty.hidden = false;
      return;
    }
    el.empty.hidden = true;
    renderMore();
  }

  function renderMore() {
    if (rendered >= filtered.length) return;
    const slice = filtered.slice(rendered, rendered + PAGE);
    const frag = document.createDocumentFragment();
    for (const it of slice) frag.appendChild(buildCard(it));
    el.grid.appendChild(frag);
    rendered += slice.length;
  }

  function buildCard(it) {
    const evs = REGION_EVENTS.get(it.regionCode) || [];
    const best = bestEvent(evs);
    const picked = state.compare.has(it.id);
    const card = document.createElement("article");
    card.className = "card" + (picked ? " selected" : "");
    card.dataset.id = it.id;
    card.tabIndex = 0;
    card.setAttribute("role", "link");
    card.setAttribute("aria-label", `${it.name} — 상품 상세페이지 열기`);

    const eventBadge = best
      ? `<button class="badge event cert-${certCls(certOf(best))}" type="button" data-ev-open="${esc(it.regionCode)}" title="이벤트 혜택 보기">
           <svg class="ico"><use href="#i-spark"/></svg>${CERT[certOf(best)].short}${evs.length > 1 ? ` ${evs.length}` : ""}
         </button>`
      : "<span></span>";

    card.innerHTML = `
      <div class="thumb${it.img ? "" : " noimg"}">
        ${it.img ? `<img src="${esc(it.img)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">` : ""}
        <span class="thumb-fallback"><svg><use href="#i-gift"/></svg></span>
        <div class="badges">
          ${eventBadge}
          ${it.honey ? `<span class="badge honey"><svg class="ico"><use href="#i-honey"/></svg>꿀</span>` : ""}
        </div>
      </div>
      <div class="card-body">
        <p class="region"><svg class="ico"><use href="#i-pin"/></svg>${esc(it.region)}</p>
        <h3 class="name">${esc(it.name)}</h3>
        ${best?.summary ? `<p class="ev-line" title="${esc(best.summary)}"><span class="ev-sum">${esc(best.summary)}</span></p>` : ""}
        <div class="price-row"><strong class="price">${nf.format(it.price)}<span>P</span></strong></div>
      </div>
      <div class="card-foot">
        <button class="pick${picked ? " on" : ""}" type="button" data-pick>
          <svg class="ico"><use href="#${picked ? "i-check" : "i-plus"}"/></svg>${picked ? "담김" : "비교"}
        </button>
        ${best ? `<a class="detail" href="${eventURL(best)}" target="_blank" rel="noopener" title="이벤트 상세페이지 보기">
          이벤트 상세 <svg class="ico"><use href="#i-external"/></svg>
        </a>` : ""}
      </div>`;

    const img = card.querySelector("img");
    if (img) img.addEventListener("error", () => img.closest(".thumb")?.classList.add("noimg"), { once: true });

    card.addEventListener("click", (e) => {
      if (e.target.closest("a, button")) return;
      window.open(detailURL(it.code), "_blank", "noopener,noreferrer");
    });
    card.addEventListener("keydown", (e) => {
      if (e.target !== card || (e.key !== "Enter" && e.key !== " ")) return;
      e.preventDefault();
      window.open(detailURL(it.code), "_blank", "noopener,noreferrer");
    });
    card.querySelector("[data-ev-open]")?.addEventListener("click", (e) => {
      e.stopPropagation();
      openEvents(it.regionCode);
    });
    card.querySelector("[data-pick]").addEventListener("click", () => toggleCompare(it.id));

    return card;
  }

  /* ── compare ──────────────────────────────────────────── */
  function toggleCompare(id) {
    if (state.compare.has(id)) {
      state.compare.delete(id);
    } else {
      if (state.compare.size >= 4) return toast("비교는 최대 4개까지 담을 수 있어요");
      state.compare.add(id);
      toast("비교 목록에 담았어요");
    }
    const card = el.grid.querySelector(`.card[data-id="${id}"]`);
    if (card) {
      const on = state.compare.has(id);
      card.classList.toggle("selected", on);
      const btn = card.querySelector("[data-pick]");
      btn.classList.toggle("on", on);
      btn.innerHTML = `<svg class="ico"><use href="#${on ? "i-check" : "i-plus"}"/></svg>${on ? "담김" : "비교"}`;
    }
    saveCompare();
    renderDock();
  }

  function renderDock() {
    const list = [...state.compare].map((id) => BY_ID.get(id)).filter(Boolean);
    el.dock.classList.toggle("show", list.length > 0);
    el.dock.setAttribute("aria-hidden", String(!list.length));
    el.dockCount.textContent = list.length;

    el.dockItems.innerHTML = list.map((it) => `
      <div class="dock-item">
        ${it.img
          ? `<img class="dock-thumb" src="${esc(it.img)}" alt="" referrerpolicy="no-referrer">`
          : `<span class="dock-thumb ph"><svg><use href="#i-gift"/></svg></span>`}
        <span class="dock-name">${esc(it.name)}</span>
        <button class="dock-x" type="button" data-remove="${it.id}" aria-label="비교에서 빼기">
          <svg><use href="#i-x"/></svg>
        </button>
      </div>`).join("");

    el.dockItems.querySelectorAll("img").forEach((img) =>
      img.addEventListener("error", () => { img.style.visibility = "hidden"; }, { once: true }));
    el.dockItems.querySelectorAll("[data-remove]").forEach((btn) =>
      btn.addEventListener("click", () => toggleCompare(Number(btn.dataset.remove))));
  }

  function openCompare() {
    const list = [...state.compare].map((id) => BY_ID.get(id)).filter(Boolean);
    if (list.length < 2) return toast("2개 이상 담아야 비교할 수 있어요");

    if (window.matchMedia("(max-width: 700px)").matches) {
      renderCompareCards(list);
      return;
    }

    const grid = document.createElement("div");
    grid.className = "cmp-grid";
    grid.style.setProperty("--n", list.length);

    const add = (cls, html) => {
      const cell = document.createElement("div");
      cell.className = "cmp-cell " + cls;
      cell.innerHTML = html;
      grid.appendChild(cell);
    };

    add("cmp-label", "");
    for (const it of list) {
      add("cmp-head-cell", `
        ${it.img ? `<img class="cmp-thumb" src="${esc(it.img)}" alt="" referrerpolicy="no-referrer">` : `<div class="cmp-thumb"></div>`}
        <p class="cmp-name">${esc(it.name)}</p>`);
    }

    add("cmp-label", "지역");
    for (const it of list) add("", esc(it.region));

    add("cmp-label", "포인트");
    for (const it of list) add("", `<span class="cmp-price">${nf.format(it.price)}<span>P</span></span>`);

    add("cmp-label", "혜택");
    for (const it of list) {
      const evs = REGION_EVENTS.get(it.regionCode) || [];
      const best = bestEvent(evs);
      const { methods, conditions } = eventFacts(best);
      if (!evs.length) { add("", `<p class="cmp-none">진행중 이벤트가 없습니다.</p>`); continue; }
      add("", `<div class="cmp-bene">
        <div class="cmp-bene-certs">${evs.map((ev) =>
          `<span class="badge cert ${certCls(certOf(ev))}">${CERT[certOf(ev)].short}</span>`).join("")}</div>
        ${best?.summary ? `<p class="cmp-summary">${esc(best.summary)}</p>` : `<p class="cmp-none">혜택 정보 없음</p>`}
        <div class="cmp-facts">
          <span><b>방식</b>${esc(methods.join(" · ") || "확인 필요")}</span>
          ${best?.delivery ? `<span><b>지급</b>${esc(best.delivery)}</span>` : ""}
          ${conditions.length ? `<span><b>조건</b>${esc(conditions.join(" · "))}</span>` : ""}
        </div>
        ${best ? `<a class="cmp-link cmp-ev-link" href="${eventURL(best)}" target="_blank" rel="noopener">
          이벤트 상세페이지 <svg class="ico"><use href="#i-external"/></svg></a>` : ""}
        ${evs.map((ev) => `
          <details class="cmp-raw">
            <summary><strong>${esc(ev.name)}</strong><em>${esc(ev.start)} ~ ${esc(ev.end)}</em></summary>
            <p>${esc(ev.body || "본문이 이미지로만 제공됩니다. 상세페이지에서 확인해 주세요.")}</p>
          </details>`).join("")}
      </div>`);
    }

    add("cmp-label", "상세");
    for (const it of list) {
      add("", `<a class="cmp-link" href="${detailURL(it.code)}" target="_blank" rel="noopener">
        상세페이지 <svg class="ico"><use href="#i-external"/></svg></a>`);
    }

    el.cmpBody.innerHTML = "";
    el.cmpBody.appendChild(grid);
    el.cmpBody.querySelectorAll("img").forEach((img) =>
      img.addEventListener("error", () => { img.style.visibility = "hidden"; }, { once: true }));
    openModal(el.compareModal);
  }

  function renderCompareCards(list) {
    el.cmpBody.innerHTML = `<div class="cmp-cards">${list.map((it, idx) => {
      const evs = REGION_EVENTS.get(it.regionCode) || [];
      const best = bestEvent(evs);
      const { methods, conditions } = eventFacts(best);
      return `
        <article class="cmp-card">
          <div class="cmp-card-head">
            ${it.img
              ? `<img src="${esc(it.img)}" alt="" referrerpolicy="no-referrer">`
              : `<div class="cmp-card-thumb ph"><svg><use href="#i-gift"/></svg></div>`}
            <div class="cmp-card-title">
              <span class="cmp-rank">${idx + 1}</span>
              <p class="cmp-name">${esc(it.name)}</p>
              <p class="cmp-region">${esc(it.region)}</p>
            </div>
          </div>
          <div class="cmp-card-rows">
            <div>
              <span>포인트</span>
              <strong class="cmp-price">${nf.format(it.price)}<span>P</span></strong>
            </div>
            <div>
              <span>진행중 이벤트</span>
              <strong>${evs.length ? `${evs.length}건` : `<span class="cmp-none">없음</span>`}</strong>
            </div>
          </div>
          <div class="cmp-card-evs">
            ${best ? `
              <div class="cmp-card-cert">${evs.map((ev) =>
                `<span class="badge cert ${certCls(certOf(ev))}">${CERT[certOf(ev)].short}</span>`).join("")}</div>
              <p class="cmp-summary">${esc(best.summary || "혜택 정보 없음")}</p>
              <div class="cmp-facts">
                <span><b>방식</b>${esc(methods.join(" · ") || "확인 필요")}</span>
                ${best.delivery ? `<span><b>지급</b>${esc(best.delivery)}</span>` : ""}
                ${conditions.length ? `<span><b>조건</b>${esc(conditions.join(" · "))}</span>` : ""}
              </div>
              <details class="cmp-raw">
                <summary>이벤트 원문 ${evs.length}건</summary>
                ${evs.map((ev) => `
                  <div class="cmp-ev">
                    <strong>${esc(ev.name)}</strong>
                    <em>${esc(ev.start)} ~ ${esc(ev.end)}</em>
                    <p>${esc(ev.body || "본문이 이미지로만 제공됩니다. 상세페이지에서 확인해 주세요.")}</p>
                  </div>`).join("")}
              </details>`
              : `<p class="cmp-none">진행중 이벤트가 없습니다.</p>`}
          </div>
          <div class="cmp-card-links">
            <a class="cmp-link" href="${detailURL(it.code)}" target="_blank" rel="noopener">
              상품 상세 <svg class="ico"><use href="#i-external"/></svg>
            </a>
            ${best ? `<a class="cmp-link" href="${eventURL(best)}" target="_blank" rel="noopener">
              이벤트 상세 <svg class="ico"><use href="#i-external"/></svg>
            </a>` : ""}
          </div>
        </article>`;
    }).join("")}</div>`;

    el.cmpBody.querySelectorAll("img").forEach((img) =>
      img.addEventListener("error", () => { img.style.visibility = "hidden"; }, { once: true }));
    openModal(el.compareModal);
  }

  function saveCompare() {
    try { localStorage.setItem(CKEY, JSON.stringify([...state.compare])); } catch (e) { /* ignore */ }
  }

  function restoreCompare() {
    try {
      const arr = JSON.parse(localStorage.getItem(CKEY) || "[]");
      if (Array.isArray(arr)) {
        state.compare = new Set(arr.filter((id) => BY_ID.has(id)).slice(0, 4));
      }
    } catch (e) { /* ignore */ }
    renderDock();
  }

  /* ── events modal ─────────────────────────────────────── */
  function openEvents(regionCode) {
    const evs = REGION_EVENTS.get(regionCode) || [];
    if (!evs.length) return;
    el.eventModalBody.innerHTML = `
      <p class="ev-modal-note">지역 단위 이벤트입니다. 이 상품이 혜택 대상인지 상세페이지에서 확인하세요.</p>
      ${evs.map((ev) => {
        const k = certOf(ev);
        const benefits = Array.isArray(ev.benefits) ? ev.benefits : [];
        const { methods, conditions } = eventFacts(ev);
        const body = ev.body || "본문이 이미지로만 제공됩니다. 상세페이지에서 확인해 주세요.";
        return `
        <div class="ev">
          <div class="ev-top">
            <span class="badge cert ${CERT[k].cls}">${CERT[k].full}</span>
            ${ev.needsReview ? `<span class="badge warn">원문 확인 권장</span>` : ""}
          </div>
          <h3>${esc(ev.name)}</h3>
          <p class="ev-meta">
            <span><svg class="ico"><use href="#i-pin"/></svg>${esc(ev.host || ev.region)}</span>
            <span><svg class="ico"><use href="#i-calendar"/></svg>${esc(ev.start)} ~ ${esc(ev.end)}</span>
          </p>
          <div class="ev-benefit">
            <p class="ev-label">받을 수 있는 혜택</p>
            <p class="ev-summary">${esc(ev.summary || "혜택 내용 확인 필요")}</p>
            <div class="ev-facts">
              <span><b>방식</b>${esc(methods.join(" · ") || "확인 필요")}</span>
              ${ev.delivery ? `<span><b>지급</b>${esc(ev.delivery)}</span>` : ""}
              ${conditions.length ? `<span><b>조건</b>${esc(conditions.join(" · "))}</span>` : ""}
            </div>
          </div>
          ${benefits.length ? `<ul class="ev-list">${benefits.map((b) => `
            <li>
              <span class="mini cert ${certCls(b.type)}">${esc(b.method || "확인 필요")}</span>
              <span class="ev-list-title">${esc(b.title)}</span>
              ${b.condition ? `<em>${esc(b.condition)}</em>` : ""}
            </li>`).join("")}</ul>` : ""}
          <details class="ev-raw">
            <summary>이벤트 원문 보기</summary>
            <div class="ev-body">${esc(body)}</div>
          </details>
          <a class="ev-link" href="${eventURL(ev)}" target="_blank" rel="noopener">
            이벤트 상세페이지 <svg class="ico"><use href="#i-external"/></svg>
          </a>
        </div>`;
      }).join("")}`;
    openModal(el.eventModal);
  }

  function openModal(modal) {
    el.toast.classList.remove("show");
    modal.hidden = false;
    document.body.classList.add("modal-open");
  }

  function closeModal(modal) {
    modal.hidden = true;
    if (!document.querySelector(".modal:not([hidden])")) document.body.classList.remove("modal-open");
  }

  /* ── controls ─────────────────────────────────────────── */
  function bindEvents() {
    el.q.addEventListener("input", () => {
      clearTimeout(qTimer);
      qTimer = setTimeout(() => {
        state.q = el.q.value;
        applyFilters(true);
        syncURL();
      }, 160);
    });

    el.priceChips.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-max]");
      if (!btn) return;
      state.max = Number(btn.dataset.max);
      syncPriceUI();
      applyFilters(true);
      syncURL();
    });

    el.maxPrice.addEventListener("input", () => {
      clearTimeout(pTimer);
      pTimer = setTimeout(() => {
        const v = parseInt(String(el.maxPrice.value).replace(/[^\d]/g, ""), 10);
        state.max = Number.isFinite(v) && v > 0 ? v : 0;
        syncPriceUI(false);
        applyFilters(true);
        syncURL();
      }, 260);
    });

    el.eventSeg.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-ev]");
      if (!btn) return;
      state.ev = btn.dataset.ev;
      el.eventSeg.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
      applyFilters(true);
      syncURL();
    });

    el.certSeg?.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-cert]");
      if (!btn) return;
      state.cert = btn.dataset.cert;
      el.certSeg.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
      applyFilters(true);
      syncURL();
    });

    el.region.addEventListener("change", () => {
      state.region = el.region.value;
      applyFilters(true);
      syncURL();
    });

    el.sort.addEventListener("change", () => {
      state.sort = el.sort.value;
      applyFilters(true);
      syncURL();
    });

    el.resetBtn.addEventListener("click", resetFilters);
    el.emptyReset.addEventListener("click", resetFilters);

    el.exportBtn.addEventListener("click", exportCSV);

    el.refreshBtn.addEventListener("click", refreshData);
    el.themeBtn?.addEventListener("click", () => {
      const cur = document.documentElement.dataset.theme === "light" ? "light" : "dark";
      applyTheme(cur === "light" ? "dark" : "light");
    });

    el.compareBtn.addEventListener("click", openCompare);
    el.dockClear.addEventListener("click", () => {
      state.compare.clear();
      saveCompare();
      renderDock();
      el.grid.querySelectorAll(".card.selected").forEach((card) => {
        card.classList.remove("selected");
        const btn = card.querySelector("[data-pick]");
        btn.classList.remove("on");
        btn.innerHTML = `<svg class="ico"><use href="#i-plus"/></svg>비교`;
      });
    });

    document.querySelectorAll(".modal").forEach((modal) => {
      modal.addEventListener("click", (e) => {
        if (e.target.closest("[data-close]")) closeModal(modal);
      });
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        document.querySelectorAll(".modal:not([hidden])").forEach(closeModal);
        return;
      }
      const tag = (e.target.tagName || "").toLowerCase();
      const typing = tag === "input" || tag === "select" || tag === "textarea";
      if (e.key === "/" && !typing) {
        e.preventDefault();
        el.q.focus();
      }
    });

    io = new IntersectionObserver((entries) => {
      if (entries.some((x) => x.isIntersecting)) renderMore();
    }, { rootMargin: "900px 0px" });
    io.observe(el.sentinel);
  }

  function syncControls() {
    el.q.value = state.q;
    el.region.value = state.region;
    el.sort.value = state.sort;
    el.eventSeg.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.ev === state.ev));
    el.certSeg?.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.cert === state.cert));
    syncPriceUI();
  }

  function syncPriceUI(syncInput = true) {
    if (syncInput) el.maxPrice.value = state.max > 0 ? state.max : "";
    el.priceChips.querySelectorAll("button").forEach((b) =>
      b.classList.toggle("active", Number(b.dataset.max) === state.max));
  }

  function resetFilters() {
    state.q = "";
    state.max = 30000;
    state.ev = "all";
    state.cert = "all";
    state.region = "";
    state.sort = "recommend";
    syncControls();
    applyFilters(true);
    syncURL();
  }

  /* ── CSV ──────────────────────────────────────────────── */
  function exportCSV() {
    if (!filtered.length) return toast("저장할 항목이 없어요");
    const head = [
      "연번", "지역", "상품명", "포인트", "진행중이벤트",
      "혜택확정도", "혜택요약", "받는방법", "지급방식", "조건",
      "이벤트명", "이벤트기간", "상세페이지",
    ];
    const rows = [head];
    filtered.forEach((it, i) => {
      const evs = REGION_EVENTS.get(it.regionCode) || [];
      const best = bestEvent(evs);
      const { methods, conditions } = eventFacts(best);
      rows.push([
        i + 1, it.region, it.name, it.price, evs.length ? "Y" : "N",
        best ? CERT[certOf(best)].full : "",
        best?.summary || "",
        methods.join(" · "),
        best?.delivery || "",
        conditions.join(" · "),
        evs.map((e) => e.name).join(" / "),
        evs.map((e) => `${e.start}~${e.end}`).join(" / "),
        detailURL(it.code),
      ]);
    });
    const csv = rows.map((r) => r.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\r\n");
    const blob = new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `답례품_조건검색_${new Date().toISOString().slice(0, 10).replace(/-/g, "")}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
    toast(`${nf.format(filtered.length)}건을 CSV로 저장했어요`);
  }

  /* ── refresh ──────────────────────────────────────────── */
  async function refreshData() {
    if (refreshing) return;
    refreshing = true;
    el.refreshBtn.disabled = true;
    el.refreshBtn.querySelector("span").textContent = "확인 중";

    const finish = () => {
      refreshing = false;
      el.refreshBtn.disabled = false;
      el.refreshBtn.querySelector("span").textContent = "새로고침";
    };

    try {
      await loadData(true);
    } catch (e) {
      toast("데이터를 다시 불러오지 못했어요");
    } finally {
      finish();
    }
  }

  /* ── URL state ────────────────────────────────────────── */
  function restoreURL() {
    const p = new URLSearchParams(location.search);
    if (p.has("q")) state.q = p.get("q") || "";
    if (p.has("max")) {
      const v = parseInt(p.get("max"), 10);
      state.max = Number.isFinite(v) && v >= 0 ? v : 30000;
    }
    if (["all", "yes", "no"].includes(p.get("ev"))) state.ev = p.get("ev");
    if (["all", "noraffle", "confirmed"].includes(p.get("cert"))) state.cert = p.get("cert");
    if (p.has("region")) state.region = p.get("region") || "";
    const sorts = ["recommend", "price_asc", "price_desc", "name", "region"];
    if (sorts.includes(p.get("sort"))) state.sort = p.get("sort");
  }

  function syncURL() {
    const p = new URLSearchParams();
    if (state.q) p.set("q", state.q);
    if (state.max !== 30000) p.set("max", String(state.max));
    if (state.ev !== "all") p.set("ev", state.ev);
    if (state.cert !== "all") p.set("cert", state.cert);
    if (state.region) p.set("region", state.region);
    if (state.sort !== "recommend") p.set("sort", state.sort);
    const qs = p.toString();
    history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
  }

  /* ── toast ────────────────────────────────────────────── */
  function toast(msg) {
    el.toast.textContent = msg;
    el.toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.toast.classList.remove("show"), 2300);
  }
})();
