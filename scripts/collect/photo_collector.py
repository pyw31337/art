#!/usr/bin/env python3
"""
풍경 사진 수집기 — 명화 외에 Momentum 같은 '느낌 있는 사진'을 액자 테마로 제공한다.

소스 (모두 무료·이용 허락된 사진만, 이미지는 각 CDN 에서 직접 보여준다 → 저장 비용 0원)
  commons   위키미디어 공용 '알찬 사진(Featured pictures)' — 커뮤니티 심사를 통과한 고화질 사진. CC BY/BY-SA/CC0/PD. 키 불필요
  commons_qi 위키미디어 공용 '우수 사진(Quality images)' 테마 검색 — 수십만 장 규모. 키 불필요
  nasa      NASA 이미지 라이브러리 — 우주·지구 사진. 퍼블릭 도메인. 키 불필요
  pexels    PEXELS_API_KEY 가 있으면 (무료 키, 시간당 200회) — Pexels 라이선스(무료 사용, 출처 표기 권장)
  unsplash  UNSPLASH_ACCESS_KEY 가 있으면 (무료 키, 데모 시간당 50회) — Unsplash 라이선스(무료 사용, 출처 표기)
  nps       미국 국립공원관리청(NPS) 공원 사진 — 직원이 찍은 'NPS' 표기 사진만(미국 정부 저작물 = 퍼블릭 도메인).
            NPS_API_KEY(무료, api.data.gov) 가 없으면 공용 DEMO_KEY 로 하루 1회 요청. 원본은 nps.gov 에서 직접 보여주고
            목록용 작은 썸네일(480px WebP)만 R2 에 SHA-256 이름으로 올린다

사진 등급(grade) — 액자 재생 순서에 쓴다 (scripts/build_site_data.py photo_rank)
  featured 위키미디어 알찬 사진 · pro Unsplash/Pexels · nps · nasa · quality 위키미디어 우수 사진
  orig_w/orig_h 에 원본 해상도를 기록한다 (w/h 는 화면에 쓰는 이미지 크기)

규칙
  - 가로로 넓고(가로/세로 ≥ 1.25) 충분히 큰(가로 ≥ 1600px) 사진만 — 전체화면 액자용
  - 사진마다 작가·라이선스·원본 주소를 저장하고 화면에 표시한다 (CC BY/BY-SA 의무)
  - 노드별 원장 data/catalog/<node>/photos.jsonl, 커서 data/state/<node>/photo_state.json (재개 가능)

  python3 scripts/collect/photo_collector.py --per-theme 40
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402

UA = "LetsArt-Photo/1.0 (+https://github.com/pyw31337/art; open-licensed photo gallery)"

# 사진 테마: id, 이름, 설명, 위키미디어 공용 분류, NASA 검색어, Pexels/Unsplash 검색어
PHOTO_THEMES = [
    ("p-mountains", "산과 호수", "고요한 산봉우리와 맑은 호수",
     ["Featured pictures of mountains", "Featured pictures of lakes", "Featured pictures of glaciers", "Featured pictures of landscapes"], [], "mountain lake landscape"),
    ("p-sea", "바다와 해안", "파도, 절벽, 해변의 수평선",
     ["Featured pictures of coasts", "Featured pictures of beaches", "Featured pictures of seascapes", "Featured pictures of islands"], [], "ocean coast sea"),
    ("p-forest", "숲과 들판", "초록 숲길과 넓은 들판",
     ["Featured pictures of forests", "Featured pictures of trees", "Featured pictures of fields", "Featured pictures of meadows"], [], "forest meadow nature"),
    ("p-waterfall", "폭포와 계곡", "쏟아지는 물줄기와 협곡",
     ["Featured pictures of waterfalls", "Featured pictures of rivers", "Featured pictures of canyons"], [], "waterfall river canyon"),
    ("p-city", "도시와 건축", "도시의 풍경과 아름다운 건축",
     ["Featured pictures of cityscapes", "Featured pictures of skylines", "Featured pictures of architecture", "Featured pictures of churches", "Featured pictures of bridges"], [], "city architecture skyline"),
    ("p-sky", "노을과 하늘", "해질녘 하늘과 구름",
     ["Featured pictures of sunsets", "Featured pictures of sunrises", "Featured pictures of clouds", "Featured pictures of weather"], [], "sunset sky clouds"),
    ("p-night", "밤하늘과 별", "은하수, 오로라, 별빛",
     ["Featured pictures of night skies", "Featured pictures of auroras", "Featured pictures of the Milky Way", "Featured pictures of astronomy"],
     ["aurora from space station", "milky way"], "night sky stars aurora"),
    ("p-space", "우주", "허블·웹 망원경이 본 우주와 지구",
     [], ["nebula hubble", "galaxy webb", "earth from space", "star cluster"], ""),
    ("p-winter", "눈 내린 풍경", "하얀 눈과 겨울 풍경",
     ["Featured pictures of snow", "Featured pictures of winter"], [], "snow winter landscape"),
    ("p-desert", "사막과 대지", "모래 언덕과 붉은 대지",
     ["Featured pictures of deserts", "Featured pictures of sand dunes"], [], "desert dunes"),
]
THEME_NAMES = {t[0]: (t[1], t[2]) for t in PHOTO_THEMES}


def http_json(url: str, headers: dict | None = None, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:  # type: ignore[attr-defined]
            last = e
            if e.code == 429:
                time.sleep(20 * (i + 1))  # 요청 제한 → 충분히 쉬었다가
            else:
                time.sleep(3)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3)
    raise RuntimeError(f"{url[:90]} … {last}")


def strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


def good_size(w, h) -> bool:
    try:
        return int(w) >= 1600 and int(w) / max(1, int(h)) >= 1.25
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------------ Wikimedia Commons
COMMONS_PROPS = {"prop": "imageinfo", "iiprop": "url|size|extmetadata|mime",
                 "iiurlwidth": "1920",  # 위키미디어 표준 썸네일 폭(…960, 1280, 1920, 3840) 중 하나여야 빠르게 캐시된다
                 "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|ImageDescription|ObjectName|Credit",
                 "action": "query", "format": "json", "maxlag": "5"}
# 위키미디어 '우수 사진(Quality images)' 검색어 — 커뮤니티가 기술적 품질을 심사한 수십만 장 중 테마에 맞는 사진 (키 불필요)
QI_SEARCH = {
    "p-mountains": ["mountain lake", "alpine landscape", "mountain panorama"],
    "p-sea": ["sea coast", "beach sunset", "cliffs ocean"],
    "p-forest": ["forest path", "meadow landscape", "autumn forest"],
    "p-waterfall": ["waterfall", "river canyon"],
    "p-city": ["city skyline", "old town square", "cathedral exterior"],
    "p-sky": ["sunset clouds", "sunrise landscape"],
    "p-night": ["night sky stars", "milky way", "city at night"],
    "p-winter": ["snow landscape", "winter forest"],
    "p-desert": ["sand dunes", "desert landscape"],
}


def _commons_rows(d: dict, theme_id: str, known: set, grade: str) -> list[dict]:
    out = []
    for p in ((d.get("query") or {}).get("pages") or {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        if ii.get("mime") not in ("image/jpeg", "image/png", "image/webp") or not good_size(ii.get("width"), ii.get("height")):
            continue
        pid = f"wc_{p['pageid']}"
        if pid in known:
            continue
        md = ii.get("extmetadata") or {}
        val = lambda k: strip_html((md.get(k) or {}).get("value", ""))  # noqa: E731
        lic = val("LicenseShortName") or "CC"
        if re.search(r"\bNC\b|\bND\b|non-?commercial", lic, re.I):
            continue  # 비영리·변경금지 라이선스는 제외
        title = val("ObjectName") or re.sub(r"^File:|\.\w+$", "", p.get("title", "")).replace("_", " ")
        thumb = re.sub(r"/\d+px-", "/500px-", ii.get("thumburl") or "")
        w = min(1920, int(ii["width"]))
        out.append({"id": pid, "kind": "photo", "source": "commons", "title": title[:140], "creator": val("Artist")[:120] or "Wikimedia Commons",
                    "license": lic, "license_url": val("LicenseUrl"), "source_url": ii.get("descriptionurl"),
                    "img": ii.get("thumburl") or ii.get("url"), "thumb": thumb or ii.get("thumburl"),
                    "w": w, "h": round(int(ii["height"]) * w / int(ii["width"])), "grade": grade,
                    "orig_w": int(ii["width"]), "orig_h": int(ii["height"]),
                    "desc_en": val("ImageDescription")[:600], "themes": [theme_id], "harvested_at": catalog.now_iso()})
        known.add(pid)
    return out


def commons(theme_id: str, cats: list[str], cursor: dict, budget: int, known: set) -> list[dict]:
    """알찬 사진(Featured pictures) 분류에서."""
    out = []
    for cat in cats:
        if len(out) >= budget:
            break
        cont = (cursor.get(cat) or {})
        if cont.get("done"):
            continue
        q = {**COMMONS_PROPS, "generator": "categorymembers", "gcmtitle": "Category:" + cat, "gcmtype": "file", "gcmlimit": "50"}
        q.update(cont.get("continue") or {})
        d = http_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(q))
        out += _commons_rows(d, theme_id, known, "featured")
        cursor[cat] = {"continue": d.get("continue"), "done": "continue" not in d}
        time.sleep(1.2)
    return out


def commons_qi(theme_id: str, words: list[str], cursor: dict, budget: int, known: set) -> list[dict]:
    """우수 사진(Quality images) 검색으로 — 테마당 수천 장까지 늘릴 수 있다."""
    out = []
    for w in words:
        if len(out) >= budget:
            break
        cur = cursor.get(w) or {}
        if cur.get("done"):
            continue
        q = {**COMMONS_PROPS, "generator": "search", "gsrnamespace": "6", "gsrlimit": "50",
             "gsrsearch": f'incategory:"Quality_images" filetype:bitmap {w}', "gsroffset": str(cur.get("offset", 0))}
        d = http_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(q))
        out += _commons_rows(d, theme_id, known, "quality")
        nxt = ((d.get("continue") or {}).get("gsroffset"))
        cursor[w] = {"offset": nxt or 0, "done": nxt is None or int(nxt) >= 9950}
        time.sleep(1.2)
    return out


def topic_themes() -> list[tuple[str, list[str]]]:
    """config/themes.json 의 오브제·일상·날씨·명절·분위기 테마 → (테마 id, 공용 검색어들)."""
    try:
        cfg = json.loads((ROOT / "config" / "themes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [(t["id"], t["photo_q"]) for t in cfg.get("themes", []) if t.get("photo_q")]


def commons_topics(theme_id: str, words: list[str], cursor: dict, budget: int, known: set) -> list[dict]:
    """주제 사진(오브제·일상·날씨·명절): 알찬 사진 → 우수 사진 순으로 검색. 테마 id 는 topics 에 기록
    (빌드가 config/themes.json 규칙으로 명화·사진을 함께 묶는다)."""
    out = []
    for w in words:
        if len(out) >= budget:
            break
        for cat, grade in (("Featured_pictures_on_Wikimedia_Commons", "featured"), ("Quality_images", "quality")):
            key = f"{grade}:{w}"
            cur = cursor.get(key) or {}
            if cur.get("done") or len(out) >= budget:
                continue
            q = {**COMMONS_PROPS, "generator": "search", "gsrnamespace": "6", "gsrlimit": "50",
                 "gsrsearch": f'incategory:"{cat}" filetype:bitmap {w}', "gsroffset": str(cur.get("offset", 0))}
            d = http_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(q))
            rows = _commons_rows(d, theme_id, known, grade)
            for r in rows:
                r["themes"], r["topics"], r["topic_q"] = [], [theme_id], w
            out += rows
            nxt = ((d.get("continue") or {}).get("gsroffset"))
            cursor[key] = {"offset": nxt or 0, "done": nxt is None or int(nxt) >= 600}
            time.sleep(1.0)
    return out


# ------------------------------------------------------------------ NASA
def nasa(theme_id: str, queries: list[str], cursor: dict, budget: int, known: set) -> list[dict]:
    out = []
    for q in queries:
        if len(out) >= budget:
            break
        page = int((cursor.get(q) or {}).get("page", 1))
        if (cursor.get(q) or {}).get("done"):
            continue
        d = http_json("https://images-api.nasa.gov/search?" + urllib.parse.urlencode({"q": q, "media_type": "image", "page": page, "page_size": 50}))
        items = (d.get("collection") or {}).get("items") or []
        for it in items:
            data = (it.get("data") or [{}])[0]
            nid = data.get("nasa_id")
            if not nid:
                continue
            pid = "nasa_" + re.sub(r"[^\w-]", "_", nid)
            title = data.get("title") or nid
            if " " not in title.strip():  # 'iss066e146457' 같은 파일 번호 → 설명 첫 문장을 제목으로
                first = re.split(r"(?<=[.!?])\s", strip_html(data.get("description") or ""))[0]
                title = first[:110] if len(first) > 8 else "NASA 이미지 " + title
            # 회의·인물 사진은 빼고 관측·풍경 사진만
            if pid in known or re.search(r"\b(meeting|press|portrait|ceremony|award|visit|briefing|workshop|crew|astronaut .* (training|suit))\b", title, re.I):
                continue
            # 실제로 있는 파일 크기만 쓴다 (항목마다 ~large/~medium 이 없는 경우가 있음)
            try:
                hrefs = [x["href"] for x in (http_json(f"https://images-api.nasa.gov/asset/{urllib.parse.quote(nid)}").get("collection") or {}).get("items", [])]
            except RuntimeError:
                continue
            pick = lambda *names: next((h for n in names for h in hrefs if h.lower().endswith(n)), None)  # noqa: E731
            img = pick("~large.jpg", "~orig.jpg")
            thumb = pick("~medium.jpg", "~small.jpg", "~thumb.jpg")
            if not img or not thumb:
                continue
            out.append({"id": pid, "kind": "photo", "source": "nasa", "title": title[:140], "creator": data.get("photographer") or data.get("center") or "NASA",
                        "license": "Public Domain", "license_url": "https://www.nasa.gov/nasa-brand-center/images-and-media/",
                        "source_url": f"https://images.nasa.gov/details/{urllib.parse.quote(nid)}",
                        "img": img.replace("http://", "https://"), "thumb": thumb.replace("http://", "https://"), "w": None, "h": None, "grade": "nasa",
                        "desc_en": strip_html(data.get("description") or "")[:600], "themes": [theme_id], "harvested_at": catalog.now_iso()})
            known.add(pid)
            if len(out) >= budget:
                break
        cursor[q] = {"page": page + 1, "done": len(items) < 50}
        time.sleep(1)
    return out


# ------------------------------------------------------------------ Pexels / Unsplash (키가 있을 때만)
def pexels(theme_id: str, query: str, cursor: dict, budget: int, known: set) -> list[dict]:
    key = os.environ.get("PEXELS_API_KEY")
    if not key or not query:
        return []
    page = int(cursor.get("page", 1))
    d = http_json("https://api.pexels.com/v1/search?" + urllib.parse.urlencode({"query": query, "orientation": "landscape", "size": "large", "per_page": 80, "page": page}),
                  headers={"Authorization": key})
    out = []
    for p in d.get("photos", []):
        pid = f"px_{p['id']}"
        if pid in known or not good_size(p.get("width"), p.get("height")):
            continue
        src = p.get("src") or {}
        out.append({"id": pid, "kind": "photo", "source": "pexels", "title": (p.get("alt") or "Pexels photo")[:140], "creator": p.get("photographer") or "Pexels",
                    "license": "Pexels License", "license_url": "https://www.pexels.com/license/", "source_url": p.get("url"),
                    "img": (src.get("original") or "") + "?auto=compress&cs=tinysrgb&w=2400", "thumb": src.get("medium"),
                    "w": 2400, "h": round(2400 * p["height"] / p["width"]), "grade": "pro", "orig_w": p["width"], "orig_h": p["height"],
                    "themes": [theme_id], "harvested_at": catalog.now_iso()})
        known.add(pid)
        if len(out) >= budget:
            break
    cursor["page"] = page + 1
    return out


def unsplash(theme_id: str, query: str, cursor: dict, budget: int, known: set) -> list[dict]:
    key = os.environ.get("UNSPLASH_ACCESS_KEY")
    if not key or not query:
        return []
    page = int(cursor.get("page", 1))
    d = http_json("https://api.unsplash.com/search/photos?" + urllib.parse.urlencode({"query": query, "orientation": "landscape", "per_page": 30, "page": page}),
                  headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"})
    out = []
    for p in d.get("results", []):
        pid = f"us_{p['id']}"
        if pid in known or not good_size(p.get("width"), p.get("height")):
            continue
        u = p.get("urls") or {}
        user = p.get("user") or {}
        out.append({"id": pid, "kind": "photo", "source": "unsplash", "title": (p.get("alt_description") or p.get("description") or "Unsplash photo")[:140],
                    "creator": user.get("name") or "Unsplash", "license": "Unsplash License", "license_url": "https://unsplash.com/license",
                    "source_url": (p.get("links") or {}).get("html"), "img": (u.get("raw") or "") + "&w=2400&q=80&fm=jpg&fit=max",
                    "thumb": u.get("small"), "w": 2400, "h": round(2400 * p["height"] / p["width"]), "grade": "pro", "orig_w": p["width"], "orig_h": p["height"],
                    "themes": [theme_id], "harvested_at": catalog.now_iso()})
        known.add(pid)
        if len(out) >= budget:
            break
    cursor["page"] = page + 1
    return out


# ------------------------------------------------------------------ NPS (미국 국립공원관리청)
NPS_THEMES = [  # 제목·설명 단어 → 사진 테마 (먼저 맞는 것)
    ("p-night", r"\b(night sk|milky way|stars?|starry|aurora|astronom)"),
    ("p-sky", r"\b(sunset|sunrise|dusk|dawn|twilight|clouds?|rainbow|golden hour)\b"),
    ("p-winter", r"\b(snow\w*|winter|frost\w*|ice|icy|frozen)\b"),
    ("p-sea", r"\b(coast\w*|beach\w*|ocean|sea|shore\w*|bay|cove|tide\w*|surf|island|lighthouse|cliffs?)\b"),
    ("p-desert", r"\b(desert|dunes?|sand|mesa|badlands?|arch(es)?|hoodoo\w*|slickrock)\b"),
    ("p-waterfall", r"\b(falls|waterfall|cascade\w*|canyon|gorge|river|creek|stream|rapids)\b"),
    ("p-mountains", r"\b(mountains?|peaks?|summit|ridge|glacier\w*|lake|volcan\w*|valley|vista|overlook|panorama)\b"),
    ("p-forest", r"\b(forest|woods|trees?|redwoods?|sequoias?|meadows?|prairie|grassland|wildflowers?|marsh|wetlands?|swamp|fall colou?rs?|autumn|foliage)\b"),
]
# 안내·시설·사람·행사 사진은 액자에 맞지 않아 뺀다
NPS_SKIP = re.compile(r"\b(sign|fee|pass|pet|dog|visitor|ranger|program|junior|kids?|children|student|people|volunteer|staff|parking|lot|road|exhibit|"
                      r"museum|map|building|house|cabin|church|statue|memorial|monument sign|plaque|cannon|grave|cemetery|tour|boat tour|bus|shuttle|"
                      r"campground|campsite|picnic|restroom|entrance|center|store|ceremony|event|festival|reenact\w*|uniform|portrait|bike|biking|"
                      r"fishing|hunting|kayak\w*|canoe\w*|skating|ski\w*|climb\w*|hik(er|ers|ing)|trail ?head|boardwalk|lodge|hotel|bird|deer|bear|"
                      r"buck|elk|bison|wolf|fox|turtle|snake|whale|seal|insect|butterfl\w*|flower close|horses?|plover|swallows?|salmon|fish|boat\w*|"
                      r"recreation|homestead|fort|ruins?|kiva|tower|bridge|dam|mill|fence|wagons?|trains?|cars?|trucks?|birds?|orchards?|driving|shelling|ferry|ferries|interior|room|artifact|"
                      r"swim\w*|camp\w*|rv|tent|selfie|group|family|crowd|walk\w*|bench)\b", re.I)
# 자연 풍경 위주 공원 유형만 (역사 유적지·전적지·기념관 사진은 건물·행사가 대부분)
NPS_NATURE = re.compile(r"National Park|Seashore|Lakeshore|Preserve|Recreation Area|National Monument|Wild (and Scenic )?River|Scenic River|Riverway|Reserve|Parkway", re.I)


def _jpeg_size(url: str) -> tuple[int, int] | None:
    """앞 64KB 만 받아 원본 해상도를 읽는다 (큰 원본을 통째로 받지 않으려고)."""
    from PIL import Image
    import io
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-65535"})
        with urllib.request.urlopen(req, timeout=40) as r:
            return Image.open(io.BytesIO(r.read())).size
    except Exception:  # noqa: BLE001
        return None


def _nps_thumb(url: str, r2) -> str | None:
    """원본을 받아 480px WebP 썸네일을 만들고 R2 에 SHA-256 이름으로 올린다 (RULE #74, 중복 저장 없음)."""
    from lib import media, r2 as r2lib
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=90) as r:
            raw = r.read()
        data, _, _ = media.to_webp(raw, 480, 80)
        key = f"att/v1/blobs/{media.sha256(data)}.webp"
        r2.put(key, data, "image/webp")  # 같은 키가 있으면 올리지 않음
        return r2lib.public_url(key)
    except Exception as e:  # noqa: BLE001
        print(f"    ! NPS 썸네일 실패: {e}", file=sys.stderr)
        return None


