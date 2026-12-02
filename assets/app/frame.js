/* Let's Art v2 — 디지털 액자 플레이어 */
(function () {
  "use strict";
  const { icon, esc, qs, store } = LA;
  const $ = (s) => document.querySelector(s);

  // __icon__ 자리표시자를 SVG 로 치환
  document.querySelectorAll("button, a").forEach((el) => {
    el.innerHTML = el.innerHTML.replace(/__([a-z]+)__/g, (_, n) => icon(n));
  });

  // ------------------------------------------------------------ 상태
  const DEFAULTS = { mode: "fit", interval: 30, lower: "auto", docent: false, rate: 0.9, shuffle: false, clock: false };
  const S = Object.assign({}, DEFAULTS, store.get("frame", {}));
  if (qs("mode")) S.mode = qs("mode");
  if (qs("docent") === "1") S.docent = true;
  if (qs("interval")) S.interval = Number(qs("interval")) || S.interval;
  if (qs("shuffle") === "1") S.shuffle = true;
  const save = () => store.set("frame", { mode: S.mode, interval: S.interval, lower: S.lower, docent: S.docent, rate: S.rate, shuffle: S.shuffle, clock: S.clock });

  let listRef = qs("list") || store.get("lastList", "special:highlights");
  let list = null, order = [], pos = 0, playing = true, slot = 0, currentWork = null;
  let timer = null, progT0 = 0, progDur = 0, lowerTimer = null, detail = null, showToken = 0;
  const docent = new LA.Docent({ rate: S.rate, onLine: onDocentLine, onEnd: onDocentEnd });
  // 도슨트 재생바 (컨트롤이 보일 때 함께 표시): 이 작품 해설의 총 길이·현재 위치·원하는 위치로 이동
  const dbar = new LA.DocentBar(document.getElementById("frameDbar"), docent, {
    onSeek: () => { clearTimeout(timer); }, // 사용자가 위치를 옮기면 해설이 끝날 때까지 다음 작품으로 넘어가지 않음
  });

  const slides = [...document.querySelectorAll(".slide")];
  const body = document.body;

  // ------------------------------------------------------------ 재생목록
  async function loadList(ref, startId) {
    try {
      list = await LA.list(ref);
    } catch (e) {
      ref = "special:highlights";
      list = await LA.list(ref);
    }
    listRef = ref;
    store.set("lastList", ref);
    order = list.items.map((_, i) => i);
    if (S.shuffle) shuffle(order);
    pos = 0;
    if (startId) {
      const idx = list.items.findIndex((x) => x.i === startId);
      if (idx >= 0) pos = order.indexOf(idx);
    }
    $("#btnList").textContent = list.title + " · " + LA.fmt(list.count) + "점";
    $("#gateList").textContent = list.title + " · " + LA.fmt(list.count) + "점";
    const u = new URL(location.href);
    u.searchParams.set("list", ref);
    u.searchParams.delete("start");
    history.replaceState(null, "", u);
  }
  function shuffle(a) {
    for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
    // 사진은 품질 단계(q: 0 알찬·전문 → 3 저해상도)를 지킨 채 같은 단계 안에서만 섞는다
    if (list && list.items.some((x) => x.q != null)) {
      const q = (k) => { const v = list.items[k].q; return v == null ? 0 : v; };
      a.sort((x, y) => q(x) - q(y));
    }
    return a;
  }
  const cur = () => list.items[order[pos]];

  // ------------------------------------------------------------ 이미지 표시
  function preload(src) { return new Promise((res, rej) => { const im = new Image(); im.referrerPolicy = "no-referrer"; im.onload = () => res(im); im.onerror = rej; im.src = src; }); }

  async function show(step = 0, tries = 0) {
    if (!list || !list.items.length) return;
    clearTimeout(timer);
    docent.stop();
    pos = (pos + step + order.length) % order.length;
    const token = ++showToken;
    const item = cur();
    currentWork = item;
    let pre = null;
    try {
      pre = await preload(item.im);
    } catch (e) {
      if (tries < 5 && token === showToken) return show(step || 1, tries + 1); // 깨진 이미지는 건너뜀
    }
    if (token !== showToken) return;
    slot = 1 - slot;
    const el = slides[slot], other = slides[1 - slot];
    const img = el.querySelector(".art");
    img.src = item.im;
    img.alt = `${item.t} — ${item.a}`;
    el.dataset.iw = (pre && pre.naturalWidth) || "";
    el.dataset.ih = (pre && pre.naturalHeight) || "";
    el.querySelector(".bg").style.backgroundImage = `url("${item.th || item.im}")`;
    setKenBurns(el, item);
    // 애니메이션 재시작
    img.style.animation = "none"; void img.offsetWidth; img.style.animation = "";
    el.classList.add("on");
    other.classList.remove("on");
    store.set("lastWork", { list: listRef, id: item.i, t: item.t, a: item.a, th: item.th });

    renderLower(item, null);
    detail = null;
    LA.work(item.i).then((d) => { if (token === showToken) { detail = d; renderLower(item, d); syncDbar(); if (S.docent && playing) startDocent(); } }).catch(() => {});
    if (!S.docent) schedule(S.interval * 1000);
    else schedule(Math.max(S.interval, 20) * 1000 + 60000); // 도슨트가 끝나면 onDocentEnd 가 앞당김
    // 다음 작품 미리 받기
    const nxt = list.items[order[(pos + 1) % order.length]];
    if (nxt) preload(nxt.im).catch(() => {});
  }


  // ------------------------------------------------------------ 주인공 중심 크롭 & Ken Burns
  // 예전: 제목 키워드로 '인물화면 위 28%' 같은 고정값 + 무작위 흔들림 → 전신 초상(마담 X 등)은 얼굴이 잘리고 몸통만 보였다.
  // 지금: 작품마다 이미지에서 실측한 초점(item.f: 얼굴/돌출 영역)을 기준으로
  //   · 꽉 채우기  — 화면을 채우되 얼굴(보호 상자)은 절대 자르지 않고, 얼굴은 화면 위쪽 40% 지점에
  //   · 시네마틱  — 같은 기준 + 그림의 절반 이상은 항상 보이게(나머지는 흐린 배경), 초점을 고정점으로 천천히 다가감
  //   · 전체보기  — 자르지 않음 (기존과 동일)
  function layoutSlide(el, item) {
    const img = el.querySelector(".art");
    const mode = S.mode;
    const iw = Number(el.dataset.iw) || img.naturalWidth, ih = Number(el.dataset.ih) || img.naturalHeight;
    const reset = () => {
      ["left", "top", "width", "height", "inset", "transformOrigin"].forEach((k) => (img.style[k] = ""));
      el.classList.remove("boxed");
    };
    if (mode === "fit" || !iw || !ih) { reset(); return null; }
    const W = el.clientWidth || innerWidth, H = el.clientHeight || innerHeight;
    const fc = LA.focalOf(item, iw / ih);
    const L = LA.cropLayout(iw, ih, W, H, fc, mode === "cinematic" ? "cinematic" : "cover");
    img.style.inset = "auto";
    img.style.left = L.left.toFixed(1) + "px";
    img.style.top = L.top.toFixed(1) + "px";
    img.style.width = L.w.toFixed(1) + "px";
    img.style.height = L.h.toFixed(1) + "px";
    img.style.transformOrigin = `${L.fx.toFixed(1)}px ${L.fy.toFixed(1)}px`;
    el.classList.toggle("boxed", !L.covers); // 화면을 다 채우지 않으면 흐린 배경을 깐다
    return L;
  }

  function setKenBurns(el, item) {
    const dur = Math.max(S.interval, 20) + 4;
    el.style.setProperty("--dur", dur + "s");
    const L = layoutSlide(el, item || currentWork);
    // 초점(얼굴·주제)을 고정점으로 확대 → 주인공 쪽으로 다가가고, 보호 상자는 끝까지 화면 안에 남는다
    const zmax = L ? L.zmax : 1.12;
    const s1 = Math.max(1.0, Math.min(zmax, 1.08 + Math.random() * 0.06));
    el.style.setProperty("--s0", "1");
    el.style.setProperty("--s1", s1.toFixed(3));
  }
  addEventListener("resize", () => { clearTimeout(layoutSlide.t); layoutSlide.t = setTimeout(() => { if (currentWork) layoutSlide(slides[slot], currentWork); }, 150); });

  // ------------------------------------------------------------ 로어서드
  function renderLower(item, d) {
    $("#lTitle").textContent = item.t;
    $("#lTitle").classList.toggle("long", (item.t || "").length > 34);
    const sub = d && d.title_en && d.title_en !== item.t ? ` · ${d.title_en}` : "";
    $("#lArtist").textContent = (item.a || "") + sub;
    $("#lMuseum").textContent = d && d.kind === "photo" ? "PHOTO · " + (d.source_label || "") : (d && d.museum_name) || item.m || "";
    $("#lYear").textContent = item.y ? String(item.y) : "";
    const cap = $("#lCaption");
    if (!cap.classList.contains("speaking")) cap.textContent = d ? d.caption || "" : "";
    // 사진은 작가·라이선스 표기가 이용 조건이라 로어서드를 숨겨도 오른쪽 아래에 작게 남긴다
    $("#credit").textContent = d && d.kind === "photo" ? d.credit : "";
    syncFav();
    showLower(true);
  }
  function showLower(fresh) {
    const lw = $("#lower");
    clearTimeout(lowerTimer);
    if (S.lower === "off" && !(S.docent && docent.state === "playing")) { lw.classList.remove("show"); return; }
    lw.classList.add("show");
    if (S.lower === "auto" && fresh && !S.docent) lowerTimer = setTimeout(() => lw.classList.remove("show"), 10000);
  }

  // ------------------------------------------------------------ 도슨트
  function startDocent() {
    syncDbar();
    if (!detail || !detail.docent || !detail.docent.length) { schedule(S.interval * 1000); return; }
    clearTimeout(timer);
    docent.stop();
    docent.load(detail.docent, detail.audio || null);
    dbar.refresh();
    setTimeout(() => { if (S.docent && playing && detail) docent.play(detail.docent, detail.audio || null); }, 1200);
  }
  function onDocentLine(i, line) {
    const cap = $("#lCaption");
    if (!line) { cap.classList.remove("speaking"); cap.textContent = (detail && detail.caption) || ""; return; }
    cap.classList.add("speaking");
    cap.textContent = line.t;
    $("#lower").classList.add("show");
  }
  function onDocentEnd() {
    if (!playing) return;
    if (S.lower === "auto") lowerTimer = setTimeout(() => $("#lower").classList.remove("show"), 4000);
    schedule(6000); // 해설이 끝나면 잠시 감상 후 다음 작품
  }

  // ------------------------------------------------------------ 타이머 & 진행바
  function schedule(ms) {
    clearTimeout(timer);
    progT0 = performance.now(); progDur = ms;
    if (playing) timer = setTimeout(() => show(1), ms);
  }
  (function tick() {
    const p = $("#progress");
    if (playing && progDur) p.style.width = Math.min(100, ((performance.now() - progT0) / progDur) * 100) + "%";
    requestAnimationFrame(tick);
  })();

  function setPlaying(v) {
    playing = v;
    $("#btnPlay").innerHTML = icon(v ? "pause" : "play");
    $("#btnPlay").setAttribute("aria-label", v ? "일시정지" : "재생");
    if (v) {
      if (S.docent && docent.state === "paused") docent.resume();
      else if (S.docent && detail && docent.state === "idle") startDocent();
      else schedule(Math.max(4000, progDur - (performance.now() - progT0)));
      if (bgmOn) bgm.play().catch(() => {});
    } else {
      clearTimeout(timer);
      docent.pause();
      bgm.pause();
    }
  }

  // ------------------------------------------------------------ UI 상태 반영
  const MODES = { fit: ["fit", "전체보기"], cinematic: ["cinema", "시네마틱"], fill: ["expand", "꽉 채우기"] };
  function syncDbar() {
    const on = S.docent && detail && (detail.docent || []).length;
    document.getElementById("frameDbar").hidden = !on;
    body.classList.toggle("docent-on", !!on);
  }
  function applySettings() {
    body.classList.remove("mode-fit", "mode-fill", "mode-cinematic");
    body.classList.add("mode-" + S.mode);
    $("#modeIcon").innerHTML = icon(MODES[S.mode][0]);
    $("#modeLabel").textContent = MODES[S.mode][1];
    $("#btnDocent").setAttribute("aria-pressed", String(S.docent));
    syncDbar();
    $("#clock").hidden = !S.clock;
    docent.rate = S.rate;
    document.querySelectorAll(".seg").forEach((g) => {
      const k = g.dataset.key;
      g.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(String(S[k]) === b.dataset.v)));
    });
    document.querySelectorAll("input[data-key]").forEach((i) => (i.checked = !!S[i.dataset.key]));
    save();
  }
  function toast(msg) { const t = document.createElement("div"); t.className = "toast"; t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 1700); }

  // ------------------------------------------------------------ 컨트롤 자동 숨김
  let idleT = null;
  function wake() {
    $("#chrome").classList.add("show");
    body.classList.add("chrome-on");
    body.classList.remove("idle");
    clearTimeout(idleT);
    idleT = setTimeout(() => { if (!document.querySelector(".sheet:not([hidden])")) { $("#chrome").classList.remove("show"); body.classList.remove("chrome-on"); body.classList.add("idle"); } }, 3200);
  }
  ["mousemove", "pointerdown", "keydown"].forEach((e) => addEventListener(e, wake, { passive: true }));

  // ------------------------------------------------------------ 전체화면 & 화면 꺼짐 방지
  function enterFs() {
    const el = document.documentElement;
    const fn = el.requestFullscreen || el.webkitRequestFullscreen;
    if (fn && !document.fullscreenElement) { try { const r = fn.call(el); if (r && r.catch) r.catch(() => {}); } catch (e) { /* iOS 사파리 미지원 */ } }
  }
  function toggleFs() {
    if (document.fullscreenElement || document.webkitFullscreenElement) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    else enterFs();
  }
  document.addEventListener("fullscreenchange", () => { $("#btnFs").innerHTML = icon(document.fullscreenElement ? "shrink" : "expand"); });
  let wakeLock = null;
  async function keepAwake() {
    try { if ("wakeLock" in navigator) { wakeLock = await navigator.wakeLock.request("screen"); } } catch (e) { /* 미지원 */ }
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && $("#gate").hidden) keepAwake(); });

  // ------------------------------------------------------------ 패널
  function openSheet(id) {
    document.querySelectorAll(".sheet").forEach((s) => (s.hidden = s.id !== id));
    wake();
  }
  function closeSheets() { document.querySelectorAll(".sheet").forEach((s) => (s.hidden = true)); }
  document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", closeSheets));

  function renderInfo() {
    const item = cur();
    currentWork = item;
    const d = detail || {};
    const sections = (d.body || []).map((b) => `<h4>${esc(b.h)}</h4><p>${esc(b.p)}</p>`).join("");
    const meta = [d.year || item.y, d.medium, d.dims, d.museum_name].filter(Boolean).map(esc).join(" · ");
    $("#infoBody").innerHTML = `
      <h3>${esc(item.t)}</h3>
      ${d.title_en ? `<p class="faint">${esc(d.title_en)}</p>` : ""}
      <p class="muted" style="margin-top:6px">${esc(item.a)}</p>
      <p class="faint small" style="margin-top:6px">${meta}</p>
      ${sections || (d.desc_en ? `<h4>MUSEUM NOTE</h4><p lang="en">${esc(d.desc_en)}</p>` : '<p class="faint" style="margin-top:20px">아직 한국어 해설이 없는 작품입니다.</p>')}
      <p style="margin-top:24px"><a class="btn btn-ghost btn-sm" href="${LA.workUrl(item.i, listRef)}">작품 상세 보기 ${icon("arrow")}</a></p>`;
  }

  async function renderListPicker() {
    const [f, hl, mix] = await Promise.all([LA.facets(), LA.list("special:highlights"), LA.list("special:mix")]);
    const P = LA.prefs.get();
    const card = (ref, title, sub, th) => `<button class="pick ${ref === listRef ? "is-current" : ""}" data-ref="${esc(ref)}">${LA.img(th, "")}<span>${esc(title)}<small>${esc(sub)}</small></span></button>`;
    const month = new Date().getMonth() + 1;
    const seasonal = month === 12 ? ["christmas", "winter"] : month <= 2 ? ["winter"] : month <= 5 ? ["spring"] : month <= 8 ? ["summer", "sea"] : ["autumn"];
    const themes = [...f.themes].filter((t) => t.group !== "photo").sort((a, b) => seasonal.includes(b.id) - seasonal.includes(a.id));
    const photoThemes = f.themes.filter((t) => t.group === "photo");
    const mine = P.playlists.map((pl) => card("my:" + pl.id, pl.name, `${pl.sources.length}개 테마`, "")).join("")
      + (P.favorites.length ? card("special:favorites", "즐겨찾기", `${P.favorites.length}점`, P.favorites[0].th) : "");
    $("#listBody").innerHTML = `
      <div class="pick-group"><h4>내 재생목록 <a href="settings.html" style="float:right;font-weight:600;color:var(--accent-hover)">만들기·편집 →</a></h4>
        ${mine ? `<div class="pick-grid">${mine}</div>` : `<p class="faint small">‘내 액자’에서 원하는 테마를 골라 나만의 재생목록을 만들 수 있어요.</p>`}</div>
      ${photoThemes.length ? `<div class="pick-group"><h4>사진 갤러리</h4><div class="pick-grid">${photoThemes.map((t) => card("theme:" + t.id, t.name, LA.fmt(t.count) + "장", t.thumb)).join("")}</div></div>` : ""}
      <div class="pick-group"><h4>추천</h4><div class="pick-grid">
        ${card("special:highlights", "오늘의 명작", "한국어 해설 중심", (hl.items[1] || {}).th)}
        ${card("special:mix", "전체 셔플", "무작위 800점", (mix.items[0] || {}).th)}
      </div></div>
      <div class="pick-group"><h4>주제</h4><div class="pick-grid">${themes.map((t) => card("theme:" + t.id, t.name, LA.fmt(t.count) + "점", t.thumb)).join("")}</div></div>
      <div class="pick-group"><h4>미술관</h4><div class="pick-grid">${f.museums.map((m) => card("museum:" + m.id, m.name, LA.fmt(m.count) + "점", m.thumb)).join("")}</div></div>
      <div class="pick-group"><h4>작가</h4><div class="pick-grid">${f.artists.slice(0, 24).map((a) => card("artist:" + a.id, a.name, LA.fmt(a.count) + "점", a.thumb)).join("")}</div></div>`;
    $("#listBody").querySelectorAll(".pick").forEach((b) => b.addEventListener("click", async () => {
      closeSheets();
      await loadList(b.dataset.ref);
      show(0);
    }));
  }

  // ------------------------------------------------------------ 즐겨찾기
  function syncFav() {
    const it = list && list.items[order[pos]];
    const on = !!it && LA.prefs.isFav(it.i);
    $("#btnFav").setAttribute("aria-pressed", String(on));
    $("#btnFav").setAttribute("aria-label", on ? "즐겨찾기 해제" : "즐겨찾기");
  }
  $("#btnFav").addEventListener("click", () => {
    const it = cur(); if (!it) return;
    const on = LA.prefs.toggleFav(Object.assign({ i: it.i, t: it.t, a: it.a, y: it.y, th: it.th, im: it.im, m: it.m }, it.f ? { f: it.f } : {}));
    syncFav(); toast(on ? "즐겨찾기에 담았어요" : "즐겨찾기에서 뺐어요");
  });

  // ------------------------------------------------------------ 배경음악 (내 액자 설정)
  const bgm = new Audio();
  bgm.preload = "auto";
  let bgmQueue = [], bgmIdx = 0, bgmOn = false, bgmUrl = null;
  async function bgmLoad() { bgmQueue = await LA.musicQueue(); bgmIdx = 0; }
  async function bgmPlayCurrent() {
    if (!bgmQueue.length) return;
    const t = bgmQueue[bgmIdx % bgmQueue.length];
    if (bgmUrl) { URL.revokeObjectURL(bgmUrl); bgmUrl = null; }
    bgm.src = t.local ? (bgmUrl = await LA.localMusic.url(t.local)) : t.src;
    bgm.play().catch(() => {});
  }
  bgm.addEventListener("ended", () => { bgmIdx++; bgmPlayCurrent(); });
  bgm.addEventListener("error", () => { if (bgmOn && bgmQueue.length > 1) { bgmIdx++; bgmPlayCurrent(); } });
  async function setBgm(on, silent) {
    bgmOn = on;
    $("#btnMusic").setAttribute("aria-pressed", String(on));
    if (on) {
      if (!bgmQueue.length) await bgmLoad();
      if (!bgmQueue.length) { toast("고른 음악이 없어요 · 내 액자에서 음악을 골라 주세요"); bgmOn = false; $("#btnMusic").setAttribute("aria-pressed", "false"); return; }
      if (bgm.src) bgm.play().catch(() => {}); else bgmPlayCurrent();
    } else bgm.pause();
    LA.prefs.update((p) => { p.music.enabled = on; });
    if (!silent) toast(on ? "배경음악 켜짐" : "배경음악 꺼짐");
  }
  // 도슨트가 말하는 동안 음악을 천천히 줄였다가, 끝나면 다시 올린다
  setInterval(() => {
    const m = LA.prefs.get().music;
    const target = m.volume * (m.duck && S.docent && docent.state === "playing" ? 0.25 : 1);
    bgm.volume = Math.max(0, Math.min(1, bgm.volume + (target - bgm.volume) * 0.25));
  }, 120);
  $("#btnMusic").addEventListener("click", () => setBgm(!bgmOn));

  // ------------------------------------------------------------ 이벤트
  $("#btnNext").addEventListener("click", () => show(1));
  $("#btnPrev").addEventListener("click", () => show(-1));
  $("#btnPlay").addEventListener("click", () => setPlaying(!playing));
  $("#btnFs").addEventListener("click", toggleFs);
  $("#btnMode").addEventListener("click", () => {
    const k = Object.keys(MODES); S.mode = k[(k.indexOf(S.mode) + 1) % k.length]; applySettings(); setKenBurns(slides[slot]); toast(MODES[S.mode][1]);
  });
  $("#btnDocent").addEventListener("click", toggleDocent);
  function toggleDocent() {
    S.docent = !S.docent;
    LA.Docent.unlock();
    applySettings();
    toast(S.docent ? "음성 도슨트 켜짐" : "음성 도슨트 꺼짐");
    if (S.docent) startDocent(); else { docent.stop(); onDocentLine(-1, null); schedule(S.interval * 1000); showLower(true); }
  }
  $("#btnInfo").addEventListener("click", () => { renderInfo(); openSheet("infoPanel"); });
  $("#btnSettings").addEventListener("click", () => openSheet("settingsPanel"));
  $("#btnList").addEventListener("click", () => { renderListPicker(); openSheet("listPanel"); });
  document.querySelectorAll(".seg").forEach((g) => g.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    const k = g.dataset.key; const v = b.dataset.v;
    S[k] = isNaN(Number(v)) ? v : Number(v);
    applySettings();
    if (k === "interval" && !S.docent) schedule(S.interval * 1000);
    if (k === "mode") setKenBurns(slides[slot], currentWork);
    if (k === "lower") showLower(true);
  }));
  document.querySelectorAll("input[data-key]").forEach((i) => i.addEventListener("change", () => {
    S[i.dataset.key] = i.checked; applySettings();
    if (i.dataset.key === "shuffle") { const c = order[pos]; order = list.items.map((_, j) => j); if (S.shuffle) shuffle(order); pos = order.indexOf(c); }
  }));

  addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea")) return;
    const k = e.key;
    if (k === "ArrowRight" || k === "PageDown") show(1);
    else if (k === "ArrowLeft" || k === "PageUp") show(-1);
    else if (k === " " || k === "Enter" && $("#gate").hidden) { e.preventDefault(); setPlaying(!playing); }
    else if (k === "d" || k === "D") toggleDocent();
    else if (k === "m" || k === "M") $("#btnMode").click();
    else if (k === "i" || k === "I") $("#btnInfo").click();
    else if (k === "f" || k === "F") toggleFs();
    else if (k === "Escape") closeSheets();
  });
  // 스와이프
  let tx = null;
  $("#stage").addEventListener("touchstart", (e) => { tx = e.touches[0].clientX; }, { passive: true });
  $("#stage").addEventListener("touchend", (e) => {
    if (tx == null) return;
    const dx = e.changedTouches[0].clientX - tx; tx = null;
    if (Math.abs(dx) > 60) show(dx < 0 ? 1 : -1);
  });

  // 시계
  setInterval(() => { if (S.clock) $("#clock").textContent = new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" }); }, 1000);

  // 음성 안내
  setTimeout(() => {
    $("#voiceNote").textContent = !LA.Docent.supported ? "이 브라우저는 음성 합성을 지원하지 않아 자막만 표시합니다."
      : LA.Docent.hasVoice("ko") ? "기기의 한국어 음성으로 읽어 드립니다." : "한국어 음성이 설치되어 있지 않으면 자막만 표시됩니다.";
  }, 800);

  // ------------------------------------------------------------ 시작
  function begin() {
    S.docent = $("#gateDocent").checked;
    LA.Docent.unlock();
    enterFs();
    keepAwake();
    $("#gate").hidden = true;
    applySettings();
    setPlaying(true);
    show(0);
    wake();
    if (LA.prefs.get().music.enabled) setBgm(true, true); // 사용자 탭 안에서 시작해야 자동 재생이 허용된다
  }
  $("#gateStart").addEventListener("click", begin);

  (async function init() {
    $("#gateDocent").checked = S.docent;
    applySettings();
    $("#btnPlay").innerHTML = icon("pause");
    await loadList(listRef, qs("start"));
    // 시작 화면 뒤로 첫 작품을 미리 보여줌
    const first = cur();
    const el = slides[0];
    const firstImg = el.querySelector(".art");
    firstImg.onload = () => { if (!currentWork) { el.dataset.iw = firstImg.naturalWidth; el.dataset.ih = firstImg.naturalHeight; layoutSlide(el, first); } };
    firstImg.src = first.im;
    el.querySelector(".bg").style.backgroundImage = `url("${first.th || first.im}")`;
    el.classList.add("on");
    if (qs("autostart") === "1") { $("#gate").hidden = true; keepAwake(); show(0); }
  })();
})();
