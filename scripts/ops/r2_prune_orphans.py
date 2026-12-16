#!/usr/bin/env python3
"""
R2 고아 객체 정리 — 사이트·원장이 어디에서도 가리키지 않는 객체를 '백업 후' 지운다.

  python3 scripts/ops/r2_prune_orphans.py              # 계획만 출력 (아무것도 바꾸지 않음)
  python3 scripts/ops/r2_prune_orphans.py --apply      # 로컬 백업 → 크기 검증 → R2 삭제

안전장치
  - 올라온 지 3일(--min-age-days)이 안 된 객체는 건드리지 않는다 (원장에 아직 반영되기 전일 수 있다).
  - 지우기 전에 반드시 백업 폴더(기본 ~/.letsart/r2_orphan_backup/<날짜>/)로 내려받고 바이트 수를 검증한다. 되돌리려면 같은 키로 다시 올리면 된다.
  - uhd/·thumbnails/·featured/ 접두는 고아 판정 대상에서 제외한다 (이름으로 참조되는 예전 구조).
  - 한 번에 지우는 양은 --max-gb (기본 3) 이하.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts/ops"))
from lib import r2 as r2lib  # noqa: E402
from r2_audit import referenced, is_ref_sha  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--min-age-days", type=int, default=3)
    ap.add_argument("--max-gb", type=float, default=3.0)
    ap.add_argument("--backup", default=str(Path.home() / ".letsart" / "r2_orphan_backup"))
    a = ap.parse_args()
    r = r2lib.R2()
    if not r.available:
        sys.exit("R2 를 쓸 수 없습니다: " + str(r.reason))
    refs = referenced()
    cutoff = datetime.now(timezone.utc) - timedelta(days=a.min_age_days)
    cand, token = [], None
    while True:
        kw = {"Bucket": r.bucket, "Prefix": "att/v1/blobs/", "MaxKeys": 1000}
        if token:
            kw["ContinuationToken"] = token
        resp = r.client.list_objects_v2(**kw)
        for o in resp.get("Contents", []):
            if o["Key"] not in refs and not is_ref_sha(o["Key"], refs) and o["LastModified"] < cutoff:
                cand.append((o["Key"], o["Size"]))
        if not resp.get("IsTruncated"):
            break
        token = resp["NextContinuationToken"]
    total = sum(s for _, s in cand)
    print(f"참조 키 {len(refs):,} · 고아 후보(올린 지 {a.min_age_days}일 이상) {len(cand):,}개 {total / 1e9:.2f}GB")
    if not a.apply:
        print("계획만 출력했습니다. 실제로 정리하려면 --apply")
        return
    out = Path(a.backup) / datetime.now().strftime("%Y%m%d")
    out.mkdir(parents=True, exist_ok=True)
    done = freed = 0
    budget = int(a.max_gb * 1e9)
    manifest = []
    for k, sz in cand:
        if freed + sz > budget:
            break
        dst = out / k.replace("/", "__")
        if not dst.exists() or dst.stat().st_size != sz:
            r.client.download_file(r.bucket, k, str(dst))
        if dst.stat().st_size != sz:
            print("  ! 백업 크기 불일치 — 건너뜀", k)
            continue
        r.client.delete_object(Bucket=r.bucket, Key=k)
        manifest.append({"key": k, "bytes": sz})
        done += 1
        freed += sz
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    print(f"삭제 {done:,}개 · {freed / 1e9:.2f}GB 확보 · 백업: {out}")
    print("data/state/r2_usage.json 은 'letsart_node.py measure-r2' 로 다시 측정하세요.")


if __name__ == "__main__":
    main()
