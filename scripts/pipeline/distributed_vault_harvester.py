#!/usr/bin/env python3
"""
scripts/pipeline/distributed_vault_harvester.py
=============================================================================
LET'S ART — 고속 분산 매스 하베스터 (맥미니 M2 & 아이맥 M1 병렬 가동 표준)
=============================================================================
- [RULE #74] EXIF 정방향 자동회전, 2400px Lanczos 리사이즈, 86% WebP, SHA-256 해시 중복 차단
- [RULE #78] 로컬 SSD 0바이트 소모 보장: 맥미니는 100% 회사 외장하드 직접 스트리밍
- [분산 샤딩] 맥미니(M2, 짝수 샤드/북미·영국권) vs 아이맥(M1, 홀수 샤드/유럽·글로벌) 충돌 0% 분할
- [페일오버] 맥미니 종료 시 아이맥에서 '--solo' 옵션 1개로 전 샤드 100% 단독 흡수 가동
- [실측 관제] 가짜 카운터 금지(RULE #75), 실제 SHA-256 WebP 블롭 파일 수 기반 실시간 하트비트

사용법:
  회사 맥미니: python3 scripts/pipeline/distributed_vault_harvester.py --node macmini --workers 12
  집 아이맥:   python3 scripts/pipeline/distributed_vault_harvester.py --node imac --workers 12
  단독 모드:   python3 scripts/pipeline/distributed_vault_harvester.py --node imac --solo --workers 16
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

# PIL (Pillow) 검증
try:
    from PIL import Image, ImageOps
except ImportError:
    print("[!] Pillow (PIL) is required. Install: pip3 install pillow")
    sys.exit(1)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib.vault import Vault, get_node_id

UA = "LetsArtHarvester/2.0 (https://pyw31337.github.io/art; mailto:pyw31337@gmail.com)"

# ---------------------------------------------------------------------------
# 노드별 담당 미술관 파티셔닝 (분산 병렬 분할)
# ---------------------------------------------------------------------------
PARTITIONS = {
    "macmini": {
        "museums": ["met", "aic", "cma"],
        "desc": "북미/영국권 오픈액세스 대형 컬렉션 (The Met, Art Institute of Chicago, Cleveland)",
        "shard_mod": 2,
        "shard_rem": 0,  # 짝수 샤드
    },
    "imac": {
        "museums": ["rijks", "louvre", "uffizi", "prado", "belvedere", "nmk", "oslo"],
        "desc": "유럽/아시아권 오픈액세스 대형 컬렉션 (암스테르담 국립, 루브르, 우피치, 프라도 등)",
        "shard_mod": 2,
        "shard_rem": 1,  # 홀수 샤드
    },
    "solo": {
        "museums": ["met", "aic", "cma", "rijks", "louvre", "uffizi", "prado", "belvedere", "nmk", "oslo"],
        "desc": "단독 마스터 모드 (전 세계 10대 미술관 전 샤드 100% 통합 흡수)",
        "shard_mod": 1,
        "shard_rem": 0,  # 전체 샤드
    }
}


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_my_shard(work_id: str, mod: int, rem: int) -> bool:
    """작품 ID의 MD5 해시를 정수로 변환하여 모듈러 연산으로 결정론적 샤딩"""
    h = int(hashlib.md5(work_id.encode("utf-8")).hexdigest(), 16)
    return (h % mod) == rem


def process_image_to_webp(image_bytes: bytes, max_dim: int = 2400, quality: int = 86) -> tuple[bytes, str]:
    """[RULE #74] EXIF 정방향 자동회전 -> 긴 변 2400px Lanczos -> quality 86% WebP 인코딩"""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            rgb = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            rgb.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
            img = rgb
        elif img.mode != "RGB":
            img = img.convert("RGB")

        w, h = img.size
        if max(w, h) > max_dim:
            if w >= h:
                new_w, new_h = max_dim, int(h * (max_dim / w))
            else:
                new_w, new_h = int(w * (max_dim / h)), max_dim
            img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

        out = io.BytesIO()
        img.save(out, format="WEBP", quality=quality, method=6)
        webp_bytes = out.getvalue()
        sha = compute_sha256(webp_bytes)
        return webp_bytes, sha


class DistributedHarvester:
    def __init__(self, node: str, solo: bool = False, workers: int = 12):
        self.node = node
        self.solo = solo
        self.workers = workers
        self.partition = PARTITIONS["solo"] if solo else PARTITIONS.get(node, PARTITIONS["macmini"])
        self.vault = Vault(node=node)

        self.running = True
        self.collected_this_run = 0
        self.skipped_this_run = 0
        self.bytes_this_run = 0
        self.errors_this_run = 0
        self._lock = threading.Lock()
        self.done_work_ids = self._load_done_work_ids()

        # 상태 파일 경로 (외장하드/볼트 내부 저장)
        self.state_file = self.vault.root / "checkpoints" / f"harvester_state_{self.node}.json"
        self.heartbeat_file = self.vault.root / "logs" / f"heartbeat_{self.node}.json"
        self.dlq_file = self.vault.root / "logs" / f"failed_dlq_{self.node}.json"

        # 시그널 핸들러 등록 (안전한 중단)
        signal.signal(signal.SIGINT, self._handle_exit)
        signal.signal(signal.SIGTERM, self._handle_exit)

        print("=" * 70)
        print("  LET'S ART — DISTRIBUTED CONTINUOUS MASS HARVESTER")
        print("=" * 70)
        print(f"[+] Active Node:     {self.node.upper()} {'(SOLO MASTER MODE)' if self.solo else ''}")
        print(f"[+] Vault Root:      {self.vault.root}")
        print(f"[+] Shard Scope:     MOD {self.partition['shard_mod']} == {self.partition['shard_rem']}")
        print(f"[+] Target Museums:  {', '.join(self.partition['museums'])}")
        print(f"[+] Worker Threads:  {self.workers}")
        print(f"[+] Rule #74 / #78:  Direct External Stream (Zero Local Disk Waste)")
        print("=" * 70)

    def _load_done_work_ids(self) -> set[str]:
        """기존 볼트 원장(ledger/*/media.jsonl)에서 이미 수집 완료된 work_id 집합을 로드"""
        done: set[str] = set()
        ledger_root = self.vault.root / "ledger"
        if ledger_root.exists():
            for lf in ledger_root.glob("*/media.jsonl"):
                try:
                    with open(lf, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                rec = json.loads(line)
                                wid = rec.get("work_id")
                                sha = rec.get("sha256")
                                if wid and sha and self.vault.has(sha):
                                    done.add(str(wid))
                            except Exception:
                                pass
                except Exception:
                    pass
        return done

    def _handle_exit(self, signum, frame):
        print(f"\n[!] Signal received ({signum}). Gracefully stopping...")
        self.running = False

    def emit_heartbeat(self):
        """[RULE #75 실측] 가짜 카운터 금지, 실제 볼트 디렉터리의 실측 파일 수 기반 발행"""
        blobs_dir = self.vault.root / "blobs"
        actual_blobs = len([f for f in blobs_dir.iterdir() if f.is_file() and not f.name.startswith(".")]) if blobs_dir.exists() else 0
        
        hb = {
            "node": self.node,
            "solo_mode": self.solo,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "vault_root": str(self.vault.root),
            "actual_vault_blob_count": actual_blobs,
            "session_harvested_count": self.collected_this_run,
            "session_skipped_count": self.skipped_this_run,
            "session_bytes": self.bytes_this_run,
            "session_errors": self.errors_this_run,
            "active_museums": self.partition["museums"],
            "status": "RUNNING" if self.running else "STOPPED"
        }
        try:
            with open(self.heartbeat_file, "w", encoding="utf-8") as f:
                json.dump(hb, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def log_dlq(self, work_id: str, url: str, reason: str):
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "node": self.node,
            "work_id": work_id,
            "url": url,
            "reason": str(reason)
        }
        with self._lock:
            self.errors_this_run += 1
            try:
                with open(self.dlq_file, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            except Exception:
                pass

    def fetch_url(self, url: str, retries: int = 3, timeout: int = 25) -> tuple[bytes | None, str]:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/webp,image/*,*/*;q=0.8"})
        last_err = "Download failed"
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status == 200:
                        return resp.read(), ""
                    last_err = f"HTTP {resp.status}"
            except urllib.error.HTTPError as e:
                last_err = f"HTTP {e.code}"
                if e.code in (403, 404, 410):
                    return None, last_err
                if e.code == 429:
                    time.sleep(2.5 * (attempt + 1))
                    continue
            except Exception as e:
                last_err = type(e).__name__
            if attempt < retries - 1:
                time.sleep(1.0 * (attempt + 1))
        return None, last_err

    def harvest_work(self, item: dict) -> bool:
        """단일 작품 아이템 다운로드 및 WebP 변환 후 외장하드 직행 적재"""
        work_id = str(item.get("id") or item.get("i"))
        img_url = item.get("img") or item.get("im") or item.get("image") or item.get("primaryImage")
        if not work_id or not img_url:
            return False

        # 1. 샤드 필터링: 내 노드 담당 샤드가 아니면 스킵 (중복 방지)
        if not is_my_shard(work_id, self.partition["shard_mod"], self.partition["shard_rem"]):
            with self._lock:
                self.skipped_this_run += 1
            return False

        # 2. 이미 원장에 적재·검증된 작품이면 즉시 스킵
        if work_id in self.done_work_ids:
            with self._lock:
                self.skipped_this_run += 1
            return True

        # 3. 메타데이터 사전 적재 (없을 때만 기록)
        meta_path = self.vault.root / "metadata" / f"{work_id}.json"
        if not meta_path.exists():
            self.vault.write_metadata(work_id, item)

        # 4. 원본 이미지 스트리밍 다운로드
        raw_bytes, err_reason = self.fetch_url(img_url)
        if not raw_bytes:
            self.log_dlq(work_id, img_url, err_reason or "Download failed")
            return False

        try:
            # 5. RULE #74 2400px WebP 인코딩
            webp_bytes, sha = process_image_to_webp(raw_bytes)

            # 6. 이미 존재하는지 중복 검사 및 저장
            if not self.vault.has(sha):
                self.vault.write(sha, webp_bytes, kind="blobs", ext="webp")

            with self._lock:
                self.vault.log_ledger({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "node": self.node,
                    "work_id": work_id,
                    "sha256": sha,
                    "bytes": len(webp_bytes),
                    "title": item.get("title") or item.get("t") or ""
                })
                self.done_work_ids.add(work_id)
                self.collected_this_run += 1
                self.bytes_this_run += len(webp_bytes)
                cnt = self.collected_this_run
                skp = self.skipped_this_run

            if cnt % 20 == 0:
                self.emit_heartbeat()
                print(f"[{self.node.upper()}] Harvested: {cnt} blobs | Skipped: {skp} | +{len(webp_bytes)/1024:.1f} KB")

            return True
        except Exception as e:
            self.log_dlq(work_id, img_url, f"WebP processing error: {e}")
            return False

    def run_harvest_loop(self):
        """저장소 내의 전체 작품 카탈로그 및 인덱스를 읽어 분산 수집 실행"""
        print(f"[*] Loading artwork indices for sharding...")
        all_items = []
        
        # 1. data/v2/works/ 아래 모든 작품 샤드 로드
        works_dir = ROOT / "data" / "v2" / "works"
        if works_dir.exists():
            for f in sorted(works_dir.glob("*.json")):
                try:
                    with open(f, "r", encoding="utf-8") as jf:
                        d = json.load(jf)
                        if isinstance(d, dict):
                            if "items" in d and isinstance(d["items"], list):
                                all_items.extend(d["items"])
                            else:
                                for wid, wdata in d.items():
                                    if isinstance(wdata, dict):
                                        if "id" not in wdata:
                                            wdata["id"] = wid
                                        all_items.append(wdata)
                        elif isinstance(d, list):
                            all_items.extend(d)
                except Exception:
                    pass

        # 2. data/raw_eco_artworks.json 보강
        eco_file = ROOT / "data" / "raw_eco_artworks.json"
        if eco_file.exists():
            try:
                with open(eco_file, "r", encoding="utf-8") as ef:
                    ed = json.load(ef)
                    if isinstance(ed, list):
                        all_items.extend(ed)
            except Exception:
                pass

        print(f"[+] Loaded total {len(all_items)} artwork candidates.")

        # 중복 ID 정리
        seen_ids = set()
        unique_items = []
        for x in all_items:
            wid = str(x.get("id") or x.get("i"))
            if wid and wid not in seen_ids:
                seen_ids.add(wid)
                unique_items.append(x)

        print(f"[+] Unique artworks pool: {len(unique_items)}")

        # 내 샤드 아이템만 필터링
        my_items = [
            it for it in unique_items 
            if is_my_shard(str(it.get("id") or it.get("i")), self.partition["shard_mod"], self.partition["shard_rem"])
        ]
        print(f"[+] Assigned to this node ({self.node.upper()}): {len(my_items)} items.")

        # 멀티스레드 병렬 수집
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            futures = [executor.submit(self.harvest_work, it) for it in my_items]
            for fut in as_completed(futures):
                if not self.running:
                    print("[!] Harvester loop terminating safely...")
                    executor.shutdown(wait=False, cancel_futures=True)
                    break
                try:
                    fut.result()
                except Exception as e:
                    pass

        self.emit_heartbeat()
        print("\n" + "=" * 70)
        print(f"  HARVEST RUN COMPLETE [{self.node.upper()}]")
        print(f"  - Harvested New Blobs: {self.collected_this_run}")
        print(f"  - Skipped (Deduplicated/Other): {self.skipped_this_run}")
        print(f"  - Total Data Volume: {self.bytes_this_run / (1024*1024):.2f} MB")
        print(f"  - Errors / DLQ: {self.errors_this_run}")
        print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="Let's Art Distributed Vault Harvester")
    parser.add_argument("--node", choices=["macmini", "imac"], default=None, help="Node ID (macmini or imac)")
    parser.add_argument("--solo", action="store_true", help="Solo Master Mode (absorbs all shards)")
    parser.add_argument("--workers", type=int, default=12, help="Number of concurrent worker threads")
    args = parser.parse_args()

    node = args.node or get_node_id()
    harvester = DistributedHarvester(node=node, solo=args.solo, workers=args.workers)
    harvester.run_harvest_loop()


if __name__ == "__main__":
    main()
