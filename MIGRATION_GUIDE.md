# 📦 맥미니(M2) → 집 아이맥(M1) 이관 가이드

v2 부터는 **두 기기가 동시에 수집**할 수 있습니다. 자세한 내용은 [docs/COLLECTION_OPERATIONS.md](docs/COLLECTION_OPERATIONS.md) 를 참고하세요.

## 집 아이맥 처음 설정
```bash
git clone https://github.com/pyw31337/art.git ~/Developer/art
cd ~/Developer/art
bash scripts/node/install_launchd.sh home-imac      # 노드 등록 + 2시간마다 자동 수집
# ~/.letsart/r2.env 에 R2 키 입력 후
python3 scripts/node/letsart_node.py status
```

## 회사 외장하드 데이터를 집 외장하드로 합치기
```bash
python3 scripts/vault/merge_vault.py --src "/Volumes/<회사하드>/LETS_DATA_VAULT/services/art" \
                                     --dst "/Volumes/<집하드>/LETS_DATA_VAULT/services/art" --dry-run
python3 scripts/vault/merge_vault.py --src "…" --dst "…"
```
- SHA-256 이름이라 같은 파일은 한 번만 복사되고, 복사 후 해시로 손상 여부를 검증합니다.
- 여러 번 실행해도 안전합니다 (이미 있는 파일은 건너뜀).

## 무결성 검증 (기존 도구)
```bash
python3 scripts/prepare_migration_manifest.py    # 원본 하드에서 매니페스트 발행
python3 scripts/verify_and_mount_on_imac.py      # 대상 하드에서 검증 및 ~/.letsart_vault_path 등록
```
