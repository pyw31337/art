#!/usr/bin/env python3
"""원장 연결 v2 산출물 검증 — ledger/index.json · artwork/art_artist 256버킷 샤드 · 렛츠피플 브리지 · missing-queue."""
import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def search_text(v):
    return " ".join(unicodedata.normalize("NFKC", str(v or "")).lower().split())


def shard_of(v):
    h = 0
    for ch in search_text(v):
        h = (h * 31 + ord(ch)) % 256
    return f"{h:02x}"


def run_canonical_tests(gen, mq):
    # 렛츠피플의 9개 ID 접두사를 모두 허용하고 잘못된 ID 는 거부한다.
    valid = ["wd-Q5669", "p-808de9e88ded", "elite-008037a8bd96", "dart-278a1dd673",
             "na-QWA10936", "hr-ABC123", "exec-some-person", "med-doctor_1", "med_512524"]
    for pid in valid:
        assert gen.valid_people_id(pid), pid
    for pid in ["", "wd-Q0", "p-123", "med_abc", "org-123", "unknown-1", "wd-Q1\n", None]:
        assert not gen.valid_people_id(pid), pid

    old_redirects = gen.PEOPLE_REDIRECTS
    old_rows = gen.PEOPLE_ROWS
    old_ids = gen.PEOPLE_IDS
    try:
        gen.PEOPLE_REDIRECTS = {
            "p-000000000001": "p-000000000002",
            "p-000000000002": "wd-Q100",
            "wd-Q99": "wd-Q100",
            "elite-000000000001": "med_123",
        }
        assert gen.canonical_people_id("p-000000000001") == "wd-Q100"
        assert gen.canonical_people_id("wd-Q200") == "wd-Q200"
        try:
            gen.canonical_people_id("p-a", {"p-a": "p-b", "p-b": "p-a"})
        except ValueError:
            pass
        else:
            raise AssertionError("순환 리다이렉트를 허용하면 안 된다")

        qmap = {
            "artists": {"a-1": {"status": "linked", "people_id": "p-000000000001"}},
            "names": {"테스트": "Q99", "다른 테스트": "elite-000000000001", "유지": "Q200"},
            "urn": {"test": {"qid": "Q99"}},
        }
        br = {
            "by_artist_id": {
                "a-1": {"people_id": "p-000000000001", "people_url": "people/person.html?id=p-000000000001"},
                "a-2": {"people_id": "wd-Q100", "people_url": "people/person.html?id=wd-Q100"},
            },
            "by_people_id": {
                "p-000000000001": [{"id": "a-1", "count": 1}],
                "wd-Q100": [{"id": "a-2", "count": 2}],
            },
        }
        report = gen.canonicalize_existing(qmap, br)
        assert report["counts"] == {"bridge": 1, "artists": 1, "names": 2, "urn": 1}, report
        assert qmap["artists"]["a-1"]["people_id"] == "wd-Q100"
        assert qmap["names"] == {"테스트": "Q100", "다른 테스트": "med_123", "유지": "Q200"}
        assert qmap["urn"]["test"]["qid"] == "Q100"
        assert br["by_artist_id"]["a-1"]["people_url"] == "people/person.html?id=wd-Q100"
        assert list(br["by_people_id"]) == ["wd-Q100"]
        assert [x["id"] for x in br["by_people_id"]["wd-Q100"]] == ["a-2", "a-1"]
        assert not any(gen.canonicalize_existing(qmap, br)["counts"].values())

        def row(pid, name, desc):
            return [pid, name, "", "", desc]

        gen.PEOPLE_ROWS = {
            "p-000000000001": row("p-000000000001", "고은", "대한민국의 시인"),
            "wd-Q100": row("wd-Q100", "고은", "대한민국의 시인"),
            "wd-Q200": row("wd-Q200", "박두진", "대한민국의 시인"),
            "dart-278a1dd673": row("dart-278a1dd673", "박두진", "기업인"),
            "med_123": row("med_123", "근거 없음", "공인 인물"),
            "invalid id": row("invalid id", "잘못된 ID", "화가"),
        }
        by = {
            "고은": {"p-000000000001", "wd-Q100"},
            "박두진": {"wd-Q200", "dart-278a1dd673"},
            "근거 없음": {"med_123"},
            "잘못된 id": {"invalid id"},
        }
        by, labels = gen.canonicalize_name_index(by, {k: {v[1]} for k, v in gen.PEOPLE_ROWS.items()})
        gen.PEOPLE_IDS = set(gen.PEOPLE_ROWS)
        assert by["고은"] == {"wd-Q100"}
        assert "잘못된 id" not in by
        test_artists = [
            {"id": "a-1", "name": "고은", "count": 2},
            {"id": "a-2", "name": "박두진", "count": 2},
            {"id": "a-3", "name": "근거 없음", "count": 1},
            {"id": "a-4", "name": "고은", "count": 1},
        ]
        links = gen.resolve_artists(test_artists, {"a-4": {"qid": "Q99"}}, {}, {}, by, True)
        assert links["a-1"]["status"] == "linked" and links["a-1"]["people_id"] == "wd-Q100"
        assert links["a-2"]["status"] == "ambiguous" and len(links["a-2"]["candidates"]) == 2
        assert links["a-3"]["status"] == "missing" and links["a-3"]["reason"] == "name_match_unverified"
        assert links["a-4"]["people_id"] == "wd-Q100" and links["a-4"]["via"] == "artist_qid"

        def item(name, aid):
            return {
                "id": gen.queue_id("art", "person", name), "name": name, "entity_kind": "person",
                "owner": "people", "source_service": "art", "context_url": "https://example.com/art/",
                "count": 1, "status": "ambiguous", "reason": "ambiguous",
                "first_seen": "2026-12-30", "last_seen": "2026-12-30",
                "candidates": [{"id": "p-000000000001", "name": name, "description": ""},
                               {"id": "wd-Q100", "name": name, "description": ""}],
                "ext": {"artist_id": aid, "candidates_count": 2},
            }

        single = item("고은", "a-1")
        remaining = item("박두진", "a-2")
        doc = {"schema": "lets.missing_queue.v1", "service": "art", "items": []}
        out = gen.close_resolved_queue([copy.deepcopy(remaining)], [single, remaining], links, test_artists, "2026-12-31")
        byid = {x["id"]: x for x in out}
        done = byid[single["id"]]
        assert done["status"] == "resolved" and done["reason"] == "ambiguous"
        assert done["ext"]["target_id"] == "wd-Q100" and done["ext"]["resolved_at"] == "2026-12-31"
        assert done["ext"]["previous_status"] == "ambiguous" and done["first_seen"] == "2026-12-30"
        assert [c["id"] for c in done["candidates"]] == ["wd-Q100"]
        assert byid[remaining["id"]]["status"] == "ambiguous"
        doc["items"] = out
        gen.validate_missing_queue(doc)

        # 다음 빌드에서도 해결 기록이 중복 없이 유지된다.
        again = gen.close_resolved_queue([copy.deepcopy(remaining)], out, links, test_artists, "2027-01-01")
        assert again == out

        # 같은 이름의 일부만 해결되면 미해결을 유지하고, 모두 해결되면 resolved 로 바꾼다.
        group = gen.merge_queue_rows([item("고은", "a-1"), item("고은", "a-4")])
        partial_links = copy.deepcopy(links)
        partial_links["a-4"] = {"status": "missing", "reason": "not_found"}
        partial = gen.close_resolved_queue([item("고은", "a-4")], group, partial_links, test_artists, "2026-12-31")
        assert len(partial) == 1 and partial[0]["status"] == "ambiguous"
        assert partial[0]["ext"]["resolved_artists"][0]["artist_id"] == "a-1"
        full = gen.close_resolved_queue([], partial, links, test_artists, "2027-01-01")
        assert len(full) == 1 and full[0]["status"] == "resolved"
        assert {x["artist_id"] for x in full[0]["ext"]["resolved_links"]} == {"a-1", "a-4"}

        # 해결된 연결이 다시 끊기면 새 미해결 항목만 남는다.
        reopened = gen.resolve_artists([test_artists[0]], {}, {}, {}, {}, True)
        reopened["a-1"] = {"status": "missing", "reason": "not_found"}
        out2 = gen.close_resolved_queue([copy.deepcopy(single)], [done], reopened, [test_artists[0]], "2027-01-02")
        assert len(out2) == 1 and out2[0]["status"] == "ambiguous"
    finally:
        gen.PEOPLE_REDIRECTS = old_redirects
        gen.PEOPLE_ROWS = old_rows
        gen.PEOPLE_IDS = old_ids

    # 실제 브라우저 스크립트를 최소 DOM 에서 실행해 retired ID 링크로 바뀌는지 확인한다.
    if shutil.which("node"):
        subprocess.run(["node", str(ROOT / "tests" / "test_people_redirects.js")], check=True)


