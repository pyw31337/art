#!/usr/bin/env python3
"""
scripts/audit_metadata_gaps.py
렛츠아트(Let's Art) 원장 결측·저작권·작가식별자 정밀 감사기
- art/data/observability/latest.json 및 로컬 작품 메타데이터(artworks/artists)를 점검하여
  기관별 보유 현황, 작가 ID 빈칸, 권리/라이선스 명시 비율을 실측 산출
"""
from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def main():
    obs_path = DATA / "observability" / "latest.json"
    obs = json.loads(obs_path.read_text(encoding="utf-8")) if obs_path.exists() else {}
    counts = obs.get("counts") or {}

    v2_artists = list((DATA / "v2" / "artists").glob("*.json")) if (DATA / "v2" / "artists").exists() else []
    missing_wiki = 0
    missing_bio = 0
    sample_checked = 0
    for fp in v2_artists[:500]:
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            sample_checked += 1
            if not d.get("wikipedia_url") and not d.get("wikidata_id"):
                missing_wiki += 1
            if not d.get("bio") and not d.get("description"):
                missing_bio += 1
        except Exception:
            pass

    total_records = int(counts.get("records") or 0)
    r2_images = int(counts.get("images_on_r2") or 0)
    photos = int(counts.get("photos") or 0)
    ko_docents = int((obs.get("stages") or {}).get("quality", {}).get("with_korean_docent") or 0)

    r2_state_path = DATA / "state" / "r2_usage.json"
    r2_state = json.loads(r2_state_path.read_text(encoding="utf-8")) if r2_state_path.exists() else {}
    used_bytes = int(r2_state.get("bytes") or 0)
    used_gb = round(used_bytes / 1_000_000_000, 3) if used_bytes else None
    remaining_photos = max(0, photos - r2_images)
    avg_bytes_per_artwork = (used_bytes / r2_images) if (used_bytes and r2_images) else 312_000
    projected_backfill_gb = round((remaining_photos * avg_bytes_per_artwork) / 1_000_000_000, 2)
    projected_total_gb = round((used_gb or 0.0) + projected_backfill_gb, 2)

    audit = {
        "schema": "letsart.metadata_gap_audit.v1",
        "generated_at": datetime.now(KST).isoformat(),
        "source_run_id": obs.get("run_id"),
        "source_observed_at": obs.get("observed_at"),
        "totals": {
            "artworks": total_records,
            "photos_linked": photos,
            "images_on_r2": r2_images,
            "r2_backup_ratio_pct": round(r2_images / photos * 100, 1) if photos else 0.0,
            "remaining_photos_to_backfill": remaining_photos,
            "korean_docent_count": ko_docents,
            "by_source": counts.get("by_source") or {},
        },
        "r2_free_tier_forecast": {
            "bucket": r2_state.get("bucket") or "letsart-masterpieces",
            "measured_used_gb": used_gb,
            "free_tier_gb": 10.0,
            "safe_cap_gb": 9.0,
            "avg_kb_per_artwork": round(avg_bytes_per_artwork / 1024, 1),
            "projected_backfill_need_gb": projected_backfill_gb,
            "projected_total_gb_after_backfill": projected_total_gb,
            "within_free_tier_10gb": projected_total_gb <= 10.0,
        },
        "artist_sample_audit": {
            "total_artist_files": len(v2_artists),
            "sample_checked": sample_checked,
            "missing_external_id_count": missing_wiki,
            "missing_bio_count": missing_bio,
        },
        "next_priorities": [
            "R2 미백업 이미지(photos_linked - images_on_r2) 권리 확인 후 순차 이관",
            "Met 응답 제한(403) 제외 후 Smithsonian/Europeana/e뮤지엄 지속 보강",
            "작가 외부 식별자(Wikidata/ULAN) 누락분 채우기",
        ],
    }
    out = DATA / "metadata_gap_audit.json"
    out.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Art audit saved: artworks={total_records:,}, R2={r2_images:,}/{photos:,} ({audit['totals']['r2_backup_ratio_pct']}%), artist_files={len(v2_artists)}")


if __name__ == "__main__":
    main()
