/* 렛츠 통합 로그인 SDK — lets-auth.js
   렛츠뮤직·렛츠아트가 같은 계정(lets-account Worker + D1)을 함께 쓴다.
   - pyw31337.github.io 한 출처 안의 모든 서비스가 localStorage 토큰을 공유하므로 한 번 로그인하면 이어진다.
   - 서버: https://lets-account.pages.dev (window.LETS_ACCOUNT_BASE 로 바꿀 수 있다)
   - 기능: 로그인/가입/로그아웃, 프로필·비밀번호·계정 삭제, 구글·네이버·카카오,
           테마·글자 크기 동기화, 좋아요/싫어요, 플레이리스트(컬렉션) 저장
   - OS 기본 alert/confirm/prompt/select 를 쓰지 않는다. 모든 입력은 이 SDK의 모달 안에서 받는다. */
(function () {
  'use strict';
  if (window.LetsAuth) return;

  const API = (window.LETS_ACCOUNT_BASE || 'https://lets-account.pages.dev').replace(/\/$/, '');
  const APP = (function () {
    const a = document.documentElement.getAttribute('data-lets-app');
    if (a) return a;
    if (window.LA) return 'art';                       // 렛츠아트 core.js 가 먼저 뜬 경우
    return /^\/art(\/|$)/.test(location.pathname) ? 'art' : 'music';
  })();
  const K = {
    token: 'lets.auth.token.v1',
    user: 'lets.auth.user.v1',
    settings: 'lets.auth.settings.v1',
  };
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 저장 불가 */ } },
    del(k) { try { localStorage.removeItem(k); } catch (e) { /* 무시 */ } },
  };

  /* ------------------------------------------------------------ 상태 */
  const A = {
    app: APP,
    api: API,
    user: null,
    token: store.get(K.token, null),
    settings: Object.assign({ theme: 'light', font_scale: 'md' }, store.get(K.settings, {})),
    reactions: {},          // item -> 1 | -1
    playlistCache: null,
    providers: null,
    ready: false,
    listeners: {},
  };
  A.on = (ev, fn) => { (A.listeners[ev] = A.listeners[ev] || []).push(fn); return A; };
  A.emit = (ev, d) => (A.listeners[ev] || []).forEach((f) => { try { f(d); } catch (e) { console.warn(e); } });

  /* ------------------------------------------------------------ 설정(테마·글자 크기) — 첫 페인트 전에 적용 */
  function applySettings(s) {
    A.settings = Object.assign({}, A.settings, s || {});
    store.set(K.settings, A.settings);
    const root = document.documentElement;
    const theme = A.settings.theme || 'light';
    root.setAttribute('data-theme', theme === 'system'
      ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : theme);
    root.setAttribute('data-theme-pref', theme);
    root.setAttribute('data-fs', A.settings.font_scale || 'md');
    const m = document.querySelector('meta[name="theme-color"]');
    if (m) {
      const dark = root.getAttribute('data-theme') === 'dark';
      m.setAttribute('content', dark ? '#14120F' : (A.app === 'art' ? '#F5F2EC' : '#F6F1E6'));
    }
    A.emit('settings', A.settings);
  }
  applySettings(A.settings);
  try {
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if ((A.settings.theme || 'light') === 'system') applySettings({});
    });
  } catch (e) { /* 구형 브라우저 */ }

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
    paintAccount();
  }
  function clearSession() {
    A.token = null;
    A.user = null;
    A.reactions = {};
    A.playlistCache = null;
    store.del(K.token); store.del(K.user);
    A.emit('auth', null);
    paintAccount();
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
    history.replaceState(null, '', location.pathname + location.search);
    if (token) { setSession(token); localStorage.setItem('lets.auth.justLoggedIn', '1'); }
    if (err) setTimeout(() => toast(err === 'cancelled' ? '로그인을 취소했습니다' : '간편 로그인에 실패했습니다'), 400);
  })();

  A.init = async function () {
    // 캐시된 사용자로 먼저 그린다 (서버 응답을 기다리며 화면이 비지 않게)
    A.user = store.get(K.user, null);
    paintAccount();
    if (!A.token) { A.ready = true; A.emit('ready', null); return null; }
    try {
      const me = await api('/auth/me');
      A.user = me.user; store.set(K.user, me.user);
      if (me.settings) applySettings(me.settings);
      loadReactions();
      A.emit('auth', A.user);
    } catch (e) {
      if (e.status === 401) clearSession();
      else A.offline = true;
    }
    A.ready = true;
    A.emit('ready', A.user);
    paintAccount();
    return A.user;
  };
  A.refresh = A.init;

  A.signup = async function (email, password, name) {
    const j = await api('/auth/signup', { body: { email, password, name } });
    setSession(j.token, j.user);
    if (j.settings) applySettings(j.settings);
    loadReactions();
    return j.user;
  };
  A.login = async function (email, password) {
    const j = await api('/auth/login', { body: { email, password } });
    setSession(j.token, j.user);
    if (j.settings) applySettings(j.settings);
    loadReactions();
    return j.user;
  };
  A.updateProfile = async function (patch) {
    const j = await api('/auth/me', { method: 'PATCH', body: patch });
    A.user = j.user; store.set(K.user, j.user); paintAccount(); A.emit('auth', A.user);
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
  let settingsSeq = 0;
  A.setSettings = async function (patch) {
    applySettings(patch);                        // 화면에 즉시
    if (!A.token) return A.settings;
    const mine = ++settingsSeq;                  // 연달아 바꿔도 늦게 온 응답이 최신 값을 덮지 않게
    try {
      const j = await api('/me/settings', { method: 'PUT', body: {
        theme: A.settings.theme, font_scale: A.settings.font_scale,
      } });
      if (mine === settingsSeq && j.settings) applySettings(j.settings);
    } catch (e) { console.warn('설정 저장 실패', e); }
    return A.settings;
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

  /* ------------------------------------------------------------ 좋아요 · 싫어요 */
  let reactionLoaded = false;
  async function loadReactions() {
    if (!A.token || reactionLoaded) return;
    try {
      const j = await api('/me/reactions?app=' + A.app);
      A.reactions = {};
      (j.items || []).forEach((x) => (A.reactions[x.item] = x.value));
      reactionLoaded = true;
      A.emit('reactions', A.reactions);
      document.dispatchEvent(new CustomEvent('lets:reactions'));
    } catch (e) { /* 오프라인 */ }
  }
  A.reactionsLoaded = () => reactionLoaded;
  A.value = (item) => (A.reactions[item] || 0);
  A.setReaction = async function (item, value) {
    if (!A.token) { openPanel('login'); return null; }
    const before = A.reactions[item] || 0;
    const next = before === value ? 0 : value;
    if (next === 0) delete A.reactions[item]; else A.reactions[item] = next;
    A.emit('reactions', A.reactions);
    document.dispatchEvent(new CustomEvent('lets:reactions'));
    try {
      await api('/me/reactions', { method: 'PUT', body: { app: A.app, item, value: next } });
    } catch (e) {
      if (next === 0) delete A.reactions[item]; else A.reactions[item] = before;
      A.emit('reactions', A.reactions);
      toast('저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요');
      return null;
    }
    return next;
  };
  A.like = (item) => A.setReaction(item, 1);
  A.dislike = (item) => A.setReaction(item, -1);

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

  /* ------------------------------------------------------------ UI */
  const ICON = {
    user: '<path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z"/><path d="M4 20c1.6-3.4 4.4-5 8-5s6.4 1.6 8 5"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    check: '<path d="M5 12.5 10 17l9-10"/>',
    up: '<path d="M7 14l5-5 5 5"/>',
    down: '<path d="M7 10l5 5 5-5"/>',
    heart: '<path d="M12 20s-7-4.4-9-9.2C1.7 7.5 4 4.5 7.2 4.5c2 0 3.5 1.1 4.8 2.8 1.3-1.7 2.8-2.8 4.8-2.8 3.2 0 5.5 3 4.2 6.3C19 15.6 12 20 12 20z"/>',
    thumbUp: '<path d="M7 21V9l4.2-6 1.3 1a3 3 0 0 1 1 2.3V9h4.2a2 2 0 0 1 2 2.4l-1.2 7A2.2 2.2 0 0 1 16.3 20H7Z"/><path d="M3 9h4v12H3z"/>',
    thumbDown: '<path d="M17 3v12l-4.2 6-1.3-1a3 3 0 0 1-1-2.3V15H6.3a2 2 0 0 1-2-2.4l1.2-7A2.2 2.2 0 0 1 7.7 4H17Z"/><path d="M21 15h-4V3h4z"/>',
    spinner: '<circle cx="12" cy="12" r="8" stroke-dasharray="34 18" stroke-linecap="round"><animateTransform attributeName="transform" type="rotate" from="0 12 12" to="360 12 12" dur="0.9s" repeatCount="indefinite"/></circle>',
  };
  function svg(name, cls) {
    const filled = name === 'heart' || name === 'thumbUp' || name === 'thumbDown';
    return `<svg class="lauth-i ${cls || ''}" viewBox="0 0 24 24" aria-hidden="true" fill="${filled ? 'none' : 'none'}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${ICON[name] || ''}</svg>`;
  }
  A.icon = svg;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  A.esc = esc;

  function toast(msg) {
    let el = document.querySelector('.lauth-toast');
    if (!el) { el = document.createElement('div'); el.className = 'lauth-toast'; el.setAttribute('role', 'status'); document.body.appendChild(el); }
    el.textContent = msg;
    el.classList.add('on');
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove('on'), 2600);
  }
  A.toast = toast;

  /* 계정 버튼 — 머리말에 붙는다 */
  function paintAccount() {
    document.querySelectorAll('[data-lets-account]').forEach((slot) => {
      const u = A.user;
      slot.innerHTML = u
        ? `<button type="button" class="lauth-btn is-user" data-lauth="panel" aria-haspopup="dialog">
             <span class="lauth-av">${esc((u.name || u.email || '?').trim().slice(0, 1).toUpperCase())}</span>
             <span class="lauth-bn">${esc(u.name || '내 계정')}</span>
           </button>`
        : `<button type="button" class="lauth-btn" data-lauth="login" aria-haspopup="dialog">${svg('user')}<span>로그인</span></button>`;
    });
  }
  A.mount = function (selector) {
    const el = typeof selector === 'string' ? document.querySelector(selector) : selector;
    if (!el || el.dataset.letsMounted) return;
    el.dataset.letsMounted = '1';
    el.setAttribute('data-lets-account', '');
    el.classList.add('lauth-slot');
    paintAccount();
  };
  /** 머리말에 자동으로 붙인다 — 페이지마다 마크업을 고치지 않아도 되게 */
  function autoMount() {
    if (document.querySelector('[data-lets-account]')) return;
    const host = document.querySelector('.la-header')            // 렛츠아트
      || document.querySelector('.top-in')                       // 렛츠뮤직
      || document.querySelector('header');
    if (!host) return;
    const slot = document.createElement('div');
    slot.className = 'lauth-slot';
    slot.setAttribute('data-lets-account', '');
    const anchor = host.querySelector('.fbtn') || host.querySelector('.searchbtn') || host.querySelector('.menubtn');
    if (anchor && anchor.parentElement === host) host.insertBefore(slot, anchor);
    else host.appendChild(slot);
  }

  /* ------------------------------------------------------------ 모달 */
  let modal = null;
  let modalCleanup = null;

  function closePanel() {
    if (!modal) return;
    const m = modal; modal = null;
    m.classList.remove('on');
    document.documentElement.classList.remove('lauth-lock');
    setTimeout(() => m.remove(), 220);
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
    modal.setAttribute('aria-label', '내 계정');
    modal.innerHTML = '<div class="lauth-scrim" data-close></div><div class="lauth-sheet" role="document"></div>';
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
  const sheet = () => modal && modal.querySelector('.lauth-sheet');

  function openPanel(view) {
    const m = ensureModal();
    if (view === 'login' || !A.user) renderLogin(m.querySelector('.lauth-sheet'), view === 'signup' ? 'signup' : 'login');
    else renderAccount(m.querySelector('.lauth-sheet'), view || 'account');
  }
  A.openPanel = openPanel;
  A.confirm = function (message, opts) {
    // SDK 안의 확인 상자 (OS confirm 금지)
    return new Promise((resolve) => {
      const m = ensureModal();
      const s = m.querySelector('.lauth-sheet');
      s.innerHTML = `<div class="lauth-pad">
        <h2 class="lauth-h2">${esc((opts && opts.title) || '확인해 주세요')}</h2>
        <p class="lauth-p">${esc(message)}</p>
        <div class="lauth-row end"><button type="button" class="lauth-b2" data-no>취소</button><button type="button" class="lauth-b1 ${opts && opts.danger ? 'danger' : ''}" data-yes>${esc((opts && opts.ok) || '확인')}</button></div>
      </div>`;
      s.querySelector('[data-yes]').addEventListener('click', () => { closePanel(); resolve(true); });
      s.querySelector('[data-no]').addEventListener('click', () => { closePanel(); resolve(false); });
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
    s.innerHTML = `${head(mode === 'signup' ? '회원가입' : '로그인', mode === 'signup' ? '렛츠뮤직·렛츠아트에서 함께 쓰는 계정 하나면 됩니다.' : '한 번 로그인하면 렛츠의 모든 서비스가 이어집니다.')}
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
        <p class="lauth-fine">비로그인 상태에서도 음악과 작품 감상은 그대로 됩니다. 로그인하면 좋아요·플레이리스트·설정이 서버에 저장됩니다.</p>
      </div>`;
    const form = s.querySelector('form');
    const err = s.querySelector('[data-err]');
    const submit = s.querySelector('[data-submit]');
    const showErr = (msg) => { err.hidden = false; err.textContent = msg; };
    s.querySelectorAll('[data-mode]').forEach((b) => b.addEventListener('click', () => renderLogin(s, b.dataset.mode)));
    const fg = s.querySelector('[data-forgot]');
    if (fg) fg.addEventListener('click', () => renderForgot(s, (form.email && form.email.value) || ''));
    // 간편 로그인 상태
    A.providersInfo().then((p) => {
      if (!p) return;
      s.querySelectorAll('[data-pv]').forEach((b) => {
        const info = p[b.dataset.pv] || { enabled: false };
        if (!info.enabled) {
          b.classList.add('is-off');
          b.setAttribute('aria-disabled', 'true');
          b.innerHTML += '<span class="lauth-soon">준비 중</span>';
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
        closePanel();
        toast(mode === 'signup' ? '계정을 만들었습니다. 환영합니다!' : (A.user && A.user.name ? A.user.name + '님, 반갑습니다' : '로그인했습니다'));
        syncLocalData();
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

  /* 로그인 후 이 기기에 쌓인 좋아요·목록을 서버와 합친다 */
  async function syncLocalData() {
    try {
      const raw = localStorage.getItem(A.app === 'art' ? 'la2:prefs' : 'letsmusic.queue.v2');
      if (!raw) return;
      if (A.app === 'music') {
        const ids = JSON.parse(raw);
        if (Array.isArray(ids) && ids.length) {
          // 좋아요로 바꾸지 않는다 — 이 기기에서 담아 둔 목록은 '플레이리스트'로 옮긴다
          const pl = await api('/me/playlists', { body: { app: 'music', name: '이 기기에서 담아 둔 곡', desc: '로그인 전에 담아 둔 목록' } });
          await api('/me/playlists/' + pl.playlist.id + '/items', { body: { item: String(ids[0]) } });
          for (const id of ids.slice(1, 200)) {
            await api('/me/playlists/' + pl.playlist.id + '/items', { body: { item: String(id) } }).catch(() => null);
          }
          toast('이 기기에서 담아 둔 ' + ids.length + '곡을 플레이리스트로 옮겼습니다');
          A.playlistCache = null;
        }
      }
    } catch (e) { /* 무시 */ }
  }

  /* 계정 관리 */
  function renderAccount(s, view) {
    const u = A.user;
    const tab = view === 'settings' ? 'settings' : 'account';
    s.innerHTML = `${head(u.name || '내 계정', u.email)}
      <div class="lauth-tabs" role="tablist">
        <button type="button" role="tab" data-tab="account" aria-selected="${tab === 'account'}">계정</button>
        <button type="button" role="tab" data-tab="settings" aria-selected="${tab === 'settings'}">환경설정</button>
      </div>
      <div class="lauth-pad" data-body></div>`;
    const body = s.querySelector('[data-body]');
    s.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => {
      s.querySelectorAll('[data-tab]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
      if (b.dataset.tab === 'account') paintAccountTab(body); else paintSettingsTab(body);
    }));
    if (tab === 'settings') paintSettingsTab(body); else paintAccountTab(body);
  }

  function paintAccountTab(el) {
    const u = A.user;
    el.innerHTML = `
      <div class="lauth-id">
        <span class="lauth-av big">${esc((u.name || u.email || '?').slice(0, 1).toUpperCase())}</span>
        <div><b>${esc(u.name || '이름 없음')}</b><span>${esc(u.email)}</span></div>
      </div>
      <form class="lauth-form" data-name-form>
        <label class="lauth-lb">이름<input class="lauth-in" name="name" value="${esc(u.name || '')}" maxlength="40"></label>
        <button type="submit" class="lauth-b2">이름 저장</button>
      </form>
      <div class="lauth-sec">
        <h3>비밀번호</h3>
        ${u.has_password ? '' : '<p class="lauth-hint">간편 로그인으로 만든 계정입니다. 비밀번호를 새로 정하면 이메일로도 로그인할 수 있습니다.</p>'}
        <form class="lauth-form" data-pw-form>
          ${u.has_password ? '<label class="lauth-lb">지금 비밀번호<input class="lauth-in" name="current" type="password" autocomplete="current-password"></label>' : ''}
          <label class="lauth-lb">새 비밀번호<input class="lauth-in" name="next" type="password" autocomplete="new-password" placeholder="8자 이상"></label>
          <p class="lauth-err" data-err hidden></p>
          <button type="submit" class="lauth-b2">비밀번호 바꾸기</button>
        </form>
      </div>
      <div class="lauth-sec">
        <h3>연결된 간편 로그인</h3>
        <div class="lauth-links" data-links><span class="lauth-mut">확인 중…</span></div>
      </div>
      <div class="lauth-sec">
        <button type="button" class="lauth-b2" data-logout>로그아웃</button>
        <button type="button" class="lauth-b2 danger" data-del>계정 삭제</button>
      </div>
      <p class="lauth-fine">계정을 지우면 좋아요·플레이리스트·설정이 모두 함께 지워지고 되돌릴 수 없습니다.</p>`;

    el.querySelector('[data-name-form]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const name = e.target.name.value.trim();
      if (!name) return toast('이름을 입력해 주세요');
      try { await A.updateProfile({ name }); toast('이름을 저장했습니다'); paintAccountTab(el); } catch (ex) { toast(ex.message); }
    });
    el.querySelector('[data-pw-form]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const f = e.target; const err = f.querySelector('[data-err]');
      err.hidden = true;
      try {
        await A.changePassword(f.current ? f.current.value : '', f.next.value);
        toast('비밀번호를 바꿨습니다');
        f.reset();
      } catch (ex) { err.hidden = false; err.textContent = ex.message; }
    });
    el.querySelector('[data-logout]').addEventListener('click', async () => { closePanel(); await A.logout(); });
    el.querySelector('[data-del]').addEventListener('click', async () => {
      const ok = await A.confirm('계정과 저장된 모든 데이터를 지웁니다. 되돌릴 수 없습니다.', { title: '계정을 지울까요?', ok: '계정 삭제', danger: true });
      if (!ok) { openPanel('account'); return; }
      openDeleteForm();
    });
    // 연결 상태
    api('/auth/me').then((me) => {
      const box = el.querySelector('[data-links]');
      if (!box) return;
      const linked = me.providers || [];
      const names = { google: '구글', naver: '네이버', kakao: '카카오' };
      box.innerHTML = Object.keys(names).map((p) => `<span class="lauth-chip ${linked.includes(p) ? 'on' : ''}">${names[p]}${linked.includes(p) ? ' 연결됨' : ' 미연결'}</span>`).join('');
    }).catch(() => {});
  }
  function openDeleteForm() {
    const m = ensureModal();
    const s = m.querySelector('.lauth-sheet');
    s.innerHTML = `${head('계정 삭제', '확인을 위해 지금 비밀번호를 넣어 주세요.')}
      <div class="lauth-pad"><form class="lauth-form" data-del-form>
        <label class="lauth-lb">비밀번호<input class="lauth-in" name="pw" type="password" autocomplete="current-password"></label>
        <p class="lauth-err" data-err hidden></p>
        <div class="lauth-row end"><button type="button" class="lauth-b2" data-close>취소</button><button type="submit" class="lauth-b1 danger">계정 삭제</button></div>
      </form></div>`;
    s.querySelector('[data-del-form]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const err = e.target.querySelector('[data-err]');
      try {
        await A.deleteAccount(e.target.pw.value);
        closePanel(); toast('계정을 지웠습니다');
      } catch (ex) { err.hidden = false; err.textContent = ex.message; }
    });
  }

  function paintSettingsTab(el) {
    const s = A.settings;
    el.innerHTML = `
      <div class="lauth-sec first">
        <h3>테마</h3>
        <div class="lauth-seg" data-seg="theme" role="radiogroup" aria-label="테마">
          <button type="button" role="radio" data-v="light" aria-checked="${s.theme === 'light'}">밝게</button>
          <button type="button" role="radio" data-v="dark" aria-checked="${s.theme === 'dark'}">어둡게</button>
          <button type="button" role="radio" data-v="system" aria-checked="${s.theme === 'system'}">시스템 설정</button>
        </div>
      </div>
      <div class="lauth-sec">
        <h3>글자 크기</h3>
        <div class="lauth-seg" data-seg="font_scale" role="radiogroup" aria-label="글자 크기">
          <button type="button" role="radio" data-v="sm" aria-checked="${s.font_scale === 'sm'}">작게</button>
          <button type="button" role="radio" data-v="md" aria-checked="${s.font_scale === 'md'}">보통</button>
          <button type="button" role="radio" data-v="lg" aria-checked="${s.font_scale === 'lg'}">크게</button>
        </div>
        <p class="lauth-hint">로그인하면 렛츠의 다른 서비스에서도 같은 설정이 적용됩니다.</p>
      </div>
      <div class="lauth-sec">
        <h3>내 활동</h3>
        <p class="lauth-hint" data-stats>불러오는 중…</p>
      </div>`;
    el.querySelectorAll('[data-seg]').forEach((seg) => {
      seg.addEventListener('click', (e) => {
        const b = e.target.closest('[data-v]');
        if (!b) return;
        seg.querySelectorAll('[data-v]').forEach((x) => x.setAttribute('aria-checked', String(x === b)));
        A.setSettings({ [seg.dataset.seg]: b.dataset.v });
        if (A.user) toast('설정을 저장했습니다');
      });
    });
    api('/me/stats').then((j) => {
      const stp = el.querySelector('[data-stats]');
      if (!stp || !j.stats) return;
      const n = j.stats;
      stp.innerHTML = `좋아요 <b>${n.likes}</b> · 싫어요 <b>${n.dislikes}</b> · 플레이리스트 <b>${n.playlists}</b>개`;
    }).catch(() => {});
  }

  /* 좋아요 버튼 묶음 — 어디서나 같은 모양 */
  A.reactionBar = function (item, opts) {
    const v = A.value(item);
    const cls = (opts && opts.cls) || '';
    return `<span class="lauth-re ${cls}" data-re="${esc(item)}">
      <button type="button" class="lauth-re-b up ${v === 1 ? 'on' : ''}" data-re-val="1" aria-pressed="${v === 1}" aria-label="좋아요" title="좋아요">${svg('thumbUp')}</button>
      <button type="button" class="lauth-re-b down ${v === -1 ? 'on' : ''}" data-re-val="-1" aria-pressed="${v === -1}" aria-label="싫어요" title="싫어요">${svg('thumbDown')}</button>
    </span>`;
  };
  A.repaint = function (root) {
    (root || document).querySelectorAll('[data-re]').forEach((el) => {
      const v = A.value(el.dataset.re);
      const up = el.querySelector('[data-re-val="1"]');
      const dn = el.querySelector('[data-re-val="-1"]');
      if (up) { up.classList.toggle('on', v === 1); up.setAttribute('aria-pressed', String(v === 1)); }
      if (dn) { dn.classList.toggle('on', v === -1); dn.setAttribute('aria-pressed', String(v === -1)); }
    });
  };

  /* ------------------------------------------------------------ 전역 위임 */
  document.addEventListener('click', async (e) => {
    const mb = e.target.closest('[data-lauth]');
    if (mb) { e.preventDefault(); openPanel(mb.dataset.lauth === 'login' ? 'login' : 'account'); return; }
    const rb = e.target.closest('[data-re] [data-re-val]');
    if (rb) {
      e.preventDefault(); e.stopPropagation();
      const host = rb.closest('[data-re]');
      const item = host.dataset.re;
      const val = Number(rb.dataset.reVal);
      if (!A.token) { openPanel('login'); return; }
      await A.setReaction(item, val);
      A.repaint(document);
      return;
    }
  }, true);

  document.addEventListener('lets:reactions', () => A.repaint(document));
  A.on('auth', () => { A.repaint(document); paintCards(); });
  A.on('reactions', () => A.repaint(document));

  /* 목록 카드(렛츠뮤직 .card)에 좋아요·싫어요를 붙인다 */
  const cardObserver = ('MutationObserver' in window) ? new MutationObserver(() => paintCards()) : null;
  function paintCards() {
    if (!A.token) return;
    document.querySelectorAll('.card[data-id]').forEach((card) => {
      const art = card.querySelector('.art');
      if (!art || art.querySelector('[data-re]')) return;
      const span = document.createElement('span');
      span.innerHTML = A.reactionBar(card.dataset.id, { cls: 'card-re' });
      art.appendChild(span.firstElementChild);
    });
    A.repaint(document);
  }
  A.on('ready', paintCards);

  /* ------------------------------------------------------------ 시작 */
  function boot() {
    autoMount();
    if (!document.querySelector('[data-lets-account]')) {
      // 머리말이 나중에 그려지는 화면(렛츠아트 core.js 등)을 위해 잠깐 지켜본다
      const obs = new MutationObserver(() => {
        if (document.querySelector('[data-lets-account]')) { obs.disconnect(); return; }
        autoMount();
        if (document.querySelector('[data-lets-account]')) obs.disconnect();
      });
      obs.observe(document.body, { childList: true, subtree: true });
      setTimeout(() => obs.disconnect(), 8000);
    }
    A.init();
    if (cardObserver) cardObserver.observe(document.documentElement, { childList: true, subtree: true });
    // 다른 탭에서 로그인·설정 변경을 따라간다
    window.addEventListener('storage', (e) => {
      if (e.key === K.settings) applySettings(JSON.parse(e.newValue || '{}'));
      if (e.key === K.token) { A.token = JSON.parse(e.newValue || 'null'); A.init(); }
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();

  window.LetsAuth = A;
})();
