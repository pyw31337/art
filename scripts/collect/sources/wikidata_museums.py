"""
세계 미술관 수집기 — 위키데이터(소장처 P195)로 미술관별 회화 목록을 받고,
위키미디어 공용의 원화 사진(퍼블릭 도메인)으로 보여준다. 키 불필요.

- 미술관 목록: config/open_museums.json (id, qids, 이름, 도시, cap)
- 유명한 작품부터: 위키백과 언어판 수(sitelinks)가 많은 순
- 저작권: 작가 사망 1955년 이전(사후 70년 경과) 또는 작가 미상·1900년 이전 제작 + 공용 파일 라이선스가 퍼블릭 도메인/CC0
- 검색·테마용 주제어: 그려진 대상(P180 depicts)·장르(P136)를 한/영으로 함께 저장
"""
from __future__ import annotations

import json
import html
import re
import time
from pathlib import Path

from .common import NC_ND, OPEN_LICENSE, PD_LICENSE, commons_info, now_iso, sized, sparql, year_of

ROOT = Path(__file__).resolve().parents[3]
CFG = ROOT / "config" / "open_museums.json"
PD_DEATH_BEFORE = 1956   # 2026년 기준 사후 70년
ANON_BEFORE = 1900

LIST_Q = """SELECT ?p ?img ?sl ?cr ?dd ?inc WHERE {
  VALUES ?c { %s }
  ?p wdt:P195 ?c; wdt:P31 wd:Q3305213; wdt:P18 ?img; wikibase:sitelinks ?sl .
  OPTIONAL { ?p wdt:P170 ?cr . OPTIONAL { ?cr wdt:P570 ?dd } }
  OPTIONAL { ?p wdt:P571 ?inc }
}"""

LABEL_Q = """SELECT ?p ?en ?ko ?cr ?cren ?crko ?inc ?h ?w WHERE {
  VALUES ?p { %s }
  OPTIONAL { ?p rdfs:label ?en FILTER(LANG(?en)="en") }
  OPTIONAL { ?p rdfs:label ?ko FILTER(LANG(?ko)="ko") }
  OPTIONAL { ?p wdt:P170 ?cr . OPTIONAL { ?cr rdfs:label ?cren FILTER(LANG(?cren)="en") } OPTIONAL { ?cr rdfs:label ?crko FILTER(LANG(?crko)="ko") } }
  OPTIONAL { ?p wdt:P571 ?inc }
  OPTIONAL { ?p wdt:P2048 ?h } OPTIONAL { ?p wdt:P2049 ?w }
}"""

TAG_Q = """SELECT ?p ?kind ?en ?ko WHERE {
  VALUES ?p { %s }
  { ?p wdt:P180 ?x . BIND("d" AS ?kind) } UNION { ?p wdt:P136 ?x . BIND("g" AS ?kind) }
  UNION { ?p wdt:P135 ?x . BIND("m" AS ?kind) } UNION { ?p wdt:P186 ?x . BIND("t" AS ?kind) }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". ?x rdfs:label ?en . }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "ko". ?x rdfs:label ?ko . }
}"""


def load_cfg() -> list[dict]:
    try:
        return json.loads(CFG.read_text(encoding="utf-8")).get("museums", [])
    except (OSError, ValueError):
        return []


def candidates(m: dict) -> list[dict]:
    qids = m.get("qids") or []
    if not qids:
        # open_museums.json 의 명소형 항목(예: 산세베로 예배당)은 위키데이터 qid 없이 이름만 두기도 한다.
        # 예전에는 m["qids"] 가 KeyError 로 터져 WD 수집 전체가 실패했다(2026-12-11 실행).
        return []
    rows = sparql(LIST_Q % " ".join("wd:" + q for q in qids))
    by: dict[str, dict] = {}
    for r in rows:
        qid = r["p"].rsplit("/", 1)[-1]
        c = by.setdefault(qid, {"qid": qid, "img": r["img"], "sl": int(r.get("sl") or 0), "deaths": [], "anon": True, "inc": None})
        if r.get("cr"):
            c["anon"] = False
            if r.get("dd"):
                c["deaths"].append(year_of(r["dd"]))
        if r.get("inc"):
            c["inc"] = year_of(r["inc"])
    out = []
    for c in by.values():
        deaths = [d for d in c["deaths"] if d is not None]
        if deaths and max(deaths) < PD_DEATH_BEFORE:
            out.append(c)
        elif not deaths and c["inc"] is not None and c["inc"] < ANON_BEFORE:
            out.append(c)  # 작가 미상(또는 사망 연도 미상)이지만 1900년 이전 작품
    out.sort(key=lambda c: -c["sl"])
    return out


