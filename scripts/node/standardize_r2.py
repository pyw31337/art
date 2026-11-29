#!/usr/bin/env python3
"""
R2 원화 표준화 — 4K 로 올라가 있던 uhd/ 이미지를 RULE #74 규격(긴 변 2400px, WebP 품질 85)으로 다시 압축한다.

  python3 scripts/node/standardize_r2.py --limit 300        # 집 아이맥에서 (letsart_node.py run 이 자동으로 조금씩 실행)
  python3 scripts/node/standardize_r2.py --status

안전장치 (원본을 잃지 않게)
  1) 원본을 R2 에서 받아 외장하드 originals/<키> 에 저장하고, 크기와 SHA-256 을 다시 확인한다
  2) 백업이 확인된 뒤에만 R2 의 같은 주소에 새 파일을 덮어쓴다 (사이트 이미지 주소는 그대로)
  3) 새 파일이 원본보다 충분히 작지 않으면(95% 이상) 덮어쓰지 않는다
  4) 처리 기록: data/catalog/<node>/r2_standardize.jsonl (+ 외장하드 ledger) → 중단돼도 이어서, 두 번 처리하지 않음
예상: 13.2GB → 약 5.7GB (샘플 5장 실측 평균 43%)
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog, media  # noqa: E402
from lib.r2 import R2  # noqa: E402
from lib.vault import Vault, find_vault  # noqa: E402

PREFIXES = ("uhd/",)


def done_keys() -> set[str]:
    keys = set()
    for n in catalog.all_nodes_on_disk():
        for r in catalog.read_jsonl(catalog.node_dir(n) / "r2_standardize.jsonl"):
            keys.add(r["key"])
    return keys


def standardize(node: str, vault: Vault | None, r2: R2, limit: int, dry: bool = False) -> dict:
    st = {"checked": 0, "replaced": 0, "kept": 0, "saved_bytes": 0, "failed": 0}
    if not vault:
        print("[표준화] 외장하드 볼트를 찾지 못해 건너뜁니다 — 원본 백업 없이 덮어쓰지 않습니다.")
        return st
    if not r2.available:
        print("[표준화] R2 를 쓸 수 없습니다:", r2.reason)
        return st
    cfg = catalog.load_json(catalog.CONFIG / "r2_budget.json", {}) or {}
    edge, q = int(cfg.get("display_max_edge", 2400)), 85
    done = done_keys()
    ledger = catalog.node_dir(node) / "r2_standardize.jsonl"
    vault_ledger = vault.root / "ledger" / node / "r2_standardize.jsonl"
    rows = []
    for prefix in PREFIXES:
        for key, size in r2.iter_objects(prefix):
            if st["checked"] >= limit:
                break
            if key in done:
                continue
            st["checked"] += 1
            try:
                # 1) 원본 백업 + 검증
                backup = vault.root / "originals" / key
                if not (backup.exists() and backup.stat().st_size == size):
                    raw = r2.get(key)
                    if len(raw) != size:
                        raise RuntimeError(f"받은 크기 {len(raw)} ≠ R2 크기 {size}")
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    tmp = backup.with_suffix(backup.suffix + ".part")
                    tmp.write_bytes(raw)
                    tmp.replace(backup)
                raw = backup.read_bytes()
                if len(raw) != size:
                    raise RuntimeError("외장하드 백업 크기 불일치")
                orig_sha = hashlib.sha256(raw).hexdigest()
                # 2) RULE #74 재압축
                new, w, h = media.to_webp(raw, edge, q)
                rec = {"key": key, "old_bytes": size, "orig_sha256": orig_sha, "backup": str(backup.relative_to(vault.root)),
                       "node": node, "at": catalog.now_iso()}
                if len(new) < size * 0.95:
                    if not dry:
                        r2.overwrite(key, new, "image/webp")
                    rec.update({"new_bytes": len(new), "w": w, "h": h, "replaced": not dry})
                    st["replaced"] += 1
                    st["saved_bytes"] += size - len(new)
                else:
                    rec.update({"new_bytes": size, "replaced": False, "note": "이미 충분히 작음"})
                    st["kept"] += 1
                if not dry:
                    rows.append(rec)
            except Exception as e:  # noqa: BLE001
                st["failed"] += 1
                print(f"  ✗ {key}: {e}", file=sys.stderr)
            if len(rows) >= 25:
                catalog.append_jsonl(ledger, rows); catalog.append_jsonl(vault_ledger, rows); rows = []
                print(f"  … {st['checked']}점 · 줄인 용량 {st['saved_bytes']/1e9:.2f} GB")
    catalog.append_jsonl(ledger, rows)
    catalog.append_jsonl(vault_ledger, rows)
    print(f"[표준화] 확인 {st['checked']} · 교체 {st['replaced']} · 유지 {st['kept']} · 실패 {st['failed']} · 줄인 용량 {st['saved_bytes']/1e9:.2f} GB")
    return st


def status():
    rows = [r for n in catalog.all_nodes_on_disk() for r in catalog.read_jsonl(catalog.node_dir(n) / "r2_standardize.jsonl")]
    usage = catalog.load_json(catalog.STATE / "r2_usage.json", {}) or {}
    total = sum(v["objects"] for k, v in (usage.get("by_prefix") or {}).items() if k.startswith(PREFIXES))
    saved = sum(r["old_bytes"] - r.get("new_bytes", r["old_bytes"]) for r in rows)
    print(f"표준화 진행: {len(rows):,} / {total:,}점 · 줄인 용량 {saved/1e9:.2f} GB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node")
    ap.add_argument("--vault")
    ap.add_argument("--limit", type=int, default=300)
    ap.add_argument("--dry-run", action="store_true", help="백업·압축만 해 보고 R2 는 바꾸지 않음")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        return status()
    node = catalog.current_node(a.node)
    vp = find_vault(a.vault)
    standardize(node, Vault(vp) if vp else None, R2(), a.limit, a.dry_run)


if __name__ == "__main__":
    main()
