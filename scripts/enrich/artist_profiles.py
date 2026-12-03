#!/usr/bin/env python3
"""
작가 프로필 수집 — 작가 페이지의 '삶과 예술' 섹션과 초상(썸네일)을 채운다.

출처 (모두 자유 라이선스·공개 데이터)
  1) 위키데이터: 생몰 연월일·출생지·사망지·국적·사조·장르·스승·제자·영향·대표작·초상(P18)·서명(P109)
     → 작가 ID 가 없으면 이름(한국어·영어)으로 찾고, '사람이면서 예술 관련 직업'인 항목만 채택
  2) 위키백과 본문 (한국어 우선, 없으면 영어): 생애·작품 세계·평가 같은 절(section)을 그대로 나눠 저장
     → 각주·참고 문헌·외부 링크 같은 절은 버린다. 절마다 앞부분 1,200자까지.

  결과: data/enrich/artist_profiles.json  {작가ID: {qid, facts, p18, sig, wiki: {lang, title, url, sections:[{h, t}]}, fetched}}
  python3 scripts/enrich/artist_profiles.py --facts 900 --wiki 300
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402

OUT = ROOT / "data/enrich/artist_profiles.json"
UA = "LetsArt-Enrich/2.0 (+https://github.com/pyw31337/art)"
DROP = re.compile(r"각주|참고|출처|외부 링크|같이 보기|함께 보기|읽을거리|관련 항목|갤러리|작품 목록|주석|References|Notes|See also|External links|Further reading|"
                  r"Bibliography|Sources|Citations|Gallery|List of works|Footnotes", re.I)


def http_json(url: str, data: bytes | None = None, tries: int = 4) -> dict:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "application/json, application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print(f"  재시도 ({str(e)[:80]})", file=sys.stderr)
            time.sleep(10 * (i + 1))
    raise RuntimeError(url[:80])


def sparql(q: str) -> list[dict]:
    return http_json("https://query.wikidata.org/sparql", urllib.parse.urlencode({"query": q, "format": "json"}).encode())["results"]["bindings"]


def val(b: dict, k: str) -> str:
    return (b.get(k) or {}).get("value", "")


# ------------------------------------------------------------------ 1) 작가 QID
def _norm(n: str) -> str:
    import unicodedata
    n = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode() if not re.search(r"[가-힣]", n or "") else (n or "")
    n = re.sub(r"\s*\(.*?\)", "", n).lower()
    return re.sub(r"[^a-z0-9가-힣]+", "", n)


def find_qids(people: list[tuple[str, str]]) -> dict[str, str]:
    """[(작가ID, 이름)] → 위키데이터 검색(SPARQL 안에서) 후보 중
    - 사람(Q5)이고 직업이 화가·판화가·조각가·삽화가·제도사·세밀화가·판각가·사진가·서예가 갈래이며
    - 라벨이나 별칭이 우리 이름과 글자 그대로 같은 것 (동명이인 배우·가수가 섞이지 않게)"""
    out = {}
    for aid, name in people:
        lang = "ko" if re.search(r"[가-힣]", name) else "en"
        q = f"""SELECT ?item ?ord (GROUP_CONCAT(DISTINCT ?lab; separator="|") AS ?labs) WHERE {{
          SERVICE wikibase:mwapi {{ bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "EntitySearch";
            mwapi:search "{name.replace('"', '')}"; mwapi:language "{lang}". ?item wikibase:apiOutputItem mwapi:item. ?ord wikibase:apiOrdinal true. }}
          ?item wdt:P31 wd:Q5 ; wdt:P106 ?occ .
          VALUES ?kind {{ wd:Q1028181 wd:Q11569986 wd:Q1281618 wd:Q644687 wd:Q15296811 wd:Q2442960 wd:Q329439 wd:Q33231 wd:Q3303330 }}
          ?occ wdt:P279* ?kind .
          {{ ?item rdfs:label ?lab }} UNION {{ ?item skos:altLabel ?lab }}
          FILTER(LANG(?lab) IN ("en", "ko", "fr", "de", "it", "es", "nl", "ja"))
        }} GROUP BY ?item ?ord ORDER BY ?ord LIMIT 5"""
        try:
            rows = sparql(q)
        except RuntimeError:
            continue
        want = _norm(name)
        for r in rows:
            if want and want in {_norm(x) for x in val(r, "labs").split("|")}:
                out[aid] = val(r, "item").rsplit("/", 1)[-1]
                break
        time.sleep(0.6)
    return out


# ------------------------------------------------------------------ 2) 위키데이터 사실
FACTS_Q = """SELECT ?a ?birth ?death ?bpKo ?bpEn ?dpKo ?dpEn ?bpCoord ?dpCoord ?img ?sig ?koTitle ?enTitle
  (GROUP_CONCAT(DISTINCT ?natL; separator="|") AS ?nat) (GROUP_CONCAT(DISTINCT ?movL; separator="|") AS ?mov)
  (GROUP_CONCAT(DISTINCT ?genL; separator="|") AS ?gen) (GROUP_CONCAT(DISTINCT ?teaL; separator="|") AS ?tea)
  (GROUP_CONCAT(DISTINCT ?stuL; separator="|") AS ?stu) (GROUP_CONCAT(DISTINCT ?infL; separator="|") AS ?inf)
  (GROUP_CONCAT(DISTINCT ?notL; separator="|") AS ?nots) (GROUP_CONCAT(DISTINCT ?occL; separator="|") AS ?occ)
WHERE {
  VALUES ?a { %s }
  OPTIONAL { ?a wdt:P569 ?birth } OPTIONAL { ?a wdt:P570 ?death }
  OPTIONAL { ?a wdt:P19 ?bp . OPTIONAL { ?bp rdfs:label ?bpKo FILTER(LANG(?bpKo)="ko") } OPTIONAL { ?bp rdfs:label ?bpEn FILTER(LANG(?bpEn)="en") } OPTIONAL { ?bp wdt:P625 ?bpCoord } }
  OPTIONAL { ?a wdt:P20 ?dp . OPTIONAL { ?dp rdfs:label ?dpKo FILTER(LANG(?dpKo)="ko") } OPTIONAL { ?dp rdfs:label ?dpEn FILTER(LANG(?dpEn)="en") } OPTIONAL { ?dp wdt:P625 ?dpCoord } }
  OPTIONAL { ?a wdt:P18 ?img } OPTIONAL { ?a wdt:P109 ?sig }
  OPTIONAL { ?ko schema:about ?a ; schema:isPartOf <https://ko.wikipedia.org/> ; schema:name ?koTitle }
  OPTIONAL { ?en schema:about ?a ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?enTitle }
  OPTIONAL { ?a wdt:P27 ?nat_ . ?nat_ rdfs:label ?natL FILTER(LANG(?natL) IN ("ko")) }
  OPTIONAL { ?a wdt:P135 ?mov_ . ?mov_ rdfs:label ?movL FILTER(LANG(?movL) IN ("ko")) }
  OPTIONAL { ?a wdt:P136 ?gen_ . ?gen_ rdfs:label ?genL FILTER(LANG(?genL) IN ("ko")) }
  OPTIONAL { ?a wdt:P1066 ?tea_ . ?tea_ rdfs:label ?teaL FILTER(LANG(?teaL) IN ("ko")) }
  OPTIONAL { ?a wdt:P802 ?stu_ . ?stu_ rdfs:label ?stuL FILTER(LANG(?stuL) IN ("ko")) }
  OPTIONAL { ?a wdt:P737 ?inf_ . ?inf_ rdfs:label ?infL FILTER(LANG(?infL) IN ("ko")) }
  OPTIONAL { ?a wdt:P800 ?not_ . ?not_ rdfs:label ?notL FILTER(LANG(?notL) IN ("ko")) }
  OPTIONAL { ?a wdt:P106 ?occ_ . ?occ_ rdfs:label ?occL FILTER(LANG(?occL) IN ("ko")) }
} GROUP BY ?a ?birth ?death ?bpKo ?bpEn ?dpKo ?dpEn ?bpCoord ?dpCoord ?img ?sig ?koTitle ?enTitle"""


def date_of(v: str) -> str:
    """'1745-01-01T00:00:00Z' → '1745' (월일이 01-01 이면 연도만), '-0500-…' 같은 기원전도 처리."""
    m = re.match(r"(-?\d{1,4})-(\d\d)-(\d\d)", v or "")
    if not m:
        return ""
    y, mo, d = m.groups()
    y = str(int(y))
    if y.startswith("-"):
        return "기원전 " + y[1:]
    return y if (mo, d) == ("01", "01") else f"{y}-{mo}-{d}"


def commons_thumb(file_url: str, width: int = 1280) -> str:
    """위키데이터의 Special:FilePath 주소 → upload.wikimedia.org 표준 썸네일 주소."""
    import hashlib
    name = urllib.parse.unquote(file_url.rsplit("/", 1)[-1]).replace(" ", "_")
    if not name:
        return ""
    md5 = hashlib.md5(name.encode("utf-8")).hexdigest()
    q = urllib.parse.quote(name)
    if name.lower().endswith((".svg", ".tif", ".tiff", ".pdf", ".djvu")):
        return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{md5[0]}/{md5[:2]}/{q}/{width}px-{q}" + (".png" if name.lower().endswith(".svg") else ".jpg")
    return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{md5[0]}/{md5[:2]}/{q}/{width}px-{q}"


def facts(qids: dict[str, str]) -> dict[str, dict]:
    q2a = {}
    for aid, q in qids.items():
        q2a.setdefault(q, []).append(aid)
    out = {}
    split = lambda s: [x for x in dict.fromkeys((s or "").split("|")) if x]  # noqa: E731
    for b in sparql(FACTS_Q % " ".join(f"wd:{q}" for q in q2a)):
        q = val(b, "a").rsplit("/", 1)[-1]
        f = {"birth": date_of(val(b, "birth")), "death": date_of(val(b, "death")),
             "birthplace": val(b, "bpKo") or val(b, "bpEn"), "deathplace": val(b, "dpKo") or val(b, "dpEn"),
             "birth_coord": val(b, "bpCoord"), "death_coord": val(b, "dpCoord"),
             "nationality": split(val(b, "nat")), "movements": split(val(b, "mov")), "genres": split(val(b, "gen")),
             "teachers": split(val(b, "tea")), "students": split(val(b, "stu")), "influenced_by": split(val(b, "inf")),
             "notable_works": split(val(b, "nots"))[:12], "occupations": split(val(b, "occ"))[:6]}
        rec = {"qid": q, "facts": {k: v for k, v in f.items() if v},
               "p18": commons_thumb(val(b, "img")) if val(b, "img") else "",
               # 원본보다 큰 썸네일은 위키미디어가 거절하므로, 화면에서 실패하면 원본 주소로 다시 시도한다
               "p18_orig": val(b, "img").replace("http://", "https://") if val(b, "img") else "",
               "sig": commons_thumb(val(b, "sig"), 500) if val(b, "sig") else "",
               "ko_title": val(b, "koTitle"), "en_title": val(b, "enTitle")}
        for aid in q2a.get(q, []):
            prev = out.get(aid)
            out[aid] = rec if not prev else prev  # 여러 줄(생몰일 이설 등)이면 첫 줄
    return out


# ------------------------------------------------------------------ 3) 위키백과 본문 (절 단위)
def wiki_sections(lang: str, title: str) -> dict | None:
    q = {"action": "query", "format": "json", "formatversion": "2", "redirects": "1", "prop": "extracts|info", "inprop": "url",
         "explaintext": "1", "exsectionformat": "wiki", "titles": title, "maxlag": "5"}
    r = http_json(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q))
    pages = (r.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing") or not pages[0].get("extract"):
        return None
    p = pages[0]
    parts = re.split(r"\n(={2,4})\s*(.+?)\s*\1\n", "\n" + p["extract"])
    sections = [{"h": "개요" if lang == "ko" else "Overview", "t": parts[0].strip()}]
    for i in range(1, len(parts) - 2, 3):
        sections.append({"h": parts[i + 1].strip(), "t": parts[i + 2].strip(), "lv": len(parts[i])})
    out = []
    for s in sections:
        if DROP.search(s["h"]) or len(s["t"]) < 60:
            continue
        t = re.sub(r"\n{2,}", "\n", s["t"])
        if len(t) > 1200:  # 문장 단위로 자른다
            cut = t[:1200]
            k = max(cut.rfind(". "), cut.rfind("다. "), cut.rfind("다.\n"))
            t = cut[: k + 2].strip() if k > 300 else cut.strip() + "…"
        out.append({"h": s["h"], "t": t})
        if len(out) >= 9:
            break
    return {"lang": lang, "title": p["title"], "url": p.get("fullurl", ""), "sections": out} if out else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--facts", type=int, default=900, help="위키데이터 사실을 새로 받을 작가 수 상한")
    ap.add_argument("--find", type=int, default=150, help="이름으로 위키데이터 ID 를 찾을 작가 수 상한")
    ap.add_argument("--wiki", type=int, default=300, help="위키백과 본문을 새로 받을 작가 수 상한 (0 이면 건너뜀)")
    ap.add_argument("--refresh-days", type=int, default=45)
    a = ap.parse_args()
    data = catalog.load_json(OUT, {}) or {}
    facets = catalog.load_json(ROOT / "data/v2/facets.json", {"artists": []}) or {"artists": []}
    artists = sorted(facets["artists"], key=lambda x: -x.get("count", 0))
    names = {x["id"]: (x["name"], x.get("name_en") or "") for x in artists}
    known_q = (catalog.load_json(ROOT / "data/enrich/ko_titles.json", {}) or {}).get("artist_qid", {})
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - a.refresh_days * 86400))

    # 1) QID: 한국어 제목 사전에서 쓰던 것 → 없으면 이름 검색 (한 번 못 찾으면 30일 동안 다시 묻지 않음)
    qids = {aid: (data.get(aid) or {}).get("qid") or known_q.get(aid) for aid in names}
    overrides = {k: v for k, v in (catalog.load_json(ROOT / "config/artist_qid_overrides.json", {}) or {}).items() if not k.startswith("_")}
    for aid, q in overrides.items():  # 사람이 확인한 수정이 우선 ('' 은 연결하지 않음)
        qids[aid] = q or None
        if not q and aid in data:
            data[aid] = {"miss": "9999-12-31"}
    # 최근 활동 작가('활동기 …')는 흔한 이름이 많아(동명이인 감독·만화가) 이름 검색에서 뺀다
    recent = {x["id"] for x in artists if str(x.get("life", "")).startswith("활동기")}
    look = [aid for aid, q in qids.items() if not q and aid not in recent and (data.get(aid) or {}).get("miss", "") < cutoff][: a.find]
    people = [(aid, names[aid][1] or names[aid][0]) for aid in look]
    found = find_qids(people)
    for aid in look:
        if aid in found:
            qids[aid] = found[aid]
        else:
            data.setdefault(aid, {})["miss"] = time.strftime("%Y-%m-%d")
    print(f"  [qid] 이름 검색 {len(look)}명 → 찾음 {len(found)}")

    # 2) 위키데이터 사실 (40명씩)
    todo = [aid for aid in names if qids.get(aid) and (data.get(aid) or {}).get("fetched", "") < cutoff][: a.facts]
    got = 0
    for i in range(0, len(todo), 40):
        chunk = {aid: qids[aid] for aid in todo[i:i + 40]}
        try:
            res = facts(chunk)
        except RuntimeError as e:
            print("  ! 위키데이터:", e, file=sys.stderr)
            break
        for aid in chunk:
            rec = data.setdefault(aid, {})
            rec.update(res.get(aid) or {"qid": chunk[aid]})
            rec["fetched"] = time.strftime("%Y-%m-%d")
            rec.pop("miss", None)
            got += bool(res.get(aid))
        catalog.save_json(OUT, data)
        time.sleep(1)
    print(f"  [facts] {len(todo)}명 확인 · 사실 {got}명 · 초상(P18) 누적 {sum(1 for v in data.values() if v.get('p18'))}명")

    # 3) 위키백과 본문 (한국어 우선)
    wa = catalog.load_json(ROOT / "data/enrich/wiki_artists.json", {}) or {}
    wtodo = [aid for aid in names if (data.get(aid) or {}).get("wiki_fetched", "") < cutoff][: a.wiki]
    n_ok = 0
    for aid in wtodo:
        rec = data.setdefault(aid, {})
        cands = []
        for lang in ("ko", "en"):
            t = rec.get(f"{lang}_title") or ((wa.get(aid) or {}).get(lang) or {}).get("title")
            if t:
                cands.append((lang, t))
        res = None
        for lang, t in cands:
            try:
                res = wiki_sections(lang, t)
            except RuntimeError:
                res = None
            if res:
                break
            time.sleep(0.4)
        if res:
            rec["wiki"] = res
            n_ok += 1
        rec["wiki_fetched"] = time.strftime("%Y-%m-%d")
        time.sleep(0.5)
        if n_ok and n_ok % 25 == 0:
            catalog.save_json(OUT, data)
    catalog.save_json(OUT, dict(sorted(data.items())))
    print(f"[artist-profiles] 본문 {len(wtodo)}명 확인 · 채택 {n_ok} · 누적 본문 {sum(1 for v in data.values() if v.get('wiki'))}명")


if __name__ == "__main__":
    main()
