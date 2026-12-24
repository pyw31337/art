#!/usr/bin/env python3
"""볼트에서 사라진 원화 다시 받기 확인 (네트워크 없음) — python3 tests/test_refetch_lost.py"""
import io
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "node")]
import letsart_node as N  # noqa: E402
from lib import catalog, media  # noqa: E402
from lib.vault import Vault  # noqa: E402


def jpg(color):
    b = io.BytesIO()
    Image.new("RGB", (600, 400), color).save(b, "JPEG")
    return b.getvalue()


class FakeR2:
    available = True
    store: dict = {}

    def exists(self, k):
        return k in self.store

    def get(self, k):
        return self.store[k]

    def put(self, k, data, _type):
        new = k not in self.store
        self.store[k] = data
        return new


CFG = {"cdn_sources": ["met"]}
SRC = {"met_1": jpg("red"), "met_2": jpg("blue"), "met_3": None, "met_4": "net", "emu_1": jpg("green"), "emu_2": None}


def download(wid, _url, _rec):
    got = SRC[wid]
    if got is None:
        raise N.PermanentDownload("404")
    if got == "net":
        raise N.TransientDownload("시간 초과")
    return got, _url, {}


with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    v = Vault(t / "vault", node="imac")
    node = t / "catalog" / "home-imac"
    state = t / "state"
    node.mkdir(parents=True)
    state.mkdir()

    def row(wid, sha, tsha, **k):
        return {"id": wid, "sha256": sha, "thumb_sha256": tsha, "bytes": 1, "at": "2026-01-01", **k}

    enc = {w: N.encode_display(d, CFG) for w, d in SRC.items() if isinstance(d, bytes)}
    sha = {w: (media.sha256(e[0]), media.sha256(e[1])) for w, e in enc.items()}
    kept = b"r2 copy"
    catalog.append_jsonl(node / "media.jsonl", [
        row("met_1", *sha["met_1"], thumb_r2=True, cdn=True),              # 똑같이 다시 만들어진다
        row("met_2", "b" * 64, "c" * 64, thumb_r2=True, cdn=True),         # 미술관이 이미지를 바꿨다
        row("met_3", "d" * 64, "d" * 64, thumb_r2=True, cdn=True),         # 주소가 없어졌다
        row("met_4", "e" * 64, "e" * 64, thumb_r2=True, cdn=True),         # 일시 장애
        row("emu_1", *sha["emu_1"], r2=True),                              # R2 에 있다고 적혔는데 없다
        row("emu_2", media.sha256(kept), "f" * 64, r2=True)])              # R2 에 있다
    FakeR2.store = {f"att/v1/blobs/{media.sha256(kept)}.webp": kept}
    cat = {w: {"id": w, "remote_image_url": f"https://x/{w}.jpg"} for w in SRC}

    with mock.patch.object(catalog, "CATALOG", t / "catalog"), \
         mock.patch.object(catalog, "state_dir", return_value=state), \
         mock.patch.object(catalog, "load_catalog", return_value=cat), \
         mock.patch.object(N, "budget_cfg", return_value=CFG), \
         mock.patch.object(N, "R2", FakeR2), \
         mock.patch.object(N, "r2_allowance", return_value=(10**9, "")), \
         mock.patch.object(N, "vault_level", return_value=("ok", 200)), \
         mock.patch.object(N, "download_for_work", side_effect=download) as dl:
        st = N.refetch_lost("home-imac", v, 1)
        assert (st["restored"], st["changed"], st["failed"], st["left"]) == (4, 1, 2, 2), st
        assert v.has(sha["met_1"][0]) and v.has(sha["met_2"][0]) and v.has(sha["emu_1"][0]) and v.has(media.sha256(kept))
        assert (v.root / "originals/sources/met_1.jpg").read_bytes() == SRC["met_1"]
        assert {f"att/v1/blobs/{s}.webp" for s in sha["emu_1"]} <= set(FakeR2.store), "빠졌던 파일은 R2 에도 다시 올린다"
        assert f"att/v1/blobs/{sha['met_1'][0]}.webp" not in FakeR2.store, "미술관 CDN 작품의 원화는 R2 에 올리지 않는다"

        rows = list(catalog.read_jsonl(node / "media.jsonl"))
        assert len(rows) == 7 and rows[-1]["replaces"] == "b" * 64 and rows[-1]["thumb_sha256"] == "c" * 64
        assert catalog.load_media()["met_2"]["sha256"] == sha["met_2"][0], "바뀐 원화가 이전 기록을 대신한다"
        bad = json.loads((state / "refetch_failed.json").read_text(encoding="utf-8"))
        assert bad["met_3"]["n"] == 1 and bad["met_4"]["n"] == 0

        # 기관 서버가 닫혀 시도하지 못한 작품은 실패로 적지 않고 다음 회차에 바로 다시 본다
        closed = N.TransientDownload("원본 호스트 x 가 이번 실행에서 응답하지 않아 더 기다리지 않습니다")
        closed.host_down = True
        (state / "refetch_failed.json").write_text(json.dumps({**bad, "met_4": {"n": 0, "at": "2999-01-01", "why": str(closed)}}), encoding="utf-8")
        with mock.patch.object(N, "download_for_work", side_effect=closed) as d2:
            st = N.refetch_lost("home-imac", v, 1)
            assert d2.call_count == 1 and st["postponed"] == 1 and st["failed"] == 0, st
        assert "met_4" not in json.loads((state / "refetch_failed.json").read_text(encoding="utf-8"))
        (state / "refetch_failed.json").write_text(json.dumps(bad), encoding="utf-8")

        dl.reset_mock()
        assert N.refetch_lost("home-imac", v, 1)["lost"] == 2 and not dl.called, "하루 안에 실패한 작품은 다시 시도하지 않는다"
        assert N.refetch_lost("home-imac", Vault(t / "LETS_DATA_STAGING", node="imac"), 1) == {}, "외장하드가 없을 때는 아무것도 받지 않는다"

    from vault.refill_from_r2 import wanted  # noqa: E402
    names = {k[1] for k in wanted(t / "catalog")}
    assert "b" * 64 not in names and sha["met_2"][0] in names
print("사라진 원화 다시 받기 테스트 통과")
