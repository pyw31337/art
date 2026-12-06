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

두 대 운영·이관 (config/nodes.json)
  - roles: 노드마다 맡는 작업 (발견·사진·R2 정리는 집 아이맥만 → 같은 일을 두 번 하지 않음)
  - ephemeral: 곧 정리할 기기. R2/GitHub 에 올라간 결과만 완료로 기록하고, 외장하드가 없으면 임시 폴더를 쓰고 지운다
  - 비활성(active: false) 노드는 실행해도 git pull 뒤 바로 멈춘다
  - 로컬 AI(애플 온디바이스 AI·Ollama)가 있으면 도슨트 구어체와 작가 프로필 요약을 다듬는다 (작가·작품 shard 로 나눠서)

  python3 scripts/node/letsart_node.py handoff                 회사 맥미니: 남은 기록을 모두 서버로 올리고 볼트 목록을 남긴다
  python3 scripts/node/letsart_node.py retire office-macmini   회사 맥미니 종료 → 집 아이맥이 전부 맡는다 (어느 기기에서든)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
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


def git_heal():
    """정전·강제 종료·재부팅으로 git 이 중간 상태에 멈춰 있으면 풀어 준다 (그대로 두면 이후 모든 pull/push 가 실패한다)."""
    for d in ("rebase-merge", "rebase-apply"):
        if (ROOT / ".git" / d).exists():
            git("rebase", "--abort", check=False)
            print(f"[git] 중단된 rebase({d}) 를 되돌렸습니다")
    lock = ROOT / ".git" / "index.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > 600:  # 10분 넘은 잠금 = 죽은 프로세스의 흔적
        lock.unlink(missing_ok=True)
        print("[git] 오래된 index.lock 을 지웠습니다")


def git_ahead() -> int:
    """원격에 아직 올라가지 않은 로컬 커밋 수 (원장이 서버에 반영되지 않은 정도)."""
    r = git("rev-list", "--count", "@{u}..HEAD", check=False)
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 0


def git_pull():
    git_heal()
    r = git("pull", "--rebase", "--autostash", check=False)
    print("[git] pull:", (r.stdout or r.stderr).strip().splitlines()[-1:] or "ok")
    if r.returncode != 0:
        git_heal()  # 충돌로 멈췄다면 되돌려 다음 실행이 깨끗하게 시작하도록


