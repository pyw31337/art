"""
워싱턴 내셔널 갤러리(NGA) 오픈데이터 수집기 — GitHub 공개 CSV(CC0) + NGA IIIF 이미지. 키 불필요.

- 회화 전부, 사진(작가 사진)·조각·장식미술은 일부 (액자·검색 멀티 장르)
- 주제어: objects_terms.csv 의 Keyword/Theme/Style (검색 '우산' 같은 주제 검색에 쓴다)
- CSV 가 커서(약 200MB) 처음 한 번 받아 /tmp 에 두고, 다 모으면 7일 동안은 다시 받지 않는다.
"""
from __future__ import annotations

import csv
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .common import UA, now_iso

BASE = "https://github.com/NationalGalleryOfArt/opendata/raw/main/data/"
CACHE = Path(os.environ.get("LETSART_NGA_CACHE", "/tmp/letsart_nga"))
# 분류별 상한 (회화는 전부)
CLASS_CAP = {"Painting": 10 ** 6, "Photograph": 1500, "Sculpture": 700, "Decorative Art": 300}
GENRE = {"Painting": "painting", "Photograph": "photo_art", "Sculpture": "sculpture", "Decorative Art": "object"}


def _fetch(name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    if not p.exists() or time.time() - p.stat().st_mtime > 6 * 86400:
        tmp = p.with_suffix(".part")
        with urllib.request.urlopen(urllib.request.Request(BASE + name, headers={"User-Agent": UA}), timeout=300) as r, open(tmp, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
        tmp.replace(p)
    return p


def collect(cursor: dict, budget: int, known: set, log=print) -> tuple[list, dict]:
    nxt = cursor.get("next_check")
    if nxt and nxt > datetime.now(timezone.utc).isoformat():
        return [], cursor
    csv.field_size_limit(10 ** 9)
    imgs = {}
    for r in csv.DictReader(open(_fetch("published_images.csv"), encoding="utf-8")):
        if r["viewtype"] == "primary" and r["openaccess"] == "1":
            imgs[r["depictstmsobjectid"]] = r
    terms: dict[str, list[str]] = {}
    for r in csv.DictReader(open(_fetch("objects_terms.csv"), encoding="utf-8")):
        if r["termtype"] in ("Keyword", "Theme", "Style") and r["term"] not in ("Keywords", "Themes", "Styles") and r["objectid"] in imgs:
            terms.setdefault(r["objectid"], []).append(r["term"])
    per_class = dict(cursor.get("per_class") or {})
    out = []
    left = 0
    for r in csv.DictReader(open(_fetch("objects.csv"), encoding="utf-8")):
        cls = r.get("classification") or ""
        if cls not in CLASS_CAP or r["objectid"] not in imgs:
            continue
        rid = f"nga_{r['objectid']}"
        if rid in known:
            continue
        if per_class.get(cls, 0) >= CLASS_CAP[cls]:
            continue
        if len(out) >= budget:
            left += 1
            continue
        im = imgs[r["objectid"]]
        iiif = im["iiifurl"]
        w, h = int(im["width"] or 0), int(im["height"] or 0)
        if max(w, h) < 900:
            continue
        artist = (r.get("attribution") or "").strip() or "Unknown"
        out.append({
            "id": rid, "museum": "워싱턴 내셔널 갤러리 (National Gallery of Art)", "museum_en": "National Gallery of Art",
            "museum_id": "nga", "source": "NGA Open Data", "is_public_domain": True, "harvested_at": now_iso(),
            "title": r.get("title"), "title_en": r.get("title"), "artist": artist, "artist_en": artist,
            "year": r.get("displaydate") or r.get("beginyear"), "medium": r.get("medium"), "dimensions": (r.get("dimensions") or "").split("\n")[0][:120],
            "classification": cls, "department": r.get("departmentabbr"),
            "remote_image_url": f"{iiif}/full/!1920,1920/0/default.jpg", "remote_thumb_url": f"{iiif}/full/!600,600/0/default.jpg",
            "width": w, "height": h, "alt_text": (im.get("assistivetext") or "")[:400],
            "subjects": sorted(set(terms.get(r["objectid"], [])))[:24], "genre": GENRE[cls],
            "license": "CC0", "source_url": f"https://www.nga.gov/collection/art-object-page.{r['objectid']}.html",
            "accession": r.get("accessionnum"),
        })
        known.add(rid)
        per_class[cls] = per_class.get(cls, 0) + 1
    cursor["per_class"] = per_class
    if left == 0:
        cursor["next_check"] = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    log(f"  [nga] +{len(out)} (남은 후보 {left}) {per_class}")
    return out, cursor
