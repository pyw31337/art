# 렛츠아트 (Let's Art) — 디지털 액자 미술관

TV·태블릿·모니터를 액자로 바꿔 세계 미술관의 명화를 전체화면으로 감상하는 웹앱(PWA)입니다.
하단 로어서드에 작품 정보가 나오고, 음성 도슨트가 작품 이야기를 들려줍니다.

## 주요 기능
- **디지털 액자** (`frame.html`): 전체화면 · 화면 꺼짐 방지 · 보기 방식 3종(전체보기 / 시네마틱 / 꽉 채우기) · 로어서드 · 음성 도슨트(자막 동기화) · 재생목록 전환 · 키보드/스와이프/리모컨
- **탐색**: 미술관 · 주제 · 작가 · 검색 → 컬렉션에서 바로 액자로 재생
- **작품 상세**: 해설, 도슨트 듣기, 출처와 이용조건

## 데이터 (빌드 2026-11-29 기준 실측)
- 작품 12,198점 · 미술관 12곳 · 작가 614명 · 주제 16개
- 한국어 해설이 있는 작품 75점
- 매일 06:00(KST) 메트로폴리탄·클리블랜드·시카고 미술관 오픈액세스에서 신규 작품을 수집합니다.

## 구조
```
index.html        홈 (시안 A: 시네마)
frame.html        디지털 액자
explore.html      미술관 / 주제 / 작가 / 검색
collection.html   컬렉션 (미술관·주제·작가별 작품 그리드)
work.html         작품 상세
assets/app/       공통 CSS·JS (core, docent, frame)
data/v2/          웹이 읽는 경량 데이터 (build_site_data.py 가 생성)
scripts/collect/  오픈액세스 수집기
scripts/enrich/   팔레트 추출
design/mockups/   메인 화면 시안 B, C
docs/SITE_ARCHITECTURE.md  기획 · 정보구조 · 설계
```

## 로컬 실행
```bash
python3 scripts/collect/open_access_collector.py --per-source 50   # (선택) 신규 수집
python3 scripts/build_site_data.py                                   # data/v2 생성
python3 -m http.server 8000                                          # http://localhost:8000
```

자세한 설계와 수집이 멈췄던 원인은 [docs/SITE_ARCHITECTURE.md](docs/SITE_ARCHITECTURE.md)를 참고하세요.
