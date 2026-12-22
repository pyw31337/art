# 렛츠아트 설정 매뉴얼 (따라 하기)

> **2026-11-30 회사 → 집 이관 중**: 오늘 순서는 [MIGRATION_2026-11-30.md](MIGRATION_2026-11-30.md) 를 따르세요 (인계 → 복사·검증 → 아이맥 설치 → 두 대 운영 → 회사 종료).

작업 순서: **① R2 키 교체 → ② GitHub Secrets 등록 → ③ 집 아이맥 설치**.
> 2026-11-29 부터 수집은 **집 아이맥 한 대**가 전부 맡습니다 (`config/nodes.json`: home-imac 만 active). 회사 맥미니는 예전 수집기를 끄기만 하면 됩니다(3-1). 나중에 회사 맥미니도 함께 돌리려면 맨 아래 '두 대로 나눠 돌리기'를 보세요.
소요 시간: ① 5분, ② 10분(선택 키 포함 20분), ③ 20~30분.

---

## ① Cloudflare R2 키 교체 (긴급)

이전 스크립트에 R2 키가 그대로 적혀 공개 저장소에 올라가 있었습니다. 코드에서는 지웠지만 git 기록에는 남아 있으니, **그 키를 폐기하고 새 키를 만듭니다.** 폐기하면 기록에 남은 키는 쓸모가 없어집니다.

### 1-1. 새 키 만들기
1. https://dash.cloudflare.com 로그인 → 왼쪽 메뉴 **R2 Object Storage** → **Overview(개요)**
2. 오른쪽 **API** 버튼(또는 **Manage API tokens / R2 API 토큰 관리**) 클릭
3. **Create API token (API 토큰 생성)** — 계정 토큰(Account API token)을 고르면 됩니다
   - Token name: `letsart-node`
   - Permissions: **Object Read & Write**
   - Specify bucket(s): **Apply to specific buckets only** → `letsart-masterpieces`
   - TTL: Forever (또는 원하는 기간)
4. **Create** 를 누르면 다음 세 값이 한 번만 표시됩니다. 메모장에 잠시 복사해 두세요.
   - **Access Key ID** → `R2_ACCESS_KEY`
   - **Secret Access Key** → `R2_SECRET_KEY`
   - **S3 endpoint** `https://<계정ID>.r2.cloudflarestorage.com` → `R2_ENDPOINT`

### 1-2. 옛 키 폐기
1. 같은 **API 토큰** 목록에서 기존 토큰을 찾습니다. R2 토큰의 Access Key ID 는 토큰 ID 와 같고, 유출된 키는 **`ef93d72d…`** 로 시작합니다.
2. 오른쪽 **⋯ → Delete(삭제)/Revoke**. 어떤 토큰인지 헷갈리면 방금 만든 `letsart-node` 외의 R2 토큰을 모두 삭제해도 됩니다 (새 키로 모든 곳을 바꿀 것이므로).
3. **R2 → letsart-masterpieces → Metrics/Objects** 에서 모르는 파일이 늘지 않았는지 확인합니다.

---

## ② GitHub 저장소 Secrets 등록

GitHub Actions(매일 06:00 자동 실행)가 R2 에 음성 도슨트를 올리고, 사진·영상을 더 많이 모으도록 합니다.

1. https://github.com/pyw31337/art → **Settings** → 왼쪽 **Secrets and variables → Actions**
2. **New repository secret** 을 눌러 하나씩 추가합니다 (Name 은 대소문자까지 똑같이).

| Name | Value | 필수 |
|---|---|---|
| `R2_ENDPOINT` | `https://<계정ID>.r2.cloudflarestorage.com` | ✅ |
| `R2_ACCESS_KEY` | ①의 Access Key ID | ✅ |
| `R2_SECRET_KEY` | ①의 Secret Access Key | ✅ |
| `YOUTUBE_API_KEY` | 아래 2-1 | 선택 — 해설 채널의 지난 영상 전체 수집 |
| `PEXELS_API_KEY` | 아래 2-2 | 선택 — Momentum 같은 풍경 사진 추가 |
| `UNSPLASH_ACCESS_KEY` | 아래 2-3 | 선택 — 풍경 사진 추가 |
| `NPS_API_KEY` | 아래 2-5 | 선택 — 없어도 공용 키로 하루 1번 국립공원 사진 수집 |

### 2-1. YouTube Data API 키 (무료, 하루 10,000 유닛)
1. https://console.cloud.google.com → 상단 프로젝트 선택 → **새 프로젝트** `letsart`
2. **API 및 서비스 → 라이브러리** → `YouTube Data API v3` 검색 → **사용**
3. **API 및 서비스 → 사용자 인증 정보 → 사용자 인증 정보 만들기 → API 키**
4. 만든 키 **수정 → API 제한사항: 키 제한 → YouTube Data API v3 만 선택 → 저장** (키가 새어도 다른 곳에 못 쓰게)
5. 결제 정보 등록은 필요 없습니다.

