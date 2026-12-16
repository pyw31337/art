"""
스미소니언 오픈액세스 (api.si.edu, api.data.gov 키 SMITHSONIAN_API_KEY) — CC0 이미지가 있는 소장품만.

  미술관(유닛)별: SAAM(미국 미술관)·NPG(초상화 갤러리)·FSG(국립아시아미술관)·CHNDM(쿠퍼 휴잇 디자인)·HMSG(허시혼)·NMAfA(아프리카 미술)·
  NMAAHC(흑인 역사문화 — 사진)·NMAH(미국사 — 사진·물건)
  + 통합 검색 개념(config/search_vocab.json 영어 낱말) 주제 검색
  요청 한도: api.data.gov 시간당 1,000회 → 실행당 --max-calls (기본 300)
  이미지: ids.si.edu deliveryService 주소에 &max=1920 / &max=500 (핫링크)
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse

from .common import get_json, now_iso, year_of

API = "https://api.si.edu/openaccess/api/v1.0/search"
UNITS = {
    "SAAM": ("si_saam", "스미소니언 미국 미술관", "Smithsonian American Art Museum", "painting"),
    "NPG": ("si_npg", "스미소니언 국립 초상화 갤러리", "National Portrait Gallery", "painting"),
    "NMAA": ("si_asian", "스미소니언 국립 아시아 미술관", "National Museum of Asian Art", ""),
    "CHNDM": ("si_cooper", "쿠퍼 휴잇 스미소니언 디자인 박물관", "Cooper Hewitt, Smithsonian Design Museum", "object"),
    "HMSG": ("si_hirshhorn", "허시혼 미술관", "Hirshhorn Museum and Sculpture Garden", "modern"),
    "NMAfA": ("si_african", "스미소니언 국립 아프리카 미술관", "National Museum of African Art", "object"),
    "NMAAHC": ("si_nmaahc", "스미소니언 국립 흑인 역사문화 박물관", "National Museum of African American History and Culture", "photo_art"),
    "NMAH": ("si_nmah", "스미소니언 국립 미국사 박물관", "National Museum of American History", "object"),
}


def _first(v):
    if isinstance(v, list):
        v = v[0] if v else None
    if isinstance(v, dict):
        return v.get("content") or v.get("label")
    return v


def _free(ft: dict, key: str, label: str | None = None):
    for x in ft.get(key) or []:
        if label is None or (x.get("label") or "").lower().startswith(label):
            return x.get("content")
    return None


def record(row: dict) -> dict | None:
    c = row.get("content") or {}
    dn = c.get("descriptiveNonRepeating") or {}
    unit = row.get("unitCode") or dn.get("unit_code") or ""
    media = [m for m in ((dn.get("online_media") or {}).get("media") or [])
             if m.get("type") == "Images" and ((m.get("usage") or {}).get("access") == "CC0") and m.get("content")]
    if not media:
        return None
    m0 = media[0]
    base = m0["content"]
    if "ids.si.edu" not in base:
        return None
    ft = c.get("freetext") or {}
    ix = c.get("indexedStructured") or {}
    mid, mko, men, genre = UNITS.get(unit, ("si_" + unit.lower(), "스미소니언 " + unit, "Smithsonian " + unit, ""))
    title = (row.get("title") or _first(dn.get("title")) or "").strip()
    if not title:
        return None
    artist = re.split(r",\s*(?:born|active|died)\b", _free(ft, "name") or "")[0].strip()
    date = _free(ft, "date") or ""
    med = _free(ft, "physicalDescription", "medium") or _free(ft, "physicalDescription") or ""
    otype = " ".join(ix.get("object_type") or [])
    g = genre
    blob = f"{otype} {med}".lower()
    if re.search(r"photograph|gelatin|albumen|daguerreotype|tintype|cyanotype", blob):
        g = "photo_art"
    elif re.search(r"\bprint|etching|lithograph|woodcut|engraving|drawing", blob):
        g = "print"
    elif re.search(r"sculpture|bronze|marble", blob):
        g = "sculpture"
    elif re.search(r"painting|oil on|tempera|watercolor|ink on", blob):
        g = "painting" if (year_of(str(ix.get("date", [""])[0] if ix.get("date") else "")) or 0) < 1880 else "modern"
    topics = list(dict.fromkeys((ix.get("topic") or []) + (ix.get("object_type") or [])))[:20]
    sep = "&" if "?" in base else "?"
    return {
        "id": "si_" + re.sub(r"[^\w-]", "_", row.get("id") or dn.get("record_ID") or ""),
        "museum": mko, "museum_en": men, "museum_id": mid, "source": "Smithsonian Open Access",
        "title": title, "title_en": title, "artist": artist or "작가 미상", "artist_en": artist,
        "year": date, "medium": med, "dimensions": _free(ft, "physicalDescription", "dimension") or "",
        "classification": otype, "culture": " ".join(ix.get("culture") or [])[:80], "origin": " ".join(ix.get("place") or [])[:120],
        "subjects": topics, "genre": g, "license": "CC0", "is_public_domain": True,
        "remote_image_url": base + sep + "max=1920", "remote_thumb_url": base + sep + "max=500",
        "width": (m0.get("resources") or [{}])[0].get("width") if m0.get("resources") else None,
        "height": (m0.get("resources") or [{}])[0].get("height") if m0.get("resources") else None,
        "source_url": dn.get("record_link") or dn.get("guid") or "", "harvested_at": now_iso(),
    }


def collect(key: str, cursor: dict, budget: int, known: set, max_calls: int = 300, log=print) -> list[dict]:
    out: list[dict] = []
    calls = 0
    jobs = [("unit", u, f'unit_code:{u} AND online_media_type:Images AND media_usage:CC0') for u in UNITS]
    try:
        vocab = json.load(open(__import__("pathlib").Path(__file__).resolve().parents[3] / "config/search_vocab.json"))["concepts"]
        units = " OR ".join(f"unit_code:{u}" for u in UNITS)  # 주제 검색도 미술·사진·디자인 유닛 안에서만 (식물표본·시설 사진 제외)
        jobs += [("topic", c["id"], f'"{c["en"][0]}" AND ({units}) AND online_media_type:Images AND media_usage:CC0') for c in vocab if c.get("en")]
    except (OSError, ValueError, KeyError):
        pass
    per_job = max(30, budget // 12)
    for kind, jid, q in jobs:
        cur = cursor.setdefault(f"{kind}{'u' if kind == 'topic' else ''}:{jid}", {"start": 0})  # 주제 검색은 유닛 제한 뒤 새 커서(topicu)
        if cur.get("done"):
            continue
        got = 0
        while got < (per_job if kind == "unit" else 40) and calls < max_calls and len(out) < budget:
            d = get_json(API + "?" + urllib.parse.urlencode({"q": q, "start": cur["start"], "rows": 100, "api_key": key}))
            calls += 1
            rows = ((d or {}).get("response") or {}).get("rows") or []
            for row in rows:
                r = record(row)
                if not r or r["id"] in known:
                    continue
                if kind == "topic":
                    r["topics_kw"] = [jid]
                known.add(r["id"])
                out.append(r)
                got += 1
                if len(out) >= budget:
                    break
            cur["start"] += 100
            total = ((d or {}).get("response") or {}).get("rowCount") or 0
            if not rows or cur["start"] >= min(total, 10000):
                cur["done"] = True
                break
            time.sleep(0.3)
        if got:
            log(f"  [si/{jid}] +{got}")
        if calls >= max_calls or len(out) >= budget:
            break
    cursor["calls_last"] = calls
    return out
