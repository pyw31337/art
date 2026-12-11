"""작품별 정적 상세 페이지(w/<작품ID>.html) 렌더러.

검색엔진·메신저 미리보기(og:image)를 위해 제목·이미지·해설을 HTML 에 바로 넣고,
도슨트(음성·스크립트 포커스)·관련 작품·외부 해설 영상은 assets/app/work.js 가 붙인다.
"""
from __future__ import annotations

import json
import re
from html import escape as h

RIGHTS = {"cc0": "CC0 퍼블릭 도메인", "pd": "퍼블릭 도메인", "open": "공개 라이선스", "kogl": "공공누리", "curated": "각 미술관 공개 이미지",
          "unverified": "외부 디지털 갤러리"}
SOURCES = {"met": "메트로폴리탄 미술관 오픈액세스", "cma": "클리블랜드 미술관 오픈액세스", "aic": "시카고 미술관 오픈액세스",
           "eco": "ECO 디지털 갤러리", "curated": "렛츠아트 큐레이션",
           "nga": "워싱턴 내셔널 갤러리 오픈데이터", "wd": "위키미디어 공용 · 위키데이터",
           "si": "스미소니언 오픈액세스 (CC0)", "eu": "유로피아나", "emu": "e뮤지엄 (국립중앙박물관 운영)"}


