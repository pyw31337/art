#!/usr/bin/env python3
"""렛츠피플 QID 매핑(data/people_qid_map.json) 생성.

규칙
- 정확히 한 명으로 매칭되면 상세 링크용 QID 를 names 에 넣는다.
- 동명이인(같은 이름에 QID 2개 이상)이면 ambiguous 에 넣어 검색 링크로 보낸다.
- 렛츠피플에 없으면 넣지 않는다(무링크).
- URN 슬러그만 있는 대표 작가(data/lets_people_artists.json)는
  한글명·영문명이 렛츠피플 정확 일치 인덱스에서 같은 QID 로 모일 때만 urn 표에 넣는다.

출처: 렛츠피플 정확 일치 인덱스(data/search/exact/*.json, 256 버킷)와
렛츠아트 작가 데이터(artist_profiles/wiki_artists/master_artists_directory,
라이브 facets 의 표시 이름).
"""
import concurrent.futures
import datetime
import json
import pathlib
import re
import unicodedata
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PEOPLE = "https://pyw31337.github.io/people/"
FACETS = "https://pyw31337.github.io/art/data/v2/facets.json"
OUT = ROOT / "data" / "people_qid_map.json"


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(s or "")).lower()).strip()


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "letsart-people-qid-map/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def load_local(rel):
    p = ROOT / rel
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def people_index():
    """정확 일치 인덱스 전체 → (정규화 이름 → QID 집합, QID 집합)"""
    by_name, qids = {}, set()

    def bucket(i):
        return fetch_json(f"{PEOPLE}data/search/exact/{i:02x}.json")

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        for table in ex.map(bucket, range(256)):
            for key, rows in table.items():
                for row in rows:
                    pid = row[0] if row else ""
                    if isinstance(pid, str) and pid.startswith("wd-Q"):
                        by_name.setdefault(norm(key), set()).add(pid[3:])
                        qids.add(pid[3:])
    return by_name, qids


def main():
    by_name, people_qids = people_index()
    print(f"people exact names={len(by_name)} qids={len(people_qids)}")

    local_qid_by_name = {}   # 정규화 이름 → 로컬 데이터가 아는 QID 집합
    candidate_names = set()  # 표시될 수 있는 인물 이름(정규화)

    def add(name, qid=None):
        key = norm(name)
        if not key or len(key) > 60:
            return
        candidate_names.add(key)
        if qid:
            local_qid_by_name.setdefault(key, set()).add(qid)

    profiles = load_local("data/enrich/artist_profiles.json") or {}
    qid_by_artist_id = {}
    for aid, p in profiles.items():
        if not isinstance(p, dict):
            continue
        qid = p.get("qid")
        if qid:
            qid_by_artist_id[aid] = qid
        add(p.get("ko_title"), qid)
        add(p.get("en_title"), qid)

    wiki = load_local("data/enrich/wiki_artists.json") or {}
    for aid, w in wiki.items():
        if not isinstance(w, dict):
            continue
        for lang in ("ko", "en"):
            entry = w.get(lang)
            if isinstance(entry, dict):
                add(entry.get("title"), qid_by_artist_id.get(aid))

    def walk_directory(node):
        if isinstance(node, dict):
            qid = qid_by_artist_id.get(node.get("id"))
            for field in ("name_kr", "name_en", "name", "name_orig"):
                if node.get(field):
                    add(node[field], qid)
            for v in node.values():
                walk_directory(v)
        elif isinstance(node, list):
            for v in node:
                walk_directory(v)

    walk_directory(load_local("data/master_artists_directory.json"))

    masters_doc = load_local("data/lets_people_artists.json") or {}
    masters = masters_doc.get("featured_masters", []) if isinstance(masters_doc, dict) else []
    for m in masters:
        add(m.get("name_kr"))
        add(m.get("name_en"))
        add(m.get("name_orig"))

    try:
        facets = fetch_json(FACETS)
        for a in facets.get("artists", []):
            add(a.get("name"))
            add(a.get("name_en"))
        print(f"facets artists={len(facets.get('artists', []))}")
    except Exception as e:  # 라이브 패싯이 없어도 로컬 데이터로 만든다
        print(f"facets fetch skipped: {e}")

    names, ambiguous, missing = {}, [], 0
    for key in sorted(candidate_names):
        found = by_name.get(key, set())
        local = local_qid_by_name.get(key, set())
        if len(found) > 1 or (len(found) == 1 and local and not (found & local)):
            ambiguous.append(key)          # 동명이인 → 검색
        elif len(found) == 1:
            names[key] = next(iter(found))  # 정확히 한 명 → 상세
        else:
            missing += 1                    # 없음 → 무링크

    urn = {}
    for m in masters:
        slug = str(m.get("urn", "")).split(":")[-1]
        if not slug:
            continue
        kr = by_name.get(norm(m.get("name_kr")), set())
        en = by_name.get(norm(m.get("name_en")), set())
        both = (kr & en) if kr and en else (kr or en)
        if len(both) == 1:
            qid = next(iter(both))
            urn[slug] = {"urn": m.get("urn"), "qid": qid,
                         "name_kr": m.get("name_kr"), "name_en": m.get("name_en")}
        else:
            print(f"urn unresolved: {slug} kr={sorted(kr)} en={sorted(en)}")

    doc = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "source": PEOPLE + "data/search/exact/",
        "rule": "names=정확히 한 명(상세), ambiguous=동명이인(검색), 없음=무링크",
        "urn": urn,
        "names": names,
        "ambiguous": ambiguous,
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
                   encoding="utf-8")
    print(f"urn={len(urn)}/{len(masters)} names={len(names)} ambiguous={len(ambiguous)} missing={missing}")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
