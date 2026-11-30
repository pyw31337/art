#!/usr/bin/env python3
"""
외장하드 복사 검증 — 회사 외장하드를 지우기 전에, 개인 외장하드로 빠짐없이 복사됐는지 확인한다.

  python3 scripts/vault/verify_copy.py --src "/Volumes/회사하드/LETS_DATA_VAULT" --dst "/Volumes/개인하드/LETS_DATA_VAULT"
  python3 scripts/vault/verify_copy.py --src ... --dst ... --hash      # SHA-256 이름 파일은 내용까지 전부 재계산 (느림)

확인하는 것
  1) 원본(src)의 모든 파일이 대상(dst)의 같은 위치에 있고 크기가 같은지 (전 서비스 폴더 포함)
  2) 이름이 SHA-256 인 파일(blobs/·thumbs/·audio/ 등)은 대상 파일의 내용 해시가 이름과 같은지
     (기본은 폴더마다 무작위 200개, --hash 면 전부)
  3) 결과를 대상의 manifests/verify-<시각>.json 에 남기고, 하나라도 빠지면 종료 코드 1
※ 대상에만 있는 파일은 문제가 아니다 (집에서 새로 모은 데이터).
※ macOS 숨김 파일(.DS_Store, ._*, .Spotlight-V100 등)은 건너뛴다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

SKIP = re.compile(r"(^|/)(\.DS_Store|\._.*|\.Spotlight-V100|\.Trashes|\.fseventsd|\.TemporaryItems|\.DocumentRevisions-V100)(/|$)")
SHA_NAME = re.compile(r"^([0-9a-f]{64})\.[A-Za-z0-9]+$")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="원본 (회사 외장하드 쪽)")
    ap.add_argument("--dst", required=True, help="대상 (개인 외장하드 쪽)")
    ap.add_argument("--hash", action="store_true", help="SHA-256 이름 파일을 전부 내용 검증")
    ap.add_argument("--sample", type=int, default=200, help="--hash 가 아닐 때 폴더별 내용 검증 표본 수")
    a = ap.parse_args()
    src, dst = Path(a.src), Path(a.dst)
    if not src.is_dir() or not dst.is_dir():
        sys.exit(f"폴더를 찾을 수 없습니다: {src if not src.is_dir() else dst}")

    total = {"files": 0, "bytes": 0}
    missing, size_diff, hash_bad = [], [], []
    hashed = defaultdict(list)
    per_top = defaultdict(lambda: {"files": 0, "bytes": 0, "missing": 0})
    for p in src.rglob("*"):
        rel = p.relative_to(src).as_posix()
        if not p.is_file() or SKIP.search(rel):
            continue
        sz = p.stat().st_size
        top = "/".join(rel.split("/")[:3]) if rel.startswith("services/") else rel.split("/")[0]
        total["files"] += 1
        total["bytes"] += sz
        per_top[top]["files"] += 1
        per_top[top]["bytes"] += sz
        q = dst / rel
        if not q.exists():
            missing.append(rel)
            per_top[top]["missing"] += 1
            continue
        if q.stat().st_size != sz:
            size_diff.append(rel)
            continue
        if SHA_NAME.match(p.name):
            hashed[str(Path(rel).parent)].append(rel)
        if total["files"] % 20000 == 0:
            print(f"  … {total['files']:,}개 확인")

    checked = 0
    for folder, rels in hashed.items():
        pick = rels if a.hash else random.sample(rels, min(a.sample, len(rels)))
        for rel in pick:
            checked += 1
            if sha256_file(dst / rel) != SHA_NAME.match(Path(rel).name).group(1):
                hash_bad.append(rel)

    ok = not (missing or size_diff or hash_bad)
    rep = {"at": datetime.now().isoformat(timespec="seconds"), "src": str(src), "dst": str(dst), "ok": ok,
           "files": total["files"], "bytes": total["bytes"], "hash_checked": checked,
           "missing": len(missing), "size_mismatch": len(size_diff), "hash_mismatch": len(hash_bad),
           "by_folder": per_top, "examples": {"missing": missing[:200], "size_mismatch": size_diff[:200], "hash_mismatch": hash_bad[:200]}}
    out = dst / "manifests"
    out.mkdir(parents=True, exist_ok=True)
    rp = out / f"verify-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    rp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n원본 파일 {total['files']:,}개 · {total['bytes']/1e9:.2f} GB · 내용 해시 검증 {checked:,}개")
    for top, v in sorted(per_top.items(), key=lambda kv: -kv[1]["bytes"])[:25]:
        flag = "✗" if v["missing"] else "✓"
        print(f"  {flag} {top:45s} {v['files']:>9,}개 {v['bytes']/1e9:8.2f} GB  빠짐 {v['missing']:,}")
    print(f"빠진 파일 {len(missing):,} · 크기 다름 {len(size_diff):,} · 내용 손상 {len(hash_bad):,}")
    print(f"기록: {rp}")
    if ok:
        print("✓ 복사 완료 확인 — 원본 외장하드를 지워도 됩니다.")
    else:
        print("✗ 아직 지우면 안 됩니다. 빠진 파일을 다시 복사한 뒤 한 번 더 실행하세요 (예시는 기록 파일 examples 참고).")
        sys.exit(1)


if __name__ == "__main__":
    main()
