/* 렛츠피플 인물 링크 — 작가 등 인물 이름을 렛츠피플 상세페이지로 연결한다.
   규칙: 정확히 한 명으로 매칭되면 상세(person.html?id=wd-Q…),
         동명이인이면 검색(people.html?q=…), 매칭이 없으면 링크를 만들지 않는다.
   매핑(data/people_qid_map.json)은 scripts/build_people_qid_map.py 가 만든다.
   URN 슬러그(urn:people:person:historical:<slug>)만 있는 인물은 매핑의 urn 표로 QID 를 찾는다. */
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

  function resolve(name, urnSlug) {
    if (!map) return null;
    const slug = urnSlug ? String(urnSlug).split(':').pop() : '';
    const byUrn = slug && map.urn && map.urn[slug];
    if (byUrn && byUrn.qid) return { kind: 'detail', qid: byUrn.qid, href: PEOPLE + 'person.html?id=wd-' + byUrn.qid };
    const key = norm(name);
    if (!key) return null;
    const qid = map.names && map.names[key];
    if (qid) return { kind: 'detail', qid, href: PEOPLE + 'person.html?id=wd-' + qid };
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
    const hit = resolve(name, urn);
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

  const ready = fetch(MAP_URL)
    .then((r) => (r.ok ? r.json() : null))
    .then((j) => {
      if (!j) return null;
      map = j;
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

  window.LetsPeopleLink = { resolve, enhance, ready, PEOPLE };
})();
