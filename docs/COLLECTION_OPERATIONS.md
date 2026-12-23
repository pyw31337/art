# 렛츠아트 수집·운영 가이드 (회사 맥미니 + 집 아이맥 + GitHub Actions)

> 처음 설정은 [SETUP_MANUAL.md](SETUP_MANUAL.md), 음성 품질 검토는 [VOICE_RESEARCH.md](VOICE_RESEARCH.md) 를 보세요.

## 1. 한눈에 보기

```
                 ┌─────────────── GitHub (pyw31337/art, main) ───────────────┐
                 │ data/catalog/ci/works.jsonl            ← Actions: 매일 신규 작품 발견 │
                 │ data/catalog/office-macmini/*.jsonl    ← 회사 맥미니 원장           │
                 │ data/catalog/home-imac/*.jsonl         ← 집 아이맥 원장             │
                 │ data/v2/*, w/*.html                    ← Actions 가 빌드 (사이트)    │
                 └───────────────────────────────────────────────────────────┘
                        ▲ git push (자기 폴더만)               ▲ git push (자기 폴더만)
 회사 맥미니 ── 회사 외장하드 LETS_DATA_VAULT ──┐   ┌── 집 외장하드 LETS_DATA_VAULT ── 집 아이맥
                                             └─ merge_vault.py ─┘ (회사 → 집 합치기)
                        │ 업로드 (SHA-256 이름)                  │
                        └──────────► Cloudflare R2 (att/v1/blobs/<sha256>.webp|.mp3) ◄─┘
```

| 단계 | 누가 | 결과 |
|---|---|---|
| 신규 작품 발견 (메타데이터) | GitHub Actions 매일 06:00, 맥에서도 가능 | `data/catalog/<node>/works.jsonl` |
| 원화 다운로드 → RULE #74 WebP → 외장하드 저장 → R2 업로드 | 회사 맥미니 / 집 아이맥 | 외장하드 `blobs/`, R2, `data/catalog/<node>/media.jsonl` |
| 위키백과 해설 보강, 유튜브 해설 영상 수집, 팔레트 | GitHub Actions | `data/enrich/*`, `data/media/*` |
| 신경망 음성 도슨트 MP3 | 맥 (또는 R2 Secrets 를 넣은 Actions) | 외장하드 `audio/`, R2, `data/catalog/<node>/audio.jsonl` |
| 사이트 빌드 | Actions (매일 + 맥이 원장을 푸시할 때마다) | `data/v2/`, `w/<작품ID>.html`, `sitemap.xml` |

## 2. 중복이 생기지 않는 이유

1. **작품 ID 가 전 세계에서 하나**: `met_436535`, `aic_27992`, `cma_135382` 처럼 `<미술관>_<미술관 객체번호>`. 회사에서 수집하든 집에서 수집하든 같은 작품은 같은 ID 라서 빌드할 때 하나로 합쳐진다.
2. **이미지·음성 파일 이름이 내용의 SHA-256**: 같은 파일은 외장하드에도 R2 에도 한 번만 저장된다. R2 에 올리기 전에 같은 이름이 있는지 먼저 확인한다.
3. **일을 나눠 맡는다**: `crc32(작품ID) % 2` 가 0 이면 회사 맥미니, 1 이면 집 아이맥 담당 (`config/nodes.json`). 자기 몫을 다 하면 상대 몫 중 2일 넘게 밀린 작품을 상대 대기열의 **끝에서부터** 돕는다 (상대는 앞에서부터 처리하므로 겹칠 일이 거의 없다).
4. **기록 파일이 기기별로 따로**: 각 기기는 `data/catalog/<자기 이름>/` 에만 쓴다. 두 기기와 Actions 가 동시에 푸시해도 git 충돌이 나지 않는다.
   원장(`works.jsonl`·`photos.jsonl`)은 하루 1~2MB 씩 자라므로, 한 파일이 20MB 를 넘으면 `works-0001.jsonl` 처럼 굳히고 새 파일에 이어 쓴다(`catalog.append_ledger()`).
   GitHub 은 한 파일 100MB 를 넘으면 푸시를 거절한다 — 2026-12-14 `works.jsonl` 이 100.09MB 가 되어 collect 작업이 막혔고, 조각으로 나눠 해결했다.
   읽을 때는 항상 `catalog.read_ledger()` / `catalog.load_catalog()` 를 쓴다(굳힌 조각 → 지금 조각 순서). 이미 커진 파일은 `python3 scripts/ops/ledger_split.py data/catalog/<노드>/works.jsonl` 로 나눈다.