def details(qids: list[str]) -> dict[str, dict]:
    vals = " ".join("wd:" + q for q in qids)
    info: dict[str, dict] = {q: {"depicts": {}, "genre": {}, "move": {}, "mat": {}} for q in qids}
    for r in sparql(LABEL_Q % vals):
        d = info[r["p"].rsplit("/", 1)[-1]]
        for k_src, k in (("en", "en"), ("ko", "ko"), ("cren", "cren"), ("crko", "crko"), ("inc", "inc"), ("h", "h"), ("w", "w")):
            if r.get(k_src) and not d.get(k):
                d[k] = r[k_src]
    time.sleep(0.5)
    kinds = {"d": "depicts", "g": "genre", "m": "move", "t": "mat"}
    for r in sparql(TAG_Q % vals):
        d = info[r["p"].rsplit("/", 1)[-1]]
        en, ko = r.get("en") or "", r.get("ko") or ""
        en = "" if re.fullmatch(r"Q\d+", en) else en   # 라벨 서비스는 이름이 없으면 Q번호를 돌려준다
        ko = "" if re.fullmatch(r"Q\d+", ko) else ko
        if en or ko:
            if not TAG_BLOCK.search(en + " " + ko):
                d[kinds[r["kind"]]][en or ko] = ko
    time.sleep(0.5)
    return info


# 검색·테마 주제어에서 뺄 노골적인 신체·성적 표현 (작품은 그대로 두고 태그만 뺀다)
TAG_BLOCK = re.compile(r"mastur|nipple|breast|genital|penis|vulva|pubic|navel|buttock|sexual|erotic|자위|유두|유방|성기|음부|배꼽|엉덩이", re.I)


def clean_title(s: str) -> str:
    """위키데이터 레이블에는 HTML 숫자 엔티티가 섞인 경우가 있다.
    예: Q27980514의 영어 레이블이 `Vulcan &#32; and&#32; Maia` — 그대로 쓰면 화면에 `&#32;`가 보인다.
    """
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


