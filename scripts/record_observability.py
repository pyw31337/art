#!/usr/bin/env python3
"""수집·빌드 결과를 실측값으로 data/observability/latest.json 에 기록한다 (RULE #75).

입력: data/state/last_collect_run.json (수집기 실행 결과), data/v2/stats.json (빌드 결과)
모든 수치는 파일에 실제로 기록된 값만 옮긴다. 값이 없으면 null 로 둔다.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


import sys
sys.path.insert(0, str(ROOT / "scripts"))
from lib import catalog, stall  # noqa: E402

run = catalog.latest_collect_run()
stats = load(ROOT / "data/v2/stats.json") or {}
palettes = load(ROOT / "data/enrich/palettes.json") or {}
now = datetime.now(timezone.utc)
sources = run.get("sources") or {}
# 색 추출이 며칠째 늘지 않으면 누적값이 있어도 성공이 아니다
points = (load(ROOT / "data/admin/history.json") or {}).get("points") or []
today = {**(points[-1] if points else {}), "date": now.astimezone(timezone(timedelta(hours=9))).date().isoformat(), "palettes": stats.get("palettes")}
palettes_stalled = stall.stalled([p for p in points if p.get("date") != today["date"]] + [today]).get("palettes")
failed = [k for k, v in sources.items() if v.get("status") not in ("success", "partial", "blocked", "skipped")]
partial = [k for k, v in sources.items() if v.get("status") in ("partial", "blocked", "skipped")]

if not sources:
    collect_status = "not_started"
elif len(failed) == len(sources):
    collect_status = "failed"
elif failed or partial:
    collect_status = "partial"
else:
    collect_status = "success"

# 렛츠허브(LetsHub, pyw31337/lets)가 이 원장을 5분마다 읽어 관제 화면에 표시한다. note 는 허브의 '상세' 줄에 그대로 나온다
# → "수집 원장에 성공 근거가 없습니다" 같은 일반 문구 대신 어느 출처가 왜 실패했는지 실측으로 적는다.
SRC_KO = {"met": "메트로폴리탄", "cma": "클리블랜드", "aic": "시카고", "nga": "워싱턴 내셔널 갤러리", "wd": "세계 미술관(위키데이터)"}
def _short(err: str) -> str:
    err = str(err or "")
    for key, label in (("403", "접근 차단(403)"), ("429", "요청 제한(429)"), ("timed out", "시간 초과"), ("Timeout", "시간 초과"), ("GET 실패", "응답 실패")):
        if key in err:
            return label
    return "실패"
note_parts = []
if failed:
    note_parts.append("수집 실패: " + ", ".join(f"{SRC_KO.get(k, k)} {_short(sources[k].get('error'))}" for k in failed))
if partial:
    note_parts.append("부분 수집: " + ", ".join(f"{SRC_KO.get(k, k)} 신규 {sources[k].get('new', 0)}점" for k in partial))
ok_src = [k for k in sources if k not in failed]
if ok_src:
    note_parts.append("정상: " + ", ".join(f"{SRC_KO.get(k, k)} 신규 {sources[k].get('new', 0)}점" for k in ok_src))
if stats.get("works"):
    note_parts.append(f"공개 작품 {stats['works']:,}점 · 사진 {stats.get('photos', 0):,}장")
SITE = "https://pyw31337.github.io/art/"

payload = {
    "schema": "lets_observability_v1",
    "run_id": f"art-{now.strftime('%Y%m%dT%H%M%SZ')}",
    "observed_at": now.isoformat(),
    "service_id": "art",
    "source": "met+cma+aic+nga+wikidata(80 museums) open access",
    "stages": {
        "collect": {"status": collect_status, "ok": run.get("total_new"),
                    "per_source": {k: v.get("new") for k, v in sources.items()}, "failed_sources": failed},
        "analyze": {"status": "not_started" if not palettes else "partial" if palettes_stalled else "success", "ok": len(palettes),
                    "detail": "palette extraction (cumulative)" + (f" · {palettes_stalled['days']}일째 증가 없음" if palettes_stalled else "")},
        "quality": {"status": "success" if stats else "not_started", "with_korean_docent": stats.get("with_korean_docent")},
        "publish": {"status": "success" if stats else "not_started", "artifact": bool(stats), "built_at": stats.get("built_at")},
    },
    "counts": {"records": stats.get("works"), "increment": run.get("total_new"), "by_source": stats.get("by_source"),
               "images_on_r2": stats.get("images_on_r2"), "with_voice_audio": stats.get("with_voice_audio"),
               "with_wikipedia": stats.get("with_wikipedia"), "with_videos": stats.get("with_videos"),
               "museums": stats.get("museums"), "museums_50plus": stats.get("museums_50plus"), "photos": stats.get("photos"),
               "by_genre": stats.get("by_genre"), "themes": stats.get("themes"), "topics": stats.get("topics")},
    "collector_node": run.get("node"),
    "note": " · ".join(note_parts) or None,
    # 렛츠허브가 이 서비스의 상세(관리 화면·상태 JSON)로 바로 이어지게 하는 공개 주소 (원장 계약의 선택 항목)
    "links": {
        "admin": "https://pyw31337.github.io/art/admin/",
        "status_json": "https://pyw31337.github.io/art/data/admin/status.json",
        "site": "https://pyw31337.github.io/art/",
        "repo": "https://github.com/pyw31337/art",
        "frame": "https://pyw31337.github.io/art/frame.html",
        "stats_json": "https://pyw31337.github.io/art/data/v2/stats.json",
    },
}
out = ROOT / "data/observability/latest.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"records={payload['counts']['records']} increment={payload['counts']['increment']} failed={failed}")
