#!/usr/bin/env python3
"""유럽아나(eu) 실패 복구 단위 테스트 (네트워크 없이) — 저장소 루트에서 실행:

    python3 tests/test_eu_url_resolution.py

무엇을 확인하나
  1) 유럽아나 보관 미리보기 주소 — 카탈로그의 썸네일 주소를 쓰고, 없으면 두 번 인코딩해 만든다
  2) 원본이 영구 실패(404·403·봇 차단 HTML)면 보관 미리보기로 받고 원장에 lowres·preview 로 남긴다
  3) 일시 장애(연결·시간 초과)는 보관본으로 대신하지 않고 그대로 실패로 남긴다 (원본 화질을 포기하지 않는다)
  4) 다만 같은 작품이 세 번째 시도면 그때는 보관본으로 살린다
  5) 보관본도 없으면 사유가 남는 영구 실패로 정리한다
  6) Met 이 아닌 기관의 404 는 MetNoImage(즉시 30일 제외)로 오해하지 않는다
  7) HTML(봇 차단·오류 페이지)을 이미지로 받아들이지 않는다 — 이미지 아닌 응답은 영구 실패
  8) 일시 장애와 영구 실패를 구분해 '포기 횟수'를 올릴지 정한다
  9) retry-missing 은 eu 기록만 대기열로 풀 수 있다
"""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

spec = importlib.util.spec_from_file_location("letsart_node", ROOT / "scripts/node/letsart_node.py")
node = importlib.util.module_from_spec(spec)
spec.loader.exec_module(node)

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


ORIGIN = "https://iip-thumb.smk.dk/iiif/jp2/KMS6220_crop.tif.jp2/full/full/0/native.jpg"
THUMB = ("https://api.europeana.eu/thumbnail/v2/url.json?uri=https%3A%2F%2Fiip-thumb.smk.dk%2Fiiif%2Fjp2%2F"
         "KMS6220_crop.tif.jp2%2Ffull%2Ffull%2F0%2Fnative.jpg&type=IMAGE")
REC = {"id": "eu_aa533301b88565ac", "museum_id": "europeana", "remote_image_url": ORIGIN, "remote_thumb_url": THUMB}


def jpeg(tag: bytes = b"x") -> bytes:
    return b"\xff\xd8\xff\xe0" + tag


def patch(**kw):
    """모듈 함수·사전을 바꾸고 되돌리는 값을 돌려준다 (테스트 사이 상태가 새지 않게)."""
    old = {k: getattr(node, k) for k in kw}
    for k, v in kw.items():
        setattr(node, k, v)
    return old


def restore(old: dict) -> None:
    for k, v in old.items():
        setattr(node, k, v)


class FakeFetch:
    def __init__(self, ok: dict[str, bytes], exc: Exception | None = None):
        self.ok, self.exc, self.calls = ok, exc, []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if url in self.ok:
            return self.ok[url]
        raise self.exc or node.PermanentDownload(f"다운로드 실패 {url}: HTTP Error 404: Not Found")


class FakePreview:
    def __init__(self, data: bytes | None = None, exc: Exception | None = None):
        self.data, self.exc, self.calls = data, exc, []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if self.exc:
            raise self.exc
        return self.data if self.data is not None else jpeg(b"preview")


def t_preview_url() -> None:
    print("1) 보관 미리보기 주소")
    check("카탈로그 썸네일 주소를 그대로 쓴다", node.eu_preview_url(ORIGIN, THUMB) == THUMB)
    built = node.eu_preview_url("https://x.org/a b.jpg", None)
    check("없으면 두 번 인코딩해 만든다", "uri=https%253A%252F%252Fx.org%252Fa%2520b.jpg" in built, built)
    check("다른 주소면 쓰지 않는다", node.eu_preview_url(ORIGIN, "https://nope/x.jpg").startswith(node.EU_PREVIEW_API))


