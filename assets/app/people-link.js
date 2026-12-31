/* 렛츠피플 인물 링크 — 작가 등 인물 이름을 렛츠피플 상세페이지로 연결한다.
   규칙: 정확히 한 명으로 매칭되면 상세(person.html?id=wd-Q…),
         동명이인이면 검색(people.html?q=…), 매칭이 없으면 링크를 만들지 않는다.
   매핑(data/people_qid_map.json)은 scripts/build_people_qid_map.py 가 만들고,
   scripts/build_ledger_links.py 가 작가ID별 연결 상태(artists)를 덧붙인다(원장 연결 v2).
   작가ID를 알 수 있는 요소(작가 컬렉션 제목, 작가 페이지로 가는 링크 안의 이름, data-artist-id)는
   artists 판정을 먼저 따른다: linked=상세, ambiguous=검색, missing=평문.
   렛츠피플 정확 일치 샤드(people/data/search/exact/)를 읽지 못하면 링크를 만들지 않고 평문으로 둔다.
   v3: 작가ID 를 모르는 이름 요소도 artist_names(작가 이름별 검증 판정)가 missing 이면 평문, ambiguous 면 검색.
   URN 슬러그(urn:people:person:historical:<slug>)만 있는 인물은 매핑의 urn 표로 QID 를 찾는다.
   링크 직전에 렛츠피플 ledger/index.json 의 id_pattern 과 redirects 를 확인한다.
   retired ID 는 canonical ID 로 바꾸고, 확인할 수 없으면 평문으로 둔다. */
