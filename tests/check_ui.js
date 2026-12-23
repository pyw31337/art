// 화면 모양 점검 — 실제 브라우저로 열어 재 본다 (PR 마다 CI 가 자동 실행). 실행: node tests/check_ui.js
//  1) 원형 버튼의 폭과 높이가 같은가 (타원으로 찌그러지는 문제가 여러 번 재발했다)
//  2) 버튼·카드·스위치가 서로 겹치거나 붙어 있지 않은가 (4px 미만)
//  3) 체크박스가 시스템 기본 모양이나 공통 기본색(파랑)으로 나오지 않는가
//  4) 가로 넘침·자바스크립트 오류가 없는가
const http = require("http"), fs = require("fs"), path = require("path");
let pw; try { pw = require("playwright-core"); } catch (e) { pw = require("playwright"); }
const ROOT = path.resolve(__dirname, "..");
const PAGES = ["index.html", "explore.html?tab=artist", "explore.html?tab=theme", "explore.html?tab=era", "explore.html?tab=museum",
  "collection.html?type=theme&id=g-sculpture", "glossary.html", "glossary.html?term=바로크", "wallpapers.html", "settings.html", "taste.html",
  "frame.html", "frame.html?list=special:highlights&go=1", "frame.html?list=special:highlights&go=1#list"];
const WIDTHS = [320, 390, 768, 1024, 1440, 1920, 2560];
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".webp": "image/webp", ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/json" };

function measure() {
  const bad = [];
  const shown = (e) => { const s = getComputedStyle(e), r = e.getBoundingClientRect(); return s.visibility !== "hidden" && r.width > 3 && r.height > 3 && !e.closest("[hidden]"); };
  const name = (e) => (e.id ? "#" + e.id : e.tagName.toLowerCase() + "." + String(e.className).trim().split(/\s+/).slice(0, 2).join(".")) + " (" + (e.getAttribute("aria-label") || e.textContent.trim()).slice(0, 14) + ")";
  // 스크롤 상자 안에서 잘려 보이지 않는 부분은 빼고 실제로 보이는 네모만
  const seen = (e) => {
    let { left, top, right, bottom } = e.getBoundingClientRect();
    for (let q = e.parentElement; q && q !== document.body; q = q.parentElement) {
      const s = getComputedStyle(q); if (s.overflowX === "visible" && s.overflowY === "visible") continue;
      const b = q.getBoundingClientRect(); left = Math.max(left, b.left); top = Math.max(top, b.top); right = Math.min(right, b.right); bottom = Math.min(bottom, b.bottom);
    }
    return { left, top, right, bottom };
  };
  const layer = (e) => { for (let q = e; q && q !== document.body; q = q.parentElement) if (/fixed|sticky|absolute/.test(getComputedStyle(q).position)) return q; return null; };
  for (const e of document.querySelectorAll("button, a, .no, .n")) {
    if (!shown(e)) continue;
    const s = getComputedStyle(e), W = e.offsetWidth, H = e.offsetHeight, rad = s.borderTopLeftRadius;
    const round = rad.includes("%") ? parseFloat(rad) >= 50 : parseFloat(rad) >= Math.min(W, H) / 2 - 1;
    const boxed = s.backgroundColor !== "rgba(0, 0, 0, 0)" || parseFloat(s.borderTopWidth) > 0;
    if (round && boxed && e.textContent.trim().length <= 1 && Math.abs(W - H) > 0.6 && Math.max(W, H) / Math.min(W, H) < 1.7) bad.push(`원이 아님 ${W}×${H} ${name(e)}`);
  }
  for (const e of document.querySelectorAll('input[type="checkbox"]')) {
    if (!shown(e)) continue; const s = getComputedStyle(e);
    if (s.appearance !== "none") bad.push(`시스템 기본 체크박스 ${name(e)}`);
    if (e.checked && !["rgb(47, 94, 95)", "rgb(91, 154, 155)", "rgb(127, 193, 190)"].includes(s.backgroundColor)) bad.push(`체크박스 색이 다름 ${s.backgroundColor} ${name(e)}`);
  }
  const els = [...document.querySelectorAll("button, .btn, .chip, input, select, label.toggle, .ocard, .dchip, .cb, h1, h2")].filter((e) => shown(e) && !e.closest("svg, .lauth-slot"));
  const xs = els.map((e) => [e, seen(e), layer(e)]).filter(([, r]) => r.right - r.left > 3 && r.bottom - r.top > 3);
  for (let i = 0; i < xs.length; i++) for (let j = i + 1; j < xs.length; j++) {
    const [a, x, la] = xs[i], [b, y, lb] = xs[j];
    if (la !== lb || a.contains(b) || b.contains(a)) continue;
    if (a.parentElement === b.parentElement && a.closest(".seg, .dseg, .tabs, .initials, .mp-seg, [role=tablist]")) continue;   // 붙여 놓는 것이 모양인 묶음
    const ox = Math.min(x.right, y.right) - Math.max(x.left, y.left), oy = Math.min(x.bottom, y.bottom) - Math.max(x.top, y.top);
    if (ox > 4 && oy > -4 || oy > 4 && ox > -4) bad.push(`붙음·겹침 ${(-Math.min(ox, oy)).toFixed(1)}px ${name(a)} ~ ${name(b)}`);
  }
  if (document.documentElement.scrollWidth > innerWidth) bad.push(`가로 넘침 ${document.documentElement.scrollWidth - innerWidth}px`);
  return bad;
}

