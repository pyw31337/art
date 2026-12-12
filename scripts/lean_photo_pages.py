#!/usr/bin/env python3
"""사진 상세 안내 페이지(w/<작품ID>.html)만 지금 템플릿으로 다시 쓴다 — 전체 빌드 없이.

전체 빌드(scripts/build_site_data.py)는 12만 장을 다시 쓰느라 오래 걸리므로,
사진 페이지만 템플릿이 바뀌었을 때(예: 2026-12-12 액자모드 전환) 이 스크립트로 그 페이지만 고친다.
data/v2/works/*.json 샤드를 읽어 render_pages.photo_frame_page 로 쓰고, 바뀐 것만 파일에 쓴다.

사용:
    python3 scripts/lean_photo_pages.py [--dry-run]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_pages  # noqa: E402

SITE = "https://pyw31337.github.io/art/"
PAGES = ROOT / "w"


def main() -> int:
    dry = "--dry-run" in sys.argv
    shards = sorted((ROOT / "data" / "v2" / "works").glob("*.json"))
    if not shards:
        print("data/v2/works 샤드가 없습니다 — 저장소 루트에서 실행하세요.")
        return 1
    seen = changed = 0
    for shard in shards:
        data = json.loads(shard.read_text(encoding="utf-8"))
        for wid, rec in data.items():
            if rec.get("kind") != "photo":
                continue
            seen += 1
            page = PAGES / f"{wid}.html"
            html = render_pages.photo_frame_page(rec, SITE)
            if page.exists() and page.read_text(encoding="utf-8") == html:
                continue
            changed += 1
            if not dry:
                page.write_text(html, encoding="utf-8")
    print(json.dumps({"photo_pages": seen, "rewritten": changed, "dry_run": dry}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
