#!/usr/bin/env python3
"""스미소니언(ids.si.edu) 이미지를 R2 로 미러링한다.

왜 필요한가
  ids.si.edu 는 같은 이미지라도 요청에 따라 200 대신 'Request Rejected' HTML(245바이트)을 돌려줄 때가 있다.
  그 응답은 Content-Type 이 이미지가 아니라 브라우저가 그림으로 그리지 못하고(ORB/디코드 실패), 화면에는
  빈 자리(img-miss)만 남는다. R2 에 WebP 로 한 번 받아 두면 화면은 남의 서버 응답에 기대지 않는다.

규칙 (AGENTS.md RULE #74)
  - 원본은 정방향으로 돌린 뒤 긴 변 1920px 이내, WebP 품질 85 로 저장한다 (액자 4K 화면까지 견디는 선).
  - 파일 경로는 내용의 SHA-256 (att/v1/blobs/<sha256>.webp) → 같은 그림은 한 번만 저장된다.
  - 썸네일(긴 변 500px, 품질 80)도 함께 올린다.

원장
  data/catalog/ci/media.jsonl 에 노드(ci)의 미디어 기록을 남긴다. 빌드(scripts/build_site_data.py)는
  media 기록이 r2 이면 원화·썸네일 주소를 R2 주소로 바꾼다 (met/cma/aic 와 같은 경로).

사용
  python3 scripts/enrich/mirror_si_images.py --budget 400 --max-seconds 540
  python3 scripts/enrich/mirror_si_images.py --dry-run --budget 5      # 내려받기만 해 보고 업로드 안 함
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402
from lib.r2 import R2, public_url  # noqa: E402

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
SI_HOSTS = ("ids.si.edu",)
LONG_EDGE = 1920      # 원화 긴 변 (RULE #74: 최대 2400 이내)
THUMB_EDGE = 500
QUALITY = 85
THUMB_QUALITY = 80
FAIL_PATH = ROOT / "data" / "state" / "si_mirror_fail.json"
NODE = "ci"


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def is_si(url: str | None) -> bool:
    return any(f"//{h}/" in (url or "") for h in SI_HOSTS)


def fetch(url: str, tries: int = 3, timeout: int = 30) -> bytes | None:
    headers = {"User-Agent": UA, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8", "Referer": "https://www.si.edu/"}
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
                data = r.read()
            # 봇 차단 페이지(HTML)는 이미지가 아니다 → 재시도
            if len(data) > 1024 and data[:4] not in (b"<htm", b"<!DO"):
                return data
        except Exception:  # noqa: BLE001 - 네트워크·차단 응답은 재시도
            pass
        time.sleep(1.5 * (i + 1))
    return None


def to_webp(data: bytes, long_edge: int, quality: int) -> tuple[bytes, int, int] | None:
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:  # noqa: BLE001 - 깨진 응답
        return None
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    w, h = im.size
    if max(w, h) > long_edge:
        scale = long_edge / max(w, h)
        im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
        w, h = im.size
    out = io.BytesIO()
    im.save(out, format="WEBP", quality=quality, method=4)
    return out.getvalue(), w, h


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=400, help="이번 실행에서 새로 올릴 작품 수")
    ap.add_argument("--max-seconds", type=int, default=540, help="이번 실행 시간 상한(초)")
    ap.add_argument("--dry-run", action="store_true", help="내려받기·변환만 하고 R2 업로드/원장 기록은 하지 않는다")
    a = ap.parse_args()
    t0 = time.time()

    # 대상: 원장에 있는 스미소니언 작품 중 아직 R2 에 없는 것
    media = catalog.load_media()
    works: dict[str, dict] = {}
    for node in catalog.all_nodes_on_disk():
        for r in catalog.read_ledger(catalog.node_dir(node) / "works.jsonl"):
            wid = r.get("id") or ""
            url = r.get("remote_image_url") or ""
            if not wid.startswith("si_") and not is_si(url):
                continue
            if is_si(url):
                works.setdefault(wid, r)
    targets = [w for wid, w in works.items() if not (media.get(wid) or {}).get("r2")]
    targets.sort(key=lambda w: w["id"])
    print(f"[si-mirror] 스미소니언 작품 {len(works)}점 · R2 미러 대상 {len(targets)}점")

    r2 = R2()
    if not a.dry_run and not r2.available:
        print(f"[si-mirror] R2 를 쓸 수 없어 중단: {r2.reason}")
        return 0

    fails = load(FAIL_PATH, {}) or {}
    ledger = catalog.node_dir(NODE) / "media.jsonl"
    done = uploaded = skipped = 0
    bytes_up = 0

    def prepare(w: dict):
        src = w.get("remote_image_url") or ""
        data = fetch(src)
        conv = to_webp(data, LONG_EDGE, QUALITY) if data else None
        if not conv:
            return w, None
        webp, ww, hh = conv
        thumb_src = w.get("remote_thumb_url") or src
        tdata = fetch(thumb_src) if thumb_src != src else data
        tconv = to_webp(tdata, THUMB_EDGE, THUMB_QUALITY) if tdata else None
        if not tconv:
            tconv = to_webp(webp, THUMB_EDGE, THUMB_QUALITY)  # 썸네일을 못 받으면 원화를 줄여 쓴다
        if not tconv:
            return w, None
        return w, (webp, ww, hh, tconv[0])

    # 내려받기·변환은 4개씩 동시에 (R2 업로드는 순서대로 → 원장 순서가 흔들리지 않게)
    from concurrent.futures import ThreadPoolExecutor, as_completed
    queue = [w for w in targets if int((fails.get(w["id"]) or {}).get("n", 0)) < 3]
    skipped = len(targets) - len(queue)
    with ThreadPoolExecutor(max_workers=4) as ex:
        for i in range(0, len(queue), 8):
            if uploaded >= a.budget or (time.time() - t0) > a.max_seconds:
                break
            chunk = queue[i:i + 8]
            for fut in as_completed([ex.submit(prepare, w) for w in chunk]):
                w, payload = fut.result()
                if payload is None:
                    fails[w["id"]] = {"n": int((fails.get(w["id"]) or {}).get("n", 0)) + 1, "at": catalog.now_iso()}
                    continue
                webp, ww, hh, tw = payload
                sha = hashlib.sha256(webp).hexdigest()
                tsha = hashlib.sha256(tw).hexdigest()
                if not a.dry_run:
                    r2.put(f"att/v1/blobs/{sha}.webp", webp, "image/webp")
                    r2.put(f"att/v1/blobs/{tsha}.webp", tw, "image/webp")
                    catalog.append_jsonl(ledger, [{
                        "id": w["id"], "sha256": sha, "bytes": len(webp), "w": ww, "h": hh,
                        "thumb_sha256": tsha, "thumb_bytes": len(tw), "r2": True, "thumb_r2": True,
                        "uploads": 2, "node": NODE, "at": catalog.now_iso(), "source": "si_mirror",
                    }])
                    fails.pop(w["id"], None)  # 성공한 것은 실패 기록에서 뺀다
                uploaded += 1
                bytes_up += len(webp) + len(tw)
                done += 1
                if done % 25 == 0:
                    print(f"  … {done}점 ({round(time.time() - t0)}초, {bytes_up // 1024}KB)")
                    catalog.save_json(FAIL_PATH, fails)
                if uploaded >= a.budget or (time.time() - t0) > a.max_seconds:
                    break

    if not a.dry_run:
        catalog.save_json(FAIL_PATH, fails)
    print(f"[si-mirror] 올림/변환 {uploaded}점 · 실패 누적 {len(fails)}점 · 건너뜀 {skipped}점 · "
          f"{round(time.time() - t0)}초 · {bytes_up // 1024}KB"
          + (" (dry-run)" if a.dry_run else ""))
    if uploaded and not a.dry_run:
        print(f"[si-mirror] 예: {public_url('att/v1/blobs/' + '…' + '.webp')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
