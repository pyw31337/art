#!/usr/bin/env python3
"""
위키데이터 작품의 '출신'(작가 국적 P27 · 제작 국가 P495 · 화파/사조 P135) → data/enrich/wd_origin.json (증분)
문화권 테마(르네상스 이탈리아·플랑드르·프랑스·일본…)가 이 값을 쓴다.

    python3 scripts/enrich/wd_origin.py --budget 30000
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collect"))
from lib import catalog  # noqa: E402
from sources.common import sparql  # noqa: E402

OUT = ROOT / "data" / "enrich" / "wd_origin.json"
Q = """SELECT ?p ?l WHERE { VALUES ?p { %s }
  { ?p wdt:P170/wdt:P27 ?x } UNION { ?p wdt:P495 ?x } UNION { ?p wdt:P170/wdt:P135 ?x }
  ?x rdfs:label ?l FILTER(LANG(?l)="en") }"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=3000)
    a = ap.parse_args()
    done = catalog.load_json(OUT, {}) or {}
    todo = [k for k, r in catalog.load_catalog().items() if k.startswith("wd_") and k not in done][: a.budget]
    for i in range(0, len(todo), 250):
        chunk = todo[i:i + 250]
        try:
            rows = sparql(Q % " ".join("wd:" + k[3:] for k in chunk))
        except RuntimeError as e:
            print("  !", e)
            continue
        got: dict[str, list] = {k: [] for k in chunk}
        for r in rows:
            k = "wd_" + r["p"].rsplit("/", 1)[-1]
            if r["l"] not in got[k]:
                got[k].append(r["l"])
        for k, v in got.items():
            done[k] = " ".join(v)[:200]
        OUT.write_text(json.dumps(done, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
        time.sleep(0.5)
    print(f"[wd_origin] {len(todo)}점 처리 · 누적 {len(done)}점")


if __name__ == "__main__":
    main()
