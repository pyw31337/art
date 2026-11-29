# 렛츠아트 설정 매뉴얼 (따라 하기)

작업 순서: **① R2 키 교체 → ② GitHub Secrets 등록 → ③ 회사 맥미니 설치**. 집 아이맥은 ③을 `home-imac` 으로 똑같이 하면 됩니다.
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

### 2-1. YouTube Data API 키 (무료, 하루 10,000 유닛)
1. https://console.cloud.google.com → 상단 프로젝트 선택 → **새 프로젝트** `letsart`
2. **API 및 서비스 → 라이브러리** → `YouTube Data API v3` 검색 → **사용**
3. **API 및 서비스 → 사용자 인증 정보 → 사용자 인증 정보 만들기 → API 키**
4. 만든 키 **수정 → API 제한사항: 키 제한 → YouTube Data API v3 만 선택 → 저장** (키가 새어도 다른 곳에 못 쓰게)
5. 결제 정보 등록은 필요 없습니다.

### 2-2. Pexels API 키 (무료)
https://www.pexels.com/api/ → 가입/로그인 → **Your API Key** 복사. 시간당 200회, 월 20,000회.

### 2-3. Unsplash Access Key (무료)
https://unsplash.com/developers → **Your apps → New Application** → 약관 동의 → **Access Key** 복사. 데모 등급은 시간당 50회 (그래도 하루 수백 장).

### 2-4. 바로 한 번 돌려 보기
**Actions** 탭 → 왼쪽 **Daily Open Access Ingest** → **Run workflow → Run workflow**.
5~15분 뒤 실행 기록을 열어 `Generate neural voice docent` 단계에 `♪ … R2 O` 가 찍히면 성공입니다. 사이트 반영은 그 뒤 1~2분.

> Settings → Actions → General → **Workflow permissions** 가 *Read and write* 인지도 확인하세요 (자동 커밋에 필요).

---

## ③ 회사 맥미니 설치

터미널(응용 프로그램 → 유틸리티 → 터미널)을 열고 한 단계씩 실행합니다. `$` 뒤 내용만 복사해 붙여 넣으세요.

### 3-1. 기존 수집기 끄기
새 구조는 기기별 기록 파일을 쓰는데, 예전 수집기는 공용 파일을 직접 고쳐 써서 함께 돌면 충돌합니다.
```bash
$ pgrep -fl "harvester|vault_master|mass_vault"          # 돌고 있는 예전 수집기 확인
$ pkill -f vault_master_harvester.py; pkill -f mass_vault_harvester.py; pkill -f harvester_watchdog.py
$ crontab -l | grep -n -i -E "harvest|letsart"           # 자동 실행 등록 확인
$ launchctl list | grep -i -E "letsart|harvest"
$ ls ~/Library/LaunchAgents | grep -i -E "letsart|harvest"
```
- `crontab` 에 줄이 나오면: `EDITOR=nano crontab -e` → 그 줄 삭제 → `Ctrl+O`, `Enter`, `Ctrl+X`
- LaunchAgents 에 파일이 나오면: `launchctl unload ~/Library/LaunchAgents/<그파일>.plist` 후 그 파일을 휴지통으로

### 3-2. 맥미니에만 있는 수집분 백업 → 최신 코드 받기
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
$ bash scripts/node/install_launchd.sh office-macmini
```
기기 이름 기록 → 전용 파이썬 환경(`~/.letsart/venv`) → 패키지 설치 → (macOS 26 이면) 애플 온디바이스 AI 도우미 빌드 → 키 파일 템플릿 → 2시간마다 자동 실행을 한 번에 합니다.

### 3-5. 백업해 둔 수집분 옮기기
```bash
$ python3 scripts/node/import_legacy.py ~/letsart_federated_backup.json
```
git 에 없던 작품만 `data/catalog/office-macmini/works.jsonl` 로 옮깁니다. 확인이 끝나면 `git stash drop` 으로 치워 둔 변경을 지워도 됩니다.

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

### 3-10. (선택) 더 자연스러운 도슨트 — 로컬 AI·맥 음성
- **애플 온디바이스 AI** (macOS 26 Tahoe, Apple Intelligence 켬): `xcode-select --install` 로 명령행 도구 설치 후 3-4 를 다시 실행하면 도우미가 빌드됩니다. 이후 실행마다 도슨트 원고를 구어체로 다듬습니다. 비용 0원.
- **Ollama** (macOS 버전 무관): `brew install ollama && brew services start ollama && ollama pull gemma3:12b` — 메모리 16GB 미만이면 `gemma3:4b` 를 받고 `export LETSART_OLLAMA_MODEL=gemma3:4b`.
- **맥 고품질 음성**: 시스템 설정 → 손쉬운 사용 → 읽기 및 말하기 → 시스템 음성 → 음성 관리 → 한국어 **Yuna(프리미엄)** 내려받기 → `config/voice.json` 의 `provider` 를 `macos` 로.

---

## 집 아이맥 (나중에)
1. ③을 그대로 하되 3-1·3-2·3-5 는 건너뛰고 3-4 에서 `home-imac` 으로 설치합니다.
2. 회사 외장하드를 집 아이맥에 함께 연결하고 합칩니다:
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