def git_push(node: str, message: str):
    """같은 저장소를 쓰는 예약 실행(이미지·구어체 / 음성 전용)이 동시에 git 을 만지지 않게 잠금을 잡고 진행한다."""
    import fcntl
    lock = open(Path.home() / ".letsart" / "git.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        _git_push(node, message)
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def _git_push(node: str, message: str):
    paths = [str(catalog.node_dir(node)), str(catalog.state_dir(node)), str(ROOT / "data/enrich/spoken" / f"{node}.jsonl"),
             str(ROOT / "data/enrich/profile_summaries" / f"{node}.jsonl"),
             str(ROOT / "data/enrich/desc_ko_ai" / f"{node}.jsonl")]  # 영문 해설 AI 번역(이 파일이 빠지면 빌드에 반영되지 않는다)  # 노드별 파일만 → 두 기기가 충돌하지 않음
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
    ahead = git_ahead()
    if ahead >= 3:
        # 원장이 서버에 반영되지 않는 기기가 R2 에만 계속 올리면 '주인 없는 파일'이 쌓이고 예산 계산도 어긋난다
        return None, f"푸시되지 않은 커밋 {ahead}개 — git 이 막혀 있어 원장이 서버에 반영되지 않으므로 R2 업로드를 멈춥니다"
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
                if (rec.get("at") or "") <= since:
                    continue
                keys = (("sha256", "bytes"), ("thumb_sha256", "thumb_bytes")) if rec.get("r2") else \
                       (("thumb_sha256", "thumb_bytes"),) if rec.get("thumb_r2") else ()
                for sk, bk in keys:
                    if rec.get(sk) and rec[sk] not in seen:
                        seen.add(rec[sk])
                        added += int(rec.get(bk) or 0)
    # 측정 뒤 재압축(standardize)으로 줄어든 용량은 다시 측정하지 않아도 여유로 친다
    saved = 0
    for node in catalog.all_nodes_on_disk():
        for rec in catalog.read_jsonl(catalog.node_dir(node) / "r2_standardize.jsonl"):
            if rec.get("replaced") and (rec.get("at") or "") > since:
                saved += int(rec.get("old_bytes") or 0) - int(rec.get("new_bytes") or 0)
    base -= saved
    _, month_ops = catalog.r2_bytes_by_ledgers()
    if month_ops >= int(cfg.get("class_a_monthly_limit", 800000)):
        return None, f"이번 달 업로드 횟수 상한 도달 ({month_ops})"
    left = int(cfg.get("storage_limit_bytes", 9_000_000_000)) - base - added
    if left <= 0:
        return None, f"R2 저장 상한 도달 (측정 {base/1e9:.2f}GB + 이후 {added/1e9:.2f}GB)"
    return left, f"R2 여유 {left/1e9:.2f}GB"


# ------------------------------------------------------------------ materialize
_HOST_LOCK = __import__("threading").Lock()
_HOST_LAST: dict[str, float] = {}
_HOST_GAP = {"upload.wikimedia.org": 1.2}  # 위키미디어는 봇 요청 한도가 낮다(429) — 한 번에 하나씩, 1.2초 간격


def _throttle(url: str):
    host = urllib.parse.urlparse(url).netloc
    gap = _HOST_GAP.get(host)
    if not gap:
        return
    with _HOST_LOCK:
        wait = _HOST_LAST.get(host, 0) + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _HOST_LAST[host] = time.time()


def fetch(url: str) -> bytes:
    import re as _re
    # 시카고 미술관(AIC) IIIF 는 공개 이미지 폭이 843px 까지 — 예전 기록의 1686px 주소는 403 이 난다
    m = _re.search(r"(artic\.edu/iiif/2/[^/]+/full/)(\d+),", url)
    if m and int(m.group(2)) > 843:
        url = url.replace(m.group(0), m.group(1) + "843,")
    headers = {"User-Agent": UA}
    if "artic.edu" in url:
        # AIC 는 User-Agent 에 주소(+https://…)가 든 요청을 403 으로 막는다 → 권장 헤더 AIC-User-Agent 로 출처를 밝힌다
        headers = {"User-Agent": "LetsArt-Node/2.0", "AIC-User-Agent": "LetsArt-Node (+https://github.com/pyw31337/art)"}
    req = urllib.request.Request(url, headers=headers)
    last = None
    for i in range(3):
        try:
            _throttle(url)
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:  # 요청이 너무 많다 — 서버가 알려 준 시간(없으면 30초×횟수)만큼 쉰다
                try:
                    wait = min(120, int(e.headers.get("Retry-After") or 30 * (i + 1)))
                except ValueError:
                    wait = 30 * (i + 1)
                time.sleep(wait)
            else:
                time.sleep(2 * (i + 1))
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


def materialize(node: str, vault: Vault | None, limit: int, upload: bool, ephemeral: bool = False) -> dict:
    cfg = budget_cfg()
    cat = catalog.load_catalog()
    done = catalog.load_media()
    queue, n_own, n_steal = plan_queue(node, cat, done)
    fail_path = catalog.state_dir(node) / "materialize_failed.json"
    failed = catalog.load_json(fail_path, {}) or {}
    cut = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
    failed = {k: v for k, v in failed.items() if v > cut}  # 6시간 지난 실패 기록은 지운다
    if failed:
        before = len(queue)
        queue = [w for w in queue if w not in failed]
        print(f"[materialize] 최근 6시간 안에 실패한 {before - len(queue)}점은 이번에 건너뜁니다(같은 실패를 반복하지 않게)")
    print(f"[materialize] 대기 {len(queue)}점 (내 담당 {n_own}, 다른 노드 밀린 작업 {n_steal}) → 이번 실행 최대 {limit}점")
    if not vault:
        print("[materialize] 외장하드 볼트를 찾지 못해 건너뜁니다 (LETSART_VAULT_ROOT 또는 ~/.letsart_vault_path 확인)")
        return {"processed": 0}

    r2 = R2() if upload else None
    allowance, why = r2_allowance(cfg) if (r2 and r2.available) else (None, r2.reason if r2 else "업로드 끔 (--no-upload)")
    print(f"[materialize] R2: {why}")
    max_up = int(cfg.get("max_uploads_per_run", 400))
    prefix = cfg.get("key_prefix", "att/v1/blobs/")
    cdn_sources = set(cfg.get("cdn_sources") or [])  # 원화는 미술관 CDN 으로 보여주는 기관 (R2 에는 썸네일만)

    def on_cdn(wid):
        return (cat[wid].get("museum_id") or wid.split("_")[0]) in cdn_sources

    ledger = catalog.node_dir(node) / "media.jsonl"
    vault_ledger = vault.root / "ledger" / node / "media.jsonl"
    stats = {"processed": 0, "uploaded": 0, "vault_only": 0, "failed": 0}
    rows = []

    # 같은 볼트에 이미 있는 원화(예전 v1 수집기·코덱스 하베스터가 받아 둔 RULE #74 WebP)는 다시 내려받지 않는다
    reuse = {}
    for lf in (vault.root / "ledger").glob("*/media.jsonl"):
        for r in catalog.read_jsonl(lf):
            k = r.get("id") or r.get("work_id")
            if k and r.get("sha256"):
                reuse.setdefault(k, r["sha256"])
    if reuse:
        print(f"[materialize] 볼트에 이미 있는 원화 {len(reuse):,}점은 내려받지 않고 재사용")

    def prepare(wid):
        from PIL import Image
        import io
        rec = cat[wid]
        raw = None
        legacy = rec.get("vault_blob_sha256") or reuse.get(wid)
        if legacy and vault.has(legacy):
            raw = vault.blob(legacy).read_bytes()  # 이미 볼트에 있는 원화 재사용 (다운로드 0)
        else:
            legacy = None
        if raw is None:
            raw = fetch(rec["remote_image_url"])
            ext = "webp" if media.is_webp(raw) else ("png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "jpg")
            orig_dst = vault.root / "originals" / "sources" / f"{wid}.{ext}"
            if not orig_dst.exists():
                orig_dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = orig_dst.with_suffix(f".{wid}.{ext}.part")
                tmp.write_bytes(raw)
                tmp.replace(orig_dst)
        edge = int(cfg.get("display_max_edge", 1920))
        q = int(cfg.get("display_quality", 70))
        disp, w, h = media.to_webp(raw, edge, q)
        if media.is_webp(raw):
            ow, oh = Image.open(io.BytesIO(raw)).size
            if max(ow, oh) <= edge and len(raw) <= len(disp):
                disp, w, h = raw, ow, oh
        thumb, _, _ = media.to_webp(disp, int(cfg.get("thumb_max_edge", 480)), int(cfg.get("thumb_quality", 70)))
        return wid, disp, thumb, w, h

    if ephemeral and not (allowance and allowance > 0):
        # 곧 지울 기기: R2 에 못 올리면 이 기기 외장하드에만 남게 되므로 처리하지 않는다 (집 아이맥이 맡는다)
        print("[materialize] 임시 노드인데 R2 에 올릴 여유가 없어 건너뜁니다 → 이 몫은 집 아이맥이 나중에 처리")
        return stats
    if ephemeral and cdn_sources:
        queue = [wid for wid in queue if not on_cdn(wid)]  # CDN 기관 작품은 원화 보관을 위해 집 아이맥이 맡는다
    if cdn_sources:
        n_cdn = sum(1 for wid in queue[:limit] if on_cdn(wid))
        print(f"[materialize] 미술관 CDN 기관({', '.join(sorted(cdn_sources))}) {n_cdn}점은 원화를 R2 에 올리지 않고 썸네일만 (원화는 외장하드)")
    batch = queue[:limit]
    with ThreadPoolExecutor(4) as ex:
        futures = {wid: ex.submit(prepare, wid) for wid in batch}
        for wid in batch:
            try:
                _, disp, thumb, w, h = futures[wid].result()
            except Exception as e:  # noqa: BLE001
                stats["failed"] += 1
                failed[wid] = catalog.now_iso()
                print(f"  ✗ {wid}: {e}", file=sys.stderr)
                continue
            sha, tsha = media.sha256(disp), media.sha256(thumb)
            vault.write(sha, disp)
            vault.write(tsha, thumb, "thumbs")
            uploaded, thumb_up, ops = False, False, 0
            cdn = on_cdn(wid)
            need = len(thumb) if cdn else len(disp) + len(thumb)
            if cdn and allowance is not None and allowance > need and stats["uploaded"] < max_up:
                try:
                    ops += int(r2.put(f"{prefix}{tsha}.webp", thumb, "image/webp"))
                    thumb_up = True
                    allowance -= need
                    stats["uploaded"] += 1
                    stats["thumb_only"] = stats.get("thumb_only", 0) + 1
                except Exception as e:  # noqa: BLE001
                    print(f"  ! R2 썸네일 업로드 실패 {wid}: {e}", file=sys.stderr)
            elif not cdn and allowance is not None and allowance > need and stats["uploaded"] < max_up:
                try:
                    ops += int(r2.put(f"{prefix}{sha}.webp", disp, "image/webp"))
                    ops += int(r2.put(f"{prefix}{tsha}.webp", thumb, "image/webp"))
                    uploaded = True
                    allowance -= need
                    stats["uploaded"] += 1
                except Exception as e:  # noqa: BLE001
                    print(f"  ! R2 업로드 실패 {wid}: {e}", file=sys.stderr)
            if not uploaded:
                if not thumb_up:
                    stats["vault_only"] += 1
                if ephemeral:
                    # 기록하지 않음 → 집 아이맥이 다시 처리 (서버에 없는 원화를 완료로 남기지 않는다.
                    # CDN 기관 작품도 원화를 개인 외장하드 볼트에 남기도록 집 아이맥에 맡긴다)
                    continue
            rows.append({"id": wid, "sha256": sha, "bytes": len(disp), "w": w, "h": h,
                         "thumb_sha256": tsha, "thumb_bytes": len(thumb), "r2": uploaded, "thumb_r2": thumb_up,
                         "cdn": cdn, "uploads": ops, "node": node, "at": catalog.now_iso()})
            stats["processed"] += 1
            if len(rows) >= 20:
                catalog.append_jsonl(ledger, rows)
                catalog.append_jsonl(vault_ledger, rows)
                rows = []
                print(f"  … {stats['processed']}/{len(batch)} (R2 {stats['uploaded']})")
    catalog.append_jsonl(ledger, rows)
    catalog.append_jsonl(vault_ledger, rows)
    catalog.save_json(fail_path, failed)

    # R2 여유가 없을 때 '외장하드에만' 기록된 미술관 CDN 기관 작품: 여유가 생기면 썸네일만 채워 올린다 (원화는 미술관 주소)
    if cdn_sources and not ephemeral and allowance is not None and allowance > 0:
        fill, done_now = [], catalog.load_media()
        for wid, rec in done_now.items():
            if rec.get("r2") or rec.get("thumb_r2") or wid not in cat or not on_cdn(wid):
                continue
            tsha = rec.get("thumb_sha256")
            if not tsha or not vault.has(tsha, "thumbs"):
                continue
            if stats["uploaded"] >= max_up or allowance <= int(rec.get("thumb_bytes") or 0):
                break
            try:
                ops = int(r2.put(f"{prefix}{tsha}.webp", vault.blob(tsha, "thumbs").read_bytes(), "image/webp"))
            except Exception as e:  # noqa: BLE001
                print(f"  ! R2 썸네일 채우기 실패 {wid}: {e}", file=sys.stderr)
                continue
            allowance -= int(rec.get("thumb_bytes") or 0)
            stats["uploaded"] += 1
            fill.append({**{k: rec.get(k) for k in ("id", "sha256", "bytes", "w", "h", "thumb_sha256", "thumb_bytes")},
                         "r2": False, "thumb_r2": True, "cdn": True, "uploads": ops, "backfill": True,
                         "node": node, "at": catalog.now_iso()})
        if fill:
            catalog.append_jsonl(ledger, fill)
            catalog.append_jsonl(vault_ledger, fill)
            stats["thumb_backfill"] = len(fill)
            print(f"[materialize] 예전에 외장하드에만 둔 미술관 작품 썸네일 {len(fill)}점을 R2 에 채웠습니다")
    print(f"[materialize] 완료 {stats}")
    return stats


# ------------------------------------------------------------------ commands
def cmd_status(node: str, vault_arg: str | None):
    cfg = catalog.nodes_config()
    me = (cfg.get("nodes") or {}).get(node)
    try:
        vault = find_vault(vault_arg)
    except Exception as e:  # noqa: BLE001
        vault = f"없음 ({str(e)[:80]})"
    cat = catalog.load_catalog()
    done = catalog.load_media()
    queue, n_own, n_steal = plan_queue(node, cat, done)
    r2 = R2()
    print(f"노드        : {node} ({(me or {}).get('label', '미등록 — config/nodes.json 에 추가하세요')})")
    print(f"담당 shard  : {(me or {}).get('shard')} / {cfg.get('shards')} · 활성 {(me or {}).get('active')} · 임시 노드 {bool((me or {}).get('ephemeral'))}")
    print(f"맡는 작업   : {', '.join(sorted(catalog.node_roles(node)))}")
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


# ------------------------------------------------------------------ 상태 보고 (두 기기 원격 점검)
def local_ai() -> str | None:
    """도슨트 구어체·프로필 요약에 쓸 로컬 AI: 애플 온디바이스 AI 도우미 → Ollama."""
    if (Path.home() / ".letsart" / "bin" / "docent_rewrite").exists() and sys.platform == "darwin":
        return "apple"
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2):
            return "ollama"
    except Exception:  # noqa: BLE001
        return None


def write_heartbeat(node: str, roles: set, ephemeral: bool, vault_path, st: dict, started: str):
    """실행마다 이 기기 상태를 data/state/<node>/heartbeat.json 에 남긴다 → git push 로 서버에 올라가
    어느 기기에서든 'letsart_node.py fleet' 로 두 대를 함께 점검할 수 있다. 비밀값은 넣지 않는다."""
    import platform
    import shutil as _sh
    r2 = R2()
    try:
        import chatterbox  # noqa: F401
        voice = "chatterbox"
    except ImportError:
        voice = None
    disk = None
    try:
        if vault_path:
            u = _sh.disk_usage(str(vault_path))
            disk = {"free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1)}
    except Exception:  # noqa: BLE001
        pass
    local = _sh.disk_usage(str(Path.home()))
    head = git("rev-parse", "--short", "HEAD", check=False).stdout.strip()
    rec = {"node": node, "host": platform.node(), "macos": platform.mac_ver()[0] or platform.platform(),
           "python": platform.python_version(), "code": head, "started": started, "finished": catalog.now_iso(),
           "roles": sorted(roles), "ephemeral": ephemeral,
           "vault": str(vault_path) if vault_path else None, "vault_disk": disk,
           "local_free_gb": round(local.free / 1e9, 1), "r2": bool(r2.available), "voice_engine": voice, "local_ai": local_ai(),
           "materialize": st}
    try:  # 허브(렛츠허브) 관제용: R2 여유·푸시 지연·누적 건수 (비밀값 없음)
        cfg = budget_cfg()
        room, why = r2_allowance(cfg)
        usage = catalog.load_json(USAGE, {}) or {}
        ledger_n = lambda name: sum(1 for _ in catalog.read_jsonl(catalog.node_dir(node) / name))  # noqa: E731
        desc_n = sum(1 for _ in catalog.read_jsonl(ROOT / "data/enrich/desc_ko_ai" / f"{node}.jsonl"))
        rec["ops"] = {"r2_limit_bytes": int(cfg.get("storage_limit_bytes") or 0),
                      "r2_measured_bytes": int(usage.get("bytes") or 0), "r2_measured_at": usage.get("measured_at"),
                      "r2_room_bytes": room, "r2_note": why[:160], "git_ahead": git_ahead(),
                      "ledger": {"media": ledger_n("media.jsonl"), "audio": ledger_n("audio.jsonl"), "desc_ko_ai": desc_n}}
    except Exception as e:  # noqa: BLE001  (관제 정보 때문에 실행이 실패하면 안 된다)
        rec["ops"] = {"error": str(e)[:120]}
    catalog.save_json(catalog.state_dir(node) / "heartbeat.json", rec)


def cmd_fleet():
    """두 기기(및 서버) 상태를 한눈에: 마지막 실행 시각·역할·외장하드·R2·음성 엔진·이번 실행 처리량."""
    git_pull()
    cfg = catalog.nodes_config()
    now = datetime.now(timezone.utc)
    for n, info in (cfg.get("nodes") or {}).items():
        hb = catalog.load_json(catalog.state_dir(n) / "heartbeat.json", {}) or {}
        age = ""
        if hb.get("finished"):
            h = (now - datetime.fromisoformat(hb["finished"].replace("Z", "+00:00"))).total_seconds() / 3600
            age = f"{h:.1f}시간 전" + (" ⚠ 6시간 넘게 보고 없음" if h > 6 and info.get("active") else "")
        print(f"■ {n} — {info.get('label', '')} · {'활성' if info.get('active') else '종료'} · shard {info.get('shard')}/{cfg.get('shards')}")
        if not hb:
            print("   보고 없음 (이 기기에 새 수집기가 아직 설치·실행되지 않음)")
            continue
        m = hb.get("materialize") or {}
        print(f"   마지막 실행 {hb.get('finished', '')[:16]} ({age}) · 코드 {hb.get('code')} · {hb.get('host')} macOS {hb.get('macos')}")
        print(f"   외장하드 {hb.get('vault') or '없음'} {hb.get('vault_disk') or ''} · 내장 여유 {hb.get('local_free_gb')}GB · R2 {'O' if hb.get('r2') else 'X'} · 음성 {hb.get('voice_engine') or '없음'} · 로컬 AI {hb.get('local_ai') or '없음'}")
        print(f"   이번 실행: 이미지 {m.get('processed', 0)} (R2 {m.get('uploaded', 0)}, 실패 {m.get('failed', 0)}) · 역할 {', '.join(hb.get('roles', []))}")


# ------------------------------------------------------------------ 이관
def vault_summary(root: Path) -> dict:
    out = {}
    for kind in ("blobs", "thumbs", "audio", "originals", "metadata", "ledger", "checkpoints", "logs"):
        d = root / kind
        if d.exists():
            n = b = 0
            for f in d.rglob("*"):
                if f.is_file():
                    n += 1
                    b += f.stat().st_size
            out[kind] = {"files": n, "bytes": b}
    return out


def cmd_handoff(node: str, vault_arg: str | None):
    """회사 맥미니에서 이관 전에: 원장을 모두 서버(GitHub)로 올리고, 외장하드 볼트 목록을 기록한다."""
    git_pull()
    st = git("status", "--porcelain", check=False).stdout.splitlines()
    others = [l for l in st if f"/{node}/" not in l and f"{node}.jsonl" not in l]
    try:
        vp = find_vault(vault_arg)
    except Exception as e:  # noqa: BLE001
        vp = None
        print("[handoff] 외장하드:", e)
    summary = vault_summary(vp) if vp else {}
    rec = {"node": node, "at": catalog.now_iso(), "vault": str(vp) if vp else None, "vault_summary": summary,
           "uncommitted_outside_node": others[:50]}
    catalog.save_json(catalog.state_dir(node) / "handoff.json", rec)
    if vp:
        (vp / "manifests").mkdir(parents=True, exist_ok=True)
        (vp / "manifests" / f"handoff-{node}-{datetime.now().strftime('%Y%m%d-%H%M')}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    git_push(node, f"chore(node:{node}): 이관 전 인계 기록")
    unpushed = git("log", "--oneline", "@{u}..HEAD", check=False).stdout.strip()
    print("\n[handoff] 외장하드 볼트:", vp or "없음")
    for k, v in summary.items():
        print(f"  {k:12s} {v['files']:>8,}개 {v['bytes']/1e9:8.2f} GB")
    print("[handoff] GitHub 에 아직 안 올라간 커밋:", unpushed or "없음 ✓")
    if others:
        print("[handoff] ⚠ 노드 폴더 밖에서 바뀐 파일 (직접 확인 필요):")
        for l in others[:30]:
            print("   ", l)
    print("[handoff] 다음: 외장하드 전체를 개인 외장하드로 복사한 뒤 verify_copy.py 로 확인하세요 (docs/MIGRATION_2026-11-30.md)")


def cmd_retire(target: str):
    """target 노드를 끈다: active=false, 남은 활성 노드끼리 shard 를 다시 나눈다. 커밋·푸시까지."""
    git_pull()
    path = catalog.CONFIG / "nodes.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    nodes = cfg.get("nodes") or {}
    if target not in nodes:
        raise SystemExit(f"{target} 노드가 config/nodes.json 에 없습니다")
    nodes[target]["active"] = False
    nodes[target]["shard"] = None
    nodes[target]["label"] = nodes[target].get("label", target).split(" — ")[0] + f" — 종료 ({datetime.now().strftime('%Y-%m-%d')})"
    keep = [n for n, v in nodes.items() if v.get("active") and v.get("shard") is not None]
    for i, n in enumerate(sorted(keep, key=lambda n: nodes[n]["shard"])):
        nodes[n]["shard"] = i
    cfg["shards"] = max(1, len(keep))
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    git("add", "--", str(path))
    git("commit", "-m", f"chore(nodes): {target} 종료 — {', '.join(keep)} 가 전부 맡음")
    for attempt in range(4):
        if git("push", check=False).returncode == 0:
            print(f"✓ {target} 종료. 이제 {', '.join(keep)} 가 전부 맡습니다. {target} 은 다음 실행에서 스스로 멈춥니다.")
            print("  그 기기에서 예약 실행까지 지우려면: bash scripts/node/uninstall_launchd.sh")
            return
        git("pull", "--rebase", "--autostash", check=False)
        time.sleep(2 ** attempt)
    raise SystemExit("push 실패 — 네트워크를 확인하고 다시 실행하세요")


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)  # launchd 로그에 진행 상황이 바로 보이게
        except Exception:  # noqa: BLE001
            pass
    os.environ.setdefault("PYTHONUNBUFFERED", "1")  # 하위 단계(음성·요약)도 로그에 바로 찍히게
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["status", "run", "materialize", "measure-r2", "handoff", "retire", "fleet"])
    ap.add_argument("target", nargs="?", help="retire 할 노드 이름")
    ap.add_argument("--node")
    ap.add_argument("--vault", help="외장하드 볼트 경로 (기본: 자동 탐색)")
    ap.add_argument("--discover", type=int, default=100, help="소스별 신규 발견 상한 (0 이면 건너뜀)")
    ap.add_argument("--limit", type=int, default=300, help="이번 실행에서 이미지 처리할 최대 작품 수")
    ap.add_argument("--audio", type=int, default=40, help="이번 실행에서 음성 도슨트를 만들 최대 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--summarize", type=int, default=8, help="로컬 AI 로 프로필을 다듬을 작가 수 (0 이면 건너뜀)")
    ap.add_argument("--translate-desc", type=int, default=40, help="[gemma3:12b(Ollama) 번역, 도슨트에 'AI 번역' 안내가 붙음] 미술관 영문 해설을 로컬 LLM 으로 한국어로 옮길 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--naturalize", type=int, default=30, help="로컬 LLM 으로 구어체로 다듬을 작품 수 (0 이면 건너뜀)")
    ap.add_argument("--audio-minutes", type=float, default=60, help="음성 생성에 쓰는 최대 시간(분)")
    ap.add_argument("--standardize", type=int, default=1500, help="R2 원화를 외장하드에 백업 후 저용량 WebP(1920px/q70)로 재압축할 수 (0 이면 건너뜀)")
    ap.add_argument("--photos", type=int, default=30, help="풍경 사진 테마·소스별 신규 수집 상한 (0 이면 건너뜀)")
    ap.add_argument("--no-upload", action="store_true", help="R2 업로드 없이 외장하드에만 저장")
    ap.add_argument("--no-git", action="store_true", help="git pull/push 생략")
    ap.add_argument("--only", choices=["audio"], help="이 단계만 실행 (audio: 음성 도슨트만 — 이미지·구어체 단계에 시간을 빼앗기지 않고 따로 계속 돌린다)")
    a = ap.parse_args()
    node = catalog.current_node(a.node)

    if a.command == "fleet":
        return cmd_fleet()
    if a.command == "retire":
        return cmd_retire(a.target or node)
    if a.command == "handoff":
        return cmd_handoff(node, a.vault)
    if a.command == "status":
        return cmd_status(node, a.vault)
    if a.command == "measure-r2":
        cmd_measure(node)
        if not a.no_git:
            git_push(node, f"chore(node:{node}): R2 사용량 측정")
        return
    # run / materialize
    if a.command == "run" and not a.no_git:
        before = git("rev-parse", "HEAD", check=False).stdout.strip()
        git_pull()  # 설정(nodes.json)도 최신으로 — 종료된 노드는 여기서 멈춘다
        after = git("rev-parse", "HEAD", check=False).stdout.strip()
        if before and after and before != after and not os.environ.get("LETSART_REEXEC"):
            # 방금 받은 새 코드로 이번 실행을 다시 시작한다 (예전 코드로 한 번 더 도는 일 없게)
            print("[node] 새 코드를 받았습니다 → 새 코드로 다시 시작")
            os.environ["LETSART_REEXEC"] = "1"
            sys.stdout.flush(); sys.stderr.flush()
            os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]])
    me = catalog.node_info(node)
    if me and not me.get("active", True):
        print(f"[node] {node} 는 종료된 노드입니다 (config/nodes.json). 아무 작업도 하지 않습니다. 예약 실행 해제: bash scripts/node/uninstall_launchd.sh")
        return
    roles = catalog.node_roles(node)
    ephemeral = bool(me.get("ephemeral"))
    scratch = None
    try:
        vault_path = find_vault(a.vault)
    except Exception as e:  # noqa: BLE001  (회사 맥미니: 외장하드가 없으면 vault.py 가 막는다)
        vault_path = None
        print("[node] 외장하드:", e)
    if vault_path and a.command == "run":
        drain_staging(Path(vault_path))
    if not vault_path and ephemeral:
        # 외장하드를 비운 뒤에도 R2 업로드용 작업 공간만 잠깐 쓰고 지운다 (서버에 올라간 것만 기록)
        scratch = Path.home() / ".letsart" / "scratch_vault"
        scratch.mkdir(parents=True, exist_ok=True)
        vault_path = scratch
        print(f"[node] 임시 작업 폴더 사용: {scratch} (실행이 끝나면 지움)")
    vault = Vault(vault_path) if vault_path else None
    try:
        if a.command == "materialize":
            materialize(node, vault, a.limit, not a.no_upload, ephemeral)
            return
        run_steps(a, node, roles, ephemeral, vault, vault_path)
    finally:
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)


