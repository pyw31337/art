/* 렛츠아트 액자모드 v2 — 설정 화면 + 플레이어
   - 설정: 무엇을(테마·미술관·작가·무드·시대·내 컬렉션) · 음악(추천·내 파일·없음, 도슨트 중 볼륨) · 방향(가로/세로 피봇) · 보기(작품 전체/시네마틱)
   - 플레이어: 로어서드 · 도슨트 자막 · 챕터/문장 눈금 재생바 · 드래그 이동 · A–B 구간 반복 · 문장 반복 · 포커스 스크립트 서랍
   - 유지: 초점 크롭(focal), 매트·조용한 캡션·TV 큰 글씨·야간·바로 시작, 즐겨찾기, 배경음악 더킹, 오프라인 저장, 화면 꺼짐 방지 */
(function () {
  "use strict";
  const { icon, esc, qs, store, fmt } = LA;
  const $ = (s) => document.querySelector(s);
  const P = $("#player"), R = $("#rotor"), body = document.body;
  document.querySelectorAll("button, a, label").forEach((el) => { if (el.innerHTML.includes("__")) el.innerHTML = el.innerHTML.replace(/__([a-z]+)__/g, (_, n) => icon(n)); });

  // ============================================================ 설정값
  const DEFAULTS = { mode: "fit", dur: "docent", interval: 180, lower: "auto", docent: true, voice: "voice", rate: 1, order: "shuffle", orderBase: "list", docFirst: true,
    clock: false, caption: "classic", mat: "off", bigText: false, night: false, autostart: false, descOpen: false, orient: "", auto: true, flip: 0, rotate: 90, musicSrc: "pick" };
  const saved = store.get("frame", {});
  if (!(saved.v >= 3)) { // 예전 설정(v2) 옮기기
    if (saved.shuffle) saved.order = "shuffle";
    if (saved.interval && !saved.dur) saved.dur = saved.docent ? "docent" : saved.interval;
    if (saved.mode === "fill") saved.mode = "cinematic";
  }
  // v4: 재생 순서의 기본이 '셔플'로 바뀜 — 예전에 기본값(추천순)으로 저장돼 있던 사람도 셔플로 (직접 고른 연대순·작가별은 그대로)
  if (!(saved.v >= 4) && (!saved.order || saved.order === "list")) saved.order = "shuffle";
  const S = Object.assign({}, DEFAULTS, saved);
  if (qs("mode")) S.mode = qs("mode") === "fill" ? "fill" : qs("mode") === "cinematic" ? "cinematic" : "fit";
  if (qs("docent") === "1") { S.docent = true; if (S.voice === "off") S.voice = "voice"; }
  if (qs("interval")) S.dur = Number(qs("interval")) || S.dur;
  if (qs("shuffle") === "1") S.order = "shuffle";
  else if (qs("shuffle") === "0" && S.order === "shuffle") S.order = S.orderBase && S.orderBase !== "shuffle" ? S.orderBase : "list";
  // v5: 화면 방향 '자동 감지'(기기·모니터 피봇을 따라감) · 180° 뒤집기. 예전에 직접 골라 둔 방향(화면과 다른 방향 + 회전)은 그대로 둔다
  if (!(saved.v >= 5)) S.auto = !saved.orient || (saved.orient === "portrait") === (innerHeight > innerWidth);
  if (qs("orient")) { S.orient = qs("orient") === "portrait" ? "portrait" : "landscape"; S.auto = false; }
  if (qs("flip")) S.flip = qs("flip") === "1" ? 1 : 0;
  if (!S.orient) S.orient = innerHeight > innerWidth ? "portrait" : "landscape";
  const GO = qs("go") === "1" || qs("autostart") === "1", START = qs("start");
  const recMusic = qs("music"); // 무드가 고른 곡 (첫 곡으로)
  if (recMusic && recMusic !== "off") S.musicSrc = "pick";
  if (recMusic === "off") S.musicSrc = "off";
  const save = () => store.set("frame", Object.assign({}, S, { v: 5 }));

  // 예전 주소 ?genre=sculpture 는 조각 테마로 연다
  const SCULPT_REF = "theme:g-sculpture";
  let listRef = qs("list") || (qs("genre") === "sculpture" ? SCULPT_REF : store.get("lastList", "special:highlights"));
  let list = null, order = [], pos = 0, playing = false, slot = 0, currentWork = null, detail = null, showToken = 0;
  let isWallMode = false;  // 배경화면(wallpaper) 목록 — 꽉 채우기·도슨트 없음으로 자동 전환
  // 배경화면은 저장된 보기 방식이 '작품 전체(fit)'여도 화면을 꽉 채워(fill) 보여 준다. 시네마틱은 그대로 존중.
  const effMode = () => (isWallMode && S.mode === "fit" ? "fill" : S.mode);
  let timer = null, progT0 = 0, progDur = 0, workT0 = 0, lowerTimer = null, started = false;
  let lines = [], chapters = [], tl = null, scriptOn = false, sentenceLoop = false, abState = 0, abA = null;
  const fd = (ms) => LA.fmtDur((ms || 0) / 1000);
  const MODE_NAME = { fit: "작품 전체", cinematic: "시네마틱 줌인", fill: "꽉 채우기" };

  // ============================================================ 도슨트
  const docent = new LA.Docent({ rate: S.rate, textOnly: S.voice === "text", onLine: onDocentLine, onEnd: onDocentEnd, onState: onDocentState, onLoop: (n) => syncLoopUI(n) });

  // ============================================================ 데이터 · 재생목록
  function lighten(l) {
    const c = navigator.connection || {};
    if (!(c.saveData || /(^|-)(2g|3g)$/.test(c.effectiveType || ""))) return l;
    return Object.assign({}, l, { items: l.items.map((x) => (x.im && x.im.includes("images.metmuseum.org/") && x.im.includes("/original/") ? Object.assign({}, x, { im: x.im.replace("/original/", "/web-large/") }) : x)) });
  }
  const yearOf = (x) => { const m = String(x.y || "").match(/\d{3,4}/); return m ? Number(m[0]) : 9999; };
  function buildOrder(startId) {
    const items = list.items;
    order = items.map((_, i) => i);
    if (S.order === "shuffle") {
      for (let i = order.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [order[i], order[j]] = [order[j], order[i]]; }
      if (items.some((x) => x.q != null)) order.sort((a, b) => (items[a].q || 0) - (items[b].q || 0)); // 사진은 품질 단계 안에서만 섞기
    } else if (S.order === "chrono") order.sort((a, b) => yearOf(items[a]) - yearOf(items[b]));
    else if (S.order === "artist") order.sort((a, b) => String(items[a].a || "").localeCompare(String(items[b].a || ""), "ko") || yearOf(items[a]) - yearOf(items[b]));
    if (S.docFirst && S.docent && items.some((x) => x.s)) order.sort((a, b) => (items[b].s ? 1 : 0) - (items[a].s ? 1 : 0)); // 안정 정렬 → 묶음 안 순서 유지
    pos = 0;
    if (startId) { const k = items.findIndex((x) => x.i === startId); if (k >= 0) pos = Math.max(0, order.indexOf(k)); }
  }
  // 요청한 목록을 못 가져오면 이유와 다시 시도를 보여준다. 조용히 다른 목록으로
  // 바꾸지 않는다 — 원래 요청(list 파라미터·lastList)을 그대로 둬야
  // 다시 시도했을 때 사용자가 고른 목록으로 돌아갈 수 있다.
  function showListError(ref) {
    document.querySelectorAll("#setup .la-error").forEach((el) => el.remove());
    const grid = $("#srcGrid");
    if (grid) grid.insertAdjacentHTML("beforebegin", LA.errorBox("요청한 재생목록을 불러오지 못했습니다"));
    const sel = $("#selList");
    if (sel) sel.textContent = "목록을 불러오지 못했어요";
  }
  async function loadList(ref, startId) {
    let loaded = null, failed = false;
    try { loaded = await LA.list(ref); } catch (e) { failed = true; }
    if (!failed && (!loaded || !loaded.items || !loaded.items.length)) failed = true;
    if (failed) {
      list = null;
      listRef = ref;
      showListError(ref);
      return null;
    }
    list = lighten(loaded);
    listRef = ref;
    isWallMode = !!(list.meta && list.meta.wallpaper);
    // 한 점짜리 재생목록(사진 상세 → 액자)은 '마지막 목록'으로 남기지 않는다.
    // 남기면 다음에 액자모드를 열었을 때 그 사진 혼자만 다시 걸린다.
    if (String(ref).indexOf("work:") !== 0) store.set("lastList", ref);
    buildOrder(startId);
    const u = new URL(location.href);
    u.searchParams.set("list", ref);
    ["start", "go", "music", "docent", "mode", "orient", "autostart"].forEach((k) => u.searchParams.delete(k));
    history.replaceState(null, "", u);
    return list;
  }
  const cur = () => list.items[order[pos]];
  /** 재생 순서를 다시 짠다 — 지금 걸린 작품은 그대로 두고 그 뒤 순서만 바뀐다 */
  function reorder() {
    if (!list) return;
    buildOrder(cur() && cur().i);
    if (started) { renderNext(); preloadAround(); if (!$("#listPanel").hidden) plRender(true); }
  }
  /** 셔플 켬/끔. 끄면 마지막으로 고른 순서(기본 추천순)로 돌아간다 */
  function setShuffle(on) {
    if (on) S.order = "shuffle";
    else if (S.order === "shuffle") S.order = S.orderBase && S.orderBase !== "shuffle" ? S.orderBase : "list";
    reorder();
    if (started) { applySettings(); toast(on ? "셔플 켬 · 순서를 새로 섞었어요" : "셔플 끔 · " + ({ list: "추천순", chrono: "연대순", artist: "작가별" }[S.order] || "추천순") + "으로 재생해요"); }
  }
  const listTitle = () => (list && (list.title || (list.meta && list.meta.name))) || "재생목록";

  // ============================================================ 1) 설정 화면
  let F = null, ERAS = null, srcTab = "theme", srcAll = false, startIdForSetup = START;
  // 작가 목록(facets-artists, gzip 약 540KB)은 '작가' 탭이나 검색을 쓸 때만 받는다 — 액자 첫 화면은 facets-core(gzip 약 45KB)만.
  let artistsP = null, artistsLoaded = false;
  function loadArtists() {
    if (artistsLoaded) return Promise.resolve((F && F.artists) || []);
    if (!artistsP) artistsP = LA.facetsArtists().then((a) => { F.artists = a || []; artistsLoaded = true; return F.artists; }).catch((e) => { artistsP = null; throw e; });
    return artistsP;
  }
  let pickedMood = recMusic ? LA.MOODS.find((m) => m.music === recMusic) || { music: recMusic } : null;
  const TABS = [["theme", "테마"], ["museum", "미술관"], ["artist", "작가"], ["mood", "무드"], ["era", "시대"], ["mine", "내 컬렉션"]];
  function refTab(ref) {
    const t = String(ref).split(":")[0];
    return t === "theme" || t === "museum" || t === "artist" || t === "era" ? t : "mine";
  }
  const R2T = "https://pub-685f237e5a544431bee558c5b29f3291.r2.dev/featured/thumbs/";
  function srcCards(tab) {
    const pf = LA.prefs.get();
    if (tab === "theme") {
      const season = LA.seasonNow();
      return [...F.themes].sort((a, b) => (b.id === season) - (a.id === season) || (b.id === "g-sculpture") - (a.id === "g-sculpture")
        || (a.group === "wallpaper") - (b.group === "wallpaper") || (a.group === "photo") - (b.group === "photo") || b.count - a.count)
        .map((t) => ({ ref: "theme:" + t.id, name: t.name + (t.group === "wallpaper" ? " · 배경화면" : t.group === "photo" ? " · 사진" : ""), c: fmt(t.count) + ((t.group === "photo" || t.group === "wallpaper") ? "장" : "점"), th: t.thumb || t.cover, f: t.f, fb: [t.cover] }));
    }
    if (tab === "museum") return F.museums.map((m) => ({ ref: "museum:" + m.id, name: m.name.replace(/\s*\(.*\)$/, ""), c: fmt(m.count) + "점", th: m.thumb || m.cover, f: m.f, fb: [m.cover] }));
    if (tab === "artist") return (F.artists || []).map((a) => ({ ref: "artist:" + a.id, name: a.name, c: fmt(a.count) + "점", th: a.thumb || a.avatar, f: a.f, fb: [a.avatar] }));
    if (tab === "era") return ((ERAS && ERAS.eras) || []).map((e) => ({ ref: "era:" + e.id, name: e.name, c: `${e.period || `${e.from}–${e.to}`} · ${fmt(e.count)}점`, th: e.thumb || e.cover, f: e.f, fb: [e.cover] }));
    if (tab === "mood") {
      const now = LA.moodNow().id;
      return LA.MOODS.map((m) => { const t = F.themes.find((x) => "theme:" + x.id === m.list) || {}; return { ref: m.list, name: m.name, c: `${m.time} · ♪ ${LA.musicShort(m.music)}`, th: m.cover || t.thumb, mood: m, now: m.id === now }; });
    }
    const out = [];
    pf.playlists.forEach((pl) => out.push({ ref: "my:" + pl.id, name: pl.name, c: `${pl.sources.length}개 묶음`, th: "" }));
    if (pf.favorites.length) out.push({ ref: "special:favorites", name: "즐겨찾기", c: fmt(pf.favorites.length) + "점", th: pf.favorites[0].th });
    out.push({ ref: "special:docent", name: "도슨트 하이라이트", c: "음성·자막 해설", th: R2T + "art_mona_lisa.webp" });
    out.push({ ref: "special:highlights", name: "오늘의 명작", c: "매일 바뀌는 대표작", th: R2T + "art_starry_night.webp" });
    (F.collections || []).forEach((c) => out.push({ ref: c.id, name: c.name, c: fmt(c.count) + "점", th: c.thumb }));
    out.push({ ref: "special:mix", name: "전체 셔플", c: "무작위 800점", th: R2T + "art_klimt_the_kiss.webp" });
    return out;
  }
  function renderTabs() {
    $("#srcTabs").innerHTML = TABS.filter(([k]) => k !== "era" || (ERAS && ERAS.eras && ERAS.eras.length))
      .map(([k, n]) => `<button type="button" role="tab" data-t="${k}" aria-selected="${k === srcTab}">${n}</button>`).join("");
  }
  let srcQ = "", srcSearchTok = 0;
  const norm = (x) => String(x || "").toLowerCase().normalize("NFKC").replace(/[\s·・,.'"()\-–—]/g, "");
  const TAB_NAME = Object.fromEntries(TABS);
  function cardMatch(c, q) {
    const extra = c.ref.startsWith("artist:") ? (F.artists.find((a) => "artist:" + a.id === c.ref) || {}).name_en
      : c.ref.startsWith("museum:") ? [(F.museums.find((m) => "museum:" + m.id === c.ref) || {}).name_en, (F.museums.find((m) => "museum:" + m.id === c.ref) || {}).city].join(" ")
      : c.ref.startsWith("theme:") ? (F.themes.find((t) => "theme:" + t.id === c.ref) || {}).desc : "";
    const hay = norm(c.name + " " + (extra || "") + " " + (c.mood ? c.mood.name + c.mood.time : ""));
    return hay.includes(q);
  }
  function scHTML(c, tag) {
    return `<button type="button" class="sc" role="option" data-ref="${esc(c.ref)}" aria-selected="${c.ref === listRef}"${c.mood ? ` data-mood="${c.mood.id}"` : ""}>
        <span class="im">${c.th ? LA.img(c.th, "", "", "", { w: 220, f: c.f, fb: c.fb }) : ""}${c.now ? '<span class="mood-n">지금</span>' : ""}${tag ? `<span class="tag">${esc(tag)}</span>` : ""}</span><b>${esc(c.name)}</b><span class="c">${esc(c.c)}</span></button>`;
  }
  function renderSrc() {
    const grid = $("#srcGrid"), more = $("#srcMore");
    const q = norm(srcQ);
    if (q && !artistsLoaded) loadArtists().then(() => { if (srcQ) renderSrc(); }).catch(() => {});  // 검색은 작가도 찾는다 — 아직 안 받았으면 받은 뒤 다시 그린다
    if (q) { // 검색: 지금 탭에서 거르고, 다른 탭에서 맞는 것도 함께
      const here = srcCards(srcTab).filter((c) => cardMatch(c, q));
      const others = TABS.filter(([k]) => k !== srcTab && (k !== "era" || (ERAS && ERAS.eras && ERAS.eras.length)))
        .map(([k, n]) => ({ k, n, cards: srcCards(k).filter((c) => cardMatch(c, q)) })).filter((g) => g.cards.length);
      let h = here.length ? `<p class="src-h">${esc(TAB_NAME[srcTab])}에서 <small>${fmt(here.length)}개</small></p>` + here.slice(0, srcAll ? 200 : 12).map((c) => scHTML(c)).join("")
        : `<p class="src-h">${esc(TAB_NAME[srcTab])}에는 ‘${esc(srcQ)}’와 맞는 묶음이 없어요</p>`;
      others.forEach((g) => { h += `<p class="src-h">${esc(g.n)}에서 <small>${fmt(g.cards.length)}개</small>${g.cards.length > 4 ? `<button type="button" class="go" data-tab="${g.k}">${esc(g.n)} 탭에서 모두 보기</button>` : ""}</p>` + g.cards.slice(0, 4).map((c) => scHTML(c, g.n)).join(""); });
      const none = !here.length && !others.length;
      grid.innerHTML = `<div class="src-works" id="srcWorks" style="display:contents"><p class="src-h">작품에서 찾는 중…</p></div>` + (none ? "" : h);
      // 통합 검색: 명화부터 사진까지 '우산' 이 들어간 작품 전부 → 한 번에 액자로 (list=search:우산), 맞는 주제 목록도
      const myQ = srcQ, tok = ++srcSearchTok;
      Promise.all([LA.search(myQ, 600).catch(() => []), (LA.searchTopics ? LA.searchTopics(myQ) : Promise.resolve([])).catch(() => [])]).then(([works, topics]) => {
        if (tok !== srcSearchTok) return;
        const box = $("#srcWorks"); if (!box) return;
        const GN = LA.GENRE_NAMES || {};
        const cnt = {}; works.forEach((w) => { const g = w.g && GN[w.g] ? w.g : "painting"; cnt[g] = (cnt[g] || 0) + 1; });
        const gtxt = Object.keys(GN).filter((g) => cnt[g]).map((g) => `${GN[g]} ${fmt(cnt[g])}`).slice(0, 4).join(" · ");
        const cards = [];
        if (works.length) {
          const w0 = works.find((w) => w.f && w.th) || works[0];
          cards.push({ ref: "search:" + myQ, name: `‘${myQ}’ 모두`, c: `${works.length >= 600 ? "600점 이상" : fmt(works.length) + "점"} · ${gtxt}`, th: w0.th, f: w0.f, fb: [w0.im] });
        }
        topics.filter((t) => t.score >= 2).slice(0, 3).forEach((t, k) => {
          const w = works[Math.min(works.length - 1, 1 + k * 7)];
          cards.push({ ref: t.ref, name: `${t.name} 주제`, c: `${fmt(t.count)}점 · 명화·사진·오브제`, th: w ? w.th : "", f: w && w.f, fb: w ? [w.im] : [] });
        });
        box.innerHTML = cards.length ? `<p class="src-h">작품 전체에서 <small>명화부터 사진까지 · 누르면 액자 목록으로</small></p>` + cards.map((c) => scHTML(c, "검색")).join("")
          : (none ? `<p class="src-empty">‘${esc(myQ)}’와 맞는 작품·테마·미술관·작가가 없어요. 다른 낱말로 찾아보세요.</p>` : "");
      });
      more.hidden = here.length <= 12;
      more.textContent = srcAll ? "접기" : `${esc(TAB_NAME[srcTab])} 결과 ${fmt(here.length)}개 모두 보기`;
      return;
    }
    const cards = srcCards(srcTab);
    const lim = srcAll ? (srcTab === "artist" ? 60 : 200) : 8;
    const k = cards.findIndex((c) => c.ref === listRef);
    if (k >= lim) cards.unshift(cards.splice(k, 1)[0]); // 고른 묶음은 항상 보이게
    grid.innerHTML = cards.length ? cards.slice(0, lim).map((c) => scHTML(c)).join("")
      : `<p class="src-empty">아직 만든 재생목록이 없어요. 작품 화면의 ♡ 로 즐겨찾기를 모으거나 <a href="settings.html">내 액자</a>에서 재생목록을 만들어 보세요.</p>`;
    more.hidden = cards.length <= 8;
    more.textContent = srcAll ? "접기" : `${srcTab === "artist" ? "작가 60명" : "전체 " + fmt(cards.length) + "개"} 보기`;
  }
  async function pickList(ref, mood) {
    $("#goStart").disabled = true;
    $("#selList").textContent = "불러오는 중…";
    const ok = await loadList(ref, startIdForSetup);
    startIdForSetup = null;
    if (!ok) return; // 목록을 못 가져왔으면 시작 버튼을 잠근 채로 이유를 보여준다
    document.querySelectorAll("#setup .la-error").forEach((el) => el.remove());
    if (mood) { pickedMood = mood; S.musicSrc = "pick"; }
    document.querySelectorAll("#srcGrid .sc").forEach((b) => b.setAttribute("aria-selected", b.dataset.ref === ref));
    $("#goStart").disabled = false;
    renderTracks(); syncSetup();
  }

  // ---------- 음악
  const preview = new Audio();
  let previewId = null;
  preview.addEventListener("ended", () => { previewId = null; renderTracks(); });
  const duck = () => { const m = LA.prefs.get().music; return m.duckLevel == null ? 25 : m.duckLevel; };
  async function renderTracks() {
    const m = LA.prefs.get().music;
    const el = $("#tracks");
    $("#musicAdd").hidden = S.musicSrc !== "mine";
    document.querySelectorAll(".duck").forEach((d) => (d.hidden = S.musicSrc === "off"));
    if (S.musicSrc === "off") { el.innerHTML = `<p class="empty-t">음악 없이 작품과 도슨트만 들어요.</p>`; return; }
    if (S.musicSrc === "pick") {
      const rec = pickedMood && pickedMood.music;
      const ms = [...LA.BUILTIN_MUSIC].sort((a, b) => (b.id === rec) - (a.id === rec));
      el.innerHTML = ms.map((t, i) => `<div class="tr${t.id === rec ? " rec" : ""}"><span class="no">${String(i + 1).padStart(2, "0")}</span>
        <label for="bi_${t.id}" style="min-width:0;cursor:pointer"><b>${esc(t.title.replace(/\s*\(.*\)\s*$/, ""))}${t.id === rec ? " · 이 무드 추천" : ""}</b><small>${esc(t.composer)} · ${esc(t.period)}</small></label>
        <button type="button" class="pv-btn" data-pv="${t.id}" aria-pressed="${previewId === t.id}" aria-label="미리 듣기">${icon(previewId === t.id ? "pause" : "play")}</button>
        <input type="checkbox" id="bi_${t.id}" data-bi="${t.id}" ${(m.builtin || []).includes(t.id) ? "checked" : ""} aria-label="재생목록에 넣기"></div>`).join("");
      return;
    }
    const locals = await LA.localMusic.list();
    const rows = locals.map((l) => ({ k: "local", id: l.id, t: l.title, sub: "내 파일 · 이 기기에만 저장" }))
      .concat((m.urls || []).map((u) => ({ k: "url", id: u.src, t: u.title || u.src, sub: "주소 · " + u.src })));
    el.innerHTML = rows.length ? rows.map((r, i) => `<div class="tr"><span class="no">${String(i + 1).padStart(2, "0")}</span><div style="min-width:0"><b>${esc(r.t)}</b><small>${esc(r.sub)}</small></div>
        <button type="button" class="rm" data-rm="${r.k}" data-id="${esc(r.id)}">빼기</button><span></span></div>`).join("")
      : `<p class="empty-t">아직 넣은 음악이 없어요. 내 기기의 음악 파일(mp3·m4a 등)을 넣으면 이 기기에만 저장돼요.</p>`;
  }
  $("#tracks").addEventListener("click", async (e) => {
    const pv = e.target.closest("[data-pv]");
    if (pv) {
      const t = LA.musicById(pv.dataset.pv);
      if (previewId === t.id) { preview.pause(); previewId = null; }
      else { preview.src = LA.musicSrc(t); preview.volume = 0.6; preview.play().catch(() => {}); previewId = t.id; }
      renderTracks(); return;
    }
    const rm = e.target.closest("[data-rm]");
    if (rm) {
      if (rm.dataset.rm === "local") await LA.localMusic.remove(rm.dataset.id);
      else LA.prefs.update((p) => { p.music.urls = p.music.urls.filter((u) => u.src !== rm.dataset.id); });
      renderTracks(); syncSetup();
    }
  });
  $("#tracks").addEventListener("change", (e) => {
    const b = e.target.closest("[data-bi]"); if (!b) return;
    LA.prefs.update((p) => { const s = new Set(p.music.builtin || []); if (b.checked) s.add(b.dataset.bi); else s.delete(b.dataset.bi); p.music.builtin = [...s]; });
    syncSetup();
  });
  $("#musicFile").addEventListener("change", async (e) => {
    for (const f of e.target.files) { try { await LA.localMusic.add(f); } catch (err) { /* 저장 공간 부족 등 */ } }
    e.target.value = ""; renderTracks(); syncSetup();
  });
  $("#musicUrlBtn").addEventListener("click", function onUrl() {
    const b = $("#musicUrlBtn");
    const f = document.createElement("form");
    f.className = "add-btn"; f.id = "musicUrlForm"; f.style.cssText = "padding:0 8px;gap:8px";
    f.innerHTML = `<input type="url" required placeholder="https://… .mp3" style="flex:1;height:36px" aria-label="음악 주소"><button class="btn btn-sm btn-teal" type="submit">넣기</button>`;
    b.replaceWith(f); f.querySelector("input").focus();
    f.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const inp = f.querySelector("input"), src = inp.value.trim();
      if (!/^https?:\/\//i.test(src)) { LA.whenMotion((m) => m.shake && m.shake(inp)); inp.focus(); return; }
      LA.prefs.update((p) => { if (!p.music.urls.some((u) => u.src === src)) p.music.urls.push({ src, title: decodeURIComponent(src.split("/").pop() || src) }); });
      inp.value = ""; renderTracks(); syncSetup();
      const sb = f.querySelector('button[type="submit"]'); if (sb) LA.whenMotion((m) => m.setButtonDone && m.setButtonDone(sb, { resetAfter: 1300 }));
    });
  });
  $("#duckLevel").addEventListener("input", (e) => { LA.prefs.update((p) => { p.music.duckLevel = Number(e.target.value); p.music.duck = Number(e.target.value) < 100; }); $("#duckOut").textContent = e.target.value + "%"; });
  $("#musicVol").addEventListener("input", (e) => { LA.prefs.update((p) => { p.music.volume = Number(e.target.value) / 100; }); $("#volOut").textContent = e.target.value + "%"; });
  async function musicTracks() {
    const m = LA.prefs.get().music;
    if (S.musicSrc === "off") return [];
    if (S.musicSrc === "pick") {
      const rec = pickedMood && pickedMood.music;
      let ids = (m.builtin || []).slice();
      if (m.shuffle) ids.sort(() => Math.random() - 0.5);
      if (rec) ids = [rec].concat(ids.filter((x) => x !== rec));
      return ids.map((id) => LA.musicById(id)).filter(Boolean).map((t) => ({ title: LA.musicShort(t.id), src: LA.musicSrc(t) }));
    }
    const q = (m.urls || []).map((u) => ({ title: u.title || u.src, src: u.src }));
    for (const l of await LA.localMusic.list()) q.push({ title: l.title, local: l.id });
    return q;
  }

  // ---------- 요약 · 미리보기
  const durName = () => (S.dur === "docent" ? (S.docent && !isWallMode ? "도슨트 길이만큼" : "3분") : S.dur >= 3600 ? `${S.dur / 3600}시간` : S.dur >= 60 ? `${S.dur / 60}분` : `${S.dur}초`);
  const vpPortrait = () => innerHeight > innerWidth;
  function setPressed(sel, v) { document.querySelectorAll(sel + " [data-v]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === String(v)))); }
  async function syncSetup() {
    if (!list) return;
    const n = list.count || list.items.length;
    const ORD = { list: "추천순", shuffle: "셔플", chrono: "연대순", artist: "작가별" };
    $("#selList").textContent = `${listTitle()} · ${fmt(n)}점`;
    $("#sumList").textContent = `${listTitle()} · ${fmt(n)}점 · ${ORD[S.order] || ""}`;
    const tracks = await musicTracks();
    const mName = S.musicSrc === "off" ? "음악 없이" : tracks.length
      ? `${S.musicSrc === "mine" ? "내 음악" : "추천"} ${tracks.length}곡${pickedMood && pickedMood.music && S.musicSrc === "pick" ? " · " + LA.musicShort(pickedMood.music) + "부터" : ""}` : "고른 곡 없음";
    $("#selMusic").textContent = mName; $("#sumMusic").textContent = mName;
    const oName = S.orient === "portrait" ? "세로 피봇" : "가로";
    $("#selOrient").textContent = oName;
    const modeShown = isWallMode ? "배경화면 꽉 채우기" : MODE_NAME[S.mode];
    $("#sumScreen").textContent = `${oName} · ${modeShown}`;
    $("#selMode").textContent = modeShown;
    $("#sumDocent").textContent = isWallMode ? "배경화면 · 도슨트 없음" : !S.docent ? "끄기" : `${S.voice === "text" ? "자막만" : "음성 + 자막"} · ${S.rate.toFixed(1)}×`;
    $("#sumDur").textContent = durName();
    $("#rotRow").hidden = (S.orient === "portrait") === vpPortrait();
    $("#rotNote").textContent = vpPortrait() ? "지금 화면은 세로예요. 화면을 가로로 눕혔다면 회전 방향을 골라 주세요." : "지금 화면은 가로예요. 화면을 세로로 세웠다면 회전 방향을 골라 주세요.";
    setPressed("#optRotate", S.rotate); setPressed("#optOrder", S.order); setPressed("#musicSrc", S.musicSrc);
    setPressed("#optDur", S.dur); setPressed("#optVoice", S.docent ? S.voice : "off");
    $("#optDocFirst").checked = !!S.docFirst; $("#optAuto").checked = !!S.auto; setPressed("#optFlip", S.flip ? 1 : 0);
    $("#optShuffle").checked = S.order === "shuffle";
    document.querySelectorAll("#orientCards .ocard").forEach((b) => b.setAttribute("aria-checked", b.dataset.v === S.orient));
    document.querySelectorAll("#modeCards .ocard").forEach((b) => b.setAttribute("aria-checked", b.dataset.v === (S.mode === "fill" ? "cinematic" : S.mode)));
    const m = LA.prefs.get().music, vol = Math.round((m.volume == null ? 0.35 : m.volume) * 100);
    $("#duckLevel").value = duck(); $("#duckOut").textContent = duck() + "%";
    $("#musicVol").value = vol; $("#volOut").textContent = vol + "%";
    const it = list.items[order[pos]] || list.items[0];
    if (it) {
      const sc = $("#pvScreen");
      sc.classList.toggle("portrait", S.orient === "portrait");
      sc.classList.toggle("fit", S.mode === "fit");
      sc.classList.toggle("cin", S.mode !== "fit");
      const src = it.th || it.im;
      if ($("#pvImg").dataset.src !== src) {
        ["#pvImg", "#devL", "#devP", "#vpFit", "#vpCin"].forEach((s) => { const im = $(s); im.dataset.src = src; im.referrerPolicy = "no-referrer"; im.setAttribute("data-lds-blur", ""); im.classList.remove("is-loaded"); im.src = src; LA.whenMotion((m) => m.blurImages && m.blurImages(im)); });
        $("#pvAmb").style.backgroundImage = $("#vpFitBg").style.backgroundImage = `url("${src}")`;
      }
      $("#pvTitle").textContent = it.t; $("#pvBy").textContent = [it.a, it.y].filter(Boolean).join(" · ");
      $("#pvTag").textContent = `미리보기 · ${oName} · ${isWallMode ? "배경화면" : S.mode === "fit" ? "작품 전체" : "시네마틱"}`;
    }
    save();
  }
  function bindSeg(sel, fn) { $(sel).addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (b) { fn(b.dataset.v); syncSetup(); } }); }
  bindSeg("#optOrder", (v) => { S.order = v; if (v !== "shuffle") S.orderBase = v; if (list) buildOrder(cur() && cur().i); });
  $("#optShuffle").addEventListener("change", (e) => { setShuffle(e.target.checked); syncSetup(); });
  bindSeg("#musicSrc", (v) => { S.musicSrc = v; renderTracks(); });
  bindSeg("#optRotate", (v) => { S.rotate = Number(v); });
  bindSeg("#optDur", (v) => { S.dur = v === "docent" ? "docent" : Number(v); });
  bindSeg("#optVoice", (v) => { if (v === "off") S.docent = false; else { S.docent = true; S.voice = v; docent.textOnly = v === "text"; } applySettings(); });
  bindSeg("#orientCards", (v) => { S.orient = v; S.auto = false; });
  bindSeg("#optFlip", (v) => { S.flip = Number(v); });
  $("#optAuto").addEventListener("change", (e) => { S.auto = e.target.checked; if (S.auto) S.orient = vpPortrait() ? "portrait" : "landscape"; syncSetup(); });
  bindSeg("#modeCards", (v) => { S.mode = v; applySettings(); });
  $("#optDocFirst").addEventListener("change", (e) => { S.docFirst = e.target.checked; if (list) buildOrder(); syncSetup(); });
  async function setSrcTab(tab, all) {
    srcTab = tab; srcAll = !!all; renderTabs();
    if (srcTab === "artist" && !artistsLoaded) {
      $("#srcGrid").innerHTML = `<p class="src-h">작가 목록을 불러오는 중…</p>`;
      try { await loadArtists(); } catch (e) { $("#srcGrid").innerHTML = `<p class="src-empty">작가 목록을 불러오지 못했어요. 잠시 뒤 다시 눌러 주세요.</p>`; return; }
    }
    renderSrc();
  }
  $("#srcTabs").addEventListener("click", (e) => { const b = e.target.closest("[data-t]"); if (!b) return; setSrcTab(b.dataset.t, false); });
  $("#srcGrid").addEventListener("click", (e) => {
    const b = e.target.closest(".sc"); if (!b) return;
    const ref = b.dataset.ref, mood = b.dataset.mood ? LA.MOODS.find((m) => m.id === b.dataset.mood) : null;
    /* LDS §32-2 카드를 누른 자리에서 미리보기 화면으로 이어서 펼쳐진다 */
    LA.motionOpen(b, () => pickList(ref, mood), "#pvScreen");
  });
  $("#srcMore").addEventListener("click", () => { srcAll = !srcAll; renderSrc(); });
  let srcQT = null;
  $("#srcQ").addEventListener("focus", () => LA.warmSearch && LA.warmSearch(), { once: true });
  $("#srcQ").addEventListener("input", (e) => { clearTimeout(srcQT); srcQT = setTimeout(() => { srcQ = e.target.value.trim(); srcAll = false; $("#srcQx").hidden = !srcQ; renderSrc(); }, 220); });
  $("#srcQ").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.target.value = ""; srcQ = ""; $("#srcQx").hidden = true; renderSrc(); } e.stopPropagation(); });
  $("#srcQx").addEventListener("click", () => { $("#srcQ").value = ""; srcQ = ""; $("#srcQx").hidden = true; renderSrc(); $("#srcQ").focus(); });
  $("#srcGrid").addEventListener("click", (e) => { const g = e.target.closest("[data-tab]"); if (!g) return; e.stopPropagation(); setSrcTab(g.dataset.tab, true); }, true);
  addEventListener("resize", () => { if (!started) syncSetup(); });

  // ---------- 거실 TV로 보내기: Presentation API(크롬캐스트 등) → 공유 → 주소 복사
  function shareUrl() {
    return LA.frameUrl({ list: listRef, mode: S.mode, orient: S.orient, go: 1, docent: S.docent ? 1 : 0, music: S.musicSrc === "off" ? "off" : pickedMood && pickedMood.music });
  }
  $("#goCast").addEventListener("click", async (e) => {
    const btn = e.currentTarget, url = new URL(shareUrl(), location.href).toString(), note = $("#castNote");
    LA.whenMotion((m) => m.setButtonLoading && m.setButtonLoading(btn, true));
    let done = false;
    try {
      try {
        if (window.PresentationRequest) { await new PresentationRequest([url]).start(); note.textContent = "TV에서 액자를 열었어요."; done = true; return; }
      } catch (err) { /* 연결할 TV가 없거나 취소 → 아래 방법으로 */ }
      try { if (navigator.share) { await navigator.share({ title: "렛츠아트 액자", url }); done = true; return; } } catch (err) { if (err && err.name === "AbortError") return; }
      try { await navigator.clipboard.writeText(url); note.innerHTML = `액자 주소를 복사했어요. TV 브라우저에서 열어 주세요.<br><small style="word-break:break-all">${esc(url)}</small>`; done = true; }
      catch (err) { note.innerHTML = `TV 브라우저에서 이 주소를 열어 주세요.<br><small style="word-break:break-all">${esc(url)}</small>`; LA.whenMotion((m) => m.shake && m.shake(btn)); }
    } finally {
      LA.whenMotion((m) => {
        if (m.setButtonLoading) m.setButtonLoading(btn, false);
        if (done && m.setButtonDone) m.setButtonDone(btn, { resetAfter: 1600 });
      });
    }
  });

  // ============================================================ 공통 설정 묶음 (세부 설정 · 플레이어 설정 패널)
  const segH = (key, opts) => `<div class="ptabs sm" data-key="${key}" role="group">${opts.map(([v, n]) => `<button type="button" data-v="${v}">${n}</button>`).join("")}</div>`;
  const togH = (key, label) => `<label class="toggle"><input type="checkbox" data-key="${key}"> ${label}</label>`;
  const settingsHTML = (inPlayer) => `<div class="sx">
    ${inPlayer ? `<div class="f"><span>보기 방식</span>${segH("mode", [["fit", "작품 전체"], ["cinematic", "시네마틱 줌인"], ["fill", "꽉 채우기"]])}</div>
    <div class="f"><span>화면 방향</span>${segH("orient", [["auto", "자동 감지"], ["landscape", "가로"], ["portrait", "세로 피봇"]])}<small>자동 감지는 모니터·기기를 돌려 세우면 알아서 따라가요.</small></div>
    <div class="f"><span>상하 뒤집기</span>${segH("flip", [["0", "정상"], ["1", "180° 뒤집기"]])}<small>세로로 세웠는데 위아래가 거꾸로일 때 눌러 주세요. 가로에서도 쓸 수 있어요.</small></div>
    <div class="f"><span>화면 회전 (화면 방향과 기기 방향이 다를 때)</span>${segH("rotate", [["90", "시계 방향 90°"], ["-90", "반시계 방향 90°"], ["0", "돌리지 않음"]])}</div>
    <div class="f"><span>재생 순서</span>${segH("order", [["shuffle", "셔플"], ["list", "추천순"], ["chrono", "연대순"], ["artist", "작가별"]])}<small>셔플을 끄면 고른 순서대로 재생해요.</small></div>
    <div class="f"><span>작품당 시간</span>${segH("dur", [["docent", "도슨트 끝날 때까지"], ["30", "30초"], ["60", "1분"], ["180", "3분"], ["300", "5분"], ["600", "10분"], ["1800", "30분"], ["3600", "1시간"]])}<small>도슨트가 없는 작품은 3분 뒤에 넘어가요.</small></div>
    <div class="f"><span>음성 도슨트</span>${segH("voice", [["voice", "음성 + 자막"], ["text", "자막만"]])}<small id="voiceNote"></small></div>
    <div class="f"><span>도슨트 속도</span>${segH("rate", [["0.8", "0.8×"], ["0.9", "0.9×"], ["1", "1.0×"], ["1.1", "1.1×"], ["1.2", "1.2×"]])}</div>` : ""}
    ${window.LAFX ? LAFX.settingsHTML() : ""}
    <div class="f"><span>작품 정보 (로어서드)</span>${segH("lower", [["auto", "처음 12초"], ["always", "항상"], ["off", "숨김"]])}</div>
    <div class="f"><span>작품 정보 모양</span>${segH("caption", [["classic", "크게"], ["quiet", "조용한 캡션"]])}</div>
    <div class="f"><span>매트 (그림 둘레 여백) · 작품 전체에서</span>${segH("mat", [["off", "없음"], ["auto", "작품 색에 맞춤"], ["ivory", "아이보리"], ["white", "화이트"], ["charcoal", "차콜"]])}</div>
    <div class="f tg">${togH("bigText", "TV 큰 글씨")}${togH("clock", "시계 표시")}${togH("night", "밤에는 자동으로 어둡게 (22시~7시)")}${togH("autostart", "다음부터 설정 없이 바로 재생")}</div>
    <div class="f"><span>오프라인 저장</span><button class="btn btn-line btn-sm" type="button" data-offline>지금 재생목록을 이 기기에 저장 (최대 ${LA.OFFLINE_MAX}점)</button><small data-offline-note>인터넷이 끊기거나 미술관 서버가 멈춰도 저장한 작품은 계속 보여줘요.</small></div>
    ${inPlayer ? `<p class="keys">리모컨·키보드: ← → 문장 이동(도슨트 중) · ↑ ↓ 작품 넘기기 · Space 재생/정지 · R 문장 반복 · A 구간 반복 · D 도슨트 · S 스크립트 · M 보기 방식 · O 방향 · V 상하 뒤집기 · E 효과 · L 재생목록 · I 해설 · F 전체화면</p>` : ""}
  </div>`;
  document.querySelectorAll("[data-settings]").forEach((el) => { el.innerHTML = settingsHTML(!!el.closest("#player")); });
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-settings] [data-key] [data-v]");
    if (b) {
      const k = b.parentElement.dataset.key, v = b.dataset.v;
      if (k === "rate") { S.rate = Number(v); docent.rate = S.rate; }
      else if (k === "rotate") S.rotate = Number(v);
      else if (k === "flip") S.flip = Number(v);
      else if (k === "orient") { if (v === "auto") S.auto = true; else { S.auto = false; S.orient = v; } }
      else if (k === "dur") S.dur = v === "docent" ? "docent" : Number(v);
      else if (k === "voice") { S.voice = v; docent.textOnly = v === "text"; if (started && S.docent) startDocent(); }
      else if (k === "order") { S.order = v; if (v !== "shuffle") S.orderBase = v; reorder(); }
      else S[k] = v;
      applySettings();
      if (k === "mode" && currentWork) { setKenBurns(slides[slot], currentWork); setMatColor(slides[slot], detail && detail.palette); }
      if (k === "mat") setMatColor(slides[slot], detail && detail.palette);
      if (k === "orient" || k === "rotate" || k === "flip") { layout(); resv(); }
      if (k === "lower") showLower(true);
      if (k === "dur" && started && !docentActive()) schedule(intervalMs());
      if (!started) syncSetup();
      return;
    }
    const off = e.target.closest("[data-offline]");
    if (off) saveOffline(off);
  });
  document.addEventListener("change", (e) => {
    const i = e.target.closest("[data-settings] input[data-key]"); if (!i) return;
    S[i.dataset.key] = i.checked; applySettings();
  });
  async function saveOffline(btn) {
    const note = btn.parentElement.querySelector("[data-offline-note]");
    let ok = false;
    LA.whenMotion((m) => m.setButtonLoading && m.setButtonLoading(btn, true));
    try {
      if (!list) await loadList(listRef);
      if (!list) { note.textContent = "재생목록을 불러오지 못했어요. 다시 시도해 주세요."; return; }
      note.textContent = "저장 준비 중…";
      const r = await LA.saveOffline(listRef, order.map((k) => list.items[k]), (p) => { note.textContent = `저장 중 ${p.done} / ${p.total}`; });
      note.textContent = `저장 완료 · ${listTitle()} (${Math.min(LA.OFFLINE_MAX, list.items.length)}점)` + (r.failed ? ` · ${r.failed}개는 받지 못했어요` : "");
      ok = true;
    } catch (err) { note.textContent = err.message || "저장하지 못했어요."; LA.whenMotion((m) => m.shake && m.shake(btn)); }
    finally {
      LA.whenMotion((m) => {
        if (m.setButtonLoading) m.setButtonLoading(btn, false);
        if (ok && m.setButtonDone) m.setButtonDone(btn, { resetAfter: 1800 });
      });
    }
  }

  // ============================================================ 2) 플레이어 배치 (가로/세로 · 회전 · 크기 단위 --u)
  const slides = [...document.querySelectorAll(".slide")];
  function setPressedAll(key, v) {
    const seg = "#seg" + key[0].toUpperCase() + key.slice(1);
    document.querySelectorAll(`[data-key="${key}"] [data-v], ${seg} [data-v]`).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === String(v))));
  }
  function layout() {
    const vw = innerWidth, vh = innerHeight, vp = vh > vw;
    // 전체화면(노치 맥 등)에서 100vh 가 실제 보이는 높이보다 커 아래가 잘리던 문제 — 보이는 크기를 그대로 쓴다
    document.documentElement.style.setProperty("--app-w", vw + "px"); document.documentElement.style.setProperty("--app-h", vh + "px");
    if (S.auto) S.orient = vp ? "portrait" : "landscape"; // 모니터를 돌려 세우면 브라우저가 알려 주는 대로 따라간다
    const flip = !!Number(S.flip), want = S.orient === "portrait", need = want !== vp;
    R.classList.remove("r90", "r-90", "pillar", "wide", "flip");
    let W = vw, H = vh, turned = false;
    if (need && S.rotate) { R.classList.add((S.rotate > 0) !== flip ? "r90" : "r-90"); W = vh; H = vw; turned = true; } // 90° 회전 + 뒤집기 = 반대쪽 90°
    else if (need && want) { R.classList.add("pillar"); W = Math.round((vh * 9) / 16); }
    else if (need) { R.classList.add("wide"); H = Math.round((vw * 9) / 16); }
    if (flip && !turned) R.classList.add("flip");
    const portrait = H > W;
    const u = Math.max(0.42, Math.min(1.6, portrait ? Math.min(W / 1080, H / 1920) : Math.min(W / 1920, H / 1080)));
    P.style.setProperty("--u", u.toFixed(3));
    P.classList.toggle("portrait", portrait);
    P.classList.toggle("compact", portrait || W < 1180);
    P.classList.toggle("narrow", W < 600);
    setPressedAll("orient", S.auto ? "auto" : S.orient); setPressedAll("flip", S.flip ? 1 : 0);
    if (currentWork) { layoutSlide(slides[slot], currentWork); setTimeout(() => slides.forEach(layoutMat), 650); $("#lKick").textContent = portrait ? `${listTitle()} · ${pos + 1} / ${fmt(order.length)}` : "지금 걸린 작품"; }
    requestAnimationFrame(renderBar);
  }
  addEventListener("resize", () => { clearTimeout(layout.t); layout.t = setTimeout(() => { if (started) { layout(); resv(); } }, 120); });

  // ============================================================ 작품 표시
  // ---------- 미리 받기: 다음 4점 + 이전 1점을 화면 해상도로 받아 디코딩까지 끝내 둔다 (작은 LRU 캐시)
  const IMG_CACHE_MAX = 10;
  const imgCache = new Map(); // src → Promise<HTMLImageElement> (Map 순서 = 최근 사용 순)
  const slowNet = () => { const c = navigator.connection || {}; return !!(c.saveData || /(^|-)(2g|3g)$/.test(c.effectiveType || "")); };   /* 액자는 화면 긴 변 기준 고해상도로 받는다 (sized 가 DPR 반영, 느린 회선은 기존 주소 그대로) */   const hiSrc = (it) => (!it || !it.im ? "" : slowNet() ? it.im : LA.sized(it.im, Math.max(innerWidth || 0, innerHeight || 0, 1280)));   const preloadHi = async (it, prio) => { const hi = hiSrc(it); try { return await preload(hi, prio); } catch (e) { if (hi && it && hi !== it.im) return preload(it.im, prio); throw e; } }; // 고해상도 주소 실패 시 원래 주소로 대체
  function preload(src, prio) {
    if (!src) return Promise.reject(new Error("no src"));
    if (imgCache.has(src)) { const hit = imgCache.get(src); imgCache.delete(src); imgCache.set(src, hit); return hit; }
    const p = new Promise((res, rej) => {
      const im = new Image();
      im.referrerPolicy = "no-referrer";
      im.decoding = "async";
      if (prio) try { im.fetchPriority = prio; } catch (e) { /* 미지원 */ }
      im.onload = () => (im.decode ? im.decode().catch(() => {}) : Promise.resolve()).then(() => res(im));
      im.onerror = rej;
      im.src = src;
    });
    p.catch(() => imgCache.delete(src));
    imgCache.set(src, p);
    while (imgCache.size > IMG_CACHE_MAX) imgCache.delete(imgCache.keys().next().value);
    return p;
  }
  const audioWarm = new Map(); // 다음 작품의 녹음 도슨트(mp3) 앞부분을 미리
  function warmAudio(url) {
    if (!url || audioWarm.has(url)) return;
    const a = new Audio(); a.preload = "auto"; a.src = new URL(url, location.href).toString();
    audioWarm.set(url, a);
    while (audioWarm.size > 3) { const k = audioWarm.keys().next().value; audioWarm.get(k).src = ""; audioWarm.delete(k); }
  }
  let preT = null;
  function preloadAround() {
    clearTimeout(preT);
    const myPos = pos;
    // 지금 작품이 다 보인 뒤 차례로 (지금 그림과 대역폭을 다투지 않게)
    preT = setTimeout(async () => {
      if (!list || myPos !== pos) return;
      const n = order.length, ahead = slowNet() ? 2 : 4;
      const ks = []; for (let k = 1; k <= Math.min(ahead, n - 1); k++) ks.push((pos + k) % n);
      if (n > 2) ks.push((pos - 1 + n) % n);
      for (const [j, k] of ks.entries()) {
        if (myPos !== pos) return;
        const it = list.items[order[k]];
        if (!it) continue;
        try { await preloadHi(it, j === 0 ? "auto" : "low"); } catch (e) { /* 다음 차례에서 건너뜀 */ }
        if (j < 2) LA.work(it.i).then((d) => { if (S.docent && S.voice === "voice" && d && d.audio && d.audio.url) warmAudio(d.audio.url); }).catch(() => {});
      }
    }, 900);
  }
  async function show(step = 0, tries = 0) {
    if (!list || !list.items.length) return;
    clearTimeout(timer);
    docent.stop(); docent.setLoop(null); sentenceLoop = false; abState = 0; abA = null;
    pos = (pos + step + order.length) % order.length;
    const token = ++showToken;
    const item = cur();
    currentWork = item; detail = null; lines = []; chapters = []; tl = null;
    P.classList.add("no-script"); resv();
    renderLower(item, null); setSub(-1);
    renderScript(); renderBar(); syncLoopUI();
    LA.work(item.i).catch(() => {}); // 상세(해설) 데이터는 그림과 동시에
    let pre = null;
    try { pre = await preloadHi(item, "high"); }
    catch (e) { if (tries < 5 && token === showToken) return show(step || 1, tries + 1); }
    if (token !== showToken) return;
    slot = 1 - slot;
    const el = slides[slot], other = slides[1 - slot];
    // 디코딩이 끝난 이미지를 그대로 끼워 넣는다 → 다음 작품이 바로 뜬다
    const old = el.querySelector(".art");
    let img = old;
    if (pre) {
      img = pre.isConnected ? pre.cloneNode() : pre;
      img.className = "art"; img.removeAttribute("style");
      img.referrerPolicy = "no-referrer"; img.setAttribute("data-lds-blur", "");
      LA.whenMotion((m) => m.blurImages && m.blurImages(img));
      if (img !== old) { old.replaceWith(img); img.addEventListener("load", () => setTimeout(() => layoutMat(el), 650)); }
    } else { img.referrerPolicy = "no-referrer"; img.setAttribute("data-lds-blur", ""); img.src = item.im; LA.whenMotion((m) => m.blurImages && m.blurImages(img)); }
    img.alt = `${item.t} — ${item.a || ""}`;
    el.dataset.iw = (pre && pre.naturalWidth) || ""; el.dataset.ih = (pre && pre.naturalHeight) || "";
    el.querySelector(".bg").style.backgroundImage = `url("${item.th || item.im}")`;
    setKenBurns(el, item);
    setTimeout(() => layoutMat(el), 30);
    el.classList.add("on"); other.classList.remove("on");
    camFadeOut(other);
    store.set("lastWork", { list: listRef, id: item.i, t: item.t, a: item.a, th: item.th });
    workT0 = performance.now();
    schedule(intervalMs()); // 해설이 있으면 prepareDocent 가 다시 정한다
    renderNext();
    if (!$("#listPanel").hidden) plRender(true);
    LA.work(item.i).then((d) => {
      if (token !== showToken) return;
      detail = d; renderLower(item, d); setMatColor(el, d && d.palette);
      prepareDocent();
    }).catch(() => {});
    preloadAround();
  }
  // 주인공 중심 크롭: 작품마다 실측한 초점(item.f)을 기준으로 cover 배치
  //  - 꽉 채우기(fill): 고정 · 시네마틱: 아래 카메라가 매 프레임 확대·이동 (transform 만 바꿔 GPU 합성)
  function layoutSlide(el, item) {
    const img = el.querySelector(".art");
    const iw = Number(el.dataset.iw) || img.naturalWidth, ih = Number(el.dataset.ih) || img.naturalHeight;
    const reset = () => { ["left", "top", "width", "height", "inset", "transformOrigin", "right", "bottom", "transform"].forEach((k) => (img.style[k] = "")); el.classList.remove("boxed"); };
    const m = effMode();
    if (m === "fit" || !iw || !ih) { reset(); camStop(el); return null; }
    const W = el.clientWidth || innerWidth, H = el.clientHeight || innerHeight;
    const L = LA.cropLayout(iw, ih, W, H, LA.focalOf(item, iw / ih), m === "cinematic" ? "cinematic" : "cover");
    if (m === "cinematic") {
      Object.assign(img.style, { inset: "auto", right: "auto", bottom: "auto", left: "0px", top: "0px", width: L.w.toFixed(1) + "px", height: L.h.toFixed(1) + "px", transformOrigin: "0 0" });
      el.classList.remove("boxed");
      const c = cams.get(el);
      if (c && c.item === item) Object.assign(c, { W, H, L }), camApply(c);
      return L;
    }
    camStop(el);
    Object.assign(img.style, { inset: "auto", right: "auto", bottom: "auto", left: L.left.toFixed(1) + "px", top: L.top.toFixed(1) + "px", width: L.w.toFixed(1) + "px", height: L.h.toFixed(1) + "px", transformOrigin: `${L.fx.toFixed(1)}px ${L.fy.toFixed(1)}px`, transform: "" });
    el.classList.toggle("boxed", !L.covers);
    return L;
  }
  function setKenBurns(el, item) {
    item = item || currentWork;
    camStop(el);
    const L = layoutSlide(el, item);
    if (effMode() === "cinematic" && L) camStart(el, item, L);
  }

  // ============================================================ 시네마틱 카메라
  // 작품마다(id 로 정해지는 무작위) 서로 다른 카메라 연출을 이어 붙인다:
  //   밀어 들어가기(push-in) · 가로/세로로 훑기(pan·tilt) · 천천히 떠돌기(drift) · 물러나기(pull-back)
  // 상태 = { s: cover 대비 배율(≥1), cx, cy: 화면 가운데에 올 그림 위 점(0~1) } → 매 프레임 cover 를 벗어나지 않게 잘라
  // translate3d + scale 로 그린다. 그림 가장자리(빈칸)는 절대 보이지 않는다. 재생을 멈추면 카메라도 멈춘다.
  const cams = new Map();
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)");
  let camRun = false;
  function rng(seed) { let h = (LA.crc32(String(seed)) || 1) >>> 0; return () => { h ^= h << 13; h >>>= 0; h ^= h >>> 17; h ^= h << 5; h >>>= 0; return h / 4294967296; }; }
  const ease = (u) => 0.5 - 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, u)));
  const lerp = (a, b, u) => a + (b - a) * u;
  function camRange(c, s) { // 배율 s 에서 화면 가운데로 올 수 있는 점의 범위
    const hx = c.W / (2 * c.L.w * s), hy = c.H / (2 * c.L.h * s);
    return { x0: Math.min(0.5, hx), x1: Math.max(0.5, 1 - hx), y0: Math.min(0.5, hy), y1: Math.max(0.5, 1 - hy) };
  }
  function camClamp(c, st) {
    const r = camRange(c, st.s);
    return { s: st.s, cx: Math.min(r.x1, Math.max(r.x0, st.cx)), cy: Math.min(r.y1, Math.max(r.y0, st.cy)) };
  }
  function shotLen() {
    // 작품당 시간에 맞춘 한 컷의 길이: 짧게 보면 한 컷으로 끝까지, 길게 보면(10분~1시간) 30~45초 컷을 계속 이어 붙인다
    const D = (S.dur === "docent" ? (tl && tl.dur ? tl.dur / 1000 + 6 : 180) : intervalMs() / 1000);
    if (D <= 50) return (D + 4) * 1000;
    const n = Math.max(1, Math.round(D / 38));
    return Math.min(46, Math.max(28, D / n)) * 1000;
  }
  function camStart(el, item, L) {
    const iw = Number(el.dataset.iw), ih = Number(el.dataset.ih);
    const fc = LA.focalOf(item, iw / ih);
    const W = el.clientWidth || innerWidth, H = el.clientHeight || innerHeight;
    const day = new Date().toDateString();
    const c = { el, img: el.querySelector(".art"), item, fc, L, W, H, rnd: rng(item.i + day), shots: [], t: 0, last: performance.now(), fading: false };
    // 화면 해상도보다 작은 그림은 덜 확대 (흐려 보이지 않게)
    const dens = iw / L.w * (window.devicePixelRatio || 1);
    const hard = fc.k === 1 || fc.k === 3 || fc.k === 4 || fc.k === -1;
    c.zcap = Math.max(1.08, Math.min(1.34, hard ? Math.max(1.12, L.zmax + 0.12) : 1.3, dens > 0 ? Math.max(1.1, 0.85 + dens * 0.45) : 1.3));
    c.amp = REDUCE.matches ? 0.5 : 1;
    // 처음 구도: cover 배치(얼굴은 화면 위쪽 40%) 그대로에서 출발
    c.C0 = { cx: (W / 2 - L.left) / L.w, cy: (H / 2 - L.top) / L.h };
    c.P = { cx: fc.cx, cy: fc.cy };
    const spareX = L.w / W, spareY = L.h / H; // 1 보다 크면 그 방향으로 훑을 여유
    const r = c.rnd();
    c.plan = spareX > 1.25 ? ["pan", "push", "drift", "pull", "drift"] : spareY > 1.25 ? (hard ? ["push", "tilt", "drift", "pull", "drift"] : ["tilt", "push", "drift", "pull"])
      : r < 0.4 ? ["push", "drift", "pull", "drift", "push"] : r < 0.7 ? ["drift", "push", "drift", "pull"] : ["pull", "drift", "push", "drift"];
    cams.set(el, c);
    c.state0 = camClamp(c, { s: 1, cx: c.C0.cx, cy: c.C0.cy });
    camApply(c);
    if (!camRun) { camRun = true; requestAnimationFrame(camTick); }
  }
  function camNextShot(c) {
    const r = c.rnd, k = c.shots.length, z = c.zcap, A = c.amp;
    const from = k ? c.shots[k - 1].to : c.state0;
    const type = c.plan[k % c.plan.length];
    const zIn = 1 + (z - 1) * (0.72 + 0.28 * r()) * A;
    const near = (u) => ({ cx: lerp(from.cx, c.P.cx, u), cy: lerp(from.cy, c.P.cy, u) });
    let to;
    if (type === "push") to = Object.assign({ s: Math.max(from.s + 0.06 * A, zIn) }, near(0.85));
    else if (type === "pull") to = { s: 1 + (z - 1) * 0.12, cx: lerp(c.P.cx, c.C0.cx, 0.6), cy: lerp(c.P.cy, c.C0.cy, 0.6) };
    else if (type === "pan" || type === "tilt") {
      const s1 = Math.max(from.s, 1 + 0.06 * A), rg = camRange(c, s1);
      if (type === "pan") { const toRight = from.cx < 0.5 ? 1 : 0; to = { s: s1 + 0.04 * A, cx: lerp(from.cx, toRight ? rg.x1 : rg.x0, 0.55 * A + 0.25), cy: lerp(from.cy, c.P.cy, 0.5) }; }
      else { const up = c.P.cy < from.cy; to = { s: s1 + 0.04 * A, cy: lerp(from.cy, up ? Math.max(rg.y0, c.P.cy) : rg.y1, 0.6 * A + 0.2), cx: lerp(from.cx, c.P.cx, 0.5) }; }
    } else { // drift: 초점 주변을 천천히 (보호 상자 안의 다른 점으로)
      const fc = c.fc, bx = Math.max(0.06, (fc.x1 - fc.x0) / 2), by = Math.max(0.06, (fc.y1 - fc.y0) / 2);
      const ang = r() * Math.PI * 2;
      to = { s: Math.min(z, Math.max(1.04, from.s + (r() - 0.45) * 0.08 * A)), cx: c.P.cx + Math.cos(ang) * bx * 0.9 * A, cy: c.P.cy + Math.sin(ang) * by * 0.7 * A };
    }
    to.s = Math.min(z, Math.max(1, to.s));
    to = camClamp(c, to);
    // 너무 작게 움직이면 연출이 안 보인다 → 최소 이동량 보장 (배율 4% 또는 화면 6%)
    const moved = Math.abs(to.s - from.s) / 0.04 + Math.hypot((to.cx - from.cx) * c.L.w / c.W, (to.cy - from.cy) * c.L.h / c.H) / 0.06;
    if (moved < 1) to = camClamp(c, { s: Math.min(z, from.s + (from.s < (1 + z) / 2 ? 0.07 : -0.07) * A), cx: to.cx, cy: to.cy });
    const t0 = k ? c.shots[k - 1].t1 : 0;
    c.shots.push({ from, to, t0, t1: t0 + shotLen() * (0.85 + 0.3 * r()) });
  }
  function camState(c) {
    while (!c.shots.length || c.t >= c.shots[c.shots.length - 1].t1) camNextShot(c);
    const sh = c.shots.find((x) => c.t < x.t1) || c.shots[c.shots.length - 1];
    const u = ease((c.t - sh.t0) / (sh.t1 - sh.t0));
    return camClamp(c, { s: lerp(sh.from.s, sh.to.s, u), cx: lerp(sh.from.cx, sh.to.cx, u), cy: lerp(sh.from.cy, sh.to.cy, u) });
  }
  function camApply(c) {
    const st = camState(c), w = c.L.w * st.s, h = c.L.h * st.s;
    const X = Math.min(0, Math.max(c.W - w, c.W / 2 - st.cx * w)), Y = Math.min(0, Math.max(c.H - h, c.H / 2 - st.cy * h));
    c.img.style.transform = `translate3d(${X.toFixed(2)}px, ${Y.toFixed(2)}px, 0) scale(${st.s.toFixed(5)})`;
    c.now = st;
  }
  function camTick(now) {
    if (!cams.size) { camRun = false; return; }
    cams.forEach((c) => {
      const dt = Math.min(100, now - c.last); c.last = now;
      if ((playing || c.fading) && !document.hidden) c.t += dt;
      camApply(c);
    });
    requestAnimationFrame(camTick);
  }
  function camStop(el) { const c = cams.get(el); if (c) { cams.delete(el); } }
  function camFadeOut(el) { const c = cams.get(el); if (!c) return; c.fading = true; setTimeout(() => { if (cams.get(el) === c && !el.classList.contains("on")) cams.delete(el); }, 1800); }
  LA._cam = { cams, state: () => { const c = cams.get(slides[slot]); return c && c.now; } }; // 점검용

  const MAT_COLORS = { ivory: "#efe9dd", white: "#f6f6f4", charcoal: "#2b2a28" };
  function layoutMat(el) {
    const im = el && el.querySelector(".art"), mat = el && el.querySelector(".mat");
    if (!im || !mat) return;
    if (effMode() !== "fit" || S.mat === "off" || !im.naturalWidth) { mat.style.display = "none"; el.style.removeProperty("--mat-s"); return; }
    const bw = im.offsetWidth, bh = im.offsetHeight, r = im.naturalWidth / im.naturalHeight;
    if (!bw || !bh) return;
    const pw = Math.min(bw, bh * r), ph = pw / r, m = Math.round(Math.min(bw, bh) * 0.055);
    const sc = Math.min(1, (bw - 2 * m) / pw, (bh - 2 * m) / ph);
    const w = pw * sc + 2 * m, h = ph * sc + 2 * m;
    el.style.setProperty("--mat-s", sc.toFixed(4));
    Object.assign(mat.style, { display: "block", width: w + "px", height: h + "px", left: im.offsetLeft + (bw - w) / 2 + "px", top: im.offsetTop + (bh - h) / 2 + "px" });
    if (S.mat !== "auto") mat.style.background = MAT_COLORS[S.mat] || MAT_COLORS.ivory;
    else if (!mat.dataset.auto) mat.style.background = MAT_COLORS.ivory;
  }
  function setMatColor(el, palette) {
    const mat = el && el.querySelector(".mat"); if (!mat) return;
    delete mat.dataset.auto;
    if (S.mat === "auto" && palette && palette.length) {
      const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
      const lum = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
      const best = palette.map(rgb).filter((c) => c.every((v) => !isNaN(v))).sort((a, b) => lum(b) - lum(a))[0];
      if (best) { const base = [239, 233, 221]; mat.style.background = `rgb(${best.map((v, i) => Math.round(base[i] * 0.72 + v * 0.28)).join(",")})`; mat.dataset.auto = "1"; }
    }
    layoutMat(el);
  }
  slides.forEach((el) => el.querySelector(".art").addEventListener("load", () => setTimeout(() => layoutMat(el), 650)));

  // ============================================================ 로어서드 · 다음 작품
  // 작품 설명: 접힘(말줄임) ↔ 펼침 토글. 한 번 펼치면 다음 작품에서도 펼친 채로 (설정에 저장)
  let lowerCap = "";
  function paintDesc() {
    const el = $("#lDesc"), btn = $("#lMore"), open = !!S.descOpen;
    el.textContent = !open && lowerCap.length > 160 ? lowerCap.slice(0, 158) + "…" : lowerCap;
    el.classList.toggle("open", open);
    btn.hidden = true;
    requestAnimationFrame(() => { // 접힌 상태에서 잘렸거나(말줄임), 이미 펼쳐져 있으면 버튼을 보인다
      let cut = lowerCap.length > 160; if (!cut) { if (open) el.classList.remove("open"); cut = el.scrollHeight > el.clientHeight + 1; if (open) el.classList.add("open"); } /* 실제 잘린 내용이 있을 때만 버튼 노출 */
      btn.hidden = !lowerCap || !cut;
      btn.textContent = open ? "접기" : "더 보기";
      btn.setAttribute("aria-expanded", String(open));
    });
  }
  $("#lMore").addEventListener("click", () => { S.descOpen = !S.descOpen; save(); paintDesc(); });
  function renderLower(item, d) {
    const say = `작품: ${item.t}${item.a ? ", " + item.a : ""}`;
    if ($("#srLive").textContent !== say) $("#srLive").textContent = say;
    const n = `${listTitle()} · ${pos + 1} / ${fmt(order.length)}`;
    $("#btnList").textContent = n;
    $("#lKick").textContent = P.classList.contains("portrait") ? n : "지금 걸린 작품";
    $("#lTitle").textContent = item.t;
    $("#lTitle").classList.toggle("long", (item.t || "").length > 26);
    // 사진은 출처 줄(credit)이 이미 "사진 …"으로 시작한다 — "사진 · 사진 · …"로 겹치지 않게 둘 중 하나만
    const photoMuseum = d && d.kind === "photo"
      ? (String(d.credit || "").indexOf("사진") === 0 ? d.source_label || "" : "사진 · " + (d.source_label || "")) : "";
    const museum = d ? (d.kind === "photo" ? photoMuseum : d.museum_name || item.m) : item.m;
    const meta = [item.a, (d && d.year) || item.y, d && d.medium && String(d.medium).replace(/\s*\(.*\)$/, ""), d && d.dims, museum].filter(Boolean).map(String);
    $("#lMeta").textContent = [...new Set(meta)].join(" · ");
    const cap = d ? d.caption || (d.body && d.body[0] && String(d.body[0].p).split(/\n/)[0]) || "" : "";
    lowerCap = cap; paintDesc();
    { const cc = LA.ccCredit(d); $("#credit").textContent = cc ? cc.text : d && d.kind === "photo" ? d.credit || "" : ""; }
    // 하단 고정 링크: 이 작가 더 보기 · 이 테마로 이어 듣기 (상세 데이터가 온 뒤에만).
    // 이미 같은 테마 목록을 듣고 있으면 테마 링크는 숨긴다.
    const lk = $("#lLinks");
    if (lk) {
      const as = [];
      if (d && d.artist_id) as.push(`<a href="${LA.collectionUrl("artist", d.artist_id)}">이 작가 더 보기</a>`);
      const th = d && d.themes && d.themes[0];
      if (th && listRef !== "theme:" + th) as.push(`<a href="${LA.frameUrl({ list: "theme:" + th, go: 1 })}">이 테마로 이어 듣기</a>`);
      lk.innerHTML = as.join("");
      lk.hidden = !as.length;
    }
    syncFav();
    showLower(true);
  }
  function showLower(fresh) {
    clearTimeout(lowerTimer);
    const speaking = docentActive();
    const hide = S.lower === "off" && !speaking;
    P.classList.toggle("lower-hidden", hide);
    if (!hide && S.lower === "auto" && fresh && !speaking) lowerTimer = setTimeout(() => { if (!docentActive()) P.classList.add("lower-hidden"); }, 12000);
  }
  function renderNext() {
    const nx = list.items[order[(pos + 1) % order.length]];
    $("#nextUp").hidden = !nx || order.length < 2;
    if (!nx) return;
    $("#nextImg").referrerPolicy = "no-referrer";
    { const ni = $("#nextImg"); ni.dataset.fb = nx.th && nx.im && nx.th !== nx.im ? nx.im : ""; ni.classList.remove("img-miss"); ni.setAttribute("data-lds-blur", ""); ni.onerror = () => LA.imgFail(ni); ni.src = nx.th || nx.im; LA.whenMotion((m) => m.blurImages && m.blurImages(ni)); }
    $("#nextTitle").textContent = nx.t;
  }

  // ============================================================ 3) 도슨트 · 챕터
  const heardArtists = new Set(); // 이번 감상에서 이미 들려준 작가 소개 (같은 작가가 이어지면 반복하지 않음)
  function docentLines(d) {
    const all = ((d && d.docent) || []).filter((l) => l && l.t);
    if (!all.length || all.every((l) => l.g === "meta")) return { lines: [], audio: null };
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
  const CH_NAME = { meta: "소개", story: "작품 이야기", note: "큐레이터 해설", wiki: "백과사전 속 작품", artist: "작가 이야기", en: "영문 해설", take: "한 줄 정리" };
  /** 챕터: 빌드가 붙인 묶음(g)으로 나누고, 4문장 넘는 묶음은 쪼갠다. 묶음 정보가 없으면 3문장씩 */
  function buildChapters(ls) {
    const out = [];
    if (!ls.some((l) => l.g)) {
      for (let i = 0; i < ls.length; i += 3) out.push({ name: "해설 " + (out.length + 1), from: i, to: Math.min(ls.length, i + 3) - 1 });
      return out;
    }
    let i = 0;
    while (i < ls.length) {
      const g = ls[i].g || "body";
      let j = i;
      while (j + 1 < ls.length && (ls[j + 1].g || "body") === g) j++;
      const name = CH_NAME[g] || (out.length ? "해설" : "소개");
      const n = j - i + 1, parts = n > 4 ? Math.ceil(n / 4) : 1, per = Math.ceil(n / parts);
      for (let k = 0; k < parts; k++) out.push({ name: parts > 1 ? `${name} ${k + 1}` : name, from: i + k * per, to: Math.min(j, i + (k + 1) * per - 1) });
      i = j + 1;
    }
    return out;
  }
  const docentActive = () => S.docent && lines.length > 0 && docent.state !== "idle";
  function resv() {
    const p = P.classList.contains("portrait");
    const has = S.docent && lines.length > 0;
    P.style.setProperty("--resv", `calc(${has ? (p ? 850 : 356) : p ? 560 : 56}px * var(--u))`);
  }
  function prepareDocent() {
    if (isWallMode) {
      // 배경화면 액자: 해설·자막 없이 사진만 — 화면 전환 간격으로 넘긴다
      lines = []; chapters = []; tl = null; P.classList.add("no-script"); resv(); renderScript(); renderBar(); setSub(-1);
      schedule(intervalMs()); return;
    }
    const r = S.docent ? docentLines(detail) : { lines: [], audio: null };
    lines = r.lines;
    docent.textOnly = S.voice === "text";
    docent.load(lines, r.audio);
    chapters = lines.length ? buildChapters(lines) : [];
    tl = lines.length ? docent.timeline() : null;
    P.classList.toggle("no-script", !lines.length);
    resv(); layoutMat(slides[slot]);
    renderScript(); renderBar(); setSub(-1);
    if (!lines.length) { schedule(intervalMs()); return; }
    clearTimeout(timer); progDur = 0;
    const token = showToken;
    setTimeout(() => { if (token === showToken && playing && S.docent && docent.state === "idle") docent.play(lines, r.audio, 0); }, 1200);
  }
  function startDocent() { if (detail) { docent.stop(); prepareDocent(); } }
  function quoteEm(t) { return esc(t).replace(/(“[^”]{1,60}”|‘[^’]{1,40}’|〈[^〉]{1,40}〉|《[^》]{1,40}》|「[^」]{1,40}」)/g, "<em>$1</em>"); }
  function setSub(i) {
    const L = (k) => (k >= 0 && k < lines.length ? lines[k] : null);
    const c = L(i), p = L(i - 1), n = L(i + 1);
    $("#subPrev").textContent = c && p ? p.t : "";
    $("#subCur").innerHTML = c ? quoteEm(c.t) : lines.length ? `<span style="color:var(--dim)">${S.voice === "text" ? "자막 해설이" : "도슨트가"} 곧 시작돼요</span>` : "";
    $("#subCur").lang = c && c.l === "en" ? "en" : "ko";
    $("#subNext").textContent = c && n ? "다음 · " + n.t : "";
    document.querySelectorAll("#scriptBody li").forEach((li) => { const k = Number(li.dataset.i); li.classList.toggle("cur", k === i); li.classList.toggle("done", k < i); });
    if (i >= 0 && scriptOn && performance.now() - userScrollT > 4000) { const li = $(`#scriptBody li[data-i="${i}"]`); if (li) li.scrollIntoView({ block: "center", behavior: "smooth" }); }
    document.querySelectorAll("#pbLabels span").forEach((s) => { const ch = chapters[Number(s.dataset.c)]; s.classList.toggle("on", !!ch && i >= ch.from && i <= ch.to); });
  }
  function onDocentLine(i) { setSub(i); if (i >= 0) { clearTimeout(lowerTimer); P.classList.remove("lower-hidden"); } }
  let voiceMode = "";
  function onDocentState(state, mode) {
    if (state === "playing") voiceMode = mode;
    const vn = document.querySelector("#settingsPanel #voiceNote");
    if (vn && state === "playing") vn.textContent = mode === "audio" ? "지금 해설: 미리 녹음한 신경망 음성" : mode === "speech" ? "지금 해설: 이 기기의 내장 음성 (기기마다 음질이 달라요)" : "지금 해설: 음성 없이 자막만";
    duckTarget();
  }
  function onDocentEnd() {
    setSub(-1);
    duckTarget();
    if (!playing || docent.loop) return;
    if (S.lower === "auto") lowerTimer = setTimeout(() => P.classList.add("lower-hidden"), 4000);
    const rest = S.dur === "docent" ? 6000 : Math.max(6000, intervalMs() - (performance.now() - workT0));
    schedule(rest);
  }
  const intervalMs = () => (S.dur === "docent" ? 180 : Number(S.dur) || 180) * 1000;
  function schedule(ms) {
    clearTimeout(timer);
    progT0 = performance.now(); progDur = ms;
    if (playing) timer = setTimeout(() => show(1), ms);
  }

  // ============================================================ 포커스 스크립트 서랍
  let userScrollT = 0;
  $("#scriptBody").addEventListener("wheel", () => (userScrollT = performance.now()), { passive: true });
  $("#scriptBody").addEventListener("touchmove", () => (userScrollT = performance.now()), { passive: true });
  const msAtLine = (i) => (tl ? tl.marks[i] || 0 : 0);
  const chEnd = (ch) => (tl ? (ch.to + 1 < tl.marks.length ? tl.marks[ch.to + 1] : tl.dur) : 0);
  function renderScript() {
    const el = $("#scriptBody");
    if (!lines.length) {
      el.innerHTML = `<p class="ds" style="padding:20px 0">${S.docent ? "이 작품은 도슨트 해설이 없어요. 작품 정보는 ⓘ 에서 볼 수 있어요." : "도슨트가 꺼져 있어요. 아래 ‘도슨트’ 버튼으로 켤 수 있어요."}</p>`;
      return;
    }
    el.innerHTML = chapters.map((ch, c) => `<section class="ch" data-c="${c}"><h4><button type="button" class="go-ch" data-seek="${ch.from}"><span class="n">${String(c + 1).padStart(2, "0")}</span>${esc(ch.name)}</button>
        <span class="r">${fd(msAtLine(ch.from))}–${fd(chEnd(ch))}</span><button type="button" class="lp" data-loop="${c}" aria-pressed="false">⟲ 반복</button></h4>
        <ul>${lines.slice(ch.from, ch.to + 1).map((l, k) => { const i = ch.from + k; return `<li data-i="${i}"${l.l === "en" ? ' lang="en"' : ""}><button type="button" data-seek="${i}"><span class="ts">${fd(msAtLine(i))}</span><p>${esc(l.t)}</p></button></li>`; }).join("")}</ul></section>`).join("");
    syncLoopUI();
  }
  $("#scriptBody").addEventListener("click", (e) => {
    const lp = e.target.closest("[data-loop]");
    if (lp) { const ch = chapters[Number(lp.dataset.loop)]; if (isLoop(ch.from, ch.to)) clearLoop(); else setLoopIdx(ch.from, ch.to); return; }
    const s = e.target.closest("[data-seek]");
    if (s) seekLine(Number(s.dataset.seek));
  });
  function toggleScript(on) {
    scriptOn = on == null ? !scriptOn : on;
    $("#script").hidden = !scriptOn;
    P.classList.toggle("script-open", scriptOn);
    $("#btnScript").setAttribute("aria-pressed", String(scriptOn));
    if (scriptOn) { const li = $("#scriptBody li.cur"); if (li) li.scrollIntoView({ block: "center" }); }
    setTimeout(() => { layoutSlide(slides[slot], currentWork); layoutMat(slides[slot]); renderBar(); }, 50);
    setTimeout(relayoutStage, 460); // 무대 폭이 줄었다 늘어나는 전환(.35초)이 끝난 뒤 한 번 더
  }
  // 무대 크기가 바뀌면(포커스 스크립트 열고 닫기 등) 그림 배치를 새 크기로 다시 맞춘다 — 전환 도중의 어중간한 크기에 머물지 않게
  function relayoutStage() { if (!currentWork) return; layoutSlide(slides[slot], currentWork); layoutMat(slides[slot]); renderBar(); }
  if (window.ResizeObserver) { let rq = 0; new ResizeObserver(() => { if (rq) return; rq = requestAnimationFrame(() => { rq = 0; relayoutStage(); }); }).observe($("#stage")); }
  $("#btnScript").addEventListener("click", () => toggleScript());
  document.querySelector("[data-close-script]").addEventListener("click", () => toggleScript(false));

  // ============================================================ 구간 반복 · 문장 반복 · 속도
  let loopIdx = null; // [from, to] 문장 범위
  const isLoop = (a, b) => loopIdx && loopIdx[0] === a && loopIdx[1] === b;
  function ensurePlaying() { if (!playing) setPlaying(true); if (docent.state === "idle" && lines.length) docent.play(lines, docent.audio, loopIdx ? loopIdx[0] : 0); }
  function setLoopIdx(a, b, fromSentence) {
    if (!tl) return;
    loopIdx = [Math.min(a, b), Math.max(a, b)];
    sentenceLoop = !!fromSentence;
    const A = tl.marks[loopIdx[0]] || 0, B = loopIdx[1] + 1 < tl.marks.length ? tl.marks[loopIdx[1] + 1] : tl.dur;
    docent.setLoop(A, B);
    clearTimeout(timer);
    ensurePlaying();
    if (docent.i < loopIdx[0] || docent.i > loopIdx[1]) docent.seek(loopIdx[0]);
    syncLoopUI(0);
  }
  function clearLoop() { loopIdx = null; sentenceLoop = false; abState = 0; abA = null; docent.setLoop(null); syncLoopUI(); }
  function syncLoopUI(n) {
    const on = !!loopIdx;
    const rep = $("#subRep");
    rep.hidden = !on;
    if (on) {
      const k = (docent.loop && docent.loop.n) || n || 0;
      rep.textContent = sentenceLoop ? `⟲ 이 문장 반복 중 · ${k + 1}회째` : `⟲ 구간 반복 중 · ${loopIdx[0] + 1}–${loopIdx[1] + 1}번째 문장 · ${k + 1}회째`;
    }
    const ab = $("#btnAB");
    ab.setAttribute("aria-pressed", String((on && !sentenceLoop) || abState === 1));
    ab.textContent = abState === 1 ? "B 지점 누르기" : on && !sentenceLoop ? "구간 반복 해제" : "구간 반복 A–B";
    $("#btnRepeat").setAttribute("aria-pressed", String(on && sentenceLoop));
    $("#btnRepeat").textContent = on && sentenceLoop ? "문장 반복 해제" : "문장 반복";
    document.querySelectorAll("#scriptBody .ch").forEach((s) => { const ch = chapters[Number(s.dataset.c)]; const m = !!ch && isLoop(ch.from, ch.to); s.classList.toggle("loop", m); const b = s.querySelector(".lp"); if (b) { b.setAttribute("aria-pressed", String(m)); b.textContent = m ? "⟲ 반복 중" : "⟲ 반복"; } });
    $("#btnRate").textContent = S.rate.toFixed(1) + "×";
  }
  function pressAB() {
    if (!lines.length) return;
    if (loopIdx && !sentenceLoop) { clearLoop(); toast("구간 반복을 껐어요"); return; }
    const i = Math.max(0, docent.i);
    if (abState === 0) { abState = 1; abA = i; syncLoopUI(); toast(`A 지점 · ${i + 1}번째 문장`); ensurePlaying(); return; }
    abState = 0; setLoopIdx(abA, i); toast(`${Math.min(abA, i) + 1}–${Math.max(abA, i) + 1}번째 문장을 반복해요`);
  }
  function pressRepeat() {
    if (!lines.length) return;
    if (loopIdx && sentenceLoop) { clearLoop(); toast("문장 반복을 껐어요"); return; }
    const i = Math.max(0, docent.i);
    abState = 0; setLoopIdx(i, i, true);
  }
  function cycleRate() {
    const R5 = [0.8, 0.9, 1, 1.1, 1.2];
    S.rate = R5[(R5.indexOf(S.rate) + 1) % R5.length] || 1;
    docent.rate = S.rate; save();
    tl = lines.length ? docent.timeline() : null;
    if (loopIdx) setLoopIdx(loopIdx[0], loopIdx[1], sentenceLoop);
    renderScript(); renderBar(); syncLoopUI(); setPressedAll("rate", S.rate);
  }
  $("#btnAB").addEventListener("click", pressAB);
  $("#btnRepeat").addEventListener("click", pressRepeat);
  $("#btnRate").addEventListener("click", cycleRate);
  function seekLine(i) {
    if (!lines.length) return;
    if (loopIdx && (i < loopIdx[0] || i > loopIdx[1])) clearLoop();
    clearTimeout(timer);
    if (!playing) setPlaying(true);
    docent.seek(i);
    setSub(i);
  }

  // ============================================================ 재생바 (챕터 구간 · 문장 눈금 · 드래그)
  const track = $("#pbTrack");
  function renderBar() {
    if (!lines.length || !tl) { track.innerHTML = ""; $("#pbLabels").innerHTML = ""; return; }
    const segDur = (ch) => Math.max(1, chEnd(ch) - msAtLine(ch.from));
    track.innerHTML = chapters.map((ch, c) => {
      const a = msAtLine(ch.from), d = segDur(ch);
      const ticks = [];
      for (let i = ch.from + 1; i <= ch.to; i++) ticks.push(`<span class="tick" style="left:${(((msAtLine(i) - a) / d) * 100).toFixed(2)}%"></span>`);
      return `<div class="sg" data-c="${c}" style="flex:${d.toFixed(0)} 1 0"><i></i>${ticks.join("")}</div>`;
    }).join("") + `<span class="lz" hidden></span><span class="ab" data-ab="a" hidden>A</span><span class="ab" data-ab="b" hidden>B</span><span class="head"></span><span class="tip" hidden></span>`;
    $("#pbLabels").innerHTML = chapters.map((ch, c) => `<span data-c="${c}" style="flex:${segDur(ch).toFixed(0)} 1 0">${esc(ch.name)}<b>${fd(msAtLine(ch.from))}</b></span>`).join("");
    setSub(docent.i);
  }
  // 시간(ms) ↔ 트랙 안 x(px). 구간 사이 틈을 고려해 구간 단위로 계산 (offsetLeft 는 회전과 무관)
  function xOf(ms) {
    const sgs = track.querySelectorAll(".sg");
    for (let c = 0; c < sgs.length; c++) {
      const ch = chapters[c], a = msAtLine(ch.from), b = chEnd(ch);
      if (ms <= b || c === sgs.length - 1) return sgs[c].offsetLeft + Math.max(0, Math.min(1, (ms - a) / Math.max(1, b - a))) * sgs[c].offsetWidth;
    }
    return 0;
  }
  function msAtX(x) {
    const sgs = track.querySelectorAll(".sg");
    for (let c = 0; c < sgs.length; c++) {
      const s = sgs[c];
      if (x <= s.offsetLeft + s.offsetWidth + 3 || c === sgs.length - 1) {
        const ch = chapters[c], a = msAtLine(ch.from), b = chEnd(ch);
        return a + Math.max(0, Math.min(1, (x - s.offsetLeft) / s.offsetWidth)) * (b - a);
      }
    }
    return 0;
  }
  function localX(e) { // 화면 좌표 → 트랙 안 x (회전 고려)
    const r = track.getBoundingClientRect();
    if (R.classList.contains("r90")) return ((e.clientY - r.top) / r.height) * track.offsetWidth;
    if (R.classList.contains("r-90")) return ((r.bottom - e.clientY) / r.height) * track.offsetWidth;
    if (R.classList.contains("flip")) return r.right - e.clientX;
    return e.clientX - r.left;
  }
  const lineAtMs = (ms) => { const m = tl.marks; let i = 0; while (i + 1 < m.length && m[i + 1] <= ms) i++; return i; };
  function showTip(x, ms) {
    const tip = track.querySelector(".tip"); if (!tip) return;
    const i = lineAtMs(ms);
    tip.hidden = false; tip.style.left = x + "px";
    tip.textContent = `${fd(ms)} · ${lines[i].t.slice(0, 40)}${lines[i].t.length > 40 ? "…" : ""}`;
  }
  let dragging = false;
  track.addEventListener("pointerdown", (e) => {
    if (!tl) return;
    dragging = true; track.setPointerCapture(e.pointerId);
    showTip(localX(e), msAtX(localX(e)));
  });
  track.addEventListener("pointermove", (e) => { if (tl && (dragging || e.pointerType === "mouse")) showTip(localX(e), msAtX(localX(e))); });
  track.addEventListener("pointerleave", () => { if (!dragging) { const t = track.querySelector(".tip"); if (t) t.hidden = true; } });
  track.addEventListener("pointerup", (e) => {
    if (!dragging) return;
    dragging = false;
    const t = track.querySelector(".tip"); if (t) t.hidden = true;
    const ms = msAtX(localX(e));
    if (loopIdx) { const i = lineAtMs(ms); if (i < loopIdx[0] || i > loopIdx[1]) clearLoop(); }
    clearTimeout(timer);
    if (!playing) setPlaying(true);
    if (docent.state === "idle") docent.play(lines, docent.audio, lineAtMs(ms));
    docent.seekMs(ms);
  });
  track.addEventListener("keydown", (e) => {
    if (!tl) return;
    const i = Math.max(0, docent.i);
    if (e.key === "ArrowRight") { seekLine(Math.min(lines.length - 1, i + 1)); e.preventDefault(); e.stopPropagation(); }
    if (e.key === "ArrowLeft") { seekLine(Math.max(0, i - 1)); e.preventDefault(); e.stopPropagation(); }
    if (e.key === "Home") { seekLine(0); e.preventDefault(); e.stopPropagation(); }
  });
  $("#pbLabels").addEventListener("click", (e) => { const s = e.target.closest("[data-c]"); if (s) seekLine(chapters[Number(s.dataset.c)].from); });
  (function tickBar() {
    if (started) {
      if (lines.length && tl) {
        const now = docent.state === "idle" ? (docent._ended ? tl.dur : 0) : docent.position();
        const sgs = track.querySelectorAll(".sg");
        sgs.forEach((s, c) => {
          const ch = chapters[c], a = msAtLine(ch.from), b = chEnd(ch);
          s.firstChild.style.width = (Math.max(0, Math.min(1, (now - a) / Math.max(1, b - a))) * 100).toFixed(2) + "%";
          s.classList.toggle("loop", !!loopIdx && ch.from >= loopIdx[0] && ch.to <= loopIdx[1]);
        });
        const head = track.querySelector(".head");
        if (head) head.style.left = xOf(now) + "px";
        const lz = track.querySelector(".lz"), A = track.querySelector('[data-ab="a"]'), B = track.querySelector('[data-ab="b"]');
        if (lz) {
          const on = !!loopIdx || abState === 1;
          const a = loopIdx ? msAtLine(loopIdx[0]) : abA != null ? msAtLine(abA) : 0;
          const b = loopIdx ? (loopIdx[1] + 1 < tl.marks.length ? tl.marks[loopIdx[1] + 1] : tl.dur) : a;
          lz.hidden = !loopIdx; A.hidden = !on; B.hidden = !loopIdx;
          if (on) { const xa = xOf(a), xb = xOf(b); lz.style.left = xa + "px"; lz.style.width = Math.max(2, xb - xa) + "px"; A.style.left = xa + "px"; B.style.left = xb + "px"; }
        }
        $("#pbTime").innerHTML = `<b>${fd(now)}</b> / ${fd(tl.dur)}`;
        track.setAttribute("aria-valuenow", String(Math.round((now / tl.dur) * 100)));
        track.setAttribute("aria-valuetext", `${fd(now)} / ${fd(tl.dur)}`);
      } else if (list) {
        const el = progDur ? Math.min(progDur, (playing ? performance.now() : pausedAt || performance.now()) - progT0) : 0;
        $("#miniL").textContent = `작품 ${pos + 1} / ${fmt(order.length)}`;
        $("#miniFill").style.width = progDur ? ((el / progDur) * 100).toFixed(2) + "%" : "0";
        $("#miniR").textContent = playing ? `다음 작품까지 ${fd(Math.max(0, progDur - el))}` : "일시정지";
        $("#pbTime").innerHTML = `<b>${fd(el)}</b> / ${fd(progDur)}`;
      }
    }
    requestAnimationFrame(tickBar);
  })();

  // ============================================================ 재생 · 정지
  let pausedAt = 0;
  function setPlaying(v) {
    playing = v;
    $("#btnPlay").innerHTML = icon(v ? "pause" : "play");
    $("#btnPlay").setAttribute("aria-label", v ? "일시정지" : "재생");
    if (v) {
      const rest = progDur ? Math.max(4000, progDur - (pausedAt - progT0)) : intervalMs();
      if (S.docent && lines.length && docent.state === "paused") docent.resume();
      else if (S.docent && lines.length && docent.state === "idle" && !docent._ended) docent.play(lines, docent.audio, Math.max(0, docent.i));
      else if (!docentActive()) schedule(rest);
      if (bgmOn) resumeBgm();
    } else {
      pausedAt = performance.now();
      clearTimeout(timer);
      docent.pause();
      bgm.pause();
    }
  }

  // ============================================================ 배경음악 (도슨트 중 볼륨 낮춤)
  // 배경음악 mp3는 1MB가 넘는다 — 처음부터 자동으로 받지 않고, 사용자가 재생 버튼·화면을 누른 뒤에만 넣는다.
  const bgm = new Audio();
  bgm.preload = "none";
  let bgmQueue = [], bgmIdx = 0, bgmOn = false, bgmUrl = null;
  async function bgmPlayCurrent() {
    if (!bgmQueue.length) return;
    const t = bgmQueue[bgmIdx % bgmQueue.length];
    if (bgmUrl) { URL.revokeObjectURL(bgmUrl); bgmUrl = null; }
    bgm.src = t.local ? (bgmUrl = await LA.localMusic.url(t.local)) : t.src;
    $("#musicName").textContent = t.title;
    bgm.play().catch(needTap);
  }
  // 음악은 켜져 있지만 아직 소스를 안 넣은 상태(자동 시작 직후)면 사용자 제스처 때 여기서 처음 받는다
  function resumeBgm() {
    if (!bgmOn) return;
    if (bgm.src && !bgm.ended) bgm.play().catch(needTap);
    else bgmPlayCurrent();
  }
  bgm.addEventListener("ended", () => { bgmIdx++; bgmPlayCurrent(); });
  bgm.addEventListener("error", () => { if (bgmOn && bgmQueue.length > 1 && bgmIdx < bgmQueue.length * 2) { bgmIdx++; bgmPlayCurrent(); } });
  async function setBgm(on, gesture) {
    bgmOn = on;
    $("#btnMusic").setAttribute("aria-pressed", String(on));
    if (on) {
      bgmQueue = await musicTracks();
      if (!bgmQueue.length) { bgmOn = false; $("#btnMusic").setAttribute("aria-pressed", "false"); $("#musicName").textContent = "음악 꺼짐"; if (S.musicSrc !== "off") toast("고른 음악이 없어요 · 설정에서 곡을 골라 주세요"); return; }
      bgm.volume = 0;
      $("#musicName").textContent = (bgmQueue[bgmIdx % bgmQueue.length] || {}).title || "음악";
      if (gesture) resumeBgm();  // 자동 시작(go=1)은 재생 버튼을 누르기 전까지 mp3를 받지 않는다
    } else { bgm.pause(); $("#musicName").textContent = "음악 꺼짐"; }
    LA.prefs.update((p) => { p.music.enabled = on; });
    duckTarget();
  }
  let bgmTarget = 0;
  function duckTarget() {
    const m = LA.prefs.get().music;
    const vol = m.volume == null ? 0.35 : m.volume;
    const speaking = docent.state === "playing" && voiceMode !== "text" && S.voice !== "text";
    bgmTarget = speaking && m.duck !== false ? vol * (duck() / 100) : vol;
    $("#musicDuck").textContent = bgmOn && speaking && duck() < 100 ? `· 도슨트 중 ${duck()}%` : "";
  }
  (function ease() { if (bgmOn) bgm.volume = Math.max(0, Math.min(1, bgm.volume + (bgmTarget - bgm.volume) * 0.08)); requestAnimationFrame(ease); })();
  $("#btnMusic").addEventListener("click", () => { if (S.musicSrc === "off") S.musicSrc = "pick"; setBgm(!bgmOn, true); });

  // 브라우저가 자동 재생을 막으면 한 번 눌러 달라고 안내
  function needTap() { if (started) $("#tapHint").hidden = false; }
  function unlockSound() {
    $("#tapHint").hidden = true;
    LA.Docent.unlock();
    enterFs();
    if (bgmOn) resumeBgm();
    if (playing && S.docent && lines.length && docent.state !== "playing") docent.play(lines, docent.audio, Math.max(0, docent.i));
  }
  $("#tapBtn").addEventListener("click", unlockSound);

  // ============================================================ 화면 상태 반영
  function applySettings() {
    const m = effMode();
    P.classList.remove("mode-fit", "mode-fill", "mode-cinematic");
    P.classList.add("mode-" + m);
    P.classList.toggle("is-wallpaper", isWallMode);
    P.classList.toggle("caption-quiet", S.caption === "quiet");
    P.classList.toggle("big-text", !!S.bigText);
    P.classList.toggle("mat-on", S.mat !== "off" && m === "fit");
    applyNight();
    slides.forEach(layoutMat);
    $("#btnDocent").setAttribute("aria-pressed", String(!!S.docent));
    $("#clock").hidden = !S.clock;
    docent.rate = S.rate;
    ["mode", "flip", "rotate", "dur", "rate", "lower", "caption", "mat", "order"].forEach((k) => setPressedAll(k, S[k]));
    $("#btnShuffle").setAttribute("aria-pressed", String(S.order === "shuffle"));
    $("#plShuffle").setAttribute("aria-pressed", String(S.order === "shuffle"));
    setPressedAll("voice", S.voice);
    $("#segMode [data-v='cinematic']").setAttribute("aria-pressed", String(S.mode !== "fit"));
    document.querySelectorAll("[data-settings] input[data-key]").forEach((i) => (i.checked = !!S[i.dataset.key]));
    syncLoopUI();
    save();
  }
  function applyNight() { const h = new Date().getHours(); P.classList.toggle("night", !!S.night && (h >= 22 || h < 7)); }
  setInterval(applyNight, 60000);
  function tickClock() { const d = new Date(); $("#clock").textContent = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; }
  setInterval(tickClock, 15000); tickClock();
  function toast(msg) { const t = document.createElement("div"); t.className = "toast"; t.setAttribute("role", "status"); t.textContent = msg; R.appendChild(t); setTimeout(() => t.remove(), 1800); }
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
    /* LDS §32-1 하트 터뜨리기 — 켜는 클릭에서만 1회 */
    if (on) LA.whenMotion((m) => m.heartBurst && m.heartBurst($("#btnFav"), { size: 96 }));
  });

  /* LDS §32-7 당기면 늘어나기 — 설정 화면은 맨 위 당겨 새로고침, 재생목록 패널은 목록 다시 그리기 */
  LA.bindPull(document.documentElement, { content: document.documentElement, onRefresh: () => { if (!started) location.reload(); } });
  LA.bindPull($("#plBody"), { onRefresh: () => { plKey = ""; plRender(true); } });

  // ============================================================ 컨트롤 자동 숨김 · 전체화면 · 화면 꺼짐 방지
  let idleT = null;
  function wake() {
    if (!started) return;
    P.classList.remove("idle");
    clearTimeout(idleT);
    idleT = setTimeout(() => { if (!document.querySelector(".sheet:not([hidden])") && !dragging) P.classList.add("idle"); }, 3500);
  }
  ["mousemove", "pointerdown", "keydown"].forEach((e) => addEventListener(e, wake, { passive: true }));
  function enterFs() {
    const el = document.documentElement, fn = el.requestFullscreen || el.webkitRequestFullscreen;
    if (fn && !document.fullscreenElement) { try { const r = fn.call(el); if (r && r.catch) r.catch(() => {}); } catch (e) { /* iOS 사파리 미지원 */ } }
  }
  function exitFs() { if (document.fullscreenElement || document.webkitFullscreenElement) { try { const r = (document.exitFullscreen || document.webkitExitFullscreen).call(document); if (r && r.catch) r.catch(() => {}); } catch (e) { /* 무시 */ } } }
  function toggleFs() { if (document.fullscreenElement || document.webkitFullscreenElement) exitFs(); else enterFs(); }
  document.addEventListener("fullscreenchange", () => { $("#btnFs").innerHTML = icon(document.fullscreenElement ? "shrink" : "expand"); });
  let wakeLock = null;
  async function keepAwake() { try { if ("wakeLock" in navigator) wakeLock = await navigator.wakeLock.request("screen"); } catch (e) { /* 미지원 */ } }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && started) keepAwake(); });

  // ============================================================ 패널 (해설 · 설정) — 대화상자처럼 포커스 가두기
  let sheetOpener = null;
  const focusables = (el) => [...el.querySelectorAll('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')].filter((x) => !x.disabled && x.offsetParent !== null);
  function showSheetScrim(on) {
    const bd = $("#sheetBd"); if (!bd) return;
    if (on) { bd.hidden = false; requestAnimationFrame(() => bd.classList.add("is-on")); }
    else { bd.classList.remove("is-on"); setTimeout(() => { if (!document.querySelector(".sheet:not([hidden])")) bd.hidden = true; }, 200); }
  }
  function openSheet(id) {
    if (!document.querySelector(".sheet:not([hidden])")) sheetOpener = document.activeElement;
    document.querySelectorAll(".sheet").forEach((s) => (s.hidden = s.id !== id));
    $("#btnPlaylist").setAttribute("aria-pressed", String(id === "listPanel"));
    showSheetScrim(true);
    wake();
    const sh = document.getElementById(id);
    requestAnimationFrame(() => { const f = focusables(sh); (f[1] || f[0] || sh).focus(); });
  }
  function closeSheets() {
    const wasOpen = !!document.querySelector(".sheet:not([hidden])");
    document.querySelectorAll(".sheet").forEach((s) => (s.hidden = true));
    $("#btnPlaylist").setAttribute("aria-pressed", "false");
    showSheetScrim(false);
    if (wasOpen && sheetOpener && document.contains(sheetOpener)) { try { sheetOpener.focus(); } catch (e) { /* 무시 */ } }
    sheetOpener = null;
  }
  $("#sheetBd").addEventListener("click", closeSheets);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const sh = document.querySelector(".sheet:not([hidden])"); if (!sh) return;
    const f = focusables(sh); if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    else if (!sh.contains(document.activeElement)) { e.preventDefault(); f[0].focus(); }
  });
  document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", closeSheets));
  // ---------- 재생목록: 지금 순서대로 모든 작품을 보고, 눌러서 바로 그 작품으로
  const PL_ROW = 72;
  let plKey = "";
  function plRender(force) {
    const body = $("#plBody"), box = $("#plIn"), n = order.length;
    box.style.height = n * PL_ROW + "px";
    const a = Math.max(0, Math.floor(body.scrollTop / PL_ROW) - 5), b = Math.min(n, Math.ceil((body.scrollTop + (body.clientHeight || 640)) / PL_ROW) + 5);
    const key = `${a}-${b}-${pos}-${order.length}-${order[0]}`;
    if (!force && key === plKey) return;
    plKey = key;
    let h = "";
    for (let i = a; i < b; i++) {
      const it = list.items[order[i]]; if (!it) continue;
      const now = i === pos;
      h += `<button type="button" class="pl-row${now ? " cur" : ""}" style="top:${i * PL_ROW}px" data-i="${i}"${now ? ' aria-current="true"' : ""}>
        <span class="n">${i + 1}</span><span class="th">${LA.img(it.th || it.im, "", "", "", { w: 92, h: 56, f: it.f, fb: it.fb })}</span>
        <span class="tx"><b>${esc(it.t)}</b><small>${esc([it.a, it.y].filter(Boolean).join(" · "))}</small></span>${it.s ? '<span class="dc">도슨트</span>' : ""}${now ? '<span class="now">재생 중</span>' : ""}</button>`;
    }
    box.innerHTML = h;
  }
  function openPlaylist() {
    if (!list) return;
    const ORD = { list: "추천순", shuffle: "셔플", chrono: "연대순", artist: "작가별" };
    $("#plSub").textContent = `${listTitle()} · ${fmt(order.length)}점 · ${ORD[S.order] || ""}${S.docFirst && S.docent && list.items.some((x) => x.s) ? " · 도슨트 있는 작품 먼저" : ""}`;
    openSheet("listPanel");
    plKey = ""; $("#plBody").scrollTop = Math.max(0, (pos - 3) * PL_ROW); plRender(true);
  }
  let plRaf = 0;
  $("#plBody").addEventListener("scroll", () => { if (!plRaf) plRaf = requestAnimationFrame(() => { plRaf = 0; plRender(); }); }, { passive: true });
  $("#plBody").addEventListener("click", (e) => {
    const r = e.target.closest(".pl-row"); if (!r) return;
    const i = Number(r.dataset.i); closeSheets();
    if (i !== pos) show(i - pos);
  });
  $("#plHere").addEventListener("click", () => { $("#plBody").scrollTop = Math.max(0, (pos - 3) * PL_ROW); plRender(true); });
  $("#plShuffle").addEventListener("click", () => { setShuffle(S.order !== "shuffle"); openPlaylistRefresh(); });
  function openPlaylistRefresh() { const ORD = { list: "추천순", shuffle: "셔플", chrono: "연대순", artist: "작가별" }; $("#plSub").textContent = `${listTitle()} · ${fmt(order.length)}점 · ${ORD[S.order] || ""}`; $("#plBody").scrollTop = Math.max(0, (pos - 3) * PL_ROW); plRender(true); }
  const togglePlaylist = () => { if (!$("#listPanel").hidden) closeSheets(); else openPlaylist(); };
  $("#btnPlaylist").addEventListener("click", (e) => {
    if (!$("#listPanel").hidden) { closeSheets(); return; }
    LA.motionOpen(e.currentTarget, () => openPlaylist(), "#listPanel");
  });
  $("#btnShuffle").addEventListener("click", () => setShuffle(S.order !== "shuffle"));
  function renderInfo() {
    const item = cur(), d = detail || {};
    const sections = (d.body || []).map((b) => `<h4>${esc(b.h)}</h4><p>${esc(b.p)}</p>`).join("");
    const note = d.artist_note && d.artist_note.p ? `<div class="artist-note"><h4>작가에 대하여 · ${esc(item.a)}</h4><p>${esc(d.artist_note.p)}</p></div>` : "";
    const meta = [d.year || item.y, d.medium, d.dims, d.museum_name].filter(Boolean).map(esc).join(" · ");
    // 사진은 정적 상세 페이지 대신 액자로 바로 열리므로 '작품 상세 보기'를 두지 않는다 (누르면 같은 화면으로 되돌아온다)
    const detailLink = String(listRef).indexOf("work:") === 0 || d.kind === "photo" ? ""
      : `<p style="margin-top:24px"><a class="btn btn-line btn-sm" href="${LA.workUrl(item.i, listRef)}">작품 상세 보기 ${icon("arrow")}</a></p>`;
    $("#infoBody").innerHTML = `<h3>${esc(item.t)}</h3>${d.title_en ? `<p class="faint">${esc(d.title_en)}</p>` : ""}${d.title_ko_ref ? `<p class="faint" title="공식 한글명이 아닌 기계 번역입니다">참고 번역(기계 번역) · ${esc(d.title_ko_ref)}</p>` : ""}
      <p class="muted" style="margin-top:6px">${esc(item.a || "")}</p><p class="faint small" style="margin-top:6px">${meta}</p>
      ${sections || (d.desc_en ? `<h4>MUSEUM NOTE</h4><p lang="en">${esc(d.desc_en)}</p>` : '<p class="faint" style="margin-top:20px">아직 이 작품만의 해설이 없습니다.</p>')}
      ${note}${detailLink}`;
  }
  $("#btnInfo").addEventListener("click", (e) => { renderInfo(); LA.motionOpen(e.currentTarget, () => openSheet("infoPanel"), "#infoPanel"); });
  $("#btnSettings").addEventListener("click", (e) => { applySettings(); LA.motionOpen(e.currentTarget, () => openSheet("settingsPanel"), "#settingsPanel"); });

  // ============================================================ 버튼 · 키 · 스와이프
  const nextWork = () => { clearLoop(); show(1); };
  const prevWork = () => { clearLoop(); show(-1); };
  $("#btnPlay").addEventListener("click", () => setPlaying(!playing));
  $("#btnNext").addEventListener("click", nextWork);
  $("#btnPrev").addEventListener("click", prevWork);
  $("#nextUp").addEventListener("click", nextWork);
  $("#btnFs").addEventListener("click", toggleFs);
  function stopMediaForLeave() {
    clearTimeout(timer); clearTimeout(lowerTimer);
    try { docent.stop(); } catch (e) {}
    clearLoop();
    try { bgm.pause(); bgmOn = false; } catch (e) {}
    try { if (wakeLock) wakeLock.release(); } catch (e) {}
    exitFs();
  }
  function goHome() {
    stopMediaForLeave();
    try {
      const ref = document.referrer;
      if (ref) {
        const u = new URL(ref);
        if (u.origin === location.origin && !/\/frame\.html$/i.test(u.pathname)) {
          if (history.length > 1) { history.back(); return; }
          location.href = ref;
          return;
        }
      }
    } catch (e) {}
    location.href = "index.html";
  }
  $("#btnExit").addEventListener("click", exitPlayer);
  $("#btnHome").addEventListener("click", goHome);
  const brandHomeEl = $("#brandHome");
  if (brandHomeEl) brandHomeEl.addEventListener("click", () => { stopMediaForLeave(); });
  $("#btnList").addEventListener("click", exitPlayer);

  function toggleDocent() {
    S.docent = !S.docent;
    if (S.voice === "off") S.voice = "voice";
    clearLoop();
    if (S.docent) startDocent(); else { docent.stop(); lines = []; chapters = []; tl = null; P.classList.add("no-script"); resv(); renderScript(); renderBar(); setSub(-1); schedule(Math.max(8000, intervalMs() - (performance.now() - workT0))); }
    applySettings(); showLower(true);
    toast(S.docent ? "도슨트를 켰어요" : "도슨트를 껐어요");
  }
  $("#btnDocent").addEventListener("click", toggleDocent);
  $("#segMode").addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (!b) return; S.mode = b.dataset.v; applySettings(); if (currentWork) { setKenBurns(slides[slot], currentWork); setMatColor(slides[slot], detail && detail.palette); } });
  $("#segOrient").addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (!b) return; S.auto = false; S.orient = b.dataset.v; applySettings(); layout(); resv(); });
  function cycleMode() { const M = ["fit", "cinematic", "fill"]; S.mode = M[(M.indexOf(S.mode) + 1) % M.length]; applySettings(); if (currentWork) setKenBurns(slides[slot], currentWork); setMatColor(slides[slot], detail && detail.palette); toast(MODE_NAME[S.mode]); }
  document.addEventListener("keydown", (e) => {
    if (!started || e.target.closest("input, textarea, select")) return;
    if (document.querySelector(".sheet:not([hidden])") && e.key !== "Escape") return;
    const k = e.key, hasDoc = lines.length > 0;
    if (k === "ArrowRight") { hasDoc ? seekLine(Math.min(lines.length - 1, Math.max(0, docent.i) + 1)) : nextWork(); }
    else if (k === "ArrowLeft") { hasDoc ? seekLine(Math.max(0, docent.i - 1)) : prevWork(); }
    else if (k === "ArrowDown" || k === "PageDown" || k === "MediaTrackNext") nextWork();
    else if (k === "ArrowUp" || k === "PageUp" || k === "MediaTrackPrevious") prevWork();
    else if (k === " " || k === "MediaPlayPause") { if (e.target.closest("button")) return; setPlaying(!playing); }
    else if (k === "r" || k === "R") pressRepeat();
    else if (k === "a" || k === "A") pressAB();
    else if (k === "d" || k === "D") toggleDocent();
    else if (k === "s" || k === "S") toggleScript();
    else if (k === "m" || k === "M") cycleMode();
    else if (k === "o" || k === "O") { S.auto = false; S.orient = S.orient === "portrait" ? "landscape" : "portrait"; applySettings(); layout(); resv(); }
    else if (k === "v" || k === "V") { S.flip = S.flip ? 0 : 1; applySettings(); layout(); resv(); toast(S.flip ? "화면을 180° 뒤집었어요" : "뒤집기를 껐어요"); }
    else if (k === "i" || k === "I") { renderInfo(); openSheet("infoPanel"); }
    else if (k === "l" || k === "L") togglePlaylist();
    else if (k === "z" || k === "Z") setShuffle(S.order !== "shuffle");
    else if (k === "f" || k === "F") toggleFs();
    else if ((k === "e" || k === "E") && window.LAFX) toggleFxBar();
    else if (k === "Escape") { if (!$("#fxBar").hidden) toggleFxBar(false); else if (document.querySelector(".sheet:not([hidden])")) closeSheets(); else if (scriptOn) toggleScript(false); else if (loopIdx) clearLoop(); else exitPlayer(); }
    else return;
    e.preventDefault();
  });
  // 터치 효과: 지금 걸린 그림을 마우스·터치로 건드리면 입자·물결·렌즈 등으로 반응 (기본 켬 · 설정/상단 '효과' 칩/E 키로 끔)
  if (window.LAFX) { LAFX.attach(R, { getImg: () => document.querySelector(".slide.on .art"), alive: (img) => !!img.closest(".slide.on") }); LAFX.syncUI(); }
  // 효과 고르기 막대: 상단 '효과' 칩을 누르면 하단에 없음·믹스·입자… 목록이 열리고, 다시 누르면 닫힌다
  function toggleFxBar(on) {
    const bar = $("#fxBar"); if (!window.LAFX) return;
    const open = on == null ? bar.hidden : on;
    bar.hidden = !open;
    $("#btnFx").setAttribute("aria-pressed", String(open));
    if (open) { wake(); LAFX.syncUI(); }
  }
  if (window.LAFX) {
    $("#fxBar").innerHTML = LAFX.modes.map(([k, n]) => `<button type="button" data-v="${k}" aria-pressed="false">${n}</button>`).join("");
    $("#btnFx").addEventListener("click", () => toggleFxBar());
    LAFX.syncUI();
  } else $("#btnFx").hidden = true;
  let sw = null;
  $("#stage").addEventListener("pointerdown", (e) => { sw = { x: e.clientX, y: e.clientY, t: performance.now() }; });
  $("#stage").addEventListener("pointerup", (e) => {
    if (!sw) return;
    let dx = e.clientX - sw.x, dy = e.clientY - sw.y;
    if (R.classList.contains("r90")) [dx, dy] = [dy, -dx];
    else if (R.classList.contains("r-90")) [dx, dy] = [-dy, dx];
    else if (R.classList.contains("flip")) [dx, dy] = [-dx, -dy];
    const fast = performance.now() - sw.t < 700;
    sw = null;
    if (fast && Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.4) (dx < 0 ? nextWork : prevWork)();
  });

  // ============================================================ 시작 · 나가기
  const themeMeta = document.querySelector('meta[name="theme-color"]');
  function begin(withGesture) {
    if (!list || !list.items || !list.items.length) { showListError(listRef); return; }
    started = true;
    preview.pause(); previewId = null;
    body.classList.remove("is-setup");
    $("#setup").hidden = true; P.hidden = false;
    if (themeMeta) themeMeta.content = "#0A0B0C";
    if (withGesture) { LA.Docent.unlock(); enterFs(); }
    keepAwake();
    applySettings(); layout();
    setPlaying(true);
    show(0);
    setBgm(S.musicSrc !== "off", withGesture);  // 자동 시작은 소리만 예약 — 사용자가 누를 때 bgm mp3를 받는다
    if (!withGesture) addEventListener("pointerdown", () => { enterFs(); LA.Docent.unlock(); resumeBgm(); }, { once: true });
    wake();
  }
  function exitPlayer() {
    if (!started) return;
    started = false;
    clearTimeout(timer); clearTimeout(lowerTimer);
    docent.stop(); clearLoop();
    setPlaying(false); bgm.pause(); bgmOn = false;
    closeSheets(); toggleScript(false);
    try { if (wakeLock) wakeLock.release(); } catch (e) { /* 무시 */ }
    exitFs();
    P.hidden = true; $("#setup").hidden = false; body.classList.add("is-setup");
    if (themeMeta) themeMeta.content = "#F5F2EC";
    $("#tapHint").hidden = true;
    renderSrc(); renderTracks(); syncSetup();
    $("#goStart").focus();
  }
  $("#goStart").addEventListener("click", () => begin(true));

  (async function init() {
    LA.registerSW();
    applySettings();
    $("#btnPlay").innerHTML = icon("pause");
    try { [F, ERAS] = await Promise.all([LA.facetsCore(), LA.get("eras.json").catch(() => null)]); }
    catch (e) { F = { themes: [], museums: [], artists: [], collections: [] }; }
    F.artists = F.artists || [];
    srcTab = refTab(listRef);
    if (pickedMood && pickedMood.list === listRef) srcTab = "mood";
    if (srcTab === "artist" && !artistsLoaded) { try { await loadArtists(); } catch (e) { /* 작가 탭은 비운 채로 */ } }
    renderTabs();
    const listOk = await loadList(listRef, START);
    startIdForSetup = null;
    if (!pickedMood) pickedMood = LA.MOODS.find((m) => m.list === listRef) || null;
    renderSrc(); renderTracks(); syncSetup();
    if (!listOk) { $("#goStart").disabled = true; return; } // 목록 실패 시 자동 시작하지 않는다
    if (GO || S.autostart) begin(false); // 바로 재생: 소리·전체화면은 브라우저 정책상 한 번 눌러야 켜질 수 있다
  })();
})();
