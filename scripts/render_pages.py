"""작품별 정적 상세 페이지(w/<작품ID>.html) 렌더러.

검색엔진·메신저 미리보기(og:image)를 위해 제목·이미지·해설을 HTML 에 바로 넣고,
도슨트(음성·스크립트 포커스)·관련 작품·외부 해설 영상은 assets/app/work.js 가 붙인다.
"""
from __future__ import annotations

import json
from html import escape as h

RIGHTS = {"cc0": "CC0 퍼블릭 도메인", "pd": "퍼블릭 도메인", "curated": "각 미술관 공개 이미지",
          "unverified": "이용조건 확인 중인 외부 디지털 갤러리 자료"}
SOURCES = {"met": "메트로폴리탄 미술관 오픈액세스", "cma": "클리블랜드 미술관 오픈액세스", "aic": "시카고 미술관 오픈액세스",
           "eco": "ECO 디지털 갤러리", "curated": "렛츠아트 큐레이션"}


def work_page(d: dict, theme_names: dict, site: str) -> str:
    title = d.get("title", "")
    artist = d.get("artist", "")
    desc = d.get("caption") or next((b["p"][:150] for b in d.get("body", [])), "") or f"{artist}의 작품"
    url = f"{site}w/{d['id']}.html"
    meta_rows = [("제작", h(str(d.get("year") or ""))), ("재료", h(d.get("medium", ""))), ("크기", h(d.get("dims", "")))]
    if d.get("museum_id"):
        meta_rows.append(("소장", f'<a href="../collection.html?type=museum&amp;id={h(d["museum_id"])}">{h(d.get("museum_name", ""))}</a>'))
    if d.get("themes"):
        meta_rows.append(("주제", ", ".join(f'<a href="../collection.html?type=theme&amp;id={h(t)}">{h(theme_names.get(t, t))}</a>' for t in d["themes"])))
    meta = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in meta_rows if v)
    body = "".join(f"<h2>{h(b['h'])}</h2><p>{h(b['p'])}</p>" for b in d.get("body", []))
    if d.get("wiki_en"):
        body += f'<h2>WIKIPEDIA</h2><p lang="en">{h(d["wiki_en"])}</p>'
    if d.get("desc_en"):
        body += f'<h2>MUSEUM NOTE</h2><p lang="en">{h(d["desc_en"])}</p>'
    if d.get("fun_en"):
        body += f'<h2>DID YOU KNOW</h2><p lang="en">{h(d["fun_en"])}</p>'
    if d.get("palette"):
        body += '<h2>작품의 색</h2><div class="palette">' + "".join(f'<i style="background:{h(c)}" title="{h(c)}"></i>' for c in d["palette"]) + "</div>"
    if not body:
        body = '<p class="faint">아직 해설이 준비되지 않은 작품입니다. 도슨트가 기본 정보를 읽어 드립니다.</p>'
    by = h(artist)
    if d.get("artist_id"):
        by = f'<a href="../collection.html?type=artist&amp;id={h(d["artist_id"])}">{h(artist)}</a>'
        if d.get("artist_en") and d["artist_en"] != artist:
            by += f' <span class="faint">{h(d["artist_en"])}</span>'
    if d.get("kind") == "photo":
        lic = h(d.get("rights", ""))
        if d.get("license_url"):
            lic = f'<a href="{h(d["license_url"])}" target="_blank" rel="noopener">{lic}</a>'
        src = [f"사진: {h(artist)}", lic, h(d.get("source_label", ""))]
    else:
        src = [f"출처: {h(SOURCES.get(d.get('source', ''), d.get('source', '')))}", h(RIGHTS.get(d.get("rights", ""), d.get("rights", "")))]
    if d.get("source_url"):
        src.append(f'<a href="{h(d["source_url"])}" target="_blank" rel="noopener">원문 보기</a>')
    for s in d.get("sources", []):
        src.append(f'<a href="{h(s["u"])}" target="_blank" rel="noopener">{h(s["t"])}</a>')
    ld = {"@context": "https://schema.org", "@type": "VisualArtwork", "name": title, "image": d.get("img"), "url": url,
          "creator": {"@type": "Person", "name": artist} if artist else None, "dateCreated": str(d.get("year") or "") or None,
          "artMedium": d.get("medium") or None, "description": desc}
    ld = {k: v for k, v in ld.items() if v}
    ld_json = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")  # f-string 밖에서 (파이썬 3.11 호환)
    kicker = " · ".join(x for x in [d.get("museum_name", ""), str(d.get("year") or "")] if x)
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<meta name="theme-color" content="#0c0c0d">
<title>{h(title)} · {h(artist)} · 렛츠아트</title>
<meta name="description" content="{h(desc)}">
<link rel="canonical" href="{h(url)}">
<meta property="og:type" content="article"><meta property="og:site_name" content="렛츠아트">
<meta property="og:title" content="{h(title)} — {h(artist)}"><meta property="og:description" content="{h(desc)}">
<meta property="og:image" content="{h(d.get('img', ''))}"><meta property="og:url" content="{h(url)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="manifest" href="../manifest.webmanifest"><link rel="icon" type="image/png" sizes="32x32" href="../assets/icons/favicon-32.png">
<link rel="stylesheet" href="../assets/app/app.css"><link rel="stylesheet" href="../assets/app/work.css">
<script type="application/ld+json">{ld_json}</script>
</head>
<body data-work-id="{h(d['id'])}">
<main class="wrap">
  <div class="w-layout">
    <div class="w-stage" id="stage" role="button" tabindex="0" aria-label="크게 보기">
      <div class="bg" style="background-image:url('{h(d.get('thumb', ''))}')"></div>
      <img id="art" src="{h(d.get('img', ''))}" alt="{h(title)} — {h(artist)}" referrerpolicy="no-referrer" fetchpriority="high">
    </div>
    <article class="w-info">
      <p class="kicker">{h(kicker)}</p>
      <h1>{h(title)}</h1>
      <p class="en">{h(d.get('title_en', ''))}</p>
      <p class="by">{by}</p>
      <div class="w-actions" id="actions"></div>
      <section class="docent" id="docent" hidden aria-label="음성 도슨트"></section>
      <dl class="meta">{meta}</dl>
      <div class="w-body">{body}</div>
      <section class="ext" id="ext" hidden aria-label="외부 해설 콘텐츠"></section>
      <p class="rights">ⓘ {" · ".join(x for x in src if x)}</p>
    </article>
  </div>
  <section class="related" id="related" hidden>
    <div class="section-head"><div><h2 id="relTitle"></h2></div><a class="more" id="relMore" href="#">전체 보기 →</a></div>
    <div class="row cols-6" id="relRow"></div>
  </section>
</main>
<div class="lightbox" id="lightbox" hidden><img id="lbImg" alt=""></div>
<script src="../assets/app/core.js"></script>
<script src="../assets/app/docent.js"></script>
<script src="../assets/app/work.js"></script>
</body>
</html>
"""