def drain_staging(vault_root: Path):
    """외장하드 볼트가 연결돼 있는데 아이맥 로컬 스테이징(~/LETS_DATA_STAGING)에 남은 자료가 있으면
    볼트로 합치고(해시 확인), 다시 미리보기로 '더 옮길 것 없음'이 확인될 때만 로컬 스테이징을 지운다."""
    staging = Path.home() / "LETS_DATA_STAGING" / "services" / "art"
    if not staging.exists() or staging.resolve() == vault_root.resolve():
        return
    if not any(f.is_file() for f in staging.rglob("*")):
        shutil.rmtree(staging, ignore_errors=True)
        return
    import importlib.util
    spec = importlib.util.spec_from_file_location("merge_vault", ROOT / "scripts/vault/merge_vault.py")
    mv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mv)

    def once(dry: bool) -> dict:
        rep = {"copied": 0, "skipped": 0, "bytes": 0, "metadata": 0, "ledger_lines": 0, "errors": []}
        mv.merge_hashed(staging, vault_root, dry, rep)
        mv.merge_metadata(staging, vault_root, dry, rep)
        mv.merge_ledgers(staging, vault_root, dry, rep)
        mv.merge_plain(staging, vault_root, dry, rep)
        return rep

    print(f"[staging] 로컬 스테이징 → 외장하드 볼트로 합칩니다: {staging}")
    rep = once(False)
    print(f"[staging] 복사 {rep['copied']:,}개 ({rep['bytes']/1e9:.2f} GB) · 이미 있음 {rep['skipped']:,} · "
          f"원장 {rep['ledger_lines']:,}줄 · 오류 {len(rep['errors'])}")
    if rep["errors"]:
        print("[staging] 오류가 있어 로컬 스테이징을 지우지 않습니다:", rep["errors"][:5])
        return
    chk = once(True)
    if chk["copied"] or chk["ledger_lines"] or chk["errors"]:
        print(f"[staging] 다시 확인했더니 옮길 것이 남아 있어 지우지 않습니다: {chk['copied']}개 · 원장 {chk['ledger_lines']}줄")
        return
    shutil.rmtree(staging)
    for parent in (staging.parent, staging.parent.parent):
        try:
            parent.rmdir()  # 비어 있을 때만
        except OSError:
            break
    print("[staging] ✓ 모두 외장하드에 있음 확인 — 아이맥 로컬 스테이징을 지웠습니다")


