#!/usr/bin/env python3
"""렛츠피플 장애 시 마지막 연결 유지와 resolved 항목 30일 정리 검증."""
import contextlib
import copy
import datetime
import io
import json
import sys
import tempfile
import time
import urllib.error
from collections import defaultdict
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_ledger_links as gen


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def main():
    start = time.time()
    map_src = ROOT / "data" / "people_qid_map.json"
    queue_src = ROOT / "data" / "missing-queue.json"
    saved_map = load(map_src)
    expected = {aid: v["people_id"] for aid, v in saved_map["artists"].items() if v.get("status") == "linked"}
    assert expected, "저장된 연결이 있어야 한다"
    current_bridge = load(ROOT / "ledger" / "people-bridge.json") if (ROOT / "ledger" / "people-bridge.json").exists() else None

    index = {"kinds": {"person": {
        "id_pattern": gen.DEFAULT_PEOPLE_ID_PATTERN,
        "redirects": "data/profile-aliases/{shard}.json",
    }}}

    def run(tmp, scenario, full=False):
        name = scenario
        out = tmp / name / "ledger"
        assert not out.exists(), "배포처럼 ledger 폴더가 없는 상태에서 시작한다"
        mp = tmp / name / "people_qid_map.json"
        qp = tmp / name / "missing-queue.json"
        mp.parent.mkdir(parents=True)
        mp.write_bytes(map_src.read_bytes())
        q = load(queue_src)

        now = datetime.datetime.now(gen.KST)
        resolved = [it for it in q["items"] if it.get("status") == "resolved"]
        # 장애와 정상 빌드 모두에서 오래된 항목의 처리를 확인한다.
        old_ids = set()
        if resolved:
            resolved[0]["ext"]["resolved_at"] = (now - datetime.timedelta(days=31)).isoformat(timespec="seconds")
            old_ids.add(resolved[0]["id"])
        if len(resolved) > 1:
            resolved[1]["ext"]["resolved_at"] = (now - datetime.timedelta(days=29)).isoformat(timespec="seconds")
        dump(qp, q)
        before_map = mp.read_bytes()
        before_q = copy.deepcopy(q)

        # 모든 연결 ID 에 리다이렉트가 있더라도 장애 시에는 적용하지 않아야 한다.
        redirects = {pid: "wd-Q999999999" for pid in expected.values()}

        def urlopen(req, timeout=60):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if scenario == "network":
                raise urllib.error.URLError("테스트: 네트워크 차단")
            if scenario == "cycle" and "/people/data/profile-aliases/" in url:
                data = {"wd-Q888888": "wd-Q888888"} if url.endswith("/00.json") else {}
                # 이름 샤드의 ID 에 순환을 만든다.
                if url.endswith("/00.json"):
                    data = {"wd-Q1": "wd-Q1"}
                return Response(json.dumps(data).encode())
            if url.endswith("/people/ledger/index.json") and scenario != "index404":
                return Response(json.dumps(index).encode())
            if "/people/data/search/exact/" in url and scenario != "shards404":
                return Response(json.dumps({"테스트": [["wd-Q1", "테스트", "", "", "화가"]]}).encode())
            if "/people/data/profile-aliases/" in url and scenario != "redirects404":
                return Response(json.dumps(redirects).encode())
            if scenario == "cycle" and "/people/data/profile-aliases/00.json" in url:
                return Response(json.dumps({"p-000000000001": "p-000000000001"}).encode())
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

        argv = ["build_ledger_links.py", "--out", str(out), "--map-out", str(mp), "--missing-out", str(qp)]
        err, stdout = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv", argv))
            stack.enter_context(mock.patch.object(gen.urllib.request, "urlopen", side_effect=urlopen))
            if not full:
                stack.enter_context(mock.patch.object(gen, "load_works", return_value={}))
            if scenario == "success":
                # 저장된 큐의 후보와 세부 사유를 복원해 정상 빌드의 재분류 결과를 흉내 낸다.
                def fake_resolve_full(artists, profiles, overrides, qmap, by_name, people_ok):
                    result = gen.restore_saved_links(artists, profiles, overrides, saved_map)
                    for it in before_q["items"]:
                        if it.get("status") == "resolved":
                            continue
                        ext = it.get("ext") or {}
                        details = ext.get("artists") or [{
                            "artist_id": ext.get("artist_id"), "status": it["status"],
                            "reason": it["reason"], "cause": ext.get("cause"),
                        }]
                        for d in details:
                            aid = d.get("artist_id")
                            if aid not in result or result[aid].get("status") == "linked":
                                continue
                            v = result[aid]
                            cause = d.get("cause")
                            if v.get("reason") in ("name_match_unverified",):
                                v["verify"] = "role_mismatch" if cause == "occupation_mismatch" else cause
                            if it.get("candidates"):
                                v["candidates"] = copy.deepcopy(it["candidates"])
                    return result

                by_name = defaultdict(set, {"테스트": {"wd-Q1"}})
                stack.enter_context(mock.patch.object(gen, "load_people_metadata", return_value={
                    "id_pattern": gen.DEFAULT_PEOPLE_ID_PATTERN,
                    "redirects_template": "data/profile-aliases/{shard}.json",
                    "redirects": {},
                }))
                stack.enter_context(mock.patch.object(gen, "people_index", return_value=(by_name, {"wd-Q1": {"테스트"}}, True)))
                stack.enter_context(mock.patch.object(gen, "resolve_artists", side_effect=fake_resolve_full))
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(stdout):
                code = gen.main()

        assert code == 0, (scenario, code, err.getvalue())
        bridge = load(out / "people-bridge.json")
        idx = load(out / "index.json")
        after_q = load(qp)
        actual = {aid: v["people_id"] for aid, v in bridge["by_artist_id"].items()}
        assert actual == expected, (scenario, len(actual), len(expected))
        shard_links = {}
        files = list((out / "name-shards" / "artist").glob("*.json"))
        assert len(files) == 256
        for f in files:
            for rows in load(f).values():
                for row in rows:
                    if row.get("people_id"):
                        shard_links.setdefault(row["id"], set()).add(row["people_id"])
        assert shard_links, scenario
        for aid, pids in shard_links.items():
            assert pids == {expected[aid]}, (scenario, aid, pids)
        for v in bridge["by_artist_id"].values():
            assert v["people_id"] in bridge["by_people_id"]

        if scenario != "success":
            assert mp.read_bytes() == before_map, f"{scenario}: 매핑 파일이 바뀌었다"
            assert after_q["items"] == before_q["items"], f"{scenario}: 큐 항목이 바뀌었다"
            assert "::warning::" in err.getvalue(), err.getvalue()
            assert idx["bridges"]["people"]["people_reachable"] is False
            assert idx["bridges"]["people"]["linked_artists"] == len(expected)
            assert bridge["people_reachable"] is False
            assert after_q["people_ledger_reachable"] is False
            for doc in (idx, bridge, after_q):
                sync = doc["ext"]["people_sync"]
                assert sync["status"] == "preserved" and sync["warnings"], (scenario, sync)
            assert bridge["redirect_changes"] == {}
            if current_bridge and current_bridge.get("people_reachable"):
                assert bridge["by_artist_id"] == current_bridge["by_artist_id"], scenario
                assert bridge["by_people_id"] == current_bridge["by_people_id"], scenario
            wanted = {
                "network": "owner_ledger_or_redirects_unavailable",
                "index404": "owner_ledger_or_redirects_unavailable",
                "redirects404": "owner_ledger_or_redirects_unavailable",
                "shards404": "owner_name_shards_unavailable",
                "cycle": "owner_redirects_invalid",
            }[scenario]
            assert idx["ext"]["people_sync"]["warnings"][0]["code"] == wanted
        else:
            assert idx["ext"]["people_sync"]["status"] == "ok"
            assert idx["ext"]["people_sync"]["warnings"] == []
            assert after_q["ext"]["people_sync"]["status"] == "ok"
            assert after_q["people_ledger_reachable"] is True
            remaining = {it["id"] for it in after_q["items"]}
            assert not (old_ids & remaining), "30일이 지난 resolved 항목이 남아 있다"
            if len(resolved) > 1:
                assert resolved[1]["id"] in remaining, "30일이 지나지 않은 항목을 지우면 안 된다"
        print(f"{scenario}: ok — 연결 {len(actual)}명, 큐 {len(after_q['items'])}건")

    with tempfile.TemporaryDirectory(prefix="ledger-fallback-") as d:
        tmp = Path(d)
        for i, scenario in enumerate(["network", "index404", "shards404", "redirects404", "cycle", "success"]):
            gen.PEOPLE_ROWS.clear()
            run(tmp, scenario, full=(i == 0))

    now = datetime.datetime(2027, 2, 1, 12, 0, tzinfo=gen.KST)

    def item(status, value=None):
        return {"status": status, "ext": {} if value is None else {"resolved_at": value}}

    entries = [
        item("resolved", (now - datetime.timedelta(days=30, seconds=1)).isoformat()),
        item("resolved", (now - datetime.timedelta(days=30)).isoformat()),
        item("resolved", (now - datetime.timedelta(days=29)).isoformat()),
        item("resolved", "2026-12-31"),
        item("resolved", "2027-01-03"),
        item("open", "2020-01-01"),
        item("ambiguous", "2020-01-01"),
        item("rejected", "2020-01-01"),
    ]
    kept, removed = gen.prune_resolved_queue(entries, now)
    assert removed == 2, removed
    assert kept == [entries[i] for i in (1, 2, 4, 5, 6, 7)]
    with contextlib.redirect_stderr(io.StringIO()) as err:
        kept, removed = gen.prune_resolved_queue([item("resolved"), item("resolved", "invalid")], now)
    assert removed == 0 and len(kept) == 2 and "::warning::" in err.getvalue()
    print(f"ledger fallback tests ok ({time.time() - start:.1f}s)")


if __name__ == "__main__":
    main()
