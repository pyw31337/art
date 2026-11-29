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
      this._rate = opts.rate || 1;
      this.lines = []; this.audio = null; this.i = -1; this.state = "idle"; this.mode = "text";
      this._t = null; this._token = 0; this._keep = null; this._raf = null;
      this.el = new Audio();
      this.el.preload = "auto";
      this.el.addEventListener("ended", () => this._finish());
      this.el.addEventListener("error", () => { if (this.mode === "audio" && this.state === "playing") { this.mode = "speech"; this._speakFrom(Math.max(0, this.i)); } });
    }
    static get supported() { return !!synth; }
    static hasVoice(lang) { loadVoices(); return !!pickVoice(lang || "ko"); }
    static unlock() { if (!synth) return; try { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; synth.speak(u); } catch (e) { /* 무시 */ } }

    get rate() { return this._rate; }
    set rate(v) { this._rate = v; this.el.playbackRate = v; }

    _set(state) { this.state = state; this.onState(state, this.mode); }
    _emit(i) { if (i !== this.i) { this.i = i; this.onLine(i, i >= 0 ? this.lines[i] : null); } }
    _finish() { this._stopTimers(); this._set("idle"); this._emit(-1); this.onEnd(); }
    _stopTimers() { clearTimeout(this._t); clearInterval(this._keep); cancelAnimationFrame(this._raf); this._token++; }

    play(lines, audio, from = 0) {
      this.stop();
      this.lines = (lines || []).filter((x) => x && x.t);
      this.audio = audio && audio.url && audio.marks && audio.marks.length === this.lines.length ? audio : null;
      this.mode = this.audio ? "audio" : synth && pickVoice("ko") ? "speech" : "text";
      this.i = -1;
      this._set("playing");
      if (this.mode === "audio") {
        if (this.el.src !== this.audio.url) this.el.src = this.audio.url;
        this.el.playbackRate = this._rate;
        this.el.currentTime = (this.audio.marks[from] || 0) / 1000;
        this.el.play().catch(() => { this.mode = "speech"; this._speakFrom(from); });
        this._track();
      } else this._speakFrom(from);
    }
    // 오디오 재생 위치 → 현재 문장 (requestAnimationFrame 으로 매 프레임 확인)
    _track() {
      const tick = () => {
        if (this.mode !== "audio" || this.state !== "playing") return;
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
      if (i >= this.lines.length) { this._finish(); return; }
      const line = this.lines[i];
      const lang = line.l === "en" ? "en" : "ko";
      const voice = synth ? pickVoice(lang) : null;
      const next = () => { if (token === this._token && this.state === "playing") setTimeout(() => this._speakFrom(i + 1), 180); };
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
  window.LA = window.LA || {};
  window.LA.Docent = Docent;
})();
