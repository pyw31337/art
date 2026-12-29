"""볼트 정밀 검사 — 하루 한 번, 디스크 내부 색인까지 확인해 결과를 data/state/<노드>/vault_health.json 에 남긴다.

2026-12 집 아이맥: 볼트 색인이 12/14 부터 조금씩 깨졌는데 일주일 동안 '한 점 저장 실패'로만 기록되다가
12/21 에 통째로 고칠 수 없게 됐다. 폴더가 읽히는지만 보아서는 초기에 알 수 없어, macOS 의 fsck_apfs 로 직접 본다.
검사는 읽기 전용(-n)이고 볼트를 쓰는 중에도 할 수 있다(-l). 알림은 vault_watch.yml 이 이 파일을 보고 보낸다.
"""
from __future__ import annotations

import hashlib
import os
import platform
import plistlib
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

COUNTED = ("blobs", "thumbs", "audio", "originals")
MAX_AGE_H = 20
DROP_RATIO, DROP_MIN = 0.02, 200   # 지난 검사보다 이만큼 줄면 파일이 사라진 것으로 본다
# originals 는 sources/·uhd/ 하위에 파일로 쌓인다. os.scandir 로는 하위 폴더 두 개만 세어
# 2026-12-29 에 원본 35GB(21,567개)가 지워진 것을 원본 수로는 알아채지 못했다 — 이 폴더만 하위 파일까지 센다.
NESTED = {"originals"}


def _count(root: Path, kind: str) -> int:
    if kind not in NESTED:
        return sum(1 for _ in os.scandir(root / kind))
    return sum(len(files) for _, _, files in os.walk(root / kind))


def _device(root: Path) -> tuple[str | None, str | None]:
    r = subprocess.run(["/usr/sbin/diskutil", "info", "-plist", _mount(root)], capture_output=True, timeout=60)
    d = plistlib.loads(r.stdout) if r.returncode == 0 else {}
    if d.get("FilesystemType") != "apfs":
        return None, None
    return d.get("DeviceNode"), d.get("VolumeUUID")


def _mount(root: Path) -> str:
    p = root.resolve()
    while not os.path.ismount(p):
        p = p.parent
    return str(p)


def _fsck(dev: str) -> tuple[str, str]:
    """('ok'|'bad'|'skip', 설명)"""
    try:
        r = subprocess.run(["/sbin/fsck_apfs", "-n", "-l", dev], capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as e:
        return "skip", f"검사를 실행하지 못함: {type(e).__name__}"
    out = (r.stdout + r.stderr).splitlines()
    if r.returncode == 0 and any("appears to be OK" in line for line in out):
        return "ok", "이상 없음"
    errs = [line.strip() for line in out if any(w in line.lower() for w in ("error", "corrupt", "invalid"))]
    if any("permission" in line.lower() or "resource busy" in line.lower() for line in out):
        return "skip", "검사 권한이 없거나 디스크가 사용 중"
    return "bad", " / ".join(errs[:3])[:300] or f"검사 종료 코드 {r.returncode}"


def _probe(root: Path) -> str | None:
    """작은 파일을 써서 디스크까지 내려보내고 다시 읽어 본다"""
    p = root / "checkpoints" / "tmp" / f"health-{os.getpid()}.part"
    data = os.urandom(1 << 20)
    try:
        with open(p, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        same = hashlib.sha256(p.read_bytes()).digest() == hashlib.sha256(data).digest()
        p.unlink()
        return None if same else "쓴 내용과 읽은 내용이 다름"
    except OSError as e:
        return f"쓰기 시험 실패: {e.strerror}"


def usage(root: Path) -> dict:
    """폴더별 차지하는 용량(GB) — 무엇이 공간을 쓰는지 보고 정리 순서를 정하기 위한 실측. 오래 걸리면 비워 둔다."""
    out, dirs = {}, [d for d in sorted(root.iterdir()) if d.is_dir()]
    if root.parent.name == "services":   # 같은 볼트를 쓰는 다른 서비스와 백업 묶음
        dirs += [d for d in sorted(root.parent.iterdir()) if d.is_dir() and d != root]
        dirs += [d for d in sorted(root.parent.parent.iterdir()) if d.is_dir() and d != root.parent]
    base = root.parent.parent if root.parent.name == "services" else root
    end = time.time() + 900
    for d in dirs:
        try:
            r = subprocess.run(["du", "-sk", str(d)], capture_output=True, text=True, timeout=max(1, end - time.time()))
            rel = d.relative_to(base).as_posix()
            key = rel if rel.startswith("services/") or base == root else "그 밖"   # 공개 저장소라 다른 폴더 이름은 적지 않는다
            out[key] = round(out.get(key, 0) + int(r.stdout.split()[0]) * 1024 / 1e9, 2)
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            continue
    return out


def due(prev: dict | None) -> bool:
    """이상이 있었으면 매 회차 다시 보고, 정상이면 20시간에 한 번만 본다"""
    if not prev or not prev.get("ok"):
        return True
    try:
        at = datetime.fromisoformat(prev["checked_at"])
    except (KeyError, ValueError):
        return True
    return (datetime.now(timezone.utc) - at).total_seconds() > MAX_AGE_H * 3600


def check(root: Path, prev: dict | None = None) -> dict:
    prev = prev or {}
    problems, fsck, uuid = [], "검사 대상 아님", None
    if platform.system() == "Darwin":
        try:
            dev, uuid = _device(root)
        except (OSError, ValueError, subprocess.TimeoutExpired, plistlib.InvalidFileException):
            dev = None
        if dev:
            state, fsck = _fsck(dev)
            if state == "bad":   # 쓰는 중에 본 것이라 한 번 더 확인하고 판단한다
                state, fsck = _fsck(dev)
            if state == "bad":
                problems.append(f"디스크 정밀 검사 실패: {fsck}")
    bad = _probe(root)
    if bad:
        problems.append(bad)
    counts = {}
    for k in COUNTED:
        try:
            counts[k] = _count(root, k)
        except OSError as e:
            if (prev.get("counts") or {}).get(k):
                problems.append(f"{k} 폴더를 읽지 못함: {e.strerror}")
    same_volume = not prev.get("volume") or prev.get("volume") == uuid
    # 줄어든 상태를 새 기준으로 삼으면 다음 회차에 저절로 '정상'이 되므로, 기준은 가장 많았던 수로 둔다
    base = dict(prev.get("base") or prev.get("counts") or {}) if same_volume else {}
    for k, n in counts.items():
        was = base.get(k, 0)
        if was - n > max(DROP_MIN, was * DROP_RATIO):
            problems.append(f"{k} 파일이 {was:,}개에서 {n:,}개로 줄어듦")
        base[k] = max(was, n)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {"checked_at": now, "ok": not problems, "problems": problems, "fsck": fsck, "volume": uuid,
            "counts": counts, "base": base, "usage_gb": usage(root),
            "bad_since": None if not problems else prev.get("bad_since") or now}
