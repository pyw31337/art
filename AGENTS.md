# DEVELOPER ECOSYSTEM AGENTS MASTER DIRECTIVE
# (모든 에이전트 공통 필수 준수 지침 — Codex, Claude, Gemini, Antigravity)

이 문서는 `/Users/pyw31337/Developer` 산하 모든 프로젝트(뉴스보드, 렛츠피플, 렛츠인슈, 렛츠로, 렛츠에셋, 렛츠아트, 렛츠 허브, 라임리 등)에서 작업하는 모든 AI 에이전트가 공유하는 **최상위 영구 운영 원칙**입니다. 모든 에이전트는 예외 없이 본 지침을 준수해야 합니다.

---

## 0. 소통 언어 — 항상 한국어 (사용자 지정)

- 사용자에게 하는 **모든 설명은 한국어로** 한다: 진행 상황, 결과 보고, 오류 원인, 알림·대기 상태 안내, 질문과 선택지 모두 포함.
- 코드·명령어·파일 경로·고유명사는 원래 표기를 그대로 두되, 그 의미와 해야 할 일은 한국어로 풀어 설명한다.
- 커밋 메시지·PR 설명·문서도 한국어를 기본으로 한다.

---

## 1. 이미지·문서 처리 표준 규칙 영구 제정 (RULE #74 — IMMUTABLE)

향후 모든 서비스에서 이미지와 문서 원본을 수집·가공·업로드·보관·표시할 때는 어떤 에이전트도 예외 없이 다음 5대 표준을 따라야 합니다:

1. **정방향 자동 회전 (Auto-Orientation)**:
   - EXIF Orientation 반영은 물론, 촬영 시 화면 기준 각도가 돌아간 문서는 OCR/시각 방향 탐지(Apple Vision 또는 PIL/EXIF 정규화)로 `0°/90°/180°/270°` 중 가장 자연스럽게 읽히는 정방향으로 보정한 후 저장한다. 열었을 때 옆으로 눕거나 거꾸로 보여서는 안 된다.
2. **고화질 WebP 압축 표준**:
   - 원본 JPG/PNG 이미지는 글자 가독성과 텍스처가 손상되지 않는 선(긴 변 최대 `2400px`, 품질 `85~86%`)의 **고화질 WebP (`image/webp`)** 로 압축해 저장·전송한다. (PDF 원본은 그대로 유지)
3. **우리 쪽 서버(Cloudflare R2) 직접 저장 & SHA-256 중복 방지**:
   - 외부 드라이브(Google Drive 등)에 임의 의존하지 않고 우리 서버(`LIMERY_R2` / 서비스별 R2 버킷 + `/api/attachments`)에 직접 저장한다.
   - 모든 파일은 파일 내용의 `SHA-256` 해시(`att/v1/blobs/<sha256>.<ext>`)로 경로와 파일명을 관리하여 동일 파일이 중복 저장되지 않도록 원천 차단한다.
4. **고품질 OCR 추출 및 D1 검색 색인 연결**:
   - 이미지·스캔 PDF는 Apple Vision(`.accurate`, `ko-KR`/`en-US`) 또는 서버 Vision으로 원문 텍스트를 추출해 `D1` 검색 색인에 즉시 연결하여 전문 검색이 가능하도록 구성한다.
5. **서비스 내 모달 미리보기 & 내용·공식 링크 우선**:
   - 서류·원본 클릭 시 외부 드라이브 새 탭이 아니라 **서비스 내 모달 팝업(PDF/이미지 인라인 뷰어)** 으로 즉시 확인할 수 있어야 한다.
   - 제안·안내 모달은 기술 출처를 크게 띄우지 말고 **실제 내용 · 공식 사이트 딥링크 · 내부 원장 연결**을 최우선으로 보여주며, 기술 출처는 마지막 줄 회색 한 줄(`ⓘ`)로만 둔다.

---

## 2. 외장하드 우선 저장 및 1-클릭 이관 표준 (RULE #78 — IMMUTABLE)

맥미니(M2)에서 집 아이맥(M1) 또는 다른 기기로 손쉽게 작업 환경과 데이터를 무손실 이관할 수 있도록 다음 규칙을 엄격히 적용합니다:

1. **외장하드 우선 적재 (External Vault First)**:
   - 모든 대용량 원천 데이터(수집된 원본 파일, SQLite DB 스냅샷, 아카이브 번들)는 맥미니 내장 SSD에 단독 보관하지 않고, 외장하드 통일 경로인 **`/Volumes/LETS-Developer/LETS_DATA_VAULT/`** 에 실시간 미러링·우선 저장한다. (실물 외장하드 `/Volumes/UX550A`의 `Developer/LETS-Developer.sparsebundle`을 마운트한 볼륨이다. 스크립트는 경로를 자동으로 찾고 필요하면 마운트한다.)
   - 외장하드 표준 디렉터리 구조:
     - `/Volumes/LETS-Developer/LETS_DATA_VAULT/services/<service_name>/data/` (원천 DB)
     - `/Volumes/LETS-Developer/LETS_DATA_VAULT/backups/` (단일 번들 아카이브)
     - `/Volumes/LETS-Developer/LETS_DATA_VAULT/manifests/` (무결성 검증 매니페스트)