**수집 로그에 `이 키는 YouTube Data API 를 쓸 권한이 없습니다 [ACCESS_DENIED]` 가 보이면** (구글 응답: Permission denied on the service)
- 키를 만든 **바로 그 프로젝트**에서 2번(YouTube Data API v3 **사용**)을 했는지 확인합니다. 상단 프로젝트 이름이 키를 만든 프로젝트와 같아야 합니다.
- 키 **수정 → API 제한사항**에 `YouTube Data API v3` 가 들어 있는지 확인합니다. Gemini·지도 등 다른 API만 골라져 있으면 이 오류가 납니다.
- **애플리케이션 제한사항**은 `없음`이어야 합니다 (웹사이트·IP 제한이 있으면 GitHub 서버에서 못 씁니다).
- 그래도 안 되면 새 프로젝트에서 1~4번을 다시 하고, GitHub Secrets 의 `YOUTUBE_API_KEY` 값을 새 키로 바꿉니다.
- 키를 못 쓰는 동안에도 RSS 로 채널별 최근 15개는 계속 모입니다.

### 2-2. Pexels API 키 (무료)
https://www.pexels.com/api/ → 가입/로그인 → **Your API Key** 복사. 시간당 200회, 월 20,000회.

### 2-3. Unsplash Access Key (무료)
https://unsplash.com/developers → **Your apps → New Application** → 약관 동의 → **Access Key** 복사. 데모 등급은 시간당 50회 (그래도 하루 수백 장).

### 2-5. NPS(미국 국립공원관리청) API 키 (선택, 무료)
없어도 공용 `DEMO_KEY` 로 하루 1번 공원 사진 목록을 받아 수집합니다. 넣으면 시간당 1,000회까지 쓸 수 있습니다.
https://www.nps.gov/subjects/developer/get-started.htm → 이름·이메일 입력 → 메일로 온 키를 Secrets `NPS_API_KEY` 에 넣습니다.
수집 대상은 **'NPS' 표기가 붙은 직원 촬영 사진**(미국 정부 저작물 = 퍼블릭 도메인)뿐이고, 외부 작가 사진은 뺍니다. 원본은 nps.gov 에서 바로 보여 주고, 목록용 작은 썸네일만 R2 에 올립니다.

### 2-4. 바로 한 번 돌려 보기
**Actions** 탭 → 왼쪽 **Daily Open Access Ingest** → **Run workflow → Run workflow**.
5~15분 뒤 실행 기록을 열어 `Generate neural voice docent` 단계에 `♪ … R2 O` 가 찍히면 성공입니다. 사이트 반영은 그 뒤 1~2분.

> Settings → Actions → General → **Workflow permissions** 가 *Read and write* 인지도 확인하세요 (자동 커밋에 필요).

---

## ③ 집 아이맥 설치 (회사 맥미니는 3-1 만)

터미널(응용 프로그램 → 유틸리티 → 터미널)을 열고 한 단계씩 실행합니다. `$` 뒤 내용만 복사해 붙여 넣으세요.

### 3-1. (회사 맥미니에서) 기존 수집기 끄기
새 구조는 기기별 기록 파일을 쓰는데, 예전 수집기는 공용 파일을 직접 고쳐 써서 함께 돌면 충돌합니다. **회사 맥미니에서** 아래를 실행해 끄고, 3-2 의 백업만 해 두세요. 백업 파일(`~/letsart_federated_backup.json`)은 USB·에어드롭 등으로 집 아이맥에 옮겨 3-5 에서 가져옵니다.
```bash
$ pgrep -fl "harvester|vault_master|mass_vault"          # 돌고 있는 예전 수집기 확인
$ pkill -f vault_master_harvester.py; pkill -f mass_vault_harvester.py; pkill -f harvester_watchdog.py
$ crontab -l | grep -n -i -E "harvest|letsart"           # 자동 실행 등록 확인
$ launchctl list | grep -i -E "letsart|harvest"
$ ls ~/Library/LaunchAgents | grep -i -E "letsart|harvest"
```
- `crontab` 에 줄이 나오면: `EDITOR=nano crontab -e` → 그 줄 삭제 → `Ctrl+O`, `Enter`, `Ctrl+X`
- LaunchAgents 에 파일이 나오면: `launchctl unload ~/Library/LaunchAgents/<그파일>.plist` 후 그 파일을 휴지통으로