5. 기기는 매번 시작할 때 `git pull` 로 다른 기기의 기록을 받아 "이미 처리된 작품"을 건너뛴다.

## 3. 기기 설치 (각 맥에서 1회)

```bash
cd ~/Developer/art && git pull
bash scripts/node/install_launchd.sh office-macmini     # 집 아이맥에서는 home-imac
```

설치 스크립트가 하는 일: `~/.letsart_node` 에 기기 이름 기록 → Pillow·boto3·edge-tts 설치 → `~/.letsart/r2.env` 템플릿 생성 → 2시간마다 실행되는 launchd 등록.

그다음 `~/.letsart/r2.env` 에 **새로 발급한** R2 키를 넣고 (아래 6번 참고), 최초 1회 R2 사용량을 측정합니다.

```bash
python3 scripts/node/letsart_node.py measure-r2   # R2 실제 사용량 → data/state/r2_usage.json (무료 티어 계산 기준)
python3 scripts/node/letsart_node.py status       # 기기 이름 · 담당 · 외장하드 · R2 · 밀린 작업 확인
python3 scripts/node/letsart_node.py run          # 수동 1회 실행 (평소엔 launchd 가 2시간마다)
```

외장하드는 `/Volumes/*/LETS_DATA_VAULT/services/art` 를 자동으로 찾습니다. 이름이 다르면 `~/.letsart_vault_path` 에 경로를 적거나 `LETSART_VAULT_ROOT` 를 지정하세요. v1 수집기가 외장하드에 저장해 둔 원화(`blobs/<sha256>.webp`)는 다시 받지 않고 그대로 R2 에 올립니다.

로그: `~/Library/Logs/letsart-node.log`

## 4. 외장하드 두 대 합치기

> 회사 외장하드는 2026-12 에 반납했다. 아래는 다른 외장하드를 합칠 때 쓰는 방법이다.

두 외장하드를 집 아이맥에 같이 연결한 뒤:

```bash
python3 scripts/vault/merge_vault.py \
  --src "/Volumes/회사외장하드/LETS_DATA_VAULT/services/art" \
  --dst "/Volumes/LETS-Developer/LETS_DATA_VAULT/services/art" --dry-run   # 먼저 미리보기
python3 scripts/vault/merge_vault.py --src "…회사…" --dst "…집…"                 # 실제 병합
```

- 원화·썸네일·음성: 집 하드에 없는 파일만 복사하고, 복사 후 SHA-256 을 다시 계산해 손상을 확인합니다.
- 기록(ledger): 줄 단위로 합칩니다. 같은 줄은 한 번만 들어갑니다.
- 몇 번을 실행해도 결과가 같습니다. 회사 하드가 계속 쌓이면 주기적으로 다시 돌리면 됩니다.
- 결과는 `manifests/merge-<시각>.json` 에 남습니다.

git 쪽 기록(어떤 작품을 누가 처리했는지)은 이미 GitHub 로 공유되므로 따로 합칠 필요가 없습니다.

## 5. 무료 티어 안에서 운영하기

