#!/usr/bin/env python3
"""
R2 용량 예측 — 지금 쌓이는 속도로 한도가 언제 차는지, 한도를 얼마로 올려야 하는지 계산한다 (읽기 전용).

  python3 scripts/ops/r2_forecast.py            # 표로 출력
  python3 scripts/ops/r2_forecast.py --json     # data/state/r2_forecast.json 에도 저장

계산 근거 (모두 실측)
  - 현재 사용량: data/state/r2_usage.json (letsart_node.py measure-r2 가 R2 를 직접 센 값) + 그 뒤 원장에 기록된 업로드
  - 증가 속도: 원장(data/catalog/*/media.jsonl, audio.jsonl)에 기록된 최근 N일의 '새로 올린 바이트' (같은 sha 는 한 번만)
  - 앞으로 할 일: 대기 작품 수(catalog 기준) × 작품당 평균 바이트(최근 업로드 평균)
요금: Cloudflare R2 저장 $0.015/GB·월 (월 10GB 무료), 송신(egress) 무료.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402

FREE_GB = 10.0
PRICE_PER_GB = 0.015


def daily_growth(days: int) -> tuple[dict[str, int], dict[str, int]]:
    """날짜별 새로 올라간 바이트 (이미지, 음성). 같은 sha 는 처음 올린 날에만 센다."""
    seen: set[str] = set()
    img: dict[str, int] = defaultdict(int)
    aud: dict[str, int] = defaultdict(int)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    for node in catalog.all_nodes_on_disk():
        for name, bucket in (("media.jsonl", img), ("audio.jsonl", aud)):
            for r in catalog.read_jsonl(catalog.node_dir(node) / name):
                day = (r.get("at") or "")[:10]
                if day < since:
                    continue
                if name == "media.jsonl":
                    keys = (("sha256", "bytes"), ("thumb_sha256", "thumb_bytes")) if r.get("r2") else \
                           (("thumb_sha256", "thumb_bytes"),) if r.get("thumb_r2") else ()
                else:
                    keys = (("sha256", "bytes"),) if r.get("r2", True) else ()
                for sk, bk in keys:
                    h = r.get(sk)
                    if h and h not in seen:
                        seen.add(h)
                        bucket[day] += int(r.get(bk) or 0)
    return img, aud


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="증가 속도를 재는 기간(일)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    cfg = catalog.load_json(catalog.CONFIG / "r2_budget.json", {}) or {}
    limit = int(cfg.get("storage_limit_bytes", 9_000_000_000))
    usage = catalog.load_json(catalog.STATE / "r2_usage.json", {}) or {}
    base = int(usage.get("bytes") or 0)
    since = (usage.get("measured_at") or "")[:10]
    img, aud = daily_growth(a.days)
    all_days = sorted(set(img) | set(aud))
    # 오늘(진행 중)은 제외하고 평균
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    full = [d for d in all_days if d != today] or all_days
    n = max(1, len(full))
    img_day = sum(img[d] for d in full) / n
    aud_day = sum(aud[d] for d in full) / n
    per_day = img_day + aud_day
    after = sum(v for d, v in {**img}.items() if d > since) + sum(v for d, v in aud.items() if d > since)
    now = base + after

    out = {"measured_at": usage.get("measured_at"), "now_bytes": now, "limit_bytes": limit,
           "growth_per_day": {"image": int(img_day), "audio": int(aud_day), "total": int(per_day)},
           "basis_days": full, "scenarios": []}
    print(f"현재 사용량   : {now / 1e9:.2f} GB (측정 {since} + 이후 기록) / 내부 한도 {limit / 1e9:.1f} GB / 무료 {FREE_GB:.0f} GB")
    print(f"최근 {len(full)}일 증가 : 이미지 {img_day / 1e6:,.0f} MB/일 + 음성 {aud_day / 1e6:,.0f} MB/일 = {per_day / 1e6:,.0f} MB/일")
    if per_day <= 0:
        print("증가 기록이 없어 예측할 수 없습니다.")
        return
    left = max(0, limit - now)
    print(f"내부 한도({limit / 1e9:.0f}GB)까지 : {left / 1e9:.2f} GB → 약 {left / per_day:.0f}일 ({(datetime.now(timezone.utc) + timedelta(days=left / per_day)).strftime('%Y-%m-%d')})")
    print()
    print(f"{'한도':>8} {'소진 예상일':>12} {'남은 일수':>9} {'한도 도달 시 월 요금':>20}")
    for gb in (10, 15, 20, 30, 50, 100):
        cap = gb * 1e9
        days_left = max(0, (cap - now) / per_day)
        date = (datetime.now(timezone.utc) + timedelta(days=days_left)).strftime("%Y-%m-%d")
        cost = max(0.0, gb - FREE_GB) * PRICE_PER_GB
        print(f"{gb:>6}GB {date:>12} {days_left:>8.0f}일 {'$%.2f (≈%d원)' % (cost, cost * 1400):>20}")
        out["scenarios"].append({"gb": gb, "days_left": round(days_left), "date": date, "monthly_usd": round(cost, 2)})
    print()
    print("※ 증가 속도가 일정하다고 가정한 단순 예측입니다. 대기 작품이 줄거나 e뮤지엄 한도가 풀리면 달라집니다.")
    if a.json:
        (catalog.STATE / "r2_forecast.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("저장:", catalog.STATE / "r2_forecast.json")


if __name__ == "__main__":
    main()
