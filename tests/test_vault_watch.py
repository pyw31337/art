#!/usr/bin/env python3
"""볼트 매일 검사·감시·다시 채우기의 판단 확인 — python3 tests/test_vault_watch.py"""
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for d in ("scripts", "scripts/ops", "scripts/vault"):
    sys.path.insert(0, str(ROOT / d))
import refill_from_r2 as refill  # noqa: E402
import vault_watch  # noqa: E402
from lib import vault_health as vh  # noqa: E402

now = datetime.now(timezone.utc)
ago = lambda h: (now - timedelta(hours=h)).isoformat()  # noqa: E731

with tempfile.TemporaryDirectory() as t:
    root = Path(t)
    for k in (*vh.COUNTED, "checkpoints/tmp"):
        (root / k).mkdir(parents=True)
    for i in range(1000):
        (root / "blobs" / f"{i}.webp").touch()
    fsck = mock.patch.object(vh, "_fsck", return_value=("ok", "이상 없음"))
    with mock.patch.object(vh.platform, "system", return_value="Darwin"), \
         mock.patch.object(vh, "_device", return_value=("/dev/x", "U1")):
        with fsck:
            first = vh.check(root)
            assert first["ok"] and first["counts"]["blobs"] == 1000 and not vh.due(first)
            assert vh.due({**first, "checked_at": ago(21)}) and vh.due({**first, "ok": False}) and vh.due(None)
            for i in range(300):
                (root / "blobs" / f"{i}.webp").unlink()
            second = vh.check(root, first)
            assert not second["ok"] and "1,000개에서 700개" in second["problems"][0]
            third = vh.check(root, second)   # 줄어든 수를 새 기준으로 삼아 저절로 정상이 되면 안 된다
            assert not third["ok"] and third["bad_since"] == second["bad_since"]
            assert vh.check(root, {**second, "volume": "U0"})["ok"], "볼트를 바꾸면 기준을 새로 잡는다"
        with mock.patch.object(vh, "_fsck", return_value=("bad", "object map corrupt")) as f:
            assert "정밀 검사 실패" in vh.check(root)["problems"][0] and f.call_count == 2
        with mock.patch.object(vh, "_fsck", side_effect=[("bad", "x"), ("ok", "이상 없음")]):
            assert vh.check(root)["ok"], "쓰는 중에 한 번 어긋난 것은 다시 보고 판단한다"
        with mock.patch.object(vh, "_fsck", return_value=("skip", "사용 중")):
            assert vh.check(root)["ok"]
    for rc, out, want in ((0, "** The volume x appears to be OK.", "ok"), (8, "error: object map invalid", "bad"),
                          (1, "Operation not permitted: permission denied", "skip")):
        with mock.patch.object(vh.subprocess, "run", return_value=SimpleNamespace(returncode=rc, stdout=out, stderr="")):
            assert vh._fsck("/dev/x")[0] == want

# originals 는 sources/·uhd/ 하위 파일까지 센다 — 하위 폴더 두 개만 세면 2026-12-29 처럼 큰 손실을 놓친다
with tempfile.TemporaryDirectory() as t:
    root = Path(t)
    for k in (*vh.COUNTED, "checkpoints/tmp"):
        (root / k).mkdir(parents=True)
    (root / "originals" / "sources").mkdir()
    (root / "originals" / "uhd").mkdir()
    for i in range(500):
        (root / "originals" / "uhd" / f"{i}.webp").touch()
    (root / "originals" / "sources" / "a.jpg").touch()
    with mock.patch.object(vh.platform, "system", return_value="Darwin"), \
         mock.patch.object(vh, "_device", return_value=("/dev/x", "U1")), \
         mock.patch.object(vh, "_fsck", return_value=("ok", "이상 없음")):
        first = vh.check(root)
        assert first["counts"]["originals"] == 501, first["counts"]
        for i in range(300):
            (root / "originals" / "uhd" / f"{i}.webp").unlink()
        second = vh.check(root, first)
        assert not second["ok"] and "originals 파일이 501개에서 201개로 줄어듦" in second["problems"][0], second["problems"]

