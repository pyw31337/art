#!/usr/bin/env python3
"""MET 수집 차단으로 밀린 작품(DLQ)만 다시 받는 스크립트 — 한국 IP 노드(맥)에서 돈다.

왜 따로 두나
  GitHub Actions 러너의 IP 는 메트로폴리탄 API 가 403 으로 막는다(2026-12-11 확인: 같은 주소가
  한국 IP·집 아이맥에서는 200). 그래서 러너가 도는 수집기(data/harvest_failed_dlq.json 재시도)는
  대기열을 비우지 못하고 84건이 11-27 부터 그대로 남아 있었다.
  수집기 전체를 돌리면 새 작품 수집까지 함께 하므로, 맥에서는 이 스크립트로 대기열만 비운다.
  (받아 온 작품은 그 노드의 원장 data/catalog/<노드>/works.jsonl 에 그대로 쌓여 다음 빌드에 반영된다.)

사용:
    python3 scripts/collect/met_dlq_retry.py --node home-imac [--limit 200]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collect"))
from lib import catalog  # noqa: E402
from sources import met as met_src  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default=None, help="원장을 쓸 노드 이름 (기본: LETSART_NODE / ~/.letsart_node / ci)")
    ap.add_argument("--limit", type=int, default=200, help="한 번에 재시도할 최대 건수")
    args = ap.parse_args()

    node = catalog.current_node(args.node)
    known = set(catalog.load_catalog().keys())
    out: list[dict] = []
    stats = {"blocked": 0, "errors": 0}
    met_src._retry_dlq(out, known, stats, print, limit=args.limit)
    if out:
        for r in out:
            r["collected_by"] = node
        catalog.append_ledger(catalog.node_dir(node) / "works.jsonl", out)
    try:
        dlq = json.loads((ROOT / "data" / "harvest_failed_dlq.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dlq = []
    left = [d for d in dlq if str(d.get("id") or "").startswith("met_")]
    print(json.dumps({"node": node, "recovered": len(out), "met_dlq_left": len(left),
                      "blocked": stats["blocked"], "errors": stats["errors"]}, ensure_ascii=False))
    return 2 if stats["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