| 서비스 | 무료 한도 (2026-11 기준, 바뀔 수 있음) | 렛츠아트 사용 방식 |
|---|---|---|
| Cloudflare R2 | 저장 10GB-월 무료, 초과분 $0.015/GB·월, 쓰기(Class A) 100만/월, 읽기(Class B) 1,000만/월, 송신 무료 | `config/r2_budget.json`: 저장 상한 **30GB** (2026-12-13 에 20GB → 30GB · 실측 20.02GB 로 20GB 선을 넘어섬 · 그중 음성 2.5GB), 월 쓰기 80만, 실행당 업로드 400점. 상한에 닿으면 외장하드에만 저장하고 사이트는 미술관 CDN 이미지를 그대로 씀. 10GB 를 넘는 만큼은 과금(30GB 기준 월 약 $0.30) |
| GitHub Actions | 공개 저장소 무료 | 하루 1회 + 기기 푸시 시 재빌드 |
| GitHub Pages | 사이트 1GB, 월 100GB 전송 권장 | 이미지·음성은 R2/미술관 CDN 에서, Pages 는 HTML·JSON 만 (작품 페이지 약 4KB × 작품 수). 배경음악 16곡(54.9MB)도 2026-12-13 에 R2 오디오 버킷(`letsart-audio`)으로 옮겨 배포물에서 뺐다 |
| 미술관 API | Met 초당 80회 권장, AIC·CMA 공개 | 수집기는 훨씬 느리게 호출 |
| 위키데이터·위키백과 | 공개 (과도한 요청 시 429) | 하루 작품 1,500 · 작가 200 조회, 실패 항목은 30일 뒤 재시도 |
| YouTube Data API | 하루 10,000 유닛 | 키가 없으면 RSS(채널별 최근 15개). 키가 있으면 채널 전체 업로드 목록 (50개당 1유닛) |

이미지 1점당 평균: 원화 WebP 약 100~600KB + 썸네일 약 25KB. 음성 도슨트 1분당 약 360KB.

## 6. 보안 — R2 키 교체 필요

이전 버전 스크립트 4개(`sync_rule74_r2.py` 등)에 **R2 접근 키와 비밀 키가 코드에 그대로 적혀 공개 저장소에 올라가 있었습니다.** 코드에서는 지웠지만 git 기록에는 남아 있으므로:

1. Cloudflare 대시보드 → R2 → API 토큰에서 기존 토큰을 **삭제(폐기)** 하고 새로 발급합니다.
2. 새 키는 각 맥의 `~/.letsart/r2.env` 와 GitHub 저장소 Settings → Secrets → Actions (`R2_ENDPOINT`, `R2_ACCESS_KEY`, `R2_SECRET_KEY`) 에만 넣습니다.
3. 버킷 사용량에 이상이 없는지 확인합니다.

## 7. 음성 도슨트

### 엔진 검토

| 엔진 | 자연스러움 | 비용 | 비고 |
|---|---|---|---|
| 브라우저 내장 음성 (Web Speech) | 기기마다 다름 (윈도우·안드로이드 기본 음성은 기계적) | 무료 | 실시간 합성. 문장 시작 시점을 정확히 알기 어려워 자막과 어긋나기 쉬움 → **폴백으로만 사용** |
| **Microsoft 신경망 음성 (edge-tts)** | 높음 (ko-KR SunHi/InJoon/Hyunsu) | 무료, 키 불필요 | **현재 기본.** 비공식 경로라 막히면 아래 Azure 로 전환 |
| Azure AI Speech | 위와 같은 음성 | 무료(F0) 등급에 월 일정량 포함 | 공식 API. `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION` 설정 후 `--provider azure` |
| Google Cloud TTS (WaveNet/Neural2) | 높음 | 월 일정량 무료, 결제 계정 필요 | 필요 시 추가 가능 |
| 네이버 클로바 보이스, ElevenLabs, OpenAI TTS | 매우 높음 | 유료 | 무료 티어 운영 기준에서 제외 |

### 방식: 미리 합성 + 문장별 시각표
- 작품마다 도슨트 문장을 **한 문장씩** 합성해 MP3 하나로 잇고, 각 문장이 시작하는 시각(ms)을 기록합니다. MP3 가 고정 비트레이트(48kbps)라 `바이트 ÷ 6000 = 초` 로 정확히 계산됩니다 (실측: 계산 91.248초 = 실제 91.248초).
- 재생 중에는 매 프레임 `currentTime` 을 시각표와 비교해 지금 읽는 문장에 포커스를 둡니다. 문장을 누르면 그 위치로 이동합니다.
- MP3 가 아직 없는 작품은 기기 음성으로 읽되, 문장이 **실제로 소리 나기 시작한 순간**(onstart)에 포커스를 옮깁니다 (이전에는 요청 시점에 옮겨서 자막이 앞서 갔습니다).
- 스크립트가 바뀌면(위키백과 보강 등) 시각표 키가 달라져 자동으로 다시 만듭니다.

