#!/usr/bin/env python3
"""
위키데이터 작품 공식 한글명 전수 수집 — 작가 목록에 의존하지 않고 '한국어 이름이 있는 모든 작품'을 받는다.

  python3 scripts/enrich/ko_titles_wd_all.py

대상: 회화·조각·소묘·판화·사진·공예 등 작품 유형(P31/P279*) 중 한국어 라벨(rdfs:label@ko)이 있는 항목
받는 값: QID · 한국어 이름 · 영어 이름 · 창작자(P170) QID · 미술관 소장품 번호(Met P3634 · AIC P4002 · NGA P4683 · CMA P11110 · SAAM P4704 · 국립박물관 P13234)
결과: data/enrich/ko_titles_wd_all.json  {"items": [[QID, 한국어, 영어, 창작자QID, {번호 종류: 번호}]], "fetched": 날짜}
빌드(scripts/build_site_data.py)가 ① 소장품 번호가 같으면 ② 같은 작가·같은 영어 제목이면 한국어 이름을 붙인다 (제목 자리에 쓰는 '공식 한글명').
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "ko_titles_wd_all.json"
UA = {"User-Agent": "LetsArt/1.0 (https://pyw31337.github.io/art/; public data collector)", "Accept": "application/sparql-results+json"}
TYPES = {"Q3305213": "회화", "Q860861": "조각", "Q93184": "소묘", "Q11060274": "판화", "Q125191": "사진", "Q2668072": "컬렉션", "Q18761202": "작품(기타)",
         "Q1278452": "폴립티크", "Q15711026": "그림 연작", "Q838948": "예술 작품"}
IDS = {"P3634": "met", "P4002": "aic", "P4683": "nga", "P11110": "cma", "P4704": "saam", "P13234": "rijks"}


def sparql(q: str):
    for i in range(4):
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql", data=urllib.parse.urlencode({"query": q, "format": "json"}).encode(), headers=UA)
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())["results"]["bindings"]
        except Exception as e:  # noqa: BLE001
            print("  재시도", str(e)[:80], file=sys.stderr)
            time.sleep(8 * (i + 1))
    return None


def main():
    import re
    items: dict[str, list] = {}
    for tq, name in TYPES.items():
        got = 0
        for off in range(0, 40000, 2000):
            rows = sparql(f"""SELECT ?i ?ko ?en ?cr {' '.join('?' + v for v in IDS.values())} WHERE {{
              {{ SELECT ?i ?ko WHERE {{ ?i wdt:P31/wdt:P279* wd:{tq}; rdfs:label ?ko FILTER(lang(?ko)="ko") }} ORDER BY ?i LIMIT 2000 OFFSET {off} }}
              OPTIONAL {{ ?i rdfs:label ?en FILTER(lang(?en)="en") }} OPTIONAL {{ ?i wdt:P170 ?cr }}
              {' '.join(f'OPTIONAL {{ ?i wdt:{p} ?{v} }}' for p, v in IDS.items())} }}""")
            if rows is None:
                break
            if not rows:
                break
            for b in rows:
                q = b["i"]["value"].rsplit("/", 1)[1]
                e = items.setdefault(q, [q, b["ko"]["value"], b.get("en", {}).get("value", ""), "", {}])
                if b.get("cr") and not e[3]:
                    e[3] = b["cr"]["value"].rsplit("/", 1)[1]
                for v in IDS.values():
                    if b.get(v):
                        e[4].setdefault(v, b[v]["value"])
            got += len(rows)
            time.sleep(2)
            if len(rows) < 2000 and off > 0:
                break
        print(f"  {name}({tq}) 행 {got}")
    # 한국어 라벨은 없지만 한국어 위키백과 문서가 있는 작품: 문서 제목을 공식 한글명으로 쓴다 (사람이 붙인 표제어)
    for tq, name in TYPES.items():
        got = 0
        for off in range(0, 20000, 2000):
            rows = sparql(f"""SELECT ?i ?ko ?en ?cr {' '.join('?' + v for v in IDS.values())} WHERE {{
              {{ SELECT ?i ?ko WHERE {{ ?i wdt:P31/wdt:P279* wd:{tq}. ?a schema:about ?i; schema:isPartOf <https://ko.wikipedia.org/>; schema:name ?ko }} ORDER BY ?i LIMIT 2000 OFFSET {off} }}
              OPTIONAL {{ ?i rdfs:label ?en FILTER(lang(?en)="en") }} OPTIONAL {{ ?i wdt:P170 ?cr }}
              {' '.join(f'OPTIONAL {{ ?i wdt:{p} ?{v} }}' for p, v in IDS.items())} }}""")
            if not rows:
                break
            for b in rows:
                q = b["i"]["value"].rsplit("/", 1)[1]
                if q in items:
                    continue
                ko_ = re.sub(r"\s*\(.*?\)\s*$", "", b["ko"]["value"])  # 문서 제목의 괄호 구분어 제거
                e = items.setdefault(q, [q, ko_, b.get("en", {}).get("value", ""), "", {}])
                if b.get("cr") and not e[3]:
                    e[3] = b["cr"]["value"].rsplit("/", 1)[1]
                for v in IDS.values():
                    if b.get(v):
                        e[4].setdefault(v, b[v]["value"])
            got += len(rows)
            time.sleep(2)
            if len(rows) < 2000 and off > 0:
                break
        print(f"  [한국어 위키 문서] {name}({tq}) 행 {got}")
    # 이름이 QID 자체(Q123)이거나 영어 이름과 같은 항목은 한국어 이름이 아니다
    import re
    good = [v for v in items.values() if re.search(r"[가-힣]", v[1])]
    OUT.write_text(json.dumps({"fetched": date.today().isoformat(), "count": len(good), "items": good}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    with_id = sum(1 for v in good if v[4])
    print(f"[ko_titles_wd_all] 한국어 이름 작품 {len(good)} · 소장품 번호 있음 {with_id} · 창작자 있음 {sum(1 for v in good if v[3])}")


if __name__ == "__main__":
    main()
