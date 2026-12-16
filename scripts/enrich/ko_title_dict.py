#!/usr/bin/env python3
"""
작품 한국어 제목 사전 — 해설 영상(한국어 제목)과 우리 작품(대부분 영어 원제)을 잇기 위한 사전.

1) 위키데이터: 우리 카탈로그 작가마다 '그 작가가 만든 작품(P170)' 중 한국어 이름(라벨·별칭)이 있는 것을 모은다.
   영어 이름과 함께 저장해 두면 빌드 때 우리 작품의 영어 제목과 맞춰 한국어 제목·별칭을 붙인다.
2) 수동 사전 config/ko_titles_manual.json: 위키데이터에 없거나 통용 이름이 다른 유명 작품 (예: 'Nighthawks' → '밤을 새우는 사람들', '나이트호크').

  결과: data/enrich/ko_titles.json  {"artist_qid": {작가ID: QID}, "works": {작가ID: [[영어 제목, [한국어 이름…]], …]}}
  python3 scripts/enrich/ko_title_dict.py --artists 400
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

OUT = ROOT / "data/enrich/ko_titles.json"
UA = "LetsArt-Enrich/2.0 (+https://github.com/pyw31337/art)"


def sparql(q: str, tries: int = 4) -> list[dict]:
    for i in range(tries):
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"query": q, "format": "json"}).encode(),
                                         headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())["results"]["bindings"]
        except Exception as e:  # noqa: BLE001
            print(f"  재시도 ({e})", file=sys.stderr)
            time.sleep(10 * (i + 1))
    raise RuntimeError("위키데이터 SPARQL 응답 없음")


def artist_qids(wiki_artists: dict, want: set, known: dict) -> dict:
    """작가 위키백과 문서 주소 → 위키데이터 ID."""
    todo = [(aid, rec) for aid, rec in wiki_artists.items() if aid in want and aid not in known]
    for i in range(0, len(todo), 80):
        chunk = todo[i:i + 80]
        url2aid = {}
        for aid, rec in chunk:
            for lang in ("en", "ko"):
                u = (rec.get(lang) or {}).get("url")
                if u:
                    u = u.replace(" ", "_")
                    url2aid[u] = aid
                    url2aid[urllib.parse.unquote(u)] = aid
        vals = " ".join(f"<{u}>" for u in url2aid if " " not in u and ">" not in u)
        for b in sparql(f"SELECT ?a ?item WHERE {{ VALUES ?a {{ {vals} }} ?a schema:about ?item }}"):
            aid = url2aid.get(b["a"]["value"]) or url2aid.get(urllib.parse.unquote(b["a"]["value"]))
            if aid:
                known[aid] = b["item"]["value"].rsplit("/", 1)[-1]
        time.sleep(1)
    return known


def works_ko(qids: dict[str, str]) -> dict[str, list]:
    """작가 QID 여러 명 → 작품별 [영어 제목, [한국어 라벨·별칭]]."""
    q2a = {q: a for a, q in qids.items()}
    vals = " ".join(f"wd:{q}" for q in q2a)
    rows = sparql(f"""SELECT ?artist ?w ?en ?ko (GROUP_CONCAT(DISTINCT ?alt; separator="|") AS ?alts)
                             (GROUP_CONCAT(DISTINCT ?enalt; separator="|") AS ?enalts)
                             (SAMPLE(?colKo) AS ?ck) (SAMPLE(?colEn) AS ?ce) (SAMPLE(?colQ) AS ?cq) WHERE {{
      VALUES ?artist {{ {vals} }}
      ?w wdt:P170 ?artist ; rdfs:label ?ko FILTER(LANG(?ko) = "ko")
      OPTIONAL {{ ?w rdfs:label ?en FILTER(LANG(?en) = "en") }}
      OPTIONAL {{ ?w skos:altLabel ?alt FILTER(LANG(?alt) = "ko") }}
      OPTIONAL {{ ?w skos:altLabel ?enalt FILTER(LANG(?enalt) = "en") }}
      OPTIONAL {{ ?w wdt:P195 ?colQ . OPTIONAL {{ ?colQ rdfs:label ?colKo FILTER(LANG(?colKo) = "ko") }}
                                     OPTIONAL {{ ?colQ rdfs:label ?colEn FILTER(LANG(?colEn) = "en") }} }}
    }} GROUP BY ?artist ?w ?en ?ko""")
    out: dict[str, list] = {}
    for b in rows:
        aid = q2a.get(b["artist"]["value"].rsplit("/", 1)[-1])
        ko = [b["ko"]["value"]] + [x for x in (b.get("alts") or {}).get("value", "").split("|") if x]
        ko = list(dict.fromkeys(k.strip() for k in ko if re.search(r"[가-힣]", k)))
        # 영어 라벨 + 영어 별칭 각각을 키로 (미술관마다 원제 표기가 달라서: 'The Bedroom' ↔ 'Bedroom in Arles')
        ens = [(b.get("en") or {}).get("value", "")] + (b.get("enalts") or {}).get("value", "").split("|")
        # 소장처(P195): 한국어 이름 우선 — 작품 페이지 '실제로 보려면'에 쓴다
        col = {k: v for k, v in (("ko", (b.get("ck") or {}).get("value", "")), ("en", (b.get("ce") or {}).get("value", "")),
                                 ("qid", (b.get("cq") or {}).get("value", "").rsplit("/", 1)[-1])) if v}
        # 영어 이름이 없는 작품(한국·동양 미술에 많음)도 한국어 이름으로 맞출 수 있게 빈 영어 제목으로 남긴다
        for en in (dict.fromkeys(e.strip() for e in ens if e and e.strip()) or [""]):
            if aid and ko:
                out.setdefault(aid, []).append([en, ko, col] if col else [en, ko])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artists", type=int, default=400, help="이번 실행에서 작품 사전을 새로 받을 작가 수 상한")
    ap.add_argument("--refresh-days", type=int, default=30, help="이 기간이 지난 작가는 다시 받는다")
    a = ap.parse_args()
    data = catalog.load_json(OUT, {}) or {}
    data.setdefault("artist_qid", {})
    data.setdefault("works", {})
    data.setdefault("fetched", {})
    facets = catalog.load_json(ROOT / "data/v2/facets.json", {"artists": []}) or {"artists": []}
    order = [x["id"] for x in sorted(facets["artists"], key=lambda x: -x.get("count", 0))]
    wiki_artists = catalog.load_json(ROOT / "data/enrich/wiki_artists.json", {}) or {}
    artist_qids(wiki_artists, set(order), data["artist_qid"])
    # 작가 프로필 수집기(artist_profiles.py)가 이름으로 찾은 QID 도 쓴다
    for aid, rec in (catalog.load_json(ROOT / "data/enrich/artist_profiles.json", {}) or {}).items():
        if rec.get("qid") and aid not in data["artist_qid"]:
            data["artist_qid"][aid] = rec["qid"]
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - a.refresh_days * 86400))
    todo = [aid for aid in order if aid in data["artist_qid"] and data["fetched"].get(aid, "") < cutoff][: a.artists]
    got = 0
    for i in range(0, len(todo), 15):
        chunk = {aid: data["artist_qid"][aid] for aid in todo[i:i + 15]}
        try:
            res = works_ko(chunk)
        except RuntimeError as e:
            print("  !", e, file=sys.stderr)
            break
        for aid in chunk:
            data["works"][aid] = sorted(res.get(aid, []), key=lambda r: (r[0], r[1]))
            data["fetched"][aid] = time.strftime("%Y-%m-%d")
            got += len(res.get(aid, []))
        catalog.save_json(OUT, data)
        time.sleep(1.5)
    total = sum(len(v) for v in data["works"].values())
    print(f"[ko-titles] 작가 QID {len(data['artist_qid'])}명 · 이번 {len(todo)}명 확인({got}점) · 사전 누적 {total:,}점")


if __name__ == "__main__":
    main()
