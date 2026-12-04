#!/usr/bin/env python3
"""
건물 사진이 없는 박물관의 건물 사진을 위키미디어 공용(자유 이용 허가 이미지)에서 찾기 → data/enrich/museum_photos_commons.json

  python3 scripts/enrich/museum_photos_commons.py        # (GitHub Actions — 위키미디어 요청 한도 때문)

공용 파일 검색(파일 이름·설명에 박물관 이름이 들어 있는 사진) 가운데 건물 사진으로 보이는 것(가로 900px 이상, 로고·지도·전시·유물 사진 제외)을 고른다.
결과 {박물관 id: {"photo": 공용 파일 이름, "title": 검색된 파일 제목, "license": 라이선스, "artist": 촬영자, "page": 파일 페이지}}
빌드가 다른 건물 사진이 없는 곳에만 쓴다. 파일 페이지 주소·라이선스·촬영자를 함께 보관한다(출처 표시).
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "museum_photos_commons.json"
UA = {"User-Agent": "LetsArt/1.0 (https://pyw31337.github.io/art/; public data collector)"}
BAD = re.compile(r"logo|로고|\bci\b|\bbi\b|map|지도|포스터|poster|내부|interior|exhibit|전시|유물|소장|도록|brochure|표지|stamp|우표|\.svg", re.I)
EXTRA = {"si_asian": ["National Museum of Asian Art building", "Freer Gallery of Art building", "Arthur M. Sackler Gallery building"]}
ENG_TOK = {"si_asian": ["asian art", "freer", "sackler"]}
SKIP_IDS = {"europeana"}


def api(params: dict):
    q = urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://commons.wikimedia.org/w/api.php?" + q, headers=UA), timeout=40) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            print("  재시도", str(e)[:70])
            time.sleep(6 * (i + 1))
    return None


def compact(s: str) -> str:
    return re.sub(r"[\s_\-()·.]", "", s or "").lower()


def candidates(name: str, mid: str) -> list[str]:
    n = re.sub(r"\s*\(.*?\)", "", name).strip()
    out = [n]
    if not re.search(r"(박물관|미술관|기념관|역사관|전시관|문화원|연구원)$", n):
        out.append(n + "박물관")
    out += EXTRA.get(mid, [])
    return list(dict.fromkeys(out))


def find(name: str, mid: str):
    toks = ENG_TOK.get(mid) or [compact(re.sub(r"\s*\(.*?\)", "", name))]
    best = None
    for q in candidates(name, mid):
        d = api({"action": "query", "generator": "search", "gsrsearch": q, "gsrnamespace": 6, "gsrlimit": 30, "prop": "imageinfo",
                 "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1280})
        time.sleep(1.5)
        for p in (d or {}).get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [{}])[0]
            t = p.get("title", "")
            md = ii.get("extmetadata") or {}
            text = compact(t + " " + (md.get("ImageDescription", {}).get("value") or "") + " " + (md.get("ObjectName", {}).get("value") or ""))
            if not any(k in text for k in toks) or BAD.search(t) or ii.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
                continue
            w, h = ii.get("width", 0), ii.get("height", 0)
            if w < 900 or h < 500 or w < h * 0.9:  # 가로 사진(건물 전경)만
                continue
            lic = (md.get("LicenseShortName") or {}).get("value", "")
            if not re.search(r"CC|Public domain|PD|공공누리|KOGL", lic, re.I):
                continue
            score = (1 if compact(re.sub(r"\s*\(.*?\)", "", name)) in compact(t) else 0, w * h)
            if not best or score > best[0]:
                best = (score, {"photo": t[5:], "title": t, "license": lic, "artist": re.sub(r"<[^>]+>", "", (md.get("Artist") or {}).get("value", ""))[:80],
                                "page": ii.get("descriptionurl", ""), "width": w})
        if best:
            break
    return best[1] if best else None


def main():
    f = json.loads((ROOT / "data" / "v2" / "facets.json").read_text(encoding="utf-8"))
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [m for m in f["museums"] if not m.get("building_photo") and m["id"] not in SKIP_IDS and m["id"] not in data]
    print(f"[commons] 대상 {len(todo)}곳")
    for m in todo:
        r = find(m["name"], m["id"])
        data[m["id"]] = r or {"none": True}
        print(f"  {m['name']}: {r['title'] if r else '없음'}")
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[commons] 찾음 {sum(1 for v in data.values() if v.get('photo'))} / {len(data)}")


if __name__ == "__main__":
    main()