with tempfile.TemporaryDirectory() as t:
    root = Path(t)
    st = root / "data" / "state" / "imac"
    st.mkdir(parents=True)
    (root / "config").mkdir()
    (root / "config/nodes.json").write_text(json.dumps({"nodes": {
        "imac": {"label": "아이맥 — 주", "active": True, "materialize": True},
        "mini": {"active": True, "materialize": True, "ephemeral": True}, "ci": {"active": True}}}))

    def run(beat, health):
        (st / "heartbeat.json").write_text(json.dumps(beat))
        (st / "vault_health.json").write_text(json.dumps(health))
        return vault_watch.problems(root, now)
    good, fine = {"finished": ago(2), "vault_disk": {"free_gb": 200}}, {"checked_at": ago(20), "problems": []}
    assert run(good, fine) == []
    assert "소식이" in run({**good, "finished": ago(6)}, fine)[0]
    assert run({**good, "finished": ago(4)}, fine) == [], "정상 간격(길어도 3.2시간)에는 알리지 않는다"
    assert "이틀" in run(good, {})[0]
    assert "10GB" in run({**good, "vault_disk": {"free_gb": 10}}, fine)[0]
    # 이미지 안쪽은 넉넉해도 담고 있는 외장하드가 차면 알린다
    assert "40GB" in run({**good, "vault_disk": {"free_gb": 200, "host_free_gb": 40, "usable_gb": 40}}, fine)[0]
    got = run({**good, "vault_error": "'/Volumes/A B/x' 읽기 오류"}, {**fine, "problems": ["디스크 정밀 검사 실패"]})
    assert len(got) == 2 and "/Volumes" not in got[0], got

    for k in ("blobs", "thumbs", "audio"):
        (root / k).mkdir()
    (root / "blobs" / "a.webp").touch()
    want = {("blobs", "a", "webp"): "w1", ("thumbs", "b", "webp"): "w1", ("blobs", "c", "webp"): "w2"}
    todo, absent = refill.plan(want, SimpleNamespace(root=root), {refill.PREFIX + "a.webp", refill.PREFIX + "b.webp"})
    assert todo == [("thumbs", "b", "webp")] and absent == {"blobs": [("c", "webp", "w2")]}

    class V:
        saved = []
        write = staticmethod(lambda *a: V.saved.append(a))
    r2 = SimpleNamespace(get=lambda k: b"other")
    assert refill.fetch(r2, V, ("blobs", "a" * 64, "webp"))[0] == "해시 불일치" and not V.saved

# 여유 공간: 디스크 이미지와 그것을 담은 외장하드 중 작은 쪽으로 단계를 정한다
sys.path.insert(0, str(ROOT / "scripts/node"))
import letsart_node as node  # noqa: E402
from lib import vault as vlib  # noqa: E402
with tempfile.TemporaryDirectory() as t:
    root = Path(t) / "LETS_DATA_VAULT/services/art"
    (root / "blobs").mkdir(parents=True)
    (Path(t) / "LETS_DATA_VAULT/limery").mkdir()
    (Path(t) / "UX").mkdir()
    free = {}
    gb = lambda p: SimpleNamespace(free=free["host" if Path(p).name == "UX" else "in"] * 1e9, total=1e12)  # noqa: E731
    with mock.patch.object(vlib.platform, "system", return_value="Darwin"), mock.patch("shutil.disk_usage", gb), \
         mock.patch.object(vlib, "_mounted_images", return_value=[(f"{t}/UX/x.sparsebundle", t)]):
        for inner, host, want in ((200, 200, "ok"), (200, 60, "no_originals"), (200, 10, "stop"), (10, 200, "stop")):
            free.update({"in": inner, "host": host})
            assert node.vault_level(root) == (want, min(inner, host))
    assert set(vh.usage(root)) == {"services/art/blobs", "그 밖"}
print("볼트 매일 검사·감시·다시 채우기 테스트 통과")
