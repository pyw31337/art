#!/usr/bin/env bash
# =============================================================================
# scripts/imac_setup.sh
# LET'S ART — 집 아이맥(M1) 1-클릭 환경 구축 및 분산 수집 가동 스크립트
# =============================================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

echo "================================================================="
echo "  🏛️ LET'S ART — HOME iMAC (M1) AUTOMATION HARVESTING NODE"
echo "================================================================="

# 1. 옵션 파싱
MODE="dual"
if [ "$1" == "--solo" ] || [ "$1" == "--takeover" ]; then
  MODE="solo"
  echo "[+] Mode: SOLO MASTER (맥미니 종료 후 단독 전체 수집 모드)"
elif [ "$1" == "--sync" ]; then
  echo "[+] Mode: SYNC STAGING TO EXTERNAL VAULT"
  python3 scripts/migration/sync_imac_to_vault.py --cleanup
  exit 0
elif [ "$1" == "--status" ]; then
  echo "[+] Mode: LIVE OBSERVABILITY CHECK"
  if [ -f ~/.letsart_vault_path ]; then
    VAULT_P="$(cat ~/.letsart_vault_path)"
  else
    VAULT_P="/Volumes/My Passport for Mac/LETS_DATA_VAULT/services/art"
  fi
  python3 -c "
import json, os
from glob import glob
from pathlib import Path

staging = Path.home() / 'LETS_DATA_STAGING' / 'services' / 'art'
print('--- iMAC STAGING STATUS ---')
if staging.exists():
    blobs = list((staging / 'blobs').glob('*.webp')) if (staging / 'blobs').exists() else []
    print(f'Staged Blobs: {len(blobs)}')
else:
    print('No local staging (running direct on external drive or clean)')

vaults = glob('/Volumes/*/LETS_DATA_VAULT/services/art') + glob('/Volumes/*/LETSART_MASTER_VAULT')
print('--- CONNECTED EXTERNAL VAULTS ---')
for v in vaults:
    b = len(glob(f'{v}/blobs/*.webp'))
    print(f'Vault: {v} | Blobs: {b}')

logs = glob(f'{staging}/logs/heartbeat_*.json') + glob('/Volumes/*/LETS_DATA_VAULT/services/art/logs/heartbeat_*.json')
print('--- LIVE HEARTBEATS ---')
for lf in logs:
    try:
        with open(lf) as f:
            d = json.load(f)
            print(f'Node: {d.get(\"node\")} | Status: {d.get(\"status\")} | Total Blobs: {d.get(\"actual_vault_blob_count\")} | Session New: {d.get(\"session_harvested_count\")} | Updated: {d.get(\"timestamp\")}')
    except:
        pass
"
  exit 0
fi

# 2. 파이썬 환경 및 Pillow 검증
echo "[*] Checking Python and Pillow dependencies..."
PY_BIN="python3"
if [ -x "$HOME/.letsart/venv/bin/python" ]; then
    PY_BIN="$HOME/.letsart/venv/bin/python"
elif ! command -v python3 &> /dev/null; then
    echo "[!] ERROR: python3 is not installed on this iMac."
    exit 1
fi

"$PY_BIN" -c "import PIL" 2>/dev/null || {
    echo "[*] Installing Pillow (Image Processing)..."
    "$PY_BIN" -m pip install pillow
}

# 3. 환경 변수 및 노드 ID 지정
export LETSART_NODE_ID="imac"

# 4. 볼트 및 스테이징 상태 안내
echo "[*] Initializing Vault & Staging paths..."
"$PY_BIN" -c "
from scripts.lib.vault import Vault
v = Vault(node='imac')
print(f'[+] Detected Vault/Staging Target: {v.root}')
"

# 5. 수집기 백그라운드 가동
PID_FILE="/tmp/letsart_imac_harvester.pid"
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "[!] Existing iMac Harvester already running (PID: $(cat "$PID_FILE"))."
    echo "    To stop it: kill $(cat "$PID_FILE")"
    exit 0
fi

echo "[*] Launching Distributed Harvester for iMac (M1)..."
if [ "$MODE" == "solo" ]; then
    nohup "$PY_BIN" -u scripts/pipeline/distributed_vault_harvester.py --node imac --solo --workers 16 > /tmp/letsart_imac_harvester.log 2>&1 &
else
    nohup "$PY_BIN" -u scripts/pipeline/distributed_vault_harvester.py --node imac --workers 12 > /tmp/letsart_imac_harvester.log 2>&1 &
fi

HARVESTER_PID=$!
echo "$HARVESTER_PID" > "$PID_FILE"

echo "================================================================="
echo "  ✅ iMAC HARVESTER SUCCESSFULLY LAUNCHED IN BACKGROUND!"
echo "================================================================="
echo "  - Process ID:     $HARVESTER_PID (saved in $PID_FILE)"
echo "  - Live Log:       tail -f /tmp/letsart_imac_harvester.log"
echo "  - Check Status:   bash scripts/imac_setup.sh --status"
echo "  - Sync to Vault:  bash scripts/imac_setup.sh --sync"
echo "  - Stop Harvester: kill $HARVESTER_PID"
echo "================================================================="
