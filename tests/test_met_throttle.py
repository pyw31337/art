#!/usr/bin/env python3
"""Met 호출량 완화(2026-12-24) 단위 테스트 — 네트워크 없이 (저장소 루트에서 실행):

    python3 tests/test_met_throttle.py

무엇을 확인하나
  1) ci 노드(open_access_collector.main)는 --sources 에 met 이 있어도 met 을 건너뛰고,
     나머지 출처(aic·cma…)는 그대로 돌린다
  2) home-imac 노드의 collect_met_v2 는 소량 예산(30)·짧은 시간 상한(90초)·워커 1명·CAUTIOUS_PROFILE 로 met 을 부른다
  3) CAUTIOUS_PROFILE 은 403 이 연속 2번이면 더 두드리지 않고 빨리 접는다 (기본 프로파일 6번 → 2번)
  4) CAUTIOUS_PROFILE 의 작품 요청 간격은 1.0초·검색은 3.0초이고 403 재시도 대기(10·20초)를 하지 않는다
  5) 기본 프로파일은 예전 동작 그대로다 (연속 6번 실패까지 시도)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "collect"))

import open_access_collector as oa  # noqa: E402
from sources import met as met_src  # noqa: E402
from sources.common import Blocked  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


class FakeSleep:
    """time.sleep 대역 — 기록만 하고 기다리지 않는다."""

    def __init__(self):
        self.calls: list[float] = []

    def __call__(self, sec: float) -> None:
        self.calls.append(round(float(sec), 3))

    def count(self, sec: float) -> int:
        return sum(1 for c in self.calls if abs(c - sec) < 1e-6)


def with_fake_sleep():
    sl = FakeSleep()
    real = met_src.time.sleep
    met_src.time.sleep = sl
    return sl, real


def restore_sleep(real):
    met_src.time.sleep = real


def t_ci_skips_met() -> None:
    print("1) ci 노드는 met 을 건너뛴다 (워크플로가 --sources 에 met 을 넘겨도)")
    called: list[str] = []
    saved: dict = {}

    def fake_main_runner(src):
        def run(cursor, budget, known, seconds=None):
            called.append(src)
            cursor = dict(cursor or {})
            cursor["updated_at"] = oa.now_iso()
            return [], cursor
        return run

    orig_collectors = dict(oa.COLLECTORS)
    orig_current_node = oa.catalog.current_node
    orig_load_catalog = oa.catalog.load_catalog
    orig_append = oa.catalog.append_ledger
    orig_load, orig_save = oa.load, oa.save
    orig_argv = sys.argv
    try:
        for s in ("aic", "cma", "met", "wd"):
            oa.COLLECTORS[s] = fake_main_runner(s)
        oa.catalog.current_node = lambda explicit=None: "ci"
        oa.catalog.load_catalog = lambda: {}
        oa.catalog.append_ledger = lambda path, rows: None
        oa.load = lambda path, default=None: default if default is not None else {}
        def fake_save(path, data, indent=None):
            saved["report"] = data   # 마지막 save 가 report (그 앞은 collector_state)
        oa.save = fake_save
        sys.argv = ["open_access_collector.py", "--node", "ci", "--sources", "aic,cma,met,wd"]
        rc = oa.main()
    finally:
        oa.COLLECTORS.clear()
        oa.COLLECTORS.update(orig_collectors)
        oa.catalog.current_node = orig_current_node
        oa.catalog.load_catalog = orig_load_catalog
        oa.catalog.append_ledger = orig_append
        oa.load, oa.save = orig_load, orig_save
        sys.argv = orig_argv

    rep = saved.get("report") or {}
    check("exit 0", rc == 0, f"rc={rc}")
    check("met 은 호출되지 않음", "met" not in called, f"called={called}")
    check("aic·cma·wd 는 그대로 호출", called == ["aic", "cma", "wd"], f"called={called}")
    check("보고서 sources 에 met 없음", "met" not in (rep.get("sources") or {}), f"{list((rep.get('sources') or {}).keys())}")
    check("보고서 skipped_sources 에 met 기록", "met" in (rep.get("skipped_sources") or {}), f"{rep.get('skipped_sources')}")


def t_node_profile_args() -> None:
    print("2) home-imac 은 소량·느린 간격 프로파일 파라미터로 met 을 부른다")
    captured: dict = {}

    def fake_collect(cursor, budget, known, workers=2, log=print, max_seconds=None, profile=None):
        captured.update(budget=budget, workers=workers, max_seconds=max_seconds, profile=profile)
        return [], cursor

    orig_collect = met_src.collect
    orig_node = oa.NODE
    orig_deadline = oa.RUN_DEADLINE
    orig_workers = oa.WORKERS
    try:
        met_src.collect = fake_collect
        oa.NODE = "home-imac"
        oa.WORKERS = 2
        import time
        oa.RUN_DEADLINE = time.time() + 600
        oa.collect_met_v2({}, 150, set(), seconds=300)
        check("budget 150 → 30", captured.get("budget") == 30, str(captured.get("budget")))
        check("max_seconds 300 → 90", captured.get("max_seconds") == 90, str(captured.get("max_seconds")))
        check("workers 1 (동시 요청 없음)", captured.get("workers") == 1, str(captured.get("workers")))
        check("CAUTIOUS_PROFILE 사용", captured.get("profile") is met_src.CAUTIOUS_PROFILE, str(captured.get("profile")))

        captured.clear()
        oa.NODE = "ci"   # --met-on-ci 로 강제 시에만 이 경로 (default 프로파일 유지)
        oa.collect_met_v2({}, 150, set(), seconds=300)
        check("ci 강제 시 기본 프로파일 유지(budget 150)", captured.get("budget") == 150, str(captured.get("budget")))
        check("ci 강제 시 profile 은 None", captured.get("profile") is None, str(captured.get("profile")))
    finally:
        met_src.collect = orig_collect
        oa.NODE = orig_node
        oa.RUN_DEADLINE = orig_deadline
        oa.WORKERS = orig_workers


def t_403_fast_abort() -> None:
    print("3) 403 이면 CAUTIOUS 는 20초 한 번만 쉬고 2번째 실패에 접는다 (기본은 6번까지)")
    calls: list[dict] = []

    def always_blocked(url, headers=None, retries=4, timeout=60, data=None, retry_403=True):
        calls.append({"url": url, "retry_403": retry_403})
        raise Blocked("GET 실패: 403")

    orig_get_json = met_src.get_json
    sl, real_sleep = with_fake_sleep()
    try:
        met_src.get_json = always_blocked
        out, cur = met_src.collect({}, 30, set(), workers=1, max_seconds=90, profile=met_src.CAUTIOUS_PROFILE)
        check("신규 0건", out == [], str(len(out)))
        check("요청 2회에서 멈춤 (연속 2실패)", len(calls) == 2, f"calls={len(calls)}")
        check("403 재시도 대기 없음 (retry_403=False)", all(c["retry_403"] is False for c in calls),
              str([c["retry_403"] for c in calls]))
        check("block_pause 20초 1회만", sl.count(20.0) == 1, f"sleeps={sl.calls}")
        check("두 번째 45초·150초 대기 없음", sl.count(45.0) == 0 and max(sl.calls or [0]) <= 20.0, f"sleeps={sl.calls}")
        check("커서에 errors=2·blocked=2", cur.get("errors") == 2 and cur.get("blocked") == 2, f"{cur.get('errors')}/{cur.get('blocked')}")

        # 기본 프로파일은 예전처럼 연속 6번까지 시도한다 (다른 노드/강제 실행 동작 보존)
        calls.clear()
        sl2, _ = with_fake_sleep()
        out2, cur2 = met_src.collect({}, 150, set(), workers=2, max_seconds=90)
        check("기본 프로파일은 연속 6실패까지 시도", len(calls) == 6, f"calls={len(calls)}")
        check("기본 프로파일은 retry_403 그대로(True)", all(c["retry_403"] is True for c in calls), str(calls[:1]))
        check("기본 프로파일은 45초 대기 1회", sl2.count(45.0) == 1, f"sleeps={sl2.calls}")
    finally:
        met_src.get_json = orig_get_json
        restore_sleep(real_sleep)


def t_cautious_pace() -> None:
    print("4) CAUTIOUS 성공 경로: 작품 간격 1.0초·검색 간격 3.0초·예산 준수")
    seq = {"next": 5000}

    def fake_get_json(url, headers=None, retries=4, timeout=60, data=None, retry_403=True):
        if "search" in url:
            start = seq["next"]
            seq["next"] += 2
            return {"objectIDs": [start, start + 1], "total": 1000}
        oid = int(url.rsplit("/", 1)[-1])
        return {
            "objectID": oid, "title": f"Work {oid}", "isPublicDomain": True,
            "primaryImage": f"https://images.metmuseum.org/{oid}.jpg",
            "primaryImageSmall": f"https://images.metmuseum.org/{oid}_small.jpg",
            "classification": "Paintings", "department": "European Paintings",
            "artistDisplayName": "Test Artist", "objectDate": "1900",
            "objectURL": f"https://www.metmuseum.org/art/collection/search/{oid}",
        }

    orig_get_json = met_src.get_json
    sl, real_sleep = with_fake_sleep()
    try:
        met_src.get_json = fake_get_json
        out, cur = met_src.collect({}, 5, set(), workers=1, max_seconds=90, profile=met_src.CAUTIOUS_PROFILE)
        check("예산 5건 꽉 채움", len(out) == 5, f"{len(out)}")
        check("작품 요청 간격 1.0초 (요청 수만큼)", sl.count(1.0) == 5, f"1.0s sleeps={sl.count(1.0)} all={sl.calls}")
        check("검색 간격 3.0초", sl.count(3.0) >= 1, f"3.0s sleeps={sl.count(3.0)} all={sl.calls}")
        check("0.2초(예전 간격)로는 잠들지 않음", sl.count(0.2) == 0, f"all={sl.calls}")
        check("기록 ID 형식 met_<oid>", all(r["id"].startswith("met_") for r in out), str([r["id"] for r in out]))
    finally:
        met_src.get_json = orig_get_json
        restore_sleep(real_sleep)


def main() -> int:
    t_ci_skips_met()
    t_node_profile_args()
    t_403_fast_abort()
    t_cautious_pace()
    print()
    if FAILS:
        print(f"✗ {len(FAILS)}건 실패: {FAILS}")
        return 1
    print("모두 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
