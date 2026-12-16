#!/bin/bash
# [집 아이맥에서 1회] 렛츠아트 자동화 전체 설치
#   cd ~/Develop/art && bash ops/migration/setup_imac.sh ["/Volumes/<개인하드>/LETS_MIGRATION/office-macmini-…"]
# 1) 최신 코드 받기  2) 노드 설치(home-imac, 가상환경·애플 AI 도우미·2시간 예약 실행)
# 3) 회사에서 내보낸 키 파일·다른 자동 실행 가져오기(미리보기)  4) 음성 엔진(Chatterbox) 설치  5) 상태 확인
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO"
git pull --rebase --autostash
EXPORT="${1:-}"
if [ -n "$EXPORT" ] && [ -f "$EXPORT/secrets/r2.env" ] && [ ! -f "$HOME/.letsart/r2.env" ]; then
  mkdir -p "$HOME/.letsart" && cp "$EXPORT/secrets/r2.env" "$HOME/.letsart/r2.env" && chmod 600 "$HOME/.letsart/r2.env"
  echo "✓ 회사에서 쓰던 R2 키 파일을 가져왔습니다"
fi
bash scripts/node/install_launchd.sh home-imac
if [ -n "$EXPORT" ]; then
  echo; echo "── 회사 맥미니의 다른 자동 실행 (미리보기) ──"
  bash ops/migration/import_imac.sh "$EXPORT" || true
  echo "   → 확인 후 실제 등록: bash ops/migration/import_imac.sh \"$EXPORT\" --load"
fi
echo; echo "── 음성 엔진(Chatterbox) 설치: 몇 GB 를 받아 10~20분 걸립니다 ──"
bash scripts/node/install_voice.sh || echo "! 음성 엔진 설치 실패 — 나중에 다시: bash scripts/node/install_voice.sh"
echo; "$HOME/.letsart/venv/bin/python" scripts/node/letsart_node.py status || true
echo
echo "✓ 아이맥 설치 끝. 첫 실행을 바로 보려면:  ~/.letsart/venv/bin/python scripts/node/letsart_node.py run"