### 3-2. (회사 맥미니) 맥미니에만 있는 수집분 백업 / (집 아이맥) 최신 코드 받기
집 아이맥에 저장소가 아직 없으면: `git clone https://github.com/pyw31337/art.git ~/Developer/art`
```bash
$ cd ~/Developer/art
$ git status                                              # 바뀐 파일 목록 확인
$ cp data/federated_open_masterpieces.json ~/letsart_federated_backup.json
$ git stash -u                                            # 로컬 변경을 잠시 치워 둠 (지우지 않음)
$ git pull
```

### 3-3. 외장하드 확인
```bash
$ ls "/Volumes/My Passport for Mac/LETS_DATA_VAULT/services/art"
```
`blobs metadata checkpoints …` 가 보이면 됩니다. 이름이 다르면 실제 경로를 `~/.letsart_vault_path` 에 적어 두세요:
`echo "/Volumes/<하드이름>/LETS_DATA_VAULT/services/art" > ~/.letsart_vault_path`

### 3-4. 설치 (한 줄)
```bash
$ bash scripts/node/install_launchd.sh home-imac
```
기기 이름 기록 → 전용 파이썬 환경(`~/.letsart/venv`) → 패키지 설치 → (macOS 26 이면) 애플 온디바이스 AI 도우미 빌드 → 키 파일 템플릿 → 2시간마다 자동 실행을 한 번에 합니다.

### 3-5. 백업해 둔 수집분 옮기기
```bash
$ python3 scripts/node/import_legacy.py ~/letsart_federated_backup.json
```
git 에 없던 작품만 `data/catalog/home-imac/works.jsonl` 로 옮깁니다 (집 아이맥에서 실행). 확인이 끝나면 `git stash drop` 으로 치워 둔 변경을 지워도 됩니다.

### 3-6. R2 키 넣기
```bash
$ open -e ~/.letsart/r2.env
```
텍스트 편집기에서 `R2_ENDPOINT`, `R2_ACCESS_KEY`, `R2_SECRET_KEY` 를 ①의 새 값으로 채우고 저장합니다.

### 3-7. 외장하드 접근 허용 (자동 실행용)
macOS 는 백그라운드 프로그램이 외장하드를 읽으려면 허락이 필요합니다.
```bash
$ ~/.letsart/venv/bin/python3 -c "import os,sys;print(os.path.realpath(sys.executable))"
```
나온 경로를 **시스템 설정 → 개인정보 보호 및 보안 → 전체 디스크 접근 권한 → +** 에서 추가합니다 (파일 선택 창에서 `Cmd+Shift+G` 로 경로 붙여넣기).

### 3-8. git 푸시 확인
자동 실행은 수집 기록을 GitHub 에 올립니다. 한 번 확인합니다.
```bash
$ git push --dry-run
```
로그인 창이나 비밀번호를 물으면 GitHub 아이디와 **개인 액세스 토큰**(GitHub → Settings → Developer settings → Personal access tokens → Fine-grained → `pyw31337/art` 의 Contents: Read and write)을 넣습니다. 키체인에 저장되어 다음부터는 묻지 않습니다.

### 3-9. 측정 → 시험 실행
```bash
$ ~/.letsart/venv/bin/python scripts/node/letsart_node.py measure-r2      # R2 현재 사용량 (무료 한도 계산 기준)
$ ~/.letsart/venv/bin/python scripts/node/letsart_node.py status          # 기기·외장하드·R2·밀린 작업
$ ~/.letsart/venv/bin/python scripts/node/letsart_node.py run --limit 20 --audio 5 --naturalize 5
$ tail -f ~/Library/Logs/letsart-node.log                                  # 자동 실행 로그 (Ctrl+C 로 나가기)
```

### 3-9-1. R2 용량 정리 (자동 진행)
R2 에 4K 로 올라가 있던 ECO 원화(uhd/, 7,858장 · 13.2GB) 때문에 무료 한도(10GB)를 넘어 있습니다.
설치가 끝나면 2시간마다 실행될 때 **200장씩** 자동으로 처리합니다 (약 3~4일이면 끝).
1. R2 원본을 받아 **집 외장하드 `LETS_DATA_VAULT/services/art/originals/uhd/`** 에 저장하고 크기·해시를 확인
2. 확인이 끝난 것만 2400px·품질 85 로 다시 압축해 **같은 주소에 덮어쓰기** (사이트 주소 그대로)
3. 외장하드가 연결돼 있지 않으면 아무것도 덮어쓰지 않습니다
진행 상황: `~/.letsart/venv/bin/python scripts/node/standardize_r2.py --status` · 예상 결과: 13.2GB → 약 5.7GB (외장하드에는 원본 13.2GB 필요)

