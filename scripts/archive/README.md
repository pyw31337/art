# scripts/archive

v2 구조 개편(2026-11) 이전에 쓰던 일회성 스크립트 보관소입니다. **실행하지 마세요.**

- `inject_*`, `patch_*`, `overhaul_*`, `redesign_*`, `upgrade_*`, `restructure_*`: 구 HTML 페이지를 직접 고쳐 쓰던 스크립트 (해당 페이지는 삭제됨)
- `daily_art_pipeline.py`: 신규 수집 없이 기존 데이터만 재분류하고 `pipeline_health_score: 100.0` 을 고정 기록하던 구 일일 파이프라인
- `multi_museum_collector.py`, `sync_museum_catalog_counts.py`: 실제 호출 없이 미술관 소장 규모 수치를 하드코딩하던 스크립트 (RULE #75 위반)
- `build_museum_collections.py`, `research_museum_mapping.py`: 작가 이름으로 작품을 미술관에 끼워 넣던 매핑 (실제 소장처 아님)

현재 파이프라인은 `scripts/collect/`, `scripts/enrich/`, `scripts/build_site_data.py` 를 사용합니다.
- `mass_vault_harvester.py`, `vault_master_harvester.py`, `harvester_watchdog.py`: v1 맥미니 수집기. `data/federated_open_masterpieces.json` 을 직접 고쳐 써서
  GitHub Actions·다른 기기와 동시에 돌리면 충돌했다. → `scripts/node/letsart_node.py` 로 대체 (노드별 원장, 외장하드 + R2).
  v1 이 외장하드에 저장한 원화(`blobs/<sha256>.webp`)는 새 노드 에이전트가 그대로 재사용한다.