def collect(cursor: dict, budget: int, known: set, per_museum: int | None = None, only: set | None = None,
            max_seconds: float | None = None, log=print) -> tuple[list, dict]:
    """max_seconds 가 있으면 그 시간을 넘기지 않고, 지금까지 모은 작품과 커서(미술관별 누적)를 돌려준다.

    미술관 하나가 끝날 때마다 count/idx 를 저장하므로, 잘려도 다음 실행이 같은 자리에서 이어간다.
    """
    import time as _t
    deadline = (_t.time() + max_seconds) if max_seconds else None
    museums = [m for m in load_cfg() if not only or m["id"] in only]
    if not museums:
        return [], cursor
    start = int(cursor.get("idx", 0)) % len(museums)
    order = museums[start:] + museums[:start]
    out: list[dict] = []
    # 시간·예산 때문에 첫 미술관에서 바로 멈춰도 다음 실행이 그 미술관부터 시작하게 (idx = last + 1)
    last = (start - 1) % len(museums)
    for n, m in enumerate(order):
        if len(out) >= budget:
            break
        if deadline and _t.time() > deadline:
            log(f"  [wd] 시간 배분 소진 — {m['id']} 부터 다음 실행에서 이어감")
            break
        last = (start + n) % len(museums)
        # 첫 대량 수집은 cap(기본 400점), 매일 증분은 max(기본 3,000점)까지 유명한 작품부터 조금씩 더 깊게
        cap = int(m.get("cap") or 400) if per_museum is None or per_museum >= 100 else int(m.get("max") or 3000)
        mine = int((cursor.get("count") or {}).get(m["id"], 0))
        room = min(cap - mine, budget - len(out), per_museum or 10 ** 9)
        if room <= 0 or (cursor.get("exhausted") or {}).get(m["id"]) == mine:
            continue
        try:
            cands = candidates(m)
        except RuntimeError as e:
            log(f"  ! {m['id']} 목록 실패: {e}")
            continue
        todo = [c for c in cands if "wd_" + c["qid"] not in known][: max(0, room) * 2]  # 라이선스·크기에서 빠질 몫까지
        if not todo:
            cursor.setdefault("exhausted", {})[m["id"]] = mine  # 후보를 다 봤다 (다음 증분 때 건너뜀)
            continue
        got = 0
        for i in range(0, len(todo), 120):
            if got >= room:
                break
            if deadline and _t.time() > deadline:
                break
            chunk = todo[i:i + 120]
            try:
                det = details([c["qid"] for c in chunk])
            except RuntimeError as e:
                log(f"  ! {m['id']} 상세 실패: {e}")
                continue
            files = [c["img"].rsplit("/", 1)[-1] for c in chunk]
            import urllib.parse as _u
            files = [_u.unquote(f).replace("_", " ") for f in files]
            ci = commons_info(files, 1920)
            for c, f in zip(chunk, files):
                if got >= room:
                    break
                im = ci.get(f)
                lic = im.get("license") or "" if im else ""
                if not im or NC_ND.search(lic) or not OPEN_LICENSE.search(lic):
                    continue  # 원화는 퍼블릭 도메인 — 사진 파일이 PD/CC0 이거나, 출처 표시 조건의 CC BY/BY-SA (예: 벨베데레 공개 이미지)
                if (im.get("w") or 0) < 900 and (im.get("h") or 0) < 900:
                    continue  # 너무 작은 원화 사진은 액자에서 흐리다
                d = det.get(c["qid"]) or {}
                title_en = clean_title(d.get("en") or "")
                title_ko = clean_title(d.get("ko") or "")
                if not (title_en or title_ko) or re.fullmatch(r"Q\d+", title_en or title_ko):
                    continue
                year = year_of(d.get("inc"))
                dims = ""
                try:
                    if d.get("h") and d.get("w"):
                        dims = f"{float(d['h']):g} × {float(d['w']):g} cm"
                except ValueError:
                    dims = ""
                big = im["thumburl"] if (im.get("w") or 0) > 1920 else im["url"]
                if im.get("mime") == "image/tiff":
                    big = im["thumburl"]
                rec = {
                    "id": "wd_" + c["qid"], "museum": f"{m['name']} ({m.get('name_en') or ''})", "museum_en": m.get("name_en") or "",
                    "museum_id": m["id"], "source": "Wikidata · Wikimedia Commons", "is_public_domain": True,
                    "harvested_at": now_iso(),
                    "title": title_ko or title_en, "title_en": title_en if title_ko else "",
                    "artist": clean_title(d.get("crko") or d.get("cren") or "") or "작가 미상",
                    "artist_en": clean_title(d.get("cren") or "") or "Unknown",
                    "year": str(year) if year is not None else "", "dimensions": dims,
                    "medium": ", ".join(list(d.get("mat", {}).keys())[:3]),
                    "classification": "Painting", "department": "Paintings",
                    "style": ", ".join(list(d.get("move", {}).keys())[:2]),
                    "genre_wd": [k for k in d.get("genre", {}).keys()][:4],
                    "subjects": list(d.get("depicts", {}).keys())[:24],
                    "subjects_ko": [v for v in d.get("depicts", {}).values() if v][:24] + [v for v in d.get("genre", {}).values() if v][:4],
                    "remote_image_url": big, "remote_thumb_url": sized(im["thumburl"], 500) if (im.get("w") or 0) > 500 else im["url"],
                    "width": im.get("w"), "height": im.get("h"),
                    "license": "Public Domain" if PD_LICENSE.search(lic) else lic, "license_detail": lic,
                    "credit": None if PD_LICENSE.search(lic) else (im.get("artist") or m.get("name_en")),
                    "license_url": None if PD_LICENSE.search(lic) else im.get("license_url"),
                    "source_url": f"https://www.wikidata.org/wiki/{c['qid']}", "image_page": im.get("page"),
                    "qid": c["qid"], "fame": c["sl"],
                }
                rec = {k: v for k, v in rec.items() if v not in (None, "", [])}
                out.append(rec)
                known.add(rec["id"])
                got += 1
        cursor.setdefault("count", {})[m["id"]] = mine + got
        log(f"  [wd/{m['id']}] +{got} (후보 {len(cands)}, 누적 {mine + got}/{cap})")
    cursor["idx"] = (last + 1) % len(museums)
    cursor.pop("mus_of", None)
    return out, cursor
