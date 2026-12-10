/* 렛츠 통합 계정·활동 SDK — lets-auth.js (v2 · 2026-12-08)
   ────────────────────────────────────────────────────────────────────────
   pyw31337.github.io 의 모든 렛츠 서비스가 이 파일 하나로 함께 쓴다.
     <script src="https://pyw31337.github.io/lets/sdk/lets-auth.js?v=sso2"></script>
   서비스 구분은 <html data-lets-app="news"> 또는 주소 첫 조각(/news/…)으로 정한다.

   제공하는 것
     · 통합 로그인 바(로그인·알림 벨·내 활동) — 머리말에 자동으로 붙는다
     · 다크 모드·글자 크기 — 첫 페인트 전에 localStorage 값으로 적용, 로그인하면 서버와 동기화
     · 최근 본 기록 자동 수집(페이지 이동·SPA 제목 변경 감지)
     · 좋아요(♥ 하트, 마이페이지 수집)·취향(👍/👎, 맞춤 추천 학습)·댓글(메모) — 어떤 콘텐츠든 target_url 로 바로 이동
     · 알림 목록·안 읽음 배지·서비스별 알림 수신 설정·웹 푸시 구독
     · 통합 활동(좋아요·최근 본·메모·취향) 드로어, 내보내기, 세션 정리
   OS 기본 alert/confirm/prompt/select 는 쓰지 않는다.
   서버: https://lets-account.pages.dev (window.LETS_ACCOUNT_BASE 로 바꿀 수 있다)
*/
(function () {
  'use strict';
  if (window.LetsAuth) return;

  const SELF = (document.currentScript && document.currentScript.src) || '';
  const SDK_BASE = SELF.replace(/\/[^/]*$/, '');
  const API = (window.LETS_ACCOUNT_BASE || 'https://lets-account.pages.dev').replace(/\/$/, '');
  const VERSION = '20261210g';

  const APPS = {
    lets: '렛츠허브', news: '렛츠뉴스', people: '렛츠피플', insu: '렛츠인슈', law: '렛츠로',
    asset: '렛츠에셋', music: '렛츠뮤직', art: '렛츠아트', calendar: '렛츠캘린더', cctv: '렛츠뷰',
    culture: '렛츠컬처', camp: '렛츠캠핑', meat: '렛츠미트', pick: '렛츠픽', hair: '렛츠헤어',
    all: '포트폴리오', cart: '렛츠카트', metro: '렛츠메트로',
  };

  /* 서비스별 '내 화면' — 마이페이지 안에서 바로 연다 */
  const SERVICE_LINKS = {
    lets: [['내 활동 전체', 'https://pyw31337.github.io/lets/me.html']],
    music: [['취향 분석', 'https://pyw31337.github.io/music/taste.html'], ['내 플레이리스트', 'https://pyw31337.github.io/music/playlists.html'], ['감상 통계', 'https://pyw31337.github.io/music/stats.html']],
    art: [['내 컬렉션·좋아요', 'https://pyw31337.github.io/art/collection.html'], ['내 취향', 'https://pyw31337.github.io/art/taste.html'], ['화면·액자 설정', 'https://pyw31337.github.io/art/settings.html']],
    cart: [['내 장바구니·좋아요', 'https://pyw31337.github.io/cart/my/'], ['가격 트래커', 'https://pyw31337.github.io/cart/tracker/'], ['내 취향', 'https://pyw31337.github.io/cart/taste.html'], ['렛츠카트 허브', 'https://pyw31337.github.io/cart/hub/']],
    asset: [['내 자산관리(주식·ETF·우리집)', 'https://pyw31337.github.io/asset/#/me'], ['좋아요·취향 종목', 'https://pyw31337.github.io/asset/#/watch'], ['종목 비교', 'https://pyw31337.github.io/asset/compare.html']],
    insu: [['보험 비교', 'https://pyw31337.github.io/insu/compare.html']],
    news: [['아카이브', 'https://pyw31337.github.io/news/'], ['내 취향', 'https://pyw31337.github.io/news/taste/']],
    people: [['인물·관계', 'https://pyw31337.github.io/people/relations.html'], ['내 취향', 'https://pyw31337.github.io/people/taste.html']],
  };

  const APP = (function () {
    const a = document.documentElement.getAttribute('data-lets-app');
    if (a && APPS[a]) return a;
    const seg = (location.pathname.split('/')[1] || '').toLowerCase();
    if (APPS[seg]) return seg;
    return 'lets';
  })();

  const K = {
    token: 'lets.auth.token.v1',
    user: 'lets.auth.user.v1',
    settings: 'lets.auth.settings.v1',
    lastView: 'lets.auth.lastview.v1',
  };
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 저장 불가 */ } },
    del(k) { try { localStorage.removeItem(k); } catch (e) { /* 무시 */ } },
  };
  const sstore = {
    get(k, d) { try { const v = sessionStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 무시 */ } },
  };

  /* ------------------------------------------------------------ 상태 */
  const A = {
    app: APP,
    apps: APPS,
    api: API,
    version: VERSION,
    user: null,
    token: store.get(K.token, null),
    settings: Object.assign({ theme: 'light', font_scale: 'md' }, store.get(K.settings, {})),
    reactions: {},
    bookmarks: {},
    likes: {},
    prefs: {},
    playlistCache: null,
    providers: null,
    unread: 0,
    ready: false,
    offline: false,
    listeners: {},
  };
  A.on = (ev, fn) => { (A.listeners[ev] = A.listeners[ev] || []).push(fn); return A; };
  A.emit = (ev, d) => (A.listeners[ev] || []).forEach((f) => { try { f(d); } catch (e) { console.warn(e); } });

  /* ------------------------------------------------------------ 스타일 주입 — 첫 페인트 전 */
  (function injectCss() {
    try {
      if (document.querySelector('link[data-lets-auth]')) return;
      const l = document.createElement('link');
      l.rel = 'stylesheet';
      l.href = (SDK_BASE || 'https://pyw31337.github.io/lets/sdk') + '/lets-auth.css?v=' + VERSION;
      l.setAttribute('data-lets-auth', '');
      (document.head || document.documentElement).appendChild(l);
    } catch (e) { /* 무시 */ }
  })();

  /* ------------------------------------------------------------ 테마·글자 크기 */
  function applySettings(s) {
    A.settings = Object.assign({}, A.settings, s || {});
    store.set(K.settings, A.settings);
    const root = document.documentElement;
    const pref = A.settings.theme || 'light';
    const dark = pref === 'system' ? matchMedia('(prefers-color-scheme: dark)').matches : pref === 'dark';
    root.setAttribute('data-theme', dark ? 'dark' : 'light');
    root.setAttribute('data-theme-pref', pref);
    root.setAttribute('data-fs', A.settings.font_scale || 'md');
    root.style.colorScheme = dark ? 'dark' : 'light';
    root.classList.toggle('dark', dark);   // .dark 클래스를 쓰는 서비스(컬처플로우 등)와도 맞춘다
    const m = document.querySelector('meta[name="theme-color"]');
    if (m) {
      const light = root.getAttribute('data-lets-themecolor') || m.getAttribute('content') || '#ffffff';
      if (!root.getAttribute('data-lets-themecolor')) root.setAttribute('data-lets-themecolor', light);
      m.setAttribute('content', dark ? '#141519' : light);
    }
    A.emit('settings', A.settings);
    document.dispatchEvent(new CustomEvent('lets:settings', { detail: A.settings }));
  }
  applySettings(A.settings);
  try {
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if ((A.settings.theme || 'light') === 'system') applySettings({});
    });
  } catch (e) { /* 구형 브라우저 */ }

  let settingsSeq = 0;
  A.setSettings = async function (patch) {
    applySettings(patch);
    if (!A.token) return A.settings;
    const mine = ++settingsSeq;
    try {
      const j = await api('/me/settings', { method: 'PUT', body: { theme: A.settings.theme, font_scale: A.settings.font_scale } });
      if (mine === settingsSeq && j.settings) applySettings(j.settings);
    } catch (e) { console.warn('설정 저장 실패', e); }
    return A.settings;
  };

  /* ------------------------------------------------------------ API */
  async function api(path, opts) {
    opts = opts || {};
    const h = { Accept: 'application/json' };
    if (opts.body !== undefined) h['Content-Type'] = 'application/json';
    if (A.token) h.Authorization = 'Bearer ' + A.token;
    const res = await fetch(API + path, {
      method: opts.method || (opts.body !== undefined ? 'POST' : 'GET'),
      headers: h,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      cache: 'no-store',
    });
    let j = null;
    try { j = await res.json(); } catch (e) { j = null; }
    if (!res.ok) {
      const err = new Error((j && j.error && j.error.message) || '요청을 처리하지 못했습니다.');
      err.status = res.status;
      err.code = j && j.error && j.error.code;
      throw err;
    }
    return j || {};
  }
  A.api = api;

  /* ------------------------------------------------------------ 세션 */
  function setSession(token, user) {
    A.token = token;
    store.set(K.token, token);
    if (user) { A.user = user; store.set(K.user, user); }
    A.emit('auth', A.user);
    paintBar();
    refreshBadge();
  }
  function clearSession() {
    A.token = null;
    A.user = null;
    A.reactions = {};
    A.prefs = {};
    A.likes = {};
    A.bookmarks = {};
    A.tasteClear();
    A.playlistCache = null;
    A.unread = 0;
    store.del(K.token); store.del(K.user);
    A.emit('auth', null);
    paintBar();
    paintBadge();
  }
  A.logout = async function () {
    try { await api('/auth/logout', { method: 'POST', body: {} }); } catch (e) { /* 이미 만료 */ }
    clearSession();
    toast('로그아웃했습니다');
  };

  /* OAuth 콜백: #lets-auth?token=… 로 돌아온다 */
  (function readHash() {
    const h = location.hash || '';
    if (!h.includes('lets-auth')) return;
    const q = new URLSearchParams(h.split('?')[1] || '');
    const token = q.get('token');
    const err = q.get('error');
    try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* 무시 */ }
    if (token) { setSession(token); store.set('lets.auth.justLoggedIn', 1); }
    if (err) setTimeout(() => toast(err === 'cancelled' ? '로그인을 취소했습니다' : '간편 로그인에 실패했습니다'), 400);
  })();

  A.init = async function () {
    A.user = store.get(K.user, null);
    paintBar();
    if (!A.token) { A.ready = true; A.emit('ready', null); return null; }
    try {
      const me = await api('/auth/me');
      A.user = me.user; store.set(K.user, me.user);
      if (me.settings) applySettings(me.settings);
      A.emit('auth', A.user);
      loadLikes();
      loadPrefs();
      refreshBadge();
    } catch (e) {
      if (e.status === 401) clearSession();
      else A.offline = true;
    }
    A.ready = true;
    A.emit('ready', A.user);
    paintBar();
    return A.user;
  };
  A.refresh = A.init;

  A.signup = async function (email, password, name) {
    const j = await api('/auth/signup', { body: { email, password, name } });
    setSession(j.token, j.user);
    if (j.settings) applySettings(j.settings);
    loadLikes(); loadPrefs();
    return j.user;
  };
  A.login = async function (email, password) {
    const j = await api('/auth/login', { body: { email, password } });
    setSession(j.token, j.user);
    if (j.settings) applySettings(j.settings);
    loadLikes(); loadPrefs();
    return j.user;
  };
  A.updateProfile = async function (patch) {
    const j = await api('/auth/me', { method: 'PATCH', body: patch });
    A.user = j.user; store.set(K.user, j.user); paintBar(); A.emit('auth', A.user);
    return j.user;
  };
  A.changePassword = (current, next) => api('/auth/password', { body: { current, next } });
  A.forgotPassword = (email) => api('/auth/forgot', { body: { email } });
  A.resetPassword = async function (email, code, password) {
    const j = await api('/auth/reset', { body: { email, code, password } });
    if (j.token) { setSession(j.token, j.user); if (j.settings) applySettings(j.settings); }
    return j;
  };
  A.deleteAccount = async function (password) {
    await api('/auth/me', { method: 'DELETE', body: { password } });
    clearSession();
  };
  A.providersInfo = async function () {
    if (A.providers) return A.providers;
    try { A.providers = await api('/auth/providers'); } catch (e) { A.providers = null; }
    return A.providers;
  };
  A.oauthUrl = function (provider) {
    const back = location.origin + location.pathname;
    return API + '/auth/' + provider + '?redirect=' + encodeURIComponent(back);
  };

  /* ------------------------------------------------------------ 콘텐츠 키 */
  function pageKey() {
    let p = location.pathname + location.search;
    p = p.replace(/\/index\.html$/, '/');
    return p.slice(0, 300);
  }
  function pageMeta() {
    const md = document.querySelector('meta[name="description"]');
    const og = document.querySelector('meta[property="og:image"]');
    return {
      app: A.app,
      item: pageKey(),
      title: (document.title || '').trim().slice(0, 200),
      subtitle: (md && md.getAttribute('content') || '').trim().slice(0, 300),
      image_url: (og && og.getAttribute('content') || '').slice(0, 900),
      target_url: location.origin + location.pathname + location.search,
    };
  }

  /* ------------------------------------------------------------ 최근 본 */
  let lastRecorded = sstore.get(K.lastView, '');
  let viewTimer = null;
  function recordView(meta) {
    if (!A.token) return null;
    const m = Object.assign(pageMeta(), meta || {});
    if (!m.item) return null;
    const sig = m.item + '|' + m.title;
    if (sig === lastRecorded) return null;
    lastRecorded = sig;
    sstore.set(K.lastView, sig);
    return api('/me/views', { body: m }).catch(() => null);
  }
  A.recordView = function (meta) { return recordView(meta); };
  A.myViews = async function (opts) {
    const q = new URLSearchParams({ limit: String((opts && opts.limit) || 40) });
    q.set('scope', opts && opts.all ? 'all' : 'app');
    if (!(opts && opts.all)) q.set('app', (opts && opts.app) || A.app);
    return (await api('/me/views?' + q)).items || [];
  };
  A.clearViews = async function (all) {
    await api('/me/views' + (all ? '' : '?app=' + encodeURIComponent(A.app)), { method: 'DELETE' });
  };

  /* ------------------------------------------------------------ 좋아요 (♥ 하트) */
  const rkey = (item, app) => (app || A.app) + ':' + item;
  /* 취향 태그 정리 — 배열·쉼표 문자열을 16개까지 받는다 */
  function tagsOf(v) {
    let arr = [];
    if (Array.isArray(v)) arr = v;
    else if (typeof v === 'string' && v.trim()) arr = v.split(',');
    const out = [];
    for (const t of arr) {
      const s = String(t == null ? '' : t).trim().replace(/\s+/g, ' ').slice(0, 48);
      if (!s || out.indexOf(s) >= 0) continue;
      out.push(s);
      if (out.length >= 16) break;
    }
    return out;
  }

  /* 좋아요는 하트 하나뿐이다. 누르면 내 목록(마이페이지)에 모이는 스크랩이고,
     서버에는 bookmarks 에 남는다(/me/likes). 취향 학습과는 섞이지 않는다.
     모양: 기본 라인 하트(fill=none, stroke=currentColor) → 누르면 채운 하트(fill=currentColor) */
  let likesLoaded = false;
  async function loadLikes() {
    if (!A.token) return;
    try {
      const j = await api('/me/likes?scope=all&limit=2000');
      const next = {};
      (j.items || []).forEach((x) => { next[x.app + ':' + x.item] = x; });
      A.likes = next;
      A.bookmarks = next;   // 옛 이름(서비스 코드 호환)
      likesLoaded = true;
      A.emit('likes', A.likes);
      document.dispatchEvent(new CustomEvent('lets:likes'));
      repaintSoon();
    } catch (e) { /* 오프라인 */ }
  }
  /* 서비스가 lets:likes/lets:prefs 를 받아 목록을 다시 그리는 경우가 많다.
     새로 그려진 버튼에도 상태(on)가 붙도록 다음 프레임에 한 번 더 칠한다. */
  let repaintQueued = false;
  function repaintSoon() {
    if (repaintQueued) return;
    repaintQueued = true;
    const run = () => { repaintQueued = false; try { A.repaint(document); } catch (e) { /* 무시 */ } };
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => setTimeout(run, 0));
    else setTimeout(run, 16);
  }
  A.repaintSoon = repaintSoon;
  A.likesLoaded = () => likesLoaded;
  A.isLiked = function (item, app) { return !!A.likes[rkey(item, app)]; };
  A.likeFor = function (item, app) { return A.likes[rkey(item, app)] || null; };
  A.likeCount = function () { return Object.keys(A.likes || {}).length; };
  A.setLike = async function (item, value, meta) {
    if (!A.token) { openPanel('login'); return null; }
    const key = rkey(item);
    const on = value === undefined ? !A.isLiked(item) : !!value;
    const before = A.likes[key];
    if (on) A.likes[key] = Object.assign({ app: A.app, item }, meta || {}, before || {});
    else delete A.likes[key];
    A.emit('likes', A.likes);
    document.dispatchEvent(new CustomEvent('lets:likes'));
    try {
      await api('/me/likes', { method: 'PUT', body: Object.assign({ app: A.app, item, value: on ? 1 : 0 }, meta || {}) });
      repaintSoon();
    } catch (e) {
      if (before) A.likes[key] = before; else delete A.likes[key];
      A.emit('likes', A.likes);
      toast('좋아요를 저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요');
      return null;
    }
    return on;
  };
  A.toggleLike = (item, meta) => A.setLike(item, undefined, meta);
  A.myLikes = async function (opts) {
    const q = new URLSearchParams({ limit: String((opts && opts.limit) || 40) });
    q.set('scope', opts && opts.all ? 'all' : 'app');
    if (!(opts && opts.all)) q.set('app', (opts && opts.app) || A.app);
    return (await api('/me/likes?' + q)).items || [];
  };
  A.clearLikes = async function (all) {
    await api('/me/likes' + (all ? '' : '?app=' + encodeURIComponent(A.app)), { method: 'DELETE' });
    await loadLikes();
  };

  /* ------------------------------------------------------------ 취향 표시 (👍 추천해요 · 👎 별로예요)
     하트와 별개다. 누른 기록은 '내 취향'을 배워 맞춤 추천에만 쓰고, 서버에는 tags 와 함께 reactions 에 남는다
     (/me/preferences). 값 1 = 추천해요, -1 = 별로예요, 0 = 취소. */
  let prefLoaded = false;
  async function loadPrefs() {
    if (!A.token) return;
    try {
      const j = await api('/me/preferences?scope=all&limit=2000');
      const next = {};
      (j.items || []).forEach((x) => {
        next[x.app + ':' + x.item] = { value: x.value, tags: x.tags || [], meta: x };
      });
      A.prefs = next;
      A.reactions = next;   // 옛 이름(서비스 코드 호환)
      prefLoaded = true;
      A.emit('prefs', A.prefs);
      document.dispatchEvent(new CustomEvent('lets:prefs'));
      repaintSoon();
    } catch (e) { /* 오프라인 */ }
  }
  A.prefsLoaded = () => prefLoaded;
  A.prefValue = function (item, app) {
    const r = A.prefs[rkey(item, app)];
    return r ? r.value : 0;
  };
  A.prefFor = function (item, app) {
    const r = A.prefs[rkey(item, app)];
    return r ? r.meta || null : null;
  };
  A.setPref = async function (item, value, meta) {
    if (!A.token) { openPanel('login'); return null; }
    const key = rkey(item);
    const before = A.prefValue(item);
    const next = before === value ? 0 : value;
    const tags = tagsOf(meta && meta.tags);
    if (next === 0) delete A.prefs[key];
    else A.prefs[key] = { value: next, tags, meta: Object.assign({ app: A.app, item, tags }, meta || {}) };
    A.emit('prefs', A.prefs);
    document.dispatchEvent(new CustomEvent('lets:prefs'));
    try {
      const bodyTags = tags.length ? { tags } : {};
      await api('/me/preferences', { method: 'PUT', body: Object.assign({ app: A.app, item, value: next }, meta || {}, bodyTags) });
      repaintSoon();
    } catch (e) {
      if (before === 0) delete A.prefs[key]; else A.prefs[key] = { value: before, tags: [], meta: { app: A.app, item } };
      A.emit('prefs', A.prefs);
      toast('취향을 저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요');
      return null;
    }
    return next;
  };
  A.prefer = (item, meta) => A.setPref(item, 1, meta);
  A.disprefer = (item, meta) => A.setPref(item, -1, meta);
  A.myPrefs = async function (opts) {
    const q = new URLSearchParams({ limit: String((opts && opts.limit) || 60) });
    q.set('scope', opts && opts.all ? 'all' : 'app');
    if (!(opts && opts.all)) q.set('app', (opts && opts.app) || A.app);
    return (await api('/me/preferences?' + q)).items || [];
  };

  /* ------------------------------------------------------------ 취향 계산
     태그(장르·분야·품목군·인물·키워드 …)마다 추천해요는 +1, 별로예요는 -1.5 로 합산한다.
     서버 요약(/me/taste)을 먼저 쓰고, 응답이 없으면 이 기기에 있는 기록으로 같은 식을 계산한다.
     서비스는 A.tasteScore(tags) / A.rankByTaste(list, {tags}) 로 추천 목록을 정렬하면 된다. */
  const tasteCache = {};
  A.taste = async function (app) {
    const key = app || A.app;
    if (tasteCache[key]) return tasteCache[key];
    try {
      const j = await api('/me/taste?app=' + encodeURIComponent(key));
      tasteCache[key] = j;
      return j;
    } catch (e) {
      return A.localTaste(key);
    }
  };
  A.tasteClear = function () { Object.keys(tasteCache).forEach((k) => delete tasteCache[k]); };
  A.localTaste = function (app) {
    const scope = app || A.app;
    const all = scope === 'all';
    const acc = {};
    let up = 0, down = 0, total = 0;
    Object.keys(A.prefs || {}).forEach((k) => {
      if (!all && k.indexOf(scope + ':') !== 0) return;
      const r = A.prefs[k];
      total++;
      const w = r.value === -1 ? -1.5 : 1;
      if (r.value === -1) down++; else up++;
      (r.tags || []).forEach((tag) => {
        const a = acc[tag] || (acc[tag] = { tag, score: 0, up: 0, down: 0 });
        a.score += w;
        if (w > 0) a.up++; else a.down++;
      });
    });
    const tags = Object.values(acc).sort((a, b) => b.score - a.score);
    const maxPos = tags.reduce((m, x) => Math.max(m, x.score), 0) || 1;
    const maxNeg = tags.reduce((m, x) => Math.min(m, x.score), 0) || -1;
    return {
      app: scope, up, down, total, local: true,
      tags: tags.map((x) => ({
        tag: x.tag, up: x.up, down: x.down,
        score: x.score,
        share: x.score > 0 ? x.score / maxPos : 0,
        avoid: x.score < 0 ? x.score / maxNeg : 0,
      })),
    };
  };
  /** 태그 하나(또는 목록)의 가중치 — 화면에서 즉시 쓰는 값 */
  A.tasteScore = function (tags, map) {
    const t = map || A.localTaste(A.app);
    const list = tagsOf(tags);
    if (!list.length) return 0;
    const by = {};
    (t.tags || []).forEach((x) => { by[x.tag] = x; });
    let sum = 0, hit = 0;
    list.forEach((tag) => { if (by[tag]) { sum += by[tag].score; hit++; } });
    return hit ? sum / Math.sqrt(list.length) : 0;
  };
  /** 취향에 맞는 순서로 정렬 — opts.tags(item) 이 그 콘텐츠의 취향 태그를 돌려준다 */
  A.rankByTaste = function (list, opts) {
    const o = opts || {};
    const map = o.taste || A.localTaste(o.app || A.app);
    const tagsFn = typeof o.tags === 'function' ? o.tags : () => [];
    const keyFn = typeof o.key === 'function' ? o.key : (x) => x;
    if (!map || !map.tags || !map.tags.length) return list.slice();
    const scored = list.map((x, i) => ({ x, i, s: A.tasteScore(tagsFn(x), map) }));
    scored.sort((a, b) => (b.s - a.s) || (a.i - b.i));
    return scored.map((r) => r.x);
  };

  /* ------------------------------------------------------------ 옛 이름 (서비스 코드 호환) */
  A.reactions = A.prefs;             // 반응 = 취향 표시
  A.setReaction = A.setPref;
  A.value = A.prefValue;
  A.reactionFor = A.prefFor;
  A.bookmarks = A.likes;             // 북마크 = 좋아요
  A.setBookmark = A.setLike;
  A.isBookmarked = A.isLiked;
  A.myBookmarks = A.myLikes;

  /* ------------------------------------------------------------ 댓글(메모) */
  A.comments = async function (opts) {
    const q = new URLSearchParams({ limit: String((opts && opts.limit) || 30) });
    if (opts && opts.item) { q.set('item', opts.item); q.set('app', (opts && opts.app) || A.app); }
    else { q.set('scope', opts && opts.all ? 'all' : 'app'); if (!(opts && opts.all)) q.set('app', A.app); }
    return (await api('/me/comments?' + q)).items || [];
  };
  A.addComment = async function (body, meta) {
    if (!A.token) { openPanel('login'); return null; }
    const m = Object.assign(pageMeta(), meta || {}, { body });
    const j = await api('/me/comments', { body: m });
    A.emit('comments', j.comment);
    return j.comment;
  };
  A.editComment = (id, body) => api('/me/comments/' + id, { method: 'PATCH', body: { body } });
  A.deleteComment = (id) => api('/me/comments/' + id, { method: 'DELETE' });
  /** 페이지 안에 댓글 상자를 붙인다 — mountComments('#where',{item,title,target_url}) */
  A.mountComments = function (target, opts) {
    const el = typeof target === 'string' ? document.querySelector(target) : target;
    if (!el) return null;
    opts = opts || {};
    const meta = Object.assign(pageMeta(), opts);
    const box = document.createElement('section');
    box.className = 'lauth-inline';
    el.appendChild(box);
    paintInlineComments(box, meta);
    return box;
  };

  function paintInlineComments(box, meta) {
    if (!A.token) {
      box.innerHTML = '<div class="lauth-inline-guest">로그인하면 이 콘텐츠에 <b>메모(댓글)</b>를 남기고 어디서든 다시 볼 수 있습니다. '
        + '<button type="button" class="lauth-t3" data-lauth="login">로그인</button></div>';
      return;
    }
    box.innerHTML = '<div class="lauth-inline-load">메모 불러오는 중…</div>';
    A.comments({ item: meta.item, app: meta.app || A.app }).then((items) => {
      box.innerHTML = `
        <div class="lauth-inline-head"><h3>내 메모 <span class="lauth-num">${items.length}</span></h3>
          <span class="lauth-mut">나만 볼 수 있습니다</span></div>
        <div class="lauth-inline-list">${items.map((c) => `
          <article class="lauth-inline-item" data-cid="${esc(c.id)}">
            <p>${esc(c.body).replace(/\n/g, '<br>')}</p>
            <div class="lauth-inline-meta"><time>${fmtTime(c.updated_at)}</time>
              <button type="button" class="lauth-t3" data-cedit="${esc(c.id)}">수정</button>
              <button type="button" class="lauth-t3 danger" data-cdel="${esc(c.id)}">삭제</button></div>
          </article>`).join('') || '<p class="lauth-mut">아직 메모가 없습니다.</p>'}</div>
        <form class="lauth-inline-form" data-cform>
          <textarea class="lauth-in" name="body" rows="2" maxlength="2000" placeholder="이 콘텐츠에 남길 메모 (나만 봅니다)"></textarea>
          <button type="submit" class="lauth-b1">메모 남기기</button>
        </form>`;
      const form = box.querySelector('[data-cform]');
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const ta = form.querySelector('textarea');
        const v = ta.value.trim();
        if (!v) return toast('내용을 입력해 주세요');
        form.querySelector('button').disabled = true;
        try { await A.addComment(v, meta); ta.value = ''; paintInlineComments(box, meta); toast('메모를 남겼습니다'); }
        catch (ex) { toast(ex.message); }
        form.querySelector('button').disabled = false;
      });
      box.querySelectorAll('[data-cdel]').forEach((b) => b.addEventListener('click', async () => {
        if (!(await A.confirm('이 메모를 지울까요?', { title: '메모 삭제', ok: '지우기', danger: true }))) return;
        try { await A.deleteComment(b.dataset.cdel); paintInlineComments(box, meta); } catch (ex) { toast(ex.message); }
      }));
      box.querySelectorAll('[data-cedit]').forEach((b) => b.addEventListener('click', () => {
        const art = b.closest('.lauth-inline-item');
        const cur = (art.querySelector('p').textContent || '').replace(/\u00a0/g, ' ');
        art.innerHTML = `<form class="lauth-inline-form"><textarea class="lauth-in" name="body" rows="3" maxlength="2000">${esc(cur)}</textarea>
          <div class="lauth-frow end"><button type="button" class="lauth-t3" data-cancel>취소</button><button type="submit" class="lauth-b1">저장</button></div></form>`;
        art.querySelector('[data-cancel]').addEventListener('click', () => paintInlineComments(box, meta));
        art.querySelector('form').addEventListener('submit', async (e) => {
          e.preventDefault();
          try { await A.editComment(b.dataset.cedit, e.target.body.value.trim()); paintInlineComments(box, meta); }
          catch (ex) { toast(ex.message); }
        });
      }));
    }).catch(() => { box.innerHTML = '<p class="lauth-mut">메모를 불러오지 못했습니다.</p>'; });
  }

  /* ------------------------------------------------------------ 알림 */
  async function refreshBadge() {
    if (!A.token) { A.unread = 0; paintBadge(); return 0; }
    try {
      const j = await api('/me/notifications/unread');
      A.unread = j.unread || 0;
      paintBadge();
      A.emit('unread', A.unread);
      return A.unread;
    } catch (e) { return A.unread; }
  }
  A.refreshBadge = refreshBadge;
  A.notifications = async (opts) => {
    const q = new URLSearchParams({ limit: String((opts && opts.limit) || 30) });
    if (opts && opts.unread) q.set('unread', '1');
    return (await api('/me/notifications?' + q)).items || [];
  };
  A.markRead = (ids) => api('/me/notifications/read', { body: ids ? { ids } : { all: true } }).then((j) => { refreshBadge(); return j; });
  A.notifyPrefs = () => api('/me/notify-prefs');
  A.setNotifyPref = (app, patch) => api('/me/notify-prefs', { method: 'PUT', body: Object.assign({ app }, patch) });
  A.pushInfo = () => api('/me/push');

  let pollTimer = null;
  function startPolling() {
    stopPolling();
    if (!A.token) return;
    pollTimer = setInterval(() => { if (!document.hidden) refreshBadge(); }, 120000);
  }
  function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }
  document.addEventListener('visibilitychange', () => { if (!document.hidden && A.token) refreshBadge(); });

  /* ------------------------------------------------------------ 통합 활동 */
  A.activity = async (limit) => (await api('/me/activity?limit=' + (limit || 60))).items || [];
  A.stats = async () => (await api('/me/stats?app=' + A.app)).stats || {};
  A.exportData = () => api('/me/export');
  A.sessions = async () => (await api('/me/sessions')).items || [];
  A.revokeSessions = (opts) => api('/me/sessions/revoke', { body: opts || {} });

  /* ------------------------------------------------------------ 플레이리스트 */
  A.myPlaylists = async function (force) {
    if (!A.token) return [];
    if (A.playlistCache && !force) return A.playlistCache;
    const j = await api('/me/playlists?app=' + A.app);
    A.playlistCache = j.playlists || [];
    A.emit('playlists', A.playlistCache);
    return A.playlistCache;
  };
  A.createPlaylist = async function (name, desc) {
    const j = await api('/me/playlists', { body: { app: A.app, name, desc: desc || '' } });
    A.playlistCache = null;
    A.emit('playlists', await A.myPlaylists());
    return j.playlist;
  };
  A.renamePlaylist = async function (id, name) {
    const j = await api('/me/playlists/' + id, { method: 'PATCH', body: { name } });
    A.playlistCache = null; A.emit('playlists', await A.myPlaylists());
    return j.playlist;
  };
  A.deletePlaylist = async function (id) {
    await api('/me/playlists/' + id, { method: 'DELETE' });
    A.playlistCache = null; A.emit('playlists', await A.myPlaylists());
  };
  A.addToPlaylist = (id, item) => api('/me/playlists/' + id + '/items', { body: { item } });
  A.removeFromPlaylist = (id, item) => api('/me/playlists/' + id + '/items/' + encodeURIComponent(item), { method: 'DELETE' });
  A.playlistItems = async function (id) {
    const j = await api('/me/playlists/' + id);
    return { playlist: j.playlist, items: j.items || [] };
  };
  A.setPlaylistItems = (id, items) => api('/me/playlists/' + id + '/items', { method: 'PUT', body: { items } });

  /* ------------------------------------------------------------ 도우미 */
  const ICON = {
    /* 사람 아이콘은 돋보기와 같은 시각 크기로 보여야 한다 — 머리는 크게, 어깨는 넓게 */
    user: '<path d="M12 12.7a4.7 4.7 0 1 0 0-9.4 4.7 4.7 0 0 0 0 9.4Z"/><path d="M3.2 20.6c1.9-4 5.1-6 8.8-6s6.9 2 8.8 6"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    check: '<path d="M5 12.5 10 17l9-10"/>',
    heart: '<path d="M12 20s-7-4.4-9-9.2C1.7 7.5 4 4.5 7.2 4.5c2 0 3.5 1.1 4.8 2.8 1.3-1.7 2.8-2.8 4.8-2.8 3.2 0 5.5 3 4.2 6.3C19 15.6 12 20 12 20z"/>',
    thumbUp: '<path d="M7 21V9l4.2-6 1.3 1a3 3 0 0 1 1 2.3V9h4.2a2 2 0 0 1 2 2.4l-1.2 7A2.2 2.2 0 0 1 16.3 20H7Z"/><path d="M3 9h4v12H3z"/>',
    thumbDown: '<path d="M17 3v12l-4.2 6-1.3-1a3 3 0 0 1-1-2.3V15H6.3a2 2 0 0 1-2-2.4l1.2-7A2.2 2.2 0 0 1 7.7 4H17Z"/><path d="M21 15h-4V3h4z"/>',
    bell: '<path d="M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20.5 20.5-4.2-4.2"/>',
    star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9Z"/>',
    note: '<path d="M4 4h16v12l-4 4H4z"/><path d="M8 9h8M8 13h5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    grid: '<path d="M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"/>',
    gear: '<circle cx="12" cy="12" r="7.2"/><circle cx="12" cy="12" r="3"/><path d="M19.2 12H22M17.1 17.1l1.9 1.9M12 19.2V22M6.9 17.1 5 19M4.8 12H2M6.9 6.9 5 5M12 4.8V2M17.1 6.9 19 5"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    spinner: '<circle cx="12" cy="12" r="8" stroke-dasharray="34 18" stroke-linecap="round"><animateTransform attributeName="transform" type="rotate" from="0 12 12" to="360 12 12" dur="0.9s" repeatCount="indefinite"/></circle>',
  };
  function svg(name, cls) {
    const fill = name === 'heart' ? 'none' : 'none';
    return `<svg class="lauth-i ${cls || ''}" viewBox="0 0 24 24" aria-hidden="true" fill="${fill}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${ICON[name] || ''}</svg>`;
  }
  A.icon = svg;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  A.esc = esc;

  function fmtTime(iso) {
    const t = Date.parse(iso || '');
    if (!t) return '';
    const d = Date.now() - t;
    if (d < 60000) return '방금';
    if (d < 3600000) return Math.floor(d / 60000) + '분 전';
    if (d < 86400000) return Math.floor(d / 3600000) + '시간 전';
    if (d < 172800000) return '어제';
    const dt = new Date(t);
    return (dt.getMonth() + 1) + '월 ' + dt.getDate() + '일';
  }
  A.fmtTime = fmtTime;

  function toast(msg) {
    let el = document.querySelector('.lauth-toast');
    if (!el) { el = document.createElement('div'); el.className = 'lauth-toast'; el.setAttribute('role', 'status'); document.body.appendChild(el); }
    el.textContent = msg;
    el.classList.add('on');
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove('on'), 2600);
  }
  A.toast = toast;

  /* ------------------------------------------------------------ 상단 바 */
  const BELL = `<button type="button" class="lauth-bell" data-lauth="bell" aria-label="알림" title="알림">${svg('bell')}<span class="lauth-dot" hidden></span></button>`;
  /* 검색은 모든 서비스의 머리말 우측 끝, 로그인 바로 왼쪽에 같은 모양으로 선다 */
  const SEARCH = `<button type="button" class="lauth-btn lauth-searchbtn" data-lauth="search" aria-haspopup="dialog" aria-label="검색" title="검색 — 이 서비스의 내용에서 찾기">${svg('search')}<span class="lauth-bn">검색</span></button>`;

  function barHtml() {
    const u = A.user;
    if (!u) {
      return SEARCH + `<button type="button" class="lauth-btn" data-lauth="login" aria-haspopup="dialog" aria-label="로그인" title="로그인">${svg('user')}<span class="lauth-bn">로그인</span></button>`;
    }
    return SEARCH + BELL + `<button type="button" class="lauth-btn is-user" data-lauth="panel" aria-haspopup="dialog" aria-label="마이페이지" title="마이페이지">
      <span class="lauth-av">${esc((u.name || u.email || '?').trim().slice(0, 1).toUpperCase())}</span>
      <span class="lauth-bn">마이페이지</span></button>`;
  }

  function paintBar() {
    document.querySelectorAll('[data-lets-account]').forEach((slot) => {
      slot.classList.add('lauth-slot');
      slot.innerHTML = barHtml();
    });
    paintBadge();
  }
  function paintBadge() {
    document.querySelectorAll('.lauth-bell .lauth-dot').forEach((d) => {
      if (A.unread > 0) { d.hidden = false; d.textContent = A.unread > 99 ? '99+' : String(A.unread); }
      else d.hidden = true;
    });
    // 좁은 화면에서는 종 대신 아바타에 점으로 표시한다
    document.querySelectorAll('.lauth-btn.is-user').forEach((b) => b.classList.toggle('has-unread', A.unread > 0));
  }

  /** 머리말 요소를 지정해 통합 바를 붙인다 — 머리말 자체를 덮어쓰지 않고 안에 슬롯을 만든다 */
  A.mount = function (selector) {
    const els = typeof selector === 'string' ? document.querySelectorAll(selector) : [selector];
    els.forEach((el) => {
      if (!el || el.dataset.letsMounted) return;
      el.dataset.letsMounted = '1';
      let slot = el.querySelector(':scope > [data-lets-account]');
      if (!slot) {
        slot = document.createElement('div');
        slot.setAttribute('data-lets-account', '');
        el.appendChild(slot);
      }
      slot.classList.add('lauth-slot');
    });
    paintBar();
  };

  /* 서비스별 머리말 — 각 서비스의 실제 머리말 안쪽 행에 붙인다 */
  const HOSTS = {
    lets: '.top-actions, .topbar, header',
    news: '.top .in, .top-in, .top, header',
    people: '.lp-head-in, .head-in, header',
    insu: '.v3-header .in, .v3-header, .site-head, header',
    law: '.hd-in, .hd, header',
    asset: '.hdr .hd, .hdr .wrap, .hdr, header',
    music: '.top-in, header',
    art: '.la-header, header',
    calendar: '.app-header, header',
    cctv: '.header-inner, #header, header',
    culture: 'header',
    camp: 'header',
    meat: '.masthead .header-utilities, .masthead, header',
    pick: '.site-header .in, .site-header, header',
    hair: '.tenant-bar, .aside-header-bar, header',
    all: '.nav__actions, #nav, header',
    cart: 'header, .topbar',
    metro: 'header',
  };
  const FALLBACK_HEADERS = ['.la-header', '.top-in', '.lp-head-in', '.head-in', '.header-inner', '.topbar', '.v3-header', '.site-header', '.app-header', '.hdr', '.hd', 'header', 'nav[role="navigation"]'];

  function visible(el) {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    return r.width > 240 && r.height > 0 && r.height < 220;
  }

  /** <header> 안의 실제 한 줄 행으로 내려간다 (감싸는 div 를 잘못 고르지 않게) */
  function innerOf(host) {
    let el = host;
    for (let i = 0; i < 3; i++) {
      const kids = [...el.children].filter((c) => c.offsetHeight > 0);
      if (kids.length === 1 && kids[0].offsetWidth > el.offsetWidth * 0.6) { el = kids[0]; continue; }
      const row = kids.find((c) => /(^|[-_])(in|inner|wrap|row|actions|tools)($|[-_])/.test(c.className || '') && c.offsetWidth > el.offsetWidth * 0.6);
      if (row && row !== el) { el = row; continue; }
      break;
    }
    return el;
  }

  function autoMount() {
    if (document.querySelector('[data-lets-account]')) { paintBar(); return true; }
    let host = null;
    const trySel = (sel) => {
      for (const c of document.querySelectorAll(sel)) {
        if (c.closest('.lauth-modal') || c.hasAttribute('data-lets-account')) continue;
        if (visible(c)) return c;
      }
      return null;
    };
    host = trySel(HOSTS[A.app] || 'header');
    if (!host) for (const sel of FALLBACK_HEADERS) { host = trySel(sel); if (host) break; }
    if (!host) return false;
    let row = innerOf(host);
    const cs = getComputedStyle(row);
    if (cs.display === 'block' && row === host) {
      // 한 줄 flex 행을 못 찾으면 머리말 안 우측에 절대 위치로 붙인다
      const flexKid = [...row.querySelectorAll('*')].find((el) => {
        const c = getComputedStyle(el); const r = el.getBoundingClientRect();
        return (c.display === 'flex' || c.display === 'grid') && r.width > row.offsetWidth * 0.6 && r.height < 160;
      });
      if (flexKid) row = flexKid;
    }
    const slot = document.createElement('div');
    slot.className = 'lauth-slot';
    slot.setAttribute('data-lets-account', '');
    const rowW = row.offsetWidth || 1;
    const actions = [...row.querySelectorAll('[class*="actions"], [class*="tools"], [class*="util"], .act, .hd-act, [class*="account"], [class*="profile"]')]
      .find((el) => el.offsetWidth > 0 && el.offsetWidth < rowW * 0.45 && el.children.length < 12);
    if (actions && actions !== row) actions.appendChild(slot);
    else row.appendChild(slot);
    document.querySelectorAll('.lauth-fab').forEach((f) => f.remove());
    paintBar();
    return true;
  }

  function floatingLauncher() {
    if (document.querySelector('[data-lets-account]') || document.querySelector('.lauth-fab')) return;
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'lauth-fab' + (A.user ? ' is-user' : '');
    b.setAttribute('aria-label', A.user ? '마이페이지' : '로그인');
    b.innerHTML = A.user
      ? `<span class="lauth-av">${esc((A.user.name || A.user.email || '?').slice(0, 1).toUpperCase())}</span><span class="lauth-dot" ${A.unread ? '' : 'hidden'}>${A.unread > 99 ? '99+' : A.unread || ''}</span>`
      : svg('user');
    b.addEventListener('click', () => goMyPage());
    document.body.appendChild(b);
    paintBadge();
  }

  /* ------------------------------------------------------------ 모달 */
  let modal = null;
  let modalCleanup = null;
  let activeTab = 'activity';
  let activitySub = 'views';
  let panelBusy = false;

  function closePanel() {
    if (!modal) return;
    const m = modal; modal = null;
    m.classList.remove('on');
    document.documentElement.classList.remove('lauth-lock');
    setTimeout(() => m.remove(), 220);
    searchEls = null;
    if (modalCleanup) { modalCleanup(); modalCleanup = null; }
    A.emit('panel', false);
  }
  A.closePanel = closePanel;

  function ensureModal() {
    if (modal) return modal;
    modal = document.createElement('div');
    modal.className = 'lauth-modal';
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-label', '렛츠 계정과 내 활동');
    modal.innerHTML = '<div class="lauth-scrim" data-close></div><div class="lauth-sheet" role="document"><div class="lauth-content"></div></div>';
    document.body.appendChild(modal);
    document.documentElement.classList.add('lauth-lock');
    requestAnimationFrame(() => modal && modal.classList.add('on'));
    modal.addEventListener('click', (e) => {
      if (e.target.closest('[data-close]')) closePanel();
    });
    const onKey = (e) => { if (e.key === 'Escape') closePanel(); };
    document.addEventListener('keydown', onKey);
    modalCleanup = () => document.removeEventListener('keydown', onKey);
    A.emit('panel', true);
    return modal;
  }
  const sheet = () => modal && modal.querySelector('.lauth-content');

  function openPanel(view) {
    ensureModal();
    const s = sheet();
    if (!s) return;
    if (!A.user) { renderLogin(s, view === 'signup' ? 'signup' : 'login'); return; }
    if (view === 'login' || view === 'signup' || view === 'account' || view === 'settings' || view === 'alerts' || view === 'activity') {
      activeTab = view === 'alerts' ? 'alerts' : view === 'settings' ? 'settings' : view === 'account' ? 'account' : 'activity';
    }
    renderShell(s);
  }
  A.openPanel = openPanel;
  /* 마이페이지 — 각 서비스의 마이페이지 '페이지'로 이동한다. SERVICE_LINKS에 없는 서비스는 모달 폴백. */
  function goMyPage() {
    if (!A.user) { openPanel('login'); return; }
    const links = SERVICE_LINKS[A.app] || [];
    if (links.length && links[0][1]) { location.href = links[0][1]; return; }
    openPanel('activity');
  }
  A.goMyPage = goMyPage;
  A.openActivity = function (tab) { if (tab) { activeTab = tab === 'alerts' ? 'alerts' : 'activity'; if (tab !== 'alerts') activitySub = tab; } openPanel('activity'); };

  /* ------------------------------------------------------------ 검색
     머리말 우측 끝 [검색] 버튼 하나로 모든 서비스가 같은 검색 창을 쓴다.
     찾는 대상은 그 서비스의 search-index.json — 작품·상품·공연·인물·일정처럼
     그 서비스가 실제로 가진 데이터에서 만든 색인이다. */
  const SITE_BASE = (function () {
    const attr = document.documentElement.getAttribute('data-lets-base');
    if (attr) { try { return new URL(attr, location.href).href.replace(/\/?$/, '/'); } catch (e) { /* 아래로 */ } }
    const seg = (location.pathname.split('/')[1] || '').toLowerCase();
    if (APPS[seg]) return location.origin + '/' + seg + '/';
    return (SDK_BASE || 'https://pyw31337.github.io/lets/sdk').replace(/\/sdk$/, '') + '/';
  })();
  const SEARCH_CONF = window.LETS_SEARCH || {};
  const INDEX_URL = SEARCH_CONF.index
    || document.documentElement.getAttribute('data-lets-search-index')
    || (SITE_BASE + 'search-index.json');
  const CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ';
  const chosen = (s) => String(s).replace(/[가-힣]/g, (c) => CHO[Math.floor((c.charCodeAt(0) - 44032) / 588)]).toLowerCase();
  const indexCache = {};
  const CENTRAL_INDEX = (SDK_BASE || 'https://pyw31337.github.io/lets/sdk').replace(/\/sdk$/, '') + '/search/' + APP + '.json';
  function loadSearchIndex() {
    if (!indexCache[APP]) {
      const fetchJson = (url) => fetch(url, { credentials: 'omit' }).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); });
      indexCache[APP] = fetchJson(INDEX_URL)
        .catch(() => (CENTRAL_INDEX === INDEX_URL ? Promise.reject(new Error('no index')) : fetchJson(CENTRAL_INDEX)))
        .then((j) => {
          const items = (j.items || []).filter((it) => it && it.t && it.u).map((it) => Object.assign({}, it, {
            _h: (it.t + ' ' + (it.d || '') + ' ' + (it.k || '')).toLowerCase(),
            _c: chosen(it.t + ' ' + (it.k || '')),
          }));
          return { label: j.label || '항목', items, count: j.count || items.length };
        })
        .catch((e) => { delete indexCache[APP]; throw e; });
    }
    return indexCache[APP];
  }

  function rankItems(list, q) {
    const n = q.trim().toLowerCase();
    if (!n) return list.slice(0, 8);
    const isCho = /^[ㄱ-ㅎ]+$/.test(n);
    const hits = [];
    for (const it of list) {
      let s = 0;
      const t = (it.t || '').toLowerCase();
      if (t.startsWith(n)) s = 4;
      else if (t.includes(n)) s = 3;
      else if ((it.d || '').toLowerCase().includes(n)) s = 2;
      else if (it._h.includes(n)) s = 1;
      else if (isCho && it._c.includes(n)) s = 1;
      if (s) hits.push([s, it]);
    }
    hits.sort((a, b) => b[0] - a[0]);
    return hits.slice(0, 30).map((x) => x[1]);
  }

  function mark(text, q) {
    const n = q.trim();
    if (!n) return esc(text);
    const i = String(text).toLowerCase().indexOf(n.toLowerCase());
    if (i < 0) return esc(text);
    return esc(text.slice(0, i)) + '<mark>' + esc(text.slice(i, i + n.length)) + '</mark>' + esc(text.slice(i + n.length));
  }

  function nativeSearch(q) {    const conf = window.LETS_SEARCH || {};
    if (conf.trigger) { const t = document.querySelector(conf.trigger); if (t) { t.click(); return true; } }
    if (conf.url) { location.href = conf.url.replace('{q}', encodeURIComponent(q || '')); return true; }
    const trig = [...document.querySelectorAll('[data-search-open], [data-search-toggle]')].find((el) => el.offsetParent !== null);
    if (trig) { trig.click(); return true; }
    const inp = [...document.querySelectorAll('input[type="search"]')].find((el) => el.offsetParent !== null);
    if (inp) {
      inp.focus();
      if (q) { inp.value = q; inp.dispatchEvent(new Event('input', { bubbles: true })); }
      return true;
    }
    return false;
  }
  A.searchNative = nativeSearch;

  let searchEls = null;
  function openSearch(q) {
    // 서비스가 자기 검색(비공개 일정·계정 데이터 등)을 열도록 지정했으면 그것을 먼저 연다
    if (SEARCH_CONF.trigger && nativeSearch(q)) return;
    const m = ensureModal();
    m.setAttribute('aria-label', (APPS[APP] || '렛츠') + ' 검색');
    const s = sheet();
    if (!s) return;
    s.innerHTML = `
      <div class="lauth-sform" role="search">
        <span class="lauth-si">${svg('search')}</span>
        <input class="lauth-sinput" type="search" name="q" autocomplete="off" spellcheck="false"
          placeholder="${esc(SEARCH_CONF.placeholder || (APPS[APP] || '') + '에서 찾기')}" aria-label="검색어">
        <button type="button" class="lauth-x" data-close aria-label="닫기">${svg('close')}</button>
      </div>
      <div class="lauth-sbody" data-sbody><div class="lauth-load">${svg('spinner')}찾을 수 있게 준비하는 중…</div></div>
      <div class="lauth-sfoot" data-sfoot hidden></div>`;
    const input = s.querySelector('.lauth-sinput');
    const body = s.querySelector('[data-sbody]');
    const foot = s.querySelector('[data-sfoot]');
    searchEls = { m, input, body, foot, idx: null };
    input.value = q || '';
    input.addEventListener('input', () => paintSearch());
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { closePanel(); return; }
      if (e.key === 'Enter') {
        e.preventDefault();
        const first = body.querySelector('.lauth-sr');
        if (first) location.href = first.href;
      }
    });
    loadSearchIndex().then((idx) => {
      if (!searchEls || searchEls.input !== input) return;
      searchEls.idx = idx;
      paintSearch();
    }).catch(() => {
      if (!searchEls || searchEls.input !== input) return;
      body.innerHTML = `<div class="lauth-empty"><b>검색 색인을 불러오지 못했습니다</b>
        <p>${esc(APPS[APP] || '')}의 검색 데이터에 잠시 닿지 못했습니다. 서비스 안의 검색을 열어 보세요.</p>
        <button type="button" class="lauth-b2 sm" data-native>서비스 검색 열기</button></div>`;
      const nb = body.querySelector('[data-native]');
      if (nb) nb.addEventListener('click', () => { const v = input.value; closePanel(); setTimeout(() => nativeSearch(v), 240); });
    });
    setTimeout(() => input.focus({ preventScroll: true }), 60);
    A.emit('search', true);
  }
  A.openSearch = openSearch;

  function paintSearch() {
    if (!searchEls) return;
    const { body, foot, idx, input } = searchEls;
    if (!idx) return;
    const q = input.value;
    const list = rankItems(idx.items, q);
    if (!list.length) {
      body.innerHTML = `<div class="lauth-empty"><b>‘${esc(q.trim())}’에 맞는 ${esc(idx.label)}이 없습니다</b>
        <p>다른 낱말로 찾거나, 서비스의 전체 목록에서 둘러보세요.</p></div>`;
      foot.hidden = false;
      foot.innerHTML = `<span>전체 ${fmtNum(idx.count)}개 ${esc(idx.label)}</span>`;
      return;
    }
    body.innerHTML = `<div class="lauth-slist">${list.map((it) => `
      <a class="lauth-sr" href="${esc(new URL(it.u, SITE_BASE).href)}">
        <span class="lauth-srt">${mark(it.t, q)}</span>
        ${it.d ? `<span class="lauth-srd">${mark(it.d, q)}</span>` : ''}
        ${svg('arrow', 'lauth-sgo')}
      </a>`).join('')}</div>`;
    foot.hidden = false;
    const more = SEARCH_CONF.more
      ? `<a class="lauth-smore" href="${esc(String(SEARCH_CONF.more).replace('{q}', encodeURIComponent(q.trim())))}">전체 검색 →</a>`
      : '';
    foot.innerHTML = q.trim()
      ? `<span>‘${esc(q.trim())}’ 결과 ${fmtNum(list.length)}</span>${more || `<span>전체 ${fmtNum(idx.count)}개 ${esc(idx.label)}</span>`}`
      : `<span>전체 ${fmtNum(idx.count)}개 ${esc(idx.label)} 중 추천</span>${more}`;
  }

  function fmtNum(n) { return Number(n || 0).toLocaleString('ko-KR'); }

  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && (e.key === 'k' || e.key === 'K')) {
      e.preventDefault();
      openSearch();
    }
  });

  /* 머리말에 이미 있던 서비스 자체 검색 단추는 감춘다 — 검색은 우측 끝 한 곳으로 모은다 */
  if (SEARCH_CONF.hide) {
    const hideNative = () => document.querySelectorAll(SEARCH_CONF.hide).forEach((el) => { el.style.display = 'none'; });
    hideNative();
    if ('MutationObserver' in window) {
      let tick = false;
      const mo = new MutationObserver(() => {
        if (tick) return; tick = true;
        setTimeout(() => { tick = false; hideNative(); }, 120);
      });
      mo.observe(document.documentElement, { childList: true, subtree: true });
      setTimeout(() => mo.disconnect(), 20000);
    }
  }

  /* ?q= 로 들어오면 페이지의 검색창에 그 말을 넣어 둔다 (결과 링크가 검색으로 이어지게) */
  function applyQueryParam() {
    let q = '';
    try { q = new URLSearchParams(location.search).get('q') || ''; } catch (e) { return; }
    if (!q) return;
    const inp = [...document.querySelectorAll('input[type="search"], #q')].find((el) => el.offsetParent !== null);
    if (!inp || inp.value === q) return;
    inp.value = q;
    inp.dispatchEvent(new Event('input', { bubbles: true }));
    inp.dispatchEvent(new Event('change', { bubbles: true }));
  }

  A.confirm = function (message, opts) {
    return new Promise((resolve) => {
      const m = ensureModal();
      const s = m.querySelector('.lauth-content');
      const prev = s.innerHTML;
      s.innerHTML = `<div class="lauth-pad">
        <h2 class="lauth-h2">${esc((opts && opts.title) || '확인해 주세요')}</h2>
        <p class="lauth-p">${esc(message)}</p>
        <div class="lauth-frow end"><button type="button" class="lauth-b2" data-no>취소</button><button type="button" class="lauth-b1 ${opts && opts.danger ? 'danger' : ''}" data-yes>${esc((opts && opts.ok) || '확인')}</button></div>
      </div>`;
      s.querySelector('[data-yes]').addEventListener('click', () => { resolve(true); if (A.user) renderShell(s); else s.innerHTML = prev; });
      s.querySelector('[data-no]').addEventListener('click', () => { resolve(false); if (A.user) renderShell(s); else s.innerHTML = prev; });
    });
  };

  function head(title, sub) {
    return `<div class="lauth-head">
      <div><h2 class="lauth-h2">${esc(title)}</h2>${sub ? `<p class="lauth-sub">${esc(sub)}</p>` : ''}</div>
      <button type="button" class="lauth-x" data-close aria-label="닫기">${svg('close')}</button>
    </div>`;
  }

  /* 로그인 · 회원가입 */
  function renderLogin(s, mode) {
    s.innerHTML = `${head(mode === 'signup' ? '회원가입' : '로그인', mode === 'signup' ? '렛츠의 모든 서비스가 함께 쓰는 계정 하나면 됩니다.' : '한 번 로그인하면 렛츠의 모든 서비스가 이어집니다.')}
      <div class="lauth-pad">
        <div class="lauth-prov" data-prov>
          <button type="button" class="lauth-pv" data-pv="google"><span class="lauth-pvi g">G</span>구글로 계속하기</button>
          <button type="button" class="lauth-pv" data-pv="naver"><span class="lauth-pvi n">N</span>네이버로 계속하기</button>
          <button type="button" class="lauth-pv" data-pv="kakao"><span class="lauth-pvi k">K</span>카카오로 계속하기</button>
        </div>
        <div class="lauth-or"><span>또는 이메일로</span></div>
        <form class="lauth-form" novalidate>
          ${mode === 'signup' ? '<label class="lauth-lb">이름<input class="lauth-in" name="name" autocomplete="name" placeholder="표시할 이름"></label>' : ''}
          <label class="lauth-lb">이메일<input class="lauth-in" name="email" type="email" autocomplete="email" inputmode="email" placeholder="you@example.com" required></label>
          <label class="lauth-lb">비밀번호<input class="lauth-in" name="password" type="password" autocomplete="${mode === 'signup' ? 'new-password' : 'current-password'}" placeholder="8자 이상" required></label>
          <p class="lauth-err" data-err hidden></p>
          <button type="submit" class="lauth-b1 wide" data-submit>${mode === 'signup' ? '계정 만들기' : '로그인'}</button>
        </form>
        ${mode === 'login' ? '<p class="lauth-forgot"><button type="button" data-forgot>비밀번호를 잊으셨나요?</button></p>' : ''}
        <p class="lauth-switch">${mode === 'signup'
          ? '이미 계정이 있나요? <button type="button" data-mode="login">로그인</button>'
          : '처음이신가요? <button type="button" data-mode="signup">계정 만들기</button>'}</p>
        <p class="lauth-fine">로그인하지 않아도 쓸 수 있습니다. 로그인하면 좋아요·최근 본·메모가 서버에 저장됩니다.</p>
      </div>`;
    const form = s.querySelector('form');
    const err = s.querySelector('[data-err]');
    const submit = s.querySelector('[data-submit]');
    const showErr = (msg) => { err.hidden = false; err.textContent = msg; };
    s.querySelectorAll('[data-mode]').forEach((b) => b.addEventListener('click', () => renderLogin(s, b.dataset.mode)));
    const fg = s.querySelector('[data-forgot]');
    if (fg) fg.addEventListener('click', () => renderForgot(s, (form.email && form.email.value) || ''));
    A.providersInfo().then((p) => {
      if (!p) return;
      s.querySelectorAll('[data-pv]').forEach((b) => {
        const info = p[b.dataset.pv] || { enabled: false };
        if (!info.enabled) {
          b.classList.add('is-off');
          b.setAttribute('aria-disabled', 'true');
          if (!b.querySelector('.lauth-soon')) b.innerHTML += '<span class="lauth-soon">준비 중</span>';
          b.addEventListener('click', () => showErr(errForProvider(b.dataset.pv)));
        } else {
          b.addEventListener('click', () => { location.href = A.oauthUrl(b.dataset.pv); });
        }
      });
    });
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      err.hidden = true;
      const fd = new FormData(form);
      const email = String(fd.get('email') || '').trim();
      const password = String(fd.get('password') || '');
      const name = String(fd.get('name') || '').trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) return showErr('이메일 주소를 확인해 주세요.');
      if (password.length < 8) return showErr('비밀번호는 8자 이상으로 정해 주세요.');
      submit.disabled = true; submit.textContent = '잠시만요…';
      try {
        if (mode === 'signup') await A.signup(email, password, name); else await A.login(email, password);
        toast(mode === 'signup' ? '계정을 만들었습니다. 환영합니다!' : '로그인했습니다');
        openPanel('activity');
        recordView();
        startPolling();
      } catch (ex) {
        showErr(ex.message || '로그인하지 못했습니다.');
        submit.disabled = false; submit.textContent = mode === 'signup' ? '계정 만들기' : '로그인';
      }
    });
    setTimeout(() => { const f = s.querySelector('input[name="email"]'); if (f) f.focus(); }, 240);
  }

  /* 비밀번호 찾기 — 이메일로 6자리 코드 발송 → 코드 + 새 비밀번호 */
  function renderForgot(s, email0) {
    s.innerHTML = `${head('비밀번호 찾기', '가입한 이메일로 6자리 재설정 코드를 보냅니다.')}
      <div class="lauth-pad">
        <form class="lauth-form" data-step="1" novalidate>
          <label class="lauth-lb">이메일<input class="lauth-in" name="email" type="email" autocomplete="email" inputmode="email" placeholder="you@example.com" value="${esc(email0 || '')}" required></label>
          <p class="lauth-err" data-err hidden></p>
          <button type="submit" class="lauth-b1 wide" data-submit>재설정 코드 보내기</button>
        </form>
        <p class="lauth-switch"><button type="button" data-back>로그인으로 돌아가기</button></p>
        <p class="lauth-fine">코드가 오지 않으면 스팸함을 확인해 주세요. 간편 로그인(구글·네이버·카카오)으로 만든 계정은 그쪽으로 로그인한 뒤 계정에서 비밀번호를 새로 정할 수도 있습니다.</p>
      </div>`;
    const err = s.querySelector('[data-err]');
    const showErr = (msg) => { err.hidden = false; err.textContent = msg; };
    s.querySelector('[data-back]').addEventListener('click', () => renderLogin(s, 'login'));
    s.querySelector('[data-step="1"]').addEventListener('submit', async (e) => {
      e.preventDefault();
      err.hidden = true;
      const email = String(new FormData(e.target).get('email') || '').trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) return showErr('이메일 주소를 확인해 주세요.');
      const btn = s.querySelector('[data-submit]');
      btn.disabled = true; btn.textContent = '보내는 중…';
      try {
        const j = await A.forgotPassword(email);
        if (!j.mail) {
          showErr('이메일 발송이 아직 설정되지 않았습니다. 간편 로그인으로 들어간 뒤 계정에서 비밀번호를 새로 정해 주세요.');
          btn.disabled = false; btn.textContent = '재설정 코드 보내기';
          return;
        }
        renderForgotStep2(s, email);
      } catch (ex) {
        showErr(ex.message || '코드를 보내지 못했습니다.');
        btn.disabled = false; btn.textContent = '재설정 코드 보내기';
      }
    });
  }
  function renderForgotStep2(s, email) {
    s.innerHTML = `${head('새 비밀번호 정하기', esc(email) + ' 으로 보낸 6자리 코드를 입력해 주세요. 코드는 30분 동안만 쓸 수 있습니다.')}
      <div class="lauth-pad">
        <form class="lauth-form" novalidate>
          <label class="lauth-lb">재설정 코드<input class="lauth-in" name="code" inputmode="numeric" autocomplete="one-time-code" placeholder="6자리 숫자" maxlength="6" required></label>
          <label class="lauth-lb">새 비밀번호<input class="lauth-in" name="password" type="password" autocomplete="new-password" placeholder="8자 이상" required></label>
          <p class="lauth-err" data-err hidden></p>
          <button type="submit" class="lauth-b1 wide" data-submit>비밀번호 바꾸기</button>
        </form>
        <p class="lauth-switch"><button type="button" data-back>로그인으로 돌아가기</button> · <button type="button" data-resend>코드 다시 보내기</button></p>
      </div>`;
    const err = s.querySelector('[data-err]');
    const showErr = (msg) => { err.hidden = false; err.textContent = msg; };
    s.querySelector('[data-back]').addEventListener('click', () => renderLogin(s, 'login'));
    s.querySelector('[data-resend]').addEventListener('click', async () => {
      try { await A.forgotPassword(email); toast('코드를 다시 보냈습니다'); } catch (ex) { showErr(ex.message || '코드를 보내지 못했습니다.'); }
    });
    s.querySelector('form').addEventListener('submit', async (e) => {
      e.preventDefault();
      err.hidden = true;
      const fd = new FormData(e.target);
      const code = String(fd.get('code') || '').replace(/\D/g, '');
      const password = String(fd.get('password') || '');
      if (code.length !== 6) return showErr('재설정 코드 6자리를 입력해 주세요.');
      if (password.length < 8) return showErr('비밀번호는 8자 이상으로 정해 주세요.');
      const btn = s.querySelector('[data-submit]');
      btn.disabled = true; btn.textContent = '바꾸는 중…';
      try {
        await A.resetPassword(email, code, password);
        closePanel();
        toast('비밀번호를 바꿨습니다. 로그인했습니다');
      } catch (ex) {
        showErr(ex.message || '비밀번호를 바꾸지 못했습니다.');
        btn.disabled = false; btn.textContent = '비밀번호 바꾸기';
      }
    });
    setTimeout(() => { const f = s.querySelector('input[name="code"]'); if (f) f.focus(); }, 240);
  }
  function errForProvider(p) {
    const n = { google: '구글', naver: '네이버', kakao: '카카오' }[p] || p;
    return n + ' 로그인은 아직 열리지 않았습니다. 이메일로 로그인해 주세요.';
  }

  /* 패널 뼈대 */
  function renderShell(s) {
    const u = A.user;
    s.innerHTML = `<div class="lauth-head">
        <div class="lauth-id">
          <span class="lauth-av big">${esc((u.name || u.email || '?').slice(0, 1).toUpperCase())}</span>
          <div><b>${esc(u.name || '내 계정')}</b><span>${esc(u.email)}</span></div>
        </div>
        <div class="lauth-headacts">
          <button type="button" class="lauth-setbtn" data-gearset aria-label="설정 — 화면·알림"><span>설정</span></button>
          <button type="button" class="lauth-x" data-close aria-label="닫기">${svg('close')}</button>
        </div>
      </div>
      <nav class="lauth-tabs" role="tablist">
        <button type="button" role="tab" data-tab="activity" aria-selected="${activeTab === 'activity'}">내 활동</button>
        <button type="button" role="tab" data-tab="alerts" aria-selected="${activeTab === 'alerts'}">알림<span class="lauth-tabdot" ${A.unread ? '' : 'hidden'}>${A.unread > 99 ? '99+' : A.unread || ''}</span></button>
        <button type="button" role="tab" data-tab="account" aria-selected="${activeTab === 'account'}">계정</button>
        <button type="button" role="tab" data-tab="settings" aria-selected="${activeTab === 'settings'}">${svg('gear')}<span>설정</span></button>
      </nav>
      <div class="lauth-body" data-body></div>`;
    const body = s.querySelector('[data-body]');
    const gear = s.querySelector('[data-gearset]');
    if (gear) gear.addEventListener('click', () => { activeTab = 'settings'; s.querySelectorAll('[data-tab]').forEach((x) => x.setAttribute('aria-selected', String(x.dataset.tab === 'settings'))); paintTab(body); });
    s.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => {
      activeTab = b.dataset.tab;
      s.querySelectorAll('[data-tab]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
      paintTab(body);
    }));
    paintTab(body);
  }

  function paintTab(body) {
    if (!body) return;
    if (activeTab === 'activity') return paintActivityTab(body);
    if (activeTab === 'alerts') return paintAlertsTab(body);
    if (activeTab === 'account') return paintAccountTab(body);
    return paintSettingsTab(body);
  }

  function currentActions() {
    const meta = pageMeta();
    const liked = A.isLiked(meta.item);
    return `<div class="lauth-now">
      <div class="lauth-now-t"><span class="lauth-now-k">지금 이 화면</span><b>${esc((meta.title || pageKey()).slice(0, 80))}</b></div>
      <div class="lauth-now-b">
        <button type="button" class="lauth-chip ${liked ? 'on' : ''}" data-page-like aria-pressed="${liked}" title="좋아요 — 마이페이지에 모읍니다">${svg('heart')}<span>좋아요</span></button>
        <button type="button" class="lauth-chip" data-page-note>${svg('note')}<span>메모</span></button>
      </div>
      <p class="lauth-hint2">♥ 좋아요는 이 서비스에 모으고, 👍👎 추천해요·별로예요는 맞춤 추천에 씁니다.</p>
    </div>`;
  }

  function serviceLinks() {
    const links = SERVICE_LINKS[A.app] || [];
    if (!links.length) return '';
    return `<div class="lauth-svc">${links.map(([label, href]) =>
      `<a class="lauth-svc-a" href="${esc(href)}">${esc(label)}${svg('arrow', 'go')}</a>`).join('')}</div>`;
  }

  async function paintActivityTab(body) {
    body.innerHTML = currentActions() + serviceLinks() + `
      <div class="lauth-subtabs" role="tablist">
        ${[['likes', '좋아요'], ['views', '최근 본'], ['comments', '메모'], ['prefs', '취향']].map(([k, l]) =>
          `<button type="button" role="tab" data-sub="${k}" aria-selected="${activitySub === k}">${l}</button>`).join('')}
      </div>
      <div class="lauth-list" data-list><div class="lauth-load">${svg('spinner')} 불러오는 중…</div></div>`;
    body.querySelectorAll('[data-sub]').forEach((b) => b.addEventListener('click', () => {
      activitySub = b.dataset.sub;
      body.querySelectorAll('[data-sub]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
      paintList();
    }));
    body.querySelector('[data-page-like]').addEventListener('click', async () => {
      const meta = pageMeta();
      const on = await A.setLike(meta.item, undefined, meta);
      if (on !== null) { body.querySelector('[data-page-like]').classList.toggle('on', on); body.querySelector('[data-page-like]').setAttribute('aria-pressed', String(on)); }
    });
    body.querySelector('[data-page-note]').addEventListener('click', () => openNoteComposer(body));

    async function paintList() {
      const list = body.querySelector('[data-list]');
      if (!list) return;
      list.innerHTML = `<div class="lauth-load">${svg('spinner')} 불러오는 중…</div>`;
      try {
        if (activitySub === 'comments') {
          const items = await A.comments({ limit: 60 });
          list.innerHTML = items.length ? items.map(commentRow).join('') : emptyBox('아직 남긴 메모가 없습니다', '콘텐츠 화면에서 메모를 남기면 여기에 쌓입니다.');
          list.querySelectorAll('[data-cdel]').forEach((b) => b.addEventListener('click', async (e) => {
            e.preventDefault(); e.stopPropagation();
            if (!(await A.confirm('이 메모를 지울까요?', { title: '메모 삭제', ok: '지우기', danger: true }))) return;
            try { await A.deleteComment(b.dataset.cdel); paintList(); } catch (ex) { toast(ex.message); }
          }));
          return;
        }
        if (activitySub === 'prefs') {
          list.innerHTML = await prefsPane();
          return;
        }
        let items = [];
        if (activitySub === 'likes') items = (await A.myLikes({ limit: 60 })).map((x) => ({ ...x, kind: 'like' }));
        if (activitySub === 'views') items = (await A.myViews({ limit: 60 })).map((x) => ({ ...x, kind: 'view' }));
        list.innerHTML = items.length ? items.map(itemRow).join('') : emptyBox(
          activitySub === 'views' ? '최근 본 기록이 없습니다' : '좋아요한 콘텐츠가 없습니다',
          activitySub === 'views' ? '서비스를 쓰면 자동으로 여기에 쌓이고, 누르면 그 콘텐츠로 바로 갑니다.' : '콘텐츠의 ♥를 누르면 이 서비스 것만 여기에 모입니다.'
        );
      } catch (e) {
        list.innerHTML = `<div class="lauth-load">불러오지 못했습니다. ${e.message || ''}</div>`;
      }
    }
    paintList();
  }

  /* 취향 탭 — 서버 요약(/me/taste)과 최근 표시를 함께 보여 준다 */
  async function prefsPane() {
    let t;
    try { t = await A.taste(A.app); } catch (e) { t = A.localTaste(A.app); }
    const items = (await A.myPrefs({ limit: 40 })).map((x) => ({ ...x, kind: x.value === -1 ? 'pref_down' : 'pref_up' }));
    const top = (t.tags || []).filter((x) => x.score > 0).slice(0, 10);
    const neg = (t.tags || []).filter((x) => x.score < 0).slice(-6).reverse();
    const max = top.length ? top[0].score : 1;
    const bar = (x) => `<div class="lauth-tbar"><span class="k">${esc(x.tag)}</span><span class="track"><i style="width:${Math.max(6, Math.round((x.score / max) * 100))}%"></i></span><span class="v">${x.score > 0 ? '+' : ''}${x.score}</span></div>`;
    return `<div class="lauth-taste">
      <div class="lauth-taste-h"><b>추천해요 <span>${t.up || 0}</span> · 별로예요 <span>${t.down || 0}</span></b><span>${t.total || 0}건으로 계산</span></div>
      ${top.length ? `<div class="lauth-tbars">${top.map(bar).join('')}</div>` : '<div class="lauth-empty"><b>아직 취향을 배우는 중입니다</b><p>콘텐츠의 👍 추천해요 · 👎 별로예요를 누르면 여기에 취향 축이 쌓입니다.</p></div>'}
      ${neg.length ? `<div class="lauth-tneg"><span>덜 보여 줄 결</span>${neg.map((x) => `<em>${esc(x.tag)}</em>`).join('')}</div>` : ''}
      ${items.length ? `<div class="lauth-tlist">${items.map(itemRow).join('')}</div>` : ''}
      <p class="lauth-fine">취향 표시는 맞춤 추천에만 쓰고 공개하지 않습니다. 좋아요(♥)와는 다른 기록입니다.</p>
    </div>`;
  }

  function openNoteComposer(body) {
    const meta = pageMeta();
    const wrap = document.createElement('div');
    wrap.className = 'lauth-compose';
    wrap.innerHTML = `<form class="lauth-form">
      <label class="lauth-lb">이 화면에 남길 메모<textarea class="lauth-in" name="body" rows="3" maxlength="2000" placeholder="나중에 다시 볼 내용을 적어 두세요 (나만 봅니다)"></textarea></label>
      <div class="lauth-frow end"><button type="button" class="lauth-b2" data-cancel>취소</button><button type="submit" class="lauth-b1">남기기</button></div>
    </form>`;
    body.insertBefore(wrap, body.firstChild);
    const ta = wrap.querySelector('textarea');
    ta.focus();
    wrap.querySelector('[data-cancel]').addEventListener('click', () => wrap.remove());
    wrap.querySelector('form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const v = ta.value.trim();
      if (!v) return toast('내용을 입력해 주세요');
      try {
        await A.addComment(v, meta);
        toast('메모를 남겼습니다');
        activitySub = 'comments';
        paintActivityTab(body);
      } catch (ex) { toast(ex.message); }
    });
  }

  function thumb(x) {
    if (x.image) return `<span class="lauth-th"><img src="${esc(x.image)}" alt="" loading="lazy" referrerpolicy="no-referrer"></span>`;
    const ic = x.kind === 'like' ? 'heart' : x.kind === 'pref_up' ? 'thumbUp' : x.kind === 'pref_down' ? 'thumbDown' : x.kind === 'comment' ? 'note' : 'clock';
    return `<span class="lauth-th is-empty">${svg(ic)}</span>`;
  }
  function appLabel(app) { return APPS[app] || app; }
  function itemRow(x) {
    const href = x.target_url || '#';
    const badge = x.kind === 'like' ? '좋아요' : x.kind === 'pref_up' ? '추천해요' : x.kind === 'pref_down' ? '별로예요' : x.kind === 'comment' ? '메모' : '최근 본';
    return `<a class="lauth-frow" href="${esc(href)}" ${/^https?:/.test(href) ? '' : 'data-noop'}>
      ${thumb(x)}
      <span class="lauth-rowtx"><span class="lauth-rowk">${badge}</span>
        <b>${esc(x.title || x.item || '제목 없음')}</b>
        ${x.subtitle ? `<span class="lauth-rowsub">${esc(x.subtitle)}</span>` : ''}</span>
      <time>${fmtTime(x.at)}</time></a>`;
  }
  function commentRow(c) {
    return `<div class="lauth-row is-comment" data-href="${esc(c.target_url || '')}">
      <span class="lauth-th is-empty">${svg('note')}</span>
      <span class="lauth-rowtx"><span class="lauth-rowk">메모</span>
        <b>${esc(c.title || c.item || '제목 없음')}</b>
        <span class="lauth-rowsub">${esc(c.body).replace(/\n/g, ' ')}</span></span>
      <span class="lauth-rowend"><time>${fmtTime(c.updated_at)}</time>
        <button type="button" class="lauth-t3 danger" data-cdel="${esc(c.id)}" aria-label="메모 삭제">삭제</button></span></div>`;
  }
  function emptyBox(t, s) {
    return `<div class="lauth-empty"><b>${esc(t)}</b><p>${esc(s)}</p></div>`;
  }

  async function paintAlertsTab(body) {
    body.innerHTML = `<div class="lauth-secrow"><span class="lauth-mut">서비스에서 보낸 알림</span>
        <button type="button" class="lauth-t3" data-readall>모두 읽음</button></div>
      <div class="lauth-list" data-list><div class="lauth-load">${svg('spinner')} 불러오는 중…</div></div>
      <div class="lauth-secrow"><span class="lauth-mut">알림은 서비스별로 켜고 끌 수 있습니다.</span>
        <button type="button" class="lauth-t3" data-opensettings>알림 설정</button></div>`;
    body.querySelector('[data-opensettings]').addEventListener('click', () => { activeTab = 'settings'; const s = sheet(); if (s) renderShell(s); });
    body.querySelector('[data-readall]').addEventListener('click', async () => {
      try { await A.markRead(); paintAlertsTab(body); const s = sheet(); if (s) { const d = s.querySelector('.lauth-tabdot'); if (d) d.hidden = true; } } catch (e) { toast(e.message); }
    });
    const list = body.querySelector('[data-list]');
    try {
      const items = await A.notifications({ limit: 40 });
      list.innerHTML = items.length ? items.map((n) => `
        <a class="lauth-row is-notif ${n.read ? '' : 'is-unread'}" href="${esc(n.target_url || '#')}">
          <span class="lauth-th is-empty">${svg(n.kind === 'price' ? 'star' : n.kind === 'briefing' ? 'bell' : 'bell')}</span>
          <span class="lauth-rowtx"><span class="lauth-rowk">${esc(appLabel(n.app))}${n.read ? '' : ' · 새 알림'}</span>
            <b>${esc(n.title)}</b>${n.body ? `<span class="lauth-rowsub">${esc(n.body)}</span>` : ''}</span>
          <time>${fmtTime(n.created_at)}</time></a>`).join('')
        : emptyBox('알림이 없습니다', '가격·재입고·브리핑 같은 알림이 오면 여기에 쌓입니다.');
      list.querySelectorAll('.lauth-row').forEach((a) => a.addEventListener('click', () => {
        const id = (a.getAttribute('href') || '').split('#')[0];
        A.markRead().catch(() => {});
        if (id && id !== '#') { /* 기본 이동을 그대로 둔다 */ }
      }));
    } catch (e) {
      list.innerHTML = `<div class="lauth-load">알림을 불러오지 못했습니다.</div>`;
    }
  }

  function paintAccountTab(body) {
    const u = A.user;
    body.innerHTML = `
      <form class="lauth-form" data-name-form>
        <label class="lauth-lb">이름<input class="lauth-in" name="name" value="${esc(u.name || '')}" maxlength="40"></label>
        <div class="lauth-frow end"><button type="submit" class="lauth-b2">이름 저장</button></div>
      </form>
      <div class="lauth-sec">
        <h3>비밀번호</h3>
        ${u.has_password ? '' : '<p class="lauth-hint">간편 로그인으로 만든 계정입니다. 비밀번호를 새로 정하면 이메일로도 로그인할 수 있습니다.</p>'}
        <form class="lauth-form" data-pw-form>
          ${u.has_password ? '<label class="lauth-lb">지금 비밀번호<input class="lauth-in" name="current" type="password" autocomplete="current-password"></label>' : ''}
          <label class="lauth-lb">새 비밀번호<input class="lauth-in" name="next" type="password" autocomplete="new-password" placeholder="8자 이상"></label>
          <p class="lauth-err" data-err hidden></p>
          <div class="lauth-frow end"><button type="submit" class="lauth-b2">비밀번호 바꾸기</button></div>
        </form>
      </div>
      <div class="lauth-sec">
        <h3>연결된 간편 로그인</h3>
        <div class="lauth-links" data-links><span class="lauth-mut">확인 중…</span></div>
      </div>
      <div class="lauth-sec">
        <h3>로그인한 기기</h3>
        <div class="lauth-sessions" data-sessions><span class="lauth-mut">확인 중…</span></div>
        <div class="lauth-frow end"><button type="button" class="lauth-b2" data-revoke>다른 기기 모두 로그아웃</button></div>
      </div>
      <div class="lauth-sec">
        <h3>내 데이터</h3>
        <p class="lauth-hint">좋아요·취향·최근 본·메모·알림 설정을 JSON 파일로 받습니다.</p>
        <div class="lauth-frow"><button type="button" class="lauth-b2" data-export>JSON 내려받기</button></div>
      </div>
      <div class="lauth-sec">
        <div class="lauth-frow between"><button type="button" class="lauth-b2" data-logout>로그아웃</button>
          <button type="button" class="lauth-b2 danger" data-del>계정 삭제</button></div>
      </div>
      <p class="lauth-fine">계정을 지우면 좋아요·취향·최근 본·메모·알림 설정이 모두 함께 지워지고 되돌릴 수 없습니다.</p>`;

    body.querySelector('[data-name-form]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const name = e.target.name.value.trim();
      if (!name) return toast('이름을 입력해 주세요');
      try { await A.updateProfile({ name }); toast('이름을 저장했습니다'); const s = sheet(); if (s) renderShell(s); } catch (ex) { toast(ex.message); }
    });
    body.querySelector('[data-pw-form]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const f = e.target; const err = f.querySelector('[data-err]');
      err.hidden = true;
      try { await A.changePassword(f.current ? f.current.value : '', f.next.value); toast('비밀번호를 바꿨습니다'); f.reset(); }
      catch (ex) { err.hidden = false; err.textContent = ex.message; }
    });
    body.querySelector('[data-revoke]').addEventListener('click', async () => {
      if (!(await A.confirm('지금 기기를 빼고 다른 기기의 로그인을 모두 끊습니다.', { title: '다른 기기 로그아웃', ok: '끊기' }))) return;
      try { await A.revokeSessions({ all_others: true }); toast('다른 기기를 로그아웃했습니다'); const s = sheet(); if (s) renderShell(s); } catch (ex) { toast(ex.message); }
    });
    body.querySelector('[data-export]').addEventListener('click', async () => {
      try {
        const j = await A.exportData();
        const blob = new Blob([JSON.stringify(j, null, 2)], { type: 'application/json' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'lets-activity-' + new Date().toISOString().slice(0, 10) + '.json';
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
        toast('내려받았습니다');
      } catch (ex) { toast(ex.message); }
    });
    body.querySelector('[data-logout]').addEventListener('click', async () => { closePanel(); await A.logout(); });
    body.querySelector('[data-del]').addEventListener('click', async () => {
      if (!(await A.confirm('계정과 저장된 모든 데이터를 지웁니다. 되돌릴 수 없습니다.', { title: '계정을 지울까요?', ok: '계정 삭제', danger: true }))) return;
      openDeleteForm();
    });
    api('/auth/me').then((me) => {
      const box = body.querySelector('[data-links]');
      if (!box) return;
      const linked = me.providers || [];
      const names = { google: '구글', naver: '네이버', kakao: '카카오' };
      box.innerHTML = Object.keys(names).map((p) => `<span class="lauth-chip static ${linked.includes(p) ? 'on' : ''}">${names[p]}${linked.includes(p) ? ' 연결됨' : ' 미연결'}</span>`).join('');
    }).catch(() => {});
    A.sessions().then((items) => {
      const box = body.querySelector('[data-sessions]');
      if (!box) return;
      box.innerHTML = items.slice(0, 6).map((x) => `<div class="lauth-sess"><span>${x.current ? '이 기기' : (x.ua ? x.ua.slice(0, 40) : '다른 기기')}</span><time>${fmtTime(x.created_at)}</time></div>`).join('') || '<span class="lauth-mut">세션이 없습니다.</span>';
    }).catch(() => {});
  }

  function openDeleteForm() {
    const m = ensureModal();
    const s = m.querySelector('.lauth-content');
    s.innerHTML = `${head('계정 삭제', '확인을 위해 지금 비밀번호를 넣어 주세요.')}
      <div class="lauth-pad"><form class="lauth-form" data-del-form>
        <label class="lauth-lb">비밀번호<input class="lauth-in" name="pw" type="password" autocomplete="current-password"></label>
        <p class="lauth-err" data-err hidden></p>
        <div class="lauth-frow end"><button type="button" class="lauth-b2" data-close>취소</button><button type="submit" class="lauth-b1 danger">계정 삭제</button></div>
      </form></div>`;
    s.querySelector('[data-del-form]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const err = e.target.querySelector('[data-err]');
      try { await A.deleteAccount(e.target.pw.value); closePanel(); toast('계정을 지웠습니다'); }
      catch (ex) { err.hidden = false; err.textContent = ex.message; }
    });
  }

  /* 설정 — 테마·글자 크기·서비스별 알림 */
  async function paintSettingsTab(body) {
    const s0 = A.settings;
    body.innerHTML = `
      <div class="lauth-sec first">
        <h3>화면</h3>
        <div class="lauth-setrow"><span>테마</span>
          <div class="lauth-seg" data-seg="theme" role="radiogroup" aria-label="테마">
            <button type="button" role="radio" data-lets-v="light" aria-checked="${s0.theme === 'light'}">밝게</button>
            <button type="button" role="radio" data-lets-v="dark" aria-checked="${s0.theme === 'dark'}">어둡게</button>
            <button type="button" role="radio" data-lets-v="system" aria-checked="${s0.theme === 'system'}">시스템</button>
          </div></div>
        <div class="lauth-setrow"><span>글자 크기</span>
          <div class="lauth-seg" data-seg="font_scale" role="radiogroup" aria-label="글자 크기">
            <button type="button" role="radio" data-lets-v="sm" aria-checked="${s0.font_scale === 'sm'}">작게</button>
            <button type="button" role="radio" data-lets-v="md" aria-checked="${s0.font_scale === 'md'}">보통</button>
            <button type="button" role="radio" data-lets-v="lg" aria-checked="${s0.font_scale === 'lg'}">크게</button>
          </div></div>
        <p class="lauth-hint">로그인하면 렛츠의 모든 서비스에서 같은 화면 설정이 적용됩니다.</p>
      </div>
      <div class="lauth-sec">
        <h3>알림 받기</h3>
        <div class="lauth-prefs" data-prefs><div class="lauth-load">${svg('spinner')} 불러오는 중…</div></div>
        <div class="lauth-frow"><button type="button" class="lauth-b2" data-push>기기 푸시 알림 켜기</button></div>
        <p class="lauth-hint" data-pushnote></p>
      </div>
      <div class="lauth-sec">
        <h3>내 활동 요약</h3>
        <p class="lauth-hint" data-stats>불러오는 중…</p>
        <div class="lauth-frow"><button type="button" class="lauth-b2" data-openactivity>전체 활동 보기</button></div>
      </div>`;
    body.querySelectorAll('[data-seg]').forEach((seg) => {
      seg.addEventListener('click', (e) => {
        // 호스트 페이지가 <html data-v="a"> 처럼 같은 이름을 쓰면 closest 가 그쪽까지 올라간다.
        // (렛츠캠핑 html data-v="a" → 세그먼트 여백 클릭이 테마를 "a" 로 저장, 2026-12-10)
        const b = e.target.closest('[data-lets-v]');
        if (!b || !seg.contains(b)) return;
        seg.querySelectorAll('[data-lets-v]').forEach((x) => x.setAttribute('aria-checked', String(x === b)));
        A.setSettings({ [seg.dataset.seg]: b.dataset.letsV });
        if (A.user) toast('설정을 저장했습니다');
      });
    });
    body.querySelector('[data-openactivity]').addEventListener('click', () => { activeTab = 'activity'; const s = sheet(); if (s) renderShell(s); });
    body.querySelector['data-push'] && null;

    const pushBtn = body.querySelector('[data-push]');
    const pushNote = body.querySelector('[data-pushnote]');
    A.pushInfo().then((p) => {
      if (!p.enabled) {
        pushBtn.disabled = true;
        pushBtn.textContent = '기기 푸시 알림 (준비 중)';
        pushNote.textContent = '푸시 알림은 서버 키 등록 후 켜집니다. 지금은 앱 안 알림으로 받습니다.';
        return;
      }
      pushNote.textContent = '브라우저 알림 권한을 허용하면 이 기기로도 알림이 옵니다.';
      pushBtn.addEventListener('click', async () => {
        try { await subscribePush(p.key); toast('이 기기로 알림을 받습니다'); }
        catch (ex) { toast(ex.message); }
      });
    }).catch(() => { pushBtn.disabled = true; });

    A.stats().then((st) => {
      const p = body.querySelector('[data-stats]');
      if (!p) return;
      p.innerHTML = `좋아요 <b>${st.likes || 0}</b> · 취향 <b>${(st.prefs_up || 0)}👍 ${(st.prefs_down || 0)}👎</b> · 최근 본 <b>${st.views || 0}</b> · 메모 <b>${st.comments || 0}</b>`;
    }).catch(() => {});

    try {
      const prefs = await A.notifyPrefs();
      const box = body.querySelector('[data-prefs]');
      if (!box) return;
      const order = [A.app].concat(Object.keys(APPS).filter((x) => x !== A.app));
      box.innerHTML = order.map((app) => {
        const p = prefs.apps[app] || prefs.defaults;
        return `<div class="lauth-prefrow" data-app="${app}">
          <span class="lauth-prefn">${esc(appLabel(app))}${app === A.app ? ' <em>지금 서비스</em>' : ''}</span>
          <label class="lauth-sw"><input type="checkbox" data-k="inapp" ${p.inapp ? 'checked' : ''}><span>앱 안</span></label>
          <label class="lauth-sw ${p.push ? '' : ''}"><input type="checkbox" data-k="push" ${p.push ? 'checked' : ''}><span>푸시</span></label>
        </div>`;
      }).join('');
      box.querySelectorAll('.lauth-prefrow').forEach((row) => {
        row.querySelectorAll('input[data-k]').forEach((cb) => cb.addEventListener('change', async () => {
          const app = row.dataset.app;
          const patch = {};
          row.querySelectorAll('input[data-k]').forEach((x) => { patch[x.dataset.k] = x.checked; });
          try { await A.setNotifyPref(app, patch); toast('알림 설정을 저장했습니다'); }
          catch (e) { cb.checked = !cb.checked; toast(e.message); }
        }));
      });
    } catch (e) {
      const box = body.querySelector('[data-prefs]');
      if (box) box.innerHTML = '<div class="lauth-load">알림 설정을 불러오지 못했습니다.</div>';
    }
  }

  async function subscribePush(key) {
    if (!('serviceWorker' in navigator) || !('PushManager' in window)) throw new Error('이 브라우저는 푸시 알림을 지원하지 않습니다.');
    const perm = await Notification.requestPermission();
    if (perm !== 'granted') throw new Error('브라우저에서 알림을 허용해야 합니다.');
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlB64ToUint8(key) });
    await api('/me/push', { body: { subscription: sub.toJSON(), ua: navigator.userAgent.slice(0, 160) } });
    return true;
  }
  function urlB64ToUint8(base64) {
    const pad = '='.repeat((4 - base64.length % 4) % 4);
    const raw = atob((base64 + pad).replace(/-/g, '+').replace(/_/g, '/'));
    return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
  }

  /* ------------------------------------------------------------ 좋아요 버튼·취향 버튼
     좋아요(♥) — 라인 하트 → 누르면 채운 하트. 지금 화면의 콘텐츠를 마이페이지 목록에 모은다.
     취향(👍/👎) — 추천해요/별로예요. 누른 기록은 맞춤 추천을 배우는 데만 쓴다. */
  A.likeButton = function (item, opts) {
    const o = opts || {};
    const on = A.isLiked(item);
    return `<button type="button" class="lauth-like ${o.cls || ''} ${on ? 'on' : ''}" data-lets-like="${esc(item)}"`
      + ` data-lets-title="${esc(o.title || '')}" data-lets-subtitle="${esc(o.subtitle || '')}"`
      + ` data-lets-image="${esc(o.image || '')}" data-lets-url="${esc(o.url || '')}"`
      + ` aria-pressed="${on}" aria-label="좋아요" title="좋아요 — 마이페이지에 모읍니다">${svg('heart')}</button>`;
  };
  A.prefBar = function (item, opts) {
    const o = opts || {};
    const v = A.prefValue(item);
    const meta = ` data-lets-title="${esc(o.title || '')}" data-lets-subtitle="${esc(o.subtitle || '')}"`
      + ` data-lets-tags="${esc(tagsOf(o.tags).join(','))}" data-lets-image="${esc(o.image || '')}" data-lets-url="${esc(o.url || '')}"`;
    return `<span class="lauth-re ${o.cls || ''}" data-re="${esc(item)}"${meta} role="group" aria-label="취향 표시 — 추천해요·별로예요">`
      + `<button type="button" class="lauth-re-b up ${v === 1 ? 'on' : ''}" data-re-val="1" aria-pressed="${v === 1}" aria-label="추천해요" title="추천해요 — 내 취향으로 배워 맞춤 추천에 씁니다">${svg('thumbUp')}</button>`
      + `<button type="button" class="lauth-re-b down ${v === -1 ? 'on' : ''}" data-re-val="-1" aria-pressed="${v === -1}" aria-label="별로예요" title="별로예요 — 맞춤 추천에서 줄입니다">${svg('thumbDown')}</button>`
      + `</span>`;
  };
  A.reactionBar = A.prefBar;   // 옛 이름(음악·아트 호환)
  A.repaint = function (root) {
    const scope = root || document;
    scope.querySelectorAll('[data-lets-like], [data-lets-save]').forEach((el) => {
      const on = A.isLiked(el.dataset.letsLike || el.dataset.letsSave);
      el.classList.toggle('on', on);
      el.setAttribute('aria-pressed', String(on));
    });
    scope.querySelectorAll('[data-re]').forEach((el) => {
      const v = A.prefValue(el.dataset.re);
      const up = el.querySelector('[data-re-val="1"]');
      const dn = el.querySelector('[data-re-val="-1"]');
      if (up) { up.classList.toggle('on', v === 1); up.setAttribute('aria-pressed', String(v === 1)); }
      if (dn) { dn.classList.toggle('on', v === -1); dn.setAttribute('aria-pressed', String(v === -1)); }
    });
  };

  /* ------------------------------------------------------------ 전역 위임 */
  document.addEventListener('click', async (e) => {
    const mb = e.target.closest('[data-lauth]');
    if (mb) {
      e.preventDefault();
      const what = mb.dataset.lauth;
      if (what === 'login') openPanel('login');
      else if (what === 'bell') openPanel('alerts');
      else if (what === 'search') openSearch();
      else if (what === 'panel') goMyPage();
      else openPanel('activity');
      return;
    }
    const lb = e.target.closest('[data-lets-like], [data-lets-save]');
    if (lb) {
      e.preventDefault(); e.stopPropagation();
      const item = lb.dataset.letsLike || lb.dataset.letsSave;
      const meta = { title: lb.dataset.letsTitle || lb.getAttribute('title') || '', subtitle: lb.dataset.letsSubtitle || '', tags: tagsOf(lb.dataset.letsTags), target_url: lb.dataset.letsUrl || pageMeta().target_url, image_url: lb.dataset.letsImage || '' };
      const on = await A.setLike(item, undefined, meta);
      if (on !== null) {
        lb.classList.toggle('on', on);
        lb.setAttribute('aria-pressed', String(on));
        toast(on ? '좋아요 — 마이페이지에 모았습니다' : '좋아요를 해제했습니다');
      }
      return;
    }
    const rb = e.target.closest('[data-re] [data-re-val]');
    if (rb) {
      e.preventDefault(); e.stopPropagation();
      const host = rb.closest('[data-re]');
      const item = host.dataset.re;
      const val = Number(rb.dataset.reVal);
      if (!A.token) { openPanel('login'); return; }
      const meta = {
        title: host.dataset.letsTitle || '', subtitle: host.dataset.letsSubtitle || '',
        tags: tagsOf(host.dataset.letsTags), image_url: host.dataset.letsImage || '', target_url: host.dataset.letsUrl || '',
      };
      const v = await A.setPref(item, val, meta);
      A.repaint(document);
      if (v !== null) toast(v === 0 ? '취향 표시를 취소했습니다' : v === 1 ? '추천해요 — 취향에 담았습니다' : '별로예요 — 취향에서 덜어냅니다');
      return;
    }
    const cr = e.target.closest('[data-href]');
    if (cr && !e.target.closest('button')) {
      const href = cr.dataset.href;
      if (href) location.href = href;
    }
  }, true);

  document.addEventListener('lets:prefs', () => { A.tasteClear(); A.repaint(document); });
  document.addEventListener('lets:likes', () => A.repaint(document));
  A.on('auth', () => { A.repaint(document); paintBar(); if (A.user) { loadLikes(); loadPrefs(); startPolling(); } else stopPolling(); });
  A.on('prefs', () => A.repaint(document));
  A.on('likes', () => A.repaint(document));

  /* 뮤직 카드(.card[data-id])에 좋아요(♥)와 취향(👍/👎)을 붙인다 */
  const cardObserver = ('MutationObserver' in window) ? new MutationObserver(() => paintCards()) : null;
  function paintCards() {
    if (!A.token || A.app !== 'music') return;
    document.querySelectorAll('.card[data-id]').forEach((card) => {
      const art = card.querySelector('.art');
      if (!art || art.querySelector('[data-lets-like]')) return;
      const id = card.dataset.id;
      const title = (card.querySelector('.ttl, .title, b') || {}).textContent || '';
      const span = document.createElement('span');
      span.className = 'card-acts';
      span.innerHTML = A.likeButton(id, { title: title.trim(), cls: 'card-like' });
      art.appendChild(span);
    });
    A.repaint(document);
  }
  A.on('ready', paintCards);

  /* ------------------------------------------------------------ 최근 본 자동 기록 */
  function scheduleView() {
    if (!A.token) return;
    clearTimeout(viewTimer);
    viewTimer = setTimeout(() => { recordView(); }, 1400);
  }
  function hookNavigation() {
    const fire = () => { lastRecorded = ''; scheduleView(); };
    window.addEventListener('popstate', fire);
    window.addEventListener('hashchange', fire);
    const push = history.pushState, replace = history.replaceState;
    history.pushState = function () { const r = push.apply(this, arguments); fire(); return r; };
    history.replaceState = function () { const r = replace.apply(this, arguments); return r; };
    if ('MutationObserver' in window) {
      const mo = new MutationObserver(() => scheduleView());
      const t = document.querySelector('title');
      if (t) mo.observe(t, { childList: true, characterData: true, subtree: true });
    }
  }

  /* ------------------------------------------------------------ 시작 */
  function boot() {
    // React 로 그려지는 앱(컬처플로우·캘린더 등)은 하이드레이션 뒤에 붙여야 안전하다
    const reactApp = !!document.querySelector('#root, #__next, [data-reactroot]');
    if (reactApp) {
      const late = () => { if (!autoMount()) floatingLauncher(); paintBar(); };
      setTimeout(late, 1000);
      setTimeout(late, 2200);
      setTimeout(late, 4000);
      window.addEventListener('load', () => setTimeout(late, 400));
      // 늦게 그려지는 머리말(캘린더 선택 화면 등)도 잡는다 — 25초 동안만 지켜본다
      if ('MutationObserver' in window) {
        let queued = false;
        const mo = new MutationObserver(() => {
          if (queued) return; queued = true;
          setTimeout(() => { queued = false; if (!document.querySelector('[data-lets-account]')) late(); }, 500);
        });
        mo.observe(document.body, { childList: true, subtree: true });
        setTimeout(() => mo.disconnect(), 25000);
        // React 가 슬롯을 다시 그리며 비워 두는 경우를 채운다
        [1500, 3500, 6000].forEach((ms) => setTimeout(() => {
          const empty = [...document.querySelectorAll('[data-lets-account]')].some((el) => !el.firstChild);
          if (empty) paintBar();
        }, ms));
      }
    } else {
      autoMount();
      // 늦게 그려지는 머리말(React·SPA)도 잡는다 — 슬롯이 사라지면 다시 붙인다
      let n = 0, stable = 0;
      const iv = setInterval(() => {
        n++;
        const slot = document.querySelector('[data-lets-account]');
        const alive = slot && slot.getBoundingClientRect().width > 0;
        if (alive) { stable++; if (stable >= 4) clearInterval(iv); }
        else { stable = 0; autoMount(); }
        if (n > 25) clearInterval(iv);
      }, 900);
    }
    if (!reactApp && !document.querySelector('[data-lets-account]')) {
      let tries = 0;
      const obs = ('MutationObserver' in window) ? new MutationObserver(() => {
        if (document.querySelector('[data-lets-account]')) { obs.disconnect(); return; }
        if (autoMount() || ++tries > 60) { obs.disconnect(); if (!document.querySelector('[data-lets-account]')) floatingLauncher(); }
      }) : null;
      if (obs) obs.observe(document.body, { childList: true, subtree: true });
      setTimeout(() => { if (!document.querySelector('[data-lets-account]')) floatingLauncher(); }, 2500);
    }
    A.init();
    applyQueryParam();
    setTimeout(applyQueryParam, 1600);
    if (cardObserver) cardObserver.observe(document.documentElement, { childList: true, subtree: true });
    // 페이지 안에 <div data-lets-comments> 가 있으면 댓글 상자를 붙인다
    const slots = document.querySelectorAll('[data-lets-comments]');
    slots.forEach((el) => {
      const meta = { app: el.getAttribute('data-lets-app') || A.app };
      if (el.getAttribute('data-item')) meta.item = el.getAttribute('data-item');
      if (el.getAttribute('data-title')) meta.title = el.getAttribute('data-title');
      A.mountComments(el, meta);
    });
    scheduleView();
    hookNavigation();
    window.addEventListener('storage', (e) => {
      if (e.key === K.settings) applySettings(JSON.parse(e.newValue || '{}'));
      if (e.key === K.token) { A.token = JSON.parse(e.newValue || 'null'); A.init(); }
    });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) scheduleView(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();

  window.LetsAuth = A;
})();
