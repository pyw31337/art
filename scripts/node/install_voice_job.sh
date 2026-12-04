#!/bin/bash
# 음성 도슨트 전용 예약 작업 설치 (맥 1회) — 이미지·구어체 단계와 따로 돌려 음성 생성이 시간을 빼앗기지 않게 한다
#   bash scripts/node/install_voice_job.sh
# 이유: 기존에는 2시간 예약 실행 맨 끝에서 60분만 음성을 만들었고(작품당 10~15분 → 실행마다 3~5개),
#       앞 단계(이미지 28분·구어체 등)가 시간을 먼저 썼다. 이제 음성은 한 번에 115분까지 계속 만든다.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$HOME/.letsart/venv/bin/python"
[ -x "$PY" ] || { echo "먼저 bash scripts/node/install_launchd.sh <노드> 를 실행하세요"; exit 1; }
PLIST="$HOME/Library/LaunchAgents/com.letsart.voice.plist"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.letsart.voice</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>$REPO/scripts/node/letsart_node.py</string>
    <string>run</string>
    <string>--only</string><string>audio</string>
    <string>--audio</string><string>500</string>
    <string>--audio-minutes</string><string>115</string>
  </array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>StartInterval</key><integer>7200</integer>
  <key>RunAtLoad</key><true/>
  <key>Nice</key><integer>5</integer>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/letsart-voice.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/letsart-voice.log</string>
</dict></plist>
PL
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "✓ 음성 전용 작업 등록 (2시간마다, 한 번에 최대 115분) — 로그: ~/Library/Logs/letsart-voice.log"