def t_permanent_uses_preview() -> None:
    print("2) 영구 실패 → 보관 미리보기로 살린다")
    old = patch(fetch=FakeFetch({}), fetch_eu_preview=FakePreview())
    try:
        data, used, marks = node.download_for_work("eu_aa533301b88565ac", ORIGIN, REC)
    finally:
        restore(old)
    check("이미지 확보", data.startswith(b"\xff\xd8\xff"))
    check("받은 주소는 보관본", used == THUMB, used)
    check("lowres·preview 표시", marks.get("lowres") is True and marks.get("preview") is True, str(marks))
    check("원래 주소를 함께 남긴다", marks.get("origin_url") == ORIGIN)


def t_transient_keeps_origin() -> None:
    print("3) 일시 장애는 보관본으로 대신하지 않는다")
    old = patch(fetch=FakeFetch({}, exc=node.TransientDownload("다운로드 실패 x: <urlopen error timed out>")),
                fetch_eu_preview=FakePreview())
    try:
        try:
            node.download_for_work("eu_aa533301b88565ac", ORIGIN, REC)
            check("예외 발생", False)
        except node.DownloadError as e:
            check("일시 장애 그대로", not e.permanent, str(e)[:60])
    finally:
        restore(old)


def t_third_try_uses_preview() -> None:
    print("4) 세 번째 시도·닫힌 호스트면 일시 장애라도 보관본으로 살린다")
    old = patch(fetch=FakeFetch({}, exc=node.TransientDownload("timed out")), fetch_eu_preview=FakePreview())
    try:
        data, used, marks = node.download_for_work("eu_aa533301b88565ac", ORIGIN, REC, tries=2)
        check("세 번째 시도 — 보관본으로 성공", used == THUMB and marks.get("lowres") is True)
        data, used, marks = node.download_for_work("eu_aa533301b88565ac", ORIGIN, REC, tries=0, host_dead=True)
        check("지난 회차에도 죽어 있던 호스트 — 보관본으로 성공", used == THUMB and marks.get("lowres") is True)
        skip = node.TransientDownload("다운로드 건너뜀 x")
        skip.host_down = True
        node.fetch = FakeFetch({}, exc=skip)
        data, used, marks = node.download_for_work("eu_aa533301b88565ac", ORIGIN, REC, tries=1)
        check("이번 회차에 닫힌 호스트 + 한 번 실패한 작품 — 바로 보관본", used == THUMB and marks.get("lowres") is True)
        try:
            node.download_for_work("eu_aa533301b88565ac", ORIGIN, REC, tries=0)
            check("첫 시도는 그대로 실패", False)
        except node.DownloadError as e:
            check("닫힌 호스트라도 첫 시도는 원본 재시도로 남긴다", not e.permanent)
    finally:
        restore(old)


def t_preview_missing() -> None:
    print("5) 보관본도 없으면 영구 실패로 정리")
    old = patch(fetch=FakeFetch({}), fetch_eu_preview=FakePreview(exc=node.PermanentDownload("404")))
    try:
        try:
            node.download_for_work("eu_aa533301b88565ac", ORIGIN, REC)
            check("예외 발생", False)
        except node.PermanentDownload as e:
            check("영구 실패로 남는다", "보관 미리보기도" in str(e), str(e)[:80])
    finally:
        restore(old)


def t_non_eu_404() -> None:
    print("6) Met 이 아닌 기관의 404 는 MetNoImage 가 아니다")
    old = patch(fetch=FakeFetch({}))
    try:
        try:
            node.download_with_met_fallback("eu_aa533301b88565ac", ORIGIN)
            check("예외 발생", False)
        except node.MetNoImage:
            check("MetNoImage 가 아니어야 한다", False)
        except node.DownloadError as e:
            check("영구 실패로 분류", e.permanent, type(e).__name__)
        try:
            node.download_with_met_fallback("emu_123", "https://web.emuseum.go.kr/x.jpg")
            check("예외 발생", False)
        except node.MetNoImage:
            check("e뮤지엄도 MetNoImage 가 아니다", False)
        except node.DownloadError:
            check("e뮤지엄도 일반 영구 실패", True)
    finally:
        restore(old)


