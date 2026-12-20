# 렛츠아트 v2 — 기획 · 정보구조 · 설계

## 1. 기획

### 서비스 정의
**거실 벽에 거는 디지털 액자 미술관.** TV·태블릿·모니터를 액자로 바꿔 세계 미술관의 명화를 전체화면으로 띄우고, 하단 로어서드와 음성 도슨트로 작품 이야기를 전한다.

### 핵심 사용 시나리오
| # | 상황 | 사용자가 원하는 것 | 해결 화면 |
|---|---|---|---|
| 1 | 저녁, 거실 TV를 켜둔다 | 버튼 하나로 아름다운 그림이 계속 흘러나오길 | 홈 → **액자 시작** → `frame.html` |
| 2 | 아이와 함께 그림을 본다 | 그림에 대한 설명을 들려주길 | 액자 **도슨트** 켜기 (로어서드 자막 + 음성) |
| 3 | 12월, 분위기를 바꾸고 싶다 | 계절·분위기에 맞는 작품만 | 홈 **주제별 액자** (계절 추천이 앞에 옴) |
| 4 | 다음 여행지 미술관이 궁금하다 | 그 미술관 작품만 모아보기 | **미술관** 탭 → 컬렉션 → 액자로 재생 |
| 5 | 좋아하는 화가가 있다 | 그 작가의 작품을 연대순으로 | **작가** 탭 → 작가의 방 |
| 6 | 액자에서 마음에 든 작품 | 자세한 해설·출처 확인 | 액자 ⓘ → `work.html` |

