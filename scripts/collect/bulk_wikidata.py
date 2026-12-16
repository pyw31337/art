#!/usr/bin/env python3
"""
세계 미술관 첫 대량 수집 (한 번에 여러 미술관을 병렬로). 이후 매일은 open_access_collector.py 의 'wd' 소스가 조금씩 이어 받는다.

    python3 scripts/collect/bulk_wikidata.py --node ci --cap 400 --workers 4 [--only uffizi,prado]
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collect"))
from lib import catalog  # noqa: E402
from sources import wikidata_museums as wdm  # noqa: E402

lock = threading.Lock()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default=None)
    ap.add_argument("--cap", type=int, default=400)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    node = catalog.current_node(a.node)
    works = catalog.node_dir(node) / "works.jsonl"
    state_path = catalog.state_dir(node) / "collector_state.json"
    known = set(catalog.load_catalog().keys())
    state = catalog.load_json(state_path, {}) or {}
    cur = state.setdefault("wd", {})
    only = {x for x in a.only.split(",") if x}
    museums = [m for m in wdm.load_cfg() if not only or m["id"] in only]
    total = [0]

    def one(m):
        c = {"count": {m["id"]: int((cur.get("count") or {}).get(m["id"], 0))}}
        out, c2 = wdm.collect(c, a.cap, known, per_museum=a.cap, only={m["id"]})
        for r in out:
            r["collected_by"] = node
        with lock:
            catalog.append_ledger(works, out)
            cur.setdefault("count", {})[m["id"]] = c2["count"].get(m["id"], 0)
            catalog.save_json(state_path, state)
            total[0] += len(out)

    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, museums))
    print(f"총 {total[0]}점 추가 → {works}")


if __name__ == "__main__":
    main()
