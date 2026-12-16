#!/usr/bin/env python3
"""조각 명작 수집 — data/curated_sculptures.json 의 image_file 을 위키미디어 공용에서 확인한다.

하는 일 (네트워크 필요, 손으로 돌리는 스크립트):
  1) 공용 API imageinfo 로 파일의 실제 크기·라이선스·작가·원본 페이지를 읽는다.
  2) img(1280px) · thumb(500px) 주소를 만든다 — upload.wikimedia.org 의 표준 썸네일 주소라
     화면(assets/app/core.js sized())이 보이는 크기에 맞춰 폭을 바꿀 수 있다.
  3) 두 주소가 실제로 200 + image/* 로 응답하는지 확인한다. 실패하면 그 작품은 실패 목록에 남긴다.
  4) 확인된 값만 JSON 에 적는다(사람이 쓴 제목·해설은 건드리지 않는다).

쓰는 법:
    python3 scripts/enrich/commons_sculptures.py            # 확인 + 파일 갱신
    python3 scripts/enrich/commons_sculptures.py --check    # 확인만 (파일 안 씀)
    python3 scripts/enrich/commons_sculptures.py --force    # 이미 확인된 작품도 다시 확인
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "curated_sculptures.json"
UA = "LetsArtBot/1.0 (https://pyw31337.github.io/art/; pyw31337@gmail.com)"
API = "https://commons.wikimedia.org/w/api.php"
IMG_W, THUMB_W = 1280, 500


def _get(url: str, timeout=40, tries=5):
    """공용은 짧은 시간에 몰아 요청하면 429(too many requests)를 준다 → 기다렸다 다시."""
    last = None
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 503):
                time.sleep(4 * (n + 1))
                continue
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (n + 1))
    raise last


def _api(params: dict):
    url = API + "?" + urllib.parse.urlencode(params)
    st, ct, body = _get(url)
    if st != 200:
        raise RuntimeError(f"api {st}")
    return json.loads(body.decode("utf-8"))


def _strip(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "").strip()


def commons_info(filename: str) -> dict | None:
    d = _api({"action": "query", "format": "json", "prop": "imageinfo",
              "iiprop": "url|size|mime|extmetadata", "iiurlwidth": IMG_W,
              "titles": "File:" + filename})
    for p in d.get("query", {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [None])[0]
        if not ii:
            return None
        em = ii.get("extmetadata", {})
        thumb = (ii.get("thumburl") or "").split("?")[0]
        if not thumb:
            return None
        # thumb.wikimedia.org → upload.wikimedia.org (화면이 폭을 바꿀 수 있는 표준 주소)
        thumb = thumb.replace("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")
        m = re.match(r"^(.*/)(\d+)px-([^/]+)$", thumb)
        if m:  # 이미 썸네일 주소 → 폭만 바꾼다
            big = f"{m.group(1)}{IMG_W}px-{m.group(3)}"
            small = f"{m.group(1)}{THUMB_W}px-{m.group(3)}"
        else:  # 원본이 요청 폭보다 작아 원본 주소가 온 경우 → 원본 경로에서 썸네일 주소를 만든다
            m2 = re.match(r"^(https://upload\.wikimedia\.org/wikipedia/commons/)([0-9a-f])/([0-9a-f]{2})/([^/]+)$", thumb)
            if not m2:
                return None
            name = m2.group(4)
            base = f"{m2.group(1)}thumb/{m2.group(2)}/{m2.group(3)}/{name}/"
            big = f"{base}{IMG_W}px-{name}"
            small = f"{base}{THUMB_W}px-{name}"
        return {
            "file": filename,
            "w": ii.get("width"), "h": ii.get("height"), "mime": ii.get("mime"),
            "img": big, "thumb": small,
            "image_page": ii.get("descriptionurl") or "",
            "license": _strip((em.get("LicenseShortName") or {}).get("value")),
            "credit": _strip((em.get("Artist") or {}).get("value"))[:160],
            "license_url": (em.get("LicenseUrl") or {}).get("value") or "",
        }


def verify(url: str) -> tuple[bool, str]:
    try:
        st, ct, _ = _get(url, timeout=40)
        ok = st == 200 and ct.startswith("image/")
        return ok, f"{st} {ct}"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:80]


def main() -> int:
    check_only = "--check" in sys.argv
    force = "--force" in sys.argv
    data = json.loads(SRC.read_text(encoding="utf-8"))
    items = data["sculptures"]
    ok = skip = fail = 0
    failures = []
    for it in items:
        needs = force or not (it.get("img") and it.get("thumb"))
        if not needs:
            skip += 1
            continue
        f = it.get("image_file")
        if not f:
            failures.append((it["id"], "image_file 없음"))
            fail += 1
            continue
        api_failed = False
        try:
            info = commons_info(f)
        except Exception as e:  # noqa: BLE001
            info = None
            api_failed = True
            print(f"  ! {it['id']} api 오류: {e}")
        if not info:
            failures.append((it["id"], ("api 오류(나중에 다시)" if api_failed else f"공용에 파일 없음: {f}")))
            fail += 1
            continue
        time.sleep(1.0)
        # 엄지(카드·목록)용 사진을 따로 지정한 작품은 그 파일로 — 원화(img)는 그대로 둔다
        if it.get("thumb_file") and it["thumb_file"] != f:
            ti = commons_info(it["thumb_file"])
            if ti:
                info["thumb"] = ti["thumb"]
                m = re.match(r"^(.*/)(\d+)px-([^/]+)$", ti["thumb"])
                if m:
                    info["thumb"] = f"{m.group(1)}{THUMB_W}px-{m.group(3)}"
        good_img, st_img = verify(info["img"])
        time.sleep(1.0)
        good_th, st_th = verify(info["thumb"])
        if not (good_img and good_th):
            failures.append((it["id"], f"이미지 응답 이상: {st_img} / {st_th}"))
            fail += 1
            continue
        if not check_only:
            it.update({
                "img": info["img"], "thumb": info["thumb"], "w": info["w"], "h": info["h"],
                "image_page": info["image_page"], "license": info["license"],
                "credit": info["credit"], "license_url": info["license_url"],
                "source_url": info["image_page"],
            })
        ok += 1
        print(f"  ✓ {it['id']}  {info['w']}x{info['h']}  {info['license']}  {info['credit'][:50]}")
        if not check_only:  # 도중에 멈춰도 확인한 것은 남는다
            SRC.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not check_only:
        data["sculptures"] = items
        SRC.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\n확인 {ok} · 그대로 {skip} · 실패 {fail}")
    for k, why in failures:
        print(f"  ✗ {k}: {why}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
