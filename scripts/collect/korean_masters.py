#!/usr/bin/env python3
"""
조선·한국 거장 회화 수집기 — 위키미디어 공용의 작가별 분류(Category)를 따라 내려가며
퍼블릭 도메인 원화 사진만 모은다. 키 불필요. (위키데이터엔 정선·김홍도 작품 사진이 2~3점뿐이라 공용 분류를 쓴다.)

    python3 scripts/collect/korean_masters.py [--node ci] [--dry]

- 이미 받은 파일(id: cm_<파일명 해시>)은 건너뛰므로 여러 번 돌려도 중복되지 않는다.
- 작가는 config 의 KOREAN_MASTERS 표에서 한글·영문 이름을 정한다(작가 페이지 id 가 기존 것과 맞물리도록).
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time
import urllib.parse as up
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collect"))
from lib import catalog  # noqa: E402
from sources.common import NC_ND, OPEN_LICENSE, PD_LICENSE, commons_info, get_json, now_iso, sized  # noqa: E402

MUSEUM_ID = "korean_masters"
MUSEUM = "한국 회화 명작 (Korean Masters)"
# (한글 이름, 영문 이름, 생몰, 공용 분류 후보들)
KOREAN_MASTERS = [
    ("겸재 정선", "Jeong Seon", "1676–1759", ["Paintings by Jeong Seon", "Jeong Seon"]),
    ("단원 김홍도", "Kim Hong-do", "1745–1806?", ["Paintings by Kim Hong-do", "Kim Hong-do"]),
    ("혜원 신윤복", "Shin Yun-bok", "1758–?", ["Paintings by Shin Yun-bok", "Shin Yun-bok"]),
    ("추사 김정희", "Kim Jeong-hui", "1786–1856", ["Paintings by Kim Jeong-hui", "Kim Jeong-hui"]),
    ("오원 장승업", "Jang Seung-eop", "1843–1897", ["Paintings by Jang Seung-eop", "Jang Seung-eop"]),
    ("긍재 김득신", "Kim Deuk-sin", "1754–1822", ["Paintings by Kim Deuk-sin", "Kim Deuk-sin"]),
    ("이인문", "Yi In-mun", "1745–1821", ["Paintings by Yi In-mun", "Yi In-mun"]),
    ("현재 심사정", "Sim Sa-jeong", "1707–1769", ["Paintings by Sim Sa-jeong", "Sim Sa-jeong"]),
    ("공재 윤두서", "Yun Du-seo", "1668–1715", ["Paintings by Yun Du-seo", "Yun Du-seo"]),
    ("이암", "Yi Am", "1499–?", ["Paintings by Yi Am", "Yi Am"]),
    ("표암 강세황", "Kang Se-hwang", "1713–1791", ["Paintings by Kang Se-hwang", "Kang Se-hwang"]),
    ("안견", "An Gyeon", "15세기", ["Paintings by An Gyeon", "An Gyeon"]),
    ("조희룡", "Jo Hui-ryong", "1789–1866", ["Paintings by Jo Hui-ryong", "Jo Hui-ryong"]),
    ("김명국", "Kim Myeong-guk", "1600–?", ["Paintings by Kim Myeong-guk", "Kim Myeong-guk"]),
    ("소치 허련", "Heo Ryeon", "1809–1892", ["Paintings by Heo Ryeon", "Heo Ryeon"]),
    ("이정", "Yi Jeong (painter)", "1554–1626", ["Paintings by Yi Jeong", "Yi Jeong (painter)"]),
    ("김응환", "Kim Eung-hwan", "1742–1789", ["Paintings by Kim Eung-hwan", "Kim Eung-hwan"]),
    ("이재관", "Yi Jae-gwan", "1783–1837", ["Paintings by Yi Jae-gwan", "Yi Jae-gwan"]),
    ("남계우", "Nam Gye-u", "1811–1888", ["Paintings by Nam Gye-u", "Nam Gye-u"]),
    ("채용신", "Chae Yong-sin", "1850–1941", ["Paintings by Chae Yong-sin", "Chae Yong-sin"]),
    ("김준근", "Kim Jun-geun", "19세기", ["Paintings by Kim Jun-geun", "Kim Jun-geun"]),
    ("이한철", "Yi Han-cheol", "1812–1893?", ["Paintings by Yi Han-cheol", "Yi Han-cheol"]),
    ("신사임당", "Shin Saimdang", "1504–1551", ["Paintings by Shin Saimdang", "Shin Saimdang"]),
    ("최북", "Choe Buk", "1712–1786?", ["Paintings by Choe Buk", "Choe Buk"]),
    ("정수영", "Jeong Su-yeong", "1743–1831", ["Paintings by Jeong Su-yeong", "Jeong Su-yeong"]),
    ("변상벽", "Byeon Sang-byeok", "18세기", ["Paintings by Byeon Sang-byeok", "Byeon Sang-byeok"]),
    ("안중식", "An Jung-sik", "1861–1919", ["Paintings by An Jung-sik", "An Jung-sik"]),
    ("조석진", "Jo Seok-jin", "1853–1920", ["Paintings by Jo Seok-jin", "Jo Seok-jin"]),
    ("이도영", "Yi Do-yeong", "1884–1933", ["Paintings by Yi Do-yeong", "Yi Do-yeong"]),
    ("나혜석", "Na Hye-seok", "1896–1948", ["Paintings by Na Hye-seok", "Na Hye-seok"]),
    ("흥선대원군 이하응", "Heungseon Daewongun", "1820–1898", ["Paintings by Heungseon Daewongun", "Yi Ha-ung"]),
    ("김윤겸", "Kim Yun-gyeom", "1711–1775", ["Paintings by Kim Yun-gyeom", "Kim Yun-gyeom"]),
    ("이징", "Yi Jing", "1581–1645?", ["Paintings by Yi Jing", "Yi Jing"]),
    ("전기", "Jeon Gi", "1825–1854", ["Paintings by Jeon Gi", "Jeon Gi"]),
]
SKIP_CAT = re.compile(r"detail|residence|house|memorial|stamp|grave|tomb|museum|exhibition|statue|monument|book|portal", re.I)
SKIP_FILE = re.compile(r"detail|crop|part of|\bpart\b|cover|stamp|signature|seal|logo|map of|statue", re.I)
IMG_EXT = re.compile(r"\.(jpe?g|png|tiff?)$", re.I)
API = "https://commons.wikimedia.org/w/api.php"


def members(cat: str) -> list[dict]:
    q = {"action": "query", "list": "categorymembers", "cmtitle": "Category:" + cat, "cmtype": "file|subcat",
         "cmlimit": "500", "format": "json"}
    try:
        d = get_json(API + "?" + up.urlencode(q))
    except RuntimeError:
        return []
    return (d.get("query") or {}).get("categorymembers") or []


def files_of(root_cats: list[str], depth: int = 1, log=print) -> list[str]:
    seen_c: set[str] = set()
    files: list[str] = []
    for root in root_cats:
        frontier = [root]
        got_any = False
        for lvl in range(depth + 1):
            nxt = []
            for c in frontier:
                if c in seen_c:
                    continue
                seen_c.add(c)
                for m in members(c):
                    got_any = True
                    t = m["title"]
                    if m["ns"] == 6:
                        if IMG_EXT.search(t) and not SKIP_FILE.search(t):
                            files.append(t[5:])
                    elif m["ns"] == 14 and not SKIP_CAT.search(t):
                        nxt.append(t[9:])
                time.sleep(0.1)
            frontier = nxt
        if got_any:
            break  # 첫 후보 분류가 있으면 다음 후보(원 이름 분류)는 보지 않는다
    return list(dict.fromkeys(files))


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def search_files(en: str, limit: int = 100) -> list[str]:
    """분류가 없을 때: 공용 파일 검색. 파일 이름이나 작가 칸에 작가 이름이 있는 것만 쓴다(오귀속 방지)."""
    base = en.split(" (")[0]
    q = {"action": "query", "list": "search", "srsearch": f'"{base}" painting', "srnamespace": "6",
         "srlimit": str(min(limit, 50)), "format": "json"}
    try:
        d = get_json(API + "?" + up.urlencode(q))
    except RuntimeError:
        return []
    out = []
    for r in (d.get("query") or {}).get("search") or []:
        t = r["title"][5:]
        if IMG_EXT.search(t) and not SKIP_FILE.search(t):
            out.append(t)
    return out


def title_of(fname: str, en: str) -> str:
    t = IMG_EXT.sub("", fname).replace("_", " ")
    t = re.sub(r"^\s*(" + re.escape(en.split(" (")[0]) + r"|[A-Z][\w\-]+ [A-Z][\w\-]+)\s*[-–—:]\s*", "", t)
    t = re.sub(r"\s*[-–]\s*Google Art Project$", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -–")
    return t[:120]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default=None)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--only", default="", help="영문 이름 일부(쉼표로 여러 명)")
    a = ap.parse_args()
    node = catalog.current_node(a.node or "ci")
    works = catalog.node_dir(node) / "works.jsonl"
    known = set(catalog.load_catalog().keys())
    out: list[dict] = []
    tot = 0
    only = [x.strip().lower() for x in a.only.split(",") if x.strip()]
    for ko, en, life, cats in KOREAN_MASTERS:
        if only and not any(o in en.lower() for o in only):
            continue
        fl = files_of(cats)
        if not fl:
            time.sleep(3); fl = files_of(cats)  # 일시 오류 한 번 더
        by_search = False
        if not fl:
            fl = search_files(en)
            by_search = bool(fl)
        if not fl:
            print(f"  {ko}: 공용 분류·검색 결과 없음", flush=True)
            continue
        info = commons_info(fl, 1920)
        for _ in range(3):  # 일시 오류로 빠진 파일은 다시 묻는다
            miss = [f for f in fl if f not in info]
            if not miss:
                break
            time.sleep(5)
            info.update(commons_info(miss, 1920))
        n = 0
        for f in fl:
            rid = "cm_" + hashlib.sha1(f.encode()).hexdigest()[:14]
            if rid in known:
                continue
            im = info.get(f)
            if by_search and im and _norm(en.split(" (")[0]) not in _norm(f + " " + (im.get("artist") or "")):
                continue  # 검색으로 찾은 파일은 이름이 파일명·작가 칸에 있어야 한다
            lic = (im or {}).get("license") or ""
            if not im or NC_ND.search(lic) or not OPEN_LICENSE.search(lic):
                continue
            if (im.get("w") or 0) < 900 and (im.get("h") or 0) < 900:
                continue
            big = im["thumburl"] if ((im.get("w") or 0) > 1920 or im.get("mime") == "image/tiff") else im["url"]
            title = title_of(f, en)
            if not title:
                continue
            hangul = bool(re.search(r"[가-힣]", title))
            rec = {
                "id": rid, "museum": MUSEUM, "museum_en": "Korean Masters", "museum_id": MUSEUM_ID,
                "source": "Wikimedia Commons", "is_public_domain": True, "harvested_at": now_iso(), "collected_by": node,
                "title": title, "artist": ko, "artist_en": en.split(" (")[0],
                "classification": "Painting", "department": "Paintings",
                "remote_image_url": big, "remote_thumb_url": sized(im["thumburl"], 500) if (im.get("w") or 0) > 500 else im["url"],
                "width": im.get("w"), "height": im.get("h"),
                "license": "Public Domain" if PD_LICENSE.search(lic) else lic, "license_detail": lic,
                "credit": None if PD_LICENSE.search(lic) else (im.get("artist") or "Wikimedia Commons"),
                "license_url": None if PD_LICENSE.search(lic) else im.get("license_url"),
                "source_url": im.get("page"), "image_page": im.get("page"), "fame": 60,
                "subjects_ko": [] if hangul else [],
            }
            rec = {k: v for k, v in rec.items() if v not in (None, "", [])}
            out.append(rec)
            known.add(rid)
            n += 1
        print(f"  {ko}: 후보 {len(fl)}점 → 추가 {n}점", flush=True)
        if out and not a.dry:
            catalog.append_ledger(works, out)  # 작가 한 명이 끝날 때마다 저장
            tot += len(out); out = []
    print(f"총 {tot + len(out)}점", flush=True)


if __name__ == "__main__":
    main()