### 원칙
1. **액자가 주인공.** 모든 화면에서 한 번에 액자를 시작할 수 있다 (헤더 버튼, 모바일 하단 탭, 카드 ▶).
2. **탐색 축은 셋.** 미술관 / 주제 / 작가. 그 외(시대, 재료, 크기 등)는 작품 상세의 메타정보로만 둔다.
3. **진짜 숫자만.** 화면의 모든 수치는 빌드 시 `len()` 으로 센 값이다 (RULE #75).
4. **작품 정보는 담백하게.** 내부 용어(원장, 관제, R2, RULE)는 화면에 노출하지 않는다. 출처는 상세 하단 회색 한 줄(ⓘ).

## 2. 정보구조 (IA)

```
홈 (index.html)
├─ 히어로: 오늘의 명작 순환 · [액자 시작] [도슨트와 함께 보기]
├─ 이어서 감상하기 (최근 재생 기록)
├─ 주제별 액자 → 탭하면 바로 frame.html?list=theme:<id>
├─ 미술관 산책 → collection.html?type=museum&id=<id>
└─ 작가의 방   → collection.html?type=artist&id=<id>

디지털 액자 (frame.html?list=<type>:<id>&start=<workId>&docent=1&mode=fit|cinematic|fill)
├─ 시작 화면 (탭 → 전체화면 + 화면 꺼짐 방지 + 음성 재생 권한)
├─ 보기 방식: 전체보기 / 시네마틱(Ken Burns) / 꽉 채우기
├─ 로어서드: 미술관 · 연도 / 제목 / 작가 / 한 줄 해설 또는 도슨트 자막
├─ 도슨트: 문장 단위 음성 + 자막, 해설이 끝나면 다음 작품
├─ 재생목록 선택 (주제 · 미술관 · 작가) / 설정 / 작품 해설 패널
└─ 단축키·스와이프·리모컨 방향키

탐색 (explore.html?tab=museum|theme|artist|search)
컬렉션 (collection.html?type=museum|theme|artist|special&id=…)  ← 그리드 + [액자로 재생]
작품 (work.html?id=…&from=<listRef>)                          ← 해설 · 도슨트 듣기 · 출처
```

구 주소(`artwork.html`, `themes.html`, `museum.html`, `artist.html`, `timeline.html`, `medium.html`, `dimensions.html`)는 새 주소로 자동 이동한다. 공개 저장소에 비밀번호가 노출돼 있던 관리자 화면(`admin.html`, `admin/index.html`)은 2026-12-02 에 모두 삭제했다 (예전 기본 비밀번호는 git 기록에 남아 있으므로 다른 곳에서도 쓰지 않는다). 수집·빌드 상태는 공개해도 되는 실측값만 읽기 전용으로 보여준다.

## 3. 데이터 설계

### 파이프라인

> v2.1: 수집이 GitHub Actions 와 맥 두 대로 나뉘었습니다. 최신 구조는 [COLLECTION_OPERATIONS.md](COLLECTION_OPERATIONS.md) 를 보세요. 아래는 최초 개편 당시 기록입니다.

(매일 06:00 KST, `.github/workflows/daily_ingest.yml`)
```
scripts/collect/open_access_collector.py   Met(v1.1 search) · CMA · AIC 에서 퍼블릭도메인 회화를 소스별 150점씩 증분 수집
        │                                  커서: data/state/collector_state.json  /  결과: data/state/last_collect_run.json
        ▼
data/federated_open_masterpieces.json     오픈액세스 원천 누적 저장소
        │
scripts/build_site_data.py                 모든 원천을 하나의 작품 모델로 정규화 → data/v2/*
scripts/enrich/extract_palettes.py         썸네일에서 실제 대표색 5개 추출 (하루 400점씩)
scripts/record_observability.py            실측값 기록 → data/observability/latest.json
```

### 이전에 수집이 멈춰 있던 이유
1. 매일 돌던 `daily_art_pipeline.py` 는 **네트워크 호출이 전혀 없는 재분류 스크립트**였다. 기존 JSON을 다시 읽고 분류만 한 뒤 같은 숫자(7,978)를 12일째 기록했다.
2. 실제 수집기(`mass_vault_harvester.py`)는 맥미니 외장하드(`/Volumes/...`) 경로가 있어야만 동작해 GitHub Actions에서는 실행될 수 없었다.
3. 메트로폴리탄 미술관의 `/public/collection/v1/search` API가 2026-10-01에 종료되었다. 새 수집기는 `v1.1/search`(offset/limit 페이지네이션)를 쓴다.

### 웹이 읽는 파일 (`data/v2`)
| 파일 | 용도 | 크기 (gzip) |
|---|---|---|
| `manifest.json` | 빌드 해시. 모든 데이터 요청에 `?v=<해시>` 로 붙어 캐시를 정확히 갱신 | <1KB |
| `facets.json` | 미술관·주제·작가 목록과 실제 작품 수 | 약 40KB |
| `lists/<type>/<id>.json` | 액자 재생목록·컬렉션 그리드. 배경화면(`theme/wp-*`)은 0쪽 + 메타 인덱스이고 나머지 쪽은 `lists/wp/<id>/<n>.json` 샤드(600장씩)로 지연 로딩 | 수 KB ~ 300KB |
| `works/<nnn>.json` | 작품 상세 + 도슨트 스크립트 (128 샤드, crc32) | 샤드당 약 30KB |
| `search/paintings.json` | 명화 검색 색인 (반복되는 작가·미술관 이름을 사전으로 압축, `scripts/lib/search_index.py` 로 읽기). 검색창을 누를 때 미리 받음 | 원본 약 1.5MB |
| `search/photos.json` | 풍경 사진 검색 색인. '풍경 사진도 찾기'를 켰을 때만 받음 | 원본 약 3.4MB |
| `search.json` | (예전 형식) 한 파일 검색 색인 — 새 빌드는 만들지 않고, 화면은 새 파일이 없을 때만 이걸 읽는다 | 원본 약 9MB |
| `stats.json` | 실측 통계 (푸터 표시) | <1KB |

### 운영 점검 (2026-12 추가)
- `admin/`: 읽기 전용 관리 화면. 자세한 내용은 [ADMIN.md](ADMIN.md). `status.html` 은 여기로 넘기는 안내 페이지.
- `scripts/report_health.py`: 매일 수집 뒤 실행 요약(GitHub Actions Summary)에 출처별 결과 표를 남기고, 실패한 출처·단계가 있으면 라벨 `pipeline-health` 이슈를 연다(정상화되면 자동으로 닫음). Secrets 에 `LETSART_ALERT_WEBHOOK` 을 넣으면 Slack/Discord 로도 보낸다.
- `scripts/update_readme_stats.py`: README 의 데이터 숫자를 빌드 실측값으로 자동 갱신.
- `tests/check_build.py` + `.github/workflows/pr_checks.yml`: PR 마다 빌드 후 비밀번호 박힌 관리자 페이지 없음 · 검색 색인 모양 · 오늘의 명작 앞 300점의 이용조건 확인 여부를 점검.
- 시카고 미술관(AIC) 검색 API 는 `limit × page` 가 1,000 을 넘으면 403 을 준다. 그래서 수집기가 매번 11페이지에서 실패했다 → id 오름차순 + `id > 마지막 id` 조건으로 넘기도록 바꿨다(커서 `after_id`).
- 예전 일회성 스크립트 보관소 `scripts/archive/`(37개, 실행 금지)와 쓰이지 않던 루트 `manifest.json`(페이지는 `manifest.webmanifest` 사용)은 삭제했다. 필요하면 git 기록에서 꺼낼 수 있다. `CLAUDE.md` 는 `AGENTS.md` 를 가리키는 링크로 바꿔 두 문서가 어긋나지 않게 했다.

> 이전에는 모든 페이지가 53MB 원본을 `?v=Date.now()` 로 매번 새로 받았다. 이제 홈 첫 화면은 약 200KB(비압축)다.

### 작품 출처와 이용조건 (`rights`)
| 값 | 출처 | 화면 표시 |
|---|---|---|
| `cc0` | 메트로폴리탄 · 클리블랜드 미술관 오픈액세스 | CC0 퍼블릭 도메인 |
| `pd` | 시카고 미술관 오픈액세스 | 퍼블릭 도메인 |
| `curated` | 렛츠아트 큐레이션 명작 (R2 보관) | 큐레이션 |
| `unverified` | ECO 디지털 갤러리 수집분 7,865점 | 이용조건 확인 중 |

`scripts/build_site_data.py` 는 이용조건 미확인 작품을 기본적으로 공개 산출물에서 제외한다. 원본 수집 데이터는 보존하며, 권리 검토를 마친 뒤에만 검토용 빌드에서 `LETSART_INCLUDE_UNVERIFIED=1` 로 임시 포함할 수 있다. 관리자 상태에는 제외된 건수가 계속 표시된다.

### 미술관 분류
작가 이름으로 작품을 미술관에 끼워 넣던 기존 매핑(예: 고흐의 모든 작품이 MoMA·메트·오르세·내셔널갤러리에 동시에 소속)은 실제 소장처가 아니므로 폐기했다. 미술관 컬렉션은 **미술관이 직접 공개한 작품**과 **소장처가 확인된 큐레이션 작품**으로만 구성한다.

### 주제 분류
제목(국/영)·미적 요소 태그·분류/부서만 본다. 작가 약력은 보지 않는다(같은 작가의 모든 작품이 같은 주제로 묶이던 문제). 영문은 단어 경계로 매칭해 `Saint-Rémy` 같은 지명이 '성탄'으로 분류되지 않는다.

### 도슨트 스크립트
빌드 시 작품마다 문장 목록을 만든다: 작품 소개 → 제작 연도·재료 → 소장처 → 작품 이야기(큐레이션 스토리 > 영상 도슨트 요약 > 작품 해설) → 없으면 작가 이야기 → 없으면 미술관 영문 해설(영어 음성). 브라우저 내장 음성(Web Speech API)으로 읽고, 음성이 없는 기기에서는 자막만 같은 속도로 넘긴다.

## 4. 화면 설계

- 톤: 어두운 갤러리(#0c0c0d) + 따뜻한 흰색 텍스트, 강조색은 렛츠 브랜드 블루(#2563eb) 하나. 작품 감상이 목적이라 LDS의 밝은 대시보드 톤 대신 다크 톤을 쓴다 (LDS 적용 예외 사유).
- 글꼴: 본문 Pretendard, 제목 Noto Serif KR.
- 공통 모듈: `assets/app/app.css`, `core.js`(데이터·헤더·푸터), `docent.js`, `frame.css/js`.
- 모바일: 상단 내비 대신 하단 탭바(홈·미술관·주제·작가·액자). 터치 영역 44px 이상, 본문 15px.

### 메인 화면 시안
| 시안 | 파일 | 콘셉트 | 어울리는 기기 |
|---|---|---|---|
| **A. 시네마** (적용) | `index.html` | 전체화면 명화가 천천히 흐르는 히어로 + 즉시 재생 CTA, 아래로 주제·미술관·작가 행 | 모든 기기, 특히 모바일·PC |
| B. 갤러리 월 | `design/mockups/home-b-gallery-wall.html` | 밝은 벽에 '오늘의 한 점'을 실제 액자처럼 걸고 벽 캡션 스타일 정보. 아래 3단 인덱스 | PC, 에디토리얼 브랜딩 |
| C. TV 런처 | `design/mockups/home-c-tv-launcher.html` | 좌측 레일 + 큰 타일 행, 포커스가 곧 미리보기. 리모컨 방향키 내비게이션 | TV, 태블릿 거치 |