```bash
python3 scripts/enrich/generate_docent_audio.py --limit 40                    # 해설이 풍부한 작품부터
python3 scripts/enrich/generate_docent_audio.py --voice ko-KR-InJoonNeural     # 남성 음성
python3 scripts/enrich/generate_docent_audio.py --provider azure               # 공식 API
```

### 도슨트 내용 구성 (scripts/build_site_data.py → docent_script)
작품 소개 → 제작 연도·재료 → 소장처 → 작품 이야기(큐레이션) → **위키백과 한국어 작품 설명** → 도슨트·작품 해설 →
(한국어 해설이 짧으면) **작가 이야기**(큐레이션 또는 위키백과) → (한국어 자료가 없으면) 미술관·위키백과 영문 해설(영어 신경망 음성).
괄호 속 원어·생몰년·각주는 읽지 않습니다 (화면에는 그대로 표시).

## 8. 외부 해설 콘텐츠 (유튜브·틱톡·인스타그램 등)

| 플랫폼 | 수집 방식 | 파일 |
|---|---|---|
| YouTube | `data/media/channels.json` 의 채널을 매일 수집 (RSS, 키가 있으면 전체 업로드) | `data/media/youtube_videos.json` |
| TikTok · Instagram · 네이버TV · 팟캐스트 · 블로그 | 공개 수집 API 가 없어 직접 등록 | `data/media/manual_links.json` |

- 채널 추가: `channels.json` 에 `{"platform": "youtube", "handle": "@채널핸들", "name": "채널 이름"}` 한 줄. 채널 ID 는 자동으로 채워집니다.
- 작품 연결 규칙: 영상 **제목**에 작품 한국어 제목이 있으면 연결합니다. 흔한 제목(자화상·수련 등)이거나 같은 제목 작품이 여럿이면 작가 이름도 함께 있어야 합니다. 설명란에만 제목이 있으면 제목에 작가 이름이 있을 때만 연결합니다. 작가 연결은 영상 제목에 작가 이름이 있을 때만 합니다.
- 작품 페이지에는 연결된 영상(페이지 안에서 재생, youtube-nocookie)과 YouTube·TikTok·네이버 영상 검색 바로가기를 보여줍니다.
- 저작권: 영상은 원 채널로 재생·링크만 하고, 내용을 복제하지 않습니다.

## 9. 풍경 사진 갤러리

| 소스 | 키 | 라이선스 | 수집 |
|---|---|---|---|
| 위키미디어 공용 '알찬 사진' | 불필요 | CC BY / BY-SA / CC0 / PD | 테마별 분류(산·호수, 바다, 숲, 폭포, 도시·건축, 노을, 밤하늘, 눈, 사막) |
| NASA 이미지 라이브러리 | 불필요 | 퍼블릭 도메인 | 우주·오로라·지구 |
| Pexels / Unsplash | `PEXELS_API_KEY` / `UNSPLASH_ACCESS_KEY` | 각 사 라이선스(무료 사용) | 키를 넣으면 자동 추가 |

- 가로로 넓고(가로/세로 ≥ 1.25) 가로 1,600px 이상인 사진만 모읍니다. 이미지는 각 CDN 에서 직접 보여줘서 저장 비용이 0원입니다.
- 사진마다 작가·라이선스·원본 링크를 저장하고, 액자 화면 오른쪽 아래와 작품 페이지에 항상 표시합니다 (CC BY/BY-SA 의 출처 표기 의무).
- 매일 테마·소스별 최대 120장씩 쌓입니다 (`scripts/collect/photo_collector.py`, 원장 `data/catalog/<node>/photos.jsonl`).

## 10. 내 액자 (개인 설정)

`settings.html` — 계정 없이 이 브라우저(localStorage·IndexedDB)에 저장합니다.
- **내 재생목록**: 사진 테마·그림 주제·미술관·작가·즐겨찾기를 골라 묶음. 액자의 재생목록 고르기 맨 위에 나옵니다.
- **배경음악**: 기본 제공 6곡, 인터넷 주소(mp3 등), 내 기기 음악 파일(IndexedDB). 도슨트가 말할 때 자동으로 소리를 줄입니다.
- **액자 기본 설정**, **즐겨찾기**(작품 페이지·액자의 ♥).
- **설정 파일 내려받기/가져오기**: `letsart-settings-YYYY-MM-DD.json`. 다른 기기에서 가져오면 그대로 이어집니다 (덮어쓰기 또는 합치기). 내 기기 음악 파일은 용량 때문에 포함되지 않습니다.