def t_image_signature() -> None:
    print("7) HTML·오류 페이지는 이미지가 아니다")
    check("JPEG", node.looks_like_image(b"\xff\xd8\xff\xe0abc"))
    check("PNG", node.looks_like_image(b"\x89PNG\r\n\x1a\n" + b"0" * 8))
    check("WEBP", node.looks_like_image(b"RIFF" + b"0" * 4 + b"WEBP" + b"0" * 8))
    check("TIFF", node.looks_like_image(b"II*\x00" + b"0" * 8))
    check("HTML 아님", not node.looks_like_image(b"<!doctype html><html>Making sure you're not a bot!"))
    check("빈 응답 아님", not node.looks_like_image(b""))


def t_fetch_rejects_html() -> None:
    print("8) 200 이어도 HTML 이면 영구 실패로 판정")
    class Resp(io.BytesIO):
        headers = {"Content-Type": "text/html; charset=utf-8"}
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    real = node.urllib.request.urlopen
    node.urllib.request.urlopen = lambda *a, **k: Resp(b"<html>bot check</html>")
    try:
        try:
            node.fetch("https://rs.cms.hu-berlin.de/ikb_mediathek/pages/download.php?ref=7780")
            check("예외 발생", False)
        except node.PermanentDownload as e:
            check("영구 실패로 판정", "이미지가 아닌 응답" in str(e), str(e)[:70])
    finally:
        node.urllib.request.urlopen = real


def t_classes() -> None:
    print("9) 일시/영구 구분")
    check("PermanentDownload.permanent", node.PermanentDownload.permanent is True)
    check("TransientDownload.permanent", node.TransientDownload.permanent is False)
    check("둘 다 RuntimeError", issubclass(node.PermanentDownload, RuntimeError) and issubclass(node.TransientDownload, RuntimeError))


def t_retry_eu() -> None:
    print("10) retry-missing --source eu")
    with tempfile.TemporaryDirectory() as td:
        st = Path(td) / "state" / "home-imac"
        st.mkdir(parents=True)
        (st / "image_missing.json").write_text(json.dumps({
            "eu_a": {"why": "404", "at": "2026-12-15T00:00:00+00:00", "n": 3},
            "met_b": {"why": "404", "at": "2026-12-15T00:00:00+00:00", "n": 3}}), encoding="utf-8")
        (st / "materialize_fail_count.json").write_text(json.dumps({"eu_c": {"n": 2, "tries": 2}}), encoding="utf-8")
        (st / "materialize_failed.json").write_text(json.dumps({"eu_d": "2026-12-15T00:00:00+00:00"}), encoding="utf-8")
        old_state = node.catalog.state_dir
        node.catalog.state_dir = lambda n: st
        try:
            rep = node.cmd_retry_missing("home-imac", "eu", None, True)
        finally:
            node.catalog.state_dir = old_state
        miss = json.loads((st / "image_missing.json").read_text(encoding="utf-8"))
        counts = json.loads((st / "materialize_fail_count.json").read_text(encoding="utf-8"))
        failed = json.loads((st / "materialize_failed.json").read_text(encoding="utf-8"))
        check("eu 3점 해제", rep["released"] == 3, str(rep))
        check("met 은 그대로", "met_b" in miss, str(list(miss)))
        check("eu 이미지없음 제거", "eu_a" not in miss)
        check("eu 실패횟수 제거", "eu_c" not in counts)
        check("eu 쿨다운 제거", "eu_d" not in failed)


def main() -> int:
    for fn in (t_preview_url, t_permanent_uses_preview, t_transient_keeps_origin, t_third_try_uses_preview,
               t_preview_missing, t_non_eu_404, t_image_signature, t_fetch_rejects_html, t_classes, t_retry_eu):
        fn()
    print()
    if FAILS:
        print(f"실패 {len(FAILS)}건: {', '.join(FAILS)}")
        return 1
    print("모두 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