def nps(cursor: dict, budget: int, known: set) -> list[dict]:
    """공원 475곳의 대표 사진에서 풍경 사진만. 공원 목록은 요청 1번(limit=500)으로 받는다."""
    key = os.environ.get("NPS_API_KEY") or "DEMO_KEY"
    today = catalog.now_iso()[:10]
    if key == "DEMO_KEY" and cursor.get("fetched") == today:
        return []  # 공용 키는 하루 요청 수가 적어 하루 1번만
    from lib.r2 import R2
    r2 = R2()
    if not r2.available:
        print("    ! R2 키가 없어 NPS 사진은 건너뜁니다 (썸네일 저장 필요)", file=sys.stderr)
        return []
    d = http_json("https://developer.nps.gov/api/v1/parks?" + urllib.parse.urlencode({"limit": 500, "start": 0, "fields": "images", "api_key": key}))
    cursor["fetched"] = today
    seen = set(cursor.get("seen") or [])
    pending = []
    for park in d.get("data") or []:
        for im in park.get("images") or []:
            url = (im.get("url") or "").replace("http://", "https://")
            pid = "nps_" + hashlib.sha1(url.encode()).hexdigest()[:16]
            if url and pid not in known and pid not in seen:
                pending.append({**im, "pid": pid, "park": park.get("fullName") or "", "code": park.get("parkCode") or "", "url": url,
                                "designation": park.get("designation") or park.get("fullName") or ""})
    cursor["left"] = len(pending)
    out = []
    while pending and len(out) < budget:
        im = pending.pop(0)
        cursor["left"] = len(pending)
        seen.add(im["pid"])
        credit = (im.get("credit") or "").strip()
        text = " ".join([im.get("title") or "", im.get("altText") or ""])  # 테마는 제목·대체 텍스트로만 (긴 설명은 엉뚱한 단어가 많다)
        # 'NPS …' 표기 사진만 = 직원 촬영, 미국 정부 저작물(퍼블릭 도메인). 외부 작가 사진은 저작권이 남아 있어 뺀다
        if (not re.match(r"^\s*(NPS|National Park Service)\b", credit, re.I) or not NPS_NATURE.search(im["designation"])
                or NPS_SKIP.search(text + " " + (im.get("caption") or ""))):
            continue
        theme = next((t for t, rx in NPS_THEMES if re.search(rx, text, re.I)), None)
        if not theme:
            continue
        size = _jpeg_size(im["url"])
        if not size or not good_size(*size):
            continue
        thumb = _nps_thumb(im["url"], r2)
        if not thumb:
            continue
        title = re.sub(r"^\d+[_\s.-]+", "", im.get("title") or "").strip() or im["park"]
        who = re.sub(r"^\s*(NPS|National Park Service)\s*(photo|image)?\s*[/:,-]?\s*", "", credit, flags=re.I).strip()
        ow, oh = size
        out.append({"id": im["pid"], "kind": "photo", "source": "nps", "title": f"{title} · {im['park']}"[:140],
                    "creator": f"NPS / {who}" if who else "National Park Service", "license": "Public Domain",
                    "license_url": "https://www.nps.gov/aboutus/disclaimer.htm", "source_url": f"https://www.nps.gov/{im['code']}/index.htm",
                    "img": im["url"], "thumb": thumb, "w": ow, "h": oh, "grade": "nps", "orig_w": ow, "orig_h": oh,
                    "desc_en": strip_html(im.get("caption") or im.get("altText") or "")[:600], "themes": [theme], "harvested_at": catalog.now_iso()})
        known.add(im["pid"])
        time.sleep(0.3)
    cursor["seen"] = sorted(seen)
    return out