(() => {
  'use strict';
  const PEOPLE = 'https://pyw31337.github.io/people/';
  const script = document.currentScript;
  const MAP_URL = script && script.src
    ? new URL('../../data/people_qid_map.json', script.src).href
    : 'data/people_qid_map.json';
  const norm = (s) => String(s || '').normalize('NFKC').toLowerCase().replace(/\s+/g, ' ').trim();
  let map = null;
  let ambiguous = new Set();
  let artists = null; /* 작가ID → {status, people_id} (원장 연결 v2) */
  let peopleReady = false; /* 렛츠피플 샤드를 실제로 읽었을 때만 true */
  const PEOPLE_PROBE = PEOPLE + 'data/search/exact/00.json';
  const PENDING = { kind: 'pending' };
  let idPattern = null;
  let redirectTemplate = '';
  let redirectEnabled = false;
  const redirectShards = new Map();
  let refreshTimer = null;

  function scheduleRefresh() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => enhance(document), 30);
  }

  function redirectBucket(id) {
    /* 렛츠피플 profile-aliases 버킷: 문자 코드의 합 % 64 */
    let n = 0;
    for (const ch of Array.from(String(id))) n += ch.codePointAt(0);
    return (n % 64).toString(16).padStart(2, '0');
  }

  function loadRedirectShard(key) {
    if (redirectShards.has(key)) return redirectShards.get(key);
    const state = { status: 'loading', data: null };
    redirectShards.set(key, state);
    fetch(PEOPLE + redirectTemplate.replace('{shard}', key), { credentials: 'omit' })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => {
        if (j && typeof j === 'object' && !Array.isArray(j)) {
          state.status = 'ok';
          state.data = j;
        } else state.status = 'error';
      })
      .catch(() => { state.status = 'error'; })
      .then(scheduleRefresh);
    return state;
  }

  function detail(id, legacyQid) {
    if (!peopleReady || !idPattern || !id) return null;
    let cur = String(id);
    const seen = new Set();
    while (true) {
      if (seen.has(cur)) return null;
      seen.add(cur);
      if (redirectEnabled) {
        const sh = loadRedirectShard(redirectTemplate.includes('{shard}') ? redirectBucket(cur) : 'all');
        if (sh.status === 'loading') return PENDING;
        if (sh.status !== 'ok') return null;
        if (Object.prototype.hasOwnProperty.call(sh.data, cur)) {
          const next = sh.data[cur];
          if (typeof next !== 'string' || !next) return null;
          cur = next;
          continue;
        }
      }
      break;
    }
    if (!idPattern.test(cur)) return null;
    if (legacyQid && cur === id && /^Q[1-9]\d*$/.test(legacyQid)) {
      return { kind: 'detail', qid: legacyQid, href: PEOPLE + 'person.html?id=wd-' + legacyQid };
    }
    return { kind: 'detail', qid: cur, href: PEOPLE + 'person.html?id=' + encodeURIComponent(cur) };
  }

  function legacyDetail(value) {
    const v = String(value || '');
    return /^Q[1-9]\d*$/.test(v) ? detail('wd-' + v, v) : detail(v);
  }

  function publicHit(hit) {
    return hit === PENDING ? null : hit;
  }

  function artistIdOf(el) {
    if (!el || !el.getAttribute) return '';
    const own = el.getAttribute('data-artist-id');
    if (own) return own;
    const a = el.closest('a[href*="type=artist"]');
    if (a) {
      try { return new URL(a.getAttribute('href'), location.href).searchParams.get('id') || ''; } catch (e) { return ''; }
    }
    if (el.id === 'title' && /collection\.html$/.test(location.pathname)) {
      const p = new URLSearchParams(location.search);
      if (p.get('type') === 'artist') return p.get('id') || '';
    }
    return '';
  }

  function resolveArtist(aid, name) {
    if (!artists || !aid || !artists[aid]) return undefined; /* 판정 없음 → 이름 규칙 */
    const st = artists[aid];
    if (st.status === 'linked' && st.people_id) return detail(st.people_id);
    if (st.status === 'ambiguous') return { kind: 'search', href: PEOPLE + 'people.html?q=' + encodeURIComponent(String(name || '').trim()) };
    return null;
  }

  function resolve(name, urnSlug) {
    if (!map || !peopleReady) return null;
    /* v3: 렛츠아트 작가 이름이면 작가별 검증 판정(artist_names)을 따른다 — 근거 없는 이름 일치는 평문 */
    const artistNameState = map.artist_names && map.artist_names[norm(name)];
    if (artistNameState && artistNameState !== 'linked') {
      if (artistNameState === 'ambiguous') return { kind: 'search', href: PEOPLE + 'people.html?q=' + encodeURIComponent(String(name).trim()) };
      return null;
    }
    const slug = urnSlug ? String(urnSlug).split(':').pop() : '';
    const byUrn = slug && map.urn && map.urn[slug];
    if (byUrn && byUrn.qid) return legacyDetail(byUrn.qid);
    const key = norm(name);
    if (!key) return null;
    const qid = map.names && map.names[key];
    if (qid) return legacyDetail(qid);
    if (ambiguous.has(key)) return { kind: 'search', href: PEOPLE + 'people.html?q=' + encodeURIComponent(String(name).trim()) };
    return null; /* 없으면 무링크 */
  }

  function label(name, hit) {
    return hit.kind === 'detail'
      ? '렛츠피플에서 ' + name + ' 인물 상세 보기'
      : '렛츠피플에서 ' + name + ' 동명이인 검색';
  }

  function linkify(el) {
    if (!el || el.closest('.people-detail-link')) return;
    const explicit = el.getAttribute && (el.getAttribute('data-people-name') || '');
    const urn = el.getAttribute && (el.getAttribute('data-people-urn') || '');
    /* 자식이 있으면 첫 텍스트 노드만 이름 후보로 본다 (예: 작품 상세 .by 의 연도 span) */
    const firstText = [...el.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim());
    const name = (explicit || (firstText ? firstText.textContent : el.textContent) || '').trim();
    if (!name || name.length > 60) return;
    const sig = name + '|' + urn;
    if (el.dataset.peopleDone === sig) return;
    if (!peopleReady) return;
    const byArtist = resolveArtist(artistIdOf(el), name);
    const hit = byArtist !== undefined ? byArtist : resolve(name, urn);
    if (hit === PENDING) return; /* 리다이렉트를 확인할 때까지 평문 유지 */
    el.dataset.peopleDone = sig;
    if (!hit) return;
    el.dataset.peopleHref = hit.href;
    if (el.closest('a')) {
      /* 카드 전체가 이미 링크인 경우 중첩 <a> 대신 이름 클릭만 렛츠피플로 보낸다 */
      el.classList.add('people-detail-link');
      el.setAttribute('role', 'link');
      el.setAttribute('tabindex', '0');
      el.setAttribute('aria-label', label(name, hit));
      el.title = label(name, hit);
      if (!el.dataset.peopleBound) {
        el.dataset.peopleBound = '1';
        el.addEventListener('click', (ev) => {
          if (!el.dataset.peopleHref) return;
          ev.preventDefault(); ev.stopPropagation();
          location.href = el.dataset.peopleHref;
        }, true);
        el.addEventListener('keydown', (ev) => {
          if ((ev.key === 'Enter' || ev.key === ' ') && el.dataset.peopleHref) {
            ev.preventDefault(); ev.stopPropagation();
            location.href = el.dataset.peopleHref;
          }
        });
      }
      return;
    }
    const a = document.createElement('a');
    a.className = 'people-detail-link';
    a.href = hit.href;
    a.title = label(name, hit);
    a.setAttribute('aria-label', label(name, hit));
    if (firstText && !explicit) {
      a.textContent = firstText.textContent.trim();
      el.replaceChild(a, firstText);
      a.insertAdjacentText('afterend', ' ');
    } else {
      a.textContent = name;
      el.textContent = '';
      el.appendChild(a);
    }
  }

  function enhance(root) {
    if (!map) return;
    const scope = root && root.querySelectorAll ? root : document;
    scope.querySelectorAll('[data-people-name],[data-people-urn],.by,.artist-name,.byline-name,#agrid b').forEach(linkify);
    /* 작가 컬렉션 제목 (미술관·테마 제목은 제외) */
    const kind = document.getElementById('kind');
    const title = document.getElementById('title');
    if (title && kind && /작가/.test(kind.textContent)) linkify(title);
  }

  const style = document.createElement('style');
  style.textContent = '.people-detail-link{color:inherit;text-decoration:underline dotted;text-underline-offset:3px;cursor:pointer}'
    + '.people-detail-link:hover{text-decoration-style:solid}';
  document.head.appendChild(style);

  const probe = fetch(PEOPLE_PROBE, { credentials: 'omit' })
    .then((r) => (r.ok ? r.json() : null))
    .then((j) => { peopleReady = !!j && typeof j === 'object'; })
    .catch(() => { peopleReady = false; });

  const ledger = fetch(PEOPLE + 'ledger/index.json', { credentials: 'omit' })
    .then((r) => (r.ok ? r.json() : null))
    .then((j) => {
      const person = j && j.kinds && j.kinds.person;
      if (!person || typeof person.id_pattern !== 'string' || typeof person.redirects !== 'string' || !person.redirects) return;
      idPattern = new RegExp(person.id_pattern);
      redirectTemplate = person.redirects;
      redirectEnabled = true;
    })
    .catch(() => { idPattern = null; });

  const ready = Promise.all([fetch(MAP_URL).then((r) => (r.ok ? r.json() : null)), probe, ledger])
    .then(([j]) => {
      if (!j) return null;
      map = j;
      artists = j.artists && typeof j.artists === 'object' ? j.artists : null;
      ambiguous = new Set(j.ambiguous || []);
      enhance(document);
      let timer = 0;
      new MutationObserver(() => {
        clearTimeout(timer);
        timer = setTimeout(() => enhance(document), 120);
      }).observe(document.body, { childList: true, subtree: true, characterData: true });
      return j;
    })
    .catch(() => null);

  window.LetsPeopleLink = {
    resolve: (name, urnSlug) => publicHit(resolve(name, urnSlug)),
    resolveArtist: (aid, name) => publicHit(resolveArtist(aid, name)),
    enhance, ready, PEOPLE, isPeopleReady: () => peopleReady
  };
})();
