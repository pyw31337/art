#!/usr/bin/env python3
"""
용어 사전 보강 — 작가 정보에 나오는 사조·장르 용어마다 한국어 위키백과 요약 + 위키데이터(영어 이름·시기·대표 이미지)

  python3 scripts/enrich/glossary_wiki.py            # data/v2/artists/*.json 의 사조·장르 전부 (30일마다 갱신)

결과: data/enrich/glossary_wiki.json
  {용어: {"qid", "en", "desc", "start", "end", "image", "wiki_url", "summary", "fetched"}}
편집 원고(config/glossary.json)가 있는 용어는 화면에서 원고가 먼저, 이 자료는 보충(요약·이미지·출처)으로 쓴다.
한국어 위키백과는 요청 한도가 있어 1초 간격 · 실패하면 다음 실행에서 이어 받는다.
"""
from __future__ import annotations

import glob
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "glossary_wiki.json"
UA = {"User-Agent": "LetsArt/1.0 (https://pyw31337.github.io/art/; public data collector)"}


def get_json(url: str):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            if "404" in str(e):
                return None
            time.sleep(4 * (i + 1))
    return None


def terms_in_catalog() -> list[str]:
    seen = {}
    for p in glob.glob(str(ROOT / "data" / "v2" / "artists" / "*.json")):
        for f in json.load(open(p, encoding="utf-8")).get("facts", []):
            if f.get("k") in ("사조", "장르"):
                for t in f["v"].split(","):
                    t = t.strip()
                    if t:
                        seen[t] = seen.get(t, 0) + 1
    return sorted(seen, key=lambda t: -seen[t])


def main():
    import sys
    no_wp = "--no-wikipedia" in sys.argv  # 위키백과 요청 한도가 걸리는 곳에서는 위키데이터만
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    terms = [t for t in terms_in_catalog() if t not in out or (date.today() - date.fromisoformat(out[t].get("fetched", "2000-01-01"))).days > 30]
    print(f"[glossary] 대상 {len(terms)}개")
    # 1) 위키데이터: 한국어 위키백과 문서 제목이 용어와 같은 항목 (또는 한국어 이름이 같은 항목)
    for i in range(0, len(terms), 40):
        batch = terms[i:i + 40]
        vals = " ".join(json.dumps(t, ensure_ascii=False) + "@ko" for t in batch)
        q = f"""SELECT ?t ?item ?en ?desc ?img ?start ?end ?art WHERE {{
          VALUES ?t {{ {vals} }}
          {{ ?art schema:name ?t; schema:isPartOf <https://ko.wikipedia.org/>; schema:about ?item }} UNION {{ ?item rdfs:label ?t }}
          OPTIONAL {{ ?item rdfs:label ?en FILTER(lang(?en)="en") }}
          OPTIONAL {{ ?item schema:description ?desc FILTER(lang(?desc)="ko") }}
          OPTIONAL {{ ?item wdt:P18 ?img }}
          OPTIONAL {{ ?item wdt:P580|wdt:P571 ?start }} OPTIONAL {{ ?item wdt:P582 ?end }}
        }}"""
        rows = get_json("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})) or {}
        best: dict[str, dict] = {}
        for b in (rows.get("results") or {}).get("bindings", []):
            t = b["t"]["value"]
            cand = {"qid": b["item"]["value"].rsplit("/", 1)[1], "en": b.get("en", {}).get("value"), "desc": b.get("desc", {}).get("value"),
                    "image": b.get("img", {}).get("value", "").replace("http://", "https://") or None,
                    "start": (b.get("start", {}).get("value") or "")[:4] or None, "end": (b.get("end", {}).get("value") or "")[:4] or None,
                    "wiki_url": b.get("art", {}).get("value")}
            cur = best.get(t)
            # 한국어 위키백과 문서와 이어진 항목을 먼저, 그다음 정보가 많은 항목
            score = (bool(cand["wiki_url"]), sum(1 for v in cand.values() if v))
            if not cur or score > cur[0]:
                best[t] = (score, cand)
        for t in batch:
            out.setdefault(t, {})
            if t in best:
                out[t].update({k: v for k, v in best[t][1].items() if v})
        time.sleep(2)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    # 2) 한국어 위키백과 요약 (REST summary) — 문서 제목은 위키데이터에서 찾은 주소, 없으면 용어 그대로
    for t in ([] if no_wp else terms):
        url = out[t].get("wiki_url") or "https://ko.wikipedia.org/wiki/" + urllib.parse.quote(t.replace(" ", "_"))
        title = urllib.parse.unquote(url.rsplit("/wiki/", 1)[-1])
        s = get_json("https://ko.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title, safe=""))
        if s and s.get("extract") and s.get("type") != "disambiguation":
            out[t]["summary"] = re.sub(r"\s+", " ", s["extract"]).strip()
            out[t]["wiki_url"] = (s.get("content_urls") or {}).get("desktop", {}).get("page") or url
            if not out[t].get("image") and (s.get("thumbnail") or {}).get("source"):
                out[t]["image"] = s["thumbnail"]["source"]
        if out[t].get("summary"):
            out[t]["fetched"] = date.today().isoformat()  # 요약을 못 받은 용어는 다음 실행에서 다시
        time.sleep(1)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(f"[glossary] 용어 {len(out)} · 요약 {sum(1 for v in out.values() if v.get('summary'))} · 영어 이름 {sum(1 for v in out.values() if v.get('en'))} · 이미지 {sum(1 for v in out.values() if v.get('image'))}")


if __name__ == "__main__":
    main()
