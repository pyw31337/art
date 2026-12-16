#!/usr/bin/env python3
"""
시카고 미술관(AIC) 작품 이미지를 위키미디어 공용 사본으로 대체할 수 있게 짝을 지어 둔다.

AIC 이미지 서버(www.artic.edu/iiif)는 Cloudflare 보호로 브라우저·CI 에서 자주 403 을 돌려준다(작가 대표 썸네일이 비어 보이던 원인).
같은 작품을 위키데이터(P4610 'Art Institute of Chicago artwork ID')로 찾아, 공용(Commons)에 올라간 퍼블릭 도메인 이미지가 있으면
data/enrich/aic_commons.json {"aic_<id>": {im, th, w, h, page, license}} 에 기록한다. 빌드가 이 사본을 대신 쓴다.

  python3 scripts/enrich/aic_commons.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collect"))
from lib import catalog  # noqa: E402
from sources.common import NC_ND, PD_LICENSE, commons_info, sized, sparql  # noqa: E402

OUT = ROOT / "data/enrich/aic_commons.json"
Q = """SELECT ?id ?img WHERE { ?i wdt:P4610 ?id ; wdt:P18 ?img }"""


def main():
    want = set()
    for p in sorted((ROOT / "data/catalog").glob("*/works.jsonl")):
        for rec in catalog.read_ledger(p):  # 굳힌 조각(works-0001.jsonl …)까지 함께
            if str(rec.get("id") or "").startswith("aic_"):
                want.add(rec["id"])
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    rows = sparql(Q)
    pairs = {}
    for r in rows:
        aid = "aic_" + str(r["id"]).strip()
        if aid in want and aid not in pairs:
            pairs[aid] = str(r["img"]).rsplit("/", 1)[-1]
    from urllib.parse import unquote
    titles = {aid: unquote(f).replace("_", " ") for aid, f in pairs.items() if aid not in old}
    info = commons_info(list(titles.values())) if titles else {}
    added = 0
    for aid, t in titles.items():
        im = info.get(t)
        lic = (im or {}).get("license") or ""
        if not im or NC_ND.search(lic) or not PD_LICENSE.search(lic):
            continue
        big = im["thumburl"] if (im.get("w") or 0) > 1920 else im["url"]
        old[aid] = {"im": big, "th": sized(im["thumburl"], 500) if (im.get("w") or 0) > 500 else im["url"],
                    "w": im.get("w"), "h": im.get("h"), "page": im.get("page"), "license": lic}
        added += 1
    OUT.write_text(json.dumps(dict(sorted(old.items())), ensure_ascii=False, indent=0))
    print(f"[aic_commons] AIC 작품 {len(want)}점 중 위키데이터 짝 {len(pairs)}점 · 신규 공용 사본 {added} · 누적 {len(old)}")


if __name__ == "__main__":
    main()
