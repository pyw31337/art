#!/usr/bin/env python3
"""
외장하드 볼트 병합 — 회사 외장하드의 수집 데이터를 집 외장하드로 합친다 (반대 방향도 동일).

  python3 scripts/vault/merge_vault.py --src "/Volumes/회사하드/LETS_DATA_VAULT/services/art" \
                                       --dst "/Volumes/집하드/LETS_DATA_VAULT/services/art" [--dry-run]

규칙 (몇 번을 실행해도 결과가 같다 = 멱등)
  - blobs/ thumbs/ audio/ : 파일 이름이 내용의 SHA-256 이므로, 대상에 없는 파일만 복사한다.
                            복사 후 해시를 다시 계산해 손상 여부를 확인한다. 같은 이름이 있으면 건너뛴다.
  - metadata/<id>.json    : 대상에 없으면 복사. 둘 다 있으면 더 최근 파일을 남긴다.
  - ledger/<node>/*.jsonl : 줄 단위 합집합 (같은 줄은 한 번만). 노드별 폴더라 서로 섞이지 않는다.
  - checkpoints/ logs/    : v1 수집기 자료. 대상에 없는 파일만 복사.
  - 끝나면 manifests/merge-<시각>.json 에 복사·건너뜀·오류 건수를 남긴다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

HASHED = ("blobs", "thumbs", "audio")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def merge_hashed(src: Path, dst: Path, dry: bool, rep: dict):
    for kind in HASHED:
        s, d = src / kind, dst / kind
        if not s.exists():
            continue
        d.mkdir(parents=True, exist_ok=True)
        for f in s.iterdir():
            if not f.is_file() or f.name.startswith(".") or f.suffix == ".part":
                continue
            target = d / f.name
            if target.exists():
                rep["skipped"] += 1
                continue
            if dry:
                rep["copied"] += 1
                rep["bytes"] += f.stat().st_size
                continue
            tmp = target.with_suffix(target.suffix + ".part")
            shutil.copy2(f, tmp)
            if sha256_file(tmp) != f.stem:
                tmp.unlink(missing_ok=True)
                rep["errors"].append(f"해시 불일치(원본 손상 가능): {kind}/{f.name}")
                continue
            tmp.replace(target)
            rep["copied"] += 1
            rep["bytes"] += f.stat().st_size


def merge_metadata(src: Path, dst: Path, dry: bool, rep: dict):
    s, d = src / "metadata", dst / "metadata"
    if not s.exists():
        return
    d.mkdir(parents=True, exist_ok=True)
    for f in s.glob("*.json"):
        t = d / f.name
        if t.exists() and t.stat().st_mtime >= f.stat().st_mtime:
            rep["skipped"] += 1
            continue
        if not dry:
            shutil.copy2(f, t)
        rep["metadata"] += 1


def merge_ledgers(src: Path, dst: Path, dry: bool, rep: dict):
    s = src / "ledger"
    if not s.exists():
        return
    for f in s.rglob("*.jsonl"):
        t = dst / "ledger" / f.relative_to(s)
        have = set(t.read_text(encoding="utf-8").splitlines()) if t.exists() else set()
        new = [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and ln not in have]
        rep["ledger_lines"] += len(new)
        if new and not dry:
            t.parent.mkdir(parents=True, exist_ok=True)
            with open(t, "a", encoding="utf-8") as out:
                out.write("\n".join(new) + "\n")


def merge_plain(src: Path, dst: Path, dry: bool, rep: dict):
    for kind in ("checkpoints", "logs"):
        s = src / kind
        if not s.exists():
            continue
        for f in s.rglob("*"):
            if f.is_file():
                t = dst / kind / f.relative_to(s)
                if not t.exists():
                    if not dry:
                        t.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(f, t)
                    rep["copied"] += 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="가져올 볼트 (예: 회사 외장하드 .../LETS_DATA_VAULT/services/art)")
    ap.add_argument("--dst", required=True, help="합칠 볼트 (예: 집 외장하드 .../LETS_DATA_VAULT/services/art)")
    ap.add_argument("--dry-run", action="store_true", help="복사하지 않고 무엇이 바뀔지만 보여줌")
    a = ap.parse_args()
    src, dst = Path(a.src), Path(a.dst)
    if not src.is_dir():
        sys.exit(f"원본 볼트가 없습니다: {src}")
    if src.resolve() == dst.resolve():
        sys.exit("원본과 대상이 같습니다.")
    dst.mkdir(parents=True, exist_ok=True)
    rep = {"src": str(src), "dst": str(dst), "dry_run": a.dry_run, "copied": 0, "skipped": 0, "bytes": 0,
           "metadata": 0, "ledger_lines": 0, "errors": []}
    merge_hashed(src, dst, a.dry_run, rep)
    merge_metadata(src, dst, a.dry_run, rep)
    merge_ledgers(src, dst, a.dry_run, rep)
    merge_plain(src, dst, a.dry_run, rep)
    rep["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not a.dry_run:
        m = dst / "manifests"
        m.mkdir(parents=True, exist_ok=True)
        (m / f"merge-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(("[미리보기] " if a.dry_run else "") +
          f"파일 복사 {rep['copied']:,}개 ({rep['bytes']/1e9:.2f} GB) · 이미 있음 {rep['skipped']:,}개 · "
          f"메타데이터 {rep['metadata']:,}개 · 원장 {rep['ledger_lines']:,}줄 · 오류 {len(rep['errors'])}개")
    for e in rep["errors"][:20]:
        print("  !", e)
    sys.exit(1 if rep["errors"] else 0)


if __name__ == "__main__":
    main()
