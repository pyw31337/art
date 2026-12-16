#!/usr/bin/env python3
"""Met 404 원본 주소 재해석 단위 테스트 (네트워크 없이) — 저장소 루트에서 실행:

    python3 tests/test_met_url_resolution.py

무엇을 확인하나
  1) met_<objectID> 만 Met API 재해석 대상이다 (다른 미술관은 건드리지 않는다)
  2) 예전 주소가 404 면 API 의 primaryImage · primaryImageSmall 로 다시 받는다
  3) API 가 안내한 주소까지 모두 404 면 '이미지 없음'(MetNoImage) 으로 바로 정리한다
  4) 일시 장애(연결 실패)는 '이미지 없음'으로 단정하지 않고 보통 실패로 남긴다
  5) API 가 막혔을 때(MetApiBlocked)는 판단하지 않고 보통 실패로 남긴다
  6) 재해석한 주소는 노드별 파일에 남고, 같은 작품은 마지막 줄이 이긴다
  7) retry-missing 은 met 기록만 대기열로 풀고 다른 미술관 기록은 그대로 둔다
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("letsart_node", ROOT / "scripts/node/letsart_node.py")
node = importlib.util.module_from_spec(spec)
spec.loader.exec_module(node)

from lib import catalog  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


class FakeFetch:
    """fetch() 대역: 정해 둔 주소만 성공하고 나머지는 404(또는 지정한 예외)로 실패한다."""

    def __init__(self, ok: dict[str, bytes], fail: dict[str, Exception] | None = None, default: Exception | None = None):
        self.ok, self.fail = ok, fail or {}
        self.default = default or RuntimeError("다운로드 실패 https://x/: HTTP Error 404: Not Found")
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if url in self.ok:
            return self.ok[url]
        raise self.fail.get(url, self.default)


def api_obj(**kw) -> dict:
    base = {"objectID": 1, "isPublicDomain": True,
            "primaryImage": "https://images.metmuseum.org/CRDImages/eg/original/NEW.jpg",
            "primaryImageSmall": "https://images.metmuseum.org/CRDImages/eg/web-large/NEW.jpg"}
    base.update(kw)
    return base


def reset() -> None:
    node._MET_CACHE.clear()
    node._MET_FIXED.clear()
    node._MET_BLOCKS[0] = 0
    node._MET_BLOCKED[0] = False


def t_id_parse() -> None:
    print("1) 작품 ID 해석")
    check("met_547687 → 547687", node._met_object_id("met_547687") == 547687)
    check("met_0007 → 7", node._met_object_id("met_0007") == 7)
    check("aic_123 제외", node._met_object_id("aic_123") is None)
    check("met_x 제외", node._met_object_id("met_x") is None)
    check("빈 값 제외", node._met_object_id("") is None)


def t_resolves_new_url() -> None:
    print("2) 404 → API 의 새 주소로 받는다")
    reset()
    old = "https://images.metmuseum.org/CRDImages/eg/original/OLD.jpg"
    new = "https://images.metmuseum.org/CRDImages/eg/original/NEW.jpg"
    node.fetch = FakeFetch({new: b"NEWBYTES"})
    node.met_api_object = lambda oid, timeout=20: api_obj(objectID=oid)
    data, used = node.download_with_met_fallback("met_547687", old)
    check("이미지 바이트 확보", data == b"NEWBYTES")
    check("새 주소를 쓴다", used == new, used)
    check("원장에 재해석 1건", len(node._MET_FIXED) == 1 and node._MET_FIXED[0]["id"] == "met_547687", str(node._MET_FIXED))
    check("이전 주소도 남긴다", node._MET_FIXED[0]["prev"] == old)
    check("썸네일(primaryImageSmall) 남긴다", node._MET_FIXED[0]["thumb"].endswith("NEW.jpg"))


def t_small_image_fallback() -> None:
    print("3) primaryImage 가 죽었으면 primaryImageSmall 로")
    reset()
    old = "https://images.metmuseum.org/CRDImages/eg/original/OLD.jpg"
    big = "https://images.metmuseum.org/CRDImages/eg/original/NEW.jpg"
    small = "https://images.metmuseum.org/CRDImages/eg/web-large/NEW.jpg"
    node.fetch = FakeFetch({small: b"SMALL"})
    node.met_api_object = lambda oid, timeout=20: api_obj(objectID=oid)
    data, used = node.download_with_met_fallback("met_547687", old)
    check("작은 사본으로 성공", data == b"SMALL" and used == small, used)


def t_all_gone() -> None:
    print("4) API 후보까지 모두 404 → MetNoImage (세 번 기다리지 않는다)")
    reset()
    old = "https://images.metmuseum.org/CRDImages/as/original/1970_2_1a.jpg"
    same = api_obj(primaryImage=old, primaryImageSmall=old.replace("/original/", "/web-large/"))
    node.fetch = FakeFetch({})
    node.met_api_object = lambda oid, timeout=20: same
    try:
        node.download_with_met_fallback("met_42560", old)
        check("MetNoImage 발생", False)
    except node.MetNoImage as e:
        check("MetNoImage 발생", True, str(e)[:80])


def t_api_says_no_image() -> None:
    print("5) API 가 '공개 이미지 없음' — 바로 정리")
    reset()
    old = "https://images.metmuseum.org/CRDImages/ep/original/OLD.jpg"
    node.fetch = FakeFetch({})
    node.met_api_object = lambda oid, timeout=20: api_obj(isPublicDomain=False)
    try:
        node.download_with_met_fallback("met_1", old)
        check("MetNoImage 발생", False)
    except node.MetNoImage:
        check("MetNoImage 발생", True)

    reset()
    node.met_api_object = lambda oid, timeout=20: None      # API 에 없는 작품
    try:
        node.download_with_met_fallback("met_2", old)
        check("API 404 → MetNoImage", False)
    except node.MetNoImage:
        check("API 404 → MetNoImage", True)


def t_transient_not_gone() -> None:
    print("6) 일시 장애는 '이미지 없음'으로 단정하지 않는다")
    reset()
    old = "https://images.metmuseum.org/CRDImages/ep/original/OLD.jpg"
    node.fetch = FakeFetch({}, default=RuntimeError(f"다운로드 실패 {old}: <urlopen error timed out>"))
    node.met_api_object = lambda oid, timeout=20: api_obj(primaryImage=old, primaryImageSmall=old)
    try:
        node.download_with_met_fallback("met_3", old)
        check("예외 발생", False)
    except node.MetNoImage:
        check("MetNoImage 가 아니어야 한다", False)
    except RuntimeError:
        check("보통 실패로 남는다", True)
    check("재해석 원장에 남기지 않는다", not node._MET_FIXED)


def t_blocked_api() -> None:
    print("7) Met API 차단(403) → 판단 보류")

    def blocked(oid, timeout=20):
        raise node.MetApiBlocked("차단")

    reset()
    old = "https://images.metmuseum.org/CRDImages/ep/original/OLD.jpg"
    node.fetch = FakeFetch({})
    node.met_api_object = blocked
    try:
        node.download_with_met_fallback("met_4", old)
        check("예외 발생", False)
    except node.MetNoImage:
        check("MetNoImage 가 아니어야 한다", False)
    except RuntimeError:
        check("보통 실패로 남는다(다음 회차 재시도)", True)


def t_non_met() -> None:
    print("8) 다른 미술관은 API 를 부르지 않는다")
    reset()
    called: list[int] = []
    node.fetch = FakeFetch({})
    node.met_api_object = lambda oid, timeout=20: called.append(oid) or api_obj()
    try:
        node.download_with_met_fallback("aic_12345", "https://www.artic.edu/iiif/2/x/full/843,/0/default.jpg")
    except RuntimeError:
        pass
    check("Met API 호출 0회", called == [], str(called))


def t_overrides_file() -> None:
    print("9) 재해석 주소 파일 — 노드별 파일, 마지막 줄이 이긴다")
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "home-imac.jsonl").write_text(
            json.dumps({"id": "met_1", "url": "https://a/1.jpg"}) + "\n" +
            json.dumps({"id": "met_1", "url": "https://a/2.jpg"}) + "\n", encoding="utf-8")
        (d / "office-macmini.jsonl").write_text(json.dumps({"id": "met_2", "url": "https://b/1.jpg"}) + "\n", encoding="utf-8")
        (d / "bad.jsonl").write_text("{broken\n", encoding="utf-8")
        old = node.MET_OVERRIDES
        node.MET_OVERRIDES = d
        try:
            ov = node.met_url_overrides()
        finally:
            node.MET_OVERRIDES = old
        check("두 작품을 읽는다", set(ov) == {"met_1", "met_2"}, str(set(ov)))
        check("마지막 줄이 이긴다", ov["met_1"]["url"] == "https://a/2.jpg", ov["met_1"]["url"])


def t_retry_missing() -> None:
    print("10) retry-missing — met 기록만 대기열로 되돌린다")
    with tempfile.TemporaryDirectory() as td:
        st = Path(td) / "state" / "home-imac"
        st.mkdir(parents=True)
        (st / "image_missing.json").write_text(json.dumps({
            "met_42560": {"why": "404", "at": "2026-12-15T00:00:00+00:00", "n": 3},
            "eu_abc": {"why": "404", "at": "2026-12-15T00:00:00+00:00", "n": 3}}), encoding="utf-8")
        (st / "materialize_fail_count.json").write_text(json.dumps({
            "met_42560": {"n": 3}, "eu_abc": {"n": 1}}), encoding="utf-8")
        (st / "materialize_failed.json").write_text(json.dumps({
            "met_42560": "2026-12-15T00:00:00+00:00", "met_99999": "2026-12-15T00:00:00+00:00"}), encoding="utf-8")
        old_state = catalog.STATE
        catalog.STATE = Path(td) / "state"
        try:
            rep = node.cmd_retry_missing("home-imac", "met", None, apply=True)
            miss = json.loads((st / "image_missing.json").read_text())
            cnt = json.loads((st / "materialize_fail_count.json").read_text())
            fail = json.loads((st / "materialize_failed.json").read_text())
        finally:
            catalog.STATE = old_state
        check("met 2건 해제", rep["released"] == 2, str(rep))
        check("다른 미술관 기록은 그대로", "eu_abc" in miss and "eu_abc" in cnt, str(miss))
        check("met 이미지 없음·실패 기록 제거", "met_42560" not in miss and "met_42560" not in cnt and "met_99999" not in fail)
        check("기록을 남긴다", (st / "retry_missing.jsonl").exists())


def main() -> int:
    for t in (t_id_parse, t_resolves_new_url, t_small_image_fallback, t_all_gone, t_api_says_no_image,
              t_transient_not_gone, t_blocked_api, t_non_met, t_overrides_file, t_retry_missing):
        t()
    print()
    if FAILS:
        print(f"실패 {len(FAILS)}건: {FAILS}")
        return 1
    print("모두 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
