#!/usr/bin/env python3
"""
렛츠아트 오픈액세스 작품 수집기 (CI 전용, 외장하드 불필요)

- 대상: 시카고 미술관(AIC, Public Domain), 클리블랜드 미술관(CMA, CC0), 메트로폴리탄(Met, 퍼블릭 도메인 — 회화·대표 소장품·사진·주제어),
        워싱턴 내셔널 갤러리(NGA 오픈데이터, CC0), 세계 미술관 80여 곳(위키데이터 소장처 + 위키미디어 공용 퍼블릭 도메인 원화 — config/open_museums.json)
- 회화 중심(디지털 액자용) + 사진·조각·공예(멀티 장르 검색)로 매일 소스별 일정량만 증분 수집한다 (RULE #76).
- 여러 노드(GitHub Actions, 회사 맥미니, 집 아이맥)가 함께 수집해도 충돌·중복이 없도록
  노드마다 자기 원장에만 쓴다:  data/catalog/<node>/works.jsonl
  커서:                         data/state/<node>/collector_state.json
  실행 결과(실측):              data/state/<node>/last_collect_run.json  (RULE #75)
- 이미 알려진 작품 ID(시드 + 모든 노드 원장)는 건너뛴다. 같은 ID 가 두 노드에서 동시에 들어와도
  빌드 단계에서 ID 기준으로 하나로 합쳐진다.

사용:
    python3 scripts/collect/open_access_collector.py --per-source 150 [--node office-macmini]
"""
from __future__ import annotations

import argparse
import os
import re
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts" / "collect"))
from sources import met as met_src, nga as nga_src, wikidata_museums as wd_src  # noqa: E402
from sources import europeana as eu_src, smithsonian as si_src  # noqa: E402

UA = "LetsArt-OpenAccessCollector/2.0 (+https://github.com/pyw31337/art)"

MUSEUMS = {
    "aic": ("시카고 미술관", "Art Institute of Chicago", "AIC Open Access IIIF"),
    "cma": ("클리블랜드 미술관", "Cleveland Museum of Art", "Cleveland Museum Open Access"),
    "met": ("메트로폴리탄 미술관", "The Metropolitan Museum of Art", "The Met Open Access"),
}

