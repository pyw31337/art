#!/bin/bash
# 이 기기의 렛츠아트 예약 실행(수집 노드·음성 전용)을 해제한다. 저장소·가상환경·키 파일은 그대로 둔다.
#   bash scripts/node/uninstall_launchd.sh
set -euo pipefail
for NAME in com.letsart.node com.letsart.voice; do
  PLIST="$HOME/Library/LaunchAgents/$NAME.plist"
  if [ -f "$PLIST" ]; then
    launchctl unload "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "✓ 예약 실행 해제: $PLIST"
  else
    echo "· 등록돼 있지 않음: $NAME"
  fi
done
echo "  (키 파일까지 지우려면: rm -f ~/.letsart/r2.env — 회사 기기를 반납할 때 권장)"
