/* 렛츠아트 · 터치 효과 (LAFX)
 * 작품 이미지를 마우스·터치로 건드리면 입자로 흩어지거나, 물결치고, 렌즈처럼 휘고, 물감처럼 번지는 실험적 효과.
 *
 * 설계 메모
 *  - 이미지 출처(R2·미술관 CDN)가 CORS 를 열어 주지 않아 픽셀을 읽는 WebGL 은 쓸 수 없다.
 *    그래서 캔버스에 drawImage 로 "그리기만" 한다 (읽지 않으면 CORS 와 무관) — 타일 조각·배율·회전·클립·축소/확대로 모든 효과를 만든다.
 *  - 원본 <img> 위에 같은 위치·크기·변형으로 캔버스를 겹친다. 효과가 끝나면 캔버스를 비워 숨겨 원본이 그대로 보인다.
 *    원본이 아래에 그대로 있으므로 "바뀐 조각"만 그린다 (그림 전체를 매 프레임 다시 그리지 않는다).
 *
 * 부하를 줄이는 장치 (브라우저가 버거워하지 않게)
 *  1. 포인터 이벤트는 쌓아 두었다가 프레임마다 한 번만 처리한다 (1000Hz 마우스여도 레이아웃 읽기는 프레임당 1회).
 *  2. 무거운 측정(getComputedStyle·크기)은 0.5초마다, 프레임마다는 변형 문자열만 옮긴다.
 *  3. 캔버스 해상도는 기기 화면의 1.5배까지만, 전체 200만 픽셀 이하 (손전등·글리치는 더 낮게).
 *  4. 움직임이 있을 때만 rAF 를 돌리고, 손을 멈춘 정지 상태(렌즈·모자이크·손전등)는 마지막 그림을 둔 채 rAF 를 멈춘다.
 *  5. 실제 프레임 시간을 재서 느리면 스스로 품질(해상도·조각 크기·프레임 수)을 두 단계까지 낮춘다.
 *  6. 보이지 않는 슬라이드·떼어진 이미지에서는 즉시 멈춘다.
 *  - 설정(켬/끔 · 종류)은 localStorage "la2:fx" 에 저장하고, 모든 화면이 같이 쓴다.
 */