# Met 부서: 11 유럽회화, 1 미국관, 21 근현대, 6 아시아
MET_DEPARTMENTS = [11, 1, 21, 6]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_json(url: str, headers: dict | None = None, retries: int = 3, timeout: int = 30):
    h = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        h.update(headers)
    last = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001 - 네트워크 오류는 재시도
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"GET 실패: {url} ({last})")


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save(path: Path, data, indent=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8")
    tmp.replace(path)


def base_record(src: str, oid, **kw) -> dict:
    kr, en, source = MUSEUMS[src]
    rec = {
        "id": f"{src}_{oid}",
        "museum": f"{kr} ({en})",
        "museum_en": en,
        "museum_id": src,
        "source": source,
        "is_public_domain": True,
        "harvested_at": now_iso(),
    }
    rec.update({k: v for k, v in kw.items() if v not in (None, "")})
    return rec


# ---------------------------------------------------------------- AIC
def collect_aic(cursor: dict, budget: int, known: set) -> tuple[list, dict]:
    # AIC 검색 API 는 limit×page 가 1,000 을 넘으면 403 을 돌려준다 (page=11 에서 매번 실패하던 원인).
    # → page 를 쓰지 않고 id 오름차순 + "마지막으로 본 id 보다 큰 것" 조건으로 넘긴다 (커서: after_id).
    #   예전 커서 {"page": N} 는 after_id 0 부터 다시 훑는다 (이미 있는 작품은 id 로 걸러진다).
    after = int(cursor.get("after_id", 0) or 0)
    out: list = []
    fields = ",".join([
        "id", "title", "artist_title", "artist_display", "date_display", "medium_display",
        "dimensions", "image_id", "is_public_domain", "department_title", "artwork_type_title",
        "classification_title", "style_title", "place_of_origin", "thumbnail",
    ])
    q = {
        "limit": 100, "page": 1, "fields": fields,
        "sort[0][id]": "asc",
        "query[bool][must][0][term][is_public_domain]": "true",
        "query[bool][must][1][term][artwork_type_id]": "1",  # Painting
        "query[bool][must][2][exists][field]": "image_id",
    }
    pages = 0
    while len(out) < budget and pages < 40:
        pages += 1
        q["query[bool][must][3][range][id][gt]"] = str(after)
        url = "https://api.artic.edu/api/v1/artworks/search?" + urllib.parse.urlencode(q)
        # AIC 는 User-Agent 에 주소(+https://…)가 든 요청을 403 으로 막는다 → 짧은 UA + 권장 헤더로 출처 표시
        data = get_json(url, {"User-Agent": "LetsArt-Collector/2.0", "AIC-User-Agent": UA})
        rows = data.get("data") or []
        if not rows:
            after = 0  # 전체를 다 돌았으면 처음부터 (신규 공개분 재확인)
            break
        for a in rows:
            aid = int(a["id"])
            if not a.get("image_id") or not a.get("is_public_domain") or f"aic_{aid}" in known:
                after = max(after, aid)
                continue
            rid = f"aic_{aid}"
            iiif = f"https://www.artic.edu/iiif/2/{a['image_id']}"
            th = a.get("thumbnail") or {}
            out.append(base_record(
                "aic", a["id"],
                title=a.get("title"), title_en=a.get("title"),
                artist=a.get("artist_title") or "작가 미상", artist_en=a.get("artist_title") or "Unknown",
                artist_bio=(a.get("artist_display") or "").replace("\n", " "),
                year=a.get("date_display"), medium=a.get("medium_display"), dimensions=a.get("dimensions"),
                department=a.get("department_title"), classification=a.get("classification_title") or a.get("artwork_type_title"),
                style=a.get("style_title"), culture=a.get("place_of_origin"),
                remote_image_url=f"{iiif}/full/843,/0/default.jpg",  # AIC 공개 IIIF 최대 폭 (1686 요청은 843 으로 리다이렉트됨)
                remote_thumb_url=f"{iiif}/full/400,/0/default.jpg",
                width=th.get("width"), height=th.get("height"),
                alt_text=th.get("alt_text"),
                license="Public Domain (AIC)",
                source_url=f"https://www.artic.edu/artworks/{a['id']}",
            ))
            known.add(rid)
            after = max(after, aid)
            if len(out) >= budget:
                break
        time.sleep(0.4)
    return out, {"after_id": after}


# ---------------------------------------------------------------- CMA
def collect_cma(cursor: dict, budget: int, known: set) -> tuple[list, dict]:
    skip = int(cursor.get("skip", 0))
    out: list = []
    while len(out) < budget:
        q = {"skip": skip, "limit": 100, "type": "Painting", "cc0": 1, "has_image": 1}
        data = get_json("https://openaccess-api.clevelandart.org/api/artworks/?" + urllib.parse.urlencode(q))
        rows = data.get("data") or []
        if not rows:
            skip = 0
            break
        for a in rows:
            skip += 1
            rid = f"cma_{a['id']}"
            imgs = a.get("images") or {}
            web = (imgs.get("web") or {})
            prt = (imgs.get("print") or {})
            if rid in known or not web.get("url"):
                continue
            creators = a.get("creators") or []
            cdesc = creators[0].get("description") if creators else ""
            artist_en = cdesc.split(" (")[0] if cdesc else "Unknown"
            out.append(base_record(
                "cma", a["id"],
                title=a.get("title"), title_en=a.get("title"),
                artist=artist_en, artist_en=artist_en, artist_bio=cdesc,
                year=a.get("creation_date"), medium=a.get("technique"), dimensions=a.get("measurements"),
                department=a.get("department"), classification=a.get("type"), culture=", ".join(a.get("culture") or []),
                remote_image_url=prt.get("url") or web.get("url"), remote_thumb_url=web.get("url"),
                width=_int(prt.get("width") or web.get("width")), height=_int(prt.get("height") or web.get("height")),
                description_en=_clean(a.get("wall_description") or a.get("description")),
                fun_fact_en=_clean(a.get("fun_fact")),
                license="CC0", source_url=a.get("url"), accession=a.get("accession_number"),
            ))
            known.add(rid)
            if len(out) >= budget:
                break
        time.sleep(0.4)
    return out, {"skip": skip}


# ---------------------------------------------------------------- Met
def collect_met(cursor: dict, budget: int, known: set) -> tuple[list, dict]:
    dept_idx = int(cursor.get("dept_idx", 0)) % len(MET_DEPARTMENTS)
    offset = int(cursor.get("offset", 0))
    out: list = []
    calls = 0
    max_calls = budget * 4  # 퍼블릭도메인/이미지 없는 객체를 걸러내므로 여유 있게
    while len(out) < budget and calls < max_calls:
        dept = MET_DEPARTMENTS[dept_idx]
        q = {"hasImages": "true", "departmentId": dept, "q": "*", "offset": offset, "limit": 100}
        data = get_json("https://collectionapi.metmuseum.org/public/collection/v1.1/search?" + urllib.parse.urlencode(q))
        ids = data.get("objectIDs") or []
        if not ids:
            dept_idx = (dept_idx + 1) % len(MET_DEPARTMENTS)
            offset = 0
            if dept_idx == 0:
                break
            continue
        for oid in ids:
            offset += 1
            rid = f"met_{oid}"
            if rid in known:
                continue
            calls += 1
            try:
                o = get_json(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{oid}", retries=2)
            except RuntimeError:
                continue
            time.sleep(0.06)  # Met 권장 80 req/s 보다 훨씬 낮게
            cls = (o.get("classification") or "")
            if not o.get("isPublicDomain") or not o.get("primaryImage"):
                continue
            if dept in (1, 6, 21) and "Painting" not in cls:
                continue
            out.append(base_record(
                "met", oid,
                title=o.get("title"), title_en=o.get("title"),
                artist=o.get("artistDisplayName") or "작가 미상", artist_en=o.get("artistDisplayName") or "Unknown",
                artist_bio=o.get("artistDisplayBio"),
                year=o.get("objectDate"), medium=o.get("medium"), dimensions=o.get("dimensions"),
                department=o.get("department"), classification=cls, culture=o.get("culture"),
                remote_image_url=o.get("primaryImage"), remote_thumb_url=o.get("primaryImageSmall") or o.get("primaryImage"),
                license="CC0", source_url=o.get("objectURL"),
            ))
            known.add(rid)
            if len(out) >= budget or calls >= max_calls:
                break
    return out, {"dept_idx": dept_idx, "offset": offset}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _clean(s):
    if not s:
        return None
    import re
    return re.sub(r"<[^>]+>", "", str(s)).strip() or None


def collect_met_v2(cursor: dict, budget: int, known: set, seconds: float | None = None):
    # 예전 커서({dept_idx, offset})는 버리고 단계별 커서로 (이미 받은 작품은 ID 로 걸러진다)
    if "dept_idx" in cursor:
        cursor = {}
    cursor.pop("updated_at", None)
    # 이번 실행에 배분된 시간만 met 에 준다 — 다른 소스(위키데이터·스미소니언·유로피아나)도 돌아야 한다
    left = max(45.0, min(seconds if seconds else RUN_DEADLINE - time.time(), 300))
    if NODE != "ci":
        # 맥 노드(집 아이맥): 소량·느린 간격·403 빠른 중단 (met.CAUTIOUS_PROFILE) — 회차 전체가 336초씩 늘어지지 않게
        return met_src.collect(cursor, min(budget, MET_CAUTIOUS_BUDGET), known, workers=1,
                               max_seconds=min(left, MET_CAUTIOUS_SECONDS), profile=met_src.CAUTIOUS_PROFILE)
    return met_src.collect(cursor, budget, known, workers=WORKERS, max_seconds=left)


def collect_nga(cursor: dict, budget: int, known: set):
    cursor.pop("updated_at", None)
    return nga_src.collect(cursor, budget, known)


def collect_wd(cursor: dict, budget: int, known: set, seconds: float | None = None):
    cursor.pop("updated_at", None)
    # 하루 예산을 미술관 여러 곳에 고르게 (미술관당 최대 25점씩 돌아가며)
    # 시간 배분도 지킨다 — 위키데이터가 느린 날 전체 상한을 다 먹고 뒤 소스가 통째로 건너뛰어지지 않게
    limit = max(60.0, min(seconds, 300)) if seconds else None
    return wd_src.collect(cursor, budget, known, per_museum=25, max_seconds=limit)


def collect_si(cursor: dict, budget: int, known: set):
    """스미소니언 오픈액세스 CC0 (키 SMITHSONIAN_API_KEY — GitHub 시크릿, 시간당 1,000회 중 실행당 300회)."""
    key = os.environ.get("SMITHSONIAN_API_KEY", "").strip()
    cursor.pop("updated_at", None)
    if not key:
        print("[si] SMITHSONIAN_API_KEY 가 없어 건너뜁니다.")
        return [], cursor
    return si_src.collect(key, cursor, budget, known, max_calls=300), cursor


def collect_eu(cursor: dict, budget: int, known: set):
    """유로피아나 열린 이용조건(PD·CC0·CC BY·BY-SA) 이미지 (키 EUROPEANA_API_KEY — GitHub 시크릿)."""
    key = os.environ.get("EUROPEANA_API_KEY", "").strip()
    cursor.pop("updated_at", None)
    if not key:
        print("[eu] EUROPEANA_API_KEY 가 없어 건너뜁니다.")
        return [], cursor
    return eu_src.collect(key, cursor, budget, known, max_calls=120), cursor


def redact(msg: str) -> str:
    """오류 문구에 요청 주소(키 포함)가 섞여 원장·로그에 남지 않게 키 값을 가린다."""
    for k in ("SMITHSONIAN_API_KEY", "EUROPEANA_API_KEY", "DATA_GO_KR_SERVICE_KEY", "UNSPLASH_ACCESS_KEY"):
        v = os.environ.get(k, "").strip()
        if v:
            msg = msg.replace(v, "***").replace(urllib.parse.quote(v, safe=""), "***")
    return re.sub(r"(api_key|wskey|serviceKey)=[^&\s]+", r"\1=***", msg)


WORKERS = 2
RUN_DEADLINE = float("inf")   # --max-seconds 로 정한 이번 실행 전체 시간 상한 (main 에서 설정)
NODE = "ci"                  # 수집 노드 이름 (main 에서 설정)

# Met 은 짧은 시간에 요청을 몰아 보내면 403(봇/레이트 제한)으로 막힌다 (2026-12-24 실측).
# ci(GitHub Actions) 는 met 직접 수집을 건너뛰고, 맥 노드(집 아이맥)만 소량·느린 간격으로 시도한다.
CI_SKIP_SOURCES = ("met",)
MET_CAUTIOUS_BUDGET = 30     # 맥 노드 회차당 met 신규 작품 상한 (기본 150 → 30)
MET_CAUTIOUS_SECONDS = 90    # 맥 노드 회차당 met 에 주는 시간 상한(초) (기본 최대 300 → 90)
COLLECTORS = {"aic": collect_aic, "cma": collect_cma, "met": collect_met_v2, "nga": collect_nga, "wd": collect_wd,
              "si": collect_si, "eu": collect_eu}
# 소스별 시간 배분을 받는 수집기 (느린 소스만) — 나머지는 소량이라 배분 없이도 금방 끝난다
TIMED = {"met", "wd"}


def run_source(src: str, cursor: dict, budget: int, known: set, seconds: float):
    fn = COLLECTORS[src]
    if src in TIMED:
        return fn(cursor, budget, known, seconds=seconds)
    return fn(cursor, budget, known)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-source", type=int, default=150, help="소스별 이번 실행 신규 수집 상한")
    ap.add_argument("--sources", default=None, help="기본: ci 는 aic,cma,nga,wd,si,eu (met 제외) · 맥 노드는 aic,cma,met")
    ap.add_argument("--met-on-ci", action="store_true", help="ci 노드에서도 met 수집을 강제로 시도한다 (기본: 건너뜀 — 러너에서 403 차단·회차 지연)")
    ap.add_argument("--workers", type=int, default=2, help="메트 작품 정보 동시 요청 수 (Met 은 동시 요청이 많으면 403 으로 막는다)")
    ap.add_argument("--max-seconds", type=int, default=660,
                    help="이번 실행 전체 시간 상한(초). 넘기면 다음 소스로 넘어가지 않고 커서를 저장하고 끝낸다")
    ap.add_argument("--node", default=None, help="노드 이름 (기본: LETSART_NODE / ~/.letsart_node / ci)")
    ap.add_argument("--merge-run", action="store_true",
                    help="최근 실행 기록(data/state/<노드>/last_collect_run.json)에 합쳐 쓴다 — 403 재시도처럼 같은 날 한 소스만 다시 돌 때")
    args = ap.parse_args()

    global WORKERS, RUN_DEADLINE, NODE
    WORKERS = max(1, args.workers)
    RUN_DEADLINE = time.time() + max(60, args.max_seconds)
    node = catalog.current_node(args.node)
    NODE = node
    works_path = catalog.node_dir(node) / "works.jsonl"
    state_path = catalog.state_dir(node) / "collector_state.json"
    run_path = catalog.state_dir(node) / "last_collect_run.json"

    known = set(catalog.load_catalog().keys())
    state = load(state_path, {})
    report = {"node": node, "started_at": now_iso(), "sources": {}}

    if not args.sources:
        args.sources = "aic,cma,nga,wd,si,eu" if node == "ci" else "aic,cma,met"
    todo = [s.strip() for s in args.sources.split(",") if s.strip()]
    # 2026-12-24: ci 러너의 met 직접 수집 중단 — 워크플로(--sources 에 met 포함)를 고치지 않아도 여기서 거른다
    skipped_sources: dict[str, str] = {}
    if node == "ci" and not args.met_on_ci:
        for s in list(todo):
            if s in CI_SKIP_SOURCES:
                todo.remove(s)
                skipped_sources[s] = "ci 노드에서는 met 직접 수집을 건너뜁니다 (home-imac 노드가 소량·느린 간격으로 시도)"
                print(f"[{node}/{s}] {skipped_sources[s]}")
    if skipped_sources:
        report["skipped_sources"] = skipped_sources
    for idx, src in enumerate(todo):
        if time.time() > RUN_DEADLINE:
            report["sources"][src] = {"status": "skipped", "new": 0, "error": "시간 상한(--max-seconds) 도달"}
            print(f"[{node}/{src}] 시간 상한 도달 — 이번 실행에서는 건너뜁니다", file=sys.stderr)
            continue
        # 남은 시간을 남은 소스에 똑같이 나눈다 — 한 소스(위키데이터 750초)가 상한을 다 먹어
        # 뒤 소스(met)가 매일 '건너뜀'이 되던 문제를 막는다. 최소 60초는 보장.
        left = RUN_DEADLINE - time.time()
        share = max(60.0, left / max(1, len(todo) - idx))
        t0 = time.time()
        try:
            new, cursor = run_source(src, state.get(src, {}), args.per_source, known, share)
            for r in new:
                r["collected_by"] = node
            catalog.append_ledger(works_path, new)  # 소스마다 즉시 기록 → 중간 장애에도 진척 보존
            # 수집기가 남긴 요청 실패 수(met 등): 일부만 실패했으면 소스 전체를 failed 로 만들지 않는다
            errors = int((cursor or {}).pop("errors", 0) or 0)
            blocked = int((cursor or {}).pop("blocked", 0) or 0)
            (cursor or {}).pop("attempts", None)
            state[src] = {**cursor, "updated_at": now_iso()}
            save(state_path, state, indent=2)
            res = {"status": "success", "new": len(new), "seconds": round(time.time() - t0, 1)}
            if errors:
                # 0건인데 전부 403 이면 그 소스는 이번 실행에서 사실상 막힌 것 → 'blocked'(경고, 하드 실패 아님)
                res["status"] = "partial" if new else ("blocked" if blocked else "failed")
                res["errors"] = errors
                res["error"] = ("요청 실패 %d회" % errors) + (" (403 차단 %d회)" % blocked if blocked else "")
            report["sources"][src] = res
            print(f"[{node}/{src}] 신규 {len(new)}건 · {res['status']} (커서 {cursor})")
        except Exception as e:  # noqa: BLE001
            report["sources"][src] = {"status": "failed", "new": 0, "error": redact(str(e))[:300]}
            print(f"[{node}/{src}] 실패: {redact(str(e))}", file=sys.stderr)

    report["finished_at"] = now_iso()
    report["total_new"] = sum(s["new"] for s in report["sources"].values())
    report["catalog_total"] = len(known)
    if args.merge_run:
        # 같은 날 한 소스만 다시 돌린 경우: 그날 전체 실행 기록을 통째로 덮어쓰지 않고 합친다
        prev = load(run_path, {}) or {}
        if prev and (prev.get("finished_at") or "")[:10] == report["started_at"][:10]:
            merged = dict(prev.get("sources") or {})
            for k, v in report["sources"].items():
                merged[k] = {**merged.get(k, {}), **v}
                if "new" in v and "new" in merged.get(k, {}):
                    merged[k]["new"] = int(v.get("new") or 0)  # 재시도 결과가 최종값
            merged["met_retry"] = True if "met" in report["sources"] else prev.get("met_retry")
            report["sources"] = {k: v for k, v in merged.items() if k != "met_retry"}
            report["total_new"] = sum(int(s.get("new") or 0) for s in report["sources"].values())
            report["started_at"] = prev.get("started_at") or report["started_at"]
    save(run_path, report, indent=2)
    print(f"총 신규 {report['total_new']}건, 카탈로그 {len(known)}건")
    # 부분 성공·차단도 진척이 있으므로 단계 자체는 실패시키지 않는다 (하드 실패만 exit 1 → 보고는 report_health 가 맡는다)
    if not report["sources"]:
        return 0 if skipped_sources else 1   # 요청한 소스를 노드 규칙으로 모두 건너뛴 경우는 정상 종료
    return 0 if any(s["status"] in ("success", "partial", "blocked", "skipped") for s in report["sources"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
