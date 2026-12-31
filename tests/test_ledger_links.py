#!/usr/bin/env python3
"""원장 연결 v2 산출물 검증 — ledger/index.json · artwork/art_artist 256버킷 샤드 · 렛츠피플 브리지 · missing-queue."""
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
    required = {"name", "entity_kind", "owner", "source_service", "context_url", "count", "first_seen", "last_seen"}
    seen = set()
    for it in mq["items"]:
        assert required <= set(it), required - set(it)
        assert it["owner"] == "people" and it["entity_kind"] == "person" and it["source_service"] == "art"
        assert it["raw_id"] not in seen
        seen.add(it["raw_id"])
        if artists:
            assert artists[it["raw_id"]]["status"] != "linked"
    for it in mq["items"]:
        if it.get("reason") in ("ambiguous", "name_match_unverified", "qid_conflict"):
            assert it.get("candidates"), it["raw_id"]
        if it.get("reason") == "ambiguous":
            assert it.get("status") == "ambiguous"
    if artists and bridge.get("people_reachable"):
        assert len(seen) + len(bridge["by_artist_id"]) == len(artists)

    js = (ROOT / "assets" / "app" / "people-link.js").read_text(encoding="utf-8")
    assert "artist_names" in js
    assert "peopleReady" in js and "data/search/exact/00.json" in js
    print(json.dumps({"linked": len(bridge["by_artist_id"]), "missing_queue": len(mq["items"]),
                      "people_ids": len(bridge["by_people_id"])}, ensure_ascii=False))
    print("ledger link tests ok")


if __name__ == "__main__":
    sys.exit(main())
