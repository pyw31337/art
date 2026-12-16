#!/usr/bin/env python3
"""
작가 썸네일을 우리 서버(R2)에 정사각 240px WebP 로 저장 — 탐색·작품 페이지의 작가 뱃지를 빠르게.

원본은 위키미디어·메트로폴리탄·시카고·클리블랜드 등 여러 서버에 흩어져 있고 크기도 제각각이라(수백 KB) 첫 로딩이 느리다.
  1) 빌드가 남긴 data/v2/artist_avatar_sources.json {작가ID: 원본 주소} 를 읽는다
  2) 원본을 받아 방향 보정(EXIF) → 정사각으로 자르기(세로 초상은 얼굴이 있는 위쪽) → 240px WebP(품질 82, 보통 10KB 안팎)
  3) R2 att/v1/blobs/<sha256>.webp 에 올리고(같은 파일은 다시 올리지 않음) data/enrich/avatar_cache.json 에 기록
  원본 주소가 바뀌면(더 좋은 초상을 찾으면) 다시 만든다. 실패한 것은 7일 뒤 다시 시도.

  python3 scripts/media/cache_avatars.py --limit 500
"""
from __future__ import annotations

import argparse
import hashlib
import io
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402
from lib.r2 import R2, public_url  # noqa: E402

OUT = ROOT / "data/enrich/avatar_cache.json"
SRC = ROOT / "data/v2/artist_avatar_sources.json"
UA = "LetsArt-Avatar/1.0 (+https://github.com/pyw31337/art)"
SIZE = 240


def square_webp(raw: bytes) -> bytes:
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    w, h = im.size
    side = min(w, h)
    left = (w - side) // 2
    top = int((h - side) * 0.12) if h > w else 0  # 세로 초상: 얼굴이 있는 위쪽에 맞춘다
    im = im.crop((left, top, left + side, top + side)).resize((SIZE, SIZE), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=82, method=6)
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--museums-only", action="store_true", help="작가 썸네일은 건너뛰고 미술관 건물 사진만 (아이맥에서 한 번에 모두 보관할 때)")
    a = ap.parse_args()
    r2 = R2()
    if not r2.available:
        print("[avatars] R2 를 쓸 수 없어 건너뜁니다:", r2.reason)
        return
    src = catalog.load_json(SRC, {}) or {}
    cache = catalog.load_json(OUT, {}) or {}
    retry = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 7 * 86400))
    todo = [aid for aid, u in src.items() if u and "r2.dev" not in u and (cache.get(aid) or {}).get("src") != u
            or ((cache.get(aid) or {}).get("fail", "9999") < retry)][: (0 if a.museums_only else a.limit)]
    ok = fail = 0
    for aid in todo:
        u = src[aid]
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA, "Referer": "https://pyw31337.github.io/art/"})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = square_webp(r.read())
            key = f"att/v1/blobs/{hashlib.sha256(data).hexdigest()}.webp"
            r2.put(key, data, "image/webp")
            cache[aid] = {"src": u, "url": public_url(key), "bytes": len(data), "at": catalog.now_iso()[:10]}
            ok += 1
        except Exception as e:  # noqa: BLE001
            cache[aid] = {"src": u, "fail": catalog.now_iso()[:10], "error": str(e)[:120]}
            fail += 1
        if (ok + fail) % 50 == 0:
            catalog.save_json(OUT, cache)
        time.sleep(0.25)
    # 미술관 건물 사진: 카드·히어로용 1600px WebP + 목록용 640px WebP
    msrc = catalog.load_json(ROOT / "data/v2/museum_photo_sources.json", {}) or {}
    for mid, u in msrc.items():
        key = "museum:" + mid
        if (cache.get(key) or {}).get("src") == u and cache[key].get("url"):
            continue
        if (cache.get(key) or {}).get("src") == u and (cache[key].get("fail") or "0") >= retry and not a.museums_only:
            continue  # 최근 7일 안에 실패한 것은 쉬었다가 (같은 실패를 매일 되풀이하지 않는다)
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            raw = None
            for i in range(4):
                try:
                    with urllib.request.urlopen(req, timeout=60) as r:
                        raw = r.read()
                    break
                except urllib.error.HTTPError as e:
                    if e.code != 429 or i == 3:
                        raise
                    time.sleep(min(120, int(e.headers.get("Retry-After") or 30 * (i + 1))))
            from lib import media
            urls = {}
            for name, edge, qv in (("url", 1920, 85), ("thumb", 640, 80)):
                data, _, _ = media.to_webp(raw, edge, qv)
                k = f"att/v1/blobs/{hashlib.sha256(data).hexdigest()}.webp"
                r2.put(k, data, "image/webp")
                urls[name] = public_url(k)
            cache[key] = {"src": u, **urls, "at": catalog.now_iso()[:10]}
            ok += 1
            print(f"  ✓ {mid}")
        except Exception as e:  # noqa: BLE001
            cache[key] = {"src": u, "fail": catalog.now_iso()[:10], "error": str(e)[:120]}
            fail += 1
        time.sleep(1.5 if "wikimedia.org" in u else 0.3)
    catalog.save_json(OUT, dict(sorted(cache.items())))
    have = sum(1 for v in cache.values() if v.get("url"))
    print(f"[avatars] 이번 {len(todo)}명 · 성공 {ok} · 실패 {fail} · 서버 저장 누적 {have}명 / 대상 {len(src)}명")


if __name__ == "__main__":
    main()
