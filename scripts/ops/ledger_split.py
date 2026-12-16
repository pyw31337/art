#!/usr/bin/env python3
"""
원장(jsonl) 하나가 너무 커졌을 때 조각으로 나눈다 — 파일 순서는 그대로 두고 자르기만 한다.

  python3 scripts/ops/ledger_split.py data/catalog/ci/works.jsonl            # 20MB 조각으로
  python3 scripts/ops/ledger_split.py data/catalog/ci/works.jsonl --max-bytes 20000000 --dry

배경(2026-12-14): GitHub 은 한 파일이 100MB 를 넘으면 푸시를 거절한다. `Daily Open Access Ingest` 의
collect 작업이 data/catalog/ci/works.jsonl(100.09MB)을 밀어 올리다 pre-receive hook 에 막혔다.
하루 1~2MB 씩 자라는 원장은 언젠가 반드시 그 벽에 닿으므로, 앞으로는 수집기가 `catalog.append_ledger()` 로
쓰면서 한도(기본 20MB)에 닿은 조각을 works-0001.jsonl 처럼 굳힌다. 이 스크립트는 이미 커진 파일을 한 번 나눌 때 쓴다.

읽는 쪽은 모두 `catalog.read_ledger()` / `catalog.load_catalog()` 를 쓰므로 조각이 늘어도 그대로 동작한다.
지우는 파일은 없고, 마지막 조각은 원래 이름(works.jsonl)으로 남아 다음 수집이 그대로 이어 쓴다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ledger", help="나눌 원장 파일 (예: data/catalog/ci/works.jsonl)")
    ap.add_argument("--max-bytes", type=int, default=catalog.LEDGER_PART_BYTES, help="조각 하나의 최대 바이트")
    ap.add_argument("--dry", action="store_true", help="무엇을 할지만 보여 주고 파일은 건드리지 않는다")
    a = ap.parse_args()

    path = Path(a.ledger)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    if not path.exists():
        print(f"원장이 없습니다: {path}", file=sys.stderr)
        return 2

    data = path.read_bytes()
    if len(data) < a.max_bytes:
        print(f"{path.name}: {len(data):,}바이트 — 나누지 않아도 됩니다 (기준 {a.max_bytes:,})")
        return 0

    lines = data.splitlines(keepends=True)
    # 이미 굳힌 조각이 있으면 그 뒤 번호로 이어 붙인다(번호가 수집 순서다).
    last = 0
    for p in catalog.ledger_parts(path):
        if p != path:
            last = max(last, int(p.stem.rsplit("-", 1)[-1]))
    chunks: list[list[bytes]] = [[]]
    size = 0
    for ln in lines:
        if chunks[-1] and size + len(ln) > a.max_bytes:
            chunks.append([])
            size = 0
        chunks[-1].append(ln)
        size += len(ln)
    # 마지막 덩어리는 원래 이름으로 남긴다 — 다음 수집이 같은 파일에 이어 쓴다.
    files = [(path.parent / f"{path.stem}-{last + i + 1:04d}{path.suffix}", c)
             for i, c in enumerate(chunks[:-1])]
    files.append((path, chunks[-1]))

    if a.dry:
        for f, c in files:
            print(f"  {f.name}: {sum(len(x) for x in c):,}바이트 · {len(c):,}줄")
        print(f"{len(files)}개 파일로 나눕니다 (지금 {len(data):,}바이트 · {len(lines):,}줄)")
        return 0

    for f, c in files[:-1]:
        f.write_bytes(b"".join(c))
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(b"".join(files[-1][1]))
    tmp.replace(path)

    # 확인: 나눈 뒤에도 줄 수가 같아야 한다(자르기만 하고 고치지 않았으므로)
    after = sum(1 for _ in catalog.read_ledger(path))
    if after != len(lines):
        print(f"!! 줄 수가 달라졌습니다: 전 {len(lines):,} → 후 {after:,}", file=sys.stderr)
        return 1
    print(f"{path} → {len(files)}개 조각 (줄 {after:,} 그대로)")
    for f, c in files:
        print(f"  {f.relative_to(path.parent.parent.parent)}: {sum(len(x) for x in c):,}바이트 · {len(c):,}줄")
    return 0


if __name__ == "__main__":
    sys.exit(main())
