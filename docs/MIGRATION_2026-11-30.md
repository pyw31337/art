# 회사 → 집 이관 안내 (2026-11-30)

> **2026-12-23**: 회사 외장하드를 반납했다. 외장하드 복사 단계(C·D·E)는 끝난 일이며, 지금 계획은 아래 [2026-12-23 결정](#2026-12-23-결정-회사-외장하드-없이-복구한다)을 따른다.

오늘 할 일: 회사 맥미니·회사 외장하드의 렛츠아트 데이터와 자동화를 **집 아이맥·개인 외장하드**로 옮긴다.
당분간은 두 대가 함께 돌고, 확인이 끝나면 회사 맥미니를 끈다.

## 한눈에 보기

| 단계 | 어디서 | 명령 |
|---|---|---|
| A. 인계 기록 올리기 | 회사 맥미니 | `python3 scripts/node/letsart_node.py handoff` |
| B. 자동화·키 내보내기 | 회사 맥미니 | `bash ops/migration/export_office.sh "/Volumes/<개인하드>/LETS_MIGRATION"` |
| C. 외장하드 통째 복사 | 회사 맥미니 | `rsync -a --progress "/Volumes/<회사하드>/LETS_DATA_VAULT/" "/Volumes/<개인하드>/LETS_DATA_VAULT/"` |
| D. 복사 검증 | 회사 맥미니 | `python3 scripts/vault/verify_copy.py --src "/Volumes/<회사하드>/LETS_DATA_VAULT" --dst "/Volumes/<개인하드>/LETS_DATA_VAULT"` |
| E. 회사 외장하드 지우기 | 회사 맥미니 | D 에서 **✓ 복사 완료 확인** 이 나온 뒤에만 |
| F. 아이맥 설치 | 집 아이맥 | `bash ops/migration/setup_imac.sh "/Volumes/<개인하드>/LETS_MIGRATION/office-macmini-…"` |
| G. 두 대 동시 운영 | 둘 다 | 자동 (2시간마다) |
| H. 회사 맥미니 종료 | 아무 기기 | `python3 scripts/node/letsart_node.py retire office-macmini` + 회사에서 `bash scripts/node/uninstall_launchd.sh` |

`<개인하드>`, `<회사하드>` 는 Finder 왼쪽에 보이는 외장하드 이름입니다 (예: `/Volumes/My Passport for Mac`). 이름에 공백이 있으면 따옴표를 꼭 붙입니다.

---

## A. 인계 기록 올리기 (회사 맥미니, 터미널에서 art 폴더로 이동 후)
```bash
cd ~/Developer/art
# 예전 v1 수집기가 git 에 안 올린 작품이 있을 수 있어 먼저 백업 → 새 구조로 옮긴다
cp data/federated_open_masterpieces.json ~/letsart_federated_backup.json 2>/dev/null || true
git pull --rebase --autostash
python3 scripts/node/import_legacy.py ~/letsart_federated_backup.json   # 파일이 없으면 건너뛰어도 됨
python3 scripts/node/letsart_node.py handoff
```
- 노드 원장을 모두 GitHub 에 올리고, 외장하드 볼트의 폴더별 파일 수·용량을 `data/state/office-macmini/handoff.json` 과 외장하드 `manifests/` 에 남깁니다.
- 마지막 줄에 **"GitHub 에 아직 안 올라간 커밋: 없음 ✓"** 이 나와야 합니다.

## B. 자동화·키 내보내기 (회사 맥미니)
```bash
bash ops/migration/export_office.sh "/Volumes/<개인하드>/LETS_MIGRATION"
```
- 회사 맥미니에 등록된 **모든 자동 실행**(렛츠아트 외 다른 서비스 포함), crontab, `~/Developer` 아래 저장소 상태, 로컬 데이터 폴더 크기, 키 파일을 개인 외장하드로 내보냅니다.
- 화면에 **⚠ 커밋 안 된 파일 / 푸시 안 된 커밋** 이 보이는 저장소는 회사 기기를 지우기 전에 꼭 푸시하세요. 오늘 이후 회사 쪽은 백업하지 않습니다.
- 키 파일은 개인 외장하드에만 둡니다 (깃·클라우드에 올리지 않기).

## C. 외장하드 통째 복사 (회사 맥미니에 두 외장하드를 함께 연결)
```bash
rsync -a --progress "/Volumes/<회사하드>/LETS_DATA_VAULT/" "/Volumes/<개인하드>/LETS_DATA_VAULT/"
```
- 끝의 `/` 까지 그대로 씁니다. 개인하드에 이미 있던 파일은 지우지 않고 합칩니다 (`--delete` 를 쓰지 마세요).
- 렛츠아트 외 다른 서비스 폴더(`services/*`, `backups/`, `manifests/`)도 함께 옮겨집니다.
- 회사 하드에 예전 이름의 볼트(`LETSART_MASTER_VAULT`)나 `LETS_DATA_VAULT` 밖의 폴더가 있으면 같은 방법으로 따로 복사합니다.

## D. 복사 검증 — 지우기 전에 반드시
```bash
python3 scripts/vault/verify_copy.py --src "/Volumes/<회사하드>/LETS_DATA_VAULT" --dst "/Volumes/<개인하드>/LETS_DATA_VAULT"
```
- 원본의 모든 파일이 같은 자리에 같은 크기로 있는지 확인하고, 이름이 SHA-256 인 파일은 폴더마다 200개씩 내용까지 다시 계산합니다 (`--hash` 를 붙이면 전부, 오래 걸림).
- **✓ 복사 완료 확인 — 원본 외장하드를 지워도 됩니다.** 가 나와야 E 로 갑니다. ✗ 면 C 를 다시 실행하고 D 를 반복합니다.
- 결과는 개인하드 `LETS_DATA_VAULT/manifests/verify-…json` 에 남습니다.

## E. 회사 외장하드 지우기
D 가 ✓ 일 때만. 디스크 유틸리티로 지우면 됩니다.
지운 뒤에도 회사 맥미니는 **임시 노드**로 계속 돌 수 있습니다 (아래 G).

## F. 집 아이맥 설치
1. 개인 외장하드를 아이맥에 연결합니다.
2. 저장소가 없으면 받습니다: `mkdir -p ~/Develop && cd ~/Develop && git clone https://github.com/pyw31337/art.git`
3. 설치:
```bash
cd ~/Develop/art
bash ops/migration/setup_imac.sh "/Volumes/<개인하드>/LETS_MIGRATION/office-macmini-YYYYMMDD-HHMM"
```
- 노드 이름(home-imac), 전용 파이썬 환경, 애플 온디바이스 AI 도우미, **2시간마다 자동 실행**, 회사에서 쓰던 R2 키, 음성 엔진(Chatterbox)을 한 번에 설치합니다.
- 회사 맥미니의 다른 자동 실행은 먼저 **미리보기**만 보여줍니다. 아이맥에 해당 저장소를 받아 둔 뒤 `bash ops/migration/import_imac.sh "<내보낸 폴더>" --load` 로 등록합니다. (경로는 회사 `~/Developer` → 아이맥 `~/Develop` 으로 자동 변환, 다르면 `LETS_DEV_DIR=… bash …`)
- **외장하드 접근 허용**: 시스템 설정 → 개인정보 보호 및 보안 → 전체 디스크 접근 권한 → `+` → `~/.letsart/venv/bin/python` 추가.
- R2 키를 새로 발급했다면 `~/.letsart/r2.env` 를 열어 직접 바꿉니다 (채팅에 붙여 넣지 않기).

## G. 두 대 동시 운영 — 중복·꼬임 없이
`config/nodes.json` 에 정해 두었습니다.

| | 집 아이맥 (home-imac) | 회사 맥미니 (office-macmini) |
|---|---|---|
| 맡는 작품 | 작품 ID 해시가 짝수 쪽 (shard 0) | 홀수 쪽 (shard 1) |
| 신규 작품 발견·사진 수집 | ✅ | — (한쪽만 해서 중복 없음) |
| 이미지 처리·업로드 | ✅ | ✅ R2 에 올라간 것만 기록 |
| 음성 도슨트·구어체 다듬기 | ✅ 내 몫만 | ✅ 내 몫만, R2 에 올라간 것만 기록 |
| R2 원본 백업·재압축 | ✅ (원본은 개인 외장하드 `originals/`) | — (곧 지울 하드에 백업하지 않음) |
| 외장하드가 없을 때 | 아이맥 로컬 `~/LETS_DATA_STAGING` 에 모았다가 옮김 | 임시 폴더를 쓰고 실행 끝나면 지움 |

- 두 기기는 실행마다 `git pull` 로 서로의 기록을 받고, **자기 노드 폴더만** 커밋합니다 → 충돌 없음.
- 같은 작품 이미지는 SHA-256 이름이라 R2·외장하드 어디에도 두 번 저장되지 않습니다.
- 한쪽이 멈춰 2일 넘게 밀린 작업은 다른 쪽이 넘겨받아 처리합니다.
- 회사 맥미니는 **임시 노드**라, 서버(R2)나 GitHub 에 올라가지 않은 결과는 완료로 기록하지 않습니다. 그래서 회사 하드를 지워도 잃는 것이 없고, 못 한 몫은 집 아이맥이 다시 처리합니다.
- 음성은 목소리를 통일하려고 Chatterbox 가 설치된 기기에서만 만듭니다.

## H. 회사 맥미니 종료
```bash
python3 scripts/node/letsart_node.py retire office-macmini   # 아무 기기에서 1회 → GitHub 에 반영
```
- 회사 맥미니는 다음 예약 실행에서 설정을 받아 **스스로 멈춥니다**. 집 아이맥이 모든 작품(shard 1개)을 맡습니다.
- 회사 맥미니에서 예약 실행까지 지우려면: `bash scripts/node/uninstall_launchd.sh`, 키 파일은 `rm -f ~/.letsart/r2.env`.
- B 에서 내보낸 다른 서비스 자동 실행도 회사 쪽에서 `launchctl unload ~/Library/LaunchAgents/<이름>.plist` 로 끕니다.

## 2026-12-23 결정: 회사 외장하드 없이 복구한다
회사 외장하드는 **반납했고**, 새 디스크도 사지 않는다. A~E 단계와 "회사 하드에서 다시 복사" 계획은 더 이상 쓰지 않는다. 가진 것은 집 아이맥, 외장하드 UX550A(1TB) 한 대, R2 뿐이다.

지금 상태
- 새 볼트 `UX550A/Developer/LETS-Developer.sparsebundle`: 정상. 매일 정밀 검사한다(`scripts/lib/vault_health.py`, 알림 `vault_watch.yml`).
- 손상된 옛 볼트 `UX550A/Developer/OLD-DAMAGED-vault-20261222.sparsebundle`: **아직 지우지 않는다.** 폴더 99곳에서 최소 12만 항목이 읽히지 않는다.

복구 순서
1. R2 에 있는 이미지·음성: `python3 scripts/vault/refill_from_r2.py --dry-run` 으로 양을 보고 `--minutes 100` 으로 채운다(이어받기).
2. R2 에도 없는 표시용 이미지: 원본 주소가 있는 작품은 수집기가 미술관에서 다시 받는다. 목록은 볼트 `manifests/refill_absent.json`.
3. 옛 볼트를 읽기 전용으로 열어, 읽히는 파일 중 새 볼트에 없는 것만 건진다(`rsync --ignore-existing`).
4. 다른 서비스 폴더(렛츠로 원문, 라임리, 뉴스, 렛츠인슈)는 각 서비스의 원천이나 서버 사본과 대조한다. 서버에도 원천에도 없는 것이 있으면 목록으로 남긴다.
5. 3·4 가 끝나고 새 볼트 검사가 정상인 것을 본 뒤, **영우님 확인을 받고** 옛 볼트를 지운다. 이때 외장하드 공간이 가장 크게 돌아온다.

공간 규칙 (`config/vault_budget.json`)
- 볼트는 디스크 이미지라 안쪽 여유와 외장하드 여유가 다르다. 항상 둘 중 작은 값으로 판단한다.
- 80GB 아래: 미술관에서 다시 받을 수 있는 원본 사본(`originals/sources`)을 더 쌓지 않는다. 표시용 이미지와 R2 업로드는 계속한다.
- 30GB 아래: 새 이미지도 받지 않는다. 외장하드가 꽉 차면 볼트가 다시 깨질 수 있다.
- 무엇이 공간을 쓰는지는 `data/state/home-imac/vault_health.json` 의 `usage_gb` 에 매일 적힌다.
- 볼트 안에서 파일을 지워도 디스크 이미지 크기는 바로 줄지 않는다. 볼트를 꺼낸 뒤 `hdiutil compact` 를 해야 외장하드 공간이 돌아온다.

회사 맥미니는 임시 노드라 외장하드가 없어도 임시 폴더로 돌고, 결과는 R2·GitHub 에만 남긴다. 맥미니까지 반납하면 H 단계(`retire`)를 한다.

## 12월 운영 (반납 전까지 두 대 병행)
- 회사 맥미니는 **임시 노드**로 계속 돌며 결과는 R2·GitHub 에만 남긴다.
- 두 기기 상태를 한 번에 점검: `python3 scripts/node/letsart_node.py fleet` (각 기기가 실행마다 `data/state/<노드>/heartbeat.json` 을 올린다. 6시간 넘게 보고가 없으면 ⚠)
- 반납 직전 순서: ① `retire office-macmini` ② 회사에서 `bash scripts/node/uninstall_launchd.sh` ③ `rm -f ~/.letsart/r2.env` ④ B 단계로 내보낸 다른 자동 실행 해제

## 확인 명령
```bash
~/.letsart/venv/bin/python scripts/node/letsart_node.py status   # 이 기기: 노드·담당·외장하드·R2·밀린 작업
~/.letsart/venv/bin/python scripts/node/letsart_node.py fleet    # 두 기기 함께: 마지막 실행·외장하드·용량·음성 엔진
tail -f ~/Library/Logs/letsart-node.log                           # 자동 실행 로그
```
