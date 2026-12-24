#!/usr/bin/env python3
"""볼트 감시 — 수집 기기가 남긴 상태 파일을 보고 사람이 알아야 할 문제를 뽑는다 (vault_watch.yml 이 실행).

이상이 기록된 경우뿐 아니라 소식이 끊긴 경우도 문제로 본다. 기기가 꺼지거나 검사가 멈추면 스스로 알릴 수 없기 때문이다.
출력: 문제마다 한 줄. 문제가 있으면 종료 코드 1.
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# 수집은 2시간마다 돌고 실측 간격은 길어도 3.2시간이다 → 5시간이면 두 번 연속 빠진 것
BEAT_MAX_H, CHECK_MAX_H = 5, 52


def load(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def hours(iso, now) -> float:
    try:
        return (now - datetime.fromisoformat(iso)).total_seconds() / 3600
    except (TypeError, ValueError):
        return float("inf")


def problems(root: Path, now: datetime) -> list[str]:
    out = []
    low = load(root / "config" / "vault_budget.json").get("keep_originals_above_gb", 80)
    for node, cfg in (load(root / "config" / "nodes.json").get("nodes") or {}).items():
        if not cfg.get("active") or not cfg.get("materialize") or cfg.get("ephemeral"):
            continue   # 오래 남는 볼트를 가진 기기만 본다
        name = (cfg.get("label") or node).split(" — ")[0]
        beat = load(root / "data" / "state" / node / "heartbeat.json")
        health = load(root / "data" / "state" / node / "vault_health.json")
        if hours(beat.get("finished"), now) > BEAT_MAX_H:
            out.append(f"{name}: 수집 작업 소식이 {BEAT_MAX_H}시간 넘게 없습니다. 기기가 꺼졌거나 잠들었거나 인터넷이 끊겼는지 확인해 주세요 (마지막 {beat.get('finished') or '없음'})")
        if beat.get("vault_error"):
            out.append(f"{name}: 볼트를 쓸 수 없어 내장 디스크에 임시로 모으는 중입니다 — {beat['vault_error']}")
        disk = beat.get("vault_disk") or {}
        free = disk.get("usable_gb", disk.get("free_gb"))   # 디스크 이미지를 담은 외장하드의 여유까지 본 값
        if free is not None and free < low:
            out.append(f"{name}: 볼트에 쓸 수 있는 공간이 {free}GB 뿐입니다 ({low}GB 아래면 원본 사본 저장을 멈춥니다)")
        out += [f"{name}: {p}" for p in health.get("problems") or []]
        if hours(health.get("checked_at"), now) > CHECK_MAX_H:
            out.append(f"{name}: 볼트 정밀 검사가 이틀 넘게 없습니다 (마지막 {health.get('checked_at') or '없음'})")
    return [re.sub(r"/(Volumes|Users)/[^'\"→]*", "(볼트 경로)", p) for p in out]


if __name__ == "__main__":
    found = problems(ROOT, datetime.now(timezone.utc))
    print("\n".join(f"- {p}" for p in found) or "볼트 정상")
    sys.exit(1 if found else 0)