## 11. 이미지가 안 받아질 때 (실패 분류·복구)

`letsart_node.py materialize` 는 실패를 두 종류로 나눠 기록합니다. 이 구분이 대기열이 막히지 않게 하는 핵심입니다.

| 종류 | 예 | 처리 |
|---|---|---|
| **영구 실패** `PermanentDownload` | 400·401·403·404·410, 봇 차단(Anubis·Cloudflare) HTML, 이미지가 아닌 응답 | `포기 횟수 +1` → 서로 다른 회차에서 3회면 `image_missing.json` 으로 30일 제외 |
| **일시 장애** `TransientDownload` | 연결 거부·DNS·시간 초과, 5xx·429, 호스트 다운 스킵 | `포기 횟수 그대로`, 6시간 쿨다운 뒤 다시 시도 (기관이 한 시간 죽었다고 그 기관 작품 수백 점이 30일 빠지지 않게) |

복구 경로

1. **Met** — 원본 주소가 404면 Open Access API 의 `primaryImage`·`primaryImageSmall` 로 다시 찾아 받고, 그 주소를 `data/enrich/met_image_urls/<노드>.jsonl` 에 남깁니다(사이트가 죽은 주소 대신 이 주소를 씁니다).
2. **유럽아나(`eu_`)** — 원본 기관이 닫혔으면(404·401·403·봇 차단·폐쇄 호스트) 유럽아나가 수집 당시 보관한 **미리보기**(`api.europeana.eu/thumbnail/v2/url.json?uri=…`, 폭 400px)로 살립니다. 원장에 `lowres: true · preview: true · preview_url · origin_url` 로 남고, 사이트 데이터에도 `lowres` 가 전달됩니다. 일시 장애는 원본 화질을 포기하지 않도록 **세 번째 시도부터** 보관본을 씁니다.
3. **이미지 자리에 PDF** — 첫 페이지만 PyMuPDF 로 렌더링해 씁니다(렌더러가 없는 기기면 그냥 실패 처리).
4. **위키미디어 썸네일 404** — 원본 파일 주소로 한 번 더, **AIC IIIF** — `info.json` 폭 이하로 요청.

대기열에서 빠진 작품 되돌리기

```bash
python3 scripts/node/letsart_node.py retry-missing --source eu            # 미리보기
python3 scripts/node/letsart_node.py retry-missing --source eu --apply    # 적용
python3 scripts/node/letsart_node.py materialize --work eu_5bcad6c7f0c2dc76   # 한 작품만 끝까지
python3 scripts/node/letsart_node.py status                                # 남은 대기·이미지 없음 수
```

유럽아나 저장본은 폭 400px 이라 화면에서 크게 보면 부드럽습니다. 원본 기관이 다시 열리면 `lowres` 기록을 보고 고화질로 교체하면 됩니다(원장에 `origin_url` 이 남아 있습니다).

## 8. Pexels 배경화면 (API 키 없이 공개 웹 수집)

Pexels 신규 API 키 발급이 중단된 2026-12 기준으로, `scripts/collect/pexels_wallpaper_collector.py` 가 **공개 웹페이지의 JSON**(`<script id="__NEXT_DATA__">` 또는 검색 페이지의 Next.js 데이터 JSON)을 읽어 고화질 배경화면을 수집합니다. 이미지는 Pexels 공개 CDN(`images.pexels.com`) 주소를 그대로 쓰고(핫링크, 저장 비용 0), 사진가 크레딧·원문 링크·색·태그·방향(가로/세로)을 원장에 저장합니다.

