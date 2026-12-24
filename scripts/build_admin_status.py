#!/usr/bin/env python3
"""관리자(/admin)와 렛츠허브가 읽는 공개 상태 파일을 만든다 — data/admin/status.json, data/admin/history.json

원칙 (RULE #75): 모든 수치는 이미 빌드·수집이 남긴 실측 파일에서만 옮긴다. 없으면 null.
비밀값(키·토큰·호스트명·내 컴퓨터 경로)은 넣지 않는다 — 이 파일은 공개 주소로 그대로 서빙된다.

입력  data/v2/stats.json, data/v2/facets.json, data/observability/latest.json,
      data/enrich/focal.json, data/state/*, data/state/r2_usage.json, config/*.json
출력  data/admin/status.json   (schema: lets_art_admin_status_v1)
      data/admin/history.json  (하루 1점씩 쌓는 추이, 최근 90일)
실행  python scripts/build_admin_status.py   (record_observability.py 다음에)
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from lib import stall  # scripts/lib/stall.py

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "admin"
REPO = "pyw31337/art"
SITE = "https://pyw31337.github.io/art/"
HUB_SITE = "https://pyw31337.github.io/lets/"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/"
HISTORY_DAYS = 90; node_runs_today = lambda state_dir, hb, today: (sum(1 for line in ((state_dir / "runs.jsonl").read_text(encoding="utf-8").splitlines() if (state_dir / "runs.jsonl").exists() else []) if line.strip().startswith("{") and kst_day((json.loads(line) or {}).get("finished")) == today) or (1 if hb.get("finished") and kst_day(hb.get("finished")) == today else 0))  # 아트 자동 실행(launchd)은 공용 기기 작업 원장에 없어 노드 원장(runs.jsonl)으로 센다. 원장 도입 전 오늘 회차는 하트비트 실측 1건
KST = ZoneInfo("Asia/Seoul")   # 추이의 '하루'는 한국 날짜다 — 빌드는 UTC 로 찍히지만 사람이 보는 하루는 KST


def load(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse(ts):
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def age_hours(ts):
    d = parse(ts)
    return None if d is None else round((datetime.now(timezone.utc) - d).total_seconds() / 3600, 1)


def kst_day(ts) -> str:
    """UTC 시각 → 한국 날짜(YYYY-MM-DD). 시간대가 없으면 UTC 로 본다."""
    d = parse(ts)
    if d is None:
        return datetime.now(KST).date().isoformat()
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(KST).date().isoformat()


def collected_today() -> tuple[int, dict]:
    """오늘(한국 날짜) 노드별 수집 신규 합계 — 노드 하나의 마지막 실행만 보면 0건으로 보인다."""
    today = datetime.now(KST).date().isoformat()
    by_node = {}
    for p in sorted((DATA / "state").glob("*/last_collect_run.json")):
        r = load(p, {}) or {}
        if kst_day(r.get("finished_at")) != today:
            continue
        n = int(r.get("total_new") or 0)
        by_node[p.parent.name] = by_node.get(p.parent.name, 0) + n
    return sum(by_node.values()), by_node


def pct(a, b):
    return None if not b or a is None else round(100.0 * a / b, 1)


def dir_bytes(p: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    return total


# Pages 슬림 배포(.github/workflows/pages_slim.yml)가 _site 에 넣지 않는 것.
# 이 목록이 워크플로와 어긋나면 화면의 배포 용량이 실제와 달라진다 — 워크플로의 rsync --exclude 와 함께 고친다.
DEPLOY_EXCLUDE_DIRS = ("data/catalog/", "data/enrich/", "data/state/", "data/media/",
                       ".git/", ".github/", "_site/", "scripts/", "docs/", "ops/", "tests/", "design/", "config/")
DEPLOY_EXCLUDE_FILES = ("data/curated_ambient_themes_db.json", "data/digital_gallery_master_db.json",
                        "data/federated_open_masterpieces.json")
DEPLOY_EXCLUDE_PREFIXES = ("data/raw_",)
DEPLOY_EXCLUDE_SUFFIXES = (".md",)


def deploy_bytes() -> tuple[dict, int]:
    """실제로 배포되는 파일만 세어 폴더별 용량(바이트)을 돌려준다 (du 가 아니라 파일 크기 합)."""
    out = {"data": 0, "w": 0, "assets": 0, "app": 0}
    files = 0
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(DEPLOY_EXCLUDE_DIRS) or rel in DEPLOY_EXCLUDE_FILES:
            continue
        if rel.startswith(DEPLOY_EXCLUDE_PREFIXES) or rel.endswith(DEPLOY_EXCLUDE_SUFFIXES):
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        top = rel.split("/", 1)[0] if "/" in rel else "app"
        out[top if top in out else "app"] += size
        files += 1
    return out, files


SRC_LABEL = {"met": "메트로폴리탄 (회화·대표 소장품·사진·주제어)", "cma": "클리블랜드", "aic": "시카고", "nga": "워싱턴 내셔널 갤러리 (오픈데이터)",
             "wd": "세계 미술관 80여 곳 (위키데이터·위키미디어 공용)", "eco": "ECO 디지털 갤러리", "curated": "렛츠아트 큐레이션"}


def brief(v):
    """커서 값 요약 (중첩 dict 는 화면 한 줄로): 미술관별 개수 → '82곳 · 합계 N', 검색 묶음 → 'offset·누적'."""
    if isinstance(v, dict):
        if "word" in v and "got" not in v:
            return f"단어 {v['word']}"
        if v.get("offset") is not None or v.get("got") is not None:
            parts = [f"{k} {int(v[k]):,}" for k in ("offset", "got") if isinstance(v.get(k), (int, float))]
            if v.get("done"):
                parts.append("완료")
            return " · ".join(parts) or "—"
        if v and all(isinstance(x, (int, float)) for x in v.values()):
            return f"{len(v)}곳 · 합계 {int(sum(v.values())):,}"
        parts = []
        for k, x in v.items():
            if isinstance(x, dict):
                x = x.get("got", x.get("offset", x.get("word", "…")))
            parts.append(f"{k}:{x}")
        return " ".join(parts)[:120]
    if isinstance(v, list):
        return f"{len(v)}개"
    return v


def cursor_brief(src: str, cur: dict) -> dict:
    """출처별 이어받기 위치를 화면에 읽히는 형태로. Met 처럼 묶음이 많은 소스는 요약한다."""
    if src == "met" and isinstance(cur.get("streams"), dict):
        st = {k: v for k, v in cur["streams"].items() if isinstance(v, dict)}
        done = cur.get("done_streams") or sum(1 for v in st.values() if v.get("done"))
        got = cur.get("works") if cur.get("works") is not None else sum(int(v.get("got") or 0) for v in st.values())
        return {"검색 묶음": f"{done}/{len(st)} 완료 · 누적 {int(got):,}점", "다음 순서": cur.get("next")}
    items = [(k, brief(v)) for k, v in cur.items() if k not in ("updated_at", "node", "streams")]
    items = [(k, (str(v)[:24] + "…" if isinstance(v, str) and len(v) > 40 else v)) for k, v in items]   # 이어받기 토큰이 길면 줄인다
    out = dict(items[:4])
    if len(items) > 4:
        out["…"] = f"+{len(items) - 4}"
    return out or {}


def main():
    stats = load(DATA / "v2/stats.json", {})
    eco_source = load(DATA / "digital_gallery_master_db.json", {}) or {}
    facets = load(DATA / "v2/facets.json", {})
    obs = load(DATA / "observability/latest.json", {})
    focal = load(DATA / "enrich/focal.json", {}) or {}
    r2 = load(DATA / "state/r2_usage.json", {}) or {}
    budget = load(ROOT / "config/r2_budget.json", {}) or {}
    nodes_cfg = (load(ROOT / "config/nodes.json", {}) or {}).get("nodes", {})
    dlq = load(DATA / "harvest_failed_dlq.json", []) or []
    manifest = load(DATA / "v2/manifest.json", {})

    works, photos = stats.get("works") or 0, stats.get("photos") or 0
    total_items = works + photos
    rights = stats.get("by_rights") or {}
    verified = (rights.get("cc0") or 0) + (rights.get("pd") or 0) + (rights.get("curated") or 0)
    lc = stats.get("last_collect") or {}
    sources_run = lc.get("sources") or {}

    # ---- 수집 출처: 마지막 실행 + 노드별 커서
    cursors = {}
    for nd in sorted((DATA / "state").glob("*/collector_state.json")):
        for src, cur in (load(nd, {}) or {}).items():
            c = dict(cur)
            c["node"] = nd.parent.name
            if src not in cursors or str(c.get("updated_at", "")) > str(cursors[src].get("updated_at", "")):
                cursors[src] = c
    by_source = stats.get("by_source") or {}
    src_rows = []
    for key in sorted(set(sources_run) | set(by_source)):
        run = sources_run.get(key) or {}
        cur = cursors.get(key) or {}
        src_rows.append({
            "id": key,
            "stored": by_source.get(key),
            "status": run.get("status") or ("manual" if key in ("eco", "curated") else "unknown"),
            "new": run.get("new"),
            "seconds": run.get("seconds"),
            "error": (run.get("error") or "")[:160] or None,
            "label": SRC_LABEL.get(key, key.upper()),
            "cursor": cursor_brief(key, cur) or None,
            "cursor_updated_at": cur.get("updated_at"),
            "cursor_age_hours": age_hours(cur.get("updated_at")),
            "auto": key in sources_run,
        })

    # ---- 노드(수집 기기): 호스트명·볼륨 경로는 공개하지 않는다
    nodes = []
    for hb in sorted((DATA / "state").glob("*/heartbeat.json")):
        h = load(hb, {}) or {}
        name = hb.parent.name
        cfg = nodes_cfg.get(name, {}); today = datetime.now(KST).date().isoformat(); runs_today = node_runs_today(hb.parent, h, today)
        nodes.append({
            "id": name, "label": cfg.get("label") or name, "active": cfg.get("active"), "ephemeral": cfg.get("ephemeral"),
            "roles": h.get("roles") or cfg.get("roles") or [],
            "finished_at": h.get("finished"), "age_hours": age_hours(h.get("finished")),
            "vault_error": bool(h.get("vault_error")),   # 경로가 들어 있는 원문은 공개하지 않는다
            "vault_free_gb": (h.get("vault_disk") or {}).get("free_gb"),
            "vault_total_gb": (h.get("vault_disk") or {}).get("total_gb"),
            "materialize": h.get("materialize"), "voice_engine": h.get("voice_engine"), "runs_today": runs_today, "runs_today_date": today,
        })

    # ---- 미술관별 작품 수
    museums = []
    auto_ids = set(sources_run)
    for m in facets.get("museums") or []:
        museums.append({"id": m.get("id"), "name": m.get("name"), "city": m.get("city"), "count": m.get("count"),
                        "auto": m.get("id") in auto_ids, "minor": m.get("minor"),
                        "building_photo": bool(m.get("building_photo"))})
    museums.sort(key=lambda m: -(m["count"] or 0))
    thin_all = [m for m in museums if (m["count"] or 0) < 10]
    # 작품 1~9점 소장처는 대부분 산세베로 예배당·칼레 시청·석굴암처럼 '그 작품 하나로 찾는 명소'라 의도된 구성이다.
    # 점검할 것은 **자동 수집원(met·cma·aic·wd…) 미술관이 10점 미만으로 줄어든 경우**뿐이므로 그것만 경고한다.
    thin = [m for m in thin_all if m.get("auto")]
    thin_minor = [m for m in thin_all if not m.get("auto")]

    # ---- 저장소 (배포본에 실제로 들어가는 파일만 — 예전에는 저장소 전체를 세어 1.36GB 로 과대 계상했다)
    sizes, site_files = deploy_bytes()
    site_bytes = sum(sizes.values())
    r2_limit = budget.get("storage_limit_bytes")
    storage = {
        "site_bytes": site_bytes, "site_limit_bytes": 1_000_000_000, "breakdown": sizes,
        "r2": {
            "measured_at": r2.get("measured_at"), "age_hours": age_hours(r2.get("measured_at")), "bucket": r2.get("bucket"),
            "objects": r2.get("objects"), "bytes": r2.get("bytes"), "limit_bytes": r2_limit, "used_pct": pct(r2.get("bytes"), r2_limit),
            "audio_limit_bytes": budget.get("audio_limit_bytes"),
            "by_prefix": [{"name": k, "objects": v.get("objects"), "bytes": v.get("bytes")} for k, v in (r2.get("by_prefix") or {}).items()],
        },
    }

    # ---- 커버리지
    cov = {
        "r2_images": {"n": stats.get("images_on_r2"), "of": works, "pct": pct(stats.get("images_on_r2"), works)},
        "docent_ko": {"n": stats.get("with_korean_docent"), "of": works, "pct": pct(stats.get("with_korean_docent"), works)},
        "voice": {"n": stats.get("with_voice_audio"), "of": works, "pct": pct(stats.get("with_voice_audio"), works)},
        "focal": {"n": len(focal), "of": total_items, "pct": pct(len(focal), total_items)},
        "palette": {"n": stats.get("palettes"), "of": works, "pct": pct(stats.get("palettes"), works)},
        "rights_verified": {"n": verified, "of": works, "pct": pct(verified, works)},
        "wikipedia": {"n": stats.get("with_wikipedia"), "of": works, "pct": pct(stats.get("with_wikipedia"), works)},
        "video": {"n": stats.get("with_videos"), "of": works, "pct": pct(stats.get("with_videos"), works)},
    }

    # ---- 단계(수집·분석·품질·배포)
    stages = {k: {kk: vv for kk, vv in v.items() if kk in ("status", "ok", "failed_sources", "detail", "built_at", "with_korean_docent")}
              for k, v in (obs.get("stages") or {}).items()}

    # ---- 점검 필요 항목 (실측으로만 판단)
    issues = []

    def add(sev, key, title, detail, count=None, action=None):
        issues.append({"severity": sev, "key": key, "title": title, "detail": detail, "count": count, "action": action})

    failed = [r for r in src_rows if r["auto"] and r["status"] not in ("success", "blocked", "partial", "skipped")]
    throttled = [r for r in src_rows if r["auto"] and r["status"] in ("blocked", "partial", "skipped")]
    for r in failed:
        add("high", f"source-{r['id']}", f"{r['id'].upper()} 수집 실패", r["error"] or "마지막 실행이 실패했습니다.", None,
            {"label": "수집 워크플로 보기", "url": f"https://github.com/{REPO}/actions/workflows/daily_ingest.yml"})
    for r in throttled:
        if r["id"] == "met":
            detail = ("메트로폴리탄 API 가 GitHub Actions 러너의 요청을 403 으로 막고 있습니다(같은 주소가 한국 IP·이 세션에서는 200). "
                      "수집은 묶음별 커서를 남겨 이어지지만, 밀린 대기열(DLQ)은 러너에서 계속 막히므로 맥 노드(한국 IP)에서 재수집해야 비워집니다. "
                      "수집기 간격·재시도는 그대로 두었습니다.")
            add("medium", "source-met", "MET 수집 차단(403) — 자동 재시도 대기", detail, None,
                {"label": "수집 실행 내역", "url": f"https://github.com/{REPO}/actions/workflows/daily_ingest.yml"})
        else:
            add("medium", f"source-{r['id']}", f"{r['id'].upper()} 수집 일부 실패", r["error"] or "일부 요청이 실패했습니다.", None)
    for r in src_rows:
        if r["auto"] and r["status"] == "success" and (r["cursor_age_hours"] or 0) > 72:
            add("medium", f"cursor-{r['id']}", f"{r['id'].upper()} 수집 커서가 3일 넘게 멈춤", f"마지막 갱신 {r['cursor_updated_at']}", None)
    unverified_in_catalog = rights.get("unverified") or 0
    unverified_source = len(eco_source.get("artworks") or [])
    unverified_excluded = max(0, unverified_source - unverified_in_catalog)
    unver = max(unverified_in_catalog, unverified_source)
    if unver:
        excluded = os.environ.get("LETSART_INCLUDE_UNVERIFIED") != "1"
        # 제외된 채로 두는 것은 의도된 상태다: 화면에 나가지 않으므로 이용자 위험은 없고, 남은 일은 '원문 권리 확인'뿐이다.
        severity = "low" if (excluded and unverified_excluded and not unverified_in_catalog) else ("medium" if excluded else "high")
        detail = (f"{unverified_excluded:,}점은 공개 카탈로그에서 제외된 상태(화면에 나가지 않음)입니다. "
                  f"출처(ECO 디지털 갤러리) 원문이 자동 접근을 막아(403) 이용조건을 기계로 확인할 수 없어 "
                  f"사람이 원문에서 확인해야 하고, 확인되면 그때 카탈로그에 넣습니다.")
        if not excluded:
            detail = f"작품의 {pct(unver, works)}% — 이용조건 확인 전 공개·재사용을 중단해야 합니다."
        add(severity, "rights-unverified", "이용조건을 확인하지 못한 작품", detail, unver)
    if cov["focal"]["pct"] is not None and cov["focal"]["pct"] < 99:
        add("medium", "focal-missing", "작품별 초점(얼굴·주인공)이 비어 있는 이미지", "액자 시네마틱 줌인이 기본 중심값으로 보입니다. 매일 자동 분석이 채워 갑니다.", total_items - len(focal))
    if cov["docent_ko"]["pct"] is not None and cov["docent_ko"]["pct"] < 20:
        add("medium", "docent-gap", "한국어 해설이 없는 작품", f"해설 보유율 {cov['docent_ko']['pct']}% — 음성 도슨트·포커스 스크립트는 해설이 있어야 동작합니다.", works - (stats.get("with_korean_docent") or 0))
    if cov["voice"]["pct"] is not None and cov["voice"]["pct"] < 5:
        add("low", "voice-gap", "녹음된 음성 도슨트가 적음", f"{stats.get('with_voice_audio')}점 / {works}점", works - (stats.get("with_voice_audio") or 0))
    if thin:
        add("medium", "museum-thin", "수집이 부족한 주요 미술관", ", ".join(m["name"] for m in thin[:6]) + (" …" if len(thin) > 6 else ""), len(thin),
            {"label": "미술관 확대 계획", "url": f"https://github.com/{REPO}/blob/main/docs/COLLECTION_OPERATIONS.md"})
    if dlq:
        add("low", "dlq", "수집 실패 대기열(DLQ)", "원본 요청이 막혀 건너뛴 작품입니다 (Met 403 등).", len(dlq))
    ba = age_hours(stats.get("built_at"))
    if ba is not None and ba > 36:
        add("high", "stale-build", "마지막 빌드가 36시간 넘게 지남", f"{ba}시간 전", None)
    if storage["r2"]["used_pct"] is not None and storage["r2"]["used_pct"] > 80:
        add("high", "r2-full", "R2 저장 한도 80% 초과", f"{storage['r2']['used_pct']}% 사용", None)
    if site_bytes > 800_000_000:
        add("medium", "pages-size", "배포 용량이 GitHub Pages 권장 한도(1GB)에 가까움", f"{round(site_bytes / 1e6)}MB", None)
    # ---- 추이 (한국 날짜로 하루 1점)
    OUT.mkdir(parents=True, exist_ok=True)
    raw = (load(OUT / "history.json", {}) or {}).get("points") or []
    # 예전 포인트는 date 가 UTC 날짜였다 → built_at 을 한국 날짜로 바꾸고, 같은 날짜는 마지막 빌드만 남긴다.
    # (하루에 두 번 빌드되어 12-09/12-10 두 점으로 갈라지고 '지난 빌드와 같음'이 뜨던 원인)
    norm: dict[str, dict] = {}
    for p in raw:
        if not isinstance(p, dict):
            continue
        d = kst_day(p.get("built_at") or p.get("date"))
        q = dict(p)
        q["date"] = d
        prev = norm.get(d)
        if prev is None or str(q.get("built_at") or "") >= str(prev.get("built_at") or ""):
            norm[d] = q

    built = stats.get("built_at") or now_iso()
    day = kst_day(built)
    new_today, new_by_node = collected_today()
    point = {"date": day, "built_at": built, "works": works, "photos": photos,
             "museums": stats.get("museums"), "artists": stats.get("artists"),
             "docent_ko": stats.get("with_korean_docent"), "voice": stats.get("with_voice_audio"),
             "focal": len(focal), "palettes": stats.get("palettes"), "r2_images": stats.get("images_on_r2"),
             "new": new_today, "new_by_node": new_by_node or None,
             "unverified": unver, "site_bytes": site_bytes}
    norm[day] = point   # 같은 날 재빌드는 그 날의 마지막 값으로 덮어쓴다
    hist = sorted(norm.values(), key=lambda p: p["date"])[-HISTORY_DAYS:]

    for nd in nodes:
        if nd["active"] and nd["vault_error"]:
            add("high", f"vault-{nd['id']}", f"{nd['label'].split(' — ')[0]} 외장하드 볼트가 고장",
                "볼트를 읽을 수 없어 이 기기 로컬에 임시로 모으고 있습니다. 볼트를 다시 만들고 정상 사본에서 복원하세요.", None)
    for key, s in stall.stalled(hist).items():
        add("high", f"stalled-{key}", f"{s['label']} 수치가 {s['days']}일째 그대로",
            f"{s['since']} 부터 {s['value']:,}에서 늘지 않았습니다. 보강 단계가 실제로 돌고 있는지 확인하세요.", None,
            {"label": "수집 실행 내역", "url": f"https://github.com/{REPO}/actions/workflows/daily_ingest.yml"})
    order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: order[i["severity"]])
    (OUT / "history.json").write_text(json.dumps({"schema": "lets_art_admin_history_v2", "zone": "Asia/Seoul",
                                                  "points": hist}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    status = {
        "schema": "lets_art_admin_status_v1",
        "service_id": "art", "service_name": "렛츠아트",
        "generated_at": now_iso(),
        "build": {"id": (manifest or {}).get("build"), "built_at": stats.get("built_at"), "age_hours": ba, "shards": (manifest or {}).get("shards")},
        "overall": {
            "level": "attention" if any(i["severity"] == "high" for i in issues) else ("notice" if issues else "ok"),
            "high": sum(i["severity"] == "high" for i in issues), "medium": sum(i["severity"] == "medium" for i in issues),
            "low": sum(i["severity"] == "low" for i in issues),
        },
        "totals": {"works": works, "photos": photos, "items": total_items, "museums": stats.get("museums"), "major_museums": stats.get("major_museums"),
                   "venue_museums": len(thin_minor), "site_files": site_files,
                   "museums_50plus": stats.get("museums_50plus"), "by_genre": stats.get("by_genre"), "topics": stats.get("topics"),
                   "artists": stats.get("artists"), "themes": stats.get("themes"), "highlights": stats.get("highlights"), "objects": stats.get("objects")},
        "rights": {"by_rights": rights, "verified": verified, "unverified": unver,
                   "excluded_from_public": unverified_excluded, "verified_pct": cov["rights_verified"]["pct"]},
        "coverage": cov,
        "collect": {"started_at": lc.get("started_at"), "finished_at": lc.get("finished_at"), "node": lc.get("node"), "total_new": lc.get("total_new"),
                    "catalog_total": lc.get("catalog_total"), "sources": src_rows, "stages": stages, "nodes": nodes,
                    "collected_today": {"total": new_today, "by_node": new_by_node}, "today_kst": day},
        "museums": museums,
        "issues": issues,
        "storage": storage,
        "hub": {
            "observability_url": RAW + "data/observability/latest.json", "status_url": SITE + "data/admin/status.json",
            "status_raw_url": RAW + "data/admin/status.json", "admin_url": SITE + "admin/", "hub_url": HUB_SITE,
            "observability_schema": obs.get("schema"), "observability_run_id": obs.get("run_id"), "observability_observed_at": obs.get("observed_at"),
        },
        "links": {
            "site": SITE, "repo": f"https://github.com/{REPO}", "actions": f"https://github.com/{REPO}/actions",
            "issues": f"https://github.com/{REPO}/issues", "pulls": f"https://github.com/{REPO}/pulls",
            "pages_settings": f"https://github.com/{REPO}/settings/pages", "docs": f"https://github.com/{REPO}/tree/main/docs",
        },
    }
    (OUT / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"admin status: issues={len(issues)} level={status['overall']['level']} history={len(hist)}점")


if __name__ == "__main__":
    main()
