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
        if qid and canonical_people_id("wd-" + qid) in PEOPLE_IDS:
            out[aid] = {"status": "linked", "people_id": canonical_people_id("wd-" + qid), "via": "artist_qid"}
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
            if qid and pid.startswith("wd-Q") and pid != canonical_people_id("wd-" + qid):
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


PEOPLE_INDEX = BASE + "people/ledger/index.json"
DEFAULT_PEOPLE_ID_PATTERN = r"^(?:wd-Q[1-9]\d*|p-[0-9a-f]{12}|elite-[0-9a-f]{12}|dart-[0-9a-f]{10}|na-[A-Z0-9]+|hr-[A-Z0-9]+|exec-[a-z0-9-]+|med-[a-z0-9_-]+|med_[0-9]+)$"
PEOPLE_REDIRECTS: dict[str, str] = {}
PEOPLE_ID_PATTERN = DEFAULT_PEOPLE_ID_PATTERN
PEOPLE_REDIRECT_TEMPLATE = "data/profile-aliases/{shard}.json"


def canonical_people_id(pid: str, redirects: dict[str, str] | None = None) -> str:
    """retired ID → 최종 canonical ID. 순환하거나 잘못된 리다이렉트는 빌드를 중단한다."""
    redirects = PEOPLE_REDIRECTS if redirects is None else redirects
    seen = set()
    cur = pid
    while cur in redirects:
        if cur in seen:
            raise ValueError(f"렛츠피플 리다이렉트 순환: {pid}")
        seen.add(cur)
        nxt = redirects[cur]
        if not isinstance(nxt, str) or not nxt:
            raise ValueError(f"렛츠피플 리다이렉트 대상 오류: {cur} → {nxt}")
        cur = nxt
    return cur


def valid_people_id(pid: Any, pattern: str | None = None) -> bool:
    return isinstance(pid, str) and re.fullmatch(pattern or PEOPLE_ID_PATTERN, pid) is not None


