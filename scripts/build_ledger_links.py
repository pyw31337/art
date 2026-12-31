#!/usr/bin/env python3
"""렛츠아트 원장 연결 v2 생성기.

발행물
- ledger/index.json                         원장 메타 인덱스 (lets.ledger_index.v1)
- ledger/name-shards/artwork/{hh}.json      작품 제목 → 작품 ID (256 버킷)
- ledger/name-shards/artist/{hh}.json       작가 이름 → 작가 ID (256 버킷, 렛츠피플 QID 브리지 포함)
- ledger/people-bridge.json                 렛츠피플(wd-Q…) ↔ 렛츠아트 작가(a-…) 양방향 브리지
- data/people_qid_map.json                  기존 화면용 매핑에 artists(작가ID → 연결 상태) 추가
- data/missing-queue.json                   렛츠피플에 연결되지 않은 작가 (lets.missing_queue.v1)

입력: 빌드 산출물 data/v2/facets.json · data/v2/works/*.json (scripts/build_site_data.py 이후 실행),
      data/enrich/artist_profiles.json, config/artist_qid_overrides.json, 기존 data/people_qid_map.json,
      렛츠피플 정적 정확 일치 샤드 people/data/search/exact/{hh}.json (D1 호출 없음).

해시 규칙: NFKC → 소문자 → 연속 공백 1칸 → h = (h * 31 + codePoint) % 256 → 2자리 소문자 16진수.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import datetime
import hashlib
import html
import json
import re
import sys
import unicodedata
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

KST = datetime.timezone(datetime.timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BASE = "https://pyw31337.github.io/"
PEOPLE_EXACT = BASE + "people/data/search/exact/{shard}.json"
HASH_RULE = "NFKC -> lowercase -> collapse whitespace; h = (h * 31 + codePoint) % 256; 2-digit lowercase hex"
WD = re.compile(r"^Q[1-9]\d*$")
PEOPLE_ROWS: dict[str, list[Any]] = {}


def clean(value: Any) -> str:
    return " ".join(html.unescape(str(value or "")).split())


def search_text(value: Any) -> str:
    s = unicodedata.normalize("NFKC", clean(value)).lower().strip()
    return " ".join(s.split())


def shard_of(value: Any) -> str:
    h = 0
    for ch in search_text(value):
        h = (h * 31 + ord(ch)) % 256
    return f"{h:02x}"


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def fetch_json(url: str, timeout: int = 60) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "letsart-ledger/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def people_index(cache: Path | None) -> tuple[dict[str, set[str]], dict[str, set[str]], bool]:
    """렛츠피플 정확 일치 샤드 → (정규화 이름 → wd-Q ID 집합, wd-Q ID → 표시 이름)."""
    tables: list[Any] = []
    if cache and cache.exists():
        tables = load_json(cache, [])
    if not tables:
        def bucket(i: int) -> Any:
            return fetch_json(PEOPLE_EXACT.format(shard=f"{i:02x}"))
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
                tables = list(ex.map(bucket, range(256)))
        except Exception as e:  # 렛츠피플 샤드를 못 읽으면 연결 판정을 보류한다
            print(f"people exact shards unavailable: {e}", file=sys.stderr)
            return {}, {}, False
        if cache:
            cache.write_text(json.dumps(tables, ensure_ascii=False), encoding="utf-8")
    if isinstance(tables, dict):
        tables = list(tables.values())
    by_name: dict[str, set[str]] = defaultdict(set)
    labels: dict[str, set[str]] = defaultdict(set)
    for table in tables:
        if not isinstance(table, dict):
            continue
        for key, rows in table.items():
            for row in rows or []:
                pid = row[0] if isinstance(row, list) and row else (row.get("id") if isinstance(row, dict) else "")
                # v3: wd-Q… 뿐 아니라 p-… 등 렛츠피플 이름 샤드의 모든 인물 ID 를 받는다
                if isinstance(pid, str) and pid and isinstance(row, list):
                    by_name[search_text(key)].add(pid)
                    if len(row) > 1 and row[1]:
                        labels[pid].add(str(row[1]))
                    PEOPLE_ROWS.setdefault(pid, row)
    return by_name, labels, bool(by_name)


def add_entry(buckets, key_raw: str, entry: dict[str, Any], cap: int) -> None:
    k = search_text(key_raw)
    if not k or len(k) > 200:
        return
    arr = buckets[shard_of(k)][k]
    if any(x.get("id") == entry.get("id") for x in arr):
        return
    if len(arr) < cap:
        arr.append(entry)


def write_shards(out_dir: Path, kind: str, buckets) -> int:
    target = out_dir / "name-shards" / kind
    target.mkdir(parents=True, exist_ok=True)
    keys_total = 0
    for hex_id in (f"{i:02x}" for i in range(256)):
        clean_map = {k: v for k, v in sorted(buckets[hex_id].items())}
        keys_total += len(clean_map)
        (target / f"{hex_id}.json").write_text(
            json.dumps(clean_map, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
    return keys_total


def new_buckets():
    return {f"{i:02x}": defaultdict(list) for i in range(256)}


def load_works() -> dict[str, dict[str, Any]]:
    works: dict[str, dict[str, Any]] = {}
    for f in sorted((DATA / "v2" / "works").glob("*.json")):
        doc = load_json(f, {})
        rows = doc.values() if isinstance(doc, dict) else doc
        for w in rows or []:
            if isinstance(w, dict) and w.get("id"):
                works.setdefault(str(w["id"]), w)
    return works


def build_artwork_shards(works: dict[str, dict[str, Any]], include_photos: bool):
    buckets = new_buckets()
    count = 0
    for wid, w in works.items():
        if not include_photos and w.get("source") == "photo":
            continue
        if not (ROOT / "w" / f"{wid}.html").exists():
            continue
        title = clean(w.get("title"))
        if not title:
            continue
        count += 1
        artist = clean(w.get("artist"))
        entry: dict[str, Any] = {"id": wid, "label": title}
        if artist:
            entry["hint"] = artist
        keys = [title]
        for alt in (w.get("title_en"), w.get("title_ko_ref")):
            alt = clean(alt)
            if alt and search_text(alt) not in {search_text(k) for k in keys}:
                keys.append(alt)
        if len(keys) > 1:
            entry["aliases"] = keys[1:]
        for k in keys:
            add_entry(buckets, k, entry, cap=12)
    return buckets, count


def artist_url(aid: str) -> str:
    return f"art/collection.html?type=artist&id={aid}"


POSITIVE_ROLE = re.compile(
    r"화가|화백|조각가|서예|서화가|사진가|사진작가|판화가|미술|예술|도예|공예|만화가|삽화가|일러스트|건축가|디자이너|"
    r"시인|소설가|문학|문인|작가|저술|극작가|수필|평론가|역사학자|학자|교육자|출판"
)
# 강한 불일치: 미술·문학과 무관한 직업이면 작가·시인 같은 말이 같이 있어도 연결하지 않는다
STRONG_NEGATIVE_ROLE = re.compile(
    r"배우|탤런트|모델|야구|축구|농구|배구|골프|선수|군인|장교|정치인|대통령|의원|국회의원|장관|외교관|"
    r"가수|성우|아이돌|기업인|사업가|경영인|아나운서|코미디|개그|레이싱|유튜버"
)
# 약한 불일치: 언론인 등은 작가·문학 근거가 함께 있으면 그 근거를 따른다
WEAK_NEGATIVE_ROLE = re.compile(r"언론인|방송인|공무원|법조|변호사|검사|판사|의사")
YEAR = r"(\d{3,4})"


def artist_years(life: str) -> tuple[int | None, int | None, bool]:
    """작가 life 문자열 → (출생, 사망, 활동기 여부). '활동기 1771년 ~ 1827년' 은 활동기로 본다."""
    s = clean(life)
    if not s:
        return None, None, False
    active = s.startswith("활동기")
    m = re.search(YEAR + r"\s*년?\s*[~\-–]\s*" + YEAR + r"?", s)
    if m:
        b = int(m.group(1))
        d = int(m.group(2)) if m.group(2) else None
        return b, d, active
    m = re.search(YEAR, s)
    return (int(m.group(1)) if m else None), None, active


def people_years(row: list[Any]) -> tuple[int | None, int | None]:
    birth = None
    death = None
    if len(row) > 9 and str(row[9]).strip()[:4].isdigit():
        birth = int(str(row[9]).strip()[:4])
    desc = " ".join(str(x) for x in [row[4] if len(row) > 4 else "", row[14] if len(row) > 14 else ""])
    m = re.search(r"\(?" + YEAR + r"\s*[-–~]\s*" + YEAR + r"\)?", desc)
    if m:
        birth = birth or int(m.group(1))
        death = int(m.group(2))
    else:
        m = re.search(r"\(" + YEAR + r"\s*[-–~]\s*\)", desc)
        if m:
            birth = birth or int(m.group(1))
    return birth, death


def people_desc(row: list[Any]) -> str:
    parts = [str(row[4]) if len(row) > 4 and row[4] else "", str(row[14]) if len(row) > 14 and row[14] else ""]
    if len(row) > 13 and isinstance(row[13], list):
        parts += [str(x) for x in row[13]]
    return " · ".join(dict.fromkeys(p for p in parts if p))


def candidate_view(pid: str) -> dict[str, Any]:
    row = PEOPLE_ROWS.get(pid) or [pid]
    return {"id": pid, "name": str(row[1]) if len(row) > 1 else "", "description": people_desc(row)[:160] if len(row) > 1 else ""}


def verify_name_match(artist: dict[str, Any], pid: str) -> tuple[bool, str]:
    """이름이 한 명과만 같을 때 같은 사람이라는 근거가 있는지 판정한다."""
    row = PEOPLE_ROWS.get(pid)
    if not row:
        return False, "no_candidate_detail"
    a_birth, a_death, active = artist_years(artist.get("life") or "")
    p_birth, p_death = people_years(row)
    desc = people_desc(row)
    if not active and a_birth and p_birth:
        if abs(a_birth - p_birth) <= 1 and (not a_death or not p_death or abs(a_death - p_death) <= 1):
            return True, "birth_year_match"
        # 사망년이 같고 출생년 차이가 2년 이내면 원천별 표기 차이로 보고 같은 사람으로 본다
        if a_death and p_death and a_death == p_death and abs(a_birth - p_birth) <= 2:
            return True, "death_year_match"
        return False, "birth_year_mismatch"
    if active and a_birth and p_birth and p_death:
        # 활동기는 출생 이후·사망 이전이어야 한다
        if p_birth <= a_birth and (not a_death or a_death <= p_death + 1):
            if POSITIVE_ROLE.search(desc) and not STRONG_NEGATIVE_ROLE.search(desc):
                return True, "active_period_within_life+role"
    if STRONG_NEGATIVE_ROLE.search(desc):
        return False, "role_mismatch"
    if WEAK_NEGATIVE_ROLE.search(desc) and not POSITIVE_ROLE.search(desc):
        return False, "role_mismatch"
    if POSITIVE_ROLE.search(desc):
        return True, "role_match"
    return False, "no_evidence"


def resolve_artists(artists, profiles, overrides, qmap, by_name, people_ok):
    """작가별 렛츠피플 연결 판정 (v3).

    1. 작가 Wikidata QID 가 렛츠피플에 있으면 연결 (via=artist_qid)
    2. 아니면 한글명·영문명으로 렛츠피플 이름 샤드를 조회한다(p-… 포함).
       - 후보 2명 이상 → ambiguous (연결 안 함)
       - 후보 1명 → 생몰년 또는 직업·설명이 미술·예술·문헌 저자와 맞을 때만 연결,
         근거가 없거나 어긋나면 name_match_unverified
    """
    out: dict[str, dict[str, Any]] = {}
    for a in artists:
        aid = a["id"]
        keys = [search_text(a.get("name")), search_text(a.get("name_en"))]
        keys = [k for k in dict.fromkeys(keys) if k]
        prof = profiles.get(aid) if isinstance(profiles.get(aid), dict) else {}
        qid = overrides[aid] if aid in overrides else (prof or {}).get("qid")
        qid = qid if isinstance(qid, str) and WD.match(qid) else None
        blocked = aid in overrides and not overrides[aid]
        res: dict[str, Any] = {"status": "missing", "reason": "not_found"}
        if qid:
            res["qid"] = "wd-" + qid
        if not people_ok:
            out[aid] = {**res, "reason": "owner_shard_unavailable"}
            continue
        if qid and ("wd-" + qid) in PEOPLE_IDS:
            out[aid] = {"status": "linked", "people_id": "wd-" + qid, "via": "artist_qid"}
            continue
        found: set[str] = set()
        for k in keys:
            found |= by_name.get(k, set())
        if len(found) > 1:
            out[aid] = {**res, "status": "ambiguous", "reason": "ambiguous",
                        "candidates": [candidate_view(p) for p in sorted(found)]}
            continue
        if len(found) == 1 and not blocked:
            pid = next(iter(found))
            if qid and pid.startswith("wd-Q") and pid != "wd-" + qid:
                out[aid] = {**res, "reason": "qid_conflict", "candidates": [candidate_view(pid)]}
                continue
            ok, why = verify_name_match(a, pid)
            if ok:
                via = "people_name_shard_p" if pid.startswith("p-") else "people_name_shard"
                out[aid] = {"status": "linked", "people_id": pid, "via": via, "evidence": why}
            else:
                out[aid] = {**res, "reason": "name_match_unverified", "verify": why,
                            "candidates": [candidate_view(pid)]}
            continue
        if qid:
            res["reason"] = "qid_not_in_people"
        out[aid] = res
    return out


QUEUE_STATUSES = {"open", "resolved", "ambiguous", "rejected"}
QUEUE_REASONS = {"not_found", "ambiguous", "stale", "invalid"}
QUEUE_FIELDS = {"id", "name", "entity_kind", "owner", "source_service", "context_url", "count",
                "first_seen", "last_seen", "context_snippet", "raw_id", "status", "reason", "candidates", "ext"}
# 계약 3.1.1: JavaScript 공백 집합과 동일 (U+FEFF 포함, U+0085 제외)
QUEUE_WS = re.compile("[\t\n\u000b\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+")


def queue_name(name: Any) -> str:
    t = unicodedata.normalize("NFKC", "" if name is None else str(name)).lower()
    return QUEUE_WS.sub(" ", t).strip(" ")


def queue_id(service: str, kind: str, name: str) -> str:
    return hashlib.sha1(f"{service}|{kind}|{queue_name(name)}".encode("utf-8")).hexdigest()[:12]


def queue_classification(link: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    cause = link.get("reason") or "not_found"
    if cause == "not_found":
        return "open", "not_found", {}
    if cause in ("qid_not_in_people", "owner_shard_unavailable"):
        return "open", "not_found", {"cause": cause}
    if cause == "ambiguous":
        return "ambiguous", "ambiguous", {}
    if cause == "qid_conflict":
        return "ambiguous", "ambiguous", {"cause": "qid_conflict"}
    if cause == "name_match_unverified":
        detail = link.get("verify") or cause
        if detail == "role_mismatch":
            detail = "occupation_mismatch"
        return "ambiguous", "ambiguous", {"cause": detail}
    raise ValueError(f"알 수 없는 미해결 원인: {cause}")


def queue_artist_ids(it: dict[str, Any]) -> list[str]:
    ext = it.get("ext") if isinstance(it.get("ext"), dict) else {}
    if ext.get("artists"):
        return [str(a["artist_id"]) for a in ext["artists"]]
    if ext.get("artist_id"):
        return [str(ext["artist_id"])]
    # 이전 형식: raw_id 에 렛츠아트 작가 ID 를 기록했다
    raw = str(it.get("raw_id") or "")
    return [raw] if raw.startswith("a-") else []


def merge_queue_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in sorted(rows, key=lambda x: (-x["count"], x["name"])):
        groups[row["id"]].append(row)
    out = []
    for group in groups.values():
        first = group[0]
        if len({(r["source_service"], r["entity_kind"], queue_name(r["name"])) for r in group}) > 1:
            raise ValueError(f"서로 다른 이름의 missing-queue id 충돌: {first['id']}")
        if len(group) > 1:
            merged = copy.deepcopy(first)
            merged["count"] = sum(r["count"] for r in group)
            merged["first_seen"] = min(r["first_seen"] for r in group)
            merged["last_seen"] = max(r["last_seen"] for r in group)
            cands = []
            for r in group:
                for c in r.get("candidates") or []:
                    if not any(x.get("id") == c.get("id") for x in cands):
                        cands.append(copy.deepcopy(c))
            ambiguous = [r for r in group if r["status"] == "ambiguous"]
            if ambiguous:
                merged["status"] = "ambiguous"
                merged["reason"] = "ambiguous"
                cause = ambiguous[0]["ext"].get("cause")
                merged["ext"].pop("cause", None)
                if cause:
                    merged["ext"]["cause"] = cause
            if cands or ambiguous:
                merged["candidates"] = cands
            details = []
            for r in group:
                d = {"artist_id": r["ext"]["artist_id"], "context_url": r["context_url"],
                     "count": r["count"], "status": r["status"], "reason": r["reason"]}
                if r.get("raw_id"):
                    d["raw_id"] = r["raw_id"]
                if r["ext"].get("cause"):
                    d["cause"] = r["ext"]["cause"]
                details.append(d)
            merged["ext"]["artists"] = details
            first = merged
        out.append(first)
    return sorted(out, key=lambda x: (-x["count"], x["name"]))


def validate_missing_queue(doc: dict[str, Any]) -> None:
    if doc.get("schema") != "lets.missing_queue.v1" or doc.get("service") != "art":
        raise ValueError("missing-queue 헤더가 규격과 다르다")
    if "queue" in doc:
        raise ValueError("missing-queue 에 이전 호환 키 queue 가 남아 있다")
    required = {"id", "name", "entity_kind", "owner", "source_service", "context_url", "count",
                "status", "reason", "first_seen", "last_seen"}
    seen = set()
    for it in doc.get("items", []):
        missing = required - set(it)
        extra = set(it) - QUEUE_FIELDS
        if missing or extra:
            raise ValueError(f"missing-queue 필드 오류: missing={sorted(missing)} extra={sorted(extra)}")
        qid = it["id"]
        if not isinstance(qid, str) or not re.fullmatch(r"[0-9a-f]{12}", qid):
            raise ValueError(f"missing-queue id 형식 오류: {qid}")
        if qid != queue_id(it["source_service"], it["entity_kind"], it["name"]):
            raise ValueError(f"missing-queue id 계산값 불일치: {it['name']}")
        if qid in seen:
            raise ValueError(f"missing-queue id 중복: {qid} {it['name']}")
        seen.add(qid)
        if it["status"] not in QUEUE_STATUSES:
            raise ValueError(f"허용되지 않은 status: {it['status']}")
        if it["reason"] not in QUEUE_REASONS:
            raise ValueError(f"허용되지 않은 reason: {it['reason']}")
        if "ext" in it and not isinstance(it["ext"], dict):
            raise ValueError(f"ext 는 객체여야 한다: {it['name']}")
        if it["status"] == "ambiguous" or it["reason"] == "ambiguous":
            cands = it.get("candidates")
            if not isinstance(cands, list) or not all(isinstance(c, dict) and c.get("id") for c in cands):
                raise ValueError(f"모호한 항목에 candidates 가 없다: {it['name']}")


PEOPLE_IDS: set[str] = set()
PEOPLE_ROWS: dict[str, list[Any]] = {}


def main() -> int:
    global PEOPLE_IDS
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "ledger"))
    ap.add_argument("--missing-out", default=str(DATA / "missing-queue.json"))
    ap.add_argument("--map-out", default=str(DATA / "people_qid_map.json"))
    ap.add_argument("--people-cache", default="", help="렛츠피플 exact 샤드 캐시 파일(선택)")
    ap.add_argument("--include-photos", action="store_true", help="사진 아카이브(source=photo)도 artwork 샤드에 넣는다")
    args = ap.parse_args()

    now = datetime.datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    out_dir = Path(args.out)

    facets = load_json(DATA / "v2" / "facets.json", {}) or {}
    artists = [a for a in facets.get("artists", []) if isinstance(a, dict) and a.get("id")]
    if not artists:
        print("data/v2/facets.json 이 없다 — 먼저 scripts/build_site_data.py 를 실행한다", file=sys.stderr)
        return 2
    works = load_works()
    profiles = load_json(DATA / "enrich" / "artist_profiles.json", {}) or {}
    overrides = {k: v for k, v in (load_json(ROOT / "config" / "artist_qid_overrides.json", {}) or {}).items() if not k.startswith("_")}
    map_path = Path(args.map_out)
    qmap = load_json(map_path, {}) or {}

    by_name, labels, people_ok = people_index(Path(args.people_cache) if args.people_cache else None)
    PEOPLE_IDS = set(labels) | {pid for s in by_name.values() for pid in s}

    links = resolve_artists(artists, profiles, overrides, qmap, by_name, people_ok)

    # ---- art_artist 샤드 + 브리지
    a_buckets = new_buckets()
    by_people: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_artist: dict[str, dict[str, Any]] = {}
    artist_states: dict[str, dict[str, Any]] = {}
    for a in artists:
        aid = a["id"]
        link = links[aid]
        label = clean(a.get("name")) or clean(a.get("name_en")) or aid
        entry: dict[str, Any] = {"id": aid, "label": label}
        name_en = clean(a.get("name_en"))
        if name_en and search_text(name_en) != search_text(label):
            entry["aliases"] = [name_en]
        if a.get("life"):
            entry["hint"] = clean(a.get("life"))
        if link.get("qid"):
            entry["qid"] = link["qid"]
        if link["status"] == "linked":
            entry["people_id"] = link["people_id"]
        for k in (a.get("name"), a.get("name_en")):
            if k:
                add_entry(a_buckets, k, entry, cap=10)
        artist_states[aid] = {k: v for k, v in link.items() if k in ("status", "people_id", "reason")}
        if link["status"] == "linked":
            pid = link["people_id"]
            by_artist[aid] = {"people_id": pid, "people_url": f"people/person.html?id={pid}", "via": link.get("via")}
            by_people[pid].append({"id": aid, "label": label, "url": artist_url(aid), "count": a.get("count") or 0})

    # 같은 렛츠피플 인물에 작가가 여럿이면 작품 수가 많은 작가를 앞에 둔다
    for pid in by_people:
        by_people[pid].sort(key=lambda x: (-(x.get("count") or 0), x["id"]))

    art_keys = write_shards(out_dir, "artist", a_buckets)
    w_buckets, w_count = build_artwork_shards(works, args.include_photos)
    work_keys = write_shards(out_dir, "artwork", w_buckets)

    linked = sum(1 for v in links.values() if v["status"] == "linked")
    ambiguous_n = sum(1 for v in links.values() if v["status"] == "ambiguous")
    index_doc = {
        "schema": "lets.ledger_index.v1",
        "owner": "art",
        "updated_at": now.isoformat(timespec="seconds"),
        "hash_rule": HASH_RULE,
        "kinds": {
            "artwork": {
                "count": w_count,
                "indexed_keys": work_keys,
                "buckets": 256,
                "shard_template": "ledger/name-shards/artwork/{shard}.json",
                "landing_template": "art/w/{id}.html",
            },
            "art_artist": {
                "count": len(artists),
                "indexed_keys": art_keys,
                "buckets": 256,
                "shard_template": "ledger/name-shards/artist/{shard}.json",
                "landing_template": "art/collection.html?type=artist&id={id}",
            },
        },
        "bridges": {
            "people": {
                "path": "ledger/people-bridge.json",
                "linked_artists": linked,
                "people_reachable": people_ok,
            }
        },
    }
    (out_dir / "index.json").write_text(json.dumps(index_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    bridge_doc = {
        "schema": "lets.ledger_bridge.v1",
        "owner": "art",
        "target": "people",
        "updated_at": now.isoformat(timespec="seconds"),
        "people_source": BASE + "people/data/search/exact/",
        "people_reachable": people_ok,
        "rule": "작가 Wikidata QID 가 렛츠피플에 있으면 연결. 아니면 한글명·영문명으로 렛츠피플 이름 샤드(p-… 포함)를 조회해 후보가 1명이고 생몰년 또는 직업·설명이 미술·예술·문헌 저자와 맞을 때만 연결한다. 후보 2명 이상(ambiguous)·근거 없음/불일치(name_match_unverified)·QID 충돌은 연결하지 않는다.",
        "counts": {"artists": len(artists), "linked": linked, "ambiguous": ambiguous_n, "missing": len(artists) - linked - ambiguous_n},
        "by_people_id": {k: by_people[k] for k in sorted(by_people)},
        "by_artist_id": {k: by_artist[k] for k in sorted(by_artist)},
    }
    (out_dir / "people-bridge.json").write_text(json.dumps(bridge_doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # ---- 화면용 매핑 확장 (기존 names/ambiguous/urn 은 그대로 둔다)
    if people_ok:
        qmap["artists"] = {k: artist_states[k] for k in sorted(artist_states)}
        qmap["artists_rule"] = "linked=렛츠피플 상세(people_id), ambiguous=동명이인(검색), missing=평문"
        qmap["people_exact"] = "people/data/search/exact/{shard}.json"
        # 작가ID 를 모르는 이름 요소용: 렛츠아트 작가 이름(정규화) → 그 이름의 작가들이 모두 linked 일 때만 linked
        name_states: dict[str, set[str]] = defaultdict(set)
        for a in artists:
            for k in (a.get("name"), a.get("name_en")):
                if k and search_text(k):
                    name_states[search_text(k)].add(links[a["id"]]["status"])
        qmap["artist_names"] = {k: ("linked" if v == {"linked"} else ("ambiguous" if "ambiguous" in v else "missing"))
                               for k, v in sorted(name_states.items())}
        map_path.write_text(json.dumps(qmap, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")

    # ---- 미해결 큐 (표준 lets.missing_queue.v1, 계약 5.1.1)
    prev = load_json(Path(args.missing_out), {}) or {}
    prev_items = prev.get("items") if isinstance(prev, dict) and isinstance(prev.get("items"), list) else []
    if isinstance(prev, dict) and prev.get("queue"):
        raise ValueError("이전 queue 키에 항목이 남아 있다 — items 로 옮긴 뒤 다시 실행한다")
    prev_first: dict[str, str] = {}
    prev_first_by_id: dict[str, str] = {}
    for it in prev_items:
        if not isinstance(it, dict) or not it.get("first_seen"):
            continue
        fs = str(it["first_seen"])
        for aid in queue_artist_ids(it):
            prev_first[aid] = min(fs, prev_first.get(aid, fs))
        if it.get("name"):
            pid_ = queue_id("art", "person", str(it["name"]))
            prev_first_by_id[pid_] = min(fs, prev_first_by_id.get(pid_, fs))
    items = []
    for a in artists:
        link = links[a["id"]]
        if link["status"] == "linked":
            continue
        label = clean(a.get("name")) or clean(a.get("name_en")) or a["id"]
        item_id = queue_id("art", "person", label)
        status, reason, ext = queue_classification(link)
        ext["artist_id"] = a["id"]
        row = {
            "id": item_id,
            "name": label,
            "entity_kind": "person",
            "owner": "people",
            "source_service": "art",
            "context_url": BASE + artist_url(a["id"]),
            "context_snippet": " · ".join(x for x in [clean(a.get("name_en")), clean(a.get("life")), f"작품 {a.get('count') or 0}점"] if x)[:200],
            "count": max(1, int(a.get("count") or 1)),
            "status": status,
            "reason": reason,
            "first_seen": min([x for x in (prev_first.get(a["id"]), prev_first_by_id.get(item_id)) if x] or [today]),
            "last_seen": today,
            "ext": ext,
        }
        # raw_id: 기존에 참조하던 대상(렛츠피플) ID. 렛츠아트 작가 ID 는 ext.artist_id 에 둔다.
        if link.get("qid"):
            row["raw_id"] = link["qid"]
            ext["qid"] = link["qid"]
        if link.get("candidates") or status == "ambiguous":
            row["candidates"] = list(link.get("candidates") or [])
            ext["candidates_count"] = len(row["candidates"])
        items.append(row)
    items = merge_queue_rows(items)
    mq = {
        "schema": "lets.missing_queue.v1",
        "service": "art",
        "updated_at": now.isoformat(timespec="seconds"),
        "people_ledger_reachable": people_ok,
        "rule": "정확 1건 상세, 동명 검색, 모호 평문; 렛츠피플에 연결되지 않은 작가는 이 큐에 쌓는다",
        "items": items,
    }
    validate_missing_queue(mq)
    Path(args.missing_out).write_text(json.dumps(mq, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(json.dumps({
        "artists": len(artists), "linked": linked, "ambiguous": ambiguous_n,
        "missing_queue_items": len(items), "artwork": w_count,
        "artist_keys": art_keys, "artwork_keys": work_keys, "people_reachable": people_ok,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