### 3-10. 자연스러운 음성 (Chatterbox, 고르신 5번 목소리) 설치
```bash
$ bash scripts/node/install_voice.sh
```
약 5GB(패키지 2GB + 모델 3GB)를 받고, 끝에 이 맥의 실제 생성 속도와 발음 일치율을 보여줍니다. 이후 2시간마다 실행될 때 해설이 풍부한 작품부터 이 목소리로 만들고, 문장마다 음성 인식으로 다시 들어 보고 틀리면 다시 만듭니다 (끝내 부정확한 작품은 Microsoft 음성으로 대신). 잘못 읽는 이름은 `config/pronunciation.json` 에 추가하세요.

### 3-11. (선택) 원고를 구어체로 — 로컬 AI
- **애플 온디바이스 AI** (macOS 26 Tahoe, Apple Intelligence 켬): `xcode-select --install` 로 명령행 도구 설치 후 3-4 를 다시 실행하면 도우미가 빌드됩니다. 이후 실행마다 도슨트 원고를 구어체로 다듬습니다. 비용 0원.
- **Ollama** (macOS 버전 무관): `brew install ollama && brew services start ollama && ollama pull gemma3:12b` — 메모리 16GB 미만이면 `gemma3:4b` 를 받고 `export LETSART_OLLAMA_MODEL=gemma3:4b`.
- **맥 고품질 음성**: 시스템 설정 → 손쉬운 사용 → 읽기 및 말하기 → 시스템 음성 → 음성 관리 → 한국어 **Yuna(프리미엄)** 내려받기 → `config/voice.json` 의 `provider` 를 `macos` 로.

---

## 회사 외장하드 데이터를 집 외장하드로 합치기
회사 외장하드를 집 아이맥에 함께 연결하고:
```bash
$ python3 scripts/vault/merge_vault.py --src "/Volumes/<회사하드>/LETS_DATA_VAULT/services/art" \
                                       --dst "/Volumes/<집하드>/LETS_DATA_VAULT/services/art" --dry-run
$ python3 scripts/vault/merge_vault.py --src "…" --dst "…"
```

## 문제가 생기면
| 증상 | 확인 |
|---|---|
| `status` 에 외장하드 '찾지 못함' | 3-3 경로, `~/.letsart_vault_path` |
| 로그에 `Operation not permitted` | 3-7 전체 디스크 접근 권한 |
| `R2 자격 증명 없음` | `~/.letsart/r2.env` 세 값 |
| `R2 사용량을 아직 측정하지 않았습니다` | 3-9 `measure-r2` |
| `git push 실패` | 3-8 토큰 |
| 도슨트 구어체 단계가 '건너뜁니다' | 3-10 애플 AI 또는 Ollama 설치 여부 |

## 두 대로 나눠 돌리기 (나중에 회사 맥미니도 켤 때)
1. `config/nodes.json` 에서 `"shards": 2`, home-imac `"shard": 0`, office-macmini `"shard": 1, "active": true` 로 바꿔 커밋
2. 회사 맥미니에서 3-4 를 `office-macmini` 로 설치
작품 ID 기준으로 절반씩 맡고, 한쪽이 멈추면 다른 쪽이 2일 넘게 밀린 작업을 돕습니다.

## 원격 연결(Claude 가 직접 설치해 주기)
집 아이맥의 `Develop` 폴더가 Claude 원격 목록에는 보이지만 클라우드 세션에 연결할 수 없는 상태였습니다. 맥의 Claude 앱을 최신으로 업데이트하고, 앱의 설정 → Claude Code → Remote Control 에서 `~/Developer/art` 폴더를 추가하면 다음부터는 제가 직접 설치·점검을 실행할 수 있습니다 (실행 전마다 맥에서 승인을 묻습니다).

## 볼트 매일 검사와 복구 (2026-12-23)

- 집 아이맥 수집기가 하루 한 번 볼트를 정밀 검사(`fsck_apfs` 읽기 전용 · 쓰기 시험 · 파일 수 감소)하고 `data/state/home-imac/vault_health.json` 에 남긴다.
- `볼트 감시` 워크플로가 하루 네 번 이 기록을 본다. 이상이 있거나, 수집 소식이 9시간·검사 소식이 이틀 넘게 끊기면 `vault-broken` 이슈를 열고 정상이 되면 닫는다.
- 파일을 일부러 많이 지웠다면 '줄어듦' 경고가 계속 나온다. `vault_health.json` 을 지우면 다음 회차에 기준을 새로 잡는다.
- 볼트에서 사라진 이미지·음성은 `python3 scripts/vault/refill_from_r2.py --dry-run` 으로 세고, `--dry-run` 을 빼면 R2 에서 다시 받는다(여러 번 실행해도 이어서 한다).
