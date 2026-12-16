#!/bin/bash
# [집 아이맥에서 1회] 회사 맥미니에서 내보낸 자동 실행을 아이맥 경로로 바꿔 등록한다.
#   bash ops/migration/import_imac.sh "/Volumes/<개인하드>/LETS_MIGRATION/office-macmini-YYYYMMDD-HHMM" [--load]
# 기본은 미리보기만 한다(무엇을 어떻게 바꿀지 출력). --load 를 붙이면 실제로 등록한다.
#  - 회사 홈(/Users/<회사계정>)·Developer 경로를 아이맥 홈·개발 폴더로 바꾼다 (LETS_DEV_DIR 로 지정, 기본 ~/Develop)
#  - 실행 파일·스크립트 경로가 아이맥에 없으면 등록하지 않고 알려준다 (저장소를 먼저 clone)
#  - 렛츠아트 노드(com.letsart.node)는 install_launchd.sh home-imac 로 따로 설치하므로 건너뛴다
set -uo pipefail
SRC="${1:?회사 맥미니에서 내보낸 폴더를 주세요}"
LOAD="${2:-}"
NEW_DEV="${LETS_DEV_DIR:-$HOME/Develop}"
AGENTS="$HOME/Library/LaunchAgents"
mkdir -p "$AGENTS"
for f in "$SRC"/launchd/*.plist; do
  [ -f "$f" ] || continue
  name=$(basename "$f")
  [ "$name" = "com.letsart.node.plist" ] && { echo "· $name — install_launchd.sh home-imac 로 설치 (건너뜀)"; continue; }
  old_home=$(grep -o '/Users/[^/<]*' "$f" | head -1)
  tmp=$(mktemp)
  sed -e "s#${old_home:-/Users/__none__}/Developer#$NEW_DEV#g" -e "s#${old_home:-/Users/__none__}#$HOME#g" "$f" > "$tmp"
  # 등록 전에 경로 확인: ProgramArguments 안의 절대 경로가 실제로 있는지
  miss=$(plutil -extract ProgramArguments json -o - "$tmp" 2>/dev/null | tr ',' '\n' | grep -o '"/[^"]*"' | tr -d '"' | while read -r p; do [ -e "$p" ] || echo "$p"; done)
  if [ -n "$miss" ]; then
    echo "✗ $name — 아이맥에 없는 경로가 있어 등록하지 않음:"; echo "$miss" | sed 's/^/     /'
    rm -f "$tmp"; continue
  fi
  if [ "$LOAD" = "--load" ]; then
    cp "$tmp" "$AGENTS/$name"
    launchctl unload "$AGENTS/$name" 2>/dev/null || true
    launchctl load "$AGENTS/$name" && echo "✓ $name 등록"
  else
    echo "○ $name — 등록 가능 (미리보기, 실제 등록은 --load)"
  fi
  rm -f "$tmp"
done
if [ -s "$SRC/crontab.txt" ]; then
  echo "· crontab 항목은 자동으로 합치지 않습니다. 확인 후 직접:  crontab -e  (원본: $SRC/crontab.txt)"
fi
if [ -d "$SRC/secrets" ] && [ ! -f "$HOME/.letsart/r2.env" ] && [ -f "$SRC/secrets/r2.env" ]; then
  mkdir -p "$HOME/.letsart" && cp "$SRC/secrets/r2.env" "$HOME/.letsart/r2.env" && chmod 600 "$HOME/.letsart/r2.env"
  echo "✓ R2 키 파일 복사 → ~/.letsart/r2.env"
fi
