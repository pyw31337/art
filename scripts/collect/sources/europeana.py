"""
유로피아나 (Europeana Search API v2, 키 EUROPEANA_API_KEY) — 유럽 수천 기관의 디지털 소장품.

  reusability=open (PD·CC0·CC BY·CC BY-SA) · TYPE:IMAGE · 큰 이미지만, https 로 열리는 원본 이미지(edmIsShownBy)가 있는 것만
  검색: 회화(what:painting) + 통합 검색 개념(config/search_vocab.json 영어 낱말) 주제 검색
  CC BY/BY-SA 는 제공 기관·작가를 credit 에, 라이선스 주소를 license_url 에 남긴다 (화면 출처 표시)
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.parse
from pathlib import Path

from .common import get_json, now_iso, year_of

API = "https://api.europeana.eu/record/v2/search.json"
ROOT = Path(__file__).resolve().parents[3]


def lic_of(url: str) -> tuple[str, str] | None:
    u = (url or "").lower()
    if "publicdomain/mark" in u:
        return "Public Domain", url
    if "publicdomain/zero" in u:
        return "CC0", url
    if "/licenses/by-sa/" in u:
        return "CC BY-SA " + (re.search(r"/(\d\.\d)", u) or [None, "4.0"])[1], url
    if "/licenses/by/" in u:
        return "CC BY " + (re.search(r"/(\d\.\d)", u) or [None, "4.0"])[1], url
    return None  # NC·ND·저작권 보호 등은 받지 않는다


def _f(v):
    return (v[0] if isinstance(v, list) and v else v) or ""


def record(it: dict, kw: str | None, what: str | None = None) -> dict | None:
    lic = lic_of(_f(it.get("rights")))
    img = _f(it.get("edmIsShownBy"))
    if not lic or not img.startswith("https://"):
        return None
    title = _f(it.get("title")).strip()
    if not title:
        return None
    creator = _f(it.get("dcCreator"))
    if re.match(r"^https?://", creator):
        creator = ""
    provider = _f(it.get("dataProvider"))
    year = _f(it.get("year"))
    thumb = _f(it.get("edmPreview")) or img
    eid = it.get("id") or ""
    typ = " ".join((it.get("dcTypeLangAware") or {}).get("en", []) if isinstance(it.get("dcTypeLangAware"), dict) else [])
    g = ""
    if re.search(r"photograph", typ, re.I):
        g = "photo_art"
    elif re.search(r"print|drawing|engraving|etching", typ, re.I):
        g = "print"
    elif re.search(r"sculpture", typ, re.I):
        g = "sculpture"
    elif re.search(r"painting", typ, re.I):
        g = "painting" if (year_of(year) or 0) < 1880 else "modern"
    if not g and what:
        g = {"photograph": "photo_art", "drawing": "print"}.get(what) or ("painting" if (year_of(year) or 0) < 1880 else "modern")
    pd = lic[0] in ("Public Domain", "CC0")
    return {
        "id": "eu_" + hashlib.sha1(eid.encode()).hexdigest()[:16], "europeana_id": eid,
        "museum": "유로피아나 · " + provider if provider else "유로피아나", "museum_en": provider, "museum_id": "europeana",
        "source": "Europeana", "title": title[:160], "title_en": title[:160], "artist": creator or "작가 미상", "artist_en": creator,
        "year": year, "medium": "", "classification": typ, "origin": _f(it.get("country")), "genre": g,
        "subjects": [kw] if kw else [], "topics_kw": [kw] if kw else [],
        "license": lic[0], "license_url": lic[1], "is_public_domain": pd,
        "credit": None if pd else ", ".join(x for x in (creator, provider) if x) or "Europeana",
        "remote_image_url": img, "remote_thumb_url": thumb,
        # guid 에는 utm_campaign=<키> 가 붙어 오므로 쿼리를 버리고 깨끗한 주소만 남긴다
        "source_url": f"https://www.europeana.eu/item{eid}", "harvested_at": now_iso(),
    }


def collect(key: str, cursor: dict, budget: int, known: set, max_calls: int = 120, log=print) -> list[dict]:
    jobs = [("what", "painting", "what:painting"), ("what", "photograph", "what:photograph"), ("what", "drawing", "what:drawing")]
    try:
        vocab = json.loads((ROOT / "config/search_vocab.json").read_text(encoding="utf-8"))["concepts"]
        jobs += [("topic", c["id"], c["en"][0]) for c in vocab if c.get("en")]
    except (OSError, ValueError, KeyError):
        pass
    out, calls = [], 0
    start = int(cursor.get("rr", 0)) % len(jobs)
    order = jobs[start:] + jobs[:start]
    used = 0
    for kind, jid, q in order:
        if calls >= max_calls or len(out) >= budget:
            break
        used += 1
        cur = cursor.setdefault(f"{kind}:{jid}", {"cursor": "*"})
        if cur.get("done"):
            continue
        params = [("wskey", key), ("query", q), ("reusability", "open"), ("media", "true"), ("qf", "TYPE:IMAGE"),
                  ("qf", "IMAGE_SIZE:large"), ("qf", "IMAGE_SIZE:extra_large"), ("rows", "100"), ("cursor", cur["cursor"]),
                  ("profile", "standard")]
        d = get_json(API + "?" + urllib.parse.urlencode(params))
        calls += 1
        got = 0
        for it in (d or {}).get("items") or []:
            r = record(it, jid if kind == "topic" else None, jid if kind == "what" else None)
            if not r or r["id"] in known:
                continue
            known.add(r["id"])
            out.append(r)
            got += 1
            if len(out) >= budget:
                break
        nxt = (d or {}).get("nextCursor")
        cur["cursor"] = nxt or "*"
        cur["done"] = not nxt
        if got:
            log(f"  [europeana/{jid}] +{got}")
        time.sleep(0.5)
    cursor["rr"] = (start + used) % len(jobs)
    return out