def load_known_photos() -> set:
    known = set()
    for node in catalog.all_nodes_on_disk():
        for r in catalog.read_ledger(catalog.node_dir(node) / "photos.jsonl"):
            known.add(r["id"])
    return known


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--per-theme", type=int, default=40, help="테마·소스별 이번 실행 신규 상한")
    ap.add_argument("--sources", default="commons,commons_qi,nasa,pexels,unsplash,nps,topics")  # topics: 오브제·일상·날씨·명절 주제 사진 (config/themes.json)
    ap.add_argument("--per-topic", type=int, default=30, help="주제 사진(오브제·일상·날씨·명절) 테마별 이번 실행 신규 상한")
    ap.add_argument("--nps-budget", type=int, default=150, help="NPS 이번 실행 신규 상한 (원본을 받아 썸네일을 만드므로 적당히)")
    a = ap.parse_args()
    node = catalog.current_node(a.node)
    state_path = catalog.state_dir(node) / "photo_state.json"
    state = catalog.load_json(state_path, {}) or {}
    known = load_known_photos()
    ledger = catalog.node_dir(node) / "photos.jsonl"
    srcs = set(a.sources.split(","))
    total = 0
    for tid, name, _, cats, nasa_q, query in PHOTO_THEMES:
        for src, fn, arg in (("commons", commons, cats), ("commons_qi", commons_qi, QI_SEARCH.get(tid, [])), ("nasa", nasa, nasa_q),
                             ("pexels", pexels, query), ("unsplash", unsplash, query)):
            if src not in srcs or not arg:
                continue
            cur = state.setdefault(src, {}).setdefault(tid, {})
            try:
                rows = fn(tid, arg, cur, a.per_theme, known)
            except Exception as e:  # noqa: BLE001
                print(f"  ! {src}/{name}: {e}", file=sys.stderr)
                continue
            catalog.append_ledger(ledger, rows)
            catalog.save_json(state_path, state)
            total += len(rows)
            if rows:
                print(f"  {src}/{name}: +{len(rows)}")
    if "topics" in srcs:
        for tid, words in topic_themes():
            cur = state.setdefault("topics", {}).setdefault(tid, {})
            try:
                rows = commons_topics(tid, words, cur, a.per_topic, known)
            except Exception as e:  # noqa: BLE001
                print(f"  ! topics/{tid}: {e}", file=sys.stderr)
                continue
            catalog.append_ledger(ledger, rows)
            catalog.save_json(state_path, state)
            total += len(rows)
            if rows:
                print(f"  topics/{tid}: +{len(rows)}")
    if "nps" in srcs:
        cur = state.setdefault("nps", {})
        try:
            rows = nps(cur, a.nps_budget, known)
            catalog.append_ledger(ledger, rows)
            total += len(rows)
            by = {}
            for r in rows:
                by[r["themes"][0]] = by.get(r["themes"][0], 0) + 1
            print(f"  nps: +{len(rows)} {by} · 남은 후보 {cur.get('left', 0)}장")
        except Exception as e:  # noqa: BLE001
            print(f"  ! nps: {e}", file=sys.stderr)
        catalog.save_json(state_path, state)
    print(f"[photos] 신규 {total}장 · 누적 {len(known):,}장")


if __name__ == "__main__":
    main()
