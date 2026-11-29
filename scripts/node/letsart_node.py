#!/usr/bin/env python3
"""
렛츠아트 수집 노드 에이전트 — 회사 맥미니 / 집 아이맥에서 실행

  python3 scripts/node/letsart_node.py status          이 기기 설정과 밀린 작업 확인
  python3 scripts/node/letsart_node.py measure-r2      R2 실제 사용량 측정 (최초 1회, 이후 가끔)
  python3 scripts/node/letsart_node.py run             git 동기화 → 신규 작품 발견 → 이미지 저장·업로드 → 음성 도슨트 → git 푸시

한 번의 run 이 하는 일
  1) git pull: 다른 노드와 GitHub Actions 가 남긴 원장을 받는다 (누가 무엇을 이미 처리했는지 공유)
  2) discover: 오픈액세스 미술관에서 신규 작품 메타데이터 수집 → data/catalog/<node>/works.jsonl
  3) materialize: 아직 이미지가 없는 작품을 내려받아 RULE #74 WebP 로 변환 → 외장하드 저장 → R2 업로드
       - 담당: crc32(작품ID) % shards == 내 shard 인 작품 먼저, 여력이 남으면 다른 노드 몫 중
         steal_after_days 일 넘게 밀린 작품을 돕는다
       - 이미지 이름은 SHA-256. 같은 이미지는 외장하드·R2 어디에도 두 번 저장되지 않는다
       - R2 무료 티어 상한(config/r2_budget.json)을 넘으면 외장하드에만 저장하고 사이트는 미술관 CDN 이미지를 쓴다
  4) audio: 음성 도슨트 MP3 생성 (scripts/enrich/generate_docent_audio.py)
  5) git push: 이 노드 폴더(data/catalog/<node>, data/state/<node>)만 커밋 → 다른 노드와 충돌하지 않음
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog, media  # noqa: E402
from lib.r2 import R2  # noqa: E402
from lib.vault import Vault, find_vault  # noqa: E402

UA = "Mozilla/5.0 LetsArt-Node/2.0 (+https://github.com/pyw31337/art)"
USAGE = catalog.STATE / "r2_usage.json"


def budget_cfg() -> dict:
    return catalog.load_json(catalog.CONFIG / "r2_budget.json", {}) or {}


# ------------------------------------------------------------------ git
def git(*args, check=True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], text=True, capture_output=True, check=check)


def git_pull():
    r = git("pull", "--rebase", "--autostash", check=False)
    print("[git] pull:", (r.stdout or r.stderr).strip().splitlines()[-1:] or "ok")


def git_push(node: str, message: str):
    paths = [str(catalog.node_dir(node)), str(catalog.state_dir(node)), str(ROOT / "data/enrich/spoken" / f"{node}.jsonl")]
    if USAGE.exists():
        paths.append(str(USAGE))
    git("add", "--", *[p for p in paths if Path(p).exists()], check=False)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        print("[git] 커밋할 변경 없음")
        return
    git("commit", "-m", message)
    for attempt in range(4):
        r = git("push", check=False)
        if r.returncode == 0:
            print("[git] push 완료")
            return
        # 다른 노드/CI 가 먼저 푸시함 → 받아서 다시 (노드별 폴더가 달라 충돌 없음)
        git("pull", "--rebase", "--autostash", check=False)
        time.sleep(2 ** attempt)
    print("[git] push 실패 — 다음 실행에서 다시 시도합니다:", r.stderr.strip()[:300], file=sys.stderr)


# ------------------------------------------------------------------ R2 예산
def r2_allowance(cfg: dict) -> tuple[int | None, str]:
    """이번에 더 올려도 되는 바이트. None 이면 업로드 금지(사유 포함)."""
    usage = catalog.load_json(USAGE, None)
    if not usage:
        return None, "R2 사용량을 아직 측정하지 않았습니다 → letsart_node.py measure-r2 를 먼저 실행하세요"
    base = int(usage.get("bytes") or 0)
    since = usage.get("measured_at") or ""
    added = 0
    seen = set()
    for node in catalog.all_nodes_on_disk():
        for name in ("media.jsonl", "audio.jsonl"):
            for rec in catalog.read_jsonl(catalog.node_dir(node) / name):
                if not rec.get("r2") or (rec.get("at") or "") <= since:
                    continue
                for sk, bk in (("sha256", "bytes"), ("thumb_sha256", "thumb_bytes")):
                    if rec.get(sk) and rec[sk] not in seen:
                        seen.add(rec[sk])
                        added += int(rec.get(bk) or 0)
    _, month_ops = catalog.r2_bytes_by_ledgers()
    if month_ops >= int(cfg.get("class_a_monthly_limit", 800000)):
        return None, f"이번 달 업로드 횟수 상한 도달 ({month_ops})"
    left = int(cfg.get("storage_limit_bytes", 9_000_000_000)) - base - added
    if left <= 0:
        return None, f"R2 저장 상한 도달 (측정 {base/1e9:.2f}GB + 이후 {added/1e9:.2f}GB)"
    return left, f"R2 여유 {left/1e9:.2f}GB"


# ------------------------------------------------------------------ materialize
def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last = None
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"다운로드 실패 {url}: {last}")


def plan_queue(node: str, cat: dict, done: dict) -> tuple[list[str], int, int]:
    cfg = catalog.nodes_config()
    shards = int(cfg.get("shards", 1))
    me = (cfg.get("nodes") or {}).get(node, {})
    if me and me.get("active") is False:
        print(f"[materialize] {node} 는 config/nodes.json 에서 일시 중지(active: false) 상태라 이미지 처리를 하지 않습니다.")
        return [], 0, 0
    my_shard = me.get("shard")
    steal_cut = (datetime.now(timezone.utc) - timedelta(days=int(cfg.get("steal_after_days", 2)))).isoformat()
    own, steal = [], []
    for wid, rec in cat.items():
        if wid in done or not rec.get("remote_image_url"):
            continue
        if my_shard is None or catalog.shard_of(wid, shards) == my_shard:
            own.append(wid)
        elif (rec.get("harvested_at") or "") < steal_cut:
            steal.append(wid)
    # 도와주는 작업은 상대 노드 대기열의 끝에서부터 → 상대 노드(앞에서부터 처리)와 같은 작품을 동시에 잡을 확률을 줄인다
    steal.reverse()
    return own + steal, len(own), len(steal)


def materialize(node: str, vault: Vault | None, limit: int, upload: bool) -> dict:
    cfg = budget_cfg()
    cat = catalog.load_catalog()
    done = catalog.load_media()
    queue, n_own, n_steal = plan_queue(node, cat, done)
    print(f"[materialize] 대기 {len(queue)}점 (내 담당 {n_own}, 다른 노드 밀린 작업 {n_steal}) → 이번 실행 최대 {limit}점")
    if not vault:
        print("[materialize] 외장하드 볼트를 찾지 못해 건너뜁니다 (LETSART_VAULT_ROOT 또는 ~/.letsart_vault_path 확인)")
        return {"processed": 0}

    r2 = R2() if upload else None
    allowance, why = r2_allowance(cfg) if (r2 and r2.available) else (None, r2.reason if r2 else "업로드 끔 (--no-upload)")
    print(f"[materialize] R2: {why}")
    max_up = int(cfg.get("max_uploads_per_run", 400))
    prefix = cfg.get("key_prefix", "att/v1/blobs/")

    ledger = catalog.node_dir(node) / "media.jsonl"
    vault_ledger = vault.root / "ledger" / node / "media.jsonl"
    stats = {"processed": 0, "uploaded": 0, "vault_only": 0, "failed": 0}
    rows = []

    def prepare(wid):
        rec = cat[wid]
        raw = None
        legacy = rec.get("vault_blob_sha256")
        if legacy and vault.has(legacy):
            raw = vault.blob(legacy).read_bytes()  # v1 수집기가 이미 외장하드에 저장한 원화 재사용
        if raw is None:
            raw = fetch(rec["remote_image_url"])
        if media.is_webp(raw) and legacy:
            disp, w, h = raw, rec.get("width"), rec.get("height")
        else:
            disp, w, h = media.to_webp(raw, int(cfg.get("display_max_edge", 2400)), int(cfg.get("display_quality", 86)))
        thumb, _, _ = media.to_webp(disp, int(cfg.get("thumb_max_edge", 480)), int(cfg.get("thumb_quality", 80)))
        return wid, disp, thumb, w, h

    batch = queue[:limit]
    with ThreadPoolExecutor(4) as ex:
        futures = {wid: ex.submit(prepare, wid) for wid in batch}
        for wid in batch:
            try:
                _, disp, thumb, w, h = futures[wid].result()
            except Exception as e:  # noqa: BLE001
                stats["failed"] += 1
                print(f"  ✗ {wid}: {e}", file=sys.stderr)
                continue
            sha, tsha = media.sha256(disp), media.sha256(thumb)
            vault.write(sha, disp)
            vault.write(tsha, thumb, "thumbs")
            uploaded, ops = False, 0
            need = len(disp) + len(thumb)
            if allowance is not None and allowance > need and stats["uploaded"] < max_up:
                try:
                    ops += int(r2.put(f"{prefix}{sha}.webp", disp, "image/webp"))
                    ops += int(r2.put(f"{prefix}{tsha}.webp", thumb, "image/webp"))
                    uploaded = True
                    allowance -= need
                    stats["uploaded"] += 1
                except Exception as e:  # noqa: BLE001
                    print(f"  ! R2 업로드 실패 {wid}: {e}", file=sys.stderr)
            if not uploaded:
                stats["vault_only"] += 1
            rows.append({"id": wid, "sha256": sha, "bytes": len(disp), "w": w, "h": h,
                         "thumb_sha256": tsha, "thumb_bytes": len(thumb), "r2": uploaded, "uploads": ops,
                         "node": node, "at": catalog.now_iso()})
            stats["processed"] += 1
            if len(rows) >= 20:
                catalog.append_jsonl(ledger, rows)
                catalog.append_jsonl(vault_ledger, rows)
                rows = []
                print(f"  … {stats['processed']}/{len(batch)} (R2 {stats['uploaded']})")
    catalog.append_jsonl(ledger, rows)
    catalog.append_jsonl(vault_ledger, rows)
    print(f"[materialize] 완료 {stats}")
    return stats


# ------------------------------------------------------------------ commands
def cmd_status(node: str, vault_arg: str | None):
    cfg = catalog.nodes_config()
    me = (cfg.get("nodes") or {}).get(node)
    vault = find_vault(vault_arg)
    cat = catalog.load_catalog()
    done = catalog.load_media()
    queue, n_own, n_steal = plan_queue(node, cat, done)
    r2 = R2()
    print(f"노드        : {node} ({(me or {}).get('label', '미등록 — config/nodes.json 에 추가하세요')})")
    print(f"담당 shard  : {(me or {}).get('shard')} / {cfg.get('shards')}")
    print(f"외장하드    : {vault or '찾지 못함'}")
    print(f"R2          : {'사용 가능' if r2.available else r2.reason}")
    if r2.available:
        print(f"R2 예산     : {r2_allowance(budget_cfg())[1]}")
    print(f"카탈로그    : {len(cat):,}점 · 이미지 저장 완료 {len(done):,}점 (R2 {sum(1 for d in done.values() if d.get('r2')):,})")
    print(f"밀린 작업   : 내 담당 {n_own:,} · 도울 수 있는 작업 {n_steal:,}")
    print(f"노드 원장   : {', '.join(catalog.all_nodes_on_disk()) or '-'}")


def cmd_measure(node: str):
    r2 = R2()
    if not r2.available:
        raise SystemExit(r2.reason)
    bd: dict = {}
    count, total = r2.measure(breakdown=bd)
    by = dict(sorted(bd.items(), key=lambda kv: -kv[1]["bytes"]))
    catalog.save_json(USAGE, {"measured_at": catalog.now_iso(), "measured_by": node, "objects": count, "bytes": total,
                              "bucket": r2.bucket, "by_prefix": by})
    for k, v in list(by.items())[:12]:
        print(f"  {k:40s} {v['objects']:>7,}개 {v['bytes']/1e9:7.2f} GB")
    print(f"R2 {r2.bucket}: 객체 {count:,}개 · {total/1e9:.2f} GB → {USAGE.relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["status", "run", "materialize", "measure-r2"])
    ap.add_argument("--node")
    ap.add_argument("--vault", help="외장하드 볼트 경로 (기본: 자동 탐색)")
    ap.add_argument("--discover", type=int, default=100, help="소스별 신규 발견 상한 (0 이면 건너뜀)")
    ap.add_argument("--limit", type=int, default=300, help="이번 실행에서 이미지 처리할 최대 작품 수")
    ap.add_argument("--audio", type=int, default=40, help="이번 실행에서 음성 도슨트를 만들 최대 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--naturalize", type=int, default=30, help="로컬 LLM 으로 구어체로 다듬을 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--standardize", type=int, default=200, help="R2 4K 원화를 외장하드에 백업 후 2400px 로 재압축할 수 (0 이면 건너뜀)")
    ap.add_argument("--photos", type=int, default=30, help="풍경 사진 테마·소스별 신규 수집 상한 (0 이면 건너뜀)")
    ap.add_argument("--no-upload", action="store_true", help="R2 업로드 없이 외장하드에만 저장")
    ap.add_argument("--no-git", action="store_true", help="git pull/push 생략")
    a = ap.parse_args()
    node = catalog.current_node(a.node)

    if a.command == "status":
        return cmd_status(node, a.vault)
    if a.command == "measure-r2":
        cmd_measure(node)
        if not a.no_git:
            git_push(node, f"chore(node:{node}): R2 사용량 측정")
        return
    vault_path = find_vault(a.vault)
    vault = Vault(vault_path) if vault_path else None
    if a.command == "materialize":
        materialize(node, vault, a.limit, not a.no_upload)
        return

    # run
    if not a.no_git:
        git_pull()
    if a.discover > 0:
        subprocess.run([sys.executable, str(ROOT / "scripts/collect/open_access_collector.py"),
                        "--node", node, "--per-source", str(a.discover)], check=False)
    if a.photos > 0:
        subprocess.run([sys.executable, str(ROOT / "scripts/collect/photo_collector.py"), "--node", node, "--per-theme", str(a.photos)], check=False)
    st = materialize(node, vault, a.limit, not a.no_upload)
    if a.standardize > 0 and not a.no_upload:
        from standardize_r2 import standardize  # scripts/node/standardize_r2.py
        standardize(node, vault, R2(), a.standardize)
    if a.naturalize > 0:  # 음성 합성 전에 구어체로 다듬어 두면 이번 실행에서 바로 자연스러운 음성이 만들어진다
        subprocess.run([sys.executable, str(ROOT / "scripts/enrich/naturalize_docent.py"), "--node", node, "--limit", str(a.naturalize)], check=False)
    if a.audio > 0:
        vcfg = catalog.load_json(catalog.CONFIG / "voice.json", {}) or {}
        provider = vcfg.get("node_provider") or vcfg.get("provider") or "edge"
        if provider == "chatterbox":
            try:
                import chatterbox  # noqa: F401  (설치돼 있을 때만)
            except ImportError:
                print("[audio] Chatterbox 미설치 → Microsoft 음성으로 생성 (설치: bash scripts/node/install_voice.sh)")
                provider = "edge"
        cmd = [sys.executable, str(ROOT / "scripts/enrich/generate_docent_audio.py"), "--node", node, "--limit", str(a.audio), "--provider", provider]
        if a.no_upload:
            cmd.append("--no-upload")
        if vault_path:
            cmd += ["--vault", str(vault_path)]
        subprocess.run(cmd, check=False)
    if not a.no_git:
        git_push(node, f"chore(node:{node}): 수집 {datetime.now().strftime('%Y-%m-%d %H:%M')} · 이미지 {st.get('processed', 0)}점")


if __name__ == "__main__":
    main()
