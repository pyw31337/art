/* 렛츠아트 — 내 취향 & 맞춤 추천 (taste.js)
   ────────────────────────────────────────────────────────────────
   좋아요(♥, 렛츠 계정 D1)한 작품의 공통점을 겹쳐 취향 지도를 만들고,
   그 결에 가까운 작품을 골라 "왜 골랐는지"와 함께 보여준다.
     · 재료: 사조 · 시대 · 매체 · 장르 · 주제 · 색감 · 작가
     · 후보: data/v2/taste.json (빌드가 고른 3,200점 — scripts/ui/taste_pool.py)
     · 계산은 브라우저에서. 서버에는 좋아요만 저장한다 (무료 한도 안에서 돈다)
   좋아요가 없는 사람에게는 인기·입문 작품과 안내를 먼저 보여준다. */
(function () {
  "use strict";
  const $ = (s, r) => (r || document).querySelector(s);
  const A0 = window.LetsAuth || null;
  let A = A0;
  const L = window.LA;
  if (!L) return;

  const W = { mv: 1.0, er: 0.75, md: 0.85, ge: 0.55, th: 0.9, to: 0.7, ar: 0.5 };
  const KIND_LABEL = { mv: "사조", er: "시대", md: "매체", ge: "장르", th: "주제", to: "색감", ar: "작가" };
  const KIND_ORDER = ["mv", "er", "md", "th", "to", "ge", "ar"];
  const TONE_DOT = ["#4C7FA3", "#A8552F", "#B58A2B", "#5C8A52", "#7A5E8E", "#8A8A85", "#2C2C2E", "#E0C9A6"];

  let T = null;                 // taste.json
  let byId = new Map();         // id → item
  let extra = new Map();        // 후보에 없는 작품의 상세(샤드)에서 뽑은 facet
  let viewsLoaded = false;

  const MEDIA_RULES = [
    [/oil on|oil,|유화|유채/i, 0], [/watercolou?r|gouache|aquarelle|수채/i, 1],
    [/tempera|fresco|프레스코|템페라/i, 2],
    [/etching|engraving|lithograph|woodcut|woodblock|drypoint|aquatint|mezzotint|\bprints?\b|판화|석판|목판|동판/i, 3],
    [/drawing|pencil|charcoal|chalk|crayon|pastel|ink on|ink and|graphite|sketch|데생|드로잉|연필|수묵|먹/i, 4],
    [/marble|bronze|sculpture|terracotta|alabaster|carved|carving|석고|청동|조각/i, 5],
    [/photograph|albumen|gelatin silver|daguerreotype|chromogenic|사진|은염/i, 6],
    [/porcelain|ceramic|pottery|earthenware|stoneware|jade|lacquer|cloisonn|enamel|glass|metalwork|silver|gilt|도자|자기|청자|백자|칠기|금속|유리|나전/i, 7],
    [/textile|silk|tapestry|비단|견|직물|자수|종이|지본|紙/i, 8],
  ];
  const MEDIA_OTHER = 9;

  const esc = (s) => L.esc(String(s == null ? "" : s));
  const fmt = (n) => L.fmt ? L.fmt(n) : String(n);

  /* ------------------------------------------------------------ 데이터 */
  async function load() {
    if (T) return T;
    const m = await L.manifest().catch(() => ({ build: "1" }));
    T = await fetch(L.BASE + "data/v2/taste.json?v=" + (m.build || "1"))
      .then((r) => (r.ok ? r.json() : null)).catch(() => null);
    if (!T) T = { items: [], eras: [], era_bounds: [], media: [], genres: [], tones: [], themes: [] };
    (T.items || []).forEach((it) => byId.set(it[0], it));
    return T;
  }

  function genreIndex(code) {
    const c = String(code || "").toLowerCase();
    const codes = ["painting", "modern", "print", "sculpture", "object", "photo_art", "photo", "contemporary", "architecture"];
    const i = codes.indexOf(c);
    return i < 0 ? 9 : i;
  }
  function eraIndex(y) {
    const m = String(y == null ? "" : y).match(/\d{3,4}/);
    if (!m) return (T.eras || []).length - 1;
    const n = +m[0];
    const b = T.era_bounds || [];
    for (let i = 0; i < b.length; i++) if (n >= b[i][0] && n <= b[i][1]) return i;
    return (T.eras || []).length - 1;
  }
  function mediaIndex(medium) {
    const s = String(medium || "");
    if (!s) return MEDIA_OTHER;
    for (const [rx, i] of MEDIA_RULES) if (rx.test(s)) return i;
    return MEDIA_OTHER;
  }

  /** 작품 하나의 취향 요소 */
  function facetsOf(it) {
    const out = [];
    const mv = movementOf(it[10]);
    if (mv) out.push("mv:" + mv);
    if (it[6] != null && it[6] < (T.eras || []).length - 1) out.push("er:" + it[6]);   // 연대 미상은 세지 않는다
    if (it[7] != null && it[7] < MEDIA_OTHER) out.push("md:" + it[7]);
    if (it[5] != null && it[5] < 9) out.push("ge:" + it[5]);
    if (it[8] != null && it[8] < 8) out.push("to:" + it[8]);                             // 색감 미상은 세지 않는다
    (it[9] || []).forEach((k) => out.push("th:" + k));
    if (it[2]) out.push("ar:" + it[2]);
    return out;
  }

  function movementOf(artistId) {
    if (!artistId) return "";
    const m = (L.MOVEMENTS || []).find((x) => x.ids.includes(artistId));
    return m ? m.name : "";
  }

  function labelOf(key) {
    const [k, v] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
    if (k === "mv") return v;
    if (k === "ar") return v;
    if (k === "er") return (T.eras || [])[+v] || "";
    if (k === "md") return (T.media || [])[+v] || "";
    if (k === "ge") return (T.genres || [])[+v] || "";
    if (k === "to") return (T.tones || [])[+v] || "";
    if (k === "th") return (T.themes || [])[+v] || "";
    return v;
  }

  /** 후보 목록에 없는 작품(라이브러리 전체 7만 점)은 상세 샤드에서 뽑는다 */
  async function facetOfUnknown(id) {
    if (extra.has(id)) return extra.get(id);
    let f = null;
    try {
      const w = await L.work(id);
      if (w) {
        const th = (w.themes || []).reduce((acc, tid) => {
          const k = (T.theme_ids || []).indexOf(tid);
          if (k >= 0 && acc.length < 6) acc.push(k);
          return acc;
        }, []);
        // 후보 항목과 같은 배열 모양: [id, 제목, 작가, 연도, 썸네일, 장르, 시대, 매체, 색감, 주제, 작가ID, 미술관]
        f = [w.id, w.title || "", w.artist || "", w.year || "", w.thumb || w.img || "",
          genreIndex(w.genre_code), eraIndex(w.year), mediaIndex(w.medium), 8, th,
          w.artist_id || "", w.museum_name || ""];
      }
    } catch (e) { /* 없으면 좋아요 기록의 제목만 남는다 */ }
    extra.set(id, f);
    return f;
  }

  /* ------------------------------------------------------------ 취향 계산 */
  function compute(likes, dislikes, viewIds) {
    const counts = new Map();  // facet -> {like, dislike, view}
    const seenLike = [];
    const bump = (f, k, n) => {
      const c = counts.get(f) || { like: 0, dislike: 0, view: 0 };
      c[k] += (n || 1);
      counts.set(f, c);
    };
    likes.forEach((it) => facetsOf(it).forEach((f) => bump(f, "like")));
    dislikes.forEach((it) => facetsOf(it).forEach((f) => bump(f, "dislike")));
    viewIds.forEach((it) => facetsOf(it).forEach((f) => bump(f, "view")));

    const nl = likes.length || 1;
    const nd = dislikes.length || 1;
    const weights = [];
    counts.forEach((c, f) => {
      const lr = likes.length ? c.like / nl : 0;
      const dr = dislikes.length ? c.dislike / nd : 0;
      const vr = viewIds.length ? c.view / viewIds.length : 0;
      const w = (lr - 0.7 * dr + 0.25 * vr) * (W[f.slice(0, 2)] || 0.5);
      if (Math.abs(w) > 0.004) weights.push({ f, w, like: c.like, dislike: c.dislike, lr, label: labelOf(f) });
    });
    weights.sort((a, b) => b.w - a.w);
    const wmap = {};
    weights.forEach((x) => (wmap[x.f] = x.w));

    // 추천 — 좋아요한 작품과 겹치지 않게, 한 작가·장르가 독차지하지 않게
    const liked = new Set(likes.map((x) => x[0]));
    const scored = [];
    (T.items || []).forEach((it, order) => {
      if (liked.has(it[0])) return;
      let score = 0;
      const reasons = [];
      const seen = new Set();
      facetsOf(it).forEach((f) => {
        const w = wmap[f];
        if (!w) return;
        score += w;
        if (w > 0.05 && !seen.has(f.slice(0, 2) + f.slice(f.indexOf(":") + 1))) {
          seen.add(f.slice(0, 2) + f.slice(f.indexOf(":") + 1));
          reasons.push({ f, w, label: labelOf(f) });
        }
      });
      if (score <= 0) return;
      // 후보 목록은 품질 순서 — 같은 점수면 앞쪽(대표작)을 먼저
      score += Math.max(0, 1 - order / 400) * 0.12;
      reasons.sort((a, b) => b.w - a.w);
      scored.push({ it, score, reasons: reasons.slice(0, 3) });
    });
    scored.sort((a, b) => b.score - a.score);
    const recs = [];
    const perArtist = {}, perGenre = {};
    for (const x of scored) {
      const by = x.it[2] || "";
      const g = x.it[5];
      if (perArtist[by] >= 1) continue;
      if (perGenre[g] >= 3) continue;
      perArtist[by] = (perArtist[by] || 0) + 1;
      perGenre[g] = (perGenre[g] || 0) + 1;
      recs.push(x);
      if (recs.length >= 18) break;
    }
    return { weights, wmap, recs, likes, dislikes, views: viewIds };
  }

  /** 좋아요 0·소수일 때: 대표작 위주 입문 목록 (장르·작가 고르게) */
  function starters(n) {
    const out = [], perGenre = {}, perArtist = {};
    for (const it of T.items || []) {
      if (perArtist[it[2]] >= 1) continue;
      if (perGenre[it[5]] >= 2) continue;
      perArtist[it[2]] = 1;
      perGenre[it[5]] = (perGenre[it[5]] || 0) + 1;
      out.push({ it, reasons: [] });
      if (out.length >= (n || 12)) break;
    }
    return out;
  }

  /* ------------------------------------------------------------ 그리기 */
  function likeBtn(it, cls) {
    return `<button type="button" class="la-like lds-tap44${cls ? " " + cls : ""}" data-lets-like="${esc(it[0])}" data-lds-heart="true"
      data-lets-title="${esc(it[1])}" data-lets-url="${esc(L.workUrl(it[0]))}"
      data-lets-image="${esc(it[4])}" aria-pressed="false" aria-label="${esc(it[1])} 좋아요" title="좋아요">${heartSvg()}</button>`;
  }
  function heartSvg() {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M12 20s-7-4.4-9-9.2C1.7 7.5 4 4.5 7.2 4.5c2 0 3.5 1.1 4.8 2.8 1.3-1.7 2.8-2.8 4.8-2.8 3.2 0 5.5 3 4.2 6.3C19 15.6 12 20 12 20z"/></svg>`;
  }

  function recRow(x) {
    const it = x.it;
    const meta = [it[2], it[3]].filter(Boolean).join(" · ");
    const why = (x.reasons || []).map((r) => `<span class="why">${esc(r.label)}</span>`).join("");
    return `<article class="trow">
      <a class="tthumb" href="${L.workUrl(it[0])}" aria-label="${esc(it[1])} 보기">
        ${L.img(it[4], "", "", "", { w: 220 })}
      </a>
      <div class="tmeta">
        <a class="ttitle" href="${L.workUrl(it[0])}">${esc(it[1])}</a>
        <p class="tsub">${esc(meta)}${it[11] ? " · " + esc(it[11]) : ""}</p>
        ${why ? `<p class="twhy">${why}</p>` : ""}
      </div>
      <div class="tacts">
        ${likeBtn(it)}
        <a class="tframe" href="${L.frameUrl({ list: "special:highlights", start: it[0] })}" aria-label="${esc(it[1])} 액자로 보기">액자</a>
      </div>
    </article>`;
  }

  function bars(items, opts) {
    if (!items.length) return "";
    const max = Math.max.apply(null, items.map((x) => Math.abs(x.w)).concat([0.001]));
    return items.map((x) => {
      const tone = /^to:/.test(x.f) ? (TONE_DOT[+x.f.slice(3)] || "#999") : "";
      return `<div class="tbar">
        <span class="tbl">${tone ? `<i class="tdot" style="background:${tone}"></i>` : ""}${esc(x.label)}</span>
        <span class="tbt"><i style="width:${Math.max(4, (Math.abs(x.w) / max) * 100).toFixed(1)}%${tone ? `;background:${tone}` : ""}"></i></span>
        <b class="tbv">${Math.round(x.w * 100)}</b>
      </div>`;
    }).join("");
  }

  function artistBars() {
    return bars(group("ar", 5).map((x) => Object.assign({}, x, { f: "ar" })));
  }

  function group(kind, n) {
    return (taste ? taste.weights : []).filter((x) => x.f.startsWith(kind + ":") && x.w > 0.004).slice(0, n);
  }

  let taste = null;

  function profileSentence() {
    const tops = (taste ? taste.weights : []).filter((x) => x.w > 0.02 && x.f.slice(0, 2) !== "ar").slice(0, 5);
    const parts = [];
    const seen = new Set();
    tops.forEach((x) => {
      const l = x.label;
      if (!l || seen.has(l)) return;
      seen.add(l);
      parts.push(l);
    });
    return parts.slice(0, 4).join(" · ");
  }

  function summaryLine() {
    const el = $("#tasteSummary");
    if (!el) return;
    if (!A || !A.token) { el.textContent = "로그인 전"; return; }
    if (!taste) { el.textContent = "계산 중"; return; }
    el.innerHTML = `좋아요 <b data-roll="${fmt(taste.likes.length)}">0</b>점${taste.views.length ? ` · 최근 본 <b data-roll="${fmt(taste.views.length)}">0</b>점` : ""}`;
    L.rollNumbers(el);
  }

  function guestBlock() {
    return `<section class="tempty">
      <h2>좋아요로 만드는 나만의 미술관</h2>
      <p>마음에 드는 작품에 ♥를 누르면, 그 작품들의 사조·시대·매체·주제·색감을 겹쳐 취향 지도를 만들고
      결이 비슷한 작품을 골라 드립니다. 좋아요는 렛츠 계정에 저장되어 다른 기기에서도 이어집니다.</p>
      <button type="button" class="tbtn" data-lauth="login">로그인 · 회원가입</button>
    </section>`;
  }

  function render() {
    const box = $("#tasteRoot");
    if (!box || !T) return;
    if (!A || !A.token) {
      box.innerHTML = guestBlock() + startersBlock("로그인 전에도 볼 수 있는 입문 작품", starters(12));
      if (A) A.repaint(box);
      return;
    }
    if (!taste) { box.innerHTML = `<div class="tskel" aria-busy="true" aria-label="불러오는 중">${L.skel(4)}<p>취향을 계산하는 중…</p></div>`; return; }

    const nLike = taste.likes.length;
    if (!nLike) {
      box.innerHTML = `<section class="tempty">
          <h2>아직 좋아요를 누른 작품이 없습니다</h2>
          <p>둘러보기·테마·미술관에서 마음에 드는 작품의 <b>♥</b>를 눌러 주세요.
          <b>3점</b>만 모으면 취향 지도가 열리고, 그 결에 맞춘 추천이 시작됩니다.
          아래는 지금 바로 볼 만한 대표작입니다.</p>
          <div class="tactions"><a class="tbtn" href="explore.html?tab=museum">미술관 둘러보기</a>
          <a class="tbtn ghost" href="explore.html?tab=theme">테마로 보기</a></div>
        </section>
        ${startersBlock("입문 추천 — 지금 가장 많이 보는 작품", starters(12))}`;
      if (A) A.repaint(box);
      return;
    }

    const small = nLike < 3;
    const sentence = profileSentence();
    const good = taste.weights.filter((x) => x.w > 0.004);
    const bad = taste.weights.filter((x) => x.w < -0.02).sort((a, b) => a.w - b.w).slice(0, 4);
    const themes = group("th", 14);

    box.innerHTML = `
      <section class="tprof">
        <div class="tsent">
          <p class="tey">내 취향</p>
          <h2>${sentence ? esc(sentence) : "취향을 모으는 중"}</h2>
          <p class="tsub">좋아요 <b data-roll="${fmt(nLike)}">0</b>점${taste.views.length ? ` · 최근 본 <b data-roll="${fmt(taste.views.length)}">0</b>점` : ""}${taste.dislikes.length ? ` · 별로 <b data-roll="${fmt(taste.dislikes.length)}">0</b>점` : ""}의 공통점에서 뽑았습니다.</p>
        </div>
        ${themes.length ? `<div class="tcloud">${themes.map((x) => `<span class="tkw" style="font-size:${(13 + Math.min(10, x.w * 26)).toFixed(0)}px;opacity:${(0.64 + Math.min(0.36, x.w * 2.4)).toFixed(2)}">${esc(x.label)}</span>`).join("")}</div>` : ""}
        ${small ? `<p class="thint">좋아요 <b>${3 - nLike}점</b>만 더 누르면 취향 지도가 더 또렷해집니다.</p>` : ""}
      </section>
      <div class="tgrid2">
        <section class="tcol"><h3>사조</h3>${bars(group("mv", 6)) || `<p class="tmut">사조를 아는 작가의 작품에서 나타납니다</p>`}</section>
        <section class="tcol"><h3>시대</h3>${bars(group("er", 5)) || `<p class="tmut">—</p>`}</section>
        <section class="tcol"><h3>매체</h3>${bars(group("md", 6)) || `<p class="tmut">—</p>`}</section>
        <section class="tcol"><h3>주제</h3>${bars(group("th", 8)) || `<p class="tmut">—</p>`}</section>
        <section class="tcol"><h3>색감</h3>${bars(group("to", 4)) || `<p class="tmut">색감은 대표색을 읽은 작품에서만 셉니다</p>`}</section>
        <section class="tcol"><h3>장르</h3>${bars(group("ge", 3)) || `<p class="tmut">—</p>`}</section>
        <section class="tcol"><h3>작가</h3>${artistBars() || `<p class="tmut">—</p>`}</section>
      </div>
      ${bad.length ? `<section class="tnope"><h3>덜 끌리는 것</h3><p>${bad.map((x) => esc(x.label)).join(" · ")}</p></section>` : ""}
      <section class="trec">
        <div class="trec-h"><h2>취향 맞춤 추천</h2>
        <p>좋아요한 작품의 결에 가까운 <b>${taste.recs.length}점</b>입니다. 작품마다 왜 골랐는지 붙였습니다.</p></div>
        <div class="tlist">${taste.recs.map(recRow).join("") || `<p class="tmut">추천할 작품을 찾지 못했습니다.</p>`}</div>
      </section>
      <section class="tliked">
        <h2>좋아요한 작품 <small>${fmt(nLike)}</small></h2>
        <div class="tlstrip">${taste.likes.slice(0, 30).map((it) => `
          <a class="tlcard" href="${L.workUrl(it[0])}" title="${esc(it[1])}">
            ${L.img(it[4], "", "", "", { w: 160 })}
            <span>${esc(it[1])}</span>
          </a>`).join("")}</div>
      </section>`;
    L.rollNumbers(box);
    if (A) A.repaint(box);
  }

  function startersBlock(title, rows) {
    return `<section class="trec">
      <div class="trec-h"><h2>${esc(title)}</h2><p>취향을 알려주시면 이 자리가 <b>나만을 위한 추천</b>으로 바뀝니다.</p></div>
      <div class="tlist">${rows.map(recRow).join("")}</div>
    </section>`;
  }

  /* ------------------------------------------------------------ 계산 흐름 */
  function reactionItems(app) {
    const out = [];
    Object.entries((A && A.reactions) || {}).forEach(([k, v]) => {
      if (!k.startsWith(app + ":")) return;
      out.push({ id: k.slice(app.length + 1), value: v.value });
    });
    return out;
  }

  async function collect() {
    const likes = [], dislikes = [];
    reactionItems("art").forEach((r) => {
      if (r.value === 1) likes.push(r.id);
      else if (r.value === -1) dislikes.push(r.id);
    });
    // 후보 목록에 없는 작품은 상세에서 뽑는다 (한 번에 12개씩)
    const need = likes.concat(dislikes).filter((id) => !byId.has(id) && !extra.has(id));
    for (let i = 0; i < need.length && i < 60; i += 12) {
      await Promise.all(need.slice(i, i + 12).map((id) => facetOfUnknown(id)));
    }
    const pick = (ids) => ids.map((id) => byId.get(id) || extra.get(id)).filter(Boolean);
    let views = [];
    try {
      const v = await A.myViews({ limit: 24 });
      views = (v || []).map((x) => x.item).filter(Boolean);
      if (views.length) {
        const needV = views.filter((id) => !byId.has(id) && !extra.has(id));
        for (let i = 0; i < needV.length && i < 24; i += 12) {
          await Promise.all(needV.slice(i, i + 12).map((id) => facetOfUnknown(id)));
        }
      }
    } catch (e) { /* 최근 본은 없어도 된다 */ }
    viewsLoaded = true;
    return compute(pick(likes), pick(dislikes), pick(views).slice(0, 16));
  }

  async function waitSdk() {
    for (let i = 0; i < 60; i++) {
      if (window.LetsAuth) return window.LetsAuth;
      await new Promise((r) => setTimeout(r, 100));
    }
    return null;
  }

  async function boot() {
    L.header("taste");
    L.footer();
    await load();
    if (!A) A = await waitSdk();
    if (A) await A.init();
    if (A && A.token && !A.reactionsLoaded()) await new Promise((r) => setTimeout(r, 600));
    if (A && A.token) taste = await collect();
    render();
    summaryLine();
    if (A) {
      A.on("auth", async (u) => {
        if (!u) { taste = null; render(); summaryLine(); return; }
        if (!A.reactionsLoaded()) await new Promise((r) => setTimeout(r, 600));
        taste = await collect();
        render(); summaryLine();
      });
      // 좋아요를 누를 때마다 취향·추천을 다시 계산한다 (연속 클릭은 잠깐 모아서)
      let timer = 0;
      A.on("reactions", () => {
        if (!A.token) return;
        clearTimeout(timer);
        timer = setTimeout(async () => {
          const y = window.scrollY;
          taste = await collect();
          render(); summaryLine();
          window.scrollTo(0, y);
        }, 450);
      });
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
  else boot();
})();
