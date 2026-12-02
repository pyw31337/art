# 관리 화면 (/admin) 과 렛츠허브 연동

주소: <https://pyw31337.github.io/art/admin/> — 예전 `status.html` 은 이 주소로 넘어간다.

## 무엇을 보여 주나

| 메뉴 | 내용 | 원천 |
| --- | --- | --- |
| 개요 | 명화·사진·미술관·작가 수, 지난 빌드 대비 증감, 콘텐츠 커버리지(해설·음성·초점·팔레트), 이용조건 상태, 먼저 볼 항목, 추이 | `data/admin/status.json`, `history.json` |
| 수집 파이프라인 | 수집→분석→품질→배포 단계, 출처별 마지막 실행·신규·소요·이어받기 위치, 수집 기기(집 아이맥·회사 맥미니) 상태 | `status.json` (`stats.json`, `data/state/*`) |
| 배포·빌드 | GitHub Actions 실행 기록(워크플로별 필터), 열린 이슈 | GitHub 공개 API (인증 없음, 5분 캐시) |
| 데이터 품질 | 점검 항목(심각도순), 커버리지, 미술관별 작품 수 | `status.json` |
| 저장소 | 배포물 용량(GitHub Pages 1GB 권장 한도 대비), Cloudflare R2 사용량 | `status.json` |
| 렛츠허브 연동 | 허브 원장 계약 점검, 허브가 보는 렛츠아트 상태, 연동 주소 | `latest.json`, 렛츠허브 `live_operations.json` |

모든 수치는 빌드·수집이 남긴 실측 파일에서만 옮긴다 (RULE #75). 값이 없으면 `null`/`—` 로 둔다.

## 로그인(화면 잠금)

- 서버가 없는 정적 사이트라 **진짜 인증이 아니다.** 화면을 잘못 열지 않게 하는 잠금이며, 그래서 화면에는 읽기 전용 실측값만 둔다. 비밀키·토큰·내 컴퓨터 경로·호스트명은 넣지 않는다.
- 비밀번호 원문은 어디에도 없다. `admin/auth.js` 에 **PBKDF2-SHA256(15만 회, 솔트) 해시**만 있고 브라우저 WebCrypto 로 비교한다.
- 로그인 상태는 `sessionStorage` (탭을 닫으면 해제, 최대 8시간). 3번 틀리면 대기 시간이 늘어난다.
- 상단 '비밀번호 변경': 새 해시는 **이 기기의 `localStorage` 에만** 저장된다 (다른 기기엔 적용 안 됨). 모든 기기에 바꾸려면 `auth.js` 의 `DEFAULT` 해시를 새로 만들어 교체한다:
  ```bash
  python3 -c "import hashlib,os;s=os.urandom(16);print(s.hex(), hashlib.pbkdf2_hmac('sha256', input('새 비밀번호: ').encode(), s, 150000).hex())"
  ```
- 공개 데이터(`data/admin/status.json`)는 비밀번호와 상관없이 누구나 읽을 수 있다. 그래서 이 파일에도 비밀을 넣지 않는다.
- 검색엔진: `noindex, nofollow` 메타, 사이트맵에서 제외.
- PR 점검(`tests/check_build.py`)이 계속 막는 것: 화면에 박힌 비밀번호 원문(`DEFAULT_PW=`, `password: "…"` 등), 토큰·키 패턴, 관리 화면·데이터 안의 초기 비밀번호 숫자. 허용하는 것: 해시만 저장하는 `admin/auth.js`.

## 렛츠허브 연동

렛츠허브(`pyw31337/lets`, <https://pyw31337.github.io/lets/>)는 `data/observability/source_registry.json` 에 등록된 주소에서 서비스별 관측 원장을 5분 주기로 읽어 운영 현황을 만든다. 렛츠아트는 이미 등록돼 있다:

`https://raw.githubusercontent.com/pyw31337/art/main/data/observability/latest.json`

원장 계약(`lets/docs/OBSERVED_INGEST_CONTRACT.md`): 실행마다 고유한 `run_id`, 수집 완료 시각 `observed_at`, `stages.collect.status`, 실측 `counts.records`·`counts.increment`. `scripts/record_observability.py` 가 이 형식으로 기록하며, 이번에 선택 항목 `links`(관리 화면·상태 JSON·저장소 주소)를 더했다.

| 주소 | 용도 |
| --- | --- |
| `data/observability/latest.json` | 허브가 읽는 관측 원장 (기존, 형식 변경 없음) |
| `data/admin/status.json` (`lets_art_admin_status_v1`) | 허브·외부 도구용 상세 상태: KPI, 커버리지, 점검 항목(`issues[]`), 출처·기기, 저장소. 공개 읽기 전용, CORS 허용(GitHub Pages) |
| `data/admin/history.json` | 하루 1점씩 쌓는 추이(최근 90일) |

참고: 수집 단계가 `partial`(예: AIC 실패)이면 허브는 렛츠아트를 "수집 미관측"으로 표시한다. 수집이 정상으로 돌아오면 허브 표시도 정상이 된다. 관리 화면의 '렛츠허브 연동' 메뉴에서 이 계약 충족 여부와 허브가 실제로 보는 상태를 바로 확인할 수 있다.

## 갱신 흐름

`daily_ingest.yml`(매일 06:00 KST)·`rebuild_on_ledger.yml` 이 `record_observability.py` 다음에 `scripts/build_admin_status.py` 를 실행하고 `data/` 를 커밋한다. PR 점검도 같은 순서로 만들어 보고 `tests/check_build.py` 로 형식·비밀값을 검사한다.