- 분류: `config/themes.json` 의 `group: "wallpaper"` 테마(`wp-*`) 규칙(`wp_rx` 제목·설명·태그, `wp_lum_max` 대표색 밝기)으로 10개 분위기(어두운 밤·블랙 / 우주·별 / 자연·풍경 / 바다·물결 / 노을·하늘 / 꽃·정원 / 도시·건축 / 미니멀·추상 / 파스텔·따뜻한 감성 / 겨울·눈)에 자동 분류합니다. 테마에 안 맞는 사진(음식·기기 목업 등)은 DB에 넣지 않습니다.
- 원장: `data/catalog/<node>/photos.jsonl` · 상태: `data/state/<node>/pexels_wallpaper_state.json`
- 실행 경로 3가지
  1. `--input-dir DIR` — 브라우저 세션에서 저장해 둔 JSON/HTML 페이지를 적재
  2. `--web` — Playwright(헤드리스 크롬)로 `pexels.com/ko-kr/search/<검색어>/?page=N` 을 열어 증분 수집. `scripts/node/letsart_node.py` 의 사진 단계가 2시간마다 `--web --max-queries 6 --per-query 2`(10분 상한)로 이 경로를 함께 호출합니다(Playwright 가 없는 기기는 스스로 건너뜀: `python3 -m pip install playwright && python3 -m playwright install chromium`).
     - **Cloudflare 연속 요청 차단 대응(2026-12-20)**: 한 컨텍스트에서 연속 `page.goto` 하면 2번째 요청부터 403 `잠시만 기다리십시오…` 챌린지로 막히고 `__NEXT_DATA__` 가 없어집니다(특히 `/ko-kr/discover/wallpapers/` 는 첫 요청부터 403). 그래서 `--web` 은 ①검색어 61개 풀에서 미완료·가장 오래전 검색어 **`--max-queries`(기본 6)개**를 날짜 시드 로테이션으로 골라 검색어당 **`--per-query`(기본 2)쪽**까지 처리하고, ②요청 사이에 **4~8초 랜덤 간격**(`--delay-min/--delay-max`), ③**요청(쪽)마다 새 browser context**(ko-KR·Asia/Seoul·1440×900·실제 크롬 버전에 맞춘 macOS UA), ④검색은 정식 주소 `/ko-kr/search/?q=<검색어>&page=N` 만 사용합니다(경로형 `/search/<검색어>/?page=2` 는 검색어에 따라 410 빈 결과, `/discover/wallpapers/` 는 403). `__NEXT_DATA__` 누락·챌린지를 감지하면 `--retry-wait`(기본 15초) 뒤 새 컨텍스트로 1회 재시도하고, 그래도 막히면 **이번 실행만 깔끔히 중단**하며 그때까지의 성공분(원장 쪽마다 즉시 기록, 상태 저장)은 그대로 남깁니다. `--dry-run` 은 원장·상태에 쓰지 않습니다.
     - **수집량(2026-12-20 확대)**: 회차당 최대 6검색어×2쪽 = 12요청(약 1.5~2분) → 노드가 2시간마다 돌아 하루 최대 144쪽(검색 결과 약 24장/쪽 → 하루 최대 약 3,400장 후보)까지 늘었습니다. 이전 기본값(3검색어×1쪽 = 하루 최대 36쪽, 약 850장)의 4배입니다. 검색어 풀은 23개→61개로 넓혔고(`config/themes.json` 의 `wp_rx` 에도 계절·꽃 이름 등 키워드를 보강) 검색어 하나가 끝까지 소진(`done`)돼도 다른 검색어가 이어집니다. **아이맥 실측(2026-12-20 12:54)**: 6검색어×2쪽 = 12요청 97초 · 차단 0 · 신규 229장(쪽당 약 19장, 중복 자동 제외, 원장 중복 0). 같은 날 수정 전 설정(3검색어×1쪽) 실행은 68장이었습니다. 라이브 배경화면은 861장(00:41)→929장(12:37)→1,158장(12:59)으로 늘었습니다.
     - **화면 반영 주기**: Pexels 원장은 노드가 2시간마다 `data/catalog/home-imac/photos.jsonl` 로 푸시하고, 그 푸시가 `rebuild_on_ledger.yml`(build_site_data) → `pages_slim.yml`(배포)을 차례로 깨워 **2시간 주기(노드 회차 직후 수 분 내)** 로 화면·렛츠뮤직 피드에 반영됩니다. 06:00 일일 수집(`daily_ingest.yml`)을 기다리지 않습니다.
     - **테마별 샤딩(2026-12-21)**: 배경화면이 수만 장으로 늘어나도 화면이 목록 전체를 받지 않도록 테마 목록을 페이지로 나눕니다. `WALLPAPER_THEME_MAX = 50000`(테마 `count` 는 상한 전 실제 수), `WALLPAPER_PAGE_SIZE = 600`. · `data/v2/lists/theme/wp-*.json` = 인덱스(0쪽 `items` + `meta.orient_counts`·`pages`·`page_size`·`shard_base`) · `data/v2/lists/wp/<wp-id>/<n>.json`(n≥1) = 다음 쪽 샤드. `wallpapers.html` 은 인덱스만 먼저 받고 스크롤할 때 `LA.listShard()` 로 다음 쪽을 이어 받으며, 액자(`frame.html`)·컬렉션(`collection.html`)은 인덱스를 먼저 쓰고 필요할 때 샤드를 합칩니다(컬렉션은 `더 보기`에서 지연 로딩). 배경화면 목록 항목은 경량 형식(`i·t·a·th·r·wp·wt·wo`)이고 `im`(2400px)·`m` 등은 `core.js` 가 채웁니다. 렛츠뮤직 피드는 인덱스 0쪽에서 상위 80/60장만 골라 씁니다. 빌드의 `wallpaper_order` 는 `deque` 로 O(n)(예전 `pop(0)` 의 O(n²)).
  3. `--api` — `PEXELS_API_KEY` 가 생기면 공식 API(v1/search)로도 수집