def run_steps(a, node, roles, ephemeral, vault, vault_path):
    st = {}
    started = catalog.now_iso()
    if a.only == "audio":
        a.discover = a.photos = a.standardize = a.summarize = a.naturalize = a.translate_desc = 0
        a.limit = 0
    if a.discover > 0 and "discover" in roles:
        subprocess.run([sys.executable, str(ROOT / "scripts/collect/open_access_collector.py"),
                        "--node", node, "--per-source", str(a.discover)], check=False)
    if a.photos > 0 and "photos" in roles:
        subprocess.run([sys.executable, str(ROOT / "scripts/collect/photo_collector.py"), "--node", node, "--per-theme", str(a.photos)], check=False)
    if a.standardize > 0 and not a.no_upload and "standardize" in roles and not ephemeral:
        # R2 원본 백업은 계속 남을 외장하드(집)에만 — 곧 지울 기기에서는 하지 않는다
        # 업로드 전에 먼저 줄여 두면 이번 실행에서 바로 새 작품을 올릴 여유가 생긴다
        from standardize_r2 import standardize  # scripts/node/standardize_r2.py
        standardize(node, vault, R2(), a.standardize)
    if "materialize" in roles and not a.only:
        st = materialize(node, vault, a.limit, not a.no_upload, ephemeral)
    if a.summarize > 0 and "naturalize" in roles:
        # 작가 프로필의 짧은 요약·챕터 핵심·연표 제목을 로컬 AI 로 다듬는다 (원문은 그대로, 작가 shard 로 두 기기가 나눠서)
        subprocess.run([sys.executable, str(ROOT / "scripts/enrich/summarize_profiles.py"), "--node", node, "--artists", str(a.summarize)], check=False)
    if a.translate_desc > 0 and "naturalize" in roles:  # 한국어 해설이 없는 작품의 영문 해설을 한국어로 (원문 해시로 검증·AI 번역 표기)
        subprocess.run([sys.executable, str(ROOT / "scripts/enrich/translate_desc_en.py"), "--node", node, "--limit", str(a.translate_desc)], check=False)
    if a.naturalize > 0 and "naturalize" in roles:  # 음성 합성 전에 구어체로 다듬어 두면 이번 실행에서 바로 자연스러운 음성이 만들어진다
        subprocess.run([sys.executable, str(ROOT / "scripts/enrich/naturalize_docent.py"), "--node", node, "--limit", str(a.naturalize)], check=False)
    voice_job = (Path.home() / "Library/LaunchAgents/com.letsart.voice.plist").exists()
    if voice_job and not a.only and a.audio > 0 and "audio" in roles:
        print("[audio] 음성 전용 예약 작업(com.letsart.voice)이 따로 돌고 있어 이 실행에서는 건너뜁니다")
    if a.audio > 0 and "audio" in roles and (a.only == "audio" or not voice_job):
        vcfg = catalog.load_json(catalog.CONFIG / "voice.json", {}) or {}
        provider = vcfg.get("node_provider") or vcfg.get("provider") or "edge"
        if provider == "chatterbox":
            try:
                import chatterbox  # noqa: F401  (설치돼 있을 때만)
            except ImportError:
                # 목소리가 섞이지 않게: Chatterbox 가 없는 기기는 음성을 만들지 않는다 (설치: bash scripts/node/install_voice.sh)
                print("[audio] Chatterbox 미설치 → 이 기기에서는 음성 생성을 건너뜁니다 (목소리 통일)")
                provider = None
        if provider:
            cmd = [sys.executable, str(ROOT / "scripts/enrich/generate_docent_audio.py"), "--node", node, "--limit", str(a.audio), "--provider", provider,
                   "--max-minutes", str(a.audio_minutes)]  # 음성이 몇 시간씩 붙잡아 다음 예약 실행이 밀리지 않게
            if a.no_upload:
                cmd.append("--no-upload")
            if ephemeral:
                cmd.append("--require-upload")
            if vault_path:
                cmd += ["--vault", str(vault_path)]
            subprocess.run(cmd, check=False)
    write_heartbeat(node, roles, ephemeral, vault_path, st, started)
    if not a.no_git:
        git_push(node, f"chore(node:{node}): 수집 {datetime.now().strftime('%Y-%m-%d %H:%M')} · 이미지 {st.get('processed', 0)}점")


if __name__ == "__main__":
    main()
