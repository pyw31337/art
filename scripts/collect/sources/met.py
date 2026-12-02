"""
메트로폴리탄 미술관(Met) 수집기 — Open Access API v1.1 (퍼블릭 도메인 이미지만). 키 불필요.

단계(phase)를 차례로 돈다. 단계마다 검색 결과를 offset 으로 넘기며 이어 받는다 (커서 재개 가능).
  paintings   회화 전체 (medium=Paintings, 퍼블릭 도메인 약 1.4만 점)
  highlights  전 부서 대표 소장품 (조각·공예·사진·판화 — 멀티 장르)
  photos      사진 부서(작가 사진)
  topics      검색 주제어(config/search_vocab.json 의 영어 단어)로 태그 검색 → '우산' 같은 주제 검색 보강
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .common import Blocked, get_json, now_iso

ROOT = Path(__file__).resolve().parents[3]
API = "https://collectionapi.metmuseum.org/public/collection/v1"
SEARCH = "https://collectionapi.metmuseum.org/public/collection/v1.1/search?"
PHASES = [
    ("paintings", {"q": "*", "hasImages": "true", "isPublicDomain": "true", "medium": "Paintings"}, 20000),
    ("highlights", {"q": "*", "hasImages": "true", "isPublicDomain": "true", "isHighlight": "true"}, 4000),
    ("photos", {"q": "*", "hasImages": "true", "isPublicDomain": "true", "departmentId": "19"}, 1500),
]
TOPIC_PER_WORD = 40
MAX_CONSECUTIVE_FAILS = 3   # 연속 실패(403·타임아웃)가 이만큼이면 이번 실행은 접는다 (IP 차단·지연 시 오래 매달리지 않게)


def vocab_words() -> list[str]:
    try:
        v = json.loads((ROOT / "config" / "search_vocab.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for c in v.get("concepts", []):
        if c.get("met") is False:
            continue
        out += (c.get("en") or [])[:2]
    return list(dict.fromkeys(out))


def genre_of(o: dict) -> str:
    cls = (o.get("classification") or "").lower()
    dept = (o.get("department") or "").lower()
    if "painting" in cls:
        return "painting"
    if "photograph" in cls or dept == "photographs":
        return "photo_art"
    if "sculpture" in cls:
        return "sculpture"
    if re.search(r"print|drawing|woodblock", cls):
        return "print"
    return "object"


def record(o: dict) -> dict | None:
    if not o.get("isPublicDomain") or not o.get("primaryImage"):
        return None
    oid = o["objectID"]
    tags = [t.get("term") for t in (o.get("tags") or []) if t.get("term")]
    rec = {
        "id": f"met_{oid}", "museum": "메트로폴리탄 미술관 (The Metropolitan Museum of Art)", "museum_en": "The Metropolitan Museum of Art",
        "museum_id": "met", "source": "The Met Open Access", "is_public_domain": True, "harvested_at": now_iso(),
        "title": o.get("title"), "title_en": o.get("title"),
        "artist": o.get("artistDisplayName") or "작가 미상", "artist_en": o.get("artistDisplayName") or "Unknown",
        "artist_bio": o.get("artistDisplayBio"), "year": o.get("objectDate"), "medium": o.get("medium"),
        "dimensions": o.get("dimensions"), "department": o.get("department"), "classification": o.get("classification"),
        "culture": o.get("culture"), "object_name": o.get("objectName"),
        "remote_image_url": o.get("primaryImage"), "remote_thumb_url": o.get("primaryImageSmall") or o.get("primaryImage"),
        "subjects": tags, "genre": genre_of(o), "highlight": bool(o.get("isHighlight")) or None,
        "license": "CC0", "source_url": o.get("objectURL"),
    }
    return {k: v for k, v in rec.items() if v not in (None, "", [])}


def fetch_objects(ids: list[int], workers: int) -> list[dict]:
    def one(i):
        try:
            return get_json(f"{API}/objects/{i}", retries=2, timeout=30)
        except RuntimeError:
            return None
    with ThreadPoolExecutor(workers) as ex:
        return [o for o in ex.map(one, ids) if o]


def collect(cursor: dict, budget: int, known: set, workers: int = 4, log=print,
            max_seconds: float | None = None) -> tuple[list, dict]:
    """검색 1건·작품 1점의 실패로 소스 전체를 버리지 않는다.

    - 요청 하나가 403/타임아웃이면 그 단계만 커서를 남기고 다음 단계로 넘어간다 (다음 실행이 같은 자리에서 이어감).
    - 403 이 연속 MAX_CONSECUTIVE_BLOCKS 번이면 이번 실행은 접고 지금까지 모은 작품과 커서를 그대로 돌려준다.
    - 커서에 errors/attempts 를 남겨 호출부(open_access_collector)가 '부분 성공'으로 기록하게 한다.
    """
    out: list[dict] = []
    stats = {"errors": 0, "attempts": 0, "blocked": 0, "fails_in_row": 0}
    deadline = (time.time() + max_seconds) if max_seconds else None

    def out_of_time() -> bool:
        return deadline is not None and time.time() > deadline

    def fetch(url: str):
        stats["attempts"] += 1
        try:
            d = get_json(url, retries=2, timeout=25)
            stats["fails_in_row"] = 0
            return d
        except Blocked as e:
            stats["errors"] += 1
            stats["blocked"] += 1
            stats["fails_in_row"] += 1
            log(f"  ! met 403 차단: {str(e)[:90]}")
        except RuntimeError as e:
            stats["errors"] += 1
            stats["fails_in_row"] += 1   # 타임아웃도 '연속 실패'로 센다 — 403 만 세면 느린 응답에서 단계를 다 쓴다
            log(f"  ! met 요청 실패: {str(e)[:90]}")
        return None

    def finish() -> tuple[list, dict]:
        cursor["errors"] = stats["errors"]
        cursor["attempts"] = stats["attempts"]
        cursor["blocked"] = stats["blocked"]
        return out, cursor

    def give_up() -> bool:
        return stats["fails_in_row"] >= MAX_CONSECUTIVE_FAILS

    for name, q, cap in PHASES + [("topics", None, 10 ** 6)]:
        if len(out) >= budget:
            break
        if out_of_time():
            return finish()
        cur = cursor.setdefault(name, {})
        if cur.get("done"):
            continue
        got = int(cur.get("got", 0))
        if name == "topics":
            words = vocab_words()
            wi = int(cur.get("word", 0))
            while wi < len(words) and len(out) < budget and not out_of_time():
                d = fetch(SEARCH + urllib.parse.urlencode({"q": words[wi], "tags": "true", "hasImages": "true",
                                                           "isPublicDomain": "true", "limit": TOPIC_PER_WORD}))
                if d is None:
                    wi += 1  # 이 단어는 건너뛰고 다음 단어로 (커서는 아래에서 저장)
                    cur["word"] = wi
                    if give_up():
                        return finish()
                    continue
                ids = [i for i in (d.get("objectIDs") or []) if f"met_{i}" not in known]
                for o in fetch_objects(ids[: budget - len(out)], workers):
                    r = record(o)
                    if r:
                        out.append(r)
                        known.add(r["id"])
                wi += 1
                cur["word"] = wi  # 단어마다 커서 저장 → 중간에 멈춰도 다음 회차가 이어감
            cur["word"] = 0 if wi >= len(words) else wi  # 한 바퀴 돌면 처음부터 (새로 공개된 작품 확인)
            continue
        offset = int(cur.get("offset", 0))
        while len(out) < budget and got < cap and not out_of_time():
            d = fetch(SEARCH + urllib.parse.urlencode({**q, "offset": offset, "limit": 100}))
            if d is None:
                # 이 단계는 다음 실행이 같은 offset 에서 이어간다 (0건이어도 다른 단계는 계속)
                cur.update({"offset": offset, "got": got})
                if give_up():
                    return finish()
                break
            ids = d.get("objectIDs") or []
            if not ids:
                cur["done"] = True
                break
            offset += len(ids)
            ids = [i for i in ids if f"met_{i}" not in known]
            for o in fetch_objects(ids, workers):
                if name == "paintings" and "Painting" not in (o.get("classification") or "") and "Painting" not in (o.get("objectName") or ""):
                    continue
                r = record(o)
                if r:
                    out.append(r)
                    known.add(r["id"])
                    got += 1
            cur.update({"offset": offset, "got": got})
        if got >= cap:
            cur["done"] = True
        log(f"  [met/{name}] 누적 {got} (offset {offset})")
    return finish()
