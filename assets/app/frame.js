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
    list = lighten(list);
    listRef = ref;
    store.set("lastList", ref);
    order = list.items.map((_, i) => i);
    if (S.shuffle) shuffle(order);
    else if (S.docent && !startId) prioritizeDocent();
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
  // 데이터 절약 모드·느린 회선(2G/3G)에서는 메트 원본(1~4MB) 대신 웹용 크기를 받는다
  function lighten(l) {
    const c = navigator.connection || {};
    if (!(c.saveData || /(^|-)(2g|3g)$/.test(c.effectiveType || ""))) return l;
    return Object.assign({}, l, { items: l.items.map((x) => (x.im && x.im.includes("images.metmuseum.org/") && x.im.includes("/original/")
      ? Object.assign({}, x, { im: x.im.replace("/original/", "/web-large/") }) : x)) });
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
  // 도슨트 모드: 한국어 해설이 있는 작품(s=1)을 앞으로 (순서는 그대로 유지한 채)
  function prioritizeDocent() {
    if (!list || !list.items.some((x) => x.s)) return;
    order.sort((x, y) => (list.items[y].s ? 1 : 0) - (list.items[x].s ? 1 : 0));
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
    try {
      await preload(item.im);
    } catch (e) {
      if (tries < 5 && token === showToken) return show(step || 1, tries + 1); // 깨진 이미지는 건너뜀
    }
    if (token !== showToken) return;
    slot = 1 - slot;
    const el = slides[slot], other = slides[1 - slot];
    const img = el.querySelector(".art");
    img.src = item.im;
    img.alt = `${item.t} — ${item.a}`;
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

  
  // ------------------------------------------------------------ 스마트 포컬 크롭 (인물/스토리 중심 줌 & 9:16 버티컬 대응)
  function getArtworkFocalPosition(item, imgElement) {
    if (!item) return { ox: "50%", oy: "45%" };
    const text = [
      item.t, item.title, item.title_kr, item.title_en,
      item.a, item.artist, item.artist_name_kr,
      item.category_kr, item.medium, item.desc, item.behind_story
    ].filter(Boolean).join(" ").toLowerCase();

    const portraitKeywords = [
      "초상화", "자화상", "인물화", "portrait", "self-portrait", "figure",
      "여인", "소녀", "소년", "모나리자", "신사", "귀부인", "자화", "인물", "얼굴", "헤드", "peasant",
      "woman", "girl", "boy", "lady", "man", "head", "madame"
    ];

    const isPortrait = portraitKeywords.some((kw) => text.includes(kw));
    const isWindowVertical = window.innerHeight > window.innerWidth; // 모니터 9:16 버티컬 피봇 여부

    let isImgVertical = false;
    if (imgElement && imgElement.naturalHeight && imgElement.naturalWidth) {
      isImgVertical = imgElement.naturalHeight > imgElement.naturalWidth * 1.05;
    }

    if (isPortrait) {
      // 인물화의 경우 얼굴/상반신 중심 (수직 22%~28%)으로 포컬 유지하여 머리 잘림 원천 방지
      return { ox: "50%", oy: isWindowVertical ? "22%" : "28%" };
    } else if (isImgVertical || isWindowVertical) {
      // 세로형 작품 또는 9:16 버티컬 피봇 모니터에서는 상단 32% 기준
      return { ox: "50%", oy: "32%" };
    } else {
      return { ox: "50%", oy: "48%" };
    }
  }

    function setKenBurns(el, item) {
    const r = () => (Math.random() * 2 - 1);
    const dur = Math.max(S.interval, 20) + 4;
    el.style.setProperty("--dur", dur + "s");

    const artImg = el.querySelector(".art");
    const focal = getArtworkFocalPosition(item || currentWork, artImg);

    // 인물이나 작품 중심점을 기준으로 주변부만 줌인 (중앙 단순 크롭 방지)
    const oxNum = parseFloat(focal.ox) || 50;
    const oyNum = parseFloat(focal.oy) || 45;

    // 미세한 시네마틱 드리프트 (자연스러운 캔 번스 효과)
    el.style.setProperty("--ox", (oxNum + r() * 6).toFixed(1) + "%");
    el.style.setProperty("--oy", (oyNum + r() * 6).toFixed(1) + "%");
    el.style.setProperty("--s0", (1.04).toString());
    el.style.setProperty("--s1", (1.15 + Math.random() * 0.08).toFixed(3));
    el.style.setProperty("--tx0", (r() * 1.0) + "%");
    el.style.setProperty("--ty0", (r() * 1.0) + "%");
    el.style.setProperty("--tx1", (r() * 2.0) + "%");
    el.style.setProperty("--ty1", (r() * 2.0) + "%");
  }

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
  // 이번 감상에서 이미 들려준 작가 소개 (같은 작가 작품이 이어지면 같은 문단을 반복하지 않는다)
  const heardArtists = new Set();
  /** 이 작품에서 실제로 읽을 문장. g: meta(기본 정보)·artist(작가 소개)·en(영문 원문) — 빌드가 붙인 묶음 표시 */
  function docentLines(d) {
    const all = (d && d.docent) || [];
    if (!all.length) return { lines: [], audio: null };
    // 제목·연도·소장처 3줄뿐인 작품은 도슨트를 건너뛰고 자막 없이 감상 (리포트: 템플릿 해설 3,209점)
    if (all.every((l) => l.g === "meta")) return { lines: [], audio: null };
    const key = d.artist_id || d.artist || "";
    const hasArtist = all.some((l) => l.g === "artist");
    if (hasArtist && key && heardArtists.has(key) && !d.audio) {
      const rest = all.filter((l) => l.g !== "artist");
      if (rest.every((l) => l.g === "meta")) return { lines: [], audio: null };
      return { lines: rest, audio: null };
    }
    if (hasArtist && key) heardArtists.add(key);
    return { lines: all, audio: d.audio || null };
  }
  function startDocent() {
    syncDbar();
    const { lines, audio } = docentLines(detail);
    if (!lines.length) { schedule(S.interval * 1000); syncDbar(true); return; }
    clearTimeout(timer);
    docent.stop();
    docent.load(lines, audio);
    dbar.refresh();
    setTimeout(() => { if (S.docent && playing && detail) docent.play(lines, audio); }, 1200);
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
  function syncDbar(skip) {
    const on = !skip && S.docent && detail && (detail.docent || []).some((l) => l.g !== "meta");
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
    // 작가 소개는 같은 작가 작품마다 같은 글 → 작품 해설과 구분해서 맨 아래에
    const note = d.artist_note && d.artist_note.p
      ? `<div class="artist-note"><h4>작가에 대하여 · ${esc(item.a)}</h4><p>${esc(d.artist_note.p)}</p><p class="faint small">같은 작가의 다른 작품에도 함께 나오는 작가 소개입니다.</p></div>` : "";
    const script = (d.docent || []).filter((l) => l.g !== "meta" || (d.docent || []).some((x) => x.g !== "meta"));
    const transcript = script.length && script.some((l) => l.g !== "meta")
      ? `<details class="transcript"><summary>도슨트 대본 전체 보기</summary><ol>${script.map((l) => `<li${l.l === "en" ? ' lang="en"' : ""}>${esc(l.t)}</li>`).join("")}</ol></details>` : "";
    const rightsNote = d.rights === "unverified" ? '<p class="rights-note small">ⓘ 이용조건을 확인하고 있는 외부 디지털 갤러리 자료입니다.</p>' : "";
    const meta = [d.year || item.y, d.medium, d.dims, d.museum_name].filter(Boolean).map(esc).join(" · ");
    $("#infoBody").innerHTML = `
      <h3>${esc(item.t)}</h3>
      ${d.title_en ? `<p class="faint">${esc(d.title_en)}</p>` : ""}
      <p class="muted" style="margin-top:6px">${esc(item.a)}</p>
      <p class="faint small" style="margin-top:6px">${meta}</p>
      ${rightsNote}
      ${sections || (d.desc_en ? `<h4>MUSEUM NOTE</h4><p lang="en">${esc(d.desc_en)}</p>` : '<p class="faint" style="margin-top:20px">아직 이 작품만의 해설이 없습니다.</p>')}
      ${transcript}
      ${note}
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
    const colls = f.collections || [];
    const mp = colls.find((c) => c.id === "special:masterpieces"), obj = colls.find((c) => c.id === "special:objects");
    const majors = f.museums.filter((m) => !m.minor && m.count >= 50);
    $("#listBody").innerHTML = `
      <div class="pick-group"><h4>내 재생목록 <a href="settings.html" style="float:right;font-weight:600;color:var(--accent-hover)">만들기·편집 →</a></h4>
        ${mine ? `<div class="pick-grid">${mine}</div>` : `<p class="faint small">‘내 액자’에서 원하는 테마를 골라 나만의 재생목록을 만들 수 있어요.</p>`}</div>
      <div class="pick-group"><h4>추천</h4><div class="pick-grid">
        ${card("special:highlights", "오늘의 명작", "이용조건 확인 작품 우선", (hl.items[1] || {}).th)}
        ${card("special:mix", "전체 셔플", "무작위 800점", (mix.items[0] || {}).th)}
        ${mp && mp.count ? card(mp.id, mp.name, LA.fmt(mp.count) + "점", mp.thumb) : ""}
      </div></div>
      <div class="pick-group"><h4>주제</h4><div class="pick-grid">${themes.map((t) => card("theme:" + t.id, t.name, LA.fmt(t.count) + "점", t.thumb)).join("")}</div></div>
      <div class="pick-group"><h4>미술관</h4><div class="pick-grid">${majors.map((m) => card("museum:" + m.id, m.name, LA.fmt(m.count) + "점", m.thumb)).join("")}</div></div>
      <div class="pick-group"><h4>작가</h4><div class="pick-grid">${f.artists.slice(0, 24).map((a) => card("artist:" + a.id, a.name, LA.fmt(a.count) + "점", a.thumb)).join("")}</div></div>
      ${photoThemes.length ? `<div class="pick-group"><h4>풍경 사진 액자</h4><div class="pick-grid">${photoThemes.map((t) => card("theme:" + t.id, t.name, LA.fmt(t.count) + "장", t.thumb)).join("")}</div></div>` : ""}
      ${obj && obj.count ? `<div class="pick-group"><h4>기타 컬렉션</h4><div class="pick-grid">${card(obj.id, obj.name, LA.fmt(obj.count) + "점", obj.thumb)}</div></div>` : ""}`;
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
    const on = LA.prefs.toggleFav({ i: it.i, t: it.t, a: it.a, y: it.y, th: it.th, im: it.im, m: it.m });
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

  // ------------------------------------------------------------ 오프라인 저장
  $("#btnOffline").addEventListener("click", async () => {
    const note = $("#offlineNote"), btn = $("#btnOffline");
    btn.disabled = true;
    try {
      note.textContent = "저장 준비 중…";
      const r = await LA.saveOffline(listRef, order.map((k) => list.items[k]), (p) => { note.textContent = `저장 중 ${p.done} / ${p.total}`; });
      note.textContent = `저장 완료 · ${list.title} (${Math.min(LA.OFFLINE_MAX, list.items.length)}점)` + (r.failed ? ` · ${r.failed}개는 받지 못했어요 (저장 공간·서버 상태)` : "");
    } catch (e) {
      note.textContent = e.message || "저장하지 못했어요.";
    } finally { btn.disabled = false; }
  });
  (function () {
    const o = store.get("offline");
    if (o && o.ref) $("#offlineNote").textContent = `마지막 저장: ${o.ref.startsWith("my:") ? "내 재생목록" : o.ref} · ${o.count}점 · ${new Date(o.at).toLocaleDateString("ko-KR")}`;
  })();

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
    LA.registerSW(); // 액자 주소로 바로 들어와도 오프라인 캐시가 동작하게
    $("#gateDocent").checked = S.docent;
    applySettings();
    $("#btnPlay").innerHTML = icon("pause");
    await loadList(listRef, qs("start"));
    // 시작 화면 뒤로 첫 작품을 미리 보여줌
    const first = cur();
    const el = slides[0];
    el.querySelector(".art").src = first.im;
    el.querySelector(".bg").style.backgroundImage = `url("${first.th || first.im}")`;
    el.classList.add("on");
    if (qs("autostart") === "1") { $("#gate").hidden = true; keepAwake(); show(0); }
  })();
})();
