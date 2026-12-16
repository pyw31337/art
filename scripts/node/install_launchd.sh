#!/bin/bash
# 렛츠아트 수집 노드 설치 (맥 1회)
#   bash scripts/node/install_launchd.sh office-macmini   # 회사 맥미니
#   bash scripts/node/install_launchd.sh home-imac        # 집 아이맥
# 하는 일: 노드 이름 기록 → 전용 파이썬 가상환경(~/.letsart/venv) → 필요한 패키지 설치
#          → (가능하면) 애플 온디바이스 AI 도우미 빌드 → R2 키 파일 템플릿 → 2시간마다 실행 등록
set -euo pipefail
NODE="${1:?노드 이름을 주세요 (office-macmini 또는 home-imac)}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
HOME_DIR="$HOME/.letsart"
mkdir -p "$HOME_DIR/bin"
echo "$NODE" > "$HOME/.letsart_node"

# 1) 전용 가상환경 (macOS 기본/홈브루 파이썬의 '외부 관리 환경' 제한을 피한다)
if [ ! -x "$HOME_DIR/venv/bin/python" ]; then
  python3 -m venv "$HOME_DIR/venv"
fi
PY="$HOME_DIR/venv/bin/python"
"$PY" -m pip install -q --upgrade pip
"$PY" -m pip install -q -r "$REPO/scripts/node/requirements.txt"
echo "✓ 파이썬 패키지 설치 ($PY)"

# 2) 애플 온디바이스 AI 도우미 (macOS 26 이상 + Xcode 26 명령행 도구가 있을 때만)
if command -v swiftc >/dev/null 2>&1 && [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 26 ]; then
  if swiftc -O -parse-as-library "$REPO/scripts/apple/docent_rewrite.swift" -o "$HOME_DIR/bin/docent_rewrite" 2>/tmp/letsart_swift.log; then
    echo "✓ 애플 온디바이스 AI 도우미 빌드 → 도슨트 구어체 다듬기에 사용"
  else
    echo "! 애플 도우미 빌드 실패 (로그: /tmp/letsart_swift.log) — Ollama 를 대신 쓸 수 있습니다"
  fi
else
  echo "· 애플 온디바이스 AI: macOS 26 + Xcode 명령행 도구가 필요해 건너뜀 (Ollama 를 쓰려면: brew install ollama && ollama pull gemma3:12b)"
fi

# 3) R2 키 파일 (저장소 밖, 본인만 읽기)
if [ ! -f "$HOME_DIR/r2.env" ]; then
  cat > "$HOME_DIR/r2.env" <<'ENV'
# Cloudflare R2 자격 증명 — 이 파일은 저장소 밖에 있고 커밋되지 않는다
R2_ENDPOINT=https://<계정ID>.r2.cloudflarestorage.com
R2_ACCESS_KEY=
R2_SECRET_KEY=
R2_BUCKET=letsart-masterpieces
R2_PUBLIC_BASE=https://pub-685f237e5a544431bee558c5b29f3291.r2.dev
ENV
  chmod 600 "$HOME_DIR/r2.env"
  echo "→ $HOME_DIR/r2.env 에 새로 발급한 R2 키를 넣어 주세요."
fi

# 4) 2시간마다 실행 (launchd)
PLIST="$HOME/Library/LaunchAgents/com.letsart.node.plist"
mkdir -p "$HOME/Library/LaunchAgents"
sed -e "s#__PYTHON__#$PY#g" -e "s#__REPO__#$REPO#g" -e "s#__HOME__#$HOME#g" \
  "$REPO/ops/launchd/com.letsart.node.plist.template" > "$PLIST"
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "✓ 설치 완료: $NODE · 2시간마다 실행 · 로그 ~/Library/Logs/letsart-node.log"
echo "  ※ 외장하드 접근 허용: 시스템 설정 → 개인정보 보호 및 보안 → 전체 디스크 접근 권한 → '+' → $PY 추가"
"$PY" "$REPO/scripts/node/letsart_node.py" status || true