(async () => {
  const srv = http.createServer((q, r) => {
    const f = path.join(ROOT, decodeURIComponent(q.url.split("?")[0]));
    if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { r.writeHead(404); return r.end(); }
    r.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" }); fs.createReadStream(f).pipe(r);
  }).listen(0, "127.0.0.1");
  await new Promise((k) => srv.once("listening", k));
  const base = `http://127.0.0.1:${srv.address().port}/`;
  const br = await pw.chromium.launch(process.env.CI ? { channel: "chrome" } : {});
  const jobs = WIDTHS.flatMap((w) => PAGES.map((p) => [w, p])), found = {};
  const add = (k, w) => (found[k] = found[k] || new Set()).add(w);
  await Promise.all(Array.from({ length: 6 }, async () => {
    for (let job; (job = jobs.shift());) {
      const [w, p] = job;
      const cx = await br.newContext({ viewport: { width: w, height: w < 700 ? 740 : Math.round(w * 0.5625) }, isMobile: w < 700, hasTouch: w < 700, serviceWorkers: "block" });
      const pg = await cx.newPage();
      pg.on("pageerror", (e) => add(`${p} · 오류: ${e.message}`, w));
      try {
        await pg.goto(base + p, { waitUntil: "domcontentloaded" });
        if (p.includes("go=1")) await pg.waitForSelector("#player:not([hidden])", { timeout: 20000 });
        await pg.waitForTimeout(2500);
        if (p.endsWith("#list")) { await pg.keyboard.press("l"); await pg.waitForTimeout(600); }
        await pg.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
        for (const m of await pg.evaluate(measure)) add(`${p} · ${m}`, w);
      } catch (e) { add(`${p} · 열지 못함: ${e.message.split("\n")[0]}`, w); }
      await cx.close();
    }
  }));
  await br.close(); srv.close();
  const keys = Object.keys(found);
  keys.forEach((k) => console.log(`❌ ${k} [${[...found[k]].sort((a, b) => a - b).join(", ")}px]`));
  console.log(keys.length ? `\n화면 점검 실패 ${keys.length}건` : `✅ 화면 ${PAGES.length}개 × 폭 ${WIDTHS.length}개: 원형 버튼·간격·체크박스·가로 넘침 모두 정상`);
  process.exit(keys.length ? 1 : 0);
})();
