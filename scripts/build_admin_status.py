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

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "admin"
REPO = "pyw31337/art"
SITE = "https://pyw31337.github.io/art/"
HUB_SITE = "https://pyw31337.github.io/lets/"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/"
HISTORY_DAYS = 90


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


def tracked_dir_bytes(names: list[str]) -> dict:
    """배포되는 폴더별 용량(바이트). .git 은 배포물이 아니므로 제외."""
    out = {}
    for n in names:
        p = ROOT / n
        out[n] = dir_bytes(p) if p.is_dir() else (p.stat().st_size if p.exists() else 0)
    return out


SRC_LABEL = {"met": "메트로폴리탄 (회화·대표 소장품·사진·주제어)", "cma": "클리블랜드", "aic": "시카고", "nga": "워싱턴 내셔널 갤러리 (오픈데이터)",
             "wd": "세계 미술관 80여 곳 (위키데이터·위키미디어 공용)", "eco": "ECO 디지털 갤러리", "curated": "렛츠아트 큐레이션"}


def brief(v):
    """커서 값 요약 (중첩 dict 는 화면 한 줄로): 미술관별 개수 → '82곳 · 합계 N', 단계별 → '단계: 누적'."""
    if isinstance(v, dict):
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
            "cursor": {k: brief(v) for k, v in cur.items() if k not in ("updated_at", "node")} or None,
            "cursor_updated_at": cur.get("updated_at"),
            "cursor_age_hours": age_hours(cur.get("updated_at")),
            "auto": key in sources_run,
        })

    # ---- 노드(수집 기기): 호스트명·볼륨 경로는 공개하지 않는다
    nodes = []
    for hb in sorted((DATA / "state").glob("*/heartbeat.json")):
        h = load(hb, {}) or {}
        name = hb.parent.name
        cfg = nodes_cfg.get(name, {})
        nodes.append({
            "id": name, "label": cfg.get("label") or name, "active": cfg.get("active"), "ephemeral": cfg.get("ephemeral"),
            "roles": h.get("roles") or cfg.get("roles") or [],
            "finished_at": h.get("finished"), "age_hours": age_hours(h.get("finished")),
            "vault_free_gb": (h.get("vault_disk") or {}).get("free_gb"),
            "vault_total_gb": (h.get("vault_disk") or {}).get("total_gb"),
            "materialize": h.get("materialize"), "voice_engine": h.get("voice_engine"),
        })

    # ---- 미술관별 작품 수
    museums = []
    auto_ids = set(sources_run)
    for m in facets.get("museums") or []:
        museums.append({"id": m.get("id"), "name": m.get("name"), "city": m.get("city"), "count": m.get("count"),
                        "auto": m.get("id") in auto_ids, "building_photo": bool(m.get("building_photo"))})
    museums.sort(key=lambda m: -(m["count"] or 0))
    thin = [m for m in museums if (m["count"] or 0) < 10]

    # ---- 저장소
    sizes = tracked_dir_bytes(["data", "w", "assets"])
    root_files = sum(p.stat().st_size for p in ROOT.iterdir() if p.is_file())
    sizes["app"] = root_files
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

    failed = [r for r in src_rows if r["auto"] and r["status"] != "success"]
    for r in failed:
        add("high", f"source-{r['id']}", f"{r['id'].upper()} 수집 실패", r["error"] or "마지막 실행이 실패했습니다.", None,
            {"label": "수집 워크플로 보기", "url": f"https://github.com/{REPO}/actions/workflows/daily_ingest.yml"})
    for r in src_rows:
        if r["auto"] and r["status"] == "success" and (r["cursor_age_hours"] or 0) > 72:
            add("medium", f"cursor-{r['id']}", f"{r['id'].upper()} 수집 커서가 3일 넘게 멈춤", f"마지막 갱신 {r['cursor_updated_at']}", None)
    unverified_in_catalog = rights.get("unverified") or 0
    unverified_source = len(eco_source.get("artworks") or [])
    unverified_excluded = max(0, unverified_source - unverified_in_catalog)
    unver = max(unverified_in_catalog, unverified_source)
    if unver:
        excluded = os.environ.get("LETSART_INCLUDE_UNVERIFIED") != "1"
        severity = "medium" if excluded and unverified_excluded else "high"
        detail = (f"{unverified_excluded:,}점은 권리 확인 전까지 공개 카탈로그에서 제외 중입니다. "
                  f"원본 기록을 보존하고 출처·이용조건을 확인해야 합니다.")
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
        add("medium", "museum-thin", "작품 10점 미만 미술관", ", ".join(m["name"] for m in thin[:6]) + (" …" if len(thin) > 6 else ""), len(thin),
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
    order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: order[i["severity"]])

    # ---- 추이 (하루 1점)
    OUT.mkdir(parents=True, exist_ok=True)
    hist = (load(OUT / "history.json", {}) or {}).get("points") or []
    day = (stats.get("built_at") or now_iso())[:10]
    point = {"date": day, "built_at": stats.get("built_at"), "works": works, "photos": photos, "docent_ko": stats.get("with_korean_docent"),
             "voice": stats.get("with_voice_audio"), "focal": len(focal), "palettes": stats.get("palettes"), "new": lc.get("total_new"),
             "unverified": unver, "site_bytes": site_bytes}
    hist = [p for p in hist if p.get("date") != day] + [point]
    hist = sorted(hist, key=lambda p: p["date"])[-HISTORY_DAYS:]
    (OUT / "history.json").write_text(json.dumps({"schema": "lets_art_admin_history_v1", "points": hist}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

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
                   "museums_50plus": stats.get("museums_50plus"), "by_genre": stats.get("by_genre"), "topics": stats.get("topics"),
                   "artists": stats.get("artists"), "themes": stats.get("themes"), "highlights": stats.get("highlights"), "objects": stats.get("objects")},
        "rights": {"by_rights": rights, "verified": verified, "unverified": unver,
                   "excluded_from_public": unverified_excluded, "verified_pct": cov["rights_verified"]["pct"]},
        "coverage": cov,
        "collect": {"started_at": lc.get("started_at"), "finished_at": lc.get("finished_at"), "node": lc.get("node"), "total_new": lc.get("total_new"),
                    "catalog_total": lc.get("catalog_total"), "sources": src_rows, "stages": stages, "nodes": nodes},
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