- GitHub Actions `daily_ingest.yml` collect job 도 `Collect scenic photos` 단계 뒤에서 Playwright 설치 + `python scripts/collect/pexels_wallpaper_collector.py --web --max-queries 6 --per-query 2`(timeout 12분, `continue-on-error`)를 매일 06:00 KST 1회 돌립니다. 차단을 감지하면 그 실행만 깔끔히 중단하고 성공분(원장·상태)은 그대로 남깁니다(2026-12-21 웹 커밋 `05a032e`).
- 화면: `wallpapers.html`(분위기·화면 비율 필터), `explore.html?tab=theme` 의 배경화면 그룹, `collection.html?type=theme&id=wp-*`(비율 필터), `frame.html?list=theme:wp-*`(화면을 꽉 채우는 배경화면 모드·크레딧만), 렛츠뮤직 액자 '배경' 테마의 '배경 테마' 선택.

## 보강 단계의 입력(data/v2)과 정체 감지 (2026-12-22)
- `data/v2` 는 git 에 없다(2026-12-15~). 이를 읽는 단계(초점·색·아바타·해설 번역·구어체·음성·작가 요약)는 **같은 실행 안에서 먼저 빌드**해야 한다. 없으면 바로 실패하거나 대상 0건으로 조용히 끝난다.
  - GitHub Actions: `daily_ingest.yml` publish job 은 빌드 → 초점·색·아바타 → 최종 빌드 순서다(`tests/check_build.py` 가 순서를 검사).
  - 맥 노드: `letsart_node.py` 의 `ensure_site_data()` 가 하루 1회 `LETSART_PAGES=none` 으로 만든다(git 추적 파일은 건드리지 않음). 결과는 하트비트 `materialize.site_data` 에 남는다.
- 해설·음성·초점·색 수치가 3일 이상 그대로면 관리 화면에 '높음'으로 뜨고 `pipeline-health` 이슈에 적힌다(`scripts/lib/stall.py`).

## 볼트에서 사라진 원화 다시 받기 (2026-12-23)
- 집 아이맥의 정기 실행(2시간마다)이 `letsart_node.py` 의 `refetch_lost` 단계에서, 원장에는 있는데 볼트에 없는 원화를 최대 40분씩 채운다(`--refetch-minutes`, 0 이면 끔).
- R2 에 있는 작품은 R2 에서, 없으면 미술관에서 받는다. 원장이 'R2 에 있다'고 말하는데 실제로 없으면 R2 에도 다시 올린다.
- 미술관이 이미지를 바꿔 내용이 달라졌으면 원장에 `replaces`(이전 해시)를 단 줄을 덧붙인다. 이전 줄은 지우지 않는다.
- 실패는 `data/state/<노드>/refetch_failed.json` 에 남고 하루 뒤 다시 시도한다. 주소가 없다고 세 번 확인되면 30일 쉰다. 진행 상황은 `heartbeat.json` 의 `materialize.refetch` 에서 본다.
