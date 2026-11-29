#!/bin/bash
# 렛츠아트 수집 노드 설치 (맥 1회)
#   bash scripts/node/install_launchd.sh office-macmini   # 회사 맥미니
#   bash scripts/node/install_launchd.sh home-imac        # 집 아이맥
set -euo pipefail
NODE="${1:?노드 이름을 주세요 (office-macmini 또는 home-imac)}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$(command -v python3)"

echo "$NODE" > "$HOME/.letsart_node"
"$PY" -m pip install --user -q -r "$REPO/scripts/node/requirements.txt"

mkdir -p "$HOME/.letsart"
if [ ! -f "$HOME/.letsart/r2.env" ]; then
  cat > "$HOME/.letsart/r2.env" <<'ENV'
# Cloudflare R2 자격 증명 (이 파일은 저장소 밖에 있으며 커밋되지 않는다)
R2_ENDPOINT=https://<계정ID>.r2.cloudflarestorage.com
R2_ACCESS_KEY=
R2_SECRET_KEY=
R2_BUCKET=letsart-masterpieces
R2_PUBLIC_BASE=https://pub-685f237e5a544431bee558c5b29f3291.r2.dev
ENV
  chmod 600 "$HOME/.letsart/r2.env"
  echo "→ $HOME/.letsart/r2.env 에 R2 키를 넣어 주세요 (새로 발급한 키)."
fi

PLIST="$HOME/Library/LaunchAgents/com.letsart.node.plist"
sed -e "s#__PYTHON__#$PY#g" -e "s#__REPO__#$REPO#g" -e "s#__HOME__#$HOME#g" \
  "$REPO/ops/launchd/com.letsart.node.plist.template" > "$PLIST"
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "설치 완료: $NODE · 2시간마다 실행 · 로그 ~/Library/Logs/letsart-node.log"
"$PY" "$REPO/scripts/node/letsart_node.py" status || true
