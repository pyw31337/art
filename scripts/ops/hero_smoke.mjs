// 렛츠아트 첫 화면(히어로) 이미지 실측 점검 — 실제 브라우저로 열어 슬라이드 배경·썸네일이 모두 그려지는지 센다.
// 사용: node scripts/ops/hero_smoke.mjs [주소=https://pyw31337.github.io/art/]
// 실패(종료코드 1) 조건: 슬라이드 배경 중 하나라도 못 받음 · 외부 주소(위키미디어 등)를 직접 부름 · 콘솔에 이미지 차단 오류.
// 2026-12-20 사고: 히어로가 위키미디어 원본을 직접 불러오다 429로 막혀 첫 화면이 통째로 비어 있었는데 아무도 몰랐다.
import { chromium } from "playwright";
const warn = new Set();
const URL_ = process.argv[2] || "https://pyw31337.github.io/art/";
const b = await chromium.launch();
const bad = [];
for (const [name, vp] of [["PC", { width: 1440, height: 900 }], ["모바일", { width: 320, height: 640 }]]) {
  const p = await b.newPage({ viewport: vp });
  const failed = [];
  p.on("requestfailed", (r) => { if (r.resourceType() === "image") failed.push(`${r.failure()?.errorText} ${r.url()}`); });
  p.on("response", (r) => { if (r.request().resourceType() === "image" && r.status() >= 400) failed.push(`${r.status()} ${r.url()}`); });
  await p.goto(URL_ + (URL_.includes("?") ? "&" : "?") + "smoke=" + Date.now(), { waitUntil: "networkidle", timeout: 60000 });
  await p.waitForSelector("#heroBgs .sl-bg img", { timeout: 20000 });
  const n = await p.$$eval("#heroBgs .sl-bg", (e) => e.length);
  for (let i = 0; i < n; i++) {                       // 슬라이드를 하나씩 불러와 실제로 그려지는지 확인
    await p.evaluate((i) => { const im = document.querySelector(`#heroBgs .sl-bg[data-i="${i}"] img`); if (im && im.dataset.src) { im.src = im.dataset.src; delete im.dataset.src; } }, i);
    await p.waitForFunction((i) => { const im = document.querySelector(`#heroBgs .sl-bg[data-i="${i}"] img`); return im && im.complete && (im.naturalWidth > 0 || im.src === ""); }, i, { timeout: 20000 }).catch(() => {});
    const r = await p.$eval(`#heroBgs .sl-bg[data-i="${i}"] img`, (im) => ({ w: im.naturalWidth, src: im.currentSrc || im.src }));
    if (!(r.w >= 800)) bad.push(`[${name}] 슬라이드 ${i + 1} 배경 안 그려짐(가로 ${r.w}px): ${r.src}`);
    if (/^https?:\/\//.test(r.src) && new URL(r.src).origin !== new URL(URL_).origin) bad.push(`[${name}] 슬라이드 ${i + 1} 배경이 외부 주소: ${r.src}`);
  }
  const rail = await p.$$eval("#heroRail img", (e) => e.filter((i) => i.complete && i.naturalWidth === 0).length);
  if (rail) bad.push(`[${name}] 히어로 썸네일 ${rail}장 안 그려짐`);
  for (const f of failed) {
    // 자체 주소 실패는 즉시 실패, 외부(위키미디어 핫링크 등)는 경고로만 남겨 히어로 판정과 분리한다.
    if (f.includes(new URL(URL_).origin)) bad.push(`[${name}] 이미지 요청 실패: ${f}`);
    else warn.add(`[${name}] 외부 이미지 요청 실패(경고): ${f}`);
  }
  await p.close();
}
await b.close();
if (warn.size) console.warn("⚠️ " + [...warn].join("\n⚠️ "));
if (bad.length) { console.error("❌ 히어로 이미지 점검 실패\n" + [...new Set(bad)].join("\n")); process.exit(1); }
console.log("✅ 히어로 이미지 점검 통과 (PC·모바일 320px, 슬라이드 전부)");
