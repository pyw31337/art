# 렛츠아트 (Let's Art) — 디지털 액자 미술관

TV·태블릿·모니터를 액자로 바꿔 세계 미술관의 명화를 전체화면으로 감상하는 웹앱(PWA)입니다.
하단 로어서드에 작품 정보가 나오고, 음성 도슨트가 작품 이야기를 들려줍니다.

## 주요 기능
- **디지털 액자** (`frame.html`): 전체화면 · 화면 꺼짐 방지 · 보기 방식 3종(전체보기 / 시네마틱 / 꽉 채우기) · 로어서드 · 음성 도슨트(자막 동기화) · 재생목록 전환 · 키보드/스와이프/리모컨
- **탐색**: 미술관 · 주제 · 작가 · 검색 → 컬렉션에서 바로 액자로 재생
- **작품 상세** (`w/<작품ID>.html`, 작품마다 정적 페이지): 해설, 음성 도슨트(전체 스크립트 + 지금 읽는 문장 포커스), 외부 해설 영상, 출처
- **음성 도슨트**: 미리 합성한 신경망 음성 MP3 + 문장별 시각표로 음성과 자막을 정확히 맞춤. 아직 MP3 가 있는 작품은 일부이고, 없으면 기기 내장 음성으로 읽습니다 (아래 실측 숫자 참고)

## 데이터
<!-- stats:start -->
_빌드 2026-12-23 기준 실측 · `scripts/update_readme_stats.py` 가 자동으로 고칩니다._

- 명화 94,888점 · 풍경 사진 46,817장 · 미술관 197곳 · 작가 5,105명 · 주제 87개
- 이용조건이 확인된 작품 64,864점 · 확인 중(ECO 출처) 0점
- 한국어 해설 17,229점 · 위키백과 보강 956점 · 해설 영상 연결 10,278점
- 미리 녹음한 신경망 음성 도슨트 144점 (나머지는 기기 내장 음성으로 읽어 줍니다)
- 실제 색 팔레트 3,790점
- 마지막 수집: 신규 0점 · 실패한 출처: cma · 차단된 출처: met
<!-- stats:end -->

- 매일 06:00(KST) 메트로폴리탄·클리블랜드·시카고 미술관 오픈액세스에서 신규 작품을 수집합니다. 수집이 실패하면 GitHub 이슈와 실행 요약에 남고, 현재 상태는 [관리 화면(/admin)](https://pyw31337.github.io/art/admin/)에서 볼 수 있습니다. (예전 status.html 은 /admin 으로 넘어갑니다)
- 회사 맥미니·집 아이맥이 원화를 외장하드에 저장하고 R2 에 올립니다 (중복 없이 나눠 처리) → [운영 가이드](docs/COLLECTION_OPERATIONS.md)

## 구조
```
index.html        홈 (시안 A: 시네마)
frame.html        디지털 액자
explore.html      미술관 / 주제 / 작가 / 검색
collection.html   컬렉션 (미술관·주제·작가별 작품 그리드)
w/<작품ID>.html   작품별 상세 페이지 (빌드가 생성)
assets/app/       공통 CSS·JS (core, docent, frame)
data/v2/          웹이 읽는 경량 데이터 (build_site_data.py 가 생성)
scripts/collect/  오픈액세스 수집기 (노드별 원장)
scripts/node/     맥 수집 노드 에이전트 (외장하드 + R2), launchd 설치
scripts/vault/    외장하드 병합
scripts/enrich/   위키백과 보강 · 팔레트 · 음성 도슨트 합성
scripts/media/    유튜브 해설 채널 수집
config/           노드 분담 · R2 무료 티어 예산
design/mockups/   메인 화면 시안 B, C
docs/SITE_ARCHITECTURE.md  기획 · 정보구조 · 설계
admin/            관리 화면 (읽기 전용 · 화면 잠금) — 개요·수집·배포·품질·저장소·렛츠허브 연동
status.html       /admin 으로 넘기는 안내 페이지
tests/            빌드 결과 점검 (PR 마다 자동 실행)
```

## 로컬 실행
```bash
python3 scripts/collect/open_access_collector.py --per-source 50   # (선택) 신규 수집
python3 scripts/build_site_data.py                                   # data/v2 생성
python3 tests/check_build.py                                         # 빌드 결과 점검
python3 -m http.server 8000                                          # http://localhost:8000
```

자세한 설계와 수집이 멈췄던 원인은 [docs/SITE_ARCHITECTURE.md](docs/SITE_ARCHITECTURE.md)를 참고하세요.
