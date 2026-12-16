#!/usr/bin/env python3
"""
관리 화면 추이(data/admin/history.json)에서 비어 있는 지난 날짜 값을 git 기록으로 되살린다.

왜: history.json 에 museums·artists·r2_images 가 없던 시절의 포인트는 그 칸이 비어 있어
    관리 화면의 '데일리 추이' 차트가 오늘 한 점만 그리게 된다. 그날 마지막으로 커밋된
    data/admin/status.json(그날의 실측값)에서 그 칸만 채운다 — 없는 값을 추정해 넣지는 않는다.

사용:
    python3 scripts/ops/backfill_admin_history.py --repo . --history data/admin/history.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
FIELDS = {
    "works": ("totals", "works"),
    "photos": ("totals", "photos"),
    "museums": ("totals", "museums"),
    "artists": ("totals", "artists"),
    "docent_ko": ("coverage", "docent_ko", "n"),
    "voice": ("coverage", "voice", "n"),
    "focal": ("coverage", "focal", "n"),
    "palettes": ("coverage", "palette", "n"),
    "r2_images": ("coverage", "r2_images", "n"),
    "unverified": ("rights", "unverified"),
    "site_bytes": ("storage", "site_bytes"),
}


def dig(obj, path):
    cur = obj
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur if isinstance(cur, (int, float)) and not isinstance(cur, bool) else None


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=180).stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--history", default="data/admin/history.json")
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    hist_path = Path(args.history)
    if not hist_path.is_absolute():
        hist_path = repo / hist_path
    hist = json.loads(hist_path.read_text(encoding="utf-8"))
    points = hist.get("points") or []

    log = git(repo, "log", "--format=%H %cI", "--", "data/admin/status.json").splitlines()
    last_of_day: dict[str, str] = {}
    for line in log:                     # 최신 → 과거 순서라, 그날 처음 만난 커밋이 그날의 마지막 커밋
        sha, _, ci = line.partition(" ")
        try:
            day = datetime.fromisoformat(ci).astimezone(KST).date().isoformat()
        except ValueError:
            continue
        last_of_day.setdefault(day, sha)

    filled = 0
    for p in points:
        day = p.get("date")
        missing = [k for k in FIELDS if p.get(k) is None]
        if not missing or day not in last_of_day:
            continue
        text = git(repo, "show", f"{last_of_day[day]}:data/admin/status.json")
        try:
            s = json.loads(text)
        except json.JSONDecodeError:
            continue
        for k in missing:
            v = dig(s, FIELDS[k])
            if v is not None:
                p[k] = int(v)
                filled += 1
        if p.get("built_at") is None and s.get("build", {}).get("built_at"):
            p["built_at"] = s["build"]["built_at"]

    hist_path.write_text(json.dumps(hist, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"backfill: {filled}개 값 채움 · 포인트 {len(points)}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
