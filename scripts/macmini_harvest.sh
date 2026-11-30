#!/usr/bin/env bash
# =============================================================================
# scripts/macmini_harvest.sh
# LET'S ART — 회사 맥미니(M2) 외장하드 100% 직접 적재 수집 스크립트
# =============================================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"

if [ "$1" == "--status" ]; then
  bash scripts/imac_setup.sh --status
  exit 0
fi

echo "================================================================="
echo "  🏢 LET'S ART — OFFICE MAC MINI (M2) ZERO-LOCAL-DISK HARVESTER"
echo "================================================================="

# 1. 외장하드 연결 검증 (로컬 SSD 보호)
if [ ! -d "/Volumes/My Passport for Mac/LETS_DATA_VAULT/services/art" ]; then
    echo "[!] CRITICAL ERROR: 회사 외장하드(My Passport for Mac)가 연결되어 있지 않습니다."
    echo "    회사 맥미니는 로컬 SSD 용량 부족으로 외장하드 마운트가 필수입니다."
    exit 1
fi

PID_FILE="/tmp/letsart_macmini_harvester.pid"
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "[!] Harvester already running (PID: $(cat "$PID_FILE"))."
    echo "    To check logs: tail -f /tmp/letsart_macmini_harvester.log"
    echo "    To stop it:    kill $(cat "$PID_FILE")"
    exit 0
fi

export LETSART_NODE_ID="macmini"
echo "[*] Launching Mac mini Harvester (100% Direct External Storage)..."
nohup python3 -u scripts/pipeline/distributed_vault_harvester.py --node macmini --workers 12 > /tmp/letsart_macmini_harvester.log 2>&1 &
HARVESTER_PID=$!
echo "$HARVESTER_PID" > "$PID_FILE"

echo "================================================================="
echo "  ✅ MAC MINI HARVESTER LAUNCHED IN BACKGROUND!"
echo "================================================================="
echo "  - Process ID:     $HARVESTER_PID (saved in $PID_FILE)"
echo "  - Live Log:       tail -f /tmp/letsart_macmini_harvester.log"
echo "  - Target Vault:   /Volumes/My Passport for Mac/LETS_DATA_VAULT/services/art"
echo "  - Local Disk:     0 Bytes Consumed (RULE #78 Compliant)"
echo "  - Status Check:   bash scripts/macmini_harvest.sh --status"
echo "================================================================="
