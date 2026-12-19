/* Shaxsiy kabinet — frontend mantiqi */
(() => {
  "use strict";

  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  const $ = (sel) => document.querySelector(sel);
  const view = $("#view");
  const boot = $("#boot");
  const bootText = $("#bootText");
  const sheet = $("#sheet");
  const chatList = $("#chatList");
  const toastEl = $("#toast");

  const state = {
    token: "",
    user: null,
    private: null,
    groups: [],
    chatId: null,
    view: "profile",
    serverOffset: 0, // server vaqti - brauzer vaqti (soniya)
    game: null,
    xoBet: 10,
    xoDifficulty: "hard",
    shopCat: "title",
    topDays: 1,
    ad: null,
    ads: [],
    adIndex: 0,
    adTimer: null,
    wheelAngle: 0,
    timer: null,
  };

  const KIND_NAMES = {
    mafia: "🎭 Mafia",
    taxt: "👑 Taxt",
    xo: "❌⭕ X-O",
    rps: "✊ TQQ",
    quiz: "🧠 Viktorina",
    kino: "🎬 Kino",
  };
  const MODE_NAMES = { bot: "🤖 bot", friend: "👥 do'st", solo: "🧍 yakka" };
  const MEDALS = ["🥇", "🥈", "🥉"];

  class ApiError extends Error {
    constructor(message, data) {
      super(message);
      this.data = data || {};
    }
  }

  // ------------------------------------------------------------------ helpers
  const esc = (s) =>
    String(s === undefined || s === null ? "" : s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));

  const fmt = (n) => String(Math.round(Number(n) || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function haptic(type = "light") {
    try {
      if (!tg || !tg.HapticFeedback) return;
      if (type === "ok" || type === "err" || type === "warn") {
        tg.HapticFeedback.notificationOccurred(type === "ok" ? "success" : type === "err" ? "error" : "warning");
      } else {
        tg.HapticFeedback.impactOccurred(type);
      }
    } catch (_) { /* ignore */ }
  }

  let toastTimer = null;
  function toast(message, type = "ok") {
    toastEl.textContent = message;
    toastEl.className = "toast show " + (type === "err" ? "err" : type === "ok" ? "ok" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toastEl.className = "toast";
    }, type === "err" ? 3600 : 2400);
    haptic(type);
  }

  function initials(name) {
    const parts = String(name || "?").trim().split(/\s+/).slice(0, 2);
    return parts.map((p) => p[0] || "").join("").toUpperCase() || "?";
  }

  function fmtLeft(ts) {
    const secs = Math.round(Number(ts) - (Date.now() / 1000 + state.serverOffset));
    if (!ts || secs <= 0) return "hozir";
    const h = Math.floor(secs / 3600);
    const m = Math.floor((secs % 3600) / 60);
    const s = secs % 60;
    if (h > 0) return `${h} soat ${String(m).padStart(2, "0")} daq`;
    if (m > 0) return `${m} daq ${String(s).padStart(2, "0")} son`;
    return `${s} son`;
  }

  function skeleton() {
    return `<div class="skeleton sk-1"></div><div class="skeleton sk-2"></div><div class="skeleton sk-3"></div>`;
  }

  function emptyBlock(icon, text, extra = "") {
    return `<div class="empty"><div class="empty__icon">${icon}</div><div>${text}</div>${extra}</div>`;
  }

  function errorBlock(e) {
    return `<div class="card" style="text-align:center">
      <div style="font-size:34px;margin-bottom:8px">😕</div>
      <div style="font-weight:700;margin-bottom:4px">Ma'lumot yuklanmadi</div>
      <div class="muted small" style="margin-bottom:14px">${esc(e && e.message ? e.message : "Xatolik")}</div>
      <button class="btn btn--block" data-act="refresh">🔄 Qayta urinish</button>
    </div>`;
  }

  // --------------------------------------------------------------------- API
  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json" };
    if (state.token) headers.Authorization = "Bearer " + state.token;
    let res;
    try {
      res = await fetch(path, {
        method: opts.method || "GET",
        headers,
        body: opts.body ? JSON.stringify(opts.body) : undefined,
        cache: "no-store",
      });
    } catch (_) {
      throw new ApiError("Internet aloqasi yo'q. Qayta urinib ko'ring.");
    }
    let data = null;
    try {
      data = await res.json();
    } catch (_) {
      throw new ApiError("Server javobi noto'g'ri.");
    }
    if (!res.ok || !data || data.ok === false) {
      throw new ApiError((data && data.error) || "Xatolik yuz berdi.", data);
    }
    return data;
  }

  async function act(btn, fn) {
    if (btn) {
      if (btn.dataset.busy === "1") return;
      btn.dataset.busy = "1";
      btn.classList.add("is-busy");
      btn.disabled = true;
    }
    try {
      return await fn();
    } catch (e) {
      toast(e.message || "Xatolik", "err");
      return null;
    } finally {
      if (btn) {
        delete btn.dataset.busy;
        btn.classList.remove("is-busy");
        btn.disabled = false;
      }
    }
  }

  // -------------------------------------------------------------------- auth

  function stopAdRotation() {
    if (state.adTimer) { clearInterval(state.adTimer); state.adTimer = null; }
  }

  function heroSlideCount() {
    const track = document.getElementById('heroTrack');
    return track ? track.children.length : 0;
  }

  function setHeroSlide(index, opts = {}) {
    const track = document.getElementById('heroTrack');
    const carousel = document.getElementById('heroCarousel');
    if (!track || !carousel) return;
    const total = track.children.length;
    if (total <= 0) return;
    state.adIndex = ((index % total) + total) % total;
    track.style.transform = `translateX(-${state.adIndex * 100}%)`;
    carousel.querySelectorAll('[data-hero-dot]').forEach((dot, i) => {
      dot.classList.toggle('is-active', i === state.adIndex);
    });
    carousel.querySelectorAll('.hero-carousel__nav').forEach((btn) => {
      btn.style.display = total > 1 ? '' : 'none';
    });
    if (opts.restart) startAdRotation();
  }

  function startAdRotation() {
    stopAdRotation();
    const total = heroSlideCount();
    if (total <= 1) return;
    state.adTimer = setInterval(() => {
      if (document.hidden) return;
      setHeroSlide((state.adIndex + 1) % heroSlideCount());
    }, 5000);
  }

  function normalizeAds(payload) {
    let ads = [];
    if (Array.isArray(payload)) ads = payload;
    else if (payload && Array.isArray(payload.ads)) ads = payload.ads;
    else if (payload && payload.ad) ads = [payload.ad];
    else if (payload && payload.image_url) ads = [payload];
    return ads.filter((a) => a && a.image_url && a.link);
  }

  function renderAd(payload) {
    // Keep ads for next profile render; update live carousel only by re-rendering profile.
    state.ads = normalizeAds(payload);
    const carousel = document.getElementById('heroCarousel');
    if (!carousel) return;
    if (state.view !== 'profile') return;
    // Re-render profile so the slot is rebuilt with the new ad list.
    switchView('profile', { silent: true });
  }

  function bindHeroCarousel() {
    const carousel = document.getElementById('heroCarousel');
    const track = document.getElementById('heroTrack');
    if (!carousel || !track) return;
    const total = track.children.length;
    state.adIndex = Math.min(Math.max(0, state.adIndex || 0), Math.max(0, total - 1));
    setHeroSlide(state.adIndex || 0);
    if (total <= 1) return;

    carousel.querySelectorAll('[data-hero-dot]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        setHeroSlide(Number(btn.dataset.heroDot || 0), { restart: true });
      });
    });
    carousel.querySelectorAll('[data-hero-nav]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.preventDefault(); e.stopPropagation();
        const dir = Number(btn.dataset.heroNav || 1);
        setHeroSlide(state.adIndex + dir, { restart: true });
      });
    });

    let startX = 0, startY = 0, dx = 0, dragging = false, locked = null;
    const onDown = (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      dragging = true; locked = null; dx = 0;
      startX = e.clientX; startY = e.clientY;
      carousel.classList.add('is-dragging');
      stopAdRotation();
    };
    const onMove = (e) => {
      if (!dragging) return;
      const mx = e.clientX - startX;
      const my = e.clientY - startY;
      if (locked === null) {
        if (Math.abs(mx) < 6 && Math.abs(my) < 6) return;
        locked = Math.abs(mx) > Math.abs(my) ? 'x' : 'y';
      }
      if (locked === 'y') return;
      dx = mx;
      e.preventDefault();
      const width = carousel.clientWidth || 1;
      const pct = (state.adIndex * 100) - (dx / width * 100);
      track.style.transform = `translateX(-${pct}%)`;
    };
    const onUp = () => {
      if (!dragging) return;
      dragging = false;
      carousel.classList.remove('is-dragging');
      const width = carousel.clientWidth || 1;
      const threshold = Math.max(40, width * 0.18);
      if (locked === 'x' && Math.abs(dx) > threshold) {
        setHeroSlide(state.adIndex + (dx < 0 ? 1 : -1));
      } else {
        setHeroSlide(state.adIndex);
      }
      dx = 0; locked = null;
      startAdRotation();
    };

    carousel.addEventListener('pointerdown', onDown);
    carousel.addEventListener('pointermove', onMove);
    carousel.addEventListener('pointerup', onUp);
    carousel.addEventListener('pointercancel', onUp);
    carousel.addEventListener('pointerleave', (e) => { if (dragging) onUp(e); });

    carousel.querySelectorAll('img, a').forEach((el) => {
      el.addEventListener('dragstart', (e) => e.preventDefault());
    });
  }

  async function loadConfig() {
    try {
      const res = await api('/api/config');
      if (res.bot_username) state.botUsername = res.bot_username;
      if (res.max_bet) state.maxBet = res.max_bet;
      renderAd(res.ads && res.ads.length ? res.ads : res.ad);
    } catch (_) { /* non-critical */ }
  }
  async function authenticate() {
    const initData = tg && tg.initData ? tg.initData : "";
    const payload = initData ? { initData } : {};
    const res = await api("/api/auth", { method: "POST", body: payload });
    state.token = res.token;
    state.user = res.user;
    state.serverOffset = Number(res.server_time || Date.now() / 1000) - Date.now() / 1000;
    return res;
  }

  async function loadGroups() {
    const res = await api("/api/groups");
    state.private = res.private;
    state.groups = res.groups || [];
    if (state.chatId === null || state.chatId === undefined) state.chatId = res.private.chat_id;
    paintChat();
    paintCoins(state.private.coins);
  }

  function chatLabel() {
    if (state.chatId === (state.private && state.private.chat_id)) return "Shaxsiy hamyon";
    const g = state.groups.find((x) => x.chat_id === state.chatId);
    return g ? g.title : "Hamyon";
  }

  function paintChat() {
    $("#chatName").textContent = chatLabel();
  }

  function paintCoins(n) {
    $("#coinTop").textContent = fmt(n);
  }

  function currentCoins() {
    if (!state.private) return 0;
    if (state.chatId === state.private.chat_id) return state.private.coins;
    const g = state.groups.find((x) => x.chat_id === state.chatId);
    return g ? g.coins : 0;
  }

  function paintFromCache() {
    paintCoins(currentCoins());
  }

  // -------------------------------------------------------------------- chat
  function openChats() {
    const rows = [];
    if (state.private) {
      rows.push(chatRow(state.private.chat_id, "👤", "Shaxsiy hamyon", state.private.coins, "Shaxsiy o'yinlar va bonuslar"));
    }
    for (const g of state.groups) {
      rows.push(chatRow(g.chat_id, "👥", g.title, g.coins, g.premium ? "💎 Premium guruh" : "Guruh hamyoni"));
    }
    chatList.innerHTML = rows.join("") || emptyBlock("👥", "Guruhlar topilmadi");
    sheet.classList.remove("hidden");
    haptic("light");
  }

  function chatRow(id, icon, title, coins, sub) {
    const active = id === state.chatId ? " is-active" : "";
    return `<button class="row chat-row${active}" data-chat="${id}">
      <div class="medal">${icon}</div>
      <div class="row__main">
        <div class="row__title">${esc(title)}</div>
        <div class="row__sub">${esc(sub)}</div>
      </div>
      <div class="row__val">🪙 ${fmt(coins)}</div>
    </button>`;
  }

  function closeChats() {
    sheet.classList.add("hidden");
  }

  function selectChat(id) {
    state.chatId = Number(id);
    closeChats();
    paintChat();
    paintFromCache();
    switchView(state.view);
  }

  // ------------------------------------------------------------------- views
  let seq = 0;

  async function switchView(name, opts = {}) {
    if (!state.private) return;
    state.view = name;
    stopAdRotation();
    document.querySelectorAll(".nav__btn").forEach((b) => b.classList.toggle("is-active", b.dataset.view === name));
    if (!opts.silent) view.scrollIntoView({ block: "start" });
    seq += 1;
    const my = seq;
    view.innerHTML = skeleton();
    try {
      const html = await buildView(name);
      if (my !== seq) return;
      view.innerHTML = html;
      if (name === "profile") { bindHeroCarousel(); startAdRotation(); }
      if (name === "more" || name === "profile") startTimers();
    } catch (e) {
      if (my !== seq) return;
      view.innerHTML = errorBlock(e);
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  async function buildView(name) {
    if (name === "profile") return renderProfile();
    if (name === "top") return renderTop();
    if (name === "quests") return renderQuests();
    if (name === "game") return renderGame();
    if (name === "shop") return renderShop();
    if (name === "more") return renderMore();
    return renderProfile();
  }

  // ----------------------------------------------------------------- profile
  function renderHeroWalletSlide(p, active, premBadge, chatSub) {
    return `
      <div class="hero-slide">
        <div class="hero">
          <div class="hero__row">
            <div class="avatar">${esc(initials(state.user.full_name))}</div>
            <div>
              <div class="hero__name">${esc(state.user.full_name)}</div>
              <div class="hero__sub">${esc(chatSub)} ? ${esc(chatLabel())}</div>
            </div>
          </div>
          <div class="hero__bottom">
            <div class="coin-stack">
              <span class="coin-stack__label">Balans</span>
              <div class="coin-stack__value"><span class="coin-stack__icon">??</span>${fmt(p.coins)}</div>
            </div>
            <div class="hero__badges">${active}${premBadge}</div>
          </div>
        </div>
      </div>`;
  }

  function renderHeroAdSlide(ad) {
    const title = esc(ad.title || "Hamkor taklif");
    const href = esc(ad.link || "#");
    const img = esc(ad.image_url || "");
    return `
      <div class="hero-slide">
        <a class="hero-ad" href="${href}" target="_blank" rel="noopener noreferrer" data-ad-open="1">
          <img src="${img}" alt="Reklama" loading="lazy">
          <div class="hero-ad__overlay"></div>
          <div class="hero-ad__content">
            <div class="hero-ad__tag">Reklama</div>
            <div class="hero-ad__title">${title}</div>
            <div class="hero-ad__cta">Ochish ?</div>
          </div>
        </a>
      </div>`;
  }

  function renderHeroCarousel(p, active, premBadge, chatSub) {
    const ads = Array.isArray(state.ads) ? state.ads.filter((a) => a && a.image_url && a.link) : [];
    const slides = [renderHeroWalletSlide(p, active, premBadge, chatSub)];
    ads.forEach((ad) => slides.push(renderHeroAdSlide(ad)));
    const multi = slides.length > 1;
    const dots = multi ? `
      <div class="hero-carousel__dots">
        ${slides.map((_, i) => `<button type="button" class="hero-carousel__dot${i === 0 ? ' is-active' : ''}" data-hero-dot="${i}" aria-label="Slayd ${i + 1}"></button>`).join('')}
      </div>` : '';
    const nav = multi ? `
      <button type="button" class="hero-carousel__nav prev" data-hero-nav="-1" aria-label="Oldingi">?</button>
      <button type="button" class="hero-carousel__nav next" data-hero-nav="1" aria-label="Keyingi">?</button>
    ` : '';
    return `
      <div class="hero-carousel" id="heroCarousel" aria-label="Profil va reklamalar">
        <div class="hero-track" id="heroTrack" style="transform:translateX(0%)">
          ${slides.join('')}
        </div>
        ${dots}
        ${nav}
      </div>`;
  }

  async function renderProfile() {
    const cid = state.chatId;
    const [pRes, dmRes, premRes] = await Promise.all([
      api(`/api/profile?chat_id=${cid}`),
      cid === state.user.id ? api("/api/dmstats") : Promise.resolve({ stats: {} }),
      api(`/api/premium?chat_id=${cid}`),
    ]);
    const p = pRes.profile;
    const dm = dmRes.stats || {};
    const prem = premRes.premium || {};
    state.private.coins = cid === state.user.id ? p.coins : state.private.coins;
    paintFromCache();

    const active = p.active_title ? `<span class="badge">?? ${esc(p.active_title)}</span>` : `<span class="badge badge--muted">Sovrin yo'q</span>`;
    const premBadge = p.premium_until ? `<span class="badge badge--gold">?? Premium</span>` : "";
    const chatSub = cid === state.user.id ? "Shaxsiy hamyon" : "Guruh hamyoni";

    const premCta = !p.premium_until ? `
      <button class="premium-cta" data-act="buy-premium" data-plan="30">
        <div class="premium-cta__icon">??</div>
        <div class="premium-cta__text">
          <div class="premium-cta__title">Premium olish</div>
          <div class="premium-cta__sub">2x coin ? reklamasiz ? maxsus belgi</div>
        </div>
        <div class="premium-cta__price">${fmt(prem.price_30 || 500)} ??</div>
      </button>` : `
      <div class="premium-cta is-active">
        <div class="premium-cta__icon">??</div>
        <div class="premium-cta__text">
          <div class="premium-cta__title">Premium faol</div>
          <div class="premium-cta__sub" data-countdown="${p.premium_until}">Tugaydi: ${fmtLeft(p.premium_until)}</div>
        </div>
        <div class="premium-cta__price">?</div>
      </div>`;

    const dmBlock = cid === state.user.id ? `
      <div class="section-head"><h2>Shaxsiy o'yinlar</h2><span class="muted">DM statistikasi</span></div>
      <div class="stats-grid">
        ${statCard("??", fmt(dm.wins || 0), "g'alaba")}
        ${statCard("??", fmt(dm.losses || 0), "mag'lubiyat")}
        ${statCard("??", fmt(dm.best_streak || 0), "eng yaxshi streak")}
        ${statCard("??", fmt(dm.mafia_played || 0), "mafia o'yini")}
      </div>` : `
      <div class="card" style="text-align:center">
        <div style="font-size:28px;margin-bottom:6px">??</div>
        <div style="font-weight:700">Guruh ko'rinishi</div>
        <div class="muted small" style="margin-top:4px">Guruhda DM statistikasi ko'rinmaydi. Reyting va vazifalar shu guruh bo'yicha.</div>
      </div>`;

    return `
      ${renderHeroCarousel(p, active, premBadge, chatSub)}

      ${premCta}

      <div class="quick-grid">
        <button class="quick" data-act="open-game"><span class="quick__icon">??</span><span class="quick__label">X-O</span></button>
        <button class="quick" data-act="open-wheel"><span class="quick__icon">??</span><span class="quick__label">Wheel</span></button>
        <button class="quick" data-act="open-quests"><span class="quick__icon">??</span><span class="quick__label">Vazifa</span></button>
        <button class="quick" data-act="open-shop"><span class="quick__icon">???</span><span class="quick__label">Do'kon</span></button>
      </div>

      ${dmBlock}
    `;
  }

  // --------------------------------------------------------------------- top
  async function renderTop() {
    const data = (await api(`/api/top?chat_id=${state.chatId}&days=${state.topDays}`)).top;
    const periods = [[1, "Bugun"], [7, "Hafta"], [30, "Oy"], [0, "Umumiy"]];
    const chips = periods.map(([d, label]) =>
      `<button class="chip${state.topDays === d ? " is-active" : ""}" data-act="top-days" data-days="${d}">${label}</button>`
    ).join("");
    const rows = (data.rows || []).map((r, i) => `
      <div class="row">
        <div class="medal">${i < 3 ? MEDALS[i] : i + 1 + "."}</div>
        <div class="row__main">
          <div class="row__title">${r.badges ? `<span class="muted">${esc(r.badges)}</span> ` : ""}${esc(r.name)}</div>
          <div class="row__sub">${r.user_id === state.user.id ? "siz" : "faol a'zo"}</div>
        </div>
        <div class="row__val">${fmt(r.points)}</div>
      </div>`).join("");
    const privateHint = state.chatId === state.user.id
      ? `<div class="card small muted" style="margin-bottom:12px">Shaxsiy hamyonda reyting yo'q. Yuqoridagi tugma orqali guruhni tanlang.</div>`
      : "";
    return `
      <div class="section-head"><h2>${esc(data.label)} reyting</h2><span class="muted">${esc(data.chat_title)}</span></div>
      <div class="chips" style="margin-bottom:12px">${chips}</div>
      ${privateHint}
      <div class="list">${rows || emptyBlock("🏆", "Hali faollik yo'q. Guruhda yozishni boshlang!")}</div>
      <div class="section-head"><h2>Jami</h2></div>
      <div class="row"><div class="medal">✉️</div><div class="row__main"><div class="row__title">Xabarlar</div>
        <div class="row__sub">tanlangan davr uchun</div></div><div class="row__val">${fmt(data.messages)}</div></div>
    `;
  }

  // ------------------------------------------------------------------ quests
  async function renderQuests() {
    const data = (await api(`/api/quests?chat_id=${state.chatId}`)).quests;
    const items = (data.items || []).map((q) => {
      const pct = Math.min(100, Math.round((q.cnt / Math.max(1, q.target)) * 100));
      const done = q.done || q.cnt >= q.target;
      const mark = q.claimed ? "✅" : done ? "🎁" : "▫️";
      const btn = done && !q.claimed
        ? `<button class="btn btn--sm" data-act="claim-quest" data-key="${esc(q.key)}">+${q.reward} 🪙 olish</button>`
        : `<span class="quest__reward">${q.claimed ? "olingan" : `${q.cnt}/${q.target}`}</span>`;
      return `<div class="card quest${done ? " is-done" : ""}">
        <div class="quest__top">
          <div class="quest__mark">${mark}</div>
          <div style="flex:1;min-width:0">
            <div class="quest__text">${esc(q.text)}</div>
            <div class="quest__meta">${q.cnt}/${q.target} • mukofot ${q.reward} 🪙</div>
          </div>
        </div>
        <div class="quest__bar"><i style="width:${pct}%"></i></div>
        <div class="quest__foot">${btn}<span class="muted small">${esc(data.all_done ? "Hammasi bajarildi" : "")}</span></div>
      </div>`;
    }).join("");
    return `
      <div class="section-head"><h2>Kunlik vazifalar</h2><span class="muted">${esc(chatLabel())}</span></div>
      ${data.all_done ? `<div class="card" style="margin-bottom:12px;color:var(--green);font-weight:700">🎉 Barcha vazifalar bajarildi! Qo'shimcha +${data.all_bonus} 🪙 olindi.</div>` : ""}
      ${items || emptyBlock("📋", "Vazifalar topilmadi")}
      <p class="muted small" style="text-align:center;margin-top:14px">Vazifalar har kuni Toshkent vaqti bilan 00:00 da yangilanadi.</p>
    `;
  }

  // -------------------------------------------------------------------- game
  async function renderGame() {
    const g = (await api("/api/xo")).game;
    state.game = g;
    if (g.status !== "playing") state.xoBet = Math.min(state.xoBet || 10, g.max_bet);
    return gameHtml(g);
  }

  function gameHtml(g) {
    const coins = g.coins;
    const board = (g.board || []).map((c, i) => {
      const cls = c === "x" ? "x" : c === "o" ? "o" : "";
      return `<button class="cell ${cls}${c !== "-" ? " is-filled" : ""}" ${g.status === "playing" ? `data-act="xo-cell" data-cell="${i}"` : "disabled"}>
        ${c === "x" ? "X" : c === "o" ? "O" : ""}</button>`;
    }).join("");

    const serverDiff = g.difficulty || "hard";
    const diff = g.status === "playing" ? serverDiff : (state.xoDifficulty || serverDiff);
    state.xoDifficulty = diff;
    const diffName = {easy:'Oson', medium:"O'rtacha", hard:'Qiyin'}[diff] || 'Qiyin';
    const diffEmoji = {easy:'🙂', medium:'😐', hard:'🔥'}[diff] || '🔥';
    const rewardMul = {easy:0.6, medium:1.0, hard:1.5}[diff] || 1.0;
    const potential = Math.round((Number(state.xoBet)||0) * rewardMul);

    let status = "";
    if (g.status === "playing") {
      status = `<div class="xo-status">Sizning yurishingiz · <b>✕</b> · ${diffEmoji} ${esc(diffName)}${g.bet ? ` · stavka ${fmt(g.bet)} 🪙` : ""}</div>`;
    } else if (g.status === "won") status = `<div class="xo-result win">🎉 G'alaba! ${g.bet ? `+${fmt(Math.round(g.bet * rewardMul))} 🪙` : "Yutdingiz!"}</div>`;
    else if (g.status === "lost") status = `<div class="xo-result lose">😕 Mag'lubiyat${g.bet ? ` · -${fmt(g.bet)} 🪙` : ""}</div>`;
    else if (g.status === "draw") status = `<div class="xo-result draw">🤝 Durang · stavka qaytarildi</div>`;
    else if (g.status === "cancelled") status = `<div class="xo-result draw">${esc(g.result || "O'yin bekor qilindi")}</div>`;
    else status = `<div class="xo-status">Botga qarshi X-O. Qiyinlikni tanlang va boshlang.</div>`;

    const finishLine = g.status === "playing"
      ? `<button class="btn btn--danger btn--block" data-act="xo-resign">🏳️ Taslim bo'lish${g.bet ? " (stavka yo'qoladi)" : ""}</button>`
      : "";

    const bets = [0, 10, 25, 50, 100].filter((b) => b <= g.max_bet);
    const diffBtns = [
      {k:'easy', e:'🙂', t:'Oson', m:'x0.6'},
      {k:'medium', e:'😐', t:"O'rtacha", m:'x1.0'},
      {k:'hard', e:'🔥', t:'Qiyin', m:'x1.5'},
    ].map((d) => `<button class="chip${diff === d.k ? " is-active" : ""}" data-act="xo-diff" data-diff="${d.k}">${d.e} ${d.t} (${d.m})</button>`).join("");

    const betRow = g.status === "playing" ? "" : `
      <div class="card">
        <div class="split" style="margin-bottom:10px"><b>Qiyinlik</b><span class="muted small">bot kuchi</span></div>
        <div class="bet-row">${diffBtns}</div>
        <div class="split" style="margin:14px 0 10px"><b>Stavka</b><span class="muted small">koin: ${fmt(coins)} 🪙</span></div>
        <div class="bet-row">
          ${bets.map((b) => `<button class="chip${state.xoBet === b ? " is-active" : ""}" data-act="xo-bet" data-bet="${b}">${b === 0 ? "Bepul" : fmt(b) + " 🪙"}</button>`).join("")}
        </div>
        <button class="btn btn--block" style="margin-top:14px" data-act="xo-start">▶️ O'yinni boshlash</button>
        <p class="muted small" style="margin-top:10px;text-align:center">${state.xoBet > 0 ? `Yutsangiz: +${fmt(potential)} 🪙 (${diffName})` : `Mashq rejimi (${diffName})`} · Maks stavka ${g.max_bet} 🪙</p>
      </div>`;

    return `
      <div class="section-head"><h2>X-O o'yini</h2><span class="muted">botga qarshi</span></div>
      <div class="xo-wrap">
        ${status}
        <div class="board">${board}</div>
        ${finishLine}
        ${betRow}
      </div>
      <p class="muted small" style="text-align:center;margin-top:14px">Oson o'yin kamroq, qiyin o'yin ko'proq coin beradi.</p>
    `;
  }

  async function refreshGame() {
    const g = (await api("/api/xo")).game;
    state.game = g;
    const wrap = view.querySelector(".xo-wrap");
    if (wrap) {
      const holder = document.createElement("div");
      holder.innerHTML = gameHtml(g);
      const fresh = holder.querySelector(".xo-wrap");
      wrap.replaceWith(fresh);
    } else {
      view.innerHTML = gameHtml(g);
    }
    paintFromCache();
  }

  // -------------------------------------------------------------------- shop
  async function renderShop() {
    const cid = state.chatId;
    const [shopRes, invRes] = await Promise.all([
      api(`/api/shop?chat_id=${cid}`),
      api(`/api/inventory?chat_id=${cid}`),
    ]);
    const shop = shopRes.shop;
    const inv = invRes.inventory;
    if (cid === state.private.chat_id) state.private.coins = shop.coins;
    const g = state.groups.find((x) => x.chat_id === cid);
    if (g) g.coins = shop.coins;
    paintFromCache();

    const cats = (shop.categories || []).map((c) =>
      `<button class="chip${state.shopCat === c.key ? " is-active" : ""}" data-act="shop-cat" data-cat="${esc(c.key)}">${esc(c.title)}</button>`
    ).join("");
    const cat = (shop.categories || []).find((c) => c.key === state.shopCat) || (shop.categories || [])[0];
    const items = ((cat && cat.items) || []).map((it) => `
      <div class="item${it.owned ? " is-owned" : ""}">
        <div class="item__name">${esc(it.name)}</div>
        <div class="item__desc">${esc(it.desc || (it.owned ? "Sizda bor" : "Doimiy buyum"))}</div>
        <div class="item__foot">
          <span class="item__price">${it.owned ? "✅ mavjud" : "🪙 " + fmt(it.price)}</span>
          ${it.owned
            ? `<span class="owned-tag">egasiz</span>`
            : `<button class="btn btn--sm" data-act="buy" data-code="${esc(it.code)}">Olish</button>`}
        </div>
      </div>`).join("");

    const invHtml = (inv.items || []).length
      ? `<div class="inv">${inv.items.map((x) => `<span class="inv__item">${esc(x.name)} ×${x.qty}</span>`).join("")}</div>`
      : `<div class="muted small">Sumkangiz bo'sh.</div>`;

    return `
      <div class="section-head"><h2>Do'kon</h2><span class="muted">🪙 ${fmt(shop.coins)}</span></div>
      <div class="chips" style="margin-bottom:12px">${cats}</div>
      <div class="shop-grid">${items || emptyBlock("🛒", "Buyumlar topilmadi")}</div>

      <div class="section-head"><h2>🎒 Sumka</h2><span class="muted">${esc(chatLabel())}</span></div>
      <div class="card">${invHtml}</div>
    `;
  }

  // -------------------------------------------------------------------- more
  async function renderMore() {
    const cid = state.chatId;
    const [bonusRes, wheelRes, refRes, achRes, premRes] = await Promise.all([
      api(`/api/bonus?chat_id=${cid}`),
      api("/api/wheel"),
      api("/api/referral"),
      api(`/api/achievements?chat_id=${cid}`),
      api(`/api/premium?chat_id=${cid}`),
    ]);
    const bonus = bonusRes.bonus;
    const wheel = wheelRes.wheel;
    const ref = refRes.referral;
    const ach = achRes.achievements;
    const prem = premRes.premium || {};

    const bonusHtml = `
      <div class="bonus-card">
        <div class="bonus-card__top">
          <div>
            <div class="bonus-card__label">Kunlik bonus</div>
            <div class="bonus-card__amount">+${fmt(bonus.available ? bonus.amount + (bonus.extra || 0) : bonus.amount)} 🪙</div>
          </div>
          <div style="font-size:34px">🎁</div>
        </div>
        <div class="bonus-card__streak">🔥 Streak: ${bonus.streak} kun${bonus.premium_bonus ? " • 💎 +50%" : ""}${bonus.extra ? " • 🎉 7 kun bonusi" : ""}</div>
        ${bonus.available
          ? `<button class="btn btn--block btn--claim" data-act="claim-bonus">🎁 Bonisni olish</button>`
          : `<button class="btn btn--block" disabled>⏳ Keyingi bonus: <span class="timer" data-until="${bonus.next_ts}">${fmtLeft(bonus.next_ts)}</span></button>`}
      </div>`;

    const wheelHtml = `
      <div class="card wheel-card">
        <div class="split"><b>🎡 Omad g'ildiragi</b><span class="muted small">${wheel.left}/${wheel.limit} urinish</span></div>
        <div class="wheel__pointer">▼</div>
        <div class="wheel" id="wheelDisk"><div class="wheel__hub">🎁</div></div>
        ${wheel.left > 0
          ? `<button class="btn btn--block btn--gold" data-act="spin">🎡 Aylantirish</button>`
          : `<button class="btn btn--block" disabled>⏳ Yangilanish: <span class="timer" data-until="${wheel.next_ts}">${fmtLeft(wheel.next_ts)}</span></button>`}
        <p class="wheel-line" style="margin-top:10px">Yutuq: 20–500 🪙</p>
      </div>`;

    const milestones = (ref.milestones || [])
      .filter((m) => (m.rewards || []).length)
      .map((m) => `<div class="milestone${m.got ? " is-got" : ""}">
        <div class="milestone__dot">${m.got ? "✅" : "⭕"}</div>
        <div style="flex:1"><div class="milestone__name" style="font-weight:600;font-size:13.5px">${m.need} ta taklif</div>
        <div class="muted small">${m.rewards.map(esc).join(" • ")}</div></div>
      </div>`).join("");

    const refHtml = `
      <div class="card">
        <div class="split"><b>🤝 Do'stlarni taklif qilish</b><span class="muted small">+${fmt(ref.reward)} 🪙</span></div>
        <div class="ref-stats">
          <div><b>${ref.paid}</b><span>tasdiqlangan</span></div>
          <div><b>${ref.pending}</b><span>kutilmoqda</span></div>
          <div><b>${ref.points_needed}</b><span>ball kerak</span></div>
        </div>
        ${ref.link
          ? `<div class="link-box">${esc(ref.link)}</div>
             <div style="display:flex;gap:8px;margin-top:10px">
               <button class="btn btn--ghost" style="flex:1" data-act="copy-ref">📋 Nusxalash</button>
               <button class="btn" style="flex:1" data-act="share-ref">📤 Ulashish</button>
             </div>`
          : `<button class="btn btn--ghost btn--block" data-act="retry-ref">🔄 Havolani yuklash</button>`}
        <p class="muted small" style="margin-top:10px">Do'stingiz botga kirib ${ref.points_needed} ball to'plasa, mukofot tasdiqlanadi. Unga +${ref.invitee_gift} 🪙 sovg'a.</p>
        ${milestones ? `<div style="margin-top:12px">${milestones}</div>` : ""}
      </div>`;

    const userPlan = prem.user || {};
    const groupPlan = prem.group;
    const premHtml = `
      <div class="card premium-box">
        <div class="split">
          <div><b style="font-size:16px">💎 Premium</b><div class="muted small">Stars orqali, 30 kun</div></div>
          <div style="font-size:30px">💎</div>
        </div>
        ${userPlan.active ? `<p class="small" style="margin:12px 0;font-weight:700">Faol: ${esc(userPlan.left)}</p>` : ""}
        <button class="btn btn--gold btn--block" style="margin-top:12px" data-act="buy-premium" data-kind="u">
          ${userPlan.active ? "➕ Yana 30 kun" : "⭐ Premium olish"} — ${userPlan.stars || "?"} ⭐
        </button>
        ${groupPlan ? `
          <div style="margin-top:14px;padding-top:12px;border-top:1px solid rgba(255,255,255,.18)">
            <b>👥 Guruh premiumi</b>
            <div class="muted small">${esc(groupPlan.active ? "Faol: " + groupPlan.left : "Tanlangan guruh uchun")}</div>
            <button class="btn btn--ghost btn--block" style="margin-top:10px;background:rgba(255,255,255,.14);color:#fff;border-color:rgba(255,255,255,.22)"
              data-act="buy-premium" data-kind="g">
              ${groupPlan.active ? "➕ Yana 30 kun" : "⭐ 30 kun olish"} — ${groupPlan.stars} ⭐
            </button>
          </div>` : ""}
      </div>`;

    const achItems = (ach.items || []).map((a) => {
      const pct = Math.min(100, Math.round((a.progress / Math.max(1, a.need)) * 100));
      return `<div class="ach${a.earned ? " is-earned" : ""}">
        <div class="ach__emoji">${a.emoji}</div>
        <div style="flex:1;min-width:0">
          <div class="ach__name">${esc(a.name)} ${a.earned ? "✅" : ""}</div>
          <div class="ach__desc">${esc(a.desc)} • +${a.reward} 🪙</div>
          ${a.earned ? "" : `<div class="ach__prog"><i style="width:${pct}%"></i></div>`}
        </div>
        <div class="muted small" style="white-space:nowrap">${a.earned ? "" : `${a.progress}/${a.need}`}</div>
      </div>`;
    }).join("");

    return `
      <div class="section-head"><h2>Bonus & g'ildirak</h2><span class="muted">${esc(chatLabel())}</span></div>
      ${bonusHtml}
      <div style="height:12px"></div>
      ${wheelHtml}

      <div class="section-head"><h2>Taklif</h2></div>
      ${refHtml}

      <div class="section-head"><h2>Premium</h2></div>
      ${premHtml}

      <div class="section-head"><h2>🏆 Yutuqlar</h2><span class="muted">${ach.earned}/${ach.total}</span></div>
      <div class="card">${achItems || emptyBlock("🏆", "Yutuqlar topilmadi")}</div>
    `;
  }

  // ------------------------------------------------------------------ timers
  function startTimers() {
    if (state.timer) clearInterval(state.timer);
    state.timer = setInterval(() => {
      document.querySelectorAll("[data-until]").forEach((el) => {
        const ts = Number(el.dataset.until);
        el.textContent = fmtLeft(ts);
      });
    }, 1000);
  }

  // ------------------------------------------------------------------ actions
  async function onAction(el) {
    const action = el.dataset.act;
    if (!action) return;

    if (action === "refresh" || action === "retry-ref") {
      return switchView(state.view);
    }
    if (action === "go-more") return switchView("more");
    if (action === "top-days") {
      state.topDays = Number(el.dataset.days);
      return switchView("top");
    }
    if (action === "shop-cat") {
      state.shopCat = el.dataset.cat;
      return switchView("shop");
    }
    if (action === "xo-bet") {
      state.xoBet = Number(el.dataset.bet);
      const row = el.parentElement;
      row.querySelectorAll(".chip").forEach((c) => c.classList.toggle("is-active", c === el));
      haptic("light");
      if (state.game) view.innerHTML = gameHtml(state.game);
      return;
    }
    if (action === "xo-diff") {
      state.xoDifficulty = el.dataset.diff || "hard";
      if (state.game) {
        view.innerHTML = gameHtml(state.game);
        paintFromCache();
      } else {
        await refreshGame();
      }
      haptic("light");
      return;
    }
    if (action === "claim-bonus") {
      return act(el, async () => {
        const res = (await api("/api/bonus/claim", { method: "POST", body: { chat_id: state.chatId } })).result;
        toast(res.text || "Bonus olindi", res.ok ? "ok" : "warn");
        await loadGroups();
        switchView("more");
      });
    }
    if (action === "claim-quest") {
      return act(el, async () => {
        const res = (await api("/api/quests/claim", {
          method: "POST",
          body: { chat_id: state.chatId, key: el.dataset.key },
        })).result;
        toast(`+${res.reward} 🪙 olindi!`, "ok");
        await loadGroups();
        switchView("quests");
      });
    }
    if (action === "spin") {
      return act(el, async () => {
        const disk = $("#wheelDisk");
        state.wheelAngle += 720 + Math.floor(Math.random() * 360);
        if (disk) disk.style.transform = `rotate(${state.wheelAngle}deg)`;
        const [res] = await Promise.all([
          api("/api/wheel/spin", { method: "POST" }),
          sleep(1650),
        ]);
        const result = res.result;
        toast(result.ok ? `🎡 ${result.label}` : result.text || "Limit tugagan", result.ok ? "ok" : "warn");
        await loadGroups();
        switchView("more");
      });
    }
    if (action === "buy") {
      return act(el, async () => {
        const res = (await api("/api/shop/buy", {
          method: "POST",
          body: { chat_id: state.chatId, code: el.dataset.code },
        })).result;
        toast(res.message || "Xarid qilindi", "ok");
        await loadGroups();
        switchView("shop");
      });
    }
    if (action === "copy-ref") {
      const link = (await api("/api/referral")).referral.link;
      try {
        await navigator.clipboard.writeText(link);
        toast("Havola nusxalandi", "ok");
      } catch (_) {
        toast("Nusxalab bo'lmadi. Havolani qo'lda belgilang.", "err");
      }
      return;
    }
    if (action === "share-ref") {
      return act(el, async () => {
        const link = (await api("/api/referral")).referral;
        const url = link.share_url || link.link;
        if (!url) return toast("Havola hali tayyor emas", "err");
        if (tg && tg.openTelegramLink) tg.openTelegramLink(url);
        else window.open(url, "_blank");
      });
    }
    if (action === "buy-premium") {
      return act(el, async () => {
        const res = await api("/api/premium/invoice", {
          method: "POST",
          body: { kind: el.dataset.kind, chat_id: state.chatId },
        });
        const url = res.invoice_url;
        if (tg && tg.openInvoice) {
          tg.openInvoice(url, (status) => {
            if (status === "paid") {
              toast("To'lov qabul qilindi! Premium faollashmoqda…", "ok");
              setTimeout(() => switchView("more"), 1400);
            } else if (status === "failed") {
              toast("To'lov amalga oshmadi", "err");
            }
          });
        } else if (tg && tg.openLink) {
          tg.openLink(url);
        } else {
          window.open(url, "_blank");
        }
      });
    }
    if (action === "xo-start") {
      return act(el, async () => {
        const res = await api("/api/xo/start", { method: "POST", body: { bet: state.xoBet, difficulty: state.xoDifficulty || 'hard' } });
        state.game = res.game;
        toast(res.resumed ? "Faol o'yin tiklandi" : "O'yin boshlandi", "ok");
        await loadGroups();
        view.innerHTML = gameHtml(res.game);
      });
    }
    if (action === "xo-cell") {
      return act(el, async () => {
        const res = await api("/api/xo/move", { method: "POST", body: { cell: Number(el.dataset.cell) } });
        state.game = res.game;
        if (res.game.status !== "playing") {
          await loadGroups();
          toast(res.game.result || "O'yin tugadi", res.game.status === "won" ? "ok" : "warn");
        }
        view.innerHTML = gameHtml(res.game);
      });
    }
    if (action === "xo-resign") {
      if (!window.confirm("Taslim bo'lasizmi? Stavka qaytarilmaydi.")) return;
      return act(el, async () => {
        const res = await api("/api/xo/resign", { method: "POST" });
        state.game = res.game;
        await loadGroups();
        toast(res.game.result || "O'yin yakunlandi", "warn");
        view.innerHTML = gameHtml(res.game);
      });
    }
  }

  // -------------------------------------------------------------------- theme
  function applyTheme() {
    let dark = false;
    try {
      dark = tg ? tg.colorScheme === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    } catch (_) { dark = false; }
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    if (tg) {
      try {
        tg.setHeaderColor(dark ? "#0f1420" : "#ffffff");
        tg.setBackgroundColor(dark ? "#0f1420" : "#ffffff");
      } catch (_) { /* ignore */ }
    }
  }

  // --------------------------------------------------------------------- boot
  function showBootError(message) {
    boot.classList.add("error");
    bootText.textContent = message;
  }

  async function bootApp() {
    applyTheme();
    try {
      if (tg) {
        tg.ready();
        tg.expand();
        tg.onEvent("themeChanged", applyTheme);
      }
      await authenticate();
      await loadConfig();
      await loadGroups();
      paintChat();
      paintFromCache();
      boot.classList.add("hidden");
      await switchView("profile");
      startTimers();
    } catch (e) {
      showBootError(e.message || "Kabinetni yuklab bo'lmadi.");
    }
  }

  // -------------------------------------------------------------------- wiring
  $("#chatBtn").addEventListener("click", openChats);
  sheet.addEventListener("click", (e) => {
    const close = e.target.closest("[data-close]");
    if (close) return closeChats();
    const row = e.target.closest("[data-chat]");
    if (row) selectChat(row.dataset.chat);
  });
  document.getElementById("nav").addEventListener("click", (e) => {
    const btn = e.target.closest(".nav__btn");
    if (!btn) return;
    haptic("light");
    switchView(btn.dataset.view);
  });
  view.addEventListener("click", (e) => {
    const el = e.target.closest("[data-act]");
    if (!el) return;
    e.preventDefault();
    Promise.resolve(onAction(el)).catch((err) => toast((err && err.message) || "Xatolik", "err"));
  });
  const adBanner = document.getElementById('adBanner');
  if (adBanner) {
    adBanner.addEventListener('click', (e) => {
      const href = adBanner.getAttribute('href');
      if (!href || href === '#') return;
      if (tg && tg.openLink) {
        e.preventDefault();
        tg.openLink(href);
      }
    });
  }
  window.addEventListener("scroll", () => {
    document.querySelector(".topbar").classList.toggle("is-scrolled", window.scrollY > 4);
  }, { passive: true });

  bootApp();
})();
