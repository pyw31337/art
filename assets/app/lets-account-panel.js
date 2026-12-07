/* 렛츠아트 — '내 액자' 화면에 렛츠 계정 블록을 그린다 (lets-account-panel.js)
   HTML을 건드리지 않고 core.js 가 불러온다. (작품 상세 1.7만 장은 해당 없음)
   - 로그인 상태 · 테마 · 글자 크기
   - 좋아요·재생목록은 서버에도 저장된다는 안내 */
(function () {
  'use strict';
  function ready(fn) {
    if (window.LetsAuth) return fn(window.LetsAuth);
    let n = 0;
    const t = setInterval(() => {
      if (window.LetsAuth || n++ > 80) { clearInterval(t); if (window.LetsAuth) fn(window.LetsAuth); }
    }, 100);
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

  function mount() {
    if (document.getElementById('account')) return;
    const main = document.querySelector('main.wrap');
    if (!main || !/settings\.html$/.test(location.pathname)) return null;
    const sec = document.createElement('section');
    sec.className = 'panel';
    sec.id = 'account';
    sec.innerHTML = `
      <header><div><h2>렛츠 계정 · 화면</h2><p>렛츠뮤직과 렛츠아트가 함께 쓰는 계정입니다. 작품 좋아요와 재생목록, 화면 테마와 글자 크기를 서버에 저장합니다.</p></div></header>
      <div id="accBox"><p class="note">불러오는 중…</p></div>
      <style>
        #accBox .acc-who { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; padding: 6px 0 2px; }
        #accBox .acc-who b { display: block; font-size: 15px; }
        #accBox .acc-who span { display: block; font-size: 12.5px; color: var(--mute); margin-top: 2px; max-width: 60ch; line-height: 1.55; }
        #accBox .acc-grid { display: grid; grid-template-columns: 1fr 1fr; column-gap: 48px; align-items: start; }
        #accBox .acc-seg { justify-self: start; }
        #accBox .acc-seg button[aria-pressed="true"] { background: var(--ink); color: var(--bg); border-color: var(--ink); }
        @media (max-width: 820px) { #accBox .acc-grid { grid-template-columns: 1fr; } }
      </style>`;
    const band = main.querySelector('.ph-band');
    if (band && band.nextSibling) main.insertBefore(sec, band.nextSibling);
    else main.prepend(sec);
    // 바로 가기 메뉴에 '계정 · 화면' 추가
    const jump = main.querySelector('.jump');
    if (jump && !jump.querySelector('a[href="#account"]')) {
      const a = document.createElement('a');
      a.className = 'chip'; a.href = '#account'; a.textContent = '계정 · 화면';
      jump.prepend(a);
    }
    return sec;
  }

  function paint(A) {
    const box = document.getElementById('accBox');
    if (!box) return;
    const s = A.settings || {};
    const u = A.user;
    box.innerHTML = `
      ${u ? `<div class="acc-who">
          <span class="lauth-av big">${esc((u.name || u.email || '?').slice(0, 1).toUpperCase())}</span>
          <div><b>${esc(u.name || '이름 없음')}</b><span>${esc(u.email)}</span></div>
          <span class="grow"></span>
          <button type="button" class="btn btn-ghost btn-sm" data-acc="manage">계정 관리</button>
          <button type="button" class="btn btn-ghost btn-sm" data-acc="logout">로그아웃</button>
        </div>`
        : `<div class="acc-who">
          <div><b>아직 로그인하지 않았습니다</b><span>좋아요와 재생목록은 지금도 이 브라우저에 저장됩니다. 로그인하면 서버에 함께 저장되어 다른 기기에서도 이어집니다.</span></div>
          <span class="grow"></span>
          <button type="button" class="btn btn-primary btn-sm" data-acc="login">로그인 · 회원가입</button>
        </div>`}
      <div class="acc-grid">
        <div class="field"><span>화면 테마</span>
          <div class="seg acc-seg" data-acc-seg="theme">
            <button data-v="light" aria-pressed="${s.theme === 'light'}">밝게</button>
            <button data-v="dark" aria-pressed="${s.theme === 'dark'}">어둡게</button>
            <button data-v="system" aria-pressed="${s.theme === 'system'}">시스템 설정</button>
          </div>
        </div>
        <div class="field"><span>글자 크기</span>
          <div class="seg acc-seg" data-acc-seg="font_scale">
            <button data-v="sm" aria-pressed="${s.font_scale === 'sm'}">작게</button>
            <button data-v="md" aria-pressed="${s.font_scale === 'md'}">보통</button>
            <button data-v="lg" aria-pressed="${s.font_scale === 'lg'}">크게</button>
          </div>
          <p class="note">렛츠뮤직·렛츠아트가 같은 설정을 씁니다. 로그인하면 서버에 저장됩니다.</p>
        </div>
      </div>`;
    box.querySelectorAll('[data-acc]').forEach((b) => b.addEventListener('click', async () => {
      const k = b.dataset.acc;
      if (k === 'login') A.openPanel('login');
      else if (k === 'manage') A.openPanel('account');
      else if (k === 'logout') { await A.logout(); paint(A); }
    }));
    box.querySelectorAll('[data-acc-seg]').forEach((seg) => seg.addEventListener('click', (e) => {
      const b = e.target.closest('[data-v]');
      if (!b) return;
      seg.querySelectorAll('[data-v]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      A.setSettings({ [seg.dataset.accSeg]: b.dataset.v });
    }));
  }

  function start() {
    if (!mount()) return;
    ready((A) => {
      paint(A);
      A.on('auth', () => paint(A));
      A.on('settings', () => {
        const box = document.getElementById('accBox');
        if (!box) return;
        box.querySelectorAll('[data-acc-seg]').forEach((seg) => {
          const v = A.settings[seg.dataset.accSeg];
          seg.querySelectorAll('[data-v]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === v)));
        });
      });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
