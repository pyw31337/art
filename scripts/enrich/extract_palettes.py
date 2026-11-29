#!/usr/bin/env python3
"""
작품 썸네일에서 실제 대표색 5개를 추출한다 (증분, 체크포인트 = 결과 파일 자체).

기존 데이터는 모든 작품이 동일한 회색 5색(하드코딩)이었기 때문에, 실제 이미지 픽셀에서
median-cut 양자화로 추출한 색만 data/enrich/palettes.json 에 기록한다.
추출에 실패한 작품은 기록하지 않는다(가짜 값으로 채우지 않음).

사용:
    python3 scripts/enrich/extract_palettes.py --budget 400
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "enrich" / "palettes.json"
CATALOG = ROOT / "data" / "v2" / "search.json"
UA = "LetsArt-Palette/1.0"


def palette_of(url: str):
    from PIL import Image  # 지연 import: Pillow 미설치 환경에서도 빌드 스크립트 import 가능

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 " + UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        im = Image.open(io.BytesIO(r.read())).convert("RGB")
    im.thumbnail((160, 160))
    q = im.quantize(colors=5, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:15]
    counts = sorted(q.getcolors(), reverse=True)  # (count, index)
    out = []
    for _, idx in counts[:5]:
        r_, g, b = pal[idx * 3: idx * 3 + 3]
        out.append(f"#{r_:02x}{g:02x}{b:02x}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=400)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    try:
        done = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        done = {}
    try:
        rows = json.loads(CATALOG.read_text(encoding="utf-8"))["rows"]
    except (OSError, json.JSONDecodeError, KeyError):
        print("data/v2/search.json 이 없습니다. build_site_data.py 를 먼저 실행하세요.", file=sys.stderr)
        return 1

    # rows: [id, title, title_en, artist, artist_en, thumb]
    todo = [(r[0], r[5]) for r in rows if r[0] not in done and r[5]][: args.budget]
    ok = fail = 0

    def job(item):
        wid, url = item
        try:
            return wid, palette_of(url)
        except Exception:  # noqa: BLE001
            return wid, None

    with ThreadPoolExecutor(args.workers) as ex:
        for wid, pal in ex.map(job, todo):
            if pal:
                done[wid] = pal
                ok += 1
            else:
                fail += 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(done, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"팔레트 추출 성공 {ok} / 실패 {fail} / 누적 {len(done)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
