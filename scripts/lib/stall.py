"""보강 지표가 며칠째 그대로인지 실측 추이(data/admin/history.json)로 판정한다.

2026-12-15 에 초점·색 추출·해설·음성이 한꺼번에 멈췄는데 누적값만 보고 '성공'으로 표시해 일주일 동안 놓쳤다.
"""
from __future__ import annotations

from datetime import date

METRICS = {"docent_ko": "한국어 해설", "voice": "음성 도슨트", "focal": "작품별 초점", "palettes": "실제 색 추출"}
STALL_DAYS = 3


def stalled(points: list[dict], days: int = STALL_DAYS) -> dict[str, dict]:
    """{지표: {"label", "since", "days", "value"}} — 마지막 값이 days 일 이상 그대로인 지표만.

    값이 없거나(None) 이미 전체를 채운 지표는 정체로 보지 않는다."""
    pts = sorted((p for p in points if p.get("date")), key=lambda p: p["date"])
    out: dict[str, dict] = {}
    if not pts:
        return out
    last = pts[-1]
    for key, label in METRICS.items():
        cur = last.get(key)
        if cur is None:
            continue
        total = (last.get("works") or 0) + ((last.get("photos") or 0) if key == "focal" else 0)
        if total and cur >= total:
            continue
        since = last["date"]
        for p in reversed(pts):
            if p.get(key) != cur:
                break
            since = p["date"]
        n = (date.fromisoformat(last["date"]) - date.fromisoformat(since)).days
        if n >= days:
            out[key] = {"label": label, "since": since, "days": n, "value": cur}
    return out
