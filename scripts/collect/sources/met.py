"""
메트로폴리탄 미술관(Met) 수집기 — Open Access API v1.1 (퍼블릭 도메인 이미지만). 키 불필요.

왜 이렇게 바뀌었나 (2026-12-10)
  ① Met 검색 API 는 offset+limit 이 10,000 을 넘으면 결과를 주지 않는다. 회화 전체는 1.4만 점이라
     한 질의로는 1만 점에서 영영 끊겼다 → **부서별로 질의를 나눠** 1만 상한을 피한다.
  ② 예전에는 누적 수가 단계 상한(cap)에 닿으면 그 단계를 `done` 으로 굳혀 버려서
     (사진 단계 1,500점에서 영구 정지) 날마다 "신규 0건"이 됐다 → 상한은 '이번 실행 양'만 제한하고
     `done` 은 검색 결과가 바닥났을 때만 준다.
  ③ 주제어 단계가 `tags=true` 로 검색해 대부분 0건(예: space → 0)이었다 → 전문 검색(q=단어)으로 바꾼다.
  ④ 하루 여러 번 403 을 맞아 소스가 통째로 '차단'으로 보였다 → 요청 간격을 두고(워커 3, 0.12s),
     403 은 짧게 여러 번 두드리지 않고 간격을 늘려 재시도하며, 한 번 막혔다고 전체를 접지 않는다.
  ⑤ 2026-12-24 호출량 완화: 몰아 보내는 요청이 403(봇/레이트 제한)을 부른다(집 아이맥 실측: 회차당 336초·27회 실패·신규 0)
     → 맥 노드는 CAUTIOUS_PROFILE(예산 30점·워커 1·요청 간격 1.0초·검색 3.0초·연속 2실패면 중단),
       ci 노드는 open_access_collector 가 met 수집 자체를 건너뛴다.

단계(phase)를 차례로 돈다. 단계마다 검색 결과를 offset 으로 넘기며 이어 받는다 (커서 재개 가능).
  paintings   회화 전체 (medium=Paintings, 퍼블릭 도메인 약 1.4만 점) — 부서별로 나눠 받는다
  highlights  전 부서 대표 소장품 (조각·공예·사진·판화 — 멀티 장르)
  photos      사진 부서(19)
  topic:*     검색 주제어(config/search_vocab.json 의 영어 단어)로 전문 검색 → '우산' 같은 주제 검색 보강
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
MAX_OFFSET = 10_000          # Met 검색 API 상한 (offset + limit ≤ 10,000)
PAGE = 100                   # 한 번에 받는 검색 결과 수
MAX_CONSECUTIVE_FAILS = 6    # 연속 실패(403·타임아웃)가 이만큼이면 이번 실행은 접는다
REQUEST_GAP = 0.2            # 작품 1점 요청 사이 간격(초) — Met 권장 80 req/s 보다 훨씬 낮게
SEARCH_GAP = 1.2             # 검색 1회 사이 간격 — Met 은 검색을 연달아 부르면 403 으로 막는다
BLOCK_PAUSE = 45             # 403 이 연속 2번이면 이만큼 쉬었다가 다시 본다 (래스 제한이 풀리는 시간)

# ── 호출량 프로파일 (2026-12-24)
# Met 은 짧은 시간에 요청을 몰아 보내면 403(봇/레이트 제한)으로 막힌다 — 집 아이맥 실측:
# 회차당 336.6초 · 요청 실패 27회(403 차단 9회) · 신규 0건. 기본 프로파일은 기존 동작 그대로 두고,
# 맥 노드(open_access_collector 가 ci 이외 노드에 넘김)는 CAUTIOUS_PROFILE 로 소량·느린 간격·빠른 중단을 쓴다.
DEFAULT_PROFILE = {
    "request_gap": REQUEST_GAP,              # 작품 1점 요청 사이 간격(초)
    "search_gap": SEARCH_GAP,                # 검색 1회 사이 간격(초)
    "block_pause": BLOCK_PAUSE,              # pause_at 번 연속 실패하면 한 번 쉬는 시간(초)
    "pause_at": 2,
    "max_consecutive_fails": MAX_CONSECUTIVE_FAILS,
    "retry_after_block": True,               # 403 으로 접었어도 시간이 남으면 한 번 더 시도
    "dlq_after_block": True,                 # 403 으로 접어도 DLQ 재시도는 따로 돌린다
    "dlq_max": 40,
    "retry_403": True,                       # get_json 이 403 을 10·20초 간격으로 재시도
}
CAUTIOUS_PROFILE = {
    **DEFAULT_PROFILE,
    "request_gap": 1.0,                      # 0.2 → 1.0초 (5배 느리게)
    "search_gap": 3.0,                       # 1.2 → 3.0초
    "block_pause": 20,                       # 45 → 20초 — 첫 403 에서 한 번만 쉰다
    "pause_at": 1,
    "max_consecutive_fails": 2,              # 연속 2번 실패면 이번 회차 met 은 접는다 (6 → 2)
    "retry_after_block": False,              # 150초 더 쉬고 다시 시도하지 않는다
    "dlq_after_block": False,                # 막힌 상태로 DLQ 를 더 두드리지 않는다
    "dlq_max": 5,
    "retry_403": False,                      # 403 을 10·20초씩 기다리며 다시 두드리지 않고 바로 Blocked
}

# 회화 전체를 나눠 받을 부서 (Met departmentId). 회화가 있는 부서를 모두 넣는다.
DEPARTMENTS = [11, 1, 21, 6, 9, 10, 12, 13, 14, 15, 16, 17, 18, 19, 3, 4, 5, 7, 8]
# (이름, 검색 조건, 부서별로 나눌지)
PHASES = [
    ("paintings", {"q": "*", "hasImages": "true", "isPublicDomain": "true", "medium": "Paintings"}, True),
    ("highlights", {"q": "*", "hasImages": "true", "isPublicDomain": "true", "isHighlight": "true"}, True),
    ("photos", {"q": "*", "hasImages": "true", "isPublicDomain": "true", "departmentId": "19"}, False),
]
TOPIC_PER_WORD = 40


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


def _streams() -> list[tuple[str, dict | None]]:
    """검색 단위 목록. 부서별로 나눈 회화 묶음 + 대표 소장품 + 사진, 맨 끝은 주제어(따로 처리)."""
    out: list[tuple[str, dict | None]] = []
    for name, q, split in PHASES:
        if split:
            for d in DEPARTMENTS:
                out.append((f"{name}:{d}", {**q, "departmentId": str(d)}))
        else:
            out.append((name, q))
    out.append(("topics", None))
    return out


def _retry_dlq(out: list[dict], known: set, stats: dict, log, limit: int = 25,
               gap: float = REQUEST_GAP, retry_403: bool = True) -> int:
    """예전에 403 으로 건너뛴 작품(data/harvest_failed_dlq.json)을 다시 받아 본다.

    지금은 요청 간격을 늘렸으니 대부분 받아진다 → 받은 작품은 원장에 넣고 DLQ 에서 지운다('먼저 볼 항목' 자동 개선).
    """
    path = ROOT / "data" / "harvest_failed_dlq.json"
    try:
        dlq = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(dlq, list):
        return 0
    todo = [d for d in dlq if str(d.get("id") or "").startswith("met_")][:limit]
    if not todo:
        return 0
    got, done = 0, set()
    for d in todo:
        oid = str(d["id"])[4:]
        try:
            o = get_json(f"{API}/objects/{oid}", retries=2, timeout=30, retry_403=retry_403)
        except Blocked:
            stats["blocked"] += 1
            stats["errors"] += 1
            break                      # 또 막혔으면 다음 실행에 맡긴다
        except (RuntimeError, ValueError):
            stats["errors"] += 1
            continue
        r = record(o) if o else None
        done.add(d["id"])              # 받았거나(성공) 원래 공개 대상이 아님(퍼블릭도메인·이미지 없음) → DLQ 에서 뻔다
        if r and r["id"] not in known:
            out.append(r)
            known.add(r["id"])
            got += 1
        time.sleep(gap)
    if done:
        rest = [d for d in dlq if d.get("id") not in done]
        try:
            path.write_text(json.dumps(rest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        except OSError:
            pass
        log(f"  [met/dlq] 예전 403 대기 {len(todo)}점 중 {len(done)}점 정리 · 새 작품 {got}점")
    return got


def collect(cursor: dict, budget: int, known: set, workers: int = 2, log=print,
            max_seconds: float | None = None, profile: dict | None = None) -> tuple[list, dict]:
    """검색 1건·작품 1점의 실패로 소스 전체를 버리지 않는다.

    - 요청 하나가 403/타임아웃이면 그 묶음만 커서를 남기고 다음 묶음으로 넘어간다 (다음 실행이 같은 자리에서 이어감).
    - 403 이 연속 cfg["max_consecutive_fails"] 번(기본 6, CAUTIOUS_PROFILE 은 2)이면 이번 실행은 접고 지금까지 모은 작품과 커서를 그대로 돌려준다.
    - profile 인자로 간격·중단 기준을 바꿀 수 있다 (DEFAULT_PROFILE 은 예전 동작 그대로).
    - 커서에 errors/blocked 를 남겨 호출부(open_access_collector)가 '부분 성공'으로 기록하게 한다.
    - 실행마다 시작 묶음을 한 칸씩 돌린다(next) → 뒤쪽 묶음도 며칠 안에 차례로 받는다.
    """
    # 예전 커서 형식(단계 이름이 최상위 키)은 버린다 — 새 형식은 streams 안에 묶음별로 쌓는다
    for legacy in ("paintings", "highlights", "photos", "topics", "dept_idx", "offset"):
        cursor.pop(legacy, None)

    cfg = {**DEFAULT_PROFILE, **(profile or {})}
    out: list[dict] = []
    stats = {"errors": 0, "attempts": 0, "blocked": 0, "fails_in_row": 0, "paused": False}
    deadline = (time.time() + max_seconds) if max_seconds else None
    workers = max(1, int(workers))

    def out_of_time() -> bool:
        return deadline is not None and time.time() > deadline

    def fetch(url: str, search: bool = False):
        if give_up():                       # 이미 이번 회차를 접었으면 더 요청하지 않는다
            return None
        stats["attempts"] += 1
        if search:
            time.sleep(cfg["search_gap"])   # 검색을 줄줄이 부르면 403 — 한 번 쉬어 간다
        try:
            d = get_json(url, retries=2, timeout=25, retry_403=cfg["retry_403"])
            stats["fails_in_row"] = 0
            return d
        except Blocked as e:
            stats["errors"] += 1
            stats["blocked"] += 1
            stats["fails_in_row"] += 1
            log(f"  ! met 403 차단: {str(e)[:90]}")
            if stats["fails_in_row"] >= cfg["pause_at"] and not stats.get("paused"):
                # 한 번만 크게 쉰다 (연속 403 은 짧은 대기로는 안 풀린다)
                stats["paused"] = True
                log(f"  … met 이 요청을 막고 있어 {cfg['block_pause']}초 쉬었다가 다시 봅니다")
                time.sleep(cfg["block_pause"])
        except RuntimeError as e:
            stats["errors"] += 1
            stats["fails_in_row"] += 1   # 타임아웃도 '연속 실패'로 센다 — 403 만 세면 느린 응답에서 단계를 다 쓴다
            log(f"  ! met 요청 실패: {str(e)[:90]}")
        return None

    def objects(ids: list[int], want: int) -> list[dict]:
        """작품 정보 여러 점 — 실패한 점은 세기만 하고 넘어간다."""
        got: list[dict] = []

        def one(i: int):
            if give_up():                    # 403 이 연달아 나면 남은 작품 요청도 보내지 않는다
                return None, 0
            time.sleep(cfg["request_gap"])
            stats["attempts"] += 1
            try:
                o = get_json(f"{API}/objects/{i}", retries=2, timeout=30, retry_403=cfg["retry_403"])
                stats["fails_in_row"] = 0
                return o, 0
            except Blocked:
                stats["errors"] += 1
                stats["blocked"] += 1
                stats["fails_in_row"] += 1
                return None, 1
            except RuntimeError:
                stats["errors"] += 1
                stats["fails_in_row"] += 1
                return None, 0

        with ThreadPoolExecutor(workers) as ex:
            for o, _b in ex.map(one, ids[:want]):
                if o:
                    got.append(o)
        if stats["fails_in_row"]:
            log(f"  ! met 요청 실패(누적 {stats['errors']}회, 연속 {stats['fails_in_row']})")
        return got

    def give_up() -> bool:
        return stats["fails_in_row"] >= cfg["max_consecutive_fails"]

    def save() -> None:
        streams = cursor.setdefault("streams", {})
        cursor["works"] = sum(int(s.get("got") or 0) for s in streams.values() if isinstance(s, dict))
        cursor["done_streams"] = sum(1 for s in streams.values() if isinstance(s, dict) and s.get("done"))
        cursor["errors"] = stats["errors"]
        cursor["attempts"] = stats["attempts"]
        cursor["blocked"] = stats["blocked"]

    def pull(name: str, q: dict, quota: int) -> int:
        """검색 페이지 몇 장 → 새 작품 최대 quota 점. (이미 아는 작품뿐인 페이지는 건너뛰며 전진)"""
        st = cursor.setdefault("streams", {}).setdefault(name, {})
        got = 0
        for _ in range(10):                      # 한 묶음이 이번 실행에 볼 페이지 수 (이미 아는 작품이 많아도 전진한다)
            if got >= quota or out_of_time() or give_up():
                break
            offset = int(st.get("offset", 0))
            if offset + PAGE > MAX_OFFSET:      # Met 상한 — 이 묶음은 여기서 끝 (부서로 나눠 상한을 피한다)
                st["done"] = True
                break
            d = fetch(SEARCH + urllib.parse.urlencode({**q, "offset": offset, "limit": PAGE}), search=True)
            if d is None:
                st["offset"] = offset          # 다음 실행이 같은 자리에서 이어간다
                break
            ids = d.get("objectIDs") or []
            if not ids:
                st["done"] = True
                break
            st["offset"] = offset + len(ids)
            st["total"] = d.get("total")
            fresh = [i for i in ids if f"met_{i}" not in known]
            if not fresh:
                continue
            for o in objects(fresh, max(1, quota - got)):
                if name.startswith("paintings") and "Painting" not in (o.get("classification") or "") and "Painting" not in (o.get("objectName") or ""):
                    continue
                r = record(o)
                if r:
                    out.append(r)
                    known.add(r["id"])
                    got += 1
                if got >= quota:
                    break
        st["got"] = int(st.get("got") or 0) + got
        return got

    def pull_topics(quota: int) -> int:
        words = vocab_words()
        if not words:
            return 0
        st = cursor.setdefault("streams", {}).setdefault("topics", {})
        wi = int(st.get("word", 0)) % len(words)
        got = 0
        tries = 0
        while got < quota and tries < len(words) and not out_of_time() and not give_up():
            tries += 1
            d = fetch(SEARCH + urllib.parse.urlencode({"q": words[wi], "hasImages": "true",
                                                       "isPublicDomain": "true", "limit": TOPIC_PER_WORD}), search=True)
            if d is None:
                if give_up():
                    break
                wi = (wi + 1) % len(words)
                continue
            ids = [i for i in (d.get("objectIDs") or []) if f"met_{i}" not in known]
            for o in objects(ids, quota - got):
                r = record(o)
                if r:
                    out.append(r)
                    known.add(r["id"])
                    got += 1
            wi = (wi + 1) % len(words)
        st["word"] = wi
        st["got"] = int(st.get("got") or 0) + got
        return got

    streams = _streams()
    catalog = [s for s in streams if s[0] != "topics"]
    n = len(catalog)
    # 실행마다 시작 묶음을 한 칸 돌린다 (뒤쪽 부서도 며칠 안에 차례로 받는다)
    start = int(cursor.get("next", 0)) % n if n else 0
    cursor["next"] = (start + 1) % n

    # 이번 실행 배분: 주제어 절반, 회화·대표·사진 묶음이 나머지 절반 (두 묶음씩 돌아가며)
    topic_quota = max(20, budget // 2)
    catalog_quota = max(10, (budget - topic_quota) // 2) if n else 0

    def run_plan(plan, start_at: int) -> None:
        for name, q in plan:
            if len(out) >= budget or out_of_time() or give_up():
                return
            quota = min(topic_quota if name == "topics" else catalog_quota, budget - len(out))
            got = pull_topics(quota) if name == "topics" else pull(name, q or {}, quota)
            log(f"  [met/{name}] 이번 실행 +{got} (묶음 누적 {int((cursor.get('streams', {}).get(name) or {}).get('got') or 0)})")
            if give_up():
                log("  ! 연속 실패가 커서 이번 시도는 여기서 접습니다 (커서는 저장)")
                return

    run_plan([("topics", None)] + [catalog[(start + k) % n] for k in range(min(2, n))], start)
    cursor["next"] = (start + 2) % n if n else 0

    # 예전 403 으로 포기했던 작품 되살리기 — '먼저 볼 항목'을 스스로 졸여 간다
    # 이번 실행이 403 으로 일찍 접혔더라도(give_up) 대기열 재시도는 따로 돌린다.
    # 예전에는 give_up 이면 이 단계를 통째로 건너뛰어, 차단이 잦은 날엔 대기열이 영영 줄지 않았다(84건이 11-27부터 그대로).
    if (cfg["dlq_after_block"] or not give_up()) and not out_of_time() and len(out) < budget:
        out_before = len(out)
        got = _retry_dlq(out, known, stats, log, limit=min(cfg["dlq_max"], max(8, min(40, budget - len(out)))),
                         gap=cfg["request_gap"], retry_403=cfg["retry_403"])
        if len(out) > out_before:
            log(f"  [met] 반납 대기열에서 {got}점 되살림")

    # 403 으로 일찍 접었어도 시간이 남아 있으면 쉬었다가 한 번 더 (워크플로를 고치지 않아도 되는 자동 재시도)
    if cfg["retry_after_block"] and give_up() and not out_of_time():
        left = (deadline - time.time()) if deadline else 0
        if left > 120 and len(out) < budget:
            pause = int(min(150, max(60, left * 0.4)))
            log(f"  … 403 차단으로 일찍 끝났습니다. {pause}초 쉬고 한 번 더 시도합니다 (남은 시간 {int(left)}초)")
            time.sleep(pause)
            stats["fails_in_row"] = 0
            stats["paused"] = False
            start2 = (start + 2) % n if n else 0
            run_plan([("topics", None)] + [catalog[(start2 + k) % n] for k in range(min(2, n))], start2)
            cursor["next"] = (start2 + 2) % n if n else 0

    save()
    return out, cursor
