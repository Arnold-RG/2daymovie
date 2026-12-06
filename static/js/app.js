/* 2DayMovie: a movies-only streaming guide.
   One data file (data/movies.json), no framework. Everything the page shows is built with
   textContent / DOM calls (no innerHTML), and every player is a sandboxed youtube-nocookie embed. */
(() => {
  "use strict";

  const NOCOOKIE = "https://www.youtube-nocookie.com";
  const ROW_LIMIT = 30;       // cards per shelf before "See all"
  const PAGE_SIZE = 48;       // grid page
  const LIST_KEY = "tdm.mylist.v1";
  const WATCH_KEY = "tdm.watch.v2";
  const WATCH_MAX = 40;
  const ID_RE = /^[A-Za-z0-9_-]{11}$/;
  const CATCH_ALL = "More Movies";
  const BASE_TITLE = document.title;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  const $ = (sel, root = document) => root.querySelector(sel);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const SVG_NS = "http://www.w3.org/2000/svg";
  const icon = (path, cls) => {
    const s = document.createElementNS(SVG_NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    if (cls) s.setAttribute("class", cls);
    const p = document.createElementNS(SVG_NS, "path");
    p.setAttribute("d", path);
    s.appendChild(p);
    return s;
  };
  const ICONS = {
    play: "M8 5v14l11-7z",
    plus: "M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6z",
    check: "M9 16.2 4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4z",
    info: "M11 7h2v2h-2zm0 4h2v6h-2zm1-9a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 18a8 8 0 1 1 0-16 8 8 0 0 1 0 16z",
    heart: "M12 21.4 10.6 20C5.4 15.4 2 12.3 2 8.5A5.4 5.4 0 0 1 7.5 3c1.7 0 3.4.8 4.5 2.1A6 6 0 0 1 16.5 3 5.4 5.4 0 0 1 22 8.5c0 3.8-3.4 6.9-8.6 11.5z",
    prev: "M15.4 5.4 14 4l-8 8 8 8 1.4-1.4L8.8 12z",
    next: "M8.6 5.4 10 4l8 8-8 8-1.4-1.4 6.6-6.6z",
    close: "m6.4 5 5.6 5.6L17.6 5 19 6.4 13.4 12l5.6 5.6-1.4 1.4-5.6-5.6L6.4 19 5 17.6l5.6-5.6L5 6.4z",
    pause: "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
    share: "M18 16.1c-.8 0-1.5.3-2 .8l-7.1-4.2c.1-.2.1-.5.1-.7s0-.5-.1-.7L16 7.2c.5.5 1.2.8 2 .8a3 3 0 1 0-3-3c0 .2 0 .5.1.7L8 9.8A3 3 0 1 0 6 15c.8 0 1.5-.3 2-.8l7.1 4.2c-.1.2-.1.4-.1.6a2.9 2.9 0 1 0 3-2.9z",
  };

  /* ---------------- formatting ---------------- */
  const fmtDuration = (s) => {
    const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
    if (h) return `${h}h ${String(m).padStart(2, "0")}m`;
    return `${Math.max(1, m)} min`;
  };
  const norm = (s) => String(s).normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const slug = (s) => norm(s).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const plural = (n, one, many) => `${n.toLocaleString("en-GB")} ${n === 1 ? one : many}`;
  const thumb = (id, q = "mqdefault") => `https://i.ytimg.com/vi/${id}/${q}.jpg`;

  /* ---------------- storage (this browser only) ---------------- */
  const store = {
    get(key, fallback) {
      try { const v = JSON.parse(localStorage.getItem(key)); return v == null ? fallback : v; } catch (_) { return fallback; }
    },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* private mode / full */ } },
  };
  const myList = {
    ids() { const v = store.get(LIST_KEY, []); return Array.isArray(v) ? v.filter((id) => byId.has(id)) : []; },
    has(id) { return this.ids().includes(id); },
    toggle(id) {
      if (!byId.has(id)) return false;
      let ids = this.ids();
      const on = !ids.includes(id);
      ids = on ? [id, ...ids].slice(0, 200) : ids.filter((x) => x !== id);
      store.set(LIST_KEY, ids);
      document.querySelectorAll(`[data-fav="${CSS.escape(id)}"]`).forEach((b) => syncFav(b, on));
      refreshShelves();
      return on;
    },
  };
  // { [id]: { t: seconds watched, d: length, at: epoch ms } }
  const history_ = {
    all() { const v = store.get(WATCH_KEY, {}); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; },
    entries() {
      return Object.entries(this.all()).filter(([id]) => byId.has(id)).sort((a, b) => (b[1].at || 0) - (a[1].at || 0));
    },
    touch(id, t, d) {
      const all = this.all();
      const prev = all[id] || {};
      all[id] = { t: t != null ? Math.max(0, Math.floor(t)) : prev.t || 0, d: d || prev.d || 0, at: Date.now() };
      const keep = Object.entries(all).sort((a, b) => b[1].at - a[1].at).slice(0, WATCH_MAX);
      store.set(WATCH_KEY, Object.fromEntries(keep));
    },
    remove(id) { const all = this.all(); delete all[id]; store.set(WATCH_KEY, all); },
    get(id) { return this.all()[id] || null; },
  };

  /* ---------------- data ---------------- */
  let DB = { items: [], shows: {}, featured: [], generated: "" };
  const byId = new Map();
  let movies = [];          // kind !== "episode"
  let episodes = [];
  let genreList = [];       // [{ name, count }] by size
  let originList = [];

  const sortNewest = (a, b) => (b.added || "").localeCompare(a.added || "") || a.title.localeCompare(b.title);
  const inGenre = (v, g) => v.genres.includes(g);

  async function loadData() {
    const base = document.documentElement.dataset.base || "";
    const r = await fetch(base + "data/movies.json");
    if (!r.ok) throw new Error("catalog");
    DB = await r.json();
    for (const v of DB.items) {
      if (!ID_RE.test(v.id)) continue;
      byId.set(v.id, v);
    }
    const all = [...byId.values()];
    movies = all.filter((v) => v.kind !== "episode");
    episodes = all.filter((v) => v.kind === "episode");
    const gc = new Map();
    for (const v of movies) for (const g of v.genres) gc.set(g, (gc.get(g) || 0) + 1);
    genreList = [...gc].map(([name, count]) => ({ name, count }))
      .sort((a, b) => (a.name === CATCH_ALL) - (b.name === CATCH_ALL) || b.count - a.count || a.name.localeCompare(b.name));
    const oc = new Map();
    for (const v of movies) oc.set(v.origin, (oc.get(v.origin) || 0) + 1);
    originList = [...oc].map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count);
  }

  /* ---------------- cards ---------------- */
  function metaLine(v) {
    if (v.kind === "episode") return [v.show, v.language].filter(Boolean).join(" · ");
    return [v.origin, v.genre !== CATCH_ALL ? v.genre : "", v.year].filter(Boolean).join(" · ");
  }
  function card(v, opts = {}) {
    const b = el("button", "card");
    b.type = "button";
    b.dataset.id = v.id;
    b.appendChild(el("span", "sr", "Open "));
    const th = el("div", "card__thumb");
    const img = el("img");
    img.loading = "lazy";
    img.decoding = "async";
    img.width = 320; img.height = 180;
    img.alt = "";
    img.src = thumb(v.id, "mqdefault");
    img.srcset = `${thumb(v.id, "mqdefault")} 320w, ${thumb(v.id, "hqdefault")} 480w`;
    img.sizes = "(max-width: 600px) 46vw, (max-width: 1100px) 28vw, 280px";
    img.addEventListener("error", () => { img.classList.add("is-broken"); }, { once: true });
    th.appendChild(img);
    th.appendChild(icon(ICONS.play, "card__play"));
    th.appendChild(el("span", "card__badge", fmtDuration(v.duration)));
    const w = history_.get(v.id);
    if (opts.progress && w && w.d > 0 && w.t > 0) {
      const bar = el("span", "card__progress");
      const fill = el("span");
      fill.style.width = `${Math.min(100, Math.round((w.t / w.d) * 100))}%`;
      bar.appendChild(fill);
      th.appendChild(bar);
    }
    b.appendChild(th);
    b.appendChild(el("span", "card__title", v.title));
    b.appendChild(el("span", "card__meta", metaLine(v)));
    return b;
  }
  function syncFav(btn, on) {
    const v = byId.get(btn.dataset.fav);
    btn.setAttribute("aria-pressed", String(on));
    btn.setAttribute("aria-label", `${on ? "Remove" : "Add"} ${v ? v.title : "this movie"} ${on ? "from" : "to"} My List`);
  }
  function tile(v, opts = {}) {
    const w = el("div", "tile");
    w.appendChild(card(v, opts));
    const h = el("button", "heart");
    h.type = "button";
    h.dataset.fav = v.id;
    h.appendChild(icon(ICONS.heart));
    syncFav(h, myList.has(v.id));
    w.appendChild(h);
    if (opts.removable) {
      const x = el("button", "tile__x");
      x.type = "button";
      x.dataset.forget = v.id;
      x.setAttribute("aria-label", `Remove ${v.title} from Continue watching`);
      x.appendChild(icon(ICONS.close));
      w.appendChild(x);
    }
    return w;
  }

  /* ---------------- shelves ---------------- */
  let shelfSeq = 0;
  const lazyFill = new WeakMap();
  const io = "IntersectionObserver" in window ? new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      io.unobserve(en.target);
      const f = lazyFill.get(en.target);
      if (f) f();
    }
  }, { rootMargin: "700px 0px" }) : null;
  let liveShelves = [];     // shelves that depend on My List / Continue watching

  function shelf(title, items, opts = {}) {
    const wrap = el("section", "shelf");
    if (opts.id) wrap.id = opts.id;
    const hid = `sh${++shelfSeq}`;
    wrap.setAttribute("aria-labelledby", hid);
    const head = el("div", "shelf__head");
    const h = el("h2", "shelf__title", title);
    h.id = hid;
    head.appendChild(h);
    if (opts.href && items.length > ROW_LIMIT) {
      const a = el("a", "shelf__more", `See all ${items.length}`);
      a.href = opts.href;
      head.appendChild(a);
    } else {
      head.appendChild(el("span", "shelf__count", plural(items.length, opts.unit || "movie", (opts.unit || "movie") + "s")));
    }
    wrap.appendChild(head);
    const body = el("div", "shelf__body");
    const sc = el("div", "shelf__scroller");
    sc.setAttribute("role", "group");
    sc.setAttribute("aria-label", title);
    const fill = () => {
      if (sc.dataset.filled) return;
      sc.dataset.filled = "1";
      const frag = document.createDocumentFragment();
      for (const v of items.slice(0, ROW_LIMIT)) frag.appendChild(tile(v, opts));
      sc.appendChild(frag);
      requestAnimationFrame(sync);
    };
    const prev = el("button", "shelf__btn shelf__btn--prev");
    prev.type = "button";
    prev.setAttribute("aria-label", `Scroll ${title} left`);
    prev.appendChild(icon(ICONS.prev));
    const next = el("button", "shelf__btn shelf__btn--next");
    next.type = "button";
    next.setAttribute("aria-label", `Scroll ${title} right`);
    next.appendChild(icon(ICONS.next));
    const step = () => sc.clientWidth * 0.85;
    const behavior = () => (reduceMotion.matches ? "auto" : "smooth");
    prev.addEventListener("click", () => sc.scrollBy({ left: -step(), behavior: behavior() }));
    next.addEventListener("click", () => sc.scrollBy({ left: step(), behavior: behavior() }));
    function sync() {
      prev.disabled = sc.scrollLeft < 8;
      next.disabled = sc.scrollLeft + sc.clientWidth >= sc.scrollWidth - 8;
    }
    sc.addEventListener("scroll", sync, { passive: true });
    if (shelfSeq <= 3 || !io) fill();
    else { lazyFill.set(sc, fill); io.observe(sc); }
    body.append(prev, sc, next);
    wrap.appendChild(body);
    return wrap;
  }
  function refreshShelves() {
    for (const s of liveShelves) s();
  }

  /* ---------------- hero ---------------- */
  const hero = { items: [], i: 0, timer: 0, paused: false, hover: false };
  function heroLabelFor(v) {
    return [v.origin, v.genre !== CATCH_ALL ? v.genre : "", v.year, fmtDuration(v.duration)].filter(Boolean).join(" · ");
  }
  function initHero() {
    const root = $("#hero");
    if (!root || !$("#heroDots")) return;
    const featured = (DB.featured || []).map((id) => byId.get(id)).filter(Boolean);
    hero.items = featured.length ? featured : movies.slice(0, 5);
    const first = root.dataset.id;
    const at = hero.items.findIndex((v) => v.id === first);
    hero.i = at >= 0 ? at : 0;
    const dots = $("#heroDots");
    dots.textContent = "";
    hero.items.forEach((v, i) => {
      const d = el("button", "hero__dot");
      d.type = "button";
      d.setAttribute("aria-label", `Show ${v.title}`);
      d.addEventListener("click", () => { showSlide(i); });
      dots.appendChild(d);
    });
    $("#heroPause").addEventListener("click", (e) => {
      hero.paused = !hero.paused;
      e.currentTarget.setAttribute("aria-pressed", String(hero.paused));
      e.currentTarget.setAttribute("aria-label", hero.paused ? "Resume slideshow" : "Pause slideshow");
      $("#heroPauseIcon").setAttribute("d", hero.paused ? ICONS.play : ICONS.pause);
      schedule();
    });
    root.addEventListener("pointerenter", () => { hero.hover = true; schedule(); });
    root.addEventListener("pointerleave", () => { hero.hover = false; schedule(); });
    root.addEventListener("focusin", () => { hero.hover = true; schedule(); });
    root.addEventListener("focusout", () => { hero.hover = false; schedule(); });
    document.addEventListener("visibilitychange", schedule);
    $("#heroPlay").addEventListener("click", () => openDetail(hero.items[hero.i].id, { play: true }));
    $("#heroInfo").addEventListener("click", () => openDetail(hero.items[hero.i].id));
    let x0 = null;
    root.addEventListener("touchstart", (e) => { x0 = e.touches[0].clientX; }, { passive: true });
    root.addEventListener("touchend", (e) => {
      if (x0 == null) return;
      const dx = e.changedTouches[0].clientX - x0;
      x0 = null;
      if (Math.abs(dx) > 50) showSlide(hero.i + (dx < 0 ? 1 : -1));
    }, { passive: true });
    syncDots();
    schedule();
  }
  function showSlide(i) {
    const n = hero.items.length;
    hero.i = (i + n) % n;
    const v = hero.items[hero.i];
    const img = $("#heroImg");
    const swap = () => {
      img.src = thumb(v.id, "hq720");
      img.alt = "";
      $("#heroTitle").textContent = v.title;
      $("#heroMeta").textContent = heroLabelFor(v);
      $("#heroDesc").textContent = v.description || "";
      $("#hero").dataset.id = v.id;
      $("#heroBadge").textContent = v.added && v.added >= recentCutoff() ? "New on 2DayMovie" : "Featured";
      syncDots();
      img.classList.remove("is-out");
    };
    img.addEventListener("error", () => { img.src = thumb(v.id, "mqdefault"); }, { once: true });
    if (reduceMotion.matches) { swap(); } else {
      img.classList.add("is-out");
      setTimeout(swap, 220);
    }
    schedule();
  }
  const recentCutoff = () => new Date(Date.now() - 45 * 864e5).toISOString().slice(0, 10);
  function syncDots() {
    document.querySelectorAll("#heroDots .hero__dot").forEach((d, i) => d.setAttribute("aria-current", String(i === hero.i)));
  }
  function schedule() {
    clearTimeout(hero.timer);
    if (hero.paused || hero.hover || reduceMotion.matches || document.hidden || hero.items.length < 2) return;
    if (document.body.classList.contains("modal-open")) return;
    hero.timer = setTimeout(() => showSlide(hero.i + 1), 8000);
  }

  /* ---------------- routing ---------------- */
  // #/ home · #/genre/Comedy · #/origin/Nollywood · #/novelas · #/search/text · #/list · #/all
  const view = () => $("#view");
  let route = { name: "home" };
  let live = null;

  function parseHash(h) {
    const parts = h.replace(/^#\/?/, "").split("/").map((s) => { try { return decodeURIComponent(s); } catch (_) { return s; } });
    const [name, ...rest] = parts;
    switch (name) {
      case "genre": return { name: "genre", value: rest[0] || "" };
      case "origin": return { name: "origin", value: rest[0] || "" };
      case "novelas": return { name: "novelas" };
      case "search": return { name: "search", value: rest.join("/") };
      case "list": return { name: "list" };
      case "all": return { name: "all" };
      default: return { name: "home" };
    }
  }
  const hrefFor = (r) => {
    switch (r.name) {
      case "genre": return `#/genre/${encodeURIComponent(r.value)}`;
      case "origin": return `#/origin/${encodeURIComponent(r.value)}`;
      case "novelas": return "#/novelas";
      case "search": return `#/search/${encodeURIComponent(r.value || "")}`;
      case "list": return "#/list";
      case "all": return "#/all";
      default: return "#/";
    }
  };
  function go(r, replace) {
    const h = hrefFor(r);
    if (location.hash === h || (h === "#/" && !location.hash)) { render(); return; }
    if (replace) history.replaceState(history.state, "", h); else location.hash = h;
    if (replace) render();
  }
  window.addEventListener("hashchange", render);

  function announce(msg) { const n = $("#live"); if (n) n.textContent = msg; }

  function render() {
    route = parseHash(location.hash);
    if (!location.hash && document.documentElement.dataset.view) {
      route = parseHash("#/" + document.documentElement.dataset.view);
    }
    document.body.classList.toggle("is-home", route.name === "home");
    const root = view();
    root.textContent = "";
    liveShelves = [];
    shelfSeq = 0;
    live = null;
    document.title = BASE_TITLE;
    const fn = { home: renderHome, genre: renderGenre, origin: renderOrigin, novelas: renderNovelas,
      search: renderSearch, list: renderList, all: renderAll }[route.name] || renderHome;
    fn(root);
    syncChips();
    syncNavActive();
    if (route.name !== "home") window.scrollTo({ top: 0 });
    $("#hero").hidden = route.name !== "home";
    if (route.name === "home") schedule(); else clearTimeout(hero.timer);
  }

  /* ---------------- views ---------------- */
  function liveShelf(root, build) {
    // Re-builds one shelf in place when My List or Continue watching changes.
    const slot = el("div", "slot");
    root.appendChild(slot);
    const paint = () => {
      const keep = shelfSeq;
      slot.textContent = "";
      const s = build();
      if (s) slot.appendChild(s);
      shelfSeq = Math.max(keep, shelfSeq);
    };
    paint();
    liveShelves.push(paint);
  }

  function renderHome(root) {
    liveShelf(root, () => {
      const ids = history_.entries().slice(0, ROW_LIMIT).map(([id]) => byId.get(id));
      return ids.length ? shelf("Continue watching", ids, { progress: true, removable: true, unit: "title" }) : null;
    });
    liveShelf(root, () => {
      const items = myList.ids().map((id) => byId.get(id));
      return items.length ? shelf("My List", items, { href: "#/list" }) : null;
    });
    const recent = movies.filter((v) => v.added).sort(sortNewest);
    if (recent.length) root.appendChild(shelf("Recently added", recent, { href: "#/all" }));
    for (const g of genreList) {
      if (g.count < 4) continue;
      const items = movies.filter((v) => inGenre(v, g.name)).sort((a, b) => (b.genre === g.name) - (a.genre === g.name) || sortNewest(a, b));
      root.appendChild(shelf(g.name, items, { id: `genre-${slug(g.name)}`, href: hrefFor({ name: "genre", value: g.name }) }));
    }
    const h = el("h2", "section-title", "By country and language");
    root.appendChild(h);
    for (const o of originList) {
      const items = movies.filter((v) => v.origin === o.name).sort(sortNewest);
      root.appendChild(shelf(o.name, items, { id: `origin-${slug(o.name)}`, href: hrefFor({ name: "origin", value: o.name }) }));
    }
    if (episodes.length) {
      root.appendChild(el("h2", "section-title", "Telenovelas"));
      root.appendChild(el("p", "section-note", "Full telenovela episodes, in order. Pick a show to start from episode 1."));
      for (const s of showNames()) {
        const items = episodesOf(s);
        root.appendChild(shelf(s, items, { id: `show-${slug(s)}`, href: "#/novelas", unit: "episode" }));
      }
    }
    announce("Home");
  }

  const showNames = () => [...new Set(episodes.map((e) => e.show))].sort((a, b) => episodesOf(b).length - episodesOf(a).length);
  const episodesOf = (s) => episodes.filter((e) => e.show === s)
    .sort((a, b) => (a.episode ?? 1e6) - (b.episode ?? 1e6) || (a.language || "").localeCompare(b.language || ""));

  function pageHead(title, sub, crumbs) {
    const h = el("header", "page-head");
    const t = el("h1", "page-head__title", title);
    t.tabIndex = -1;
    h.appendChild(t);
    if (sub) h.appendChild(el("p", "page-head__sub", sub));
    return h;
  }

  function renderGenre(root) {
    const g = genreList.find((x) => norm(x.name) === norm(route.value));
    if (!g) { root.appendChild(emptyState("That genre is not here", "Pick one from the bar above.")); return; }
    const items = movies.filter((v) => inGenre(v, g.name));
    root.appendChild(pageHead(g.name, `${plural(items.length, "movie", "movies")}${g.name === CATCH_ALL ? ". Titles where no genre is stated" : ""}`));
    gridView(root, items, { genre: g.name });
    document.title = `${g.name} movies · 2DayMovie`;
    announce(`${g.name}, ${plural(items.length, "movie", "movies")}`);
  }
  function renderOrigin(root) {
    const o = originList.find((x) => norm(x.name) === norm(route.value));
    if (!o) { root.appendChild(emptyState("Nothing here", "Pick a country from the filters.")); return; }
    const items = movies.filter((v) => v.origin === o.name);
    root.appendChild(pageHead(`${o.name} movies`, plural(items.length, "movie", "movies")));
    gridView(root, items, { origin: o.name });
    document.title = `${o.name} movies · 2DayMovie`;
    announce(`${o.name}, ${plural(items.length, "movie", "movies")}`);
  }
  function renderAll(root) {
    root.appendChild(pageHead("All movies", plural(movies.length, "movie", "movies")));
    gridView(root, movies, {});
    document.title = "All movies · 2DayMovie";
  }
  function renderNovelas(root) {
    root.appendChild(pageHead("Telenovelas", `${plural(episodes.length, "episode", "episodes")} across ${showNames().length} shows`));
    for (const s of showNames()) {
      const items = episodesOf(s);
      const sec = shelf(s, items, { unit: "episode" });
      const d = DB.shows && DB.shows[s];
      if (d) sec.insertBefore(el("p", "shelf__blurb", d), sec.querySelector(".shelf__body"));
      root.appendChild(sec);
    }
    document.title = "Telenovelas · 2DayMovie";
    announce("Telenovelas");
  }
  function renderList(root) {
    const items = myList.ids().map((id) => byId.get(id));
    root.appendChild(pageHead("My List", items.length ? plural(items.length, "title", "titles") + " saved in this browser" : ""));
    if (!items.length) {
      root.appendChild(emptyState("Your list is empty", "Tap the heart on any poster to save it here. Your list stays in this browser only."));
      return;
    }
    const grid = el("div", "grid");
    for (const v of items) grid.appendChild(tile(v));
    root.appendChild(grid);
    document.title = "My List · 2DayMovie";
  }
  function emptyState(title, text) {
    const d = el("div", "empty");
    d.appendChild(el("p", "empty__title", title));
    d.appendChild(el("p", "empty__text", text));
    const a = el("a", "btn btn--ghost", "Back to home");
    a.href = "#/";
    d.appendChild(a);
    return d;
  }

  /* grid with filters */
  const LENGTHS = [["any", "Any length", () => true], ["short", "Under 90 min", (v) => v.duration < 5400],
    ["mid", "90 min to 2 h", (v) => v.duration >= 5400 && v.duration < 7200], ["long", "Over 2 h", (v) => v.duration >= 7200]];
  const SORTS = [["new", "Recently added", sortNewest], ["az", "A to Z", (a, b) => a.title.localeCompare(b.title)],
    ["long", "Longest first", (a, b) => b.duration - a.duration], ["short", "Shortest first", (a, b) => a.duration - b.duration]];

  function gridView(root, base, fixed) {
    const state = { origin: fixed.origin || "all", genre: fixed.genre || "all", len: "any", sort: "new", shown: PAGE_SIZE };
    const bar = el("div", "filters");
    const sel = (label, id, options, value, onChange) => {
      const w = el("label", "select");
      w.appendChild(el("span", "select__label", label));
      const s = el("select");
      s.id = id;
      for (const [v, text] of options) { const o = el("option", "", text); o.value = v; s.appendChild(o); }
      s.value = value;
      s.addEventListener("change", () => { onChange(s.value); state.shown = PAGE_SIZE; paint(); });
      w.appendChild(s);
      return w;
    };
    if (!fixed.origin) {
      const origins = [["all", "All countries"], ...originList.map((o) => [o.name, o.name])];
      bar.appendChild(sel("Country", "fOrigin", origins, state.origin, (v) => { state.origin = v; }));
    }
    if (!fixed.genre) {
      const genres = [["all", "All genres"], ...genreList.map((g) => [g.name, g.name])];
      bar.appendChild(sel("Genre", "fGenre", genres, state.genre, (v) => { state.genre = v; }));
    }
    bar.appendChild(sel("Length", "fLen", LENGTHS.map(([v, t]) => [v, t]), state.len, (v) => { state.len = v; }));
    bar.appendChild(sel("Sort", "fSort", SORTS.map(([v, t]) => [v, t]), state.sort, (v) => { state.sort = v; }));
    root.appendChild(bar);
    const count = el("p", "filters__count");
    count.setAttribute("aria-live", "polite");
    root.appendChild(count);
    const grid = el("div", "grid");
    root.appendChild(grid);
    const more = el("button", "btn btn--ghost grid__more", "Show more");
    more.type = "button";
    more.addEventListener("click", () => { state.shown += PAGE_SIZE; paint(true); });
    root.appendChild(more);
    function paint(append) {
      const lenFn = LENGTHS.find((l) => l[0] === state.len)[2];
      const sortFn = SORTS.find((s) => s[0] === state.sort)[2];
      const items = base.filter((v) => (state.origin === "all" || v.origin === state.origin)
        && (state.genre === "all" || inGenre(v, state.genre)) && lenFn(v)).sort(sortFn);
      const from = append ? grid.children.length : 0;
      if (!append) grid.textContent = "";
      const frag = document.createDocumentFragment();
      for (const v of items.slice(from, state.shown)) frag.appendChild(tile(v));
      grid.appendChild(frag);
      more.hidden = items.length <= state.shown;
      more.textContent = `Show more (${items.length - state.shown} left)`;
      count.textContent = items.length ? `Showing ${Math.min(state.shown, items.length)} of ${plural(items.length, "movie", "movies")}` : "No movies match these filters.";
    }
    paint();
  }

  /* search */
  function searchScore(v, tokens) {
    const hay = v._h || (v._h = norm([v.title, v.genres.join(" "), v.origin, v.show || "", v.year || "", v.language || ""].join(" | ")));
    let score = 0;
    const title = v._t || (v._t = norm(v.title));
    for (const t of tokens) {
      const i = hay.indexOf(t);
      if (i < 0) return 0;
      score += title.startsWith(t) ? 6 : new RegExp(`\\b${t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`).test(title) ? 4 : title.includes(t) ? 3 : 1;
    }
    return score;
  }
  function renderSearch(root) {
    const q = (route.value || "").trim();
    if (document.activeElement !== $("#searchInput")) $("#searchInput").value = q;
    root.appendChild(pageHead(q ? `Results for “${q}”` : "Search", q ? "" : "Search by title, genre, country or actor name in a title."));
    const tokens = norm(q).split(/\s+/).filter(Boolean);
    if (!tokens.length) {
      const d = el("div", "empty");
      d.appendChild(el("p", "empty__text", "Try a genre, a country or part of a title."));
      const chips = el("div", "chips chips--wrap");
      for (const g of genreList.slice(0, 10)) {
        const a = el("a", "chip", g.name);
        a.href = hrefFor({ name: "genre", value: g.name });
        chips.appendChild(a);
      }
      d.appendChild(chips);
      root.appendChild(d);
      return;
    }
    const hits = [...byId.values()].map((v) => [v, searchScore(v, tokens)]).filter((x) => x[1] > 0)
      .sort((a, b) => b[1] - a[1] || sortNewest(a[0], b[0])).map((x) => x[0]);
    const count = el("p", "filters__count", hits.length ? plural(hits.length, "result", "results") : "No results.");
    count.setAttribute("aria-live", "polite");
    root.appendChild(count);
    if (!hits.length) {
      root.appendChild(emptyState("Nothing matches that", "Check the spelling or try a genre such as Comedy or Romance."));
      return;
    }
    const grid = el("div", "grid");
    root.appendChild(grid);
    let shown = 0;
    const more = el("button", "btn btn--ghost grid__more", "Show more");
    more.type = "button";
    const page = () => {
      const frag = document.createDocumentFragment();
      for (const v of hits.slice(shown, shown + PAGE_SIZE)) frag.appendChild(tile(v));
      shown += PAGE_SIZE;
      grid.appendChild(frag);
      more.hidden = shown >= hits.length;
    };
    more.addEventListener("click", page);
    root.appendChild(more);
    page();
    document.title = `${q} · Search · 2DayMovie`;
    announce(`${plural(hits.length, "result", "results")} for ${q}`);
  }

  /* ---------------- chip bar (genre nav) ---------------- */
  function buildChips() {
    const bar = $("#chips");
    bar.textContent = "";
    const add = (label, r, count) => {
      const a = el("a", "chip", label);
      a.href = hrefFor(r);
      a.dataset.route = `${r.name}:${r.value || ""}`;
      if (count != null) a.title = `${count} titles`;
      bar.appendChild(a);
    };
    add("All", { name: "home" });
    for (const g of genreList) if (g.count >= 4) add(g.name, { name: "genre", value: g.name }, g.count);
    if (episodes.length) add("Telenovelas", { name: "novelas" }, episodes.length);
    const sel = $("#genreSelect");
    if (sel) {
      sel.textContent = "";
      const first = el("option", "", "Browse by genre");
      first.value = "";
      sel.appendChild(first);
      for (const g of genreList) { const o = el("option", "", `${g.name} (${g.count})`); o.value = g.name; sel.appendChild(o); }
    }
  }
  function syncChips() {
    const key = route.name === "home" ? "home:" : route.name === "novelas" ? "novelas:" : route.name === "genre" ? `genre:${(genreList.find((g) => norm(g.name) === norm(route.value)) || {}).name || route.value}` : "";
    let active = null;
    document.querySelectorAll("#chips .chip").forEach((a) => {
      const on = a.dataset.route === key;
      if (on) { a.setAttribute("aria-current", "page"); active = a; } else a.removeAttribute("aria-current");
    });
    if (active && active.scrollIntoView) {
      const bar = $("#chips");
      const left = active.offsetLeft - (bar.clientWidth - active.clientWidth) / 2;
      bar.scrollTo({ left: Math.max(0, left), behavior: reduceMotion.matches ? "auto" : "smooth" });
    }
  }
  function syncNavActive() {
    document.querySelectorAll("#navLinks a").forEach((a) => {
      const on = a.dataset.nav === route.name;
      a.classList.toggle("is-active", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
  }

  /* ---------------- detail + player ---------------- */
  let ytReady = null;
  function loadYT() {
    if (ytReady) return ytReady;
    ytReady = new Promise((resolve, reject) => {
      if (window.YT && window.YT.Player) return resolve(window.YT);
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { if (prev) prev(); resolve(window.YT); };
      const s = document.createElement("script");
      s.src = "https://www.youtube.com/iframe_api";
      s.async = true;
      s.onerror = () => reject(new Error("player"));
      document.head.appendChild(s);
      setTimeout(() => reject(new Error("timeout")), 15000);
    });
    return ytReady;
  }
  const SANDBOX = "allow-scripts allow-same-origin";
  function embedFrame(id, params, title) {
    const f = document.createElement("iframe");
    f.setAttribute("sandbox", SANDBOX);
    const q = new URLSearchParams({ ...params, enablejsapi: "1", origin: location.origin });
    f.src = `${NOCOOKIE}/embed/${encodeURIComponent(id)}?${q}`;
    f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    f.allowFullscreen = true;
    f.title = title;
    f.referrerPolicy = "strict-origin-when-cross-origin";
    return f;
  }

  const dlg = () => $("#detail");
  let current = null;       // item shown in the dialog
  let player = null;
  let saveTimer = 0;
  let pushed = false;
  let lastFocus = null;

  function openDetail(id, opts = {}) {
    const v = byId.get(id);
    if (!v) return;
    const d = dlg();
    current = v;
    if (!d.open) {
      lastFocus = document.activeElement;
      d.showModal();
      document.body.classList.add("modal-open");
      clearTimeout(hero.timer);
      history.pushState({ movie: id }, "", withParam(id));
      pushed = true;
    } else {
      history.replaceState({ movie: id }, "", withParam(id));
    }
    stopPlayer();
    paintDetail(v);
    d.scrollTop = 0;
    history_.touch(id);
    refreshShelves();
    if (opts.play) startPlayer(v);
    else $("#detailPlay2").focus({ preventScroll: true });
  }
  function withParam(id) {
    const u = new URL(location.href);
    if (id) u.searchParams.set("v", id); else u.searchParams.delete("v");
    return u;
  }
  function paintDetail(v) {
    $("#detailTitle").textContent = v.title;
    const meta = $("#detailMeta");
    meta.textContent = "";
    const bits = v.kind === "episode"
      ? [v.show, v.episode != null ? `Episode ${v.episode}` : "", v.language, fmtDuration(v.duration)]
      : [v.year, fmtDuration(v.duration), v.origin];
    bits.filter(Boolean).forEach((b) => meta.appendChild(el("span", "meta__bit", String(b))));
    const chips = $("#detailGenres");
    chips.textContent = "";
    for (const g of v.genres) {
      const a = el("a", "chip chip--sm", g);
      a.href = g === "Telenovela" ? "#/novelas" : hrefFor({ name: "genre", value: g });
      a.dataset.close = "1";
      chips.appendChild(a);
    }
    const desc = v.description || (v.kind === "episode" && DB.shows ? DB.shows[v.show] : "") || "";
    const dEl = $("#detailDesc");
    dEl.textContent = desc || "No description has been published for this title.";
    dEl.classList.toggle("is-empty", !desc);
    dEl.classList.add("is-clamped");
    const more = $("#detailMore");
    more.hidden = desc.length < 170;
    more.setAttribute("aria-expanded", "false");
    more.textContent = "Read more";
    const poster = $("#detailPoster");
    poster.textContent = "";
    const img = el("img");
    img.alt = "";
    img.width = 1280; img.height = 720;
    img.src = thumb(v.id, "hq720");
    img.addEventListener("error", () => { img.src = thumb(v.id, "mqdefault"); }, { once: true });
    poster.appendChild(img);
    $("#detailError").hidden = true;
    $("#detailYT").href = `https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}`;
    $("#detailPoster").hidden = false;
    $("#detailPlay").hidden = false;
    $("#playerFrame").hidden = true;
    $("#playerFrame").textContent = "";
    const w = history_.get(v.id);
    const resumable = w && w.t > 20 && (!w.d || w.t < w.d - 30);
    $("#detailPlayLabel").textContent = resumable ? `Resume at ${clock(w.t)}` : "Play";
    syncListBtn();
    // related
    const rel = $("#detailRelated");
    rel.textContent = "";
    const items = related(v);
    if (items.length) {
      const h = el("h3", "detail__sub", v.kind === "episode" ? "More episodes" : "More like this");
      rel.appendChild(h);
      const grid = el("div", "related");
      for (const r of items) grid.appendChild(tile(r));
      rel.appendChild(grid);
    }
  }
  const clock = (s) => {
    s = Math.floor(s);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`;
  };
  function related(v) {
    if (v.kind === "episode") {
      const list = episodesOf(v.show);
      const at = list.findIndex((e) => e.id === v.id);
      return [...list.slice(at + 1), ...list.slice(0, at)].slice(0, 12);
    }
    const scored = [];
    for (const m of movies) {
      if (m.id === v.id) continue;
      let s = 0;
      for (const g of m.genres) if (v.genres.includes(g) && g !== CATCH_ALL) s += 2;
      if (m.origin === v.origin) s += 2;
      if (s >= 3) scored.push([m, s]);
    }
    return scored.sort((a, b) => b[1] - a[1] || sortNewest(a[0], b[0])).slice(0, 12).map((x) => x[0]);
  }
  function syncListBtn() {
    const b = $("#detailList");
    if (!current) return;
    const on = myList.has(current.id);
    b.setAttribute("aria-pressed", String(on));
    $("#detailListLabel").textContent = on ? "In My List" : "My List";
    b.querySelector("svg path").setAttribute("d", on ? ICONS.check : ICONS.plus);
  }

  function startPlayer(v) {
    const host = $("#playerFrame");
    $("#detailPoster").hidden = true;
    $("#detailPlay").hidden = true;
    host.hidden = false;
    host.textContent = "";
    const w = history_.get(v.id);
    const params = { autoplay: 1, rel: 0, playsinline: 1, modestbranding: 1, iv_load_policy: 3 };
    if (w && w.t > 20 && (!w.d || w.t < w.d - 30)) params.start = Math.floor(w.t);
    const frame = embedFrame(v.id, params, v.title);
    host.appendChild(frame);
    history_.touch(v.id);
    loadYT().then((YT) => {
      if (!frame.isConnected || !current || current.id !== v.id) return;
      player = new YT.Player(frame, {
        events: {
          onError: () => { $("#detailError").hidden = false; },
          onStateChange: (e) => {
            if (e.data === 1) { clearInterval(saveTimer); saveTimer = setInterval(() => saveProgress(v.id), 5000); }
            else { clearInterval(saveTimer); saveProgress(v.id); }
            if (e.data === 0) { history_.remove(v.id); refreshShelves(); }
          },
        },
      });
    }).catch(() => { /* the plain embed still plays; progress just is not saved */ });
  }
  function saveProgress(id) {
    try {
      if (!player || !player.getCurrentTime) return;
      const t = player.getCurrentTime(), d = player.getDuration();
      if (d > 0 && t > 3 && t < d - 5) { history_.touch(id, t, d); refreshShelves(); }
    } catch (_) { /* player gone */ }
  }
  function stopPlayer() {
    clearInterval(saveTimer);
    if (current) saveProgress(current.id);
    if (player && player.destroy) { try { player.destroy(); } catch (_) { /* already gone */ } }
    player = null;
    const host = $("#playerFrame");
    if (host) host.textContent = "";
  }
  function closeDetail(fromPop) {
    const d = dlg();
    if (!d.open) return;
    stopPlayer();
    d.close();
    document.body.classList.remove("modal-open");
    current = null;
    if (!fromPop && pushed) { pushed = false; history.back(); }
    else { pushed = false; if (new URL(location.href).searchParams.has("v")) history.replaceState(history.state, "", withParam(null)); }
    refreshShelves();
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus({ preventScroll: true });
    schedule();
  }
  window.addEventListener("popstate", () => {
    const d = dlg();
    const v = new URL(location.href).searchParams.get("v");
    if (d && d.open && !v) closeDetail(true);
  });

  /* ---------------- global events ---------------- */
  function bind() {
    document.addEventListener("click", (e) => {
      const fav = e.target.closest(".heart[data-fav], #detailList");
      if (fav) {
        const id = fav.id === "detailList" ? current && current.id : fav.dataset.fav;
        if (id) {
          const on = myList.toggle(id);
          if (fav.classList.contains("heart")) { fav.classList.remove("is-pop"); void fav.offsetWidth; if (on) fav.classList.add("is-pop"); }
          syncListBtn();
          if (route.name === "list") render();
        }
        return;
      }
      const forget = e.target.closest("[data-forget]");
      if (forget) { history_.remove(forget.dataset.forget); refreshShelves(); announce("Removed from Continue watching"); return; }
      const c = e.target.closest(".card");
      if (c) { openDetail(c.dataset.id); return; }
      if (e.target.closest("#detailClose")) { closeDetail(); return; }
      if (e.target.closest("#detailPlay, #detailPlay2")) { if (current) startPlayer(current); return; }
      if (e.target.closest("#detailShare")) { share(); return; }
      if (e.target.closest("#detailMore")) {
        const dEl = $("#detailDesc"), b = $("#detailMore");
        const open = dEl.classList.toggle("is-clamped") === false;
        b.setAttribute("aria-expanded", String(open));
        b.textContent = open ? "Show less" : "Read more";
        return;
      }
      const chip = e.target.closest("a[data-close]");
      if (chip) {
        e.preventDefault();
        const href = chip.getAttribute("href");
        closeDetail(true);
        location.hash = href;
        return;
      }
      if (e.target === dlg()) closeDetail();      // click on the backdrop
    });
    dlg().addEventListener("cancel", (e) => { e.preventDefault(); closeDetail(); });
    document.addEventListener("keydown", (e) => {
      const typing = /^(input|select|textarea)$/i.test(e.target.tagName);
      if (e.key === "/" && !typing && !dlg().open) { e.preventDefault(); $("#searchInput").focus(); }
    });
    const form = $("#searchForm"), input = $("#searchInput");
    let t = 0;
    input.addEventListener("input", () => {
      clearTimeout(t);
      t = setTimeout(() => {
        const q = input.value.trim();
        if (!q && route.name !== "search") return;
        history.replaceState(history.state, "", hrefFor({ name: "search", value: q }));
        render();
        input.focus();
      }, 160);
    });
    form.addEventListener("submit", (e) => { e.preventDefault(); const q = input.value.trim(); if (q) location.hash = hrefFor({ name: "search", value: q }); input.blur(); });
    $("#searchToggle").addEventListener("click", () => {
      const open = document.body.classList.toggle("search-open");
      $("#searchToggle").setAttribute("aria-expanded", String(open));
      if (open) input.focus();
    });
    const gs = $("#genreSelect");
    if (gs) gs.addEventListener("change", () => { if (gs.value) location.hash = hrefFor({ name: "genre", value: gs.value }); gs.value = ""; });
    window.addEventListener("scroll", () => $("#nav").classList.toggle("is-solid", window.scrollY > 24), { passive: true });
  }
  async function share() {
    if (!current) return;
    const url = new URL(location.href);
    url.hash = "";
    url.searchParams.set("v", current.id);
    const data = { title: current.title, text: `${current.title} on 2DayMovie`, url: url.toString() };
    try {
      if (navigator.share) { await navigator.share(data); return; }
      await navigator.clipboard.writeText(data.url);
      announce("Link copied");
      const b = $("#detailShareLabel");
      b.textContent = "Link copied";
      setTimeout(() => { b.textContent = "Share"; }, 1800);
    } catch (_) { /* cancelled */ }
  }

  /* ---------------- boot ---------------- */
  async function init() {
    try { await loadData(); }
    catch (_) { $("#loading").textContent = "The catalog could not be loaded. Please refresh the page."; return; }
    $("#loading").hidden = true;
    buildChips();
    initHero();
    bind();
    render();
    const total = movies.length;
    $("#footerMeta").textContent = `${total.toLocaleString("en-GB")} movies${episodes.length ? ` and ${episodes.length.toLocaleString("en-GB")} telenovela episodes` : ""} · catalog updated ${(DB.generated || "").slice(0, 10)}`;
    const v = new URL(location.href).searchParams.get("v");
    if (v && byId.has(v)) {
      history.replaceState(null, "", withParam(null));   // so Back from the dialog lands on a clean URL
      openDetail(v);
    }
    document.documentElement.classList.add("is-ready");
  }

  window.TDM = { openDetail, byId, myList };
  init();
})();