(function (global) {
  "use strict";
  const KEY = "la2:fx";
  const MODES = [["mix", "믹스"], ["particles", "입자"], ["ripple", "물결"], ["lens", "렌즈"], ["smudge", "번짐"], ["mosaic", "모자이크"], ["glitch", "글리치"], ["light", "손전등"]];
  const NAMES = {}; MODES.forEach(([k, n]) => (NAMES[k] = n));
  const EFFECTS = MODES.map((m) => m[0]).filter((k) => k !== "mix");
  const SKIP = "a,button,input,select,textarea,label,summary,[role=slider],[data-nofx],.drawer,.sheet,.fx-ctl";
  // 품질 단계: k=해상도 배율, q=조각 크기 배율, fps=프레임 상한(0=제한 없음)
  const LV = [{ k: 1, q: 1, fps: 0 }, { k: 0.75, q: 1.4, fps: 40 }, { k: 0.55, q: 2, fps: 30 }];
  const PIX_MAX = 2.0e6;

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
  /** 효과 고르기 막대용: '없음'은 끄기, 나머지는 켜면서 그 종류로 */
  function pick(m) { if (m === "off") { setEnabled(false); return; } if (NAMES[m]) { prefs.mode = m; prefs.on = true; persist(); emit(); } }

  // ------------------------------------------------------------ 스타일 (이 파일만 넣어도 동작하게)
  const css = document.createElement("style");
  css.textContent = `
.fx-wrap{position:absolute;left:0;top:0;pointer-events:none;visibility:hidden;transform-origin:0 0}
.fx-wrap.on{visibility:visible}
.fx-wrap canvas{position:absolute;left:0;top:0;width:100%;height:100%;display:block}
.fx-wrap i{position:absolute;width:0;height:0}
.fx-ctl{position:absolute;z-index:4;top:14px;right:var(--gutter,16px);display:flex;align-items:center;gap:10px;padding:6px 12px;border-radius:999px;background:rgba(10,12,14,.72);color:#fff;font-size:13px;font-weight:600}
.fx-ctl .toggle{color:#fff;font-size:13px;gap:8px}
.fx-ctl .toggle input{width:34px;height:20px;background:rgba(255,255,255,.28)}
.fx-ctl .toggle input::after{width:14px;height:14px}
.fx-ctl .toggle input:checked{background:var(--teal,#7fc1be)}
.fx-ctl .toggle input:checked::after{transform:translateX(14px)}
.fx-ctl select{appearance:none;-webkit-appearance:none;border:0;border-radius:999px;background:rgba(255,255,255,.16);color:#fff;font:inherit;font-size:12.5px;padding:4px 24px 4px 10px;cursor:pointer;background-image:linear-gradient(45deg,transparent 50%,#fff 50%),linear-gradient(135deg,#fff 50%,transparent 50%);background-position:calc(100% - 13px) 55%,calc(100% - 9px) 55%;background-size:4px 4px;background-repeat:no-repeat}
.fx-ctl select option{color:#111}
.fx-ctl[data-off] select{display:none}
.fxbar{position:absolute;z-index:7;left:50%;bottom:10px;transform:translateX(-50%);display:flex;align-items:center;gap:4px;padding:5px;border-radius:999px;background:rgba(12,14,16,.82);box-shadow:0 8px 30px rgba(0,0,0,.4);max-width:calc(100% - 24px);overflow-x:auto;scrollbar-width:none}
.fxbar[hidden]{display:none}.fxbar::-webkit-scrollbar{display:none}
.fxbar button{flex:none;border:0;border-radius:999px;background:transparent;color:rgba(255,255,255,.78);font:inherit;font-size:13.5px;font-weight:600;padding:8px 14px;cursor:pointer;white-space:nowrap}
.fxbar button:hover{background:rgba(255,255,255,.12);color:#fff}
.fxbar button[aria-pressed=true]{background:#fff;color:#111}
.fxbar button:focus-visible{outline:2px solid var(--teal,#7fc1be);outline-offset:1px}
.fx-drag,.fx-drag *{-webkit-user-select:none;user-select:none}
.fx-tag{position:absolute;z-index:6;left:50%;top:18%;transform:translateX(-50%);padding:8px 16px;border-radius:999px;background:rgba(10,12,14,.7);color:#fff;font-size:14px;font-weight:700;letter-spacing:-.01em;pointer-events:none;opacity:0;transition:opacity .35s}
.fx-tag.on{opacity:1}
.fx-hint{position:absolute;z-index:4;top:56px;right:var(--gutter,16px);padding:6px 12px;border-radius:999px;background:rgba(255,255,255,.92);color:#16181a;font-size:12.5px;font-weight:700;pointer-events:none;animation:fxhint 7s ease forwards}
@keyframes fxhint{0%{opacity:0;transform:translateY(-4px)}8%{opacity:1;transform:none}85%{opacity:1}100%{opacity:0}}
@media (max-width:640px){.fx-ctl{top:10px;gap:8px;padding:5px 10px}}
`;
  document.head.appendChild(css);

  // ------------------------------------------------------------ 수학 보조
  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  const sstep = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
  const rnd = (a, b) => a + Math.random() * (b - a);

  /** object-fit / object-position 을 반영해 그림이 실제로 그려지는 영역(박스 기준 css px) */
  function contentBox(img, W, H, cs) {
    const nw = img.naturalWidth, nh = img.naturalHeight;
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
    constructor(img, opts) {
      this.img = img; this.alive = opts.alive;
      const wrap = this.wrap = document.createElement("div"); wrap.className = "fx-wrap";
      wrap.innerHTML = '<canvas></canvas><i data-m="0"></i><i data-m="x"></i><i data-m="y"></i>';
      img.insertAdjacentElement("afterend", wrap);
      this.cv = wrap.firstChild; this.ctx = this.cv.getContext("2d", { alpha: true });
      this.mk = [wrap.querySelector('[data-m="0"]'), wrap.querySelector('[data-m="x"]'), wrap.querySelector('[data-m="y"]')];
      this.cur = null; this.raf = 0; this.last = 0; this.idle = 0; this.key = ""; this.W = 0; this.H = 0; this.k = 1;
      this.lvl = 0; this.emaW = 0; this.emaD = 16.7; this.nf = 0; this.mt = 0; this.lastTr = null; this.trMoved = 0; this.trCss = ""; this.inlineTr = false;
      this.q = []; this.mm = null;
      this.p = { x: 0, y: 0, px: 0, py: 0, vx: 0, vy: 0, inside: false, down: false, t: 0, downT: 0 };
      this.S = {}; // 효과별 상태
    }
    /** 무거운 측정: 크기·스타일·해상도 (시작할 때와 0.5초마다) */
    measure() {
      const img = this.img, wrap = this.wrap, s = wrap.style, cs = getComputedStyle(img);
      const W = img.offsetWidth, H = img.offsetHeight;
      this.mt = performance.now();
      s.left = img.offsetLeft + "px"; s.top = img.offsetTop + "px"; s.width = W + "px"; s.height = H + "px";
      this.trCss = cs.transform === "none" ? "" : cs.transform;
      s.transformOrigin = cs.transformOrigin;
      const mask = cs.webkitMaskImage || cs.maskImage;
      s.webkitMaskImage = s.maskImage = mask && mask !== "none" ? mask : "";
      s.borderRadius = cs.borderRadius;
      this.mk[1].style.left = W + "px"; this.mk[2].style.top = H + "px";
      let sc = 1; const m = cs.transform.match(/matrix\(([^)]+)\)/);
      if (m) { const a = m[1].split(",").map(Number); sc = Math.hypot(a[0], a[1]) || 1; }
      const f = FX[this.cur], ks = (f && f.kScale) || 1, lv = LV[this.lvl];
      let k = clamp(Math.min(1.5, global.devicePixelRatio || 1) * Math.min(sc, 1.4) * lv.k * ks, 0.4, 1.8);
      if (W * H * k * k > PIX_MAX) k = Math.sqrt(PIX_MAX / Math.max(1, W * H));
      if (W !== this.W || H !== this.H || Math.abs(k - this.k) / this.k > 0.12) {
        this.W = W; this.H = H; this.k = k;
        this.cv.width = Math.max(1, Math.round(W * k)); this.cv.height = Math.max(1, Math.round(H * k));
      }
      if (img.naturalWidth && W > 8 && H > 8) {
        this.box = contentBox(img, W, H, cs);
        this.kx = img.naturalWidth / this.box.w; this.ky = img.naturalHeight / this.box.h;
      }
      this.lastTr = null; // 아래 follow 가 변형을 다시 옮기게
    }
    /** 프레임마다: 변형 문자열만 옮긴다 (시네마틱 카메라는 inline transform 으로 움직인다) */
    follow(now) {
      if (now - this.mt > 500) this.measure();
      const tr = this.img.style.transform || this.trCss;
      if (tr !== this.lastTr) { this.wrap.style.transform = tr; if (this.lastTr !== null) this.trMoved = now; this.lastTr = tr; }
    }
    ready() { const i = this.img; return i.complete && i.naturalWidth > 0 && this.W > 8 && this.H > 8 && !!this.box; }
    /** 화면 좌표 → 캔버스 좌표 (회전·확대된 부모 안에서도 맞도록 모서리 표식 3개로 역산) — 프레임당 한 번만 읽는다 */
    prepMap() {
      const a = this.mk[0].getBoundingClientRect(), b = this.mk[1].getBoundingClientRect(), c = this.mk[2].getBoundingClientRect();
      const ux = b.left - a.left, uy = b.top - a.top, vx = c.left - a.left, vy = c.top - a.top, det = ux * vy - uy * vx;
      this.mm = det ? { ax: a.left, ay: a.top, ux, uy, vx, vy, det } : null;
    }
    local(cx, cy) {
      const m = this.mm; if (!m) return null;
      const dx = cx - m.ax, dy = cy - m.ay;
      return { x: ((dx * m.vy - dy * m.vx) / m.det) * this.W, y: ((m.ux * dy - m.uy * dx) / m.det) * this.H };
    }
    /** 입력은 쌓아 두기만 한다 (실제 처리는 프레임에서) */
    pointer(kind, e, mode) {
      if (!this.raf || this.cur !== mode) {
        this.cur = mode; this.measure(); if (!this.ready()) return false;
        this.start(mode);
      }
      const q = this.q, last = q[q.length - 1];
      if (kind === "move" && last && last.kind === "move") { last.cx = e.clientX; last.cy = e.clientY; last.t = performance.now(); }
      else q.push({ kind, cx: e.clientX, cy: e.clientY, pt: e.pointerType, t: performance.now() });
      if (q.length > 40) q.splice(0, q.length - 40);
      this.idle = 0;
      return true;
    }
    flush() {
      this.prepMap();
      const f = FX[this.cur], p = this.p, list = this.q; this.q = [];
      for (const ev of list) {
        const q = this.local(ev.cx, ev.cy); if (!q) continue;
        const kind = ev.kind, dt = Math.max(0.008, (ev.t - p.t) / 1000);
        p.px = p.x; p.py = p.y; p.x = q.x; p.y = q.y;
        if (kind === "move" && p.t && p.inside) { p.vx = (p.x - p.px) / dt; p.vy = (p.y - p.py) / dt; }
        else { p.vx = 0; p.vy = 0; if (kind !== "up") { p.px = p.x; p.py = p.y; } }
        p.t = ev.t;
        p.inside = !(kind === "leave" || ((kind === "up" || kind === "cancel") && ev.pt && ev.pt !== "mouse")); // 손가락을 떼면 더는 '위에 있는' 것이 아니다
        if (kind === "down") { p.down = true; p.downT = ev.t; } else if (kind === "up" || kind === "cancel") p.down = false;
        if (kind === "leave") { p.inside = false; p.down = false; }
        if (f && f[kind]) f[kind](this, ev);
      }
    }
    start(mode) {
      this.cur = mode; this.wrap.classList.add("on"); this.idle = 0;
      const key = (this.img.currentSrc || this.img.src) + "|" + this.W + "x" + this.H + "|" + this.cur + "|" + this.lvl;
      if (key !== this.key) { this.key = key; this.S = {}; const f = FX[this.cur]; if (f && f.init) f.init(this); }
      if (!this.raf) { this.last = performance.now(); this.raf = requestAnimationFrame((t) => this.frame(t)); }
    }
    stop(keep) {
      cancelAnimationFrame(this.raf); this.raf = 0;
      if (keep) return;
      this.wrap.classList.remove("on"); this.q = [];
      this.ctx.setTransform(1, 0, 0, 1, 0, 0); this.ctx.clearRect(0, 0, this.cv.width, this.cv.height);
    }
    destroy() { this.stop(); this.wrap.remove(); engines.delete(this.img); }
    frame(now) {
      this.raf = 0;
      if (!prefs.on || !this.wrap.isConnected) { this.stop(); return; }
      if (!this.img.isConnected) { this.destroy(); return; }               // 슬라이드가 바뀌어 떼어진 그림
      if (this.alive && !this.alive(this.img)) { this.stop(); return; }    // 보이지 않는 슬라이드
      const lv = LV[this.lvl], minDt = lv.fps ? 1000 / lv.fps : 0;
      if (minDt && now - this.last < minDt - 2) { this.raf = requestAnimationFrame((t) => this.frame(t)); return; }
      const t0 = performance.now(), dtReal = Math.min(100, now - this.last), dt = Math.min(0.05, dtReal / 1000); this.last = now;
      this.follow(now);
      if (!this.ready()) { this.stop(); return; }
      if (this.q.length) this.flush();
      const ctx = this.ctx, k = this.k, f = FX[this.cur];
      ctx.setTransform(k, 0, 0, k, 0, 0); ctx.clearRect(0, 0, this.W, this.H);
      ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "medium"; ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
      if (f.step) f.step(this, dt, now);
      f.draw(this, ctx, dt, now);
      ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
      const p = this.p;
      // 마우스를 가만히 둔 채 카메라가 움직이는 중이면(시네마틱) 효과를 서서히 거둔다 — 그림과 어긋나 보이지 않게
      if (p.inside && !p.down && now - p.t > 1400 && now - this.trMoved < 600) p.inside = false;
      if (f.energy(this) > 0) this.idle = Math.min(this.idle, 0.2); else this.idle += dt;
      if (this.idle > 0.45 && !p.down) { this.stop(); return; }
      // 정지 상태(렌즈·모자이크·손전등을 띄운 채 손이 멈춤): 마지막 그림을 둔 채 rAF 를 멈춘다
      if (f.steady && !p.down && now - p.t > 350 && now - this.trMoved > 600 && !this.q.length && f.steady(this)) { this.stop(true); return; }
      // 실제 프레임 시간을 재서 버거우면 품질을 낮춘다
      this.emaW = this.emaW * 0.9 + (performance.now() - t0) * 0.1; this.emaD = this.emaD * 0.9 + dtReal * 0.1; this.nf++;
      if (this.nf % 24 === 0 && this.lvl < LV.length - 1 && (this.emaW > 9 || this.emaD > (minDt || 16.7) * 1.7)) {
        this.lvl++; this.emaW = 0; this.emaD = 16.7; this.measure(); this.start(this.cur); this.cv.width = this.cv.width; return;
      }
      this.raf = requestAnimationFrame((t) => this.frame(t));
    }
    /** 그림 좌표(content 기준 css px)의 조각을 (dx,dy,dw,dh)(박스 좌표)에 — 원본 범위를 벗어나면 안쪽으로 당긴다 */
    tile(ctx, scx, scy, ssz, dx, dy, dw, dh) {
      const half = ssz / 2, b = this.box;
      scx = scx < half ? half : scx > b.w - half ? b.w - half : scx; scy = scy < half ? half : scy > b.h - half ? b.h - half : scy;
      ctx.drawImage(this.img, (scx - half) * this.kx, (scy - half) * this.ky, ssz * this.kx, ssz * this.ky, dx, dy, dw, dh);
    }
    /** 색 채널(R·B) 복사본 — 글리치의 색 갈라짐용. 그리기 합성만 쓰므로 픽셀 읽기가 없다 */
    channels() {
      if (this.S.ch) return this.S.ch;
      const b = this.box, sc = Math.min(1, 760 / b.w), cw = Math.max(2, Math.round(b.w * sc)), chh = Math.max(2, Math.round(b.h * sc));
      this.S.ch = ["#ff0000", "#0000ff"].map((col) => {
        const c = document.createElement("canvas"); c.width = cw; c.height = chh;
        const g = c.getContext("2d"); g.drawImage(this.img, 0, 0, cw, chh);
        g.globalCompositeOperation = "multiply"; g.fillStyle = col; g.fillRect(0, 0, cw, chh);
        return c;
      });
      return this.S.ch;
    }
  }

  // ------------------------------------------------------------ 효과들 (원본이 아래에 있으므로 바뀐 조각만 그린다)
  const FX = {};

  // 입자: 그림이 조각조각 흩어지고, 누르고 있으면 빨려 들고, 놓으면 폭발, 곧 제자리로 돌아온다
  FX.particles = {
    init(e) {
      const b = e.box, c = clamp(Math.round(Math.sqrt(b.w * b.h / 7500) * LV[e.lvl].q), 9, 22), cols = Math.ceil(b.w / c), rows = Math.ceil(b.h / c), n = cols * rows;
      Object.assign(e.S, { c, cols, rows, n, ox: new Float32Array(n), oy: new Float32Array(n), vx: new Float32Array(n), vy: new Float32Array(n), rot: new Float32Array(n), rv: new Float32Array(n), act: new Int32Array(n), na: 0 });
    },
    down() {}, move() {},
    up(e) { const p = e.p, held = Math.min(1.6, (performance.now() - p.downT) / 1000); burst(e, p.x, p.y, 380 + held * 380, 560 + held * 700); },
    step(e, dt) {
      const S = e.S, p = e.p, b = e.box, c = S.c, R = 120, cols = S.cols, n = S.n;
      const sp = Math.hypot(p.vx, p.vy), spring = 7.5 * dt, damp = Math.exp(-2.6 * dt), rvd = Math.exp(-3 * dt), rd = Math.exp(-1.2 * dt);
      const act = p.inside || p.down;
      // 포인터 영향권 안의 조각만 힘을 받는다 (바깥은 이미 제자리거나 스프링으로만 움직임)
      let na = 0;
      for (let t = 0; t < n; t++) {
        let ox = S.ox[t], oy = S.oy[t], vx = S.vx[t], vy = S.vy[t];
        const moving = ox !== 0 || oy !== 0 || vx !== 0 || vy !== 0;
        if (act) {
          const hx = b.x + ((t % cols) + 0.5) * c, hy = b.y + (((t / cols) | 0) + 0.5) * c;
          const dx = hx + ox - p.x, dy = hy + oy - p.y;
          if (p.down) { const RR = 320, d2 = dx * dx + dy * dy; if (d2 < RR * RR && d2 > 1) { const d = Math.sqrt(d2), f = (1 - d / RR) * 1500 * dt; vx += (-dx / d) * f + (-dy / d) * f * 0.35; vy += (-dy / d) * f + (dx / d) * f * 0.35; } }
          else if (dx < R && dx > -R && dy < R && dy > -R) { const d2 = dx * dx + dy * dy; if (d2 < R * R && d2 > 0.5) { const d = Math.sqrt(d2), u = 1 - d / R, f = u * u * (700 + sp * 0.9) * dt; vx += (dx / d) * f + p.vx * u * 0.04; vy += (dy / d) * f + p.vy * u * 0.04; } }
        } else if (!moving) continue;
        vx -= ox * spring; vy -= oy * spring; vx *= damp; vy *= damp;
        ox += vx * dt; oy += vy * dt;
        if (Math.abs(ox) + Math.abs(oy) < 0.35 && Math.abs(vx) + Math.abs(vy) < 6) { ox = oy = vx = vy = 0; S.rot[t] = 0; S.rv[t] = 0; }
        else { S.rv[t] = (S.rv[t] + (Math.abs(vx) + Math.abs(vy)) * 0.0004 * (t & 1 ? 1 : -1)) * rvd; S.rot[t] = (S.rot[t] + S.rv[t] * 6 * dt) * rd; S.act[na++] = t; }
        S.ox[t] = ox; S.oy[t] = oy; S.vx[t] = vx; S.vy[t] = vy;
      }
      S.na = na;
    },
    draw(e, ctx) {
      const S = e.S, b = e.box, c = S.c, k = e.k, na = S.na; if (!na) return;
      // 빠져나간 자리: 어두운 빈칸 (한 번의 path 채우기)
      // 네모 대신 둥글고 옅게 — 각진 구멍이 아니라 그림이 살짝 비워진 듯 부드럽게 보이도록
      ctx.fillStyle = "rgba(9,10,13,.46)"; ctx.beginPath();
      for (let n = 0; n < na; n++) { const t = S.act[n], gx = b.x + ((t % S.cols) + 0.5) * c, gy = b.y + (((t / S.cols) | 0) + 0.5) * c; ctx.moveTo(gx + c * 0.72, gy); ctx.arc(gx, gy, c * 0.72, 0, 6.2832); }
      ctx.fill();
      for (let n = 0; n < na; n++) {
        const t = S.act[n], i = t % S.cols, j = (t / S.cols) | 0, ox = S.ox[t], oy = S.oy[t], r = S.rot[t];
        const m = Math.abs(ox) + Math.abs(oy), sz = c * (1 - 0.5 * Math.min(1, m / 110)), px = b.x + (i + 0.5) * c + ox, py = b.y + (j + 0.5) * c + oy;
        ctx.globalAlpha = 1 - 0.25 * Math.min(1, m / 300);
        const sx = i * c * e.kx, sy = j * c * e.ky, sw = c * e.kx, sh = c * e.ky;
        if (r > 0.05 || r < -0.05) { const cs = Math.cos(r) * k, sn = Math.sin(r) * k; ctx.setTransform(cs, sn, -sn, cs, k * px, k * py); ctx.drawImage(e.img, sx, sy, sw, sh, -sz / 2, -sz / 2, sz, sz); ctx.setTransform(k, 0, 0, k, 0, 0); }
        else ctx.drawImage(e.img, sx, sy, sw, sh, px - sz / 2, py - sz / 2, sz, sz);
      }
      ctx.globalAlpha = 1;
    },
    energy(e) { return e.S.na || e.p.down ? 1 : 0; },
  };
  function burst(e, x, y, R, power) {
    const S = e.S, b = e.box, c = S.c; if (!S.n) return;
    for (let j = 0; j < S.rows; j++) for (let i = 0; i < S.cols; i++) {
      const t = j * S.cols + i, dx = b.x + (i + 0.5) * c + S.ox[t] - x, dy = b.y + (j + 0.5) * c + S.oy[t] - y;
      if (dx > R || dx < -R || dy > R || dy < -R) continue;
      const d = Math.hypot(dx, dy); if (d > R) continue;
      const u = 1 - d / R, a = d > 0.5 ? Math.atan2(dy, dx) : rnd(0, 6.28), f = power * u * rnd(0.55, 1.15);
      S.vx[t] += Math.cos(a + 0.35) * f; S.vy[t] += Math.sin(a + 0.35) * f - 90 * u; S.rv[t] += rnd(-2.2, 2.2);
    }
  }

  // 물결: 누르면 파문이 퍼지고, 움직이면 잔물결이 따라온다
  FX.ripple = {
    init(e) { e.S.rings = []; e.S.lastRing = { x: -999, y: -999 }; },
    down(e) { const p = e.p, r = e.S.rings; r.push({ x: p.x, y: p.y, age: 0, amp: 24, spd: 340 }, { x: p.x, y: p.y, age: -0.16, amp: 14, spd: 300 }, { x: p.x, y: p.y, age: -0.34, amp: 8, spd: 270 }); },
    move(e) { const p = e.p, S = e.S; if (Math.hypot(p.x - S.lastRing.x, p.y - S.lastRing.y) > 46) { S.lastRing = { x: p.x, y: p.y }; if (S.rings.length < 9) S.rings.push({ x: p.x, y: p.y, age: 0, amp: 7 + Math.min(8, Math.hypot(p.vx, p.vy) / 200), spd: 230 }); } },
    up() {},
    step(e, dt) { const S = e.S; S.rings.forEach((r) => (r.age += dt)); S.rings = S.rings.filter((r) => r.age < 2.8); },
    draw(e, ctx) {
      const S = e.S, b = e.box, c = Math.round(6 * LV[e.lvl].q), cols = Math.ceil(b.w / c), rows = Math.ceil(b.h / c), band = 62;
      if (!S.dx || S.dx.length !== cols * rows) { S.dx = new Float32Array(cols * rows); S.dy = new Float32Array(cols * rows); S.on = new Uint8Array(cols * rows); }
      else { S.dx.fill(0); S.dy.fill(0); S.on.fill(0); }
      const dx = S.dx, dy = S.dy, on = S.on;
      S.rings.forEach((r) => {
        if (r.age < 0) return;
        const R = r.age * r.spd, a = r.amp * Math.exp(-r.age * 1.2), reach = R + band * 2.2;
        const i0 = Math.max(0, Math.floor((r.x - b.x - reach) / c)), i1 = Math.min(cols - 1, Math.ceil((r.x - b.x + reach) / c));
        const j0 = Math.max(0, Math.floor((r.y - b.y - reach) / c)), j1 = Math.min(rows - 1, Math.ceil((r.y - b.y + reach) / c));
        const inner = R - band * 2.2;
        for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
          const ddx = b.x + (i + 0.5) * c - r.x, ddy = b.y + (j + 0.5) * c - r.y;
          if (inner > 0 && Math.abs(ddx) < inner * 0.7 && Math.abs(ddy) < inner * 0.7) continue; // 안쪽 빈 영역은 건너뜀
          const d = Math.sqrt(ddx * ddx + ddy * ddy), q = d - R;
          if (q > band * 2.2 || q < -band * 2.2 || d < 0.5) continue;
          const w = a * Math.exp(-(q / band) * (q / band)) * Math.sin(q / 9), t = j * cols + i;
          dx[t] += (ddx / d) * w; dy[t] += (ddy / d) * w; on[t] = 1;
        }
      });
      for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
        const t = j * cols + i; if (!on[t]) continue;
        const ax = dx[t], ay = dy[t]; if (ax * ax + ay * ay < 0.1) continue;
        e.tile(ctx, i * c + c / 2 + ax, j * c + c / 2 + ay, c, b.x + i * c - 0.3, b.y + j * c - 0.3, c + 0.6, c + 0.6);
      }
    },
    energy(e) { return e.S.rings.length; },
  };

  // 렌즈: 손끝을 따라다니는 유리 구슬. 누르면 소용돌이, 움직임에 따라 일렁인다
  FX.lens = {
    init(e) { e.S.L = 0; e.S.sx = e.p.x; e.S.sy = e.p.y; e.S.twist = 0; e.S.pulse = 0; },
    down(e) { e.S.pulse = 1; }, up() {}, move() {},
    step(e, dt, now) {
      const S = e.S, p = e.p, want = p.inside || p.down ? 1 : 0;
      S.L += (want - S.L) * Math.min(1, dt * (want ? 9 : 4));
      S.sx += (p.x - S.sx) * Math.min(1, dt * 14); S.sy += (p.y - S.sy) * Math.min(1, dt * 14);
      S.pulse *= Math.exp(-dt * 2.4);
      S.twist += ((p.down ? 3.2 : 1.1) - S.twist) * Math.min(1, dt * 5);
      if (S.L < 0.004) S.L = 0;
      S.breath = Math.sin(now / 380);
    },
    draw(e, ctx) {
      const S = e.S, b = e.box, L = S.L; if (!L) return;
      const R = (118 + 70 * S.pulse + 22 * S.breath) * (0.55 + 0.45 * L), c = 4 * LV[e.lvl].q;
      const x0 = Math.max(b.x, S.sx - R), x1 = Math.min(b.x + b.w, S.sx + R), y0 = Math.max(b.y, S.sy - R), y1 = Math.min(b.y + b.h, S.sy + R);
      const i0 = Math.floor((x0 - b.x) / c), i1 = Math.ceil((x1 - b.x) / c), j0 = Math.floor((y0 - b.y) / c), j1 = Math.ceil((y1 - b.y) / c), R2 = R * R;
      for (let j = j0; j < j1; j++) for (let i = i0; i < i1; i++) {
        const hx = b.x + (i + 0.5) * c, hy = b.y + (j + 0.5) * c, ddx = hx - S.sx, ddy = hy - S.sy, d2 = ddx * ddx + ddy * ddy;
        if (d2 >= R2) continue;
        const d = Math.sqrt(d2), u = 1 - d / R, s = u * u * (3 - 2 * u), mag = 1 + (0.95 + 0.6 * S.pulse) * L * s, th = S.twist * L * u * u * 1.4;
        const cs = Math.cos(th), sn = Math.sin(th), vx = ddx / mag, vy = ddy / mag;
        e.tile(ctx, S.sx - b.x + vx * cs - vy * sn, S.sy - b.y + vx * sn + vy * cs, c / mag * 1.05, b.x + i * c - 0.25, b.y + j * c - 0.25, c + 0.5, c + 0.5);
      }
      const g = ctx.createRadialGradient(S.sx, S.sy, R * 0.82, S.sx, S.sy, R);
      g.addColorStop(0, "rgba(255,255,255,0)"); g.addColorStop(0.78, `rgba(255,255,255,${0.16 * L})`); g.addColorStop(1, `rgba(255,255,255,${0.04 * L})`);
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(S.sx, S.sy, R, 0, 6.2832); ctx.fill();
      ctx.lineWidth = 1.3; ctx.strokeStyle = `rgba(255,255,255,${0.38 * L})`; ctx.stroke();
    },
    energy(e) { return e.S.L > 0 || e.p.inside ? 1 : 0; },
    steady(e) { return e.S.L > 0.97 && e.S.pulse < 0.03 && Math.abs(e.S.sx - e.p.x) < 0.5 && Math.abs(e.S.sy - e.p.y) < 0.5; },
  };

  // 번짐: 손가락으로 마른 물감을 끌듯 그림이 밀리고, 천천히 다시 굳어 제자리로 돌아온다
  FX.smudge = {
    init(e) {
      const b = e.box, c = clamp(Math.round(Math.sqrt(b.w * b.h / 15000) * LV[e.lvl].q), 7, 14), cols = Math.ceil(b.w / c), rows = Math.ceil(b.h / c);
      Object.assign(e.S, { c, cols, rows, dx: new Float32Array(cols * rows), dy: new Float32Array(cols * rows), live: 0 });
    },
    down() {}, up() {},
    move(e) {
      const S = e.S, p = e.p, b = e.box, c = S.c;
      const mx = p.x - p.px, my = p.y - p.py, len = Math.hypot(mx, my); if (len < 0.5) return;
      const steps = Math.max(1, Math.ceil(len / 10)), R = p.down ? 110 : 78, pull = p.down ? 1.1 : 0.7;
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
      S.live = 1;
    },
    step(e, dt) {
      const S = e.S; if (!S.live) return;
      const relax = Math.exp(-dt / 1.4), n = S.cols * S.rows; let live = 0;
      for (let t = 0; t < n; t++) {
        let a = S.dx[t], d = S.dy[t]; if (!a && !d) continue;
        a *= relax; d *= relax;
        if (Math.abs(a) + Math.abs(d) < 0.4) { a = d = 0; } else live++;
        S.dx[t] = a; S.dy[t] = d;
      }
      S.live = live;
    },
    draw(e, ctx) {
      const S = e.S, b = e.box, c = S.c; if (!S.live) return;
      for (let j = 0; j < S.rows; j++) for (let i = 0; i < S.cols; i++) {
        const t = j * S.cols + i, a = S.dx[t], d = S.dy[t]; if (!a && !d) continue;
        e.tile(ctx, i * c + c / 2 - a, j * c + c / 2 - d, c, b.x + i * c - 0.3, b.y + j * c - 0.3, c + 0.6, c + 0.6);
      }
    },
    energy(e) { return e.S.live ? 1 : 0; },
  };

  // 모자이크 돋보기: 손끝 둘레가 굵은 픽셀 블록으로 바뀌고, 누르면 더 크게 부풀었다 돌아온다
  FX.mosaic = {
    init(e) { e.S.R = 0; e.S.sx = e.p.x; e.S.sy = e.p.y; e.S.pulse = 0; const t = document.createElement("canvas"); t.width = t.height = 96; e.S.tmp = t; },
    down(e) { e.S.pulse = 1; }, up() {}, move() {},
    step(e, dt) {
      const S = e.S, p = e.p, want = p.inside || p.down ? 1 : 0;
      S.R += (want - S.R) * Math.min(1, dt * (want ? 8 : 4)); S.pulse *= Math.exp(-dt * 2.2);
      S.sx += (p.x - S.sx) * Math.min(1, dt * 16); S.sy += (p.y - S.sy) * Math.min(1, dt * 16);
      if (S.R < 0.004) S.R = 0;
    },
    draw(e, ctx) {
      const S = e.S, b = e.box; if (!S.R) return;
      const Rfull = (150 + 130 * S.pulse) * S.R, g = S.tmp.getContext("2d");
      [[Rfull, 6], [Rfull * 0.58, 14]].forEach(([R, blk]) => {
        const x0 = Math.max(b.x, S.sx - R), y0 = Math.max(b.y, S.sy - R), x1 = Math.min(b.x + b.w, S.sx + R), y1 = Math.min(b.y + b.h, S.sy + R);
        if (x1 <= x0 || y1 <= y0) return;
        // 블록 격자에 맞춰 영역을 잡고, 작게 줄였다가 부드럽게 보간하며 키운다 → 거친 네모 대신 부드러운 모자이크
        const gx0 = Math.floor(x0 / blk) * blk, gy0 = Math.floor(y0 / blk) * blk, gw = Math.ceil((x1 - gx0) / blk) * blk, gh = Math.ceil((y1 - gy0) / blk) * blk;
        const tw = Math.min(96, Math.max(1, gw / blk)), th = Math.min(96, Math.max(1, gh / blk));
        g.clearRect(0, 0, 96, 96); g.imageSmoothingQuality = "low";
        g.drawImage(e.img, (gx0 - b.x) * e.kx, (gy0 - b.y) * e.ky, gw * e.kx, gh * e.ky, 0, 0, tw, th);
        ctx.save(); ctx.beginPath(); ctx.arc(S.sx, S.sy, R, 0, 6.2832); ctx.clip(); ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "medium";
        ctx.drawImage(S.tmp, 0, 0, tw, th, gx0, gy0, tw * blk, th * blk); ctx.restore();
      });
      ctx.lineWidth = 1.3; ctx.strokeStyle = `rgba(255,255,255,${0.5 * S.R})`; ctx.beginPath(); ctx.arc(S.sx, S.sy, Rfull, 0, 6.2832); ctx.stroke();
    },
    energy(e) { return e.S.R > 0 || e.p.inside ? 1 : 0; },
    steady(e) { return e.S.R > 0.97 && e.S.pulse < 0.03 && Math.abs(e.S.sx - e.p.x) < 0.5 && Math.abs(e.S.sy - e.p.y) < 0.5; },
  };

  // 글리치: 빠르게 쓸거나 누르면 화면이 찢어지고 색이 갈라진다 (찢어진 띠만 그린다)
  FX.glitch = {
    kScale: 0.8,
    init(e) { e.S.g = 0; e.S.bands = null; e.S.bt = 0; },
    down(e) { e.S.g = 1; }, up() {},
    move(e) { e.S.g = Math.max(e.S.g, Math.min(1, Math.hypot(e.p.vx, e.p.vy) / 1400)); },
    step(e, dt, now) {
      const S = e.S; S.g *= Math.exp(-dt * 3.4); if (e.p.down) S.g = Math.max(S.g, 0.5); if (S.g < 0.02) S.g = 0;
      if (S.g && now - S.bt > 80) {
        S.bt = now; const b = e.box, out = []; let y = 0;
        while (y < b.h) { const h = rnd(10, 70), hit = Math.random() < 0.3; if (hit) out.push({ y, h: Math.min(h, b.h - y), dx: rnd(-1, 1) * (20 + 110 * S.g) * S.g }); y += h; }
        S.bands = out;
      }
    },
    draw(e, ctx) {
      const S = e.S, b = e.box; if (!S.g || !S.bands) return;
      const ch = e.channels(), split = 2 + 18 * S.g, cw = ch[0].width, chh = ch[0].height;
      S.bands.forEach((band) => {
        const sy = (band.y / b.h) * e.img.naturalHeight, sh = Math.max(1, (band.h / b.h) * e.img.naturalHeight);
        ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
        ctx.drawImage(e.img, 0, sy, e.img.naturalWidth, sh, b.x + band.dx, b.y + band.y, b.w, band.h);       // 밀려난 띠
        ctx.globalCompositeOperation = "lighter"; ctx.globalAlpha = 0.55 * Math.min(1, S.g * 1.6);
        ctx.drawImage(ch[0], 0, (band.y / b.h) * chh, cw, Math.max(1, (band.h / b.h) * chh), b.x + band.dx - split, b.y + band.y, b.w, band.h); // 빨강 번짐
        ctx.drawImage(ch[1], 0, (band.y / b.h) * chh, cw, Math.max(1, (band.h / b.h) * chh), b.x + band.dx + split, b.y + band.y, b.w, band.h); // 파랑 번짐
      });
      ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
    },
    energy(e) { return e.S.g > 0 ? 1 : 0; },
  };

  // 손전등: 어두운 전시실에서 손끝의 불빛이 그림을 비춘다 (빛은 흐리므로 낮은 해상도로 충분)
  FX.light = {
    kScale: 0.5,
    init(e) { e.S.L = 0; e.S.sx = e.p.x; e.S.sy = e.p.y; e.S.pulse = 0; },
    down(e) { e.S.pulse = 1; }, up() {}, move() {},
    step(e, dt, now) {
      const S = e.S, p = e.p, want = p.inside || p.down ? 1 : 0;
      S.L += (want - S.L) * Math.min(1, dt * (want ? 6 : 2.2)); S.pulse *= Math.exp(-dt * 2.6);
      S.sx += (p.x - S.sx) * Math.min(1, dt * 7); S.sy += (p.y - S.sy) * Math.min(1, dt * 7);
      if (S.L < 0.004) S.L = 0;
      S.breath = Math.sin(now / 260);
    },
    draw(e, ctx) {
      const S = e.S, b = e.box, L = S.L; if (!L) return;
      const R = (150 + 210 * S.pulse + 14 * S.breath) * (0.7 + 0.3 * L);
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
    steady(e) { return e.S.L > 0.97 && e.S.pulse < 0.03 && Math.abs(e.S.sx - e.p.x) < 0.5 && Math.abs(e.S.sy - e.p.y) < 0.5; },
  };

  // ------------------------------------------------------------ 연결: 영역(host) 안에서 입력을 받아 지금 보이는 그림에 적용
  const engines = new WeakMap();
  function engineFor(img, opts) { let g = engines.get(img); if (!g) { img.draggable = false; g = new Engine(img, opts); engines.set(img, g); } return g; }

  let mixI = Math.floor(Math.random() * EFFECTS.length); const mixOrder = EFFECTS.slice().sort(() => Math.random() - 0.5);
  /** opts: { getImg: () => 지금 만질 <img>, alive: (img) => 보이는 중인가 } */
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
      const closing = kind === "leave" || kind === "up" || kind === "cancel";
      if (ev.target && ev.target.closest && ev.target.closest(SKIP) && !closing) return;
      if (ev.pointerType === "mouse" && kind === "down" && ev.button !== 0) return;
      const img = getImg(); if (!img) return;
      const eng = engineFor(img, { alive: opts.alive });
      if (closing && !eng.raf && !eng.wrap.classList.contains("on")) return; // 켜진 적 없는 그림에 '떠남'을 알릴 필요 없음
      eng.pointer(kind, ev, closing && eng.cur ? eng.cur : pick(performance.now()));
    }
    const on = (t, k) => host.addEventListener(t, (e) => handle(k, e), { passive: true });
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
    document.querySelectorAll("[data-fx-mode]").forEach((g) => g.querySelectorAll("[data-v]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === (prefs.on ? prefs.mode : "off")))));
    document.querySelectorAll("select[data-fx-select]").forEach((s) => { s.value = prefs.mode; });
    document.querySelectorAll(".fx-ctl").forEach((c) => (prefs.on ? c.removeAttribute("data-off") : c.setAttribute("data-off", "")));
  }
  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches && t.matches("[data-fx-toggle]")) setEnabled(t.checked);
    else if (t.matches && t.matches("select[data-fx-select]")) setMode(t.value);
  });
  document.addEventListener("click", (e) => {
    const m = e.target.closest && e.target.closest("[data-fx-mode] [data-v]"); if (m) { pick(m.dataset.v); return; }
    const c = e.target.closest && e.target.closest("[data-fx-chip]"); if (c && !c.hasAttribute("data-fx-bar")) setEnabled(!prefs.on);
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
    return `<div class="f"><span>터치 효과 (마우스·터치에 작품이 반응해요)</span><label class="toggle"><input type="checkbox" data-fx-toggle> 켜기</label><div class="ptabs sm" data-fx-mode role="group" aria-label="효과 종류">${[["off", "없음"]].concat(MODES).map(([k, n]) => `<button type="button" data-v="${k}">${n}</button>`).join("")}</div><small>‘섞어서’는 만질 때마다 입자·물결·렌즈 같은 효과가 번갈아 나와요. 끄면 작품이 그대로 보여요.</small></div>`;
  }

  global.LAFX = { attach, mountControl, settingsHTML, setEnabled, setMode, enabled: () => prefs.on, mode: () => prefs.mode, modes: [["off", "없음"]].concat(MODES), pick, syncUI, toggle: () => setEnabled(!prefs.on) };
})(window);
