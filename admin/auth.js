/* 렛츠아트 관리자 화면 잠금 — 브라우저 안에서만 동작하는 '화면 잠금'입니다.
 * 서버가 없는 정적 사이트라 진짜 인증이 아닙니다. 그래서 이 화면에는 읽기 전용 실측값만 둡니다(비밀키·토큰 없음).
 * 비밀번호 원문은 어디에도 저장하지 않고, PBKDF2-SHA256(WebCrypto) 해시만 비교합니다.
 *  - 초기 비밀번호가 없습니다. 이 기기에 비밀번호가 없으면 처음 입력한 비밀번호가 이 기기의 비밀번호가 됩니다.
 *  - 비밀번호 변경: 이 기기(localStorage)에만 새 해시를 저장 → 다른 기기에는 적용되지 않음
 *  - 로그인 유지: sessionStorage (탭을 닫으면 해제, 최대 8시간)
 *  - 실패 잠금: localStorage에 횟수와 해제 시각을 저장해 새 탭으로 우회할 수 없습니다.
 */
(function () {
  "use strict";
  var ITER = 150000, MIN_LEN = 8;
  var K_HASH = "la_admin_pw_v1", K_SESS = "la_admin_session_v1", K_FAIL = "la_admin_fail_v1", TTL = 8 * 3600 * 1000;

  function hex(buf) { return Array.prototype.map.call(new Uint8Array(buf), function (b) { return ("0" + b.toString(16)).slice(-2); }).join(""); }
  function unhex(s) { var a = new Uint8Array(s.length / 2); for (var i = 0; i < a.length; i++) a[i] = parseInt(s.substr(i * 2, 2), 16); return a; }
  async function derive(pw, saltHex, iter) {
    var key = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveBits"]);
    return hex(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: unhex(saltHex), iterations: iter }, key, 256));
  }
  function same(a, b) { if (a.length !== b.length) return false; var r = 0; for (var i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i); return r === 0; }
  // 이 기기에 설정된 해시가 없으면 null — 공용으로 통하는 비밀번호는 없습니다.
  function current() {
    try { var c = JSON.parse(localStorage.getItem(K_HASH) || "null"); if (c && c.salt && c.hash && c.iter) return c; } catch (e) {}
    return null;
  }
  function failRec() {
    try { var f = JSON.parse(localStorage.getItem(K_FAIL) || "null"); if (f && typeof f.n === "number") return f; } catch (e) {}
    return { n: 0, until: 0 };
  }
  function wait() { var f = failRec(); return f.until > Date.now() ? Math.ceil((f.until - Date.now()) / 1000) : 0; }
  function recordFail() {
    var f = failRec(); f.n += 1;
    var lockSec = f.n >= 3 ? Math.min(30 * Math.pow(2, f.n - 3), 900) : 0; // 3회부터 30초, 두 배씩, 최대 15분
    f.until = lockSec ? Date.now() + lockSec * 1000 : 0;
    try { localStorage.setItem(K_FAIL, JSON.stringify(f)); } catch (e) {}
  }
  function clearFail() { try { localStorage.removeItem(K_FAIL); } catch (e) {} }

  window.LAAuth = {
    supported: !!(window.crypto && crypto.subtle),
    needsSetup: function () { return !current(); },
    isLoggedIn: function () {
      try { var s = JSON.parse(sessionStorage.getItem(K_SESS) || "null"); return !!(s && Date.now() - s.t < TTL); } catch (e) { return false; }
    },
    logout: function () { sessionStorage.removeItem(K_SESS); },
    isCustom: function () { return !!current(); },
    waitSeconds: wait,
    setup: async function (newPw) {
      if (current()) return { ok: false, reason: "이미 비밀번호가 설정돼 있어요." };
      if (String(newPw || "").length < MIN_LEN) return { ok: false, reason: "새 비밀번호는 8자 이상이어야 해요." };
      var salt = hex(crypto.getRandomValues(new Uint8Array(16)));
      localStorage.setItem(K_HASH, JSON.stringify({ salt: salt, iter: ITER, hash: await derive(String(newPw), salt, ITER) }));
      clearFail();
      sessionStorage.setItem(K_SESS, JSON.stringify({ t: Date.now() }));
      return { ok: true };
    },
    login: async function (pw) {
      if (wait() > 0) return { ok: false, wait: wait() };
      var c = current();
      if (!c) return { ok: false, reason: "이 기기에 비밀번호가 아직 없어요. 처음 입력한 비밀번호로 설정해 주세요." };
      var h = await derive(String(pw || ""), c.salt, c.iter);
      if (same(h, c.hash)) { sessionStorage.setItem(K_SESS, JSON.stringify({ t: Date.now() })); clearFail(); return { ok: true }; }
      recordFail();
      return { ok: false, wait: wait() };
    },
    change: async function (oldPw, newPw) {
      var c = current();
      if (!c) return { ok: false, reason: "먼저 비밀번호를 설정해 주세요." };
      if (!same(await derive(String(oldPw || ""), c.salt, c.iter), c.hash)) return { ok: false, reason: "현재 비밀번호가 맞지 않아요." };
      if (String(newPw || "").length < MIN_LEN) return { ok: false, reason: "새 비밀번호는 8자 이상이어야 해요." };
      var salt = hex(crypto.getRandomValues(new Uint8Array(16)));
      localStorage.setItem(K_HASH, JSON.stringify({ salt: salt, iter: ITER, hash: await derive(String(newPw), salt, ITER) }));
      return { ok: true };
    },
    resetLocal: function () { localStorage.removeItem(K_HASH); clearFail(); }
  };
})();
