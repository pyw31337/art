"""수집 소스 공용 도구: HTTP, 위키미디어 공용 이미지 정보, 라이선스 판정."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

UA = "LetsArt-Collector/3.0 (https://github.com/pyw31337/art; open-access art frame)"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Blocked(RuntimeError):
    """403 — 인증·허용 문제가 아니라 클라우드 IP 차단/봇 차단일 가능성이 큰 응답."""


def get_json(url: str, headers: dict | None = None, retries: int = 4, timeout: int = 60, data: bytes | None = None,
             retry_403: bool = True):
    # retry_403=False: 403 을 기다렸다 다시 두드리지 않고 바로 Blocked 로 알린다 (2026-12-24, met 호출량 완화)
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=h, data=data)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 404):
                break
            if e.code == 403:
                # Met 처럼 GitHub 러너 IP 를 403 으로 막는 소스가 있다 → 짧게 여러 번 두드리지 않고 간격을 크게 늘려 재시도
                if not retry_403:
                    break
                time.sleep(10 * (attempt + 1))
                continue
            time.sleep((15 if e.code == 429 else 2) * (attempt + 1))
        except Exception as e:  # noqa: BLE001 - 네트워크 오류는 재시도
            last = e
            time.sleep(2 * (attempt + 1))
    msg = f"GET 실패: {url[:120]} ({last})"
    if isinstance(last, urllib.error.HTTPError) and last.code == 403:
        raise Blocked(msg)
    raise RuntimeError(msg)


def sparql(query: str, timeout: int = 90) -> list[dict]:
    """위키데이터 SPARQL → 바인딩 목록 (값만 꺼낸 dict)."""
    d = get_json("https://query.wikidata.org/sparql", {"Accept": "application/sparql-results+json",
                                                       "Content-Type": "application/x-www-form-urlencoded"},
                 timeout=timeout, data=urllib.parse.urlencode({"query": query}).encode())
    return [{k: v.get("value") for k, v in b.items()} for b in d["results"]["bindings"]]


def strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


# 작품(원화) 자체가 저작권이 끝난 것만: 공용의 라이선스 표기가 퍼블릭 도메인·CC0·PDM 인 파일
PD_LICENSE = re.compile(r"public\s*domain|^pd\b|^pd-|cc0|pdm", re.I)
OPEN_LICENSE = re.compile(r"^cc[ -]by(-sa)?[ -]?\d|^cc[ -]by(-sa)?$|public\s*domain|^pd\b|cc0|pdm", re.I)
NC_ND = re.compile(r"\bNC\b|\bND\b|non-?commercial|no ?deriv", re.I)


def commons_info(files: list[str], width: int = 1920) -> dict[str, dict]:
    """공용 파일 이름 50개씩 → {파일명: {url, thumburl(width), w, h, license, artist, mime, page}}"""
    out: dict[str, dict] = {}
    for i in range(0, len(files), 50):
        chunk = files[i:i + 50]
        q = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime",
             "iiurlwidth": str(width), "iiextmetadatafilter": "LicenseShortName|Artist|LicenseUrl|Credit",
             "titles": "|".join("File:" + f for f in chunk), "maxlag": "5"}
        try:
            d = get_json("https://commons.wikimedia.org/w/api.php", {"Content-Type": "application/x-www-form-urlencoded"},
                         data=urllib.parse.urlencode(q).encode())
        except RuntimeError:
            continue
        norm = {n["to"]: n["from"] for n in (d.get("query") or {}).get("normalized", [])}
        for p in ((d.get("query") or {}).get("pages") or {}).values():
            ii = (p.get("imageinfo") or [{}])[0]
            if not ii.get("url"):
                continue
            md = ii.get("extmetadata") or {}
            title = norm.get(p["title"], p["title"])
            name = title[5:] if title.startswith("File:") else title
            out[name.replace("_", " ")] = {
                "url": tidy_url(ii["url"]), "thumburl": tidy_url(ii.get("thumburl") or ii["url"]), "w": ii.get("width"), "h": ii.get("height"),
                "mime": ii.get("mime"), "page": ii.get("descriptionurl"),
                "license": strip_html((md.get("LicenseShortName") or {}).get("value", "")),
                "license_url": strip_html((md.get("LicenseUrl") or {}).get("value", "")),
                "artist": strip_html((md.get("Artist") or {}).get("value", ""))[:160],
            }
        time.sleep(0.4)
    return out


def tidy_url(u: str) -> str:
    """공용 이미지 주소 정리: 추적용 ?utm_… 꼬리표를 떼고, 호스트를 upload.wikimedia.org 로 통일."""
    u = (u or "").split("?")[0]
    return u.replace("://thumb.wikimedia.org/", "://upload.wikimedia.org/")


def sized(thumburl: str, width: int) -> str:
    """공용 썸네일 주소의 폭만 바꾼다 (…/1920px-Name.jpg → …/500px-Name.jpg). 원본 주소면 그대로."""
    return re.sub(r"/\d+px-", f"/{width}px-", thumburl) if "/thumb/" in thumburl else thumburl


def year_of(v: str | None):
    m = re.match(r"^(-?\d{1,4})", (v or "").lstrip("+"))
    return int(m.group(1)) if m else None
