#!/usr/bin/env python3
"""볼트에서 사라진 원화·썸네일·음성을 R2 에서 다시 받아 채운다 (2026-12-22 볼트 손상 복구용으로 만듦).

저장소 원장(data/catalog/<노드>/media.jsonl·audio.jsonl)에 적힌 SHA-256 중 볼트에 없는 것을 R2 에서 받는다.
받은 내용의 SHA-256 이 이름과 다르면 저장하지 않는다. 이미 있는 파일은 건드리지 않으므로 다시 실행하면 이어서 한다.
R2 읽기만 하고(목록 Class A 약 200회 + 파일당 Class B 1회) R2 에는 쓰지 않는다.

사용:
  python3 scripts/vault/refill_from_r2.py --dry-run         # 채울 수 있는 양과 R2 에도 없는 양만 센다
  python3 scripts/vault/refill_from_r2.py --minutes 100     # 받기 (시간 상한에 닿으면 멈추고 다음에 이어서)
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import catalog, media  # noqa: E402
from lib.r2 import R2  # noqa: E402
from lib.vault import Vault, room, vault_problem  # noqa: E402

PREFIX = "att/v1/blobs/"
MIN_FREE_GB = 30  # 볼트가 놓인 디스크가 가득 차면 볼트 전체가 위험해진다 (이미지를 담은 외장하드의 여유까지 본다)


def wanted(catalog_dir: Path) -> dict:
    """{(폴더, sha, 확장자): 대표 작품 id} — 원장이 '볼트에 있어야 한다'고 말하는 것 전부"""
    out = {}
    files = sorted(catalog_dir.glob("*/media.jsonl"))
    replaced = {r["replaces"] for f in files for r in catalog.read_jsonl(f) if r.get("replaces")}  # 다시 받은 새 파일로 바뀐 옛 해시
    for f in files:
        for r in catalog.read_jsonl(f):
            if r.get("sha256") and r["sha256"] not in replaced:
                out.setdefault(("blobs", r["sha256"], "webp"), r.get("id"))
            if r.get("thumb_sha256"):
                out.setdefault(("thumbs", r["thumb_sha256"], "webp"), r.get("id"))
    for f in sorted(catalog_dir.glob("*/audio.jsonl")):
        for r in catalog.read_jsonl(f):
            sha = r.get("sha256") or r.get("audio_sha256")
            if sha:
                ext = str(r.get("ext") or (r.get("key") or r.get("url") or "x.mp3").rsplit(".", 1)[-1])
                out.setdefault(("audio", sha, ext), r.get("id"))
    return out


def plan(want: dict, vault, keys: set) -> tuple[list, dict]:
    """받을 목록과, R2 에도 없는 것의 목록(폴더별 [(sha, ext, id)])"""
    have = {k: {p.name for p in (vault.root / k).iterdir()} for k in ("blobs", "thumbs", "audio")}
    todo, absent = [], {}
    for (kind, sha, ext), wid in want.items():
        if f"{sha}.{ext}" in have[kind]:
            continue
        if f"{PREFIX}{sha}.{ext}" in keys:
            todo.append((kind, sha, ext))
        else:
            absent.setdefault(kind, []).append((sha, ext, wid))
    return todo, absent


def fetch(r2, vault, item) -> tuple[str, int]:
    kind, sha, ext = item
    try:
        data = r2.get(f"{PREFIX}{sha}.{ext}")
    except Exception as e:  # 한 점의 오류가 전체를 멈추지 않게
        return f"받기 실패 {type(e).__name__}", 0
    if media.sha256(data) != sha:
        return "해시 불일치", 0
    try:
        vault.write(sha, data, kind, ext)
    except OSError as e:
        return f"저장 실패 {e.strerror}", 0
    return "ok", len(data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--minutes", type=float, default=100)
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    vault = Vault(a.vault)
    bad = vault_problem(vault.root)
    if bad:
        print(f"[refill] ✗ 볼트가 고장 나 있어 쓰지 않습니다: {bad}")
        return 2
    if "STAGING" in str(vault.root).upper():
        print(f"[refill] ✗ 외장하드 볼트가 아니라 임시 보관 폴더입니다: {vault.root}")
        return 2
    r2 = R2()
    if not r2.available:
        print(f"[refill] ✗ R2 를 쓸 수 없습니다: {r2.reason}")
        return 2
    end = time.time() + a.minutes * 60
    keys = {k for k, _ in r2.iter_objects(PREFIX)}
    want = wanted(catalog.ROOT / "data" / "catalog")
    todo, absent = plan(want, vault, keys)
    by = {}
    for k, _, _ in todo:
        by[k] = by.get(k, 0) + 1
    print(f"[refill] 원장 {len(want):,}개 · R2 {len(keys):,}개 · 받을 것 {len(todo):,}개 {by} · "
          f"R2 에도 없음 { {k: len(v) for k, v in absent.items()} }", flush=True)
    if a.dry_run:
        return 0
    stats, size, last = {}, 0, time.time()
    stopped = None
    with ThreadPoolExecutor(a.workers) as ex:
        for i in range(0, len(todo), 240):
            if time.time() > end:
                stopped = "시간 상한"
            elif room(vault.root)["usable_gb"] < MIN_FREE_GB:
                stopped = f"디스크 여유 {MIN_FREE_GB}GB 미만"
            if stopped:
                break
            for why, n in ex.map(lambda t: fetch(r2, vault, t), todo[i:i + 240]):
                stats[why] = stats.get(why, 0) + 1
                size += n
            if time.time() - last > 30:
                last = time.time()
                print(f"[refill] {i + 240:,}/{len(todo):,} · {size / 1e9:.2f}GB · {stats}", flush=True)
    miss = vault.root / "manifests" / "refill_absent.json"
    miss.write_text(json.dumps({k: [list(x) for x in v] for k, v in absent.items()}, ensure_ascii=False), encoding="utf-8")
    print(f"[refill] 끝 · {size / 1e9:.2f}GB · {stats}" + (f" · 중단: {stopped} (다시 실행하면 이어서)" if stopped else ""))
    return 0 if set(stats) <= {"ok"} else 1


if __name__ == "__main__":
    sys.exit(main())
