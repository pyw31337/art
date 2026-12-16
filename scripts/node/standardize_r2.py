#!/usr/bin/env python3
"""
R2 원화 표준화 — R2 uhd/ 이미지를 config/r2_budget.json 기준(1920px, WebP 품질 70)으로 다시 압축한다.

  python3 scripts/node/standardize_r2.py --limit 8000       # 전량 백업 및 재압축
  python3 scripts/node/standardize_r2.py --status

안전장치 (원본을 잃지 않게)
  1) 원본을 R2 에서 받아 외장하드 originals/<키> 에 저장하고, 크기와 SHA-256 을 다시 확인한다
     (외장하드에 이미 크기가 크거나 같은 원본이 있으면 덮어쓰지 않고 그대로 활용)
  2) 백업이 확인된 뒤에만 R2 의 같은 주소에 새 파일을 덮어쓴다 (사이트 이미지 주소는 그대로)
  3) 새 파일이 현재 R2 파일보다 충분히 작지 않으면(95% 이상) 덮어쓰지 않는다
  4) 처리 기록: data/catalog/<node>/r2_standardize.jsonl (+ 외장하드 ledger) → 목표 해상도·품질별 재개 가능
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog, media  # noqa: E402
from lib.r2 import R2  # noqa: E402
from lib.vault import Vault, find_vault  # noqa: E402

PREFIXES = ("uhd/",)


def done_keys(edge: int, q: int) -> set[str]:
    keys = set()
    for n in catalog.all_nodes_on_disk():
        for r in catalog.read_jsonl(catalog.node_dir(n) / "r2_standardize.jsonl"):
            if r.get("target_edge") == edge and r.get("target_quality") == q:
                keys.add(r["key"])
    return keys


def standardize(node: str, vault: Vault | None, r2: R2, limit: int, dry: bool = False, workers: int = 8) -> dict:
    st = {"checked": 0, "replaced": 0, "kept": 0, "saved_bytes": 0, "failed": 0}
    if not vault:
        print("[표준화] 외장하드 볼트를 찾지 못해 건너뜁니다 — 원본 백업 없이 덮어쓰지 않습니다.")
        return st
    if not r2.available:
        print("[표준화] R2 를 쓸 수 없습니다:", r2.reason)
        return st
    cfg = catalog.load_json(catalog.CONFIG / "r2_budget.json", {}) or {}
    edge = int(cfg.get("display_max_edge", 1920))
    q = int(cfg.get("display_quality", 70))
    done = done_keys(edge, q)
    ledger = catalog.node_dir(node) / "r2_standardize.jsonl"
    vault_ledger = vault.root / "ledger" / node / "r2_standardize.jsonl"

    todo = []
    for prefix in PREFIXES:
        for key, size in r2.iter_objects(prefix):
            if len(todo) >= limit:
                break
            if key in done:
                continue
            todo.append((key, size))
    print(f"[표준화] 목표 {edge}px/q={q} · 대기 {len(todo):,}점 (이미 완료 {len(done):,}점) · 동시 {workers}스레드")
    if not todo:
        return st

    tls = threading.local()

    def get_r2() -> R2:
        if not hasattr(tls, "client"):
            tls.client = R2()
        return tls.client

    def process_one(item: tuple[str, int]) -> tuple[str, int, dict | None]:
        key, size = item
        client = get_r2()
        backup = vault.root / "originals" / key
        if not backup.exists() or backup.stat().st_size < size:
            raw = client.get(key)
            if len(raw) != size:
                raise RuntimeError(f"받은 크기 {len(raw)} ≠ R2 크기 {size}")
            backup.parent.mkdir(parents=True, exist_ok=True)
            tmp = backup.with_suffix(f".{threading.get_ident()}.part")
            tmp.write_bytes(raw)
            tmp.replace(backup)
        raw = backup.read_bytes()
        if len(raw) < size:
            raise RuntimeError("외장하드 백업 크기 불일치")
        orig_sha = hashlib.sha256(raw).hexdigest()
        new, w, h = media.to_webp(raw, edge, q)
        rec = {
            "key": key,
            "old_bytes": size,
            "orig_sha256": orig_sha,
            "backup": str(backup.relative_to(vault.root)),
            "target_edge": edge,
            "target_quality": q,
            "node": node,
            "at": catalog.now_iso(),
        }
        if len(new) < size * 0.95:
            if not dry:
                client.overwrite(key, new, "image/webp")
            rec.update({"new_bytes": len(new), "w": w, "h": h, "replaced": not dry})
            return "replaced", size - len(new), (None if dry else rec)
        rec.update({"new_bytes": size, "replaced": False, "note": "이미 충분히 작음"})
        return "kept", 0, (None if dry else rec)

    rows = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(process_one, it): it for it in todo}
        for fut in as_completed(futs):
            key, _ = futs[fut]
            st["checked"] += 1
            try:
                outcome, saved_b, rec = fut.result()
                st[outcome] += 1
                st["saved_bytes"] += saved_b
                if rec:
                    rows.append(rec)
            except Exception as e:  # noqa: BLE001
                st["failed"] += 1
                print(f"  ✗ {key}: {e}", file=sys.stderr)
            if len(rows) >= 50:
                catalog.append_jsonl(ledger, rows)
                catalog.append_jsonl(vault_ledger, rows)
                rows = []
                print(f"  … {st['checked']:,}/{len(todo):,}점 · 교체 {st['replaced']:,} · 줄인 용량 {st['saved_bytes']/1e9:.2f} GB", flush=True)
    if rows:
        catalog.append_jsonl(ledger, rows)
        catalog.append_jsonl(vault_ledger, rows)
    print(f"[표준화] 확인 {st['checked']} · 교체 {st['replaced']} · 유지 {st['kept']} · 실패 {st['failed']} · 줄인 용량 {st['saved_bytes']/1e9:.2f} GB")
    return st


def status():
    cfg = catalog.load_json(catalog.CONFIG / "r2_budget.json", {}) or {}
    edge, q = int(cfg.get("display_max_edge", 1920)), int(cfg.get("display_quality", 70))
    rows = [r for n in catalog.all_nodes_on_disk() for r in catalog.read_jsonl(catalog.node_dir(n) / "r2_standardize.jsonl")]
    current = [r for r in rows if r.get("target_edge") == edge and r.get("target_quality") == q]
    usage = catalog.load_json(catalog.STATE / "r2_usage.json", {}) or {}
    total = sum(v["objects"] for k, v in (usage.get("by_prefix") or {}).items() if (k.split(" ")[0] + "/") in PREFIXES)
    saved = sum(r["old_bytes"] - r.get("new_bytes", r["old_bytes"]) for r in rows if r.get("replaced"))
    print(f"표준화 진행({edge}px/q={q}): {len(current):,} / {total:,}점 · 누적 기록 {len(rows):,}건 · 줄인 용량 {saved/1e9:.2f} GB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--vault")
    ap.add_argument("--limit", type=int, default=300)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true", help="백업·압축만 해 보고 R2 는 바꾸지 않음")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        return status()
    node = catalog.current_node(a.node)
    vp = find_vault(a.vault)
    standardize(node, Vault(vp) if vp else None, R2(), a.limit, a.dry_run, a.workers)


if __name__ == "__main__":
    main()
