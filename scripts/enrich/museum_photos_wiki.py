#!/usr/bin/env python3
"""
건물 사진이 없는 미술관·박물관의 건물 사진 찾기 → data/enrich/museum_photos_auto.json

  python3 scripts/enrich/museum_photos_wiki.py        # (GitHub Actions — 위키백과 API 는 요청 한도가 있다)

찾는 순서 (이름은 카탈로그의 미술관 이름 그대로, 괄호 뒤 제외)
  1. 위키데이터 한국어 이름이 같은 항목의 대표 이미지(P18)
  2. 한국어 위키백과에 같은 이름의 문서가 있으면 그 문서의 대표 이미지(pageimages) — 이름이 정확히 같을 때만
결과 {이름: {"photo": 위키미디어 파일 이름, "src": "wikidata:Q…" | "kowiki:문서 제목"}}
빌드(scripts/build_site_data.py)가 config/museums_visit.json 에 사진이 없는 곳에만 이 값을 쓴다. 노드가 R2 WebP 로 옮긴다.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "museum_photos_auto.json"
UA = {"User-Agent": "LetsArt/1.0 (https://pyw31337.github.io/art/; public data collector)"}
# 사람이 확인해 건물 사진이 아니라고 판단한 곳(작품 파일·전시 내부·다른 장소 사진) — 다시 찾지 않는다
BLOCK = {"경기도박물관", "국립한글박물관", "수원광교박물관", "청주고인쇄박물관"}
BAD = re.compile(r"(?i)(logo|symbol|flag|map|locator|seal|emblem|icon|\.svg$|\.tif|plan|diagram|exhibition|소장본|전시|interior)")


def get(url: str, tries: int = 4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            time.sleep(6 * (i + 1) if "429" in str(e) else 3 * (i + 1))
    return None


EN: dict[str, str] = {}


def names() -> list[str]:
    f = json.loads((ROOT / "data" / "v2" / "facets.json").read_text(encoding="utf-8"))
    out = []
    for m in f["museums"]:
        if not m.get("building_photo"):
            n = re.sub(r"\s*\(.*?\)", "", m["name"]).strip()
            if n and n not in out:
                out.append(n)
            if m.get("name_en"):
                EN[n] = m["name_en"]
    return out


def main():
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [n for n in names() if n not in data and n not in BLOCK]
    print(f"[museum_photos] 대상 {len(todo)}곳")
    for i in range(0, len(todo), 30):  # 1) 위키데이터
        vals = " ".join(json.dumps(n, ensure_ascii=False) + "@ko" for n in todo[i:i + 30])
        q = f"""SELECT ?l ?i ?img WHERE {{ VALUES ?l {{ {vals} }} {{ ?i rdfs:label ?l }} UNION {{ ?i skos:altLabel ?l }} ?i wdt:P18 ?img }}"""
        r = get("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})) or {}
        for b in (r.get("results") or {}).get("bindings", []):
            n = b["l"]["value"]
            f = urllib.parse.unquote(b["img"]["value"].rsplit("/", 1)[1])
            if n not in data and not BAD.search(f):
                data[n] = {"photo": f, "src": "wikidata:" + b["i"]["value"].rsplit("/", 1)[1]}
        time.sleep(2)
    rest = [n for n in todo if n not in data]
    for i in range(0, len(rest), 40):  # 2) 한국어 위키백과 대표 이미지
        chunk = rest[i:i + 40]
        r = get("https://ko.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": "2", "redirects": "1",
                                                                              "prop": "pageimages", "piprop": "name", "titles": "|".join(chunk)}))
        if not r:
            continue
        back = {}
        for k in ("normalized", "redirects"):
            for x in r.get("query", {}).get(k, []):
                back[x["to"]] = x["from"]
        for p in r.get("query", {}).get("pages", []):
            f = p.get("pageimage")
            if p.get("missing") or not f or BAD.search(f):
                continue
            n = back.get(back.get(p["title"], p["title"]), back.get(p["title"], p["title"]))
            n = n if n in chunk else (p["title"] if p["title"] in chunk else None)
            if n and n not in data:
                data[n] = {"photo": f.replace("_", " "), "src": "kowiki:" + p["title"]}
        time.sleep(2)
    # 3) 영어 이름(카탈로그에 있는 곳)으로 위키데이터
    en_todo = [(n, EN[n]) for n in todo if n not in data and EN.get(n)]
    for n, en in en_todo:
        q = f"""SELECT ?i ?img WHERE {{ ?i rdfs:label {json.dumps(en)}@en; wdt:P18 ?img }} LIMIT 3"""
        r = get("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})) or {}
        for b in (r.get("results") or {}).get("bindings", []):
            f = urllib.parse.unquote(b["img"]["value"].rsplit("/", 1)[1])
            if not BAD.search(f):
                data[n] = {"photo": f, "src": "wikidata-en:" + b["i"]["value"].rsplit("/", 1)[1]}
                break
        time.sleep(1.5)
    # 4) 위키미디어 공용 파일 검색 — 파일 이름에 박물관 이름이 그대로 들어간 사진만 (엉뚱한 사진 방지)
    nk = lambda t: re.sub(r"[\s_·()\-.,]", "", t).lower()  # noqa: E731
    for n in [x for x in todo if x not in data]:
        if len(nk(n)) < 5:
            continue
        r = get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": "2", "list": "search",
                                                                                      "srnamespace": "6", "srlimit": "15", "srsearch": f'intitle:"{n}"'}))
        best = None
        for h in (r or {}).get("query", {}).get("search", []):
            t = h["title"].removeprefix("File:")
            if nk(n) in nk(t) and re.search(r"(?i)\.jpe?g$", t) and not BAD.search(t) and not re.search(r"(?i)(전시|유물|내부|interior|exhibit|ceremony|행사)", t):
                best = t
                break
        if best:
            data[n] = {"photo": best, "src": "commons-search"}
        time.sleep(1.5)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    left = [n for n in names() if n not in data]
    print(f"[museum_photos] 사진 {len(data)}곳 · 아직 없음 {len(left)}곳: {left[:30]}")


if __name__ == "__main__":
    main()
