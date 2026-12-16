#!/usr/bin/env python3
"""
이미 모은 위키미디어 사진에 등급과 원본 해상도를 채운다 (액자 재생 순서용).

예전 수집분은 '알찬 사진(Featured)'과 '우수 사진(Quality images)'을 구분하지 않고 source=commons 로만 저장했고,
w/h 도 화면용 1920px 기준이라 원본 해상도를 알 수 없다. 공용 API 에 50장씩 물어 채운다.

  결과: data/media/photo_grades.json  {사진 ID: {"g": featured|quality|other, "ow": 원본 가로, "oh": 원본 세로}}
  python3 scripts/enrich/photo_grades.py --budget 2000
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402

OUT = ROOT / "data/media/photo_grades.json"
UA = "LetsArt-Photo/1.0 (+https://github.com/pyw31337/art; open-licensed photo gallery)"
FEATURED = "Category:Featured pictures on Wikimedia Commons"
QUALITY = "Category:Quality images"


def ask(pageids: list[str]) -> dict:
    q = {"action": "query", "format": "json", "maxlag": "5", "pageids": "|".join(pageids),
         "prop": "imageinfo|categories", "iiprop": "size", "clcategories": f"{FEATURED}|{QUALITY}", "cllimit": "max"}
    for i in range(4):
        try:
            req = urllib.request.Request("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(q), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"  재시도 ({e})", file=sys.stderr)
            time.sleep(15 * (i + 1))
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=2000, help="이번 실행에서 확인할 최대 장 수")
    a = ap.parse_args()
    grades = catalog.load_json(OUT, {}) or {}
    todo = []
    for node in catalog.all_nodes_on_disk():
        for r in catalog.read_ledger(catalog.node_dir(node) / "photos.jsonl"):
            if r.get("source") == "commons" and not r.get("grade") and r["id"] not in grades and r["id"].startswith("wc_"):
                todo.append(r["id"])
    todo = sorted(set(todo))[: a.budget]
    done = 0
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        pages = ((ask([x[3:] for x in chunk]).get("query") or {}).get("pages") or {})
        for pid, p in pages.items():
            if "missing" in p:
                grades[f"wc_{pid}"] = {"g": "gone"}
                continue
            cats = {c.get("title") for c in p.get("categories") or []}
            ii = (p.get("imageinfo") or [{}])[0]
            grades[f"wc_{pid}"] = {"g": "featured" if FEATURED in cats else "quality" if QUALITY in cats else "other",
                                   "ow": ii.get("width"), "oh": ii.get("height")}
            done += 1
        catalog.save_json(OUT, dict(sorted(grades.items())), indent=None)
        time.sleep(1.5)
    from collections import Counter
    print(f"[photo-grades] 이번 {done}장 확인 · 누적 {len(grades):,}장 {dict(Counter(v['g'] for v in grades.values()))}")


if __name__ == "__main__":
    main()
