/* 렛츠아트 · 터치 효과 (LAFX)
 * 작품 이미지를 마우스·터치로 건드리면 입자로 흩어지거나, 물결치고, 렌즈처럼 휘고, 물감처럼 번지는 실험적 효과.
 *
 * 설계 메모
 *  - 이미지 출처(R2·미술관 CDN)가 CORS 를 열어 주지 않아 픽셀을 읽는 WebGL 은 쓸 수 없다.
 *    그래서 캔버스에 drawImage 로 "그리기만" 한다 (읽지 않으면 CORS 와 무관) — 타일 조각·배율·회전·클립·축소/확대로 모든 효과를 만든다.
 *  - 원본 <img> 위에 같은 위치·크기·변형으로 캔버스를 겹친다. 효과가 끝나면 캔버스를 숨겨 원본이 그대로 보인다.
 *  - 움직임이 있을 때만 rAF 를 돌린다 (TV 액자를 켜 두어도 전력·발열 부담 없음).
 *  - 설정(켬/끔 · 종류)은 localStorage "la2:fx" 에 저장하고, 모든 화면이 같이 쓴다.
 */
(function (global) {
  "use strict";
  const KEY = "la2:fx";
  const MODES = [["mix", "섞어서"], ["particles", "입자"], ["ripple", "물결"], ["lens", "렌즈"], ["smudge", "번짐"], ["mosaic", "모자이크"], ["glitch", "글리치"], ["light", "손전등"]];
  const NAMES = {}; MODES.forEach(([k, n]) => (NAMES[k] = n));
  const EFFECTS = MODES.map((m) => m[0]).filter((k) => k !== "mix");
  const SKIP = "a,button,input,select,textarea,label,summary,[role=slider],[data-nofx],.drawer,.sheet,.fx-ctl";

  // ------------------------------------------------------------ 설정 (모든 화면 공유)
  const REDUCE = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let prefs = null;
  try { prefs = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { prefs = null; }
  if (!prefs || typeof prefs !== "object") prefs = { on: !REDUCE, mode: "mix" }; // 모션 줄이기를 쓰는 사람에게는 기본 꺼짐
  if (!NAMES[prefs.mode]) prefs.mode = "mix";
  const subs = new Set();
  const persist = () => { try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch (e) { /* 저장 불가 환경 */ } };
  const emit = () => { subs.forEach((f) => { try { f(prefs); } catch (e) { /* 구독자 오류가 다른 구독자를 막지 않게 */ } }); syncUI(); };
  function setEnabled(v) { prefs.on = !!v; persist(); emit(); }
  function setMode(m) { if (NAMES[m]) { prefs.mode = m; persist(); emit(); } }

  // ------------------------------------------------------------ 스타일 (이 파일만 넣어도 동작하게)
  const css = document.createElement("style");
  css.textContent = `
.fx-wrap{position:absolute;left:0;top:0;pointer-events:none;visibility:hidden;transform-origin:0 0}
.fx-wrap.on{visibility:visible}
.fx-wrap canvas{position:absolute;left:0;top:0;width:100%;height:100%;display:block}
.fx-wrap i{position:absolute;width:0;height:0}
.fx-ctl{position:absolute;z-index:4;top:14px;right:var(--gutter,16px);display:flex;align-items:center;gap:10px;padding:6px 12px;border-radius:999px;background:rgba(10,12,14,.5);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);color:#fff;font-size:13px;font-weight:600}
.fx-ctl .toggle{color:#fff;font-size:13px;gap:8px}
.fx-ctl .toggle input{width:34px;height:20px;background:rgba(255,255,255,.28)}
.fx-ctl .toggle input::after{width:14px;height:14px}
.fx-ctl .toggle input:checked{background:var(--teal,#7fc1be)}
.fx-ctl .toggle input:checked::after{transform:translateX(14px)}
.fx-ctl select{appearance:none;-webkit-appearance:none;border:0;border-radius:999px;background:rgba(255,255,255,.16);color:#fff;font:inherit;font-size:12.5px;padding:4px 24px 4px 10px;cursor:pointer;background-image:linear-gradient(45deg,transparent 50%,#fff 50%),linear-gradient(135deg,#fff 50%,transparent 50%);background-position:calc(100% - 13px) 55%,calc(100% - 9px) 55%;background-size:4px 4px;background-repeat:no-repeat}
.fx-ctl select option{color:#111}
.fx-ctl[data-off] select{display:none}
.fx-drag,.fx-drag *{-webkit-user-select:none;user-select:none}
.fx-tag{position:absolute;z-index:6;left:50%;top:18%;transform:translateX(-50%);padding:8px 16px;border-radius:999px;background:rgba(10,12,14,.62);color:#fff;font-size:14px;font-weight:700;letter-spacing:-.01em;pointer-events:none;opacity:0;transition:opacity .35s}
.fx-tag.on{opacity:1}
.fx-hint{position:absolute;z-index:4;top:56px;right:var(--gutter,16px);padding:6px 12px;border-radius:999px;background:rgba(255,255,255,.92);color:#16181a;font-size:12.5px;font-weight:700;pointer-events:none;animation:fxhint 7s ease forwards}
@keyframes fxhint{0%{opacity:0;transform:translateY(-4px)}8%{opacity:1;transform:none}85%{opacity:1}100%{opacity:0}}
@media (max-width:640px){.fx-ctl{top:10px;gap:8px;padding:5px 10px}}
`;
  document.head.appendChild(css);

  // ------------------------------------------------------------ 수학 보조
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const sstep = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
  const rnd = (a, b) => a + Math.random() * (b - a);

  /** object-fit / object-position 을 반영해 그림이 실제로 그려지는 영역(박스 기준 css px) */
  function contentBox(img, W, H) {
    const nw = img.naturalWidth, nh = img.naturalHeight, cs = getComputedStyle(img);
    const fit = cs.objectFit || "fill";
    let w = W, h = H;
    if (fit === "contain" || fit === "scale-down") { const s = Math.min(W / nw, H / nh); w = nw * s; h = nh * s; }
    else if (fit === "cover") { const s = Math.max(W / nw, H / nh); w = nw * s; h = nh * s; }
    else if (fit === "none") { w = nw; h = nh; }
    const pos = (cs.objectPosition || "50% 50%").split(/\s+/);
    const at = (tok, free) => { tok = tok || "50%"; return /%$/.test(tok) ? free * parseFloat(tok) / 100 : parseFloat(tok) || 0; };
    return { x: at(pos[0], W - w), y: at(pos[1], H - h), w, h };
  }

  // ------------------------------------------------------------ 엔진 (이미지 하나에 하나)
  class Engine {
    constructor(img, host) {
      this.img = img; this.host = host;
      const wrap = this.wrap = document.createElement("div"); wrap.className = "fx-wrap";
      wrap.innerHTML = '<canvas></canvas><i data-m="0"></i><i data-m="x"></i><i data-m="y"></i>';
      img.insertAdjacentElement("afterend", wrap);
      this.cv = wrap.firstChild; this.ctx = this.cv.getContext("2d", { alpha: true });
      this.mk = [wrap.querySelector('[data-m="0"]'), wrap.querySelector('[data-m="x"]'), wrap.querySelector('[data-m="y"]')];
      this.cur = null; this.raf = 0; this.last = 0; this.idle = 0; this.key = ""; this.W = 0; this.H = 0; this.k = 1;
      this.p = { x: 0, y: 0, px: 0, py: 0, vx: 0, vy: 0, inside: false, down: false, t: 0, downT: 0 };
      this.S = {}; // 효과별 상태
    }
    /** 원본 <img> 와 같은 자리·크기·변형으로 캔버스를 맞춘다 */
    sync() {
      const img = this.img, w = this.wrap, s = w.style, cs = getComputedStyle(img);
      const W = img.offsetWidth, H = img.offsetHeight;
      s.left = img.offsetLeft + "px"; s.top = img.offsetTop + "px"; s.width = W + "px"; s.height = H + "px";
      s.transform = cs.transform === "none" ? "" : cs.transform; s.transformOrigin = cs.transformOrigin;
      const mask = cs.webkitMaskImage || cs.maskImage;
      s.webkitMaskImage = s.maskImage = mask && mask !== "none" ? mask : "";
      s.borderRadius = cs.borderRadius;
      this.mk[1].style.left = W + "px"; this.mk[2].style.top = H + "px";
      let sc = 1; const m = cs.transform.match(/matrix\(([^)]+)\)/);
      if (m) { const a = m[1].split(",").map(Number); sc = Math.hypot(a[0], a[1]) || 1; }
      const dpr = Math.min(2, global.devicePixelRatio || 1);
      let k = clamp(dpr * Math.min(sc, 1.5), 1, 2.4);
      if (W * H * k * k > 4.6e6) k = Math.sqrt(4.6e6 / (W * H));
      if (W !== this.W || H !== this.H || Math.abs(k - this.k) / this.k > 0.12) {
        this.W = W; this.H = H; this.k = k;
        this.cv.width = Math.max(1, Math.round(W * k)); this.cv.height = Math.max(1, Math.round(H * k));
        this.key = "";
      }
      this.box = contentBox(img, W, H);
    }
    /** 화면 좌표 → 캔버스 좌표 (회전·확대된 부모 안에서도 맞도록 모서리 표식 3개로 역산) */
    local(e) {
      const a = this.mk[0].getBoundingClientRect(), b = this.mk[1].getBoundingClientRect(), c = this.mk[2].getBoundingClientRect();
      const ux = b.left - a.left, uy = b.top - a.top, vx = c.left - a.left, vy = c.top - a.top;
      const det = ux * vy - uy * vx; if (!det) return null;
      const dx = e.clientX - a.left, dy = e.clientY - a.top;
      return { x: ((dx * vy - dy * vx) / det) * this.W, y: ((ux * dy - uy * dx) / det) * this.H };
    }
    ready() { const i = this.img; return i.complete && i.naturalWidth > 0 && this.W > 8 && this.H > 8; }
    pointer(kind, e) {
      this.sync();
      if (!this.ready()) return false;
      const q = this.local(e); if (!q) return false;
      const p = this.p, now = performance.now();
      const dt = Math.max(0.008, (now - p.t) / 1000);
      p.px = p.x; p.py = p.y; p.x = q.x; p.y = q.y;
      if (kind === "move" && p.t && p.inside) { p.vx = (p.x - p.px) / dt; p.vy = (p.y - p.py) / dt; } else { p.vx = 0; p.vy = 0; if (kind !== "up") { p.px = p.x; p.py = p.y; } }
      p.t = now; p.inside = !(kind === "leave" || ((kind === "up" || kind === "cancel") && e.pointerType && e.pointerType !== "mouse")); // 손가락을 떼면 더는 '위에 있는' 것이 아니다
      if (kind === "down") { p.down = true; p.downT = now; } else if (kind === "up" || kind === "cancel") p.down = false;
      if (kind === "leave") { p.inside = false; p.down = false; }
      const mine = e.mode || this.cur;
      if (!this.raf || this.cur !== mine) this.start(mine); // 종류를 바꾸면 바로 그 효과로 (섞어서 모드는 한참 쉬었다 만질 때만 바뀐다)
      const f = FX[this.cur]; if (f && f[kind]) f[kind](this, e);
      this.idle = 0;
      return true;
    }
    start(mode) {
      this.cur = mode; this.wrap.classList.add("on"); this.idle = 0;
      const key = (this.img.currentSrc || this.img.src) + "|" + this.W + "x" + this.H + "|" + this.cur;
      if (key !== this.key) { this.key = key; this.S = {}; const f = FX[this.cur]; if (f && f.init) f.init(this); }
      if (!this.raf) { this.last = performance.now(); this.raf = requestAnimationFrame((t) => this.frame(t)); }
    }
    stop() {
      cancelAnimationFrame(this.raf); this.raf = 0;
      this.wrap.classList.remove("on");
      this.ctx.setTransform(1, 0, 0, 1, 0, 0); this.ctx.clearRect(0, 0, this.cv.width, this.cv.height);
    }
    frame(now) {
      this.raf = 0;
      if (!this.wrap.isConnected || !prefs.on) { this.stop(); return; }
      if (this.p.inside && !this.p.down && now - this.p.t > 4000) this.p.inside = false; // 마우스를 가만히 두면 효과도 잦아든다 (전력 절약)
      const dt = Math.min(0.05, (now - this.last) / 1000); this.last = now;
      this.sync();
      if (!this.ready()) { this.stop(); return; }
      const ctx = this.ctx, k = this.k, f = FX[this.cur];
      ctx.setTransform(k, 0, 0, k, 0, 0); ctx.clearRect(0, 0, this.W, this.H);
      ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high"; ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
      if (f.step) f.step(this, dt, now);
      f.draw(this, ctx, dt, now);
      ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
      if (f.energy(this) > 0) this.idle = Math.min(this.idle, 0.2); else this.idle += dt;
      if (this.idle > 0.45 && !this.p.down) { this.stop(); return; }
      this.raf = requestAnimationFrame((t) => this.frame(t));
    }
    // ---- 그리기 보조
    base(ctx) { const b = this.box; ctx.drawImage(this.img, b.x, b.y, b.w, b.h); }
    /** 그림 좌표(content 기준 css px)의 사각형을 같은 비율의 원본 픽셀 사각형으로 */
    src(cx, cy, cw, ch) { const b = this.box, kx = this.img.naturalWidth / b.w, ky = this.img.naturalHeight / b.h; return [cx * kx, cy * ky, cw * kx, ch * ky]; }
    /** 원본 일부를 (dx,dy,dw,dh)(박스 좌표)에 그린다. 원본 범위를 벗어나면 안쪽으로 당긴다 */
    tile(ctx, scx, scy, ssz, dx, dy, dw, dh) {
      const b = this.box, half = ssz / 2;
      scx = clamp(scx, half, b.w - half); scy = clamp(scy, half, b.h - half);
      const r = this.src(scx - half, scy - half, ssz, ssz);
      ctx.drawImage(this.img, r[0], r[1], r[2], r[3], dx, dy, dw, dh);
    }
    /** 아주 작게 줄여 둔 그림 (입자가 빠져나간 자리를 메우는 흐린 바닥) */
    blur() {
      if (this.S.blur) return this.S.blur;
      const b = this.box, c = document.createElement("canvas"), pw = 40, ph = Math.max(2, Math.round(40 * b.h / b.w));
      c.width = pw; c.height = ph;
      const g = c.getContext("2d"); g.imageSmoothingQuality = "high";
      g.drawImage(this.img, 0, 0, pw, ph); g.fillStyle = "rgba(8,9,11,.5)"; g.fillRect(0, 0, pw, ph);
      return (this.S.blur = c);
    }
    /** 채널별(R·G·B) 복사본 — 글리치의 색 분리용 (그리기 합성만 쓰므로 픽셀 읽기 없음) */
    channels() {
      if (this.S.ch) return this.S.ch;
      const b = this.box, sc = Math.min(1, 1500 / (b.w * this.k)), cw = Math.max(2, Math.round(b.w * this.k * sc)), chh = Math.max(2, Math.round(b.h * this.k * sc));
      this.S.ch = ["#ff0000", "#00ff00", "#0000ff"].map((col) => {
        const c = document.createElement("canvas"); c.width = cw; c.height = chh;
        const g = c.getContext("2d"); g.drawImage(this.img, 0, 0, cw, chh);
        g.globalCompositeOperation = "multiply"; g.fillStyle = col; g.fillRect(0, 0, cw, chh);
        return c;
      });
      return this.S.ch;
    }
  }

  // ------------------------------------------------------------ 효과들
  const FX = {};

  // 입자: 그림이 조각조각 흩어지고, 누르고 있으면 빨려 들고, 놓으면 폭발, 곧 제자리로 돌아온다
  FX.particles = {
    init(e) {
      const b = e.box, c = clamp(Math.round(Math.sqrt(b.w * b.h / 6200)), 9, 22), cols = Math.ceil(b.w / c), rows = Math.ceil(b.h / c), n = cols * rows;
      Object.assign(e.S, { c, cols, rows, n, ox: new Float32Array(n), oy: new Float32Array(n), vx: new Float32Array(n), vy: new Float32Array(n), rot: new Float32Array(n), rv: new Float32Array(n), live: 0 });
    },
    down() {},
    up(e) { const p = e.p, S = e.S, held = Math.min(1.6, (performance.now() - p.downT) / 1000); burst(e, p.x, p.y, 380 + held * 380, 560 + held * 700); },
    move() {},
    step(e, dt) {
      const S = e.S, p = e.p, b = e.box, c = S.c, R = 120;
      let live = 0;
      const sp = Math.hypot(p.vx, p.vy);
      for (let j = 0; j < S.rows; j++) for (let i = 0; i < S.cols; i++) {
        const t = j * S.cols + i, hx = b.x + (i + 0.5) * c, hy = b.y + (j + 0.5) * c;
        let ox = S.ox[t], oy = S.oy[t], vx = S.vx[t], vy = S.vy[t];
        if (p.inside || p.down) {
          const dx = hx + ox - p.x, dy = hy + oy - p.y, d2 = dx * dx + dy * dy;
          if (p.down) { const RR = 320; if (d2 < RR * RR && d2 > 1) { const d = Math.sqrt(d2), f = (1 - d / RR) * 1500; vx += (-dx / d) * f * dt + (-dy / d) * f * 0.35 * dt; vy += (-dy / d) * f * dt + (dx / d) * f * 0.35 * dt; } }
          else if (d2 < R * R && d2 > 0.5) { const d = Math.sqrt(d2), u = 1 - d / R, f = u * u * (700 + sp * 0.9); vx += (dx / d) * f * dt + p.vx * u * 0.04; vy += (dy / d) * f * dt + p.vy * u * 0.04; }
        }
        vx += -ox * 7.5 * dt; vy += -oy * 7.5 * dt;
        const damp = Math.exp(-2.6 * dt); vx *= damp; vy *= damp;
        ox += vx * dt; oy += vy * dt;
        const mag = Math.abs(ox) + Math.abs(oy);
        if (mag < 0.35 && Math.abs(vx) + Math.abs(vy) < 6) { ox = oy = vx = vy = 0; S.rot[t] = 0; S.rv[t] = 0; }
        else { live++; S.rv[t] += (Math.abs(vx) + Math.abs(vy)) * 0.0004 * (t % 2 ? 1 : -1); S.rv[t] *= Math.exp(-3 * dt); S.rot[t] += S.rv[t] * 60 * dt * 0.1; S.rot[t] *= Math.exp(-1.2 * dt); }
        S.ox[t] = ox; S.oy[t] = oy; S.vx[t] = vx; S.vy[t] = vy;
      }
      S.live = live;
    },
    draw(e, ctx) {
      const S = e.S, b = e.box, c = S.c, k = e.k;
      e.base(ctx);
      if (!S.live) return;
      // 빠져나간 자리: 흐리고 어두운 바닥 (한 번의 클립으로)
      ctx.save(); ctx.beginPath();
      for (let j = 0; j < S.rows; j++) for (let i = 0; i < S.cols; i++) { const t = j * S.cols + i; if (S.ox[t] || S.oy[t]) ctx.rect(b.x + i * c - 0.3, b.y + j * c - 0.3, c + 0.6, c + 0.6); }
      ctx.clip(); ctx.imageSmoothingQuality = "low"; ctx.drawImage(e.blur(), b.x, b.y, b.w, b.h); ctx.restore();
      ctx.imageSmoothingQuality = "high";
      for (let j = 0; j < S.rows; j++) for (let i = 0; i < S.cols; i++) {
        const t = j * S.cols + i, ox = S.ox[t], oy = S.oy[t];
        if (!ox && !oy) continue;
        const m = Math.hypot(ox, oy), sz = c * (1 - 0.42 * Math.min(1, m / 90)), r = S.rot[t];
        const px = b.x + (i + 0.5) * c + ox, py = b.y + (j + 0.5) * c + oy;
        const s = e.src(i * c, j * c, c, c);
        ctx.globalAlpha = 1 - 0.25 * Math.min(1, m / 260);
        ctx.setTransform(k * Math.cos(r), k * Math.sin(r), -k * Math.sin(r), k * Math.cos(r), k * px, k * py);
        ctx.drawImage(e.img, s[0], s[1], s[2], s[3], -sz / 2, -sz / 2, sz, sz);
      }
      ctx.globalAlpha = 1;
    },
    energy(e) { return e.S.live || e.p.down ? 1 : 0; },
  };
  function burst(e, x, y, R, power) {
    const S = e.S, b = e.box, c = S.c; if (!S.n) return;
    for (let j = 0; j < S.rows; j++) for (let i = 0; i < S.cols; i++) {
      const t = j * S.cols + i, dx = b.x + (i + 0.5) * c + S.ox[t] - x, dy = b.y + (j + 0.5) * c + S.oy[t] - y, d = Math.hypot(dx, dy);
      if (d > R) continue;
      const u = 1 - d / R, a = d > 0.5 ? Math.atan2(dy, dx) : rnd(0, 6.28), f = power * u * rnd(0.55, 1.15);
      S.vx[t] += Math.cos(a + 0.35) * f; S.vy[t] += Math.sin(a + 0.35) * f - 90 * u; S.rv[t] += rnd(-2.2, 2.2);
    }
  }
  FX.particles.down = function (e) { /* 누르는 동안 빨려 든다 — step 에서 처리 */ };

  // 물결: 누르면 파문이 퍼지고, 움직이면 잔물결이 따라온다
  FX.ripple = {
    init(e) { e.S.rings = []; e.S.lastRing = { x: -999, y: -999 }; },
    down(e) { const p = e.p, r = e.S.rings; r.push({ x: p.x, y: p.y, age: 0, amp: 24, spd: 340 }, { x: p.x, y: p.y, age: -0.16, amp: 14, spd: 300 }, { x: p.x, y: p.y, age: -0.34, amp: 8, spd: 270 }); },
    move(e) { const p = e.p, S = e.S; if (Math.hypot(p.x - S.lastRing.x, p.y - S.lastRing.y) > 38) { S.lastRing = { x: p.x, y: p.y }; if (S.rings.length < 26) S.rings.push({ x: p.x, y: p.y, age: 0, amp: 7 + Math.min(8, Math.hypot(p.vx, p.vy) / 200), spd: 230 }); } },
    up() {},
    step(e, dt) { const S = e.S; S.rings.forEach((r) => (r.age += dt)); S.rings = S.rings.filter((r) => r.age < 3.1); },
    draw(e, ctx) {
      e.base(ctx);
      const S = e.S, b = e.box, c = 8, W = b.w, H = b.h, cols = Math.ceil(W / c), rows = Math.ceil(H / c);
      if (!S.dx || S.dx.length !== cols * rows) { S.dx = new Float32Array(cols * rows); S.dy = new Float32Array(cols * rows); S.on = new Uint8Array(cols * rows); }
      else { S.dx.fill(0); S.dy.fill(0); S.on.fill(0); }
      const dx = S.dx, dy = S.dy, on = S.on;
      const band = 62;
      S.rings.forEach((r) => {
        if (r.age < 0) return;
        const R = r.age * r.spd, a = r.amp * Math.exp(-r.age * 1.15), reach = R + band * 2.2;
        const i0 = Math.max(0, Math.floor((r.x - b.x - reach) / c)), i1 = Math.min(cols - 1, Math.ceil((r.x - b.x + reach) / c));
        const j0 = Math.max(0, Math.floor((r.y - b.y - reach) / c)), j1 = Math.min(rows - 1, Math.ceil((r.y - b.y + reach) / c));
        for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
          const hx = b.x + (i + 0.5) * c, hy = b.y + (j + 0.5) * c, ddx = hx - r.x, ddy = hy - r.y, d = Math.hypot(ddx, ddy), q = d - R;
          if (Math.abs(q) > band * 2.2 || d < 0.5) continue;
          const env = Math.exp(-(q / band) * (q / band)), w = a * env * Math.sin(q / 9);
          const t = j * cols + i; dx[t] += (ddx / d) * w; dy[t] += (ddy / d) * w; on[t] = 1;
        }
      });
      for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
        const t = j * cols + i; if (!on[t] || Math.abs(dx[t]) + Math.abs(dy[t]) < 0.3) continue;
        const x = b.x + i * c, y = b.y + j * c;
        e.tile(ctx, i * c + c / 2 + dx[t], j * c + c / 2 + dy[t], c, x - 0.3, y - 0.3, c + 0.6, c + 0.6);
      }
    },
    energy(e) { return e.S.rings.length; },
  };

  // 렌즈: 손끝을 따라다니는 유리 구슬. 누르면 소용돌이, 움직임에 따라 일렁인다
  FX.lens = {
    init(e) { e.S.L = 0; e.S.sx = e.p.x; e.S.sy = e.p.y; e.S.twist = 0; e.S.pulse = 0; },
    down(e) { e.S.pulse = 1; },
    up() {}, move() {},
    step(e, dt) {
      const S = e.S, p = e.p, want = p.inside || p.down ? 1 : 0;
      S.L += (want - S.L) * Math.min(1, dt * (want ? 9 : 4));
      S.sx += (p.x - S.sx) * Math.min(1, dt * 14); S.sy += (p.y - S.sy) * Math.min(1, dt * 14);
      S.pulse *= Math.exp(-dt * 2.4);
      S.twist += ((p.down ? 3.2 : 1.1) - S.twist) * Math.min(1, dt * 5);
      if (S.L < 0.004) S.L = 0;
    },
    draw(e, ctx) {
      e.base(ctx);
      const S = e.S, b = e.box, L = S.L; if (!L) return;
      const R = (118 + 70 * S.pulse + 22 * Math.sin(performance.now() / 380)) * (0.55 + 0.45 * L), c = 4;
      const x0 = Math.max(b.x, S.sx - R), x1 = Math.min(b.x + b.w, S.sx + R), y0 = Math.max(b.y, S.sy - R), y1 = Math.min(b.y + b.h, S.sy + R);
      const i0 = Math.floor((x0 - b.x) / c), i1 = Math.ceil((x1 - b.x) / c), j0 = Math.floor((y0 - b.y) / c), j1 = Math.ceil((y1 - b.y) / c);
      for (let j = j0; j < j1; j++) for (let i = i0; i < i1; i++) {
        const hx = b.x + (i + 0.5) * c, hy = b.y + (j + 0.5) * c, ddx = hx - S.sx, ddy = hy - S.sy, d = Math.hypot(ddx, ddy);
        if (d >= R) continue;
        const u = 1 - d / R, s = sstep(u), mag = 1 + (0.95 + 0.6 * S.pulse) * L * s, th = S.twist * L * u * u * 1.4;
        const cs = Math.cos(th), sn = Math.sin(th), vx = ddx / mag, vy = ddy / mag;
        e.tile(ctx, S.sx - b.x + vx * cs - vy * sn, S.sy - b.y + vx * sn + vy * cs, c / mag * 1.05, b.x + i * c - 0.25, b.y + j * c - 0.25, c + 0.5, c + 0.5);
      }
      const g = ctx.createRadialGradient(S.sx, S.sy, R * 0.82, S.sx, S.sy, R);
      g.addColorStop(0, "rgba(255,255,255,0)"); g.addColorStop(0.78, `rgba(255,255,255,${0.16 * L})`); g.addColorStop(1, `rgba(255,255,255,${0.04 * L})`);
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(S.sx, S.sy, R, 0, 6.2832); ctx.fill();
      ctx.lineWidth = 1.3; ctx.strokeStyle = `rgba(255,255,255,${0.38 * L})`; ctx.stroke();
    },
    energy(e) { return e.S.L > 0 || e.p.inside ? 1 : 0; },
  };

  // 번짐: 손가락으로 마른 물감을 끌듯 그림이 밀리고, 천천히 다시 굳어 제자리로 돌아온다
  FX.smudge = {
    init(e) {
      const b = e.box, c = clamp(Math.round(Math.sqrt(b.w * b.h / 9000)), 8, 16), cols = Math.ceil(b.w / c), rows = Math.ceil(b.h / c);
      Object.assign(e.S, { c, cols, rows, dx: new Float32Array(cols * rows), dy: new Float32Array(cols * rows), live: 0 });
    },
    down() {}, up() {},
    move(e) {
      const S = e.S, p = e.p, b = e.box, c = S.c;
      const mx = p.x - p.px, my = p.y - p.py, len = Math.hypot(mx, my); if (len < 0.5) return;
      const steps = Math.max(1, Math.ceil(len / 8)), R = p.down ? 110 : 78, pull = p.down ? 1.1 : 0.7;
      for (let n = 1; n <= steps; n++) {
        const qx = p.px + (mx * n) / steps, qy = p.py + (my * n) / steps;
        const i0 = Math.max(0, Math.floor((qx - b.x - R) / c)), i1 = Math.min(S.cols - 1, Math.ceil((qx - b.x + R) / c));
        const j0 = Math.max(0, Math.floor((qy - b.y - R) / c)), j1 = Math.min(S.rows - 1, Math.ceil((qy - b.y + R) / c));
        for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
          const d = Math.hypot(b.x + (i + 0.5) * c - qx, b.y + (j + 0.5) * c - qy); if (d > R) continue;
          const w = sstep(1 - d / R) * pull / steps * 1.6, t = j * S.cols + i;
          S.dx[t] = clamp(S.dx[t] + mx * w, -150, 150); S.dy[t] = clamp(S.dy[t] + my * w, -150, 150);
        }
      }
    },
    step(e, dt) {
      const S = e.S, relax = Math.exp(-dt / 2.1), n = S.cols * S.rows; let live = 0;
      for (let t = 0; t < n; t++) {
        if (!S.dx[t] && !S.dy[t]) continue;
        S.dx[t] *= relax; S.dy[t] *= relax;
        if (Math.abs(S.dx[t]) + Math.abs(S.dy[t]) < 0.4) { S.dx[t] = S.dy[t] = 0; continue; }
        live++;
      }
      S.live = live;
    },
    draw(e, ctx) {
      e.base(ctx);
      const S = e.S, b = e.box, c = S.c;
      for (let j = 0; j < S.rows; j++) for (let i = 0; i < S.cols; i++) {
        const t = j * S.cols + i; if (!S.dx[t] && !S.dy[t]) continue;
        e.tile(ctx, i * c + c / 2 - S.dx[t], j * c + c / 2 - S.dy[t], c, b.x + i * c - 0.3, b.y + j * c - 0.3, c + 0.6, c + 0.6);
      }
    },
    energy(e) { return e.S.live ? 1 : 0; },
  };

  // 모자이크 돋보기: 손끝 둘레가 굵은 픽셀 블록으로 바뀌고, 누르면 더 크게 부풀었다 돌아온다
  FX.mosaic = {
    init(e) { e.S.R = 0; e.S.sx = e.p.x; e.S.sy = e.p.y; e.S.pulse = 0; e.S.tmp = document.createElement("canvas"); },
    down(e) { e.S.pulse = 1; }, up() {}, move() {},
    step(e, dt) {
      const S = e.S, p = e.p, want = p.inside || p.down ? 1 : 0;
      S.R += (want - S.R) * Math.min(1, dt * (want ? 8 : 4)); S.pulse *= Math.exp(-dt * 2.2);
      S.sx += (p.x - S.sx) * Math.min(1, dt * 16); S.sy += (p.y - S.sy) * Math.min(1, dt * 16);
      if (S.R < 0.004) S.R = 0;
    },
    draw(e, ctx) {
      e.base(ctx);
      const S = e.S, b = e.box; if (!S.R) return;
      const Rfull = (150 + 130 * S.pulse) * S.R;
      [[Rfull, 11], [Rfull * 0.58, 26]].forEach(([R, blk]) => {
        const x0 = Math.max(b.x, S.sx - R), y0 = Math.max(b.y, S.sy - R), x1 = Math.min(b.x + b.w, S.sx + R), y1 = Math.min(b.y + b.h, S.sy + R);
        if (x1 <= x0 || y1 <= y0) return;
        // 블록 격자에 맞춰 영역을 잡고, 작게 줄였다가 보간 없이 키운다 → 굵은 픽셀
        const gx0 = Math.floor(x0 / blk) * blk, gy0 = Math.floor(y0 / blk) * blk, gw = Math.ceil((x1 - gx0) / blk) * blk, gh = Math.ceil((y1 - gy0) / blk) * blk;
        const tw = Math.max(1, gw / blk), th = Math.max(1, gh / blk), tmp = S.tmp; tmp.width = tw; tmp.height = th;
        const g = tmp.getContext("2d"); g.imageSmoothingQuality = "high";
        const r = e.src(gx0 - b.x, gy0 - b.y, gw, gh), cx = Math.max(0, r[0]), cy = Math.max(0, r[1]);
        g.drawImage(e.img, r[0], r[1], r[2], r[3], 0, 0, tw, th);
        ctx.save(); ctx.beginPath(); ctx.arc(S.sx, S.sy, R, 0, 6.2832); ctx.clip(); ctx.imageSmoothingEnabled = false;
        ctx.drawImage(tmp, 0, 0, tw, th, gx0, gy0, gw, gh); ctx.restore();
      });
      ctx.lineWidth = 1.3; ctx.strokeStyle = `rgba(255,255,255,${0.5 * S.R})`; ctx.beginPath(); ctx.arc(S.sx, S.sy, Rfull, 0, 6.2832); ctx.stroke();
    },
    energy(e) { return e.S.R > 0 || e.p.inside ? 1 : 0; },
  };

  // 글리치: 빠르게 쓸거나 누르면 화면이 찢어지고 색이 갈라진다
  FX.glitch = {
    init(e) { e.S.g = 0; e.S.bands = null; e.S.bt = 0; },
    down(e) { e.S.g = 1; }, up() {},
    move(e) { e.S.g = Math.max(e.S.g, Math.min(1, Math.hypot(e.p.vx, e.p.vy) / 1400)); },
    step(e, dt, now) {
      const S = e.S; S.g *= Math.exp(-dt * 3.4); if (e.p.down) S.g = Math.max(S.g, 0.5); if (S.g < 0.02) S.g = 0;
      if (S.g && now - S.bt > 70) {
        S.bt = now; const b = e.box, out = []; let y = 0;
        while (y < b.h) { const h = rnd(6, 56), hit = Math.random() < 0.38; out.push({ y, h: Math.min(h, b.h - y), dx: hit ? rnd(-1, 1) * (20 + 110 * S.g) * S.g : 0 }); y += h; }
        S.bands = out;
      }
    },
    draw(e, ctx) {
      const S = e.S, b = e.box;
      if (!S.g || !S.bands) { e.base(ctx); return; }
      const ch = e.channels(), split = 2 + 20 * S.g, cw = ch[0].width, chh = ch[0].height;
      ctx.fillStyle = "#000"; ctx.fillRect(b.x, b.y, b.w, b.h);
      ctx.globalCompositeOperation = "lighter";
      S.bands.forEach((band) => {
        for (let n = 0; n < 3; n++) {
          const sh = (n - 1) * split * (0.6 + 0.4 * (band.dx ? 1.6 : 1)) + band.dx;
          ctx.drawImage(ch[n], 0, (band.y / b.h) * chh, cw, Math.max(1, (band.h / b.h) * chh), b.x + sh, b.y + band.y, b.w, band.h);
        }
      });
      ctx.globalCompositeOperation = "source-over";
    },
    energy(e) { return e.S.g > 0 ? 1 : 0; },
  };

  // 손전등: 어두운 전시실에서 손끝의 불빛이 그림을 비춘다
  FX.light = {
    init(e) { e.S.L = 0; e.S.sx = e.p.x; e.S.sy = e.p.y; e.S.pulse = 0; },
    down(e) { e.S.pulse = 1; }, up() {}, move() {},
    step(e, dt) {
      const S = e.S, p = e.p, want = p.inside || p.down ? 1 : 0;
      S.L += (want - S.L) * Math.min(1, dt * (want ? 6 : 2.2)); S.pulse *= Math.exp(-dt * 2.6);
      S.sx += (p.x - S.sx) * Math.min(1, dt * 7); S.sy += (p.y - S.sy) * Math.min(1, dt * 7);
      if (S.L < 0.004) S.L = 0;
    },
    draw(e, ctx) {
      const S = e.S, b = e.box, L = S.L; if (!L) return;
      const R = (150 + 210 * S.pulse + 14 * Math.sin(performance.now() / 260)) * (0.7 + 0.3 * L);
      ctx.fillStyle = `rgba(3,4,7,${0.86 * L})`; ctx.fillRect(b.x, b.y, b.w, b.h);
      ctx.globalCompositeOperation = "destination-out";
      const g = ctx.createRadialGradient(S.sx, S.sy, 0, S.sx, S.sy, R);
      g.addColorStop(0, "rgba(0,0,0,1)"); g.addColorStop(0.55, "rgba(0,0,0,.82)"); g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g; ctx.fillRect(S.sx - R, S.sy - R, R * 2, R * 2);
      ctx.globalCompositeOperation = "lighter";
      const w = ctx.createRadialGradient(S.sx, S.sy, 0, S.sx, S.sy, R * 0.7);
      w.addColorStop(0, `rgba(255,232,190,${0.1 * L})`); w.addColorStop(1, "rgba(255,232,190,0)");
      ctx.fillStyle = w; ctx.fillRect(S.sx - R, S.sy - R, R * 2, R * 2);
      ctx.globalCompositeOperation = "source-over";
    },
    energy(e) { return e.S.L > 0 || e.p.inside ? 1 : 0; },
  };

  // ------------------------------------------------------------ 연결: 영역(host) 안에서 입력을 받아 지금 보이는 그림에 적용
  const engines = new WeakMap();
  function engineFor(img, host) { let g = engines.get(img); if (!g) { img.draggable = false; g = new Engine(img, host); engines.set(img, g); } return g; }

  let mixI = Math.floor(Math.random() * EFFECTS.length), mixOrder = EFFECTS.slice().sort(() => Math.random() - 0.5);
  function attach(host, opts) {
    opts = opts || {};
    const getImg = opts.getImg || (() => host.querySelector("img"));
    let sessionT = 0, mode = null, tagT = 0;
    const tag = document.createElement("div"); tag.className = "fx-tag"; tag.setAttribute("aria-hidden", "true"); host.appendChild(tag);
    function pick(now) {
      // '섞어서': 한참 만지지 않다가 다시 만질 때마다 다음 효과로 바뀐다
      if (prefs.mode !== "mix") { if (mode !== prefs.mode) { mode = prefs.mode; flash(NAMES[mode]); } sessionT = now; return mode; }
      if (!mode || !EFFECTS.includes(mode) || now - sessionT > 2800) { mode = mixOrder[mixI++ % mixOrder.length]; flash(NAMES[mode]); }
      sessionT = now; return mode;
    }
    function flash(name) { tag.textContent = "효과 · " + name; tag.classList.add("on"); clearTimeout(tagT); tagT = setTimeout(() => tag.classList.remove("on"), 1300); }
    function handle(kind, ev) {
      if (!prefs.on) return;
      if (ev.target && ev.target.closest && ev.target.closest(SKIP)) { if (kind !== "leave" && kind !== "up" && kind !== "cancel") return; }
      if (ev.pointerType === "mouse" && kind === "down" && ev.button !== 0) return;
      const img = getImg(); if (!img) return;
      const eng = engineFor(img, host);
      const now = performance.now();
      ev.mode = kind === "leave" || kind === "up" || kind === "cancel" ? (eng.cur || pick(now)) : pick(now);
      eng.pointer(kind, ev);
    }
    const on = (t, k, passive) => host.addEventListener(t, (e) => handle(k, e), { passive: true });
    // 그림을 끌면 브라우저가 이미지 끌기·글자 선택을 시작해 포인터 입력이 끊긴다 → 막는다
    host.addEventListener("dragstart", (e) => { if (prefs.on && e.target && e.target.tagName === "IMG") e.preventDefault(); });
    host.addEventListener("pointerdown", (e) => { if (prefs.on && !(e.target.closest && e.target.closest(SKIP))) host.classList.add("fx-drag"); });
    ["pointerup", "pointercancel"].forEach((t) => addEventListener(t, () => host.classList.remove("fx-drag"), { passive: true }));
    on("pointermove", "move"); on("pointerdown", "down"); on("pointerup", "up"); on("pointercancel", "cancel"); on("pointerleave", "leave");
    subs.add(() => { if (!prefs.on) { const img = getImg(); const g = img && engines.get(img); if (g) g.stop(); } });
    return { flash };
  }

  // ------------------------------------------------------------ 켬/끔 · 종류 UI (여러 곳에서 같은 상태를 보여준다)
  function syncUI() {
    document.querySelectorAll("[data-fx-toggle]").forEach((i) => { i.checked = prefs.on; });
    document.querySelectorAll("[data-fx-chip]").forEach((b) => b.setAttribute("aria-pressed", String(prefs.on)));
    document.querySelectorAll("[data-fx-mode]").forEach((g) => g.querySelectorAll("[data-v]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === prefs.mode))));
    document.querySelectorAll("select[data-fx-select]").forEach((s) => { s.value = prefs.mode; });
    document.querySelectorAll(".fx-ctl").forEach((c) => (prefs.on ? c.removeAttribute("data-off") : c.setAttribute("data-off", "")));
  }
  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches && t.matches("[data-fx-toggle]")) setEnabled(t.checked);
    else if (t.matches && t.matches("select[data-fx-select]")) setMode(t.value);
  });
  document.addEventListener("click", (e) => {
    const m = e.target.closest && e.target.closest("[data-fx-mode] [data-v]"); if (m) { setMode(m.dataset.v); return; }
    const c = e.target.closest && e.target.closest("[data-fx-chip]"); if (c) setEnabled(!prefs.on);
  });

  /** 히어로 모서리에 붙는 작은 조절 막대 (스위치 + 종류) */
  function mountControl(host, opts) {
    opts = opts || {};
    const el = document.createElement("div"); el.className = "fx-ctl";
    el.innerHTML = `<label class="toggle"><input type="checkbox" data-fx-toggle aria-label="터치 효과"> 터치 효과</label><select data-fx-select aria-label="효과 종류">${MODES.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>`;
    host.appendChild(el); syncUI();
    let seen = false; try { seen = localStorage.getItem("la2:fxHint") === "1"; } catch (e) { /* 무시 */ }
    if (!seen && prefs.on && !opts.noHint) {
      const h = document.createElement("div"); h.className = "fx-hint"; h.textContent = "작품을 만지거나 눌러 보세요";
      host.appendChild(h); setTimeout(() => h.remove(), 7200);
      try { localStorage.setItem("la2:fxHint", "1"); } catch (e) { /* 무시 */ }
    }
    return el;
  }
  /** 액자 설정 패널에 넣는 줄 */
  function settingsHTML() {
    return `<div class="f"><span>터치 효과 (마우스·터치에 작품이 반응해요)</span><label class="toggle"><input type="checkbox" data-fx-toggle> 켜기</label><div class="ptabs sm" data-fx-mode role="group" aria-label="효과 종류">${MODES.map(([k, n]) => `<button type="button" data-v="${k}">${n}</button>`).join("")}</div><small>‘섞어서’는 만질 때마다 입자·물결·렌즈 같은 효과가 번갈아 나와요. 끄면 작품이 그대로 보여요.</small></div>`;
  }

  global.LAFX = { attach, mountControl, settingsHTML, setEnabled, setMode, enabled: () => prefs.on, mode: () => prefs.mode, modes: MODES, syncUI, toggle: () => setEnabled(!prefs.on) };
})(window);
