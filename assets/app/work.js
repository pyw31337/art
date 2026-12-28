/* Let's Art v2 — 작품 상세 (정적 페이지 w/<id>.html 의 동작 부분) */
/* 위: [그림 | 제목·버튼·음성 도슨트] 같은 높이 두 칸 → 아래: 제작·재료·크기부터 전체 폭.
   예전에 만든 페이지(한 칸 안에 모두 있던 구조)도 여기서 같은 구조로 옮긴다. */
/* 모든 작품에 똑같은 빈 틀과 안내 문구. 작품 페이지 9만 5천 장에 되풀이하지 않고 여기서 만든다(예전 페이지에는 이미 있으므로 없을 때만). */
const HOLD_NOTE = {
  museum: "이 미술관의 공개 소장품 기록에서 가져왔습니다. 전시 중인지는 방문 전 공식 사이트에서 확인하세요.",
  wikidata: "위키데이터의 소장 기록입니다. 상설 전시 여부는 소장 기관에 확인하세요.",
  emuseum: "e뮤지엄(전국 박물관 소장품 통합 서비스)의 소장 기록입니다. 전시 중인지는 방문 전 소장 기관에 확인하세요.",
  wikipedia: "위키백과 설명에 나온 소장처입니다. 방문 전 소장 기관에 확인하세요.",
};
function shell() {
  const has = (id) => document.getElementById(id);
  const main = document.querySelector("main.wrap"), info = document.querySelector(".w-info");
  if (!main || !info) return;
  const put = (id, where, pos, html) => { if (!has(id) && where) where.insertAdjacentHTML(pos, html); };
  put("actions", info.querySelector(".by"), "afterend", '<div class="w-actions" id="actions"></div>');
  put("docent", has("actions"), "afterend", '<section class="docent" id="docent" hidden aria-label="음성 도슨트"></section>');
  put("ext", info.querySelector(".w-body"), "afterend", '<section class="ext" id="ext" hidden aria-label="외부 해설 콘텐츠"></section>');
  put("related", main, "beforeend", `<section class="related" id="related" hidden>
    <div class="section-head"><div><h2 id="relTitle"></h2></div><a class="more" id="relMore" href="#">전체 보기 →</a></div>
    <div class="row cols-6" id="relRow"></div></section>`);
  put("lightbox", main, "afterend", '<div class="lightbox" id="lightbox" hidden><img id="lbImg" alt=""></div>');
  document.querySelectorAll(".visit b[data-src]").forEach((b) => { if (HOLD_NOTE[b.dataset.src]) b.title = HOLD_NOTE[b.dataset.src]; });
}
function relayout() {
  const lay = document.querySelector(".w-layout");
  if (!lay || lay.classList.contains("w-top")) return;
  const info = lay.querySelector(".w-info");
  if (!info) return;
  lay.classList.add("w-top");
  const head = document.createElement("div");
  head.className = "w-head";
  const more = document.createElement("section");
  more.className = "w-more";
  more.setAttribute("aria-label", "작품 정보");
  const side = document.createElement("div");
  side.className = "w-side";
  let below = false;
  [...info.children].forEach((el) => {
    if (el.matches("dl.meta")) below = true;
    (below ? more : head).appendChild(el);
  });
  // 제작·재료·크기 → 한 줄 사양 띠 (dt/dd 쌍을 칸으로)
  const dl = more.querySelector("dl.meta");
  if (dl) {
    const spec = document.createElement("div");
    spec.className = "w-spec";
    [...dl.querySelectorAll("dt")].forEach((dt) => {
      const dd = dt.nextElementSibling;
      if (!dd || !dd.innerHTML.trim() || dd.textContent.trim() === "확인 중") return;
      const c = document.createElement("div");
      c.innerHTML = `<span>${dt.textContent}</span><div>${dd.innerHTML}</div>`;
      spec.appendChild(c);
    });
    dl.replaceWith(spec);
  }
  const visit = more.querySelector(".visit"), note = more.querySelector(".artist-note");
  if (visit) side.appendChild(visit);
  if (note) side.appendChild(note);
  const body = more.querySelector(".w-body");
  if (body) body.after(side); else more.appendChild(side);
  // 시스템 안내 문구는 방문자 화면에서 빼기 (예전에 만든 페이지 호환)
  more.querySelectorAll(".rights-note").forEach((el) => el.remove());
  const rt = more.querySelector(".rights");
  if (rt) rt.innerHTML = rt.innerHTML.replace("이용조건 확인 중인 외부 디지털 갤러리 자료", "외부 디지털 갤러리");
  info.replaceWith(head);
  lay.after(more);
}
(async function () {
  "use strict";
  const { icon, esc, img, qs } = LA;
  const $ = (s) => document.getElementById(s);
  const id = document.body.dataset.workId || qs("id");
  const from = qs("from");
  LA.header("");
  shell();
  relayout();
  /* LDS §32-10 흐림에서 선명하게 — 대표 작품 이미지 */
  const artImg = $("art");
  if (artImg) { artImg.setAttribute("data-lds-blur", ""); LA.whenMotion((m) => m.blurImages && m.blurImages(artImg)); }
  const d = id ? await LA.work(id).catch(() => null) : null;
  if (!d) { LA.footer(); return; }

  // ------------------------------------------------------------ 수집됐지만 안 보이던 필드 (장르·작품 종류·양식/문화권·주제어)
  // 정적 페이지를 다시 만들지 않고 상세 데이터(d)에 실린 값만 붙인다 — 값이 없으면 행을 만들지 않는다.
  // 새로 렌더된 페이지에는 이미 같은 행이 있으므로 라벨이 겹치면 건너뛴다.
  (function specRows() {
    const spec = document.querySelector(".w-spec");
    if (!spec) return;
    const have = new Set([...spec.querySelectorAll("span")].map((s) => s.textContent.trim()));
    const rows = [
      ["장르", (LA.GENRE_NAMES || {})[d.genre_code] || ""],
      ["작품 종류", d.object_name || ""],
      ["양식·문화권", d.origin || ""],
      ["주제어", Array.isArray(d.subj) ? d.subj.join(", ") : ""],
    ];
    const themeRow = [...spec.children].find((c) => c.querySelector("span") && c.querySelector("span").textContent.trim() === "주제");
    for (const [label, value] of rows) {
      if (!value || have.has(label)) continue;
      const c = document.createElement("div");
      c.innerHTML = `<span>${esc(label)}</span><div>${esc(value)}</div>`;
      if (themeRow && label !== "주제어") spec.insertBefore(c, themeRow); else spec.appendChild(c);
    }
  }
  })();

  // ------------------------------------------------------------ CC BY 이미지: 라이선스·저작자를 그림 아래 작게
  (function ccLine() {
    const cc = LA.ccCredit(d), st = $("stage");
    if (!cc || !st || document.querySelector(".w-cc")) return;
    const p = document.createElement("p");
    p.className = "w-cc";
    const txt = esc(cc.text);
    if (cc.links) { const [a1, a2] = [cc.links[0], cc.links[cc.links.length - 1]]; p.innerHTML = `Photo by <a href="${esc(a1.u)}" target="_blank" rel="noopener">${esc(a1.t)}</a> on <a href="${esc(a2.u)}" target="_blank" rel="noopener">Unsplash</a>`; }
    else p.innerHTML = cc.url && cc.lic ? txt.replace(esc(cc.lic), `<a href="${esc(cc.url)}" target="_blank" rel="noopener license">${esc(cc.lic)}</a>`) : txt;
    p.addEventListener("click", (e) => e.stopPropagation());
    st.appendChild(p); // 그림 칸 아래쪽에 겹쳐 (두 칸 높이는 그대로)
  })();

  // ------------------------------------------------------------ 작가 아바타 뱃지 주입
  (async function renderArtistBadge() {
    try {
      const byEl = document.querySelector(".w-head .by, .w-info .by");
      if (!byEl) return;
      const aLink = byEl.querySelector("a");
      if (!aLink) return;
      aLink.classList.add("artist-badge-link");
      if (aLink.querySelector(".artist-avatar-badge, .artist-avatar-placeholder")) return;

      const artistId = d.artist_id || new URL(aLink.href, location.href).searchParams.get("id") || "";
      const avatars = await LA.get("artist_avatars.json").catch(() => ({}));
      let avatarUrl = "";
      if (artistId && avatars[artistId]) avatarUrl = avatars[artistId];
      else if (d.artist && avatars[d.artist.trim().toLowerCase()]) avatarUrl = avatars[d.artist.trim().toLowerCase()];
      else if (d.artist_en && avatars[d.artist_en.trim().toLowerCase()]) avatarUrl = avatars[d.artist_en.trim().toLowerCase()];

      if (avatarUrl) {
        const imgEl = document.createElement("img");
        imgEl.className = "artist-avatar-badge";
        imgEl.src = avatarUrl;
        imgEl.alt = d.artist || "작가";
        imgEl.loading = "lazy";
        imgEl.onerror = () => {
          imgEl.replaceWith(makePlaceholder(d.artist || aLink.textContent || ""));
        };
        aLink.prepend(imgEl);
      } else {
        aLink.prepend(makePlaceholder(d.artist || aLink.textContent || ""));
      }
    } catch (e) {
      console.warn("Artist badge error:", e);
    }
  })();

  function makePlaceholder(name) {
    const span = document.createElement("span");
    span.className = "artist-avatar-placeholder";
    const ch = (name || "").trim().charAt(0) || "★";
    span.textContent = ch;
    return span;
  }

  // ------------------------------------------------------------ 버튼
  const listRef = from || (d.artist_id ? "artist:" + d.artist_id : "special:highlights");
  $("actions").innerHTML = `
    <a class="btn btn-primary" href="${LA.frameUrl({ list: listRef, start: d.id })}">${icon("frame")}액자로 보기</a>
    <button class="btn btn-ghost" id="playDocent">${icon("headphones")}도슨트 듣기</button>
    <button class="btn btn-ghost fav-btn lds-tap44" id="favBtn" aria-pressed="false" data-lds-heart="true" data-lds-burst-size="96">${icon("heart")}<span>즐겨찾기</span></button>`;
  // 좋아요 (♥) — 렛츠 계정에 저장되고, 내 취향(taste.html)의 재료가 된다
  (function addLike() {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "la-like lds-tap44";
    b.setAttribute("data-lds-heart", "true");
    b.setAttribute("data-lets-like", d.id);
    b.setAttribute("data-lets-title", d.title || "");
    b.setAttribute("data-lets-url", location.href.split("?")[0]);
    b.setAttribute("data-lets-image", d.img || d.thumb || "");
    b.setAttribute("aria-pressed", "false");
    b.setAttribute("aria-label", (d.title || "이 작품") + " 좋아요");
    b.title = "좋아요 — 누르면 내 취향 분석에 반영됩니다";
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M12 20s-7-4.4-9-9.2C1.7 7.5 4 4.5 7.2 4.5c2 0 3.5 1.1 4.8 2.8 1.3-1.7 2.8-2.8 4.8-2.8 3.2 0 5.5 3 4.2 6.3C19 15.6 12 20 12 20z"/></svg>';
    $("actions").appendChild(b);
    if (window.LetsAuth) window.LetsAuth.repaint(b);
    else {
      let n = 0;
      const t = setInterval(() => {
        if (window.LetsAuth) { window.LetsAuth.repaint(b); clearInterval(t); }
        else if (++n > 40) clearInterval(t);
      }, 120);
    }
  })();
  const favEntry = { i: d.id, t: d.title, a: d.artist, y: d.year || "", th: d.thumb, im: d.img, m: d.museum_name || "" };
  const syncFav = () => { const on = LA.prefs.isFav(d.id); $("favBtn").setAttribute("aria-pressed", String(on)); $("favBtn").querySelector("span").textContent = on ? "즐겨찾기 됨" : "즐겨찾기"; };
  $("favBtn").addEventListener("click", () => {
    const on = LA.prefs.toggleFav(favEntry); syncFav();
    /* LDS §32-1 하트 터뜨리기 — 켜는 클릭에서만 1회 */
    if (on) LA.whenMotion((m) => m.heartBurst && m.heartBurst($("favBtn"), { size: 96 }));
  });
  syncFav();

  // ------------------------------------------------------------ 도슨트 (전체 스크립트 + 현재 문장 포커스)
  const lines = d.docent || [];
  const box = $("docent");
  box.innerHTML = `
    <div class="docent-head">
      <button class="icon-btn" id="dPlay" aria-label="재생">${icon("play")}</button>
      <div class="grow"><strong>음성 도슨트</strong><span class="mode" id="dMode"></span></div>
      <div class="speed" role="group" aria-label="말하기 속도">
        ${[0.8, 0.85, 0.9, 1, 1.1, 1.2].map((r) => `<button data-r="${r}">${r}×</button>`).join("")}
      </div>
    </div>
    <div id="dBarBox"></div>
    <ol class="script" id="dScript">${lines.map((l, i) => `<li data-i="${i}" ${l.l === "en" ? 'lang="en"' : ""}>${esc(l.t)}</li>`).join("")}</ol>`;
  const items = [...box.querySelectorAll(".script li")];
  const MODE = { audio: "신경망 음성 · 문장 단위 동기화", speech: "기기 내장 음성", text: "음성 없음 · 자막만" };
  const docent = new LA.Docent({
    onLine(i) {
      items.forEach((li, k) => { li.classList.toggle("is-now", k === i); li.classList.toggle("is-done", i >= 0 && k < i); });
      const cur = items[i];
      if (cur) {
        const s = $("dScript");
        s.scrollTop = cur.offsetTop - s.clientHeight / 2 + cur.clientHeight / 2; // 스크립트 안에서만 스크롤
      }
    },
    onEnd() { setPlayIcon(false); $("playDocent").innerHTML = icon("headphones") + "다시 듣기"; },
    onState(state, mode) { $("dMode").textContent = MODE[mode] || ""; setPlayIcon(state === "playing"); },
  });
  function setPlayIcon(on) {
    $("dPlay").innerHTML = icon(on ? "pause" : "play");
    $("dPlay").setAttribute("aria-label", on ? "일시정지" : "재생");
  }
  $("dMode").textContent = d.audio ? MODE.audio : LA.Docent.supported ? MODE.speech : MODE.text;
  // 재생바: 재생 전에도 전체 분량(총 길이·문장 눈금)을 보여준다
  docent.load(lines, d.audio || null);
  const bar = new LA.DocentBar($("dBarBox"), docent, { onSeek: () => { box.hidden = false; } });
  bar.refresh();

  function toggle() {
    LA.Docent.unlock();
    box.hidden = false;
    if (docent.state === "playing") docent.pause();
    else if (docent.state === "paused") docent.resume();
    else docent.play(lines, d.audio || null, 0);
  }
  $("playDocent").addEventListener("click", toggle);
  $("dPlay").addEventListener("click", toggle);
  $("dScript").addEventListener("click", (e) => {
    const li = e.target.closest("li"); if (!li) return;
    LA.Docent.unlock();
    if (docent.state === "idle") docent.play(lines, d.audio || null, +li.dataset.i);
    else docent.seek(+li.dataset.i);
  });
  // 말하기 속도: 브라우저가 음 높이는 그대로 두고 속도만 바꾼다. 고른 속도는 액자·다른 작품에도 그대로 적용
  const savedRate = Number((LA.store.get("frame", {}) || {}).rate) || 0.9;
  docent.rate = savedRate;
  box.querySelectorAll(".speed button").forEach((x) => x.setAttribute("aria-pressed", String(+x.dataset.r === savedRate)));
  box.querySelector(".speed").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    docent.rate = +b.dataset.r;
    LA.store.set("frame", Object.assign(LA.store.get("frame", {}), { rate: +b.dataset.r }));
    bar.refresh();
    box.querySelectorAll(".speed button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  });
  box.hidden = false;

  // ------------------------------------------------------------ 외부 해설 콘텐츠
  const v = d.videos || { work: [], artist: [] };
  const ytId = (u) => (String(u).match(/(?:v=|youtu\.be\/|shorts\/)([\w-]{11})/) || [])[1];
  const card = (x) => {
    const yid = x.platform === "youtube" ? x.id || ytId(x.url) : null;
    const th = yid ? `https://i.ytimg.com/vi/${yid}/mqdefault.jpg` : "";
    return `<a class="vid" href="${esc(x.url)}" target="_blank" rel="noopener" ${yid ? `data-yt="${yid}"` : ""}>
      <div class="th">${th ? img(th, "") : ""}<span class="p">${icon("play")}</span></div>
      <b>${esc(x.title || x.url)}</b><small>${esc([x.channel, x.platform !== "youtube" ? x.platform : "", x.published].filter(Boolean).join(" · "))}</small></a>`;
  };
  const q = encodeURIComponent(`${d.artist} ${d.title} 명화 해설`);
  const searches = [
    ["YouTube", `https://www.youtube.com/results?search_query=${q}`],
    ["TikTok", `https://www.tiktok.com/search?q=${q}`],
    ["네이버 영상", `https://search.naver.com/search.naver?where=video&query=${q}`],
  ];
  let html = "";
  if (v.work && v.work.length) html += `<h2>이 작품 해설 영상</h2><div class="vids">${v.work.map(card).join("")}</div>`;
  if (v.artist && v.artist.length) html += `<h2>${esc(d.artist)} 관련 해설</h2><div class="vids">${v.artist.map(card).join("")}</div>`;
  if (d.video && !(v.work || []).some((x) => x.url === d.video.url)) html = `<h2>추천 영상 해설</h2><div class="vids">${card({ ...d.video, platform: "youtube" })}</div>` + html;
  html += `<h2>다른 플랫폼에서 더 찾아보기</h2><div class="chips">${searches.map(([n, u]) => `<a class="chip" href="${u}" target="_blank" rel="noopener">${n} ${icon("external")}</a>`).join("")}</div>`;
  $("ext").innerHTML = html;
  $("ext").hidden = false;
  // 유튜브는 페이지 안에서 바로 재생 (개인정보 보호 모드)
  $("ext").addEventListener("click", (e) => {
    const a = e.target.closest("[data-yt]"); if (!a) return;
    e.preventDefault();
    docent.pause();
    a.querySelector(".th").innerHTML = `<iframe src="https://www.youtube-nocookie.com/embed/${a.dataset.yt}?autoplay=1" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen title="${esc(a.querySelector("b").textContent)}"></iframe>`;
  });

  // ------------------------------------------------------------ 크게 보기 (LDS §32-2 FLIP + §32-3 스크림 토큰)
  const lb = $("lightbox");
  lb.style.backgroundColor = "var(--lds-scrim, rgba(0, 0, 0, .5))";
  lb.style.backdropFilter = "blur(var(--lds-scrim-blur, 2px))";
  lb.style.webkitBackdropFilter = "blur(var(--lds-scrim-blur, 2px))";
  const open = (srcEl) => LA.motionOpen(srcEl || $("stage"), () => {
    const li = $("lbImg");
    li.setAttribute("data-lds-blur", "");
    li.src = d.img;
    lb.hidden = false;
    LA.whenMotion((m) => m.blurImages && m.blurImages(li));
  }, "#lightbox");
  $("stage").addEventListener("click", () => open($("art") || $("stage")));
  $("stage").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open($("art") || $("stage")); } });
  lb.addEventListener("click", () => (lb.hidden = true));
  addEventListener("keydown", (e) => { if (e.key === "Escape") lb.hidden = true; });

  // ------------------------------------------------------------ 관련 작품
  const relRef = d.artist_id ? "artist:" + d.artist_id : from;
  if (relRef) LA.list(relRef).then((l) => {
    const others = l.items.filter((x) => x.i !== d.id).slice(0, 12);
    if (!others.length) return;
    $("related").hidden = false;
    $("relTitle").textContent = d.artist_id ? `${d.artist}의 다른 작품` : `${l.title}의 다른 작품`;
    $("relMore").href = LA.collectionUrl(...relRef.split(":"));
    $("relRow").innerHTML = others.map((w) => `<a class="work-tile" href="${LA.workUrl(w.i, from)}"><div class="frame">${img(w.th, w.t, "", LA.fattr(w) + ' data-tall="crop" onload="LA.focus(this)"', { w: 260, fb: [w.im] })}</div><p class="t">${esc(w.t)}</p><p class="a">${esc(w.y || "")}</p></a>`).join("");
  }).catch(() => {});

  // ------------------------------------------------------------ 하단 고정 링크: 이 작가 더 보기 · 이 테마로 이어 듣기
  // w/*.html 정적 페이지를 다시 만들지 않고 work.js에서 붙인다 — 이미 배포된 상세 페이지에도 바로 적용된다.
  (function moreLinks() {
    const links = [];
    if (d.artist_id) links.push(`<a class="btn btn-line" href="${LA.collectionUrl("artist", d.artist_id)}">이 작가 더 보기</a>`);
    const th = d.themes && d.themes[0];
    if (th) links.push(`<a class="btn btn-primary" href="${LA.frameUrl({ list: "theme:" + th, go: 1 })}">이 테마로 이어 듣기</a>`);
    if (!links.length) return;
    const bar = document.createElement("nav");
    bar.className = "w-morebar";
    bar.setAttribute("aria-label", "이어서 보기");
    bar.innerHTML = links.join("");
    document.body.appendChild(bar);
    document.body.classList.add("has-morebar");
  })();

  LA.footer();
  LA.registerSW();
})();
