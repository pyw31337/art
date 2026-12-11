/* Let's Art v2 — 음성 도슨트 플레이어
 *
 *  const d = new LA.Docent({ onLine(i, line), onEnd(), onState(state) });
 *  d.play(lines, audio, fromIndex)   // lines: [{l:'ko'|'en', t:'문장'}], audio: {url, marks:[ms…]} | null
 *  d.pause(); d.resume(); d.stop(); d.seek(i); d.rate = 1.0; d.mode → 'audio' | 'speech' | 'text'
 *
 * 1) audio  : 미리 만든 신경망 음성 MP3. 재생 위치(currentTime)와 문장별 시작 시각(marks)을 비교해
 *             지금 읽는 문장을 찾는다 → 음성과 스크립트 포커스가 정확히 일치.
 * 2) speech : MP3 가 없으면 기기 내장 음성(Web Speech API). 문장이 실제로 소리 나기 시작한 순간(onstart)에
 *             포커스를 옮긴다 (이전 버전은 발화 요청 시점에 옮겨서 음성보다 자막이 앞서 갔다).
 * 3) text   : 음성 합성이 없는 기기. 읽는 속도에 맞춰 자막만 넘긴다.
 */
(function () {
  "use strict";
  const synth = window.speechSynthesis || null;
  const abs = (u) => new URL(u, location.href).href;
  let voices = [];
  const loadVoices = () => { if (synth) voices = synth.getVoices() || []; };
  if (synth) { loadVoices(); synth.addEventListener && synth.addEventListener("voiceschanged", loadVoices); }

  // 자연스러운 음성 우선순위 (기기에 설치된 고품질 음성을 먼저 고른다)
  const PREF = {
    ko: [/yuna.*(premium|enhanced|향상)/i, /(sunhi|injoon|hyunsu).*(natural|online)/i, /microsoft .*(sunhi|injoon)/i, /yuna/i, /google 한국/i, /ko[-_]KR/i],
    en: [/(ava|andrew|emma|jenny).*(natural|online|multilingual)/i, /samantha.*(premium|enhanced)/i, /google us english/i, /samantha|daniel/i, /en[-_](US|GB)/i],
  };
  function pickVoice(lang) {
    const cand = voices.filter((v) => (v.lang || "").toLowerCase().startsWith(lang));
    for (const rx of PREF[lang] || []) { const v = cand.find((x) => rx.test(x.name)); if (v) return v; }
    return cand[0] || null;
  }

  class Docent {
    constructor(opts = {}) {
      this.onLine = opts.onLine || (() => {});
      this.onEnd = opts.onEnd || (() => {});
      this.onState = opts.onState || (() => {});
      this.onLoop = opts.onLoop || null;
      this.textOnly = !!opts.textOnly;
      this.loop = null;
      this._rate = opts.rate || 1;
      this.lines = []; this.audio = null; this.i = -1; this.state = "idle"; this.mode = "text";
      this._t = null; this._token = 0; this._keep = null; this._raf = null;
      this.el = new Audio();
      this.el.preload = "auto";
      this.el.preservesPitch = true; this.el.mozPreservesPitch = true; this.el.webkitPreservesPitch = true; // 속도를 바꿔도 목소리 높이는 그대로
      this.el.addEventListener("ended", () => {
        if (this.loop && this.state === "playing") { this.el.currentTime = this.loop.a / 1000; this.el.play().catch(() => {}); this._looped(); this._track(); return; }
        this._finish();
      });
      this.el.addEventListener("error", () => { if (this.mode === "audio" && this.state === "playing") { this.mode = "speech"; this._speakFrom(Math.max(0, this.i)); } });
    }
    static get supported() { return !!synth; }
    static hasVoice(lang) { loadVoices(); return !!pickVoice(lang || "ko"); }
    static unlock() { if (!synth) return; try { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; synth.speak(u); } catch (e) { /* 무시 */ } }

    get rate() { return this._rate; }
    set rate(v) { this._rate = v; this.el.playbackRate = v; }

    // 메타데이터를 읽기 전에 위치를 바꾸면 무시되는 브라우저가 있어, 준비된 뒤 다시 적용한다
    _setTime(sec) {
      if (this.el.readyState >= 1) this.el.currentTime = sec;
      else this.el.addEventListener("loadedmetadata", () => { this.el.currentTime = sec; }, { once: true });
    }
    _set(state) { this.state = state; this.onState(state, this.mode); }
    _emit(i) { if (i !== this.i) { this.i = i; this._lineT0 = performance.now(); this.onLine(i, i >= 0 ? this.lines[i] : null); } }

    // ---------------------------------------------------------- 재생바용 시간축
    /** 재생 전에 스크립트를 올려 두면 재생바가 전체 길이를 미리 보여줄 수 있다 */
    load(lines, audio) {
      this.lines = (lines || []).filter((x) => x && x.t);
      this.audio = audio && audio.url && audio.marks && audio.marks.length === this.lines.length ? audio : null;
      this.mode = this.textOnly ? "text" : this.audio ? "audio" : synth && pickVoice("ko") ? "speech" : "text";
      if (this.textOnly) this.audio = null;
      this._est = null;
      if (this.audio && this.el.src !== abs(this.audio.url)) { this.el.src = abs(this.audio.url); this.el.preload = "metadata"; }
      return this;
    }
    /** {dur, marks, exact} — 오디오는 실제 시각, 기기 음성은 글자 수로 추정 */
    timeline() {
      if (this.audio) {
        const d = this.el.duration && isFinite(this.el.duration) ? this.el.duration * 1000 : this.audio.dur;
        return { dur: d || this.audio.marks[this.audio.marks.length - 1] + 4000, marks: this.audio.marks, exact: true };
      }
      if (!this._est || this._est.rate !== this._rate) {
        let t = 0; const marks = [];
        this.lines.forEach((l, i) => {
          marks.push(t);
          const cps = l.l === "en" ? 14 : 6.8; // 초당 글자 수 (보통 속도)
          t += (l.t.length / cps) * 1000 / this._rate + (i < this.lines.length - 1 ? (l.t.trim().endsWith("?") ? 850 : 450) : 0);
        });
        this._est = { dur: t, marks, rate: this._rate };
      }
      return { dur: this._est.dur, marks: this._est.marks, exact: false };
    }
    /** 현재 위치(ms) */
    position() {
      if (this.mode === "audio" && this.audio) return this.el.currentTime * 1000;
      const tl = this.timeline();
      if (this.i < 0) return this.state === "idle" && this._ended ? tl.dur : 0;
      const start = tl.marks[this.i] || 0;
      const end = this.i + 1 < tl.marks.length ? tl.marks[this.i + 1] : tl.dur;
      const elapsed = this.state === "playing" ? performance.now() - (this._lineT0 || performance.now()) : 0;
      return Math.min(end, start + elapsed);
    }
    /** 위치(ms)로 이동. 오디오는 그 시각으로, 기기 음성은 그 시각이 속한 문장의 처음으로 */
    seekMs(ms) {
      const tl = this.timeline();
      ms = Math.max(0, Math.min(ms, tl.dur));
      if (this.mode === "audio" && this.audio) {
        if (this.state === "idle") { this.play(this.lines, this.audio, 0); }
        this._setTime(ms / 1000);
        return;
      }
      let i = 0;
      while (i + 1 < tl.marks.length && tl.marks[i + 1] <= ms) i++;
      this.seek(i);
    }
    // ---------------------------------------------------------- 구간 반복 (A–B · 문장 반복)
    /** 반복 구간을 시간축(ms)으로 지정. null 이면 해제. 기기 음성은 문장 단위로 맞춘다 */
    setLoop(a, b) {
      if (a == null || b == null) { this.loop = null; return; }
      this.loop = { a: Math.min(a, b), b: Math.max(a, b), n: 0 };
    }
    _loopRange() {
      if (!this.loop || !this.lines.length) return null;
      const m = this.timeline().marks;
      const idx = (ms) => { let k = 0; while (k + 1 < m.length && m[k + 1] <= ms + 1) k++; return k; };
      return [idx(this.loop.a), Math.max(idx(this.loop.a), idx(this.loop.b - 2))];
    }
    _nextIndex(i) {
      const lr = this._loopRange();
      if (lr && i >= lr[1]) { this._looped(); return lr[0]; }
      return i + 1;
    }
    _looped() { if (this.loop) { this.loop.n++; if (this.onLoop) this.onLoop(this.loop.n); } }
    _finish() { this._stopTimers(); this._ended = true; this._set("idle"); this._emit(-1); this.onEnd(); }
    _stopTimers() { clearTimeout(this._t); clearInterval(this._keep); cancelAnimationFrame(this._raf); this._token++; }

    play(lines, audio, from = 0) {
      this.stop();
      this.load(lines, audio);
      this.el.preload = "auto";
      this._ended = false;
      this.i = -1;
      this._set("playing");
      if (this.mode === "audio") {
        if (this.el.src !== abs(this.audio.url)) this.el.src = abs(this.audio.url);
        this.el.playbackRate = this._rate;
        this._setTime((this.audio.marks[from] || 0) / 1000);
        this.el.play().catch(() => { this.mode = "speech"; this._speakFrom(from); });
        this._track();
      } else this._speakFrom(from);
    }
    // 오디오 재생 위치 → 현재 문장 (requestAnimationFrame 으로 매 프레임 확인)
    _track() {
      const tick = () => {
        if (this.mode !== "audio" || this.state !== "playing") return;
        const lp = this.loop;
        if (lp && this.el.currentTime * 1000 >= lp.b - 40) { this.el.currentTime = lp.a / 1000; this._looped(); }
        const ms = this.el.currentTime * 1000 + 60;
        const m = this.audio.marks;
        let i = 0;
        while (i + 1 < m.length && m[i + 1] <= ms) i++;
        this._emit(i);
        this._raf = requestAnimationFrame(tick);
      };
      this._raf = requestAnimationFrame(tick);
    }
    _speakFrom(i) {
      const token = ++this._token;
      if (this.state !== "playing") return;
      if (i >= this.lines.length) { const lr = this._loopRange(); if (lr) { i = lr[0]; this._looped(); } else { this._finish(); return; } }
      const line = this.lines[i];
      const lang = line.l === "en" ? "en" : "ko";
      const voice = synth ? pickVoice(lang) : null;
      const next = () => { if (token === this._token && this.state === "playing") setTimeout(() => this._speakFrom(this._nextIndex(i)), 180); };
      if (!voice) {
        this._emit(i);
        this._t = setTimeout(next, Math.max(1800, (line.t.length / (lang === "ko" ? 7 : 14)) * 1000 / this._rate));
        return;
      }
      synth.cancel();
      const u = new SpeechSynthesisUtterance(line.t);
      u.voice = voice; u.lang = voice.lang; u.rate = this._rate;
      let started = false;
      u.onstart = () => {
        if (token !== this._token) return;
        started = true;
        this._emit(i); // 실제로 소리가 나기 시작한 시점에 포커스 이동
        clearTimeout(this._t);
        this._t = setTimeout(next, line.t.length * 330 / this._rate + 4000); // onend 누락 대비
      };
      u.onend = () => { clearTimeout(this._t); next(); };
      u.onerror = (e) => { if (e.error !== "interrupted" && e.error !== "canceled") { clearTimeout(this._t); next(); } };
      // onstart 가 오지 않는 브라우저 대비
      this._t = setTimeout(() => { if (!started) { this._emit(i); this._t = setTimeout(next, line.t.length * 300 / this._rate + 3000); } }, 1500);
      synth.speak(u);
      // 크롬: 발화가 길면 멈추는 버그 회피
      clearInterval(this._keep);
      this._keep = setInterval(() => { if (synth.speaking && !synth.paused) { synth.pause(); synth.resume(); } }, 10000);
    }
    pause() {
      if (this.state !== "playing") return;
      if (this.mode === "audio") { this.el.pause(); cancelAnimationFrame(this._raf); }
      else { this._stopTimers(); if (synth) synth.cancel(); }
      this._set("paused");
    }
    resume() {
      if (this.state !== "paused") return;
      this._set("playing");
      if (this.mode === "audio") { this.el.play().catch(() => {}); this._track(); }
      else this._speakFrom(Math.max(0, this.i));
    }
    seek(i) {
      if (!this.lines.length) return;
      i = Math.max(0, Math.min(i, this.lines.length - 1));
      if (this.state === "idle") { this.play(this.lines, this.audio, i); return; }
      if (this.mode === "audio") { this.el.currentTime = this.audio.marks[i] / 1000; this._emit(i); }
      else { this._stopTimers(); if (synth) synth.cancel(); this._emit(i); if (this.state === "playing") this._speakFrom(i); }
    }
    stop() {
      this._stopTimers();
      try { this.el.pause(); } catch (e) { /* 무시 */ }
      if (synth) synth.cancel();
      if (this.state !== "idle") this._set("idle");
    }
  }
  // ============================================================ 재생바
  // 전체 길이 · 현재 위치 · 드래그 가능한 커서 · 문장 눈금 · 마우스를 올리면 그 위치의 문장 미리보기
  const fmt = (ms) => { const s = Math.max(0, Math.round(ms / 1000)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  class DocentBar {
    constructor(container, docent, opts = {}) {
      this.d = docent; this.opts = opts;
      this.root = document.createElement("div");
      this.root.className = "dbar" + (opts.compact ? " compact" : "");
      this.root.innerHTML = `<span class="dbar-time cur">0:00</span>
        <div class="dbar-track" role="slider" tabindex="0" aria-label="도슨트 재생 위치" aria-valuemin="0">
          <div class="dbar-rail"><div class="dbar-fill"></div></div><div class="dbar-ticks"></div>
          <div class="dbar-thumb"></div><div class="dbar-tip" hidden><b></b><span></span></div>
        </div><span class="dbar-time dur">0:00</span>`;
      container.appendChild(this.root);
      this.track = this.root.querySelector(".dbar-track");
      this.fill = this.root.querySelector(".dbar-fill");
      this.thumb = this.root.querySelector(".dbar-thumb");
      this.tip = this.root.querySelector(".dbar-tip");
      this.ticks = this.root.querySelector(".dbar-ticks");
      this.cur = this.root.querySelector(".cur");
      this.dur = this.root.querySelector(".dur");
      this.dragMs = null;
      this._bind();
      this.d.el.addEventListener("loadedmetadata", () => this.refresh());
      const loop = () => { this._paint(); this._raf = requestAnimationFrame(loop); };
      loop();
    }
    refresh() {
      const tl = this.d.timeline();
      this.ticks.innerHTML = tl.marks.slice(1).map((m) => `<i style="left:${(m / tl.dur) * 100}%"></i>`).join("");
      this.dur.textContent = (tl.exact ? "" : "약 ") + fmt(tl.dur);
      this.track.setAttribute("aria-valuemax", String(Math.round(tl.dur / 1000)));
    }
    _paint() {
      if (!this.d.lines.length) return;
      const tl = this.d.timeline();
      const ms = this.dragMs != null ? this.dragMs : this.d.position();
      const pct = Math.max(0, Math.min(100, (ms / (tl.dur || 1)) * 100));
      this.fill.style.width = pct + "%";
      this.thumb.style.left = pct + "%";
      this.cur.textContent = fmt(ms);
      this.track.setAttribute("aria-valuenow", String(Math.round(ms / 1000)));
      this.track.setAttribute("aria-valuetext", `${fmt(ms)} / ${fmt(tl.dur)}`);
    }
    _msAt(clientX) {
      const r = this.track.getBoundingClientRect();
      return Math.max(0, Math.min(1, (clientX - r.left) / r.width)) * this.d.timeline().dur;
    }
    _lineAt(ms) { const m = this.d.timeline().marks; let i = 0; while (i + 1 < m.length && m[i + 1] <= ms) i++; return i; }
    _showTip(ms) {
      const tl = this.d.timeline();
      const i = this._lineAt(ms);
      this.tip.hidden = false;
      showTipClamped(this.track, this.tip, ms / tl.dur);
      this.tip.querySelector("b").textContent = fmt(ms);
      this.tip.querySelector("span").textContent = (this.d.lines[i] || {}).t || "";
    }
    _bind() {
      const t = this.track;
      t.addEventListener("pointermove", (e) => { if (this.d.lines.length) this._showTip(this.dragMs != null ? this.dragMs : this._msAt(e.clientX)); });
      t.addEventListener("pointerleave", () => { if (this.dragMs == null) this.tip.hidden = true; });
      t.addEventListener("pointerdown", (e) => {
        if (!this.d.lines.length) return;
        e.preventDefault();
        t.setPointerCapture(e.pointerId);
        this.root.classList.add("dragging");
        this.dragMs = this._msAt(e.clientX);
        this._showTip(this.dragMs);
      });
      t.addEventListener("pointermove", (e) => {
        if (this.dragMs == null) return;
        this.dragMs = this._msAt(e.clientX);
        if (this.d.mode === "audio" && this.d.state !== "idle") this.d.seekMs(this.dragMs); // 오디오는 끌면서 바로 들림
      });
      const end = (e) => {
        if (this.dragMs == null) return;
        const ms = this.dragMs;
        this.dragMs = null;
        this.root.classList.remove("dragging");
        this.tip.hidden = true;
        if (window.LA && LA.Docent) LA.Docent.unlock();
        if (this.d.state === "idle") {
          this.d.play(this.d.lines, this.d.audio, this._lineAt(ms));
          if (this.d.mode === "audio") this.d._setTime(ms / 1000);
        } else this.d.seekMs(ms);
        if (this.opts.onSeek) this.opts.onSeek(ms);
      };
      t.addEventListener("pointerup", end);
      t.addEventListener("pointercancel", end);
      t.addEventListener("keydown", (e) => {
        const tl = this.d.timeline();
        const pos = this.d.position();
        let ms = null;
        if (e.key === "ArrowRight") ms = this.d.mode === "audio" ? pos + 5000 : tl.marks[Math.min(this._lineAt(pos) + 1, tl.marks.length - 1)];
        if (e.key === "ArrowLeft") ms = this.d.mode === "audio" ? pos - 5000 : tl.marks[Math.max(this._lineAt(pos) - 1, 0)];
        if (e.key === "Home") ms = 0;
        if (e.key === "End") ms = tl.marks[tl.marks.length - 1];
        if (ms == null) return;
        e.preventDefault();
        e.stopPropagation();
        this.d.seekMs(ms);
      });
    }
  }

  window.LA = window.LA || {};
  window.LA.Docent = Docent;
  window.LA.DocentBar = DocentBar;
})();

/* ==========================================================================
   art — 320px P1/P2 수정 준비 (JS FRAGMENT — 전체 파일이 아님)
   ⚠ 원본 docent.js 전체가 아닙니다. 아래는 현재 main 대조
   (2026-12-11 18:19 KST, main 7a20c90c12a0)를 근거로 만든 교체용 로직입니다.
   PR 적용 시 원본 _showTip의 위치 계산 부분을 아래 로직으로 교체하세요.
   ========================================================================== */

/* A-P2-7 [P2] 도슨트 재생바 말풍선 양끝 잘림
   근거: .dbar-tip { transform: translateX(-50%); width: max-content;
   max-width: min(320px, 70vw); } (app.css L359-360). 320px에서 트랙 폭 약 134px,
   말풍선 최대 224px라 트랙 양끝에서 .docent { overflow: hidden }
   (work.css L80)에 잘림.
   원본 _showTip (docent.js L277-285)은 left를 8%~92%로만 클램프한다:
     this.tip.style.left = Math.max(8, Math.min(92, (ms / tl.dur) * 100)) + "%";
   left 단위는 %가 맞다(재대조로 확인 — 구판 NOTE의 단위 불확실성은 해소).
   8%~92%는 말풍선 폭을 고려하지 않아, 말풍선 절반(최대 112px)이
   트랙 밖으로 나갈 수 있다.
   수정 후: 말풍선 실제 폭의 절반만큼 여유를 두고 중심 위치를 클램프합니다.
   320px 계산: 트랙 134px, 말풍선 224px이면 절반 112px이 트랙 폭에 육박해
   사실상 중앙 부근에만 둘 수 있습니다. 이때는 말풍선 폭 자체를 CSS에서
   max-width: calc(100% - 16px)로 줄인 값(work.css fragment 참조)으로
   다시 계산하므로, 아래 코드는 렌더링된 말풍선 폭을 실측해 클램프합니다.
   _showTip은 tip.hidden = false를 먼저 하므로 실측이 가능하다. */
function showTipClamped(trackEl, tipEl, ratio) {
  if (!trackEl || !tipEl) return;
  var trackRect = trackEl.getBoundingClientRect();
  var tipRect = tipEl.getBoundingClientRect();
  var half = tipRect.width / 2;
  // 말풍선 중심이 트랙을 벗어나지 않게, 절반 폭만큼 여유를 둡니다.
  var minX = half;
  var maxX = Math.max(half, trackRect.width - half);
  var x = Math.max(minX, Math.min(maxX, ratio * trackRect.width));
  var clampedRatio = trackRect.width > 0 ? x / trackRect.width : ratio;
  tipEl.style.left = (clampedRatio * 100) + '%';
  // tip의 transform: translateX(-50%)은 유지합니다.
}

/* 연결 방법 (원본 docent.js _showTip L277-285):
   아래 한 줄을
     this.tip.style.left = Math.max(8, Math.min(92, (ms / tl.dur) * 100)) + "%";
   에서
     showTipClamped(this.track, this.tip, ms / tl.dur);
   로 교체하고, 위 헬퍼를 같은 클래스 파일에 둔다.
   (showTipClamped는 _showTip 밖의 독립 함수로 두거나 클래스 메서드로
   넣어도 된다. this.track은 _showTip이 있는 DocentBar의 트랙 요소다.) */
