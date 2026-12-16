#!/usr/bin/env python3
"""
위키데이터·위키백과로 작품/작가 해설을 보강한다 (도슨트 내용 확충용).

  - 작품: 미술관 객체 ID 로 위키데이터 항목을 정확히 찾는다 (추측 매칭 없음)
      Met  → P3634 (Metropolitan Museum of Art object ID)
      AIC  → P4610 (Art Institute of Chicago artwork ID)
      CMA  → P11110 (Cleveland Museum of Art ID)
    한국어 제목이 있는 큐레이션·ECO 작품은 같은 제목의 한국어 위키백과 문서가 있고,
    본문에 작가 이름이 나올 때만 채택한다.
  - 작가: 한국어 이름 → 한국어 위키백과, 없으면 영어 이름 → 영어 위키백과(+한국어 문서 연결).
    본문에 화가/미술/painter 등 미술 관련 단어가 있을 때만 채택한다.

결과: data/enrich/wiki_works.json, data/enrich/wiki_artists.json
      못 찾은 항목은 data/enrich/wiki_misses.json 에 기록하고 30일 뒤 다시 시도한다.
위키백과 본문은 CC BY-SA 4.0 — 화면에 출처와 링크를 표시한다.

  python3 scripts/enrich/wiki_enrich.py --works 600 --artists 150
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402

OUT = ROOT / "data" / "enrich"
UA = "LetsArt-Enrich/2.0 (+https://github.com/pyw31337/art)"
PROPS = {"met": "P3634", "aic": "P4610", "cma": "P11110"}
ART_WORDS = re.compile(r"화가|미술|조각|판화|회화|painter|artist|sculptor|printmaker|draughtsman|illustrator|photographer", re.I)


def get(url: str, data: bytes | None = None, accept="application/json", tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001 - 위키미디어 과부하(429/5xx)는 기다렸다 재시도
            last = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url[:80]}… {last}")


def sparql(q: str) -> list[dict]:
    data = urllib.parse.urlencode({"query": q}).encode()
    r = get("https://query.wikidata.org/sparql", data=data, accept="application/sparql-results+json")
    time.sleep(1.5)
    return r["results"]["bindings"]


def extracts(lang: str, titles: list[str], with_ko_link=False) -> dict[str, dict]:
    """제목 → {title, extract, url, ko_title?}. 20개씩 묶어 요청."""
    out = {}
    for i in range(0, len(titles), 20):
        chunk = titles[i:i + 20]
        q = {"action": "query", "format": "json", "formatversion": "2", "redirects": "1", "prop": "extracts|info",
             "inprop": "url", "exintro": "1", "explaintext": "1", "exlimit": "20", "titles": "|".join(chunk), "maxlag": "5"}
        if with_ko_link:
            q["prop"] += "|langlinks"
            q["lllang"] = "ko"
            q["lllimit"] = "max"
        r = get(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q))
        norm = {n["from"]: n["to"] for n in (r.get("query", {}).get("normalized") or [])}
        redir = {n["from"]: n["to"] for n in (r.get("query", {}).get("redirects") or [])}
        pages = {p["title"]: p for p in r.get("query", {}).get("pages", []) if not p.get("missing")}
        for t in chunk:
            t2 = norm.get(t, t)
            t2 = redir.get(t2, t2)
            p = pages.get(t2)
            if p and p.get("extract") and "동음이의" not in p["extract"][:80] and "may refer to" not in p["extract"][:200]:
                out[t] = {"title": p["title"], "extract": p["extract"].strip(), "url": p.get("fullurl")}
                if with_ko_link and p.get("langlinks"):
                    out[t]["ko_title"] = p["langlinks"][0]["title"]
        time.sleep(0.5)
    return out


def recently_missed(misses: dict, key: str) -> bool:
    t = misses.get(key)
    return bool(t) and t > (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()


def enrich_works(cat: dict, budget: int, works: dict, misses: dict):
    todo = [w for w in cat if w not in works and not recently_missed(misses, w)]
    by_src = {"met": [], "aic": [], "cma": []}
    key2wid = {}
    for wid in todo:
        src, _, oid = wid.partition("_")
        if src == "cma":
            # 위키데이터 P11110 은 클리블랜드 소장번호(예: 1932.313)를 쓴다
            rec = cat[wid]
            oid = rec.get("accession") or (re.search(r"clevelandart\.org/([^/]+)/", rec.get("remote_image_url") or "") or [None, None])[1]
        if src in PROPS and oid:
            by_src[src].append(oid)
            key2wid[(src, oid)] = wid
    used = 0
    for src, oids in by_src.items():
        for i in range(0, len(oids), 200):
            if used >= budget:
                return
            chunk = oids[i:i + 200]
            used += len(chunk)
            vals = " ".join(f'"{o}"' for o in chunk)
            rows = sparql(f"""SELECT ?id ?item ?koLabel ?ko ?en WHERE {{
              VALUES ?id {{ {vals} }} ?item wdt:{PROPS[src]} ?id .
              OPTIONAL {{ ?item rdfs:label ?koLabel FILTER(LANG(?koLabel)="ko") }}
              OPTIONAL {{ ?ko schema:about ?item ; schema:isPartOf <https://ko.wikipedia.org/> }}
              OPTIONAL {{ ?en schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> }} }}""")
            found = {}
            for b in rows:
                oid = b["id"]["value"]
                f = found.setdefault(oid, {"qid": b["item"]["value"].rsplit("/", 1)[-1]})
                if "koLabel" in b:
                    f["ko_label"] = b["koLabel"]["value"]
                for lang in ("ko", "en"):
                    if lang in b:
                        f[lang + "_title"] = urllib.parse.unquote(b[lang]["value"].rsplit("/wiki/", 1)[-1]).replace("_", " ")
            ko = extracts("ko", [f["ko_title"] for f in found.values() if f.get("ko_title")])
            en = extracts("en", [f["en_title"] for f in found.values() if f.get("en_title") and not f.get("ko_title")])
            for oid in chunk:
                wid = key2wid[(src, oid)]
                f = found.get(oid)
                if not f:
                    misses[wid] = catalog.now_iso()
                    continue
                rec = {"qid": f["qid"]}
                if f.get("ko_label"):
                    rec["ko_label"] = f["ko_label"]
                if f.get("ko_title") in ko:
                    rec["ko"] = ko[f["ko_title"]]
                if f.get("en_title") in en:
                    rec["en"] = en[f["en_title"]]
                works[wid] = rec
            print(f"  [works/{src}] {i + len(chunk)}/{len(oids)} · 위키데이터 {len(found)} · 한국어 문서 {len(ko)} · 영어 문서 {len(en)}")


def enrich_titled_works(cat_ko: list[tuple[str, str, str]], budget: int, works: dict, misses: dict):
    """한국어 제목 작품: 같은 제목의 한국어 위키백과 문서 + 본문에 작가 이름이 있을 때만 채택."""
    todo = [(w, t, a) for w, t, a in cat_ko if w not in works and not recently_missed(misses, w)][:budget]
    titles = sorted({t for _, t, _ in todo})
    ex = extracts("ko", titles)
    for wid, t, artist in todo:
        e = ex.get(t)
        surname_ok = e and artist and any(part in e["extract"] for part in artist.split() if len(part) >= 2)
        if surname_ok:
            works[wid] = {"ko": e, "matched_by": "title"}
        else:
            misses[wid] = catalog.now_iso()
    print(f"  [works/한국어 제목] {len(todo)}점 확인 · 채택 {sum(1 for w, _, _ in todo if w in works)}")


def enrich_artists(artists: list[tuple[str, str, str]], budget: int, out: dict, misses: dict):
    todo = [x for x in artists if x[0] not in out and not recently_missed(misses, "artist:" + x[0])][:budget]
    ko_names = [ko for _, ko, _ in todo if re.search(r"[가-힣]", ko or "")]
    ko = extracts("ko", ko_names)
    en_names = [en for aid, k, en in todo if en and not (k in ko and ART_WORDS.search(ko[k]["extract"]))]
    en = extracts("en", en_names, with_ko_link=True)
    ko2 = extracts("ko", [v["ko_title"] for v in en.values() if v.get("ko_title")])
    for aid, k, e in todo:
        rec = {}
        if k in ko and ART_WORDS.search(ko[k]["extract"]):
            rec["ko"] = ko[k]
        if e in en and ART_WORDS.search(en[e]["extract"]):
            rec["en"] = en[e]
            kt = en[e].get("ko_title")
            if kt in ko2 and "ko" not in rec:
                rec["ko"] = ko2[kt]
        if rec:
            out[aid] = rec
        else:
            misses["artist:" + aid] = catalog.now_iso()
    print(f"  [artists] {len(todo)}명 확인 · 채택 {sum(1 for a, _, _ in todo if a in out)}")


def enrich_portraits(out: dict, budget: int):
    """작가 위키백과 문서의 대표 이미지(대개 초상화·자화상·사진) → 컬렉션 히어로 배경용.
    영어 문서를 먼저, 없으면 한국어 문서. 원본은 위키미디어 CDN 에서 바로 보여준다(1600px 썸네일). 없으면 {} 로 기록해 다시 묻지 않는다."""
    todo = [(aid, rec) for aid, rec in out.items() if "portrait" not in rec and (rec.get("en") or rec.get("ko"))][:budget]
    for lang in ("en", "ko"):
        batch = [(aid, urllib.parse.unquote(rec[lang]["url"].rsplit("/wiki/", 1)[-1]).replace("_", " "))
                 for aid, rec in todo if rec.get(lang, {}).get("url") and "portrait" not in rec]
        for i in range(0, len(batch), 40):
            chunk = batch[i:i + 40]
            q = {"action": "query", "format": "json", "formatversion": "2", "redirects": "1", "prop": "pageimages",
                 "piprop": "original|thumbnail|name", "pithumbsize": "1600", "pilicense": "free", "titles": "|".join(t for _, t in chunk), "maxlag": "5"}
            r = get(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q))
            alias = {n["from"]: n["to"] for k in ("normalized", "redirects") for n in (r.get("query", {}).get(k) or [])}
            pages = {p["title"]: p for p in r.get("query", {}).get("pages", [])}
            for aid, t in chunk:
                t2 = alias.get(alias.get(t, t), alias.get(t, t))
                pg = pages.get(t2) or {}
                th, org = pg.get("thumbnail") or {}, pg.get("original") or {}
                # 너무 작거나 아이콘(svg) 같은 이미지는 쓰지 않는다
                if th.get("source") and not str(pg.get("pageimage", "")).lower().endswith(".svg") and max(org.get("width", 0), org.get("height", 0)) >= 500:
                    out[aid]["portrait"] = {"img": th["source"], "w": th.get("width"), "h": th.get("height"),
                                            "file": pg.get("pageimage"), "ow": org.get("width"), "oh": org.get("height")}
            time.sleep(0.5)
    for aid, rec in todo:
        rec.setdefault("portrait", {})
    print(f"  [portraits] {len(todo)}명 확인 · 초상 {sum(1 for _, r in todo if r.get('portrait'))}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--works", type=int, default=600, help="미술관 ID 로 조회할 작품 수 상한")
    ap.add_argument("--titled", type=int, default=300, help="한국어 제목으로 조회할 작품 수 상한")
    ap.add_argument("--artists", type=int, default=150)
    ap.add_argument("--portraits", type=int, default=800, help="초상화(위키백과 대표 이미지)를 찾을 작가 수 상한")
    a = ap.parse_args()

    works = catalog.load_json(OUT / "wiki_works.json", {}) or {}
    artists = catalog.load_json(OUT / "wiki_artists.json", {}) or {}
    misses = catalog.load_json(OUT / "wiki_misses.json", {}) or {}
    cat = catalog.load_catalog()
    try:
        enrich_works(cat, a.works, works, misses)
    except RuntimeError as e:
        print("  ! 위키데이터 조회 중단:", e, file=sys.stderr)

    # 한국어 제목 작품 & 작가 목록은 빌드 결과(data/v2)에서 가져온다
    from lib.search_index import load_rows  # 검색 인덱스(명화) → [id, title, title_en, artist, …]
    titled = [(r[0], r[1], r[3]) for r in load_rows(ROOT, ("paintings",)) if re.search(r"[가-힣]", r[1] or "") and not r[0].startswith(("met_", "aic_", "cma_"))]
    facets = catalog.load_json(ROOT / "data/v2/facets.json", {"artists": []}) or {"artists": []}
    alist = [(x["id"], x["name"], x.get("name_en") or (x["name"] if not re.search(r"[가-힣]", x["name"]) else "")) for x in facets["artists"]]
    try:
        enrich_titled_works(titled, a.titled, works, misses)
        enrich_artists(alist, a.artists, artists, misses)
        enrich_portraits(artists, a.portraits)
    except RuntimeError as e:
        print("  ! 위키백과 조회 중단:", e, file=sys.stderr)

    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in (("wiki_works.json", works), ("wiki_artists.json", artists), ("wiki_misses.json", misses)):
        (OUT / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(f"누적: 작품 {len(works):,} (한국어 {sum(1 for v in works.values() if 'ko' in v):,}) · 작가 {len(artists):,} (한국어 {sum(1 for v in artists.values() if 'ko' in v):,})")


if __name__ == "__main__":
    main()