2. **동기화 파이프라인 필수 실행**:
   - 대량 데이터 수집 및 온톨로지 빌드가 완료될 때마다 `python3 scripts/migration/sync_to_external_vault.py`를 호출하여 외장하드와 로컬의 동기화 상태를 100% 일치시킨다.
3. **1-클릭 무손실 이전 원칙**:
   - 기기 교체 시 외장하드만 분리하여 새 아이맥(M1)에 연결하면, `python3 scripts/migration/import_ecosystem_backup.py` 1회 실행으로 추가 설정 없이 즉시 전체 서비스가 가동되어야 한다.

---

## 3. 진정 실데이터 수집 및 허수(가짜 카운트/모의 헬스체크) 영구 금지 (RULE #75 — IMMUTABLE)

1. **가짜 증분 코드 금지**:
   - `increment = 168`이나 `db["count"] += 420`과 같이 실제 API 호출이나 파일 다운로드 없이 정수를 덧셈하는 가짜 카운터는 절대 작성하거나 방치하지 않는다.
2. **가짜 헬스체크 조작 금지**:
   - `pipeline_health_score: 98.5`, `consecutive_healthy_days: 42` 등을 하드코딩으로 찍어내는 스크립트는 원천 금지한다.
   - 모든 모니터링 수치는 **실제 SQLite 레코드 수(`SELECT count(*)`), 실제 JSON 파일 크기, 실제 성공한 API 건수**를 기반으로 실측(True Observability)하여 발행해야 한다.
3. **단일 진실 소스(Single Source of Truth) 원칙**:
   - 서비스 간 중복 수집을 지양하고, 이미 확보된 고품질 실데이터는 정규 동기화 파이프라인을 통해 서비스 간 공유한다.

---

## 4. 일일 점진적 실데이터 누적 및 파이프라인 관리 (RULE #76)

1. **안전한 일일 누적(Daily Cadence)**:
   - 외부 기관(공공데이터포털, 금감원 DART, 법제처, 박물관, Wikidata 등)의 Rate Limit을 준수하며 매일 허용 가능한 범위 내에서 안정적으로 수집을 누적한다.
2. **체크포인트 기반 중단 없는 수집**:
   - 모든 수집기는 `last_synced_id` 또는 타임스탬프를 보관하여, 장애 발생 시 직전 지점부터 즉시 재개할 수 있는 멱등성(Idempotency)을 유지한다.
3. **24/7 센티널 가디언 감시**:
   - `scripts/guardian/sentinel_guardian.py`를 통해 DB 손상, 프로세스 중단, Rate Limit 이상징후를 자동 감시하고 복구한다.

---

## 5. 카테고리별 데이터 구조화 및 프론트엔드 연계 (RULE #77)

1. **분야별 데이터 분류 체계 유지**:
   - **피플 (`people`)**: 정치·행정, 기업·경제, 법조·사법, 문화·예술, 사회·공공, 학술·연구, 의료·보건
   - **인슈 (`insu`)**: 실손의료비(1~4세대), 3대진단비(암/뇌/심장), 일상생활배상책임(누수/대물), 자동차/운전자, 치매/간병
   - **로 (`law`)**: 헌법·선거, 형사·반부패, 민사·부동산, 노동·산업안전, 행정·조세, 가사·상속, 교통·손해배상, IT·지식재산
   - **에셋 (`asset`)**: DART 5% 대량보유, 임원·주요주주 소유주식, 최대주주 지배구조, 글로벌 빌리어네어, KRX 상장사 유니버스
   - **아트 (`art`)**: 계절별(봄/여름/가을/겨울), 테마별(사랑/밤/미스터리/혁명/고독/자연/한국미), 사조별(르네상스/바로크/인상주의/현대)
2. **서비스 즉시 활용성(Production-Ready)**:
   - 수집된 원천 DB에서 웹 서비스가 0.1초 내로 렌더링할 수 있도록 경량화된 요약 JSON(`master_dossier_db.json`, `fast_search_index.json` 등)을 수집 완료 시점에 자동 생성·배포한다.

---

## 6. 로컬 디스크 무적재 & 외장하드 단일 마스터 볼트(LETSART_MASTER_VAULT) 저장 및 이관 표준 (RULE #78 — IMMUTABLE)

로컬 개발 머신(회사 맥미니 M2 등)의 내장 SSD 잔여 용량 고갈 방지 및 향후 다른 머신(집 아이맥 M1 등)으로의 손쉬운 원클릭 이관을 위해 모든 에이전트(Codex, Claude, Gemini, Antigravity)는 예외 없이 다음 4대 규칙을 영구 준수해야 한다:

1. **로컬 SSD 대용량 바이너리/미디어 적재 절대 금지**:
   - `assets/`, `downloads/`, `data/` 등 로컬 깃 저장소 내에 대용량 원화 이미지, UHD 파일, 대형 원천 압축 데이터, 비디오, 크롤링 임시 미디어를 새로 다운로드하거나 저장하는 행위를 영구 금지한다.
   - 로컬 깃 저장소는 **웹 프론트엔드 코드(HTML/CSS/JS), 경량 검색 색인(JSON), 파이프라인 스크립트**만 유지한다.
2. **외장하드 단일 마스터 볼트(`LETS_DATA_VAULT/services/art`) 통합 저장 규격**:
   - 수집되는 모든 대용량 원화 이미지, WebP 블롭, 원본 메타데이터는 외장하드의 통합 마스터 볼트인 `/Volumes/[마운트명]/LETS_DATA_VAULT/services/art/` 산하에 일관된 포맷으로 집중 저장한다:
     - `blobs/`: RULE #74 규격의 2400px WebP 이미지 (`<sha256>.webp`)
     - `metadata/`: 각 미술관/수집처의 원본 JSON 레코드
     - `checkpoints/`: 수집 진행 상태 및 중단 재개(Resume) 체크포인트
     - `logs/`: 하트비트, DLQ, 수집 감사 로그
     - `vault_manifest.json`: SHA-256 체크섬 기반 전체 무결성 매니페스트
   - 외장하드 경로는 절대 하드코딩하지 않고, `find_vault_root()` 탐색기(환경변수 `LETSART_VAULT_ROOT`, `~/.letsart_vault_path`, `/Volumes/*/LETS_DATA_VAULT/services/art`)를 통해 기기나 드라이브 이름이 달라져도 자동 인식되도록 작성한다. (기존 `LETSART_MASTER_VAULT`는 호환성을 위한 심볼릭 링크로 유지)
3. **웹 서비스 하이브리드 서빙(비용 $0) 원칙**:
   - 대형 오픈액세스 기관(The Met, AIC, CMA, Rijksmuseum 등)의 작품은 웹 서비스에서 **공식 고성능 영구 CDN 링크를 직접 연결**하여 서빙한다.
   - 클라우드 R2에는 유실 위험이 높은 소형 출처 및 메인 시그니처 걸작만 선별 적재하여 클라우드 스토리지 유지비를 config/r2_budget.json 의 상한(2026-12-13 기준 30GB, 월 약 $0.30) 안으로 통제한다.
4. **단일 폴더 통이관(Portable Archive) 보장**:
   - 외장하드의 `LETS_DATA_VAULT` 폴더 하나만 드래그 앤 드롭으로 새 외장하드로 복사하면, 아트뿐 아니라 전 에코시스템 데이터가 100% 무손실 동시 이전된다. 집 아이맥(M1)이나 다른 기기에서 `python3 scripts/verify_and_mount_on_imac.py` 1회 실행만으로 즉시 100% 무결성 검증 및 작업 재개가 가능해야 한다.

---

## 7. 렛츠아트 이미지 수집기 일원화 (2026-12-01)

1. 렛츠아트 원화 수집·변환·업로드는 **`scripts/node/letsart_node.py` 하나로만** 한다 (예약 실행: `com.letsart.node`, 2시간마다).
2. `scripts/pipeline/` 의 예전 코덱스 하베스터(distributed vault harvester)는 **더 이상 실행하지 않는다.** 새로 예약하거나 수동으로 돌리지 않는다.
3. 하베스터가 이미 받아 둔 원화(볼트 `ledger/*/media.jsonl` 의 sha256)는 `letsart_node.py materialize` 가 **다시 내려받지 않고 재사용**한다.
4. 아이맥 로컬 스테이징(`~/LETS_DATA_STAGING/services/art`)에 모인 원화는 외장하드 연결 후 볼트로 합친다.

---

## 8. 제목·검색어의 HTML 엔티티 금지 (2026-12-10)

1. 외부 원천(위키데이터·위키미디어 공용 등)의 레이블에는 HTML 엔티티가 섞여 들어온다. 예: Q27980514의 영어 레이블이 `Vulcan &#32; and&#32; Maia`, Commons 사진 크레딧의 `&amp;`.
2. 수집기(`scripts/collect/sources/wikidata_museums.py`의 `clean_title`)와 빌드(`scripts/build_site_data.py`의 `clean`)가 `html.unescape` 후 연속 공백을 하나로 접는다. 새 수집기·새 필드를 만들 때도 제목·작가·검색어에는 같은 처리를 한다.
3. `tests/check_build.py`가 검색 색인·목록·레거시 `search-index.json`의 `&#32;` 같은 엔티티 잔존을 실패로 잡는다(회귀 방지).
4. 루트 `search-index.json`은 2026-12-08에 만들어진 **레거시 검색 인덱스 스냅숏**이다. 화면 검색은 `data/v2/search/*.json`(빌드 산출물)을 쓰고 이 파일을 참조하는 코드는 저장소에 없다. 생성 스크립트가 없으므로 새로 만들지 말고, 다시 만들 일이 생기면 `data/v2/search`에서 파생시키거나 추적 해제를 먼저 사용자에게 확인한다.
