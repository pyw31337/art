/* 렛츠아트 ↔ 렛츠 통합 계정 연동 (lets-cloud.js)
   - 작품 좋아요(하트)와 나만의 컬렉션(재생목록)을 D1에 저장한다.
   - 이 기기의 기존 설정(localStorage)은 그대로 두고, 로그인하면 서버와 합친다.
   - 렛츠뮤직과 같은 계정·같은 환경설정(테마·글자 크기)을 쓴다.
*/
(function () {
  'use strict';
  const LA = window.LA;
  const A = window.LetsAuth;
  if (!LA || !A) return;

  const MAPPING_KEY = 'lets.cloud.playlists.v1';   // 로컬 재생목록 id → 서버 id
  const map = () => { try { return JSON.parse(localStorage.getItem(MAPPING_KEY) || '{}'); } catch (e) { return {}; } };
  const setMap = (m) => { try { localStorage.setItem(MAPPING_KEY, JSON.stringify(m)); } catch (e) { /* 무시 */ } };

  let syncing = false;
  let timer = null;
  // 이 기기에 아직 아무 개인 데이터가 없이 시작했는가 (새 기기) — 서버에서 처음 받아 오면 화면을 새로 그린다
  const START_EMPTY = (function () {
    try {
      const p = LA.prefs.get();
      return (p.playlists || []).length + (p.favorites || []).length === 0;
    } catch (e) { return false; }
  })();

  /* ---------------------------------------------------------------- 좋아요 */
  const rawToggleFav = LA.prefs.toggleFav.bind(LA.prefs);
  LA.prefs.toggleFav = function (entry) {
    const on = rawToggleFav(entry);
    if (A.token && entry && entry.i) A.setReaction(entry.i, on ? 1 : -1);
    return on;
  };

  /* 서버의 좋아요를 이 기기 즐겨찾기에 합친다 */
  async function pullFavorites() {
    if (!A.token) return;
    try {
      if (!A.reactionsLoaded()) await new Promise((r) => setTimeout(r, 600));
      const ids = Object.keys(A.reactions || {}).filter((k) => A.reactions[k] === 1);
      const local = LA.prefs.get().favorites;
      const have = new Set(local.map((f) => f.i));
      const missing = ids.filter((id) => !have.has(id)).slice(0, 120);
      if (!missing.length) return;
      const entries = [];
      for (const id of missing) {
        try {
          const d = await LA.work(id);
          if (d) entries.push({ i: d.i || id, t: d.t, a: d.a, y: d.y, th: d.th, im: d.im, m: d.m });
        } catch (e) { /* 작품을 못 찾으면 건너뛴다 */ }
      }
      if (entries.length) {
        LA.prefs.update((p) => { p.favorites = p.favorites.concat(entries); });
        LA.toast ? LA.toast(`${entries.length}개의 좋아요를 이 기기로 가져왔습니다`) : null;
      }
    } catch (e) { /* 무시 */ }
  }

  /* ---------------------------------------------------------------- 재생목록 */
  async function pullPlaylists() {
    if (!A.token) return;
    let server = [];
    try { server = await A.myPlaylists(true); } catch (e) { return; }
    if (!server.length) return;
    const m = map();
    const byServer = {};
    server.forEach((p) => (byServer[p.id] = p));
    const local = LA.prefs.get().playlists;
    const known = new Set(Object.values(m));
    // 서버에만 있는 목록 → 이 기기에 만든다
    const add = [];
    for (const p of server) {
      if (known.has(p.id)) continue;
      let items = [];
      try { items = (await A.playlistItems(p.id)).items; } catch (e) { items = []; }
      const lid = 'cloud_' + p.id;
      add.push({ id: lid, name: p.name, sources: items, shuffle: false, cloud: p.id });
      m[lid] = p.id;
    }
    if (add.length) {
      LA.prefs.update((pp) => { pp.playlists = pp.playlists.concat(add); });
      setMap(m);
    }
  }

  function signature(p) { return JSON.stringify([p.name, p.sources || []]); }

  /* 이 기기의 재생목록을 서버로 밀어 올린다 (바뀐 것만) */
  async function pushPlaylists() {
    if (!A.token) return;
    const local = LA.prefs.get().playlists || [];
    const m = map();
    let changed = false;
    for (const p of local) {
      if (p.id && String(p.id).startsWith('cloud_')) continue;   // 서버에서 온 목록은 그대로 둔다
      const sid = m[p.id];
      const sources = (p.sources || []).slice(0, 1500);
      try {
        if (!sid) {
          const created = await A.createPlaylist(p.name, '');
          m[p.id] = created.id;
          changed = true;
          if (sources.length) await A.setPlaylistItems(created.id, sources);
          p._sig = signature(p);
        } else {
          const sig = signature(p);
          if (p._sig && p._sig !== sig) {
            await A.renamePlaylist(sid, p.name);
            await A.setPlaylistItems(sid, sources);
            p._sig = sig;
          }
        }
      } catch (e) { /* 네트워크 실패는 다음 변경 때 다시 */ }
    }
    if (changed) setMap(m);
  }

  /** 새 기기에서 서버 목록을 처음 받아 왔을 때: 화면을 한 번 다시 그린다 */
  let reloaded = false;   // 이 문서에서는 한 번만 (다시 받을 것이 없으면 다음 문서에서는 일어나지 않는다)
  function reloadOnce() {
    if (reloaded) return;
    reloaded = true;
    try { location.reload(); } catch (e) { /* 무시 */ }
  }

  async function syncAll(opts) {
    if (!A.token || syncing) return;
    syncing = true;
    let added = 0;
    try {
      const before = (LA.prefs.get().playlists || []).length + (LA.prefs.get().favorites || []).length;
      await pullPlaylists();
      await pushPlaylists();
      await pullFavorites();
      const after = (LA.prefs.get().playlists || []).length + (LA.prefs.get().favorites || []).length;
      added = after - before;
    } finally { syncing = false; }
    if (added > 0 && START_EMPTY) reloadOnce();
  }

  function schedule() {
    if (!A.token) return;
    clearTimeout(timer);
    timer = setTimeout(syncAll, 1600);
  }

  window.addEventListener('la:prefs', schedule);
  A.on('auth', (u) => { if (u) setTimeout(() => syncAll({ noReload: true }), 400); });
  document.addEventListener('DOMContentLoaded', () => { if (A.token) setTimeout(syncAll, 800); });
  setTimeout(() => { if (A.token) syncAll(); }, 1500);

  window.LACloud = { sync: syncAll };
})();
