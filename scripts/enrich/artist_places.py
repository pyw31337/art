#!/usr/bin/env python3
"""
작가의 장소 — 출생지·사망지·묘소·거주지의 좌표 (위키데이터 P19·P20·P119·P551 + P625)

  python3 scripts/enrich/artist_places.py            # data/enrich/artist_profiles.json 의 QID 전부 (150명씩)
  python3 scripts/enrich/artist_places.py --max-age 30

결과: data/enrich/artist_places.json
  {작가 id: {"birth": 장소, "death": 장소, "burial": 장소, "residences": [장소…], "fetched": 날짜}}
  장소 = {"qid", "ko", "en", "lat", "lon", "settlement": 도시·마을 같은 넓은 곳이면 true (거리뷰는 좁은 곳만)}
화면: 지도(좌표로 정확히) · 거리뷰(좁은 곳만 — 묘소·거리·건물) — scripts/lib/profiles.py 가 facts 에 붙인다.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "enrich" / "artist_profiles.json"
OUT = ROOT / "data" / "enrich" / "artist_places.json"
UA = {"User-Agent": "LetsArt/1.0 (https://pyw31337.github.io/art/; public data collector)"}
PROPS = {"P19": "birth", "P20": "death", "P119": "burial", "P551": "residences"}


def sparql(q: str):
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return json.loads(r.read())["results"]["bindings"]
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (i + 1))
    print("  ✗ sparql", last)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-age", type=int, default=60)
    a = ap.parse_args()
    profs = json.loads(SRC.read_text(encoding="utf-8"))
    out = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [(aid, p["qid"]) for aid, p in profs.items() if p.get("qid") and (aid not in out or (date.today() - date.fromisoformat(out[aid].get("fetched", "2000-01-01"))).days > a.max_age)]
    print(f"[places] 대상 {len(todo)}명 / 전체 {len(profs)}")
    ok = fail = 0
    for i in range(0, len(todo), 150):
        batch = todo[i:i + 150]
        q2a = {q: aid for aid, q in batch}
        vals = " ".join(f"wd:{q}" for _, q in batch)
        q = f"""SELECT ?a ?prop ?pl ?ko ?en ?coord ?settle WHERE {{
          VALUES ?a {{ {vals} }} VALUES ?prop {{ wdt:P19 wdt:P20 wdt:P119 wdt:P551 }}
          ?a ?prop ?pl .
          OPTIONAL {{ ?pl wdt:P625 ?coord }}
          OPTIONAL {{ ?pl rdfs:label ?ko FILTER(lang(?ko)="ko") }}
          OPTIONAL {{ ?pl rdfs:label ?en FILTER(lang(?en)="en") }}
          BIND(EXISTS {{ ?pl wdt:P31/wdt:P279* wd:Q486972 }} || EXISTS {{ ?pl wdt:P31/wdt:P279* wd:Q56061 }} AS ?settle)
        }}"""
        rows = sparql(q)
        if rows is None:
            fail += len(batch)
            continue
        got: dict[str, dict] = {}
        for r in rows:
            aid = q2a.get(r["a"]["value"].rsplit("/", 1)[1])
            if not aid:
                continue
            kind = PROPS[r["prop"]["value"].rsplit("/", 1)[1]]
            m = re.search(r"Point\(([-\d.]+) ([-\d.]+)\)", r.get("coord", {}).get("value", ""))
            place = {"qid": r["pl"]["value"].rsplit("/", 1)[1], "ko": r.get("ko", {}).get("value"), "en": r.get("en", {}).get("value"),
                     "lat": round(float(m.group(2)), 6) if m else None, "lon": round(float(m.group(1)), 6) if m else None,
                     "settlement": r.get("settle", {}).get("value") == "true"}
            g = got.setdefault(aid, {"residences": []})
            if kind == "residences":
                if all(x["qid"] != place["qid"] for x in g["residences"]) and len(g["residences"]) < 8:
                    g["residences"].append(place)
            elif kind not in g or (g[kind].get("lat") is None and place["lat"] is not None):
                g[kind] = place
        for aid, _ in batch:
            out[aid] = {**got.get(aid, {"residences": []}), "fetched": date.today().isoformat()}
            ok += 1
        time.sleep(2)
        OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    n = lambda k: sum(1 for v in out.values() if (v.get(k) or {}).get("lat") is not None)  # noqa: E731
    print(f"[places] 성공 {ok} · 실패 {fail} · 좌표 있는 출생지 {n('birth')} · 사망지 {n('death')} · 묘소 {n('burial')} · 거주지 있는 작가 {sum(1 for v in out.values() if v.get('residences'))} ({datetime.now():%H:%M})")


if __name__ == "__main__":
    main()