def main():
    idx = json.loads((ROOT / "ledger" / "index.json").read_text(encoding="utf-8"))
    assert idx["schema"] == "lets.ledger_index.v1" and idx["owner"] == "art"
    for kind, folder in (("artwork", "artwork"), ("art_artist", "artist")):
        k = idx["kinds"][kind]
        assert k["buckets"] == 256
        assert k["shard_template"] == f"ledger/name-shards/{folder}/{{shard}}.json"
        files = sorted(p.name for p in (ROOT / "ledger" / "name-shards" / folder).glob("*.json"))
        assert files == [f"{i:02x}.json" for i in range(256)], f"{kind} 샤드 수 {len(files)}"
        keys = 0
        for name in files:
            table = json.loads((ROOT / "ledger" / "name-shards" / folder / name).read_text(encoding="utf-8"))
            for key, rows in table.items():
                keys += 1
                assert shard_of(key) == name[:2], f"{kind} {key} 가 {name} 에 잘못 들어감"
                assert key == search_text(key)
                assert isinstance(rows, list) and rows
                for row in rows:
                    assert row.get("id") and row.get("label")
        assert keys == k["indexed_keys"], (kind, keys, k["indexed_keys"])
    assert idx["kinds"]["art_artist"]["landing_template"] == "art/collection.html?type=artist&id={id}"
    assert idx["kinds"]["artwork"]["landing_template"] == "art/w/{id}.html"

    bridge = json.loads((ROOT / "ledger" / "people-bridge.json").read_text(encoding="utf-8"))
    qmap = json.loads((ROOT / "data" / "people_qid_map.json").read_text(encoding="utf-8"))
    artists = qmap.get("artists") or {}
    people_pattern = qmap.get("people_id_pattern") or '^(?:wd-Q[1-9]\\d*|p-[0-9a-f]{12}|elite-[0-9a-f]{12}|dart-[0-9a-f]{10}|na-[A-Z0-9]+|hr-[A-Z0-9]+|exec-[a-z0-9-]+|med-[a-z0-9_-]+|med_[0-9]+)$'
    assert people_pattern == '^(?:wd-Q[1-9]\\d*|p-[0-9a-f]{12}|elite-[0-9a-f]{12}|dart-[0-9a-f]{10}|na-[A-Z0-9]+|hr-[A-Z0-9]+|exec-[a-z0-9-]+|med-[a-z0-9_-]+|med_[0-9]+)$', people_pattern

    def full_people_id(value):
        return "wd-" + value if re.fullmatch(r"Q[1-9]\d*", str(value)) else str(value)

    redirected = bridge.get("redirect_changes") or {}
    for old, new in redirected.items():
        assert old != new and re.fullmatch(people_pattern, new), (old, new)

    for aid, link in bridge["by_artist_id"].items():
        assert re.fullmatch(people_pattern, link["people_id"]), link
        assert link["people_id"] not in redirected, link
        assert link["people_url"] == "people/person.html?id=" + link["people_id"]
        assert aid in bridge["by_people_id"].get(link["people_id"], [])[0]["id"] or any(
            x["id"] == aid for x in bridge["by_people_id"].get(link["people_id"], []))
        if artists:
            assert artists[aid]["status"] == "linked" and artists[aid]["people_id"] == link["people_id"]
    for pid, rows in bridge["by_people_id"].items():
        for row in rows:
            assert bridge["by_artist_id"][row["id"]]["people_id"] == pid

    mapped = [v["people_id"] for v in artists.values() if v.get("people_id")]
    mapped += [full_people_id(v) for v in (qmap.get("names") or {}).values()]
    mapped += [full_people_id(v["qid"]) for v in (qmap.get("urn") or {}).values()]
    for pid in mapped + list(bridge["by_people_id"]):
        assert re.fullmatch(people_pattern, pid), pid
        assert pid not in redirected, pid

    mq = json.loads((ROOT / "data" / "missing-queue.json").read_text(encoding="utf-8"))
    assert mq["schema"] == "lets.missing_queue.v1" and mq["service"] == "art"
    assert "queue" not in mq, "이전 호환 키 queue 는 발행하지 않는다"
    required = {"id", "name", "entity_kind", "owner", "source_service", "context_url", "count",
                "status", "reason", "first_seen", "last_seen"}
    allowed = required | {"raw_id", "context_snippet", "candidates", "ext"}
    ws = re.compile("[\t\n\u000b\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+")
    ids = set()
    seen = set()
    for it in mq["items"]:
        assert required <= set(it), required - set(it)
        assert set(it) <= allowed, set(it) - allowed
        assert it["owner"] == "people" and it["entity_kind"] == "person" and it["source_service"] == "art"
        norm = ws.sub(" ", unicodedata.normalize("NFKC", it["name"]).lower()).strip(" ")
        expected = hashlib.sha1(f"art|person|{norm}".encode("utf-8")).hexdigest()[:12]
        assert re.fullmatch(r"[0-9a-f]{12}", it["id"]) and it["id"] == expected, it["name"]
        assert it["id"] not in ids, f"중복 id {it['id']}"
        ids.add(it["id"])
        assert it["status"] in {"open", "resolved", "ambiguous", "rejected"}, it["status"]
        assert it["reason"] in {"not_found", "ambiguous", "stale", "invalid"}, it["reason"]
        assert isinstance(it.get("ext"), dict)
        if it["status"] == "ambiguous":
            assert it["reason"] == "ambiguous"
        if it["status"] == "ambiguous" or it["reason"] == "ambiguous":
            assert it["status"] in {"ambiguous", "resolved"}
            assert isinstance(it.get("candidates"), list) and it["candidates"]
            assert all(isinstance(c, dict) and c.get("id") for c in it["candidates"])
        for c in it.get("candidates") or []:
            assert re.fullmatch(people_pattern, c["id"]), c
            assert c["id"] not in redirected, c
        ext = it["ext"]
        artist_ids = [x["artist_id"] for x in ext["artists"]] if ext.get("artists") else [ext["artist_id"]]
        if not ext.get("artists"):
            assert it.get("raw_id") == ext.get("qid")
        if it["status"] == "resolved":
            links = ext.get("resolved_links") or [{"artist_id": aid, "target_id": ext.get("target_id")} for aid in artist_ids]
            assert ext.get("resolved_at")
            assert set(artist_ids) <= {x["artist_id"] for x in links}
            for x in links:
                target = x.get("target_id")
                assert re.fullmatch(people_pattern, str(target or "")), it
                if artists:
                    assert artists[x["artist_id"]]["status"] == "linked"
                    assert artists[x["artist_id"]]["people_id"] == target
            continue
        for x in ext.get("resolved_artists") or []:
            if artists:
                assert artists[x["artist_id"]]["status"] == "linked"
                assert artists[x["artist_id"]]["people_id"] == x["target_id"]
        for aid in artist_ids:
            assert aid not in seen, aid
            seen.add(aid)
            if artists:
                assert artists[aid]["status"] != "linked"
    if artists and bridge.get("people_reachable"):
        assert len(seen) + len(bridge["by_artist_id"]) == len(artists)

    sys.path.insert(0, str(ROOT / "scripts"))
    import build_ledger_links as gen
    assert gen.queue_id("music", "person", "홍난파") == "21fe4f4f7392"
    assert gen.queue_id("art", "person", "\ufeff ＣLAUDE   Monet ") == gen.queue_id("art", "person", "claude monet")
    cases = [
        ({"reason": "qid_not_in_people"}, ("open", "not_found", "qid_not_in_people")),
        ({"reason": "not_found"}, ("open", "not_found", None)),
        ({"reason": "owner_shard_unavailable"}, ("open", "not_found", "owner_shard_unavailable")),
        ({"reason": "name_match_unverified", "verify": "role_mismatch"}, ("ambiguous", "ambiguous", "occupation_mismatch")),
        ({"reason": "name_match_unverified", "verify": "no_evidence"}, ("ambiguous", "ambiguous", "no_evidence")),
        ({"reason": "name_match_unverified", "verify": "birth_year_mismatch"}, ("ambiguous", "ambiguous", "birth_year_mismatch")),
        ({"reason": "qid_conflict"}, ("ambiguous", "ambiguous", "qid_conflict")),
        ({"reason": "ambiguous"}, ("ambiguous", "ambiguous", None)),
    ]
    for link, want in cases:
        st, rs, ext = gen.queue_classification(link)
        assert (st, rs, ext.get("cause")) == want, (link, st, rs, ext)
    gen.validate_missing_queue(mq)
    run_canonical_tests(gen, mq)

    js = (ROOT / "assets" / "app" / "people-link.js").read_text(encoding="utf-8")
    assert "artist_names" in js
    assert "peopleReady" in js and "data/search/exact/00.json" in js
    print(json.dumps({"linked": len(bridge["by_artist_id"]), "missing_queue": len(mq["items"]),
                      "people_ids": len(bridge["by_people_id"])}, ensure_ascii=False))
    print("ledger link tests ok")


if __name__ == "__main__":
    sys.exit(main())