def load_people_metadata(cache: Path | None) -> dict[str, Any]:
    sidecar = Path(str(cache) + ".meta.json") if cache else None
    if sidecar and sidecar.exists():
        meta = load_json(sidecar, None)
        if isinstance(meta, dict):
            return meta

    def get(url: str) -> Any:
        last = None
        for _ in range(3):
            try:
                return fetch_json(url)
            except Exception as e:
                last = e
        raise RuntimeError(f"렛츠피플 원장 정보를 읽을 수 없다: {url}: {last}")

    index = get(PEOPLE_INDEX)
    person = (index.get("kinds") or {}).get("person") if isinstance(index, dict) else None
    if not isinstance(person, dict) or not person.get("id_pattern") or not person.get("redirects"):
        raise RuntimeError("렛츠피플 ledger/index.json 에 person.id_pattern 또는 redirects 가 없다")
    pattern = person["id_pattern"]
    re.compile(pattern)
    template = person["redirects"]
    base = BASE + "people/"

    def bucket(i: int) -> dict[str, str]:
        url = base + template.replace("{shard}", f"{i:02x}") if "{shard}" in template else base + template
        data = get(url)
        if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) and v for k, v in data.items()):
            raise RuntimeError(f"렛츠피플 리다이렉트 형식 오류: {url}")
        return data

    # 렛츠피플 profile-aliases 는 sum(ord(id)) % 64 의 64개 버킷이다.
    count = 64 if "{shard}" in template else 1
    merged: dict[str, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        for data in ex.map(bucket, range(count)):
            for k, v in data.items():
                if k in merged and merged[k] != v:
                    raise RuntimeError(f"렛츠피플 리다이렉트 충돌: {k}")
                merged[k] = v
    meta = {"id_pattern": pattern, "redirects_template": template, "redirects": merged}
    if sidecar:
        sidecar.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def canonicalize_name_index(by_name: dict[str, set[str]], labels: dict[str, set[str]]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """이름 샤드 안의 retired ID 를 canonical ID 로 합치고, 규격에 없는 ID 는 제외한다."""
    out: dict[str, set[str]] = defaultdict(set)
    out_labels: dict[str, set[str]] = defaultdict(set)
    invalid = set()
    pattern = re.compile(PEOPLE_ID_PATTERN)
    for name, ids in by_name.items():
        for pid in ids:
            cur = canonical_people_id(pid)
            if pattern.fullmatch(cur):
                out[name].add(cur)
            else:
                invalid.add(cur)
    for pid in sorted(set(labels) | set(PEOPLE_ROWS)):
        cur = canonical_people_id(pid)
        if not pattern.fullmatch(cur):
            continue
        out_labels[cur].update(labels.get(pid, set()))
    old_rows = PEOPLE_ROWS.copy()
    PEOPLE_ROWS.clear()
    # canonical 행이 있으면 그 정보를 우선한다.
    for pid, row in old_rows.items():
        cur = canonical_people_id(pid)
        if pattern.fullmatch(cur) and (cur not in PEOPLE_ROWS or pid == cur):
            copied = list(row)
            copied[0] = cur
            PEOPLE_ROWS[cur] = copied
    if invalid:
        print(f"렛츠피플 id_pattern 에 맞지 않는 ID {len(invalid)}건 제외", file=sys.stderr)
    return out, out_labels


def canonicalize_existing(qmap: dict[str, Any], bridge: dict[str, Any] | None = None) -> dict[str, Any]:
    """이전 빌드의 매핑과 브리지에 남은 retired ID 를 canonical ID 로 바꾼다."""
    changes: dict[str, str] = {}
    counts = {"bridge": 0, "artists": 0, "names": 0, "urn": 0}

    def fix(pid: str, section: str) -> str:
        cur = canonical_people_id(pid)
        if cur != pid:
            if not valid_people_id(cur):
                raise ValueError(f"canonical ID 형식 오류: {pid} → {cur}")
            changes[pid] = cur
            counts[section] += 1
        return cur

    def legacy(value: str, section: str) -> str:
        # 기존 names·urn 은 Q… 형태, 그 밖의 인물은 전체 ID 를 쓴다.
        pid = "wd-" + value if WD.match(value) else value
        cur = fix(pid, section)
        if cur == pid:
            return value
        return cur[3:] if cur.startswith("wd-Q") else cur

    for aid, st in (qmap.get("artists") or {}).items():
        if isinstance(st, dict) and st.get("people_id"):
            st["people_id"] = fix(st["people_id"], "artists")
    for name, value in (qmap.get("names") or {}).items():
        if isinstance(value, str) and value:
            qmap["names"][name] = legacy(value, "names")
    for value in (qmap.get("urn") or {}).values():
        if isinstance(value, dict) and isinstance(value.get("qid"), str) and value["qid"]:
            value["qid"] = legacy(value["qid"], "urn")

    if isinstance(bridge, dict) and isinstance(bridge.get("by_artist_id"), dict):
        for aid, link in bridge["by_artist_id"].items():
            if isinstance(link, dict) and link.get("people_id"):
                old = link["people_id"]
                cur = fix(old, "bridge")
                if cur != old:
                    link["people_id"] = cur
                    link["people_url"] = f"people/person.html?id={cur}"
        if isinstance(bridge.get("by_people_id"), dict):
            merged: dict[str, list[dict[str, Any]]] = {}
            for pid, rows in bridge["by_people_id"].items():
                cur = canonical_people_id(pid)
                target = merged.setdefault(cur, [])
                for row in rows:
                    if not any(x.get("id") == row.get("id") for x in target):
                        target.append(row)
            for rows in merged.values():
                rows.sort(key=lambda x: (-(x.get("count") or 0), x.get("id") or ""))
            bridge["by_people_id"] = merged
    return {"counts": counts, "changes": changes}


def queue_history_ids(it: dict[str, Any]) -> list[str]:
    ids = queue_artist_ids(it)
    ext = it.get("ext") if isinstance(it.get("ext"), dict) else {}
    for prev in ext.get("resolved_artists") or []:
        aid = str(prev.get("artist_id") or "")
        if aid and aid not in ids:
            ids.append(aid)
    return ids


def write_queue(path: Path, mq: dict[str, Any], validate: bool = True) -> None:
    if validate:
        validate_missing_queue(mq)
    path.write_text(json.dumps(mq, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def close_resolved_queue(items: list[dict[str, Any]], prev_items: list[Any], links: dict[str, dict[str, Any]],
                         artists: list[dict[str, Any]], today: str, resolved_at: str | None = None) -> list[dict[str, Any]]:
    """이전에 큐에 있던 항목이 연결되면 status=resolved 로 보존한다.
    렛츠 허브는 items 만 읽고, resolved 항목을 허브의 closed_items 로 옮긴다."""
    artist_by_id = {a["id"]: a for a in artists}
    active = {it["id"]: it for it in items}
    closed: dict[str, dict[str, Any]] = {}

    def linked(aid: str) -> bool:
        return aid in artist_by_id and (links.get(aid) or {}).get("status") == "linked"

    for prev in prev_items:
        if not isinstance(prev, dict):
            continue
        history = queue_history_ids(prev)
        name = str(prev.get("name") or "")
        item_id = queue_id("art", "person", name)
        resolved = [aid for aid in history if linked(aid)]
        if not resolved:
            continue

        # 같은 이름의 일부가 아직 미해결이면 미해결 항목 하나만 유지하고 해결된 작가를 기록한다.
        if item_id in active:
            current = active[item_id]
            present = set(queue_artist_ids(current))
            partial = current["ext"].setdefault("resolved_artists", [])
            for aid in resolved:
                if aid not in present and not any(x["artist_id"] == aid for x in partial):
                    partial.append({"artist_id": aid, "target_id": canonical_people_id(links[aid]["people_id"]),
                                    "via": links[aid].get("via")})
            if not partial:
                current["ext"].pop("resolved_artists", None)
            continue

        # 작가 이름이 바뀌어 다른 ID 로 미해결 큐에 들어간 경우는 새 항목을 따른다.
        active_artists = {aid for it in items for aid in queue_artist_ids(it)}
        if any(aid in active_artists for aid in history):
            continue

        row = copy.deepcopy(prev)
        ext = row.setdefault("ext", {})
        resolved_links = []
        for aid in resolved:
            link = links[aid]
            resolved_links.append({"artist_id": aid, "target_id": canonical_people_id(link["people_id"]),
                                   "via": link.get("via")})
        row["id"] = item_id
        row["status"] = "resolved"
        if prev.get("status") != "resolved":
            ext["previous_status"] = prev.get("status") or "open"
            ext["resolved_at"] = resolved_at or today
            row["last_seen"] = today
        ext.pop("resolved_artists", None)

        for d in ext.get("artists") or []:
            aid = str(d.get("artist_id"))
            if linked(aid):
                d["status"] = "resolved"
                d["target_id"] = canonical_people_id(links[aid]["people_id"])
            if d.get("raw_id"):
                d["raw_id"] = canonical_people_id(d["raw_id"])

        if row.get("raw_id") and not str(row["raw_id"]).startswith("a-"):
            row["raw_id"] = canonical_people_id(row["raw_id"])
        if ext.get("qid"):
            ext["qid"] = canonical_people_id(ext["qid"])
        if isinstance(row.get("candidates"), list):
            cands = []
            for c in row["candidates"]:
                c = copy.deepcopy(c)
                cur = canonical_people_id(c["id"])
                if cur != c["id"] and cur in PEOPLE_ROWS:
                    c = candidate_view(cur)
                else:
                    c["id"] = cur
                if not any(x["id"] == c["id"] for x in cands):
                    cands.append(c)
            row["candidates"] = cands
            if "candidates_count" in ext:
                ext["candidates_count"] = len(cands)

        targets = list(dict.fromkeys(x["target_id"] for x in resolved_links))
        if len(targets) == 1:
            ext["target_id"] = targets[0]
        else:
            ext.pop("target_id", None)
        if len(resolved_links) > 1:
            ext["resolved_links"] = resolved_links
        else:
            ext.pop("resolved_links", None)
            ext["via"] = resolved_links[0]["via"]
        if len(resolved_links) > 1:
            ext.pop("via", None)
        if item_id in closed:
            raise ValueError(f"resolved 큐 항목 중복: {item_id}")
        closed[item_id] = row
    return sorted(items + list(closed.values()), key=lambda x: (-x["count"], x["name"]))


PEOPLE_IDS: set[str] = set()
PEOPLE_ROWS: dict[str, list[Any]] = {}


RESOLVED_RETENTION_DAYS = 30


def parse_kst(value: Any) -> datetime.datetime:
    d = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d.astimezone(KST)


def prune_resolved_queue(items: list[dict[str, Any]], now: datetime.datetime) -> tuple[list[dict[str, Any]], int]:
    """해결된 지 30일이 지난 resolved 항목만 지운다. 30일 이하와 시각을 알 수 없는 항목은 유지한다."""
    kept = []
    removed = 0
    for it in items:
        if it.get("status") == "resolved":
            raw = (it.get("ext") or {}).get("resolved_at")
            try:
                resolved_at = parse_kst(raw)
            except (ValueError, TypeError):
                print(f"::warning::해결 시각을 알 수 없어 큐 항목을 유지한다: {it.get('id')} ({raw})", file=sys.stderr)
                kept.append(it)
                continue
            if now - resolved_at > datetime.timedelta(days=RESOLVED_RETENTION_DAYS):
                removed += 1
                continue
        kept.append(it)
    return kept, removed


def restore_saved_links(artists, profiles, overrides, qmap) -> dict[str, dict[str, Any]]:
    """커밋된 data/people_qid_map.json 에서 마지막으로 성공한 연결을 그대로 복원한다."""
    saved = qmap.get("artists") if isinstance(qmap.get("artists"), dict) else {}
    out: dict[str, dict[str, Any]] = {}
    for a in artists:
        aid = a["id"]
        st = saved.get(aid) if isinstance(saved.get(aid), dict) else None
        prof = profiles.get(aid) if isinstance(profiles.get(aid), dict) else {}
        qid = overrides[aid] if aid in overrides else prof.get("qid")
        qid = qid if isinstance(qid, str) and WD.match(qid) else None
        if st and st.get("status") == "linked" and st.get("people_id"):
            pid = st["people_id"]
            via = st.get("via")
            if not via:
                # via 를 저장하기 전의 매핑에서 복원할 때
                via = "artist_qid" if qid and pid == "wd-" + qid else (
                    "people_name_shard_p" if pid.startswith("p-") else "people_name_shard")
            out[aid] = {"status": "linked", "people_id": pid, "via": via}
        elif st:
            out[aid] = copy.deepcopy(st)
            if qid:
                out[aid]["qid"] = "wd-" + qid
        else:
            # 장애 중 추가된 작가는 다음 정상 빌드에서 판정한다.
            out[aid] = {"status": "missing", "reason": "owner_shard_unavailable"}
            if qid:
                out[aid]["qid"] = "wd-" + qid
    return out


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

    global PEOPLE_REDIRECTS, PEOPLE_ID_PATTERN, PEOPLE_REDIRECT_TEMPLATE
    cache = Path(args.people_cache) if args.people_cache else None
    redirect_report: dict[str, Any] = {"counts": {}, "changes": {}}
    previous_queue = load_json(Path(args.missing_out), {}) or {}
    people_ok = False
    failure = ""
    failure_code = "owner_ledger_unavailable"
    try:
        # 원장 인덱스를 먼저 확인하고, 모든 원천을 읽은 뒤에만 기존 매핑을 바꾼다.
        failure_code = "owner_ledger_or_redirects_unavailable"
        meta = load_people_metadata(cache)
        failure_code = "owner_name_shards_unavailable"
        by_name, labels, people_ok = people_index(cache)
        if not people_ok:
            raise RuntimeError("렛츠피플 이름 샤드를 읽을 수 없다")
        failure_code = "owner_redirects_invalid"
        PEOPLE_REDIRECTS = meta["redirects"]
        PEOPLE_ID_PATTERN = meta["id_pattern"]
        PEOPLE_REDIRECT_TEMPLATE = meta["redirects_template"]
        by_name, labels = canonicalize_name_index(by_name, labels)
        previous_bridge = load_json(out_dir / "people-bridge.json", {}) or {}
        candidate_map = copy.deepcopy(qmap)
        redirect_report = canonicalize_existing(candidate_map, previous_bridge)
        qmap = candidate_map
    except Exception as e:
        people_ok = False
        failure = f"{type(e).__name__}: {e}"

    checked_at = now.isoformat(timespec="seconds")
    if people_ok:
        PEOPLE_IDS = set(labels) | {pid for s_ in by_name.values() for pid in s_}
        links = resolve_artists(artists, profiles, overrides, qmap, by_name, people_ok)
        sync = {"status": "ok", "checked_at": checked_at, "last_successful_at": checked_at, "warnings": []}
    else:
        PEOPLE_REDIRECTS = {}
        PEOPLE_ID_PATTERN = qmap.get("people_id_pattern") or DEFAULT_PEOPLE_ID_PATTERN
        saved_template = qmap.get("people_redirects") or ""
        PEOPLE_REDIRECT_TEMPLATE = saved_template[len("people/"):] if saved_template.startswith("people/") else "data/profile-aliases/{shard}.json"
        redirect_report = {"counts": {}, "changes": {}}
        links = restore_saved_links(artists, profiles, overrides, qmap)
        message = f"렛츠피플 원장을 읽을 수 없어 마지막 연결 결과를 유지하고 재분류와 리다이렉트 정리를 건너뛴다. ({failure})"
        print("::warning::" + message.replace("\n", " "), file=sys.stderr)
        prev_ext = previous_queue.get("ext") if isinstance(previous_queue, dict) else {}
        prev_sync = prev_ext.get("people_sync") if isinstance(prev_ext, dict) else {}
        last_success = qmap.get("ledger_last_successful_at") or (prev_sync or {}).get("last_successful_at") or (
            previous_queue.get("updated_at") if isinstance(previous_queue, dict) else None)
        sync = {
            "status": "preserved",
            "checked_at": checked_at,
            "last_successful_at": last_success,
            "warnings": [{"code": failure_code, "message": message}],
        }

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
            pid = canonical_people_id(link["people_id"])
            if people_ok and not valid_people_id(pid):
                raise ValueError(f"렛츠피플 id_pattern 에 맞지 않는 연결 ID: {pid}")
            link["people_id"] = pid
            entry["people_id"] = pid
        for k in (a.get("name"), a.get("name_en")):
            if k:
                add_entry(a_buckets, k, entry, cap=10)
        artist_states[aid] = {k: v for k, v in link.items() if k in ("status", "people_id", "reason", "via")}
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
        "ext": {"people_sync": sync},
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
        "people_id_pattern": PEOPLE_ID_PATTERN,
        "people_redirects": PEOPLE_REDIRECT_TEMPLATE,
        "redirect_changes": redirect_report["changes"],
        "ext": {"people_sync": sync},
    }
    (out_dir / "people-bridge.json").write_text(json.dumps(bridge_doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # ---- 화면용 매핑 확장 (기존 names/ambiguous/urn 은 그대로 둔다)
    if people_ok:
        qmap["artists"] = {k: artist_states[k] for k in sorted(artist_states)}
        qmap["ledger_last_successful_at"] = checked_at
        qmap["people_id_pattern"] = PEOPLE_ID_PATTERN
        qmap["people_redirects"] = "people/" + PEOPLE_REDIRECT_TEMPLATE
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
    if not people_ok:
        # 큐 항목은 재분류하거나 정리하지 않고, 경고 메타 정보만 기록한다.
        if isinstance(previous_queue, dict) and isinstance(previous_queue.get("items"), list):
            mq = copy.deepcopy(previous_queue)
        else:
            mq = {"schema": "lets.missing_queue.v1", "service": "art", "updated_at": checked_at, "items": []}
        mq["people_ledger_reachable"] = False
        if not isinstance(mq.get("ext"), dict):
            mq["ext"] = {}
        mq["ext"]["people_sync"] = sync
        write_queue(Path(args.missing_out), mq, validate=False)
        items = mq["items"]
        removed_resolved = 0
        print(json.dumps({
            "artists": len(artists), "linked": linked, "ambiguous": ambiguous_n,
            "missing_queue_items": len(items),
            "resolved_queue_items": sum(1 for it in items if it.get("status") == "resolved"),
            "removed_resolved": removed_resolved,
            "redirected_entries": redirect_report["counts"], "artwork": w_count,
            "artist_keys": art_keys, "artwork_keys": work_keys, "people_reachable": False,
        }, ensure_ascii=False))
        return 0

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
            row["raw_id"] = canonical_people_id(link["qid"])
            ext["qid"] = row["raw_id"]
        if link.get("candidates") or status == "ambiguous":
            row["candidates"] = list(link.get("candidates") or [])
            ext["candidates_count"] = len(row["candidates"])
        items.append(row)
    items = merge_queue_rows(items)
    items = close_resolved_queue(items, prev_items, links, artists, today, resolved_at=checked_at)
    items, removed_resolved = prune_resolved_queue(items, now)
    mq = {
        "schema": "lets.missing_queue.v1",
        "service": "art",
        "updated_at": now.isoformat(timespec="seconds"),
        "people_ledger_reachable": people_ok,
        "rule": "정확 1건 상세, 동명 검색, 모호 평문; 렛츠피플에 연결되지 않은 작가는 이 큐에 쌓는다",
        "items": items,
        "ext": {"people_sync": sync},
    }
    validate_missing_queue(mq)
    Path(args.missing_out).write_text(json.dumps(mq, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(json.dumps({
        "artists": len(artists), "linked": linked, "ambiguous": ambiguous_n,
        "missing_queue_items": len(items),
        "resolved_queue_items": sum(1 for it in items if it["status"] == "resolved"),
        "removed_resolved": removed_resolved,
        "redirected_entries": redirect_report["counts"], "artwork": w_count,
        "artist_keys": art_keys, "artwork_keys": work_keys, "people_reachable": people_ok,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