def _shorten(text: str, limit: int = 260) -> str:
    """같은 작가의 모든 작품 페이지에 되풀이되던 소개글을 한두 문장으로 줄인다(전문은 작가 페이지에)."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for sep in (". ", "다. ", "。", "! ", "? "):
        i = cut.rfind(sep)
        if i > limit * 0.5:
            return cut[:i + len(sep)].strip()
    return cut.rstrip() + "…"


def visit_block(d: dict) -> str:
    """'실제로 보려면' — 소장처·주소·방문 안내·지도. 소장처를 모르면 직접 찾아볼 공식 검색으로."""
    if d.get("kind") == "photo":
        return ""
    hold = d.get("holding") or {}
    links = []
    if hold:
        if hold.get("visit_url"):
            links.append(("방문 안내 (공식)", hold["visit_url"]))
        elif hold.get("url"):
            links.append(("공식 사이트", hold["url"]))
        if hold.get("maps_url"):
            links.append(("지도에서 보기", hold["maps_url"]))
        if hold.get("wikidata"):
            links.append(("소장 근거 (위키데이터)", hold["wikidata"]))
        if hold.get("record_url"):
            links.append(("e뮤지엄 소장품 기록", hold["record_url"]))
        where = " · ".join(x for x in (hold.get("city", ""), hold.get("address", "")) if x)
        note = {"museum": "이 미술관의 공개 소장품 기록에서 가져왔습니다. 전시 중인지는 방문 전 공식 사이트에서 확인하세요.",
                "wikidata": "위키데이터의 소장 기록입니다. 상설 전시 여부는 소장 기관에 확인하세요.",
                "emuseum": "e뮤지엄(전국 박물관 소장품 통합 서비스)의 소장 기록입니다. 전시 중인지는 방문 전 소장 기관에 확인하세요.",
                "wikipedia": "위키백과 설명에 나온 소장처입니다. 방문 전 소장 기관에 확인하세요."}.get(hold.get("src"), "")
        btns = "".join(f'<a href="{h(u)}" target="_blank" rel="noopener">{h(t)} ↗</a>' for t, u in links)
        # 소장 기록 안내 문구는 화면에 상시 띄우지 않는다(§ UI 규칙) — 소장처 이름의 title 툴팁으로만
        return (f'<section class="visit"><h2>실제로 보려면</h2><p class="where"><b title="{h(note)}">{h(hold.get("name", ""))}</b>'
                f'{f"<span>{h(where)}</span>" if where else ""}</p><div class="visit-links">{btns}</div></section>')
    finds = d.get("find_links") or []
    if not finds:
        return ""
    btns = "".join(f'<a href="{h(x["u"])}" target="_blank" rel="noopener">{h(x["t"])} ↗</a>' for x in finds)
    return ('<section class="visit"><h2>실제로 보려면</h2><p class="where">아직 소장처를 확인하지 못한 작품입니다. 아래 공식 검색에서 찾아볼 수 있어요.</p>'
            f'<div class="visit-links">{btns}</div></section>')


def photo_frame_page(d: dict, site: str) -> str:
    """사진 작품의 상세 주소(w/<작품ID>.html)를 액자모드로 넘기는 작은 페이지.

    사진 3만 8천 장의 정적 상세 페이지가 배포본에서 166MB를 차지해 GitHub Pages 권장 한도(1GB)를
    넘겼다. 사진은 해설·소장처·방문 안내가 없는 그림 한 장이라, 회화처럼 액자모드(frame.html)에서
    보고 상세 페이지는 몇백 바이트짜리 안내로 줄인다(2026-12-12 사용자 지시).
    기존 주소는 그대로 살아 있고, 액자모드가 제목·작가·출처를 함께 보여 준다.
    """
    wid = str(d["id"])
    ref = "work%3A" + wid                  # core.js 의 'work:<작품ID>' 한 점짜리 재생목록
    frame_url = f"../frame.html?list={ref}&go=1"
    frame_attr = frame_url.replace("&", "&amp;")
    title, artist = d.get("title", ""), d.get("artist", "")
    if d.get("credit_links"):              # Unsplash: Photo by <사진가> on <Unsplash>
        a1, a2 = d["credit_links"][0], d["credit_links"][-1]
        credit = (f'Photo by <a href="{h(a1["u"])}" rel="noopener">{h(a1["t"])}</a> '
                  f'on <a href="{h(a2["u"])}" rel="noopener">Unsplash</a>')
    else:
        # 사진은 CC BY·공공누리처럼 표시 의무가 있다 — 액자로 넘어가기 전 화면에도 출처를 남긴다
        credit = " · ".join(x for x in (f"사진: {h(artist)}" if artist else "", h(d.get("rights", "")),
                                         h(d.get("source_label", ""))) if x)
    # 페이지는 넘기는 역할만 한다 — 그림·제목·출처는 액자모드가 보여 준다.
    # 3만 8천 장이 1KB만 늘어도 38MB 라, 주석·새 줄·og 태그 없이 최소로 쓴다.
    return (f"<!DOCTYPE html><html lang=\"ko\"><head><meta charset=\"UTF-8\">"
            f"<title>{h(title)} · {h(artist)} · 렛츠아트</title>"
            f"<meta name=\"robots\" content=\"noindex\">"
            f"<meta http-equiv=\"refresh\" content=\"0;url={frame_attr}\"></head>"
            f"<body style=\"background:#0c0c0d;color:#f3f0ea;padding:24px;font-family:system-ui,sans-serif\">"
            f"<p><a href=\"{frame_attr}\" style=\"color:#93b4ff\">액자모드로 보기</a></p>"
            f"<p style=\"font-size:13px;color:#a8a49c\">{credit}</p></body></html>\n")


def work_page(d: dict, theme_names: dict, site: str) -> str:
    title = d.get("title", "")
    artist = d.get("artist", "")
    desc = d.get("caption") or next((b["p"][:150] for b in d.get("body", [])), "") or f"{artist}의 작품"
    url = f"{site}w/{d['id']}.html"
    meta_rows = [("제작", h(str(d.get("year") or ""))), ("재료", h(d.get("medium", ""))), ("크기", h(d.get("dims", "")))]
    hold = d.get("holding") or {}
    if d.get("museum_id"):
        meta_rows.append(("소장", f'<a href="../collection.html?type=museum&amp;id={h(d["museum_id"])}">{h(hold.get("name") or d.get("museum_name", ""))}</a>'
                                  + (f' <span class="faint">{h(hold["city"])}</span>' if hold.get("city") else "")))
    elif hold.get("name"):
        meta_rows.append(("소장", h(hold["name"]) + (f' <span class="faint">{h(hold["name_en"])}</span>' if hold.get("name_en") and hold["name_en"] != hold["name"] else "")))
    if d.get("themes"):
        meta_rows.append(("주제", ", ".join(f'<a href="../collection.html?type=theme&amp;id={h(t)}">{h(theme_names.get(t, t))}</a>' for t in d["themes"])))
    meta = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in meta_rows if v)
    visit = visit_block(d)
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
        body = ""   # 해설이 없으면 안내 문구를 깔지 않는다(화면은 이미지만 크게 보여준다)
    note = d.get("artist_note")
    if note and note.get("p"):
        # 작가 소개는 같은 작가의 모든 작품이 함께 쓰는 글 → 두 문장만 두고 전문은 작가 페이지로 보낸다
        link = (f' <a href="../collection.html?type=artist&amp;id={h(d["artist_id"])}">작가 소개 전체 보기 →</a>' if d.get("artist_id") else "")
        body += (f'<aside class="artist-note" aria-label="작가에 대하여"><h2>작가에 대하여 · {h(artist)}</h2>'
                 f'<p>{h(_shorten(note["p"]))}</p><p class="faint small">작가 소개 전문은 작가 페이지에 있습니다.{link}</p></aside>')
    # 이용조건 확인 상태(rights=unverified)는 데이터·관리자 화면에만 둔다 — 방문자 화면에는 시스템 안내 문구를 띄우지 않는다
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
        if d.get("credit_links"):  # Unsplash: Photo by <사진가> on <Unsplash> (둘 다 링크)
            a1, a2 = d["credit_links"][0], d["credit_links"][-1]
            src[0] = (f'Photo by <a href="{h(a1["u"])}" target="_blank" rel="noopener">{h(a1["t"])}</a> '
                      f'on <a href="{h(a2["u"])}" target="_blank" rel="noopener">Unsplash</a>')
    else:
        src = [f"출처: {h(SOURCES.get(d.get('source', ''), d.get('source', '')))}", h(RIGHTS.get(d.get("rights", ""), d.get("rights", "")))]
        if d.get("rights") in ("open", "kogl") and d.get("license"):
            # CC BY/BY-SA 사진 파일·공공누리: 라이선스·제공처 표시 의무
            lic = h(re.sub(r"^KOGL Type (\d)$", r"공공누리 제\1유형", d["license"]))
            if d.get("license_url"):
                lic = f'<a href="{h(d["license_url"])}" target="_blank" rel="noopener">{lic}</a>'
            src[1] = f"이미지 {lic}" + (f" · {h(d['credit'])}" if d.get("credit") else "")
        if d.get("image_page"):
            src.append(f'<a href="{h(d["image_page"])}" target="_blank" rel="noopener">원본 이미지</a>')
    if d.get("source_url"):
        src.append(f'<a href="{h(d["source_url"])}" target="_blank" rel="noopener">원문 보기</a>')
    for s in d.get("sources", []):
        src.append(f'<a href="{h(s["u"])}" target="_blank" rel="noopener">{h(s["t"])}</a>')
    src_txt = " · ".join(x for x in src if x)
    if d.get("kind") == "photo":
        rights_line = f'<p class="rights">ⓘ {src_txt}</p>'  # CC BY·공공누리: 표시 의무가 있어 접지 않는다
    else:
        # 출처·이용조건은 화면에 상시 띄우지 않고 접어 둔다(§ LDS: 근거·출처는 접힘으로)
        rights_line = f'<details class="rights-acc"><summary>ⓘ 출처·이용조건</summary><p>{src_txt}</p></details>'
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
      {('<span class="ref-tip" title="공식 한글명이 아닌 기계 번역입니다: ' + h(d['title_ko_ref']) + '">ⓘ 기계 번역</span>') if d.get('title_ko_ref') else ''}
      <p class="by">{by}</p>
      <div class="w-actions" id="actions"></div>
      <section class="docent" id="docent" hidden aria-label="음성 도슨트"></section>
      <dl class="meta">{meta}</dl>
      {visit}
      <div class="w-body">{body}</div>
      <section class="ext" id="ext" hidden aria-label="외부 해설 콘텐츠"></section>
      {rights_line}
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
