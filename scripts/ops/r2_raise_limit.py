#!/usr/bin/env python3
"""
R2 내부 저장 한도를 한 단계 올린다 (config/r2_budget.json 의 storage_limit_bytes).

  python3 scripts/ops/r2_raise_limit.py            # 현재 한도와 다음 단계 안내만
  python3 scripts/ops/r2_raise_limit.py --gb 15    # 15GB 로 올림 (커밋·푸시는 따로)

Cloudflare R2 는 10GB 를 넘어도 막히지 않고 초과분만 $0.015/GB·월 로 청구된다 (송신 무료).
이 값은 '우리 쪽 안전 상한'일 뿐이라 올려도 코드 외에 바뀌는 것은 없다. 카드 등록이 되어 있어야 한다.
"""
import argparse
import json
from pathlib import Path

P = Path(__file__).resolve().parents[2] / "config" / "r2_budget.json"
TIERS = (9, 12, 15, 20, 30, 50)

ap = argparse.ArgumentParser()
ap.add_argument("--gb", type=float)
a = ap.parse_args()
cfg = json.loads(P.read_text(encoding="utf-8"))
cur = cfg["storage_limit_bytes"] / 1e9
nxt = next((t for t in TIERS if t > cur + 0.01), None)
print(f"현재 한도 {cur:.0f}GB · 다음 단계 {nxt}GB · 초과분 월 ${(max(0, (nxt or cur) - 10)) * 0.015:.2f} 수준")
if a.gb:
    if a.gb < cur:
        raise SystemExit("낮추는 것은 이 스크립트로 하지 않습니다")
    cfg["storage_limit_bytes"] = int(a.gb * 1e9)
    P.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"→ {a.gb:.0f}GB 로 올렸습니다. 커밋·푸시하면 모든 노드에 반영됩니다.")
