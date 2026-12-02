"""카드용 고화질 썸네일을 저장소(assets/thumbs/)에 만든다 — 네트워크 필요, 가끔 수동 또는 수집 워크플로에서 실행.

- 대상: facets.json 의 테마·미술관·컬렉션 카드 + eras.json 시대 카드 (postbuild 가 고른 대표 그림)
- 원본(im)을 받아 긴 변 1024px · WebP 품질 78 로 줄인다 (2배 화면의 큰 카드 ≈ 920px 폭 기준)
- 파일 이름은 내용 SHA-256 앞 20자 (같은 그림은 한 번만 저장)
- assets/thumbs/index.json: { files: { 원본주소: {path, w, h} } } → postbuild 가 카드 thumb 를 이 주소로 바꾼다
- 시카고(IIIF)는 AIC-User-Agent 머리글을 붙여 받는다 (브라우저 <img> 로는 Cloudflare 확인에 막히는 일이 잦아 저장소 사본이 특히 필요)

사용: python scripts/ui/fetch_thumbs.py [--max 200] [--prune]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "v2"
DIR = ROOT / "assets" / "thumbs"
LONG = 1024
UA = "Mozilla/5.0 (letsart thumbnail builder; +https://pyw31337.github.io/art/)"


def fetch(url: str) -> bytes:
    h = {"User-Agent": UA}
    if "artic.edu" in url:
        h["AIC-User-Agent"] = "letsart (https://pyw31337.github.io/art/)"
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def targets():
    f = json.loads((OUT / "facets.json").read_text(encoding="utf-8"))
    eras = json.loads((OUT / "eras.json").read_text(encoding="utf-8")) if (OUT / "eras.json").exists() else {}
    seen = []
    for e in (f.get("themes") or []) + (f.get("museums") or []) + (f.get("collections") or []) + (eras.get("eras") or []):
        src = e.get("cover") or e.get("thumb")
        if src and not src.startswith("assets/") and src not in seen:
            seen.append(src)
    return seen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=200)
    ap.add_argument("--redo", action="store_true", help="이미 만든 썸네일도 다시")
    ap.add_argument("--prune", action="store_true", help="index 에 없는 파일 지우기")
    a = ap.parse_args()
    DIR.mkdir(parents=True, exist_ok=True)
    idx_p = DIR / "index.json"
    idx = json.loads(idx_p.read_text(encoding="utf-8")) if idx_p.exists() else {"files": {}}
    if a.redo:
        idx = {"files": {}, "low": idx.get("low", {})}
    files = idx["files"]
    done = fail = 0
    for url in targets()[: a.max]:
        if url in files and (ROOT / files[url]["path"]).exists():
            continue
        src = url
        if "images.metmuseum.org" in src and "/web-large/" in src:
            src = src.replace("/web-large/", "/original/")
        if "clevelandart.org" in src and src.endswith("_web.jpg"):
            src = src[:-8] + "_print.jpg"
        try:
            raw = fetch(src)
            im = Image.open(io.BytesIO(raw))
            im = ImageOps.exif_transpose(im).convert("RGB")
            w, h = im.size
            # 긴 변 1024px 기준, 세로로 긴 그림은 4:3·16:10 카드로 잘려도 폭 920px 이 남도록 (긴 변 최대 1800px)
            k = min(1.0, max(LONG / max(w, h), 920 / min(w, h * 4 / 3)), 1800 / max(w, h))
            if k < 1:
                im = im.resize((round(w * k), round(h * k)), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "WEBP", quality=78, method=6)
            data = buf.getvalue()
            name = hashlib.sha256(data).hexdigest()[:20] + ".webp"
            (DIR / name).write_bytes(data)
            if min(w, h * 4 / 3) < 600:
                idx.setdefault("low", {})[url] = [w, h]   # 원본부터 작은 그림 → postbuild 가 대표 그림에서 뺀다
            files[url] = {"path": f"assets/thumbs/{name}", "w": im.size[0], "h": im.size[1], "src_w": w, "src_h": h}
            done += 1
            print(f"  ok {im.size[0]}x{im.size[1]} ({len(data)//1024}KB) ← {url[:90]}")
            time.sleep(0.3)
        except Exception as e:  # noqa: BLE001
            fail += 1
            print(f"  실패 {url[:90]}: {e}", file=sys.stderr)
    if a.prune:
        keep = {Path(v["path"]).name for v in files.values()}
        for p in DIR.glob("*.webp"):
            if p.name not in keep:
                p.unlink()
    idx_p.write_text(json.dumps(idx, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(f"썸네일 새로 {done}장 · 실패 {fail}장 · 전체 {len(files)}장")


if __name__ == "__main__":
    main()
