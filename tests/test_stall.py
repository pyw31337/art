#!/usr/bin/env python3
"""보강 정체 감지(scripts/lib/stall.py) 테스트 — python3 tests/test_stall.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lib.stall import stalled  # noqa: E402


def pts(vals, key="palettes", **extra):
    return [{"date": f"2026-12-{15 + i:02d}", "works": 100, "photos": 50, key: v, **extra} for i, v in enumerate(vals)]


assert stalled([]) == {}
assert stalled(pts([10, 10, 10])) == {}, "이틀 그대로는 아직 정체가 아니다"
r = stalled(pts([9, 10, 10, 10, 10]))
assert r["palettes"]["days"] == 3 and r["palettes"]["since"] == "2026-12-16", r
assert stalled(pts([10, 10, 10, 10, 11])) == {}, "오늘 늘었으면 정상"
assert stalled(pts([100] * 6)) == {}, "전부 채운 지표는 정체가 아니다"
assert "focal" in stalled(pts([100] * 6, key="focal")), "초점은 사진까지 합쳐 전체를 센다"
assert stalled(pts([None] * 6)) == {}, "값이 없으면 판정하지 않는다"
gap = [{"date": "2026-12-01", "voice": 5, "works": 100}, {"date": "2026-12-10", "voice": 5, "works": 100}]
assert stalled(gap)["voice"]["days"] == 9, "기록이 빠진 날도 날짜로 센다"
print("정체 감지 테스트 통과")
