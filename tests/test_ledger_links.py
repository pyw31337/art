#!/usr/bin/env python3
"""원장 연결 v2 산출물 검증 — ledger/index.json · artwork/art_artist 256버킷 샤드 · 렛츠피플 브리지 · missing-queue."""
import hashlib
import json
import re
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
    for aid, link in bridge["by_artist_id"].items():
        assert re.match(r"^(wd-Q[1-9]\d*|p-[0-9a-f]{12}|[a-z]+-[0-9a-z]+)$", link["people_id"])
        assert aid in bridge["by_people_id"].get(link["people_id"], [])[0]["id"] or any(
            x["id"] == aid for x in bridge["by_people_id"].get(link["people_id"], []))
        if artists:
            assert artists[aid]["status"] == "linked" and artists[aid]["people_id"] == link["people_id"]
    for pid, rows in bridge["by_people_id"].items():
        for row in rows:
            assert bridge["by_artist_id"][row["id"]]["people_id"] == pid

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
        if it["status"] == "ambiguous" or it["reason"] == "ambiguous":
            assert it["status"] == it["reason"] == "ambiguous"
            assert isinstance(it.get("candidates"), list) and it["candidates"]
            assert all(isinstance(c, dict) and c.get("id") for c in it["candidates"])
        ext = it["ext"]
        artist_ids = [x["artist_id"] for x in ext["artists"]] if ext.get("artists") else [ext["artist_id"]]
        if not ext.get("artists"):
            assert it.get("raw_id") == ext.get("qid")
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

    js = (ROOT / "assets" / "app" / "people-link.js").read_text(encoding="utf-8")
    assert "artist_names" in js
    assert "peopleReady" in js and "data/search/exact/00.json" in js
    print(json.dumps({"linked": len(bridge["by_artist_id"]), "missing_queue": len(mq["items"]),
                      "people_ids": len(bridge["by_people_id"])}, ensure_ascii=False))
    print("ledger link tests ok")


if __name__ == "__main__":
    sys.exit(main())
