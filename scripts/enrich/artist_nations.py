#!/usr/bin/env python3
"""data/v2/artists/*.json 의 '국적' 사실로 data/v2/artist_nations.json(작가 id → 국가 묶음)을 만든다.

build_site_data.py 도 같은 함수(scripts/lib/nation.py)로 이 파일을 쓰므로, 여기서는 빌드 없이 한 번에 만들어 볼 때만 쓴다.
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib.nation import nation_group  # noqa: E402

OUT = ROOT / "data/v2"


def main():
    facets = json.loads((OUT / "facets.json").read_text(encoding="utf-8"))
    out = {}
    for a in facets["artists"]:
        p = OUT / "artists" / f"{a['id']}.json"
        raw = ""
        if p.exists():
            facts = json.loads(p.read_text(encoding="utf-8")).get("facts") or []
            raw = next((f["v"] for f in facts if f.get("k") == "국적"), "")
        out[a["id"]] = nation_group(raw, a.get("name", ""), a.get("name_en", ""))
    (OUT / "artist_nations.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    from collections import Counter
    print(Counter(out.values()).most_common())


if __name__ == "__main__":
    main()
