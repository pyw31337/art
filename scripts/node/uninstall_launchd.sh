#!/bin/bash
# 이 기기의 렛츠아트 예약 실행(2시간마다)을 해제한다. 저장소·가상환경·키 파일은 그대로 둔다.
#   bash scripts/node/uninstall_launchd.sh
set -euo pipefail
PLIST="$HOME/Library/LaunchAgents/com.letsart.node.plist"
if [ -f "$PLIST" ]; then
  launchctl unload "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "✓ 예약 실행 해제: $PLIST"
else
  echo "· 예약 실행이 등록돼 있지 않습니다"
fi
echo "  (키 파일까지 지우려면: rm -f ~/.letsart/r2.env — 회사 기기를 반납할 때 권장)"
